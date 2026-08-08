"""Summarize persisted sections with the configured ``summary`` model role.

This is deliberately independent from LightRAG ingestion. Run it after the
SQLite section import while the LightRAG process builds local embeddings. The
original section text, FTS rows, provenance, and vector index are never
rewritten; model output is stored in ``section_summaries`` as a rebuildable
sidecar.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cloud_diag.bootstrap import load_env  # noqa: E402
from cloud_diag.config import AppSettings, ModelRoleSettings, ModelTarget  # noqa: E402
from cloud_diag.db.connection import Database  # noqa: E402
from cloud_diag.provenance.hashing import stable_id  # noqa: E402
from cloud_diag.providers.gateway import ModelGateway  # noqa: E402

SUMMARY_SYSTEM = """你是 Kubernetes 官方文档语义总结器。
只返回一个 JSON 对象，不要 Markdown，不要解释过程，字段必须包括：
summary（忠实、简洁的中英文总结）、keywords（字符串数组）、
entities（对象数组，每项包含 name、type、description）、
relations（对象数组，每项包含 source、target、relation、description）。
只使用原文事实；不确定的信息不要臆测。保留命令、配置键、版本号和错误码。
"""


@dataclass(frozen=True, slots=True)
class SectionItem:
    section_id: str
    title: str
    content: str
    content_sha256: str


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.getenv("CLOUD_DIAG_CONFIG", str(ROOT / "configs" / "app.example.yaml"))),
        help="Application YAML containing model_gateway.roles.summary",
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("CLOUD_DIAG_DATABASE", str(ROOT / "data" / "cloud_diag.sqlite3"))),
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Concurrent summary requests (default: 1; keep within the Ark endpoint quota)",
    )
    parser.add_argument("--limit", type=int, default=0, help="Summarize at most N sections")
    parser.add_argument(
        "--progress-every",
        type=int,
        default=10,
        help="Print completed-section progress every N sections (1 prints every completion)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-summarize sections even when the same model/content already succeeded",
    )
    parser.add_argument(
        "--max-input-chars",
        type=int,
        default=24000,
        help="Bound per-request source text; original content remains in SQLite",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 32:
        parser.error("--workers must be between 1 and 32")
    if args.limit < 0:
        parser.error("--limit must be non-negative")
    if not 1 <= args.progress_every <= 100_000:
        parser.error("--progress-every must be between 1 and 100000")
    if args.max_input_chars < 1000:
        parser.error("--max-input-chars must be at least 1000")
    return args


def _summary_target(settings: AppSettings) -> tuple[str, ModelTarget]:
    role: ModelRoleSettings | None = settings.model_gateway.roles.get("summary")
    if role is None or not role.targets:
        raise RuntimeError("No model_gateway.roles.summary target is configured")
    for target in role.targets:
        provider = settings.model_gateway.providers[target.provider]
        if provider.configured:
            return target.provider, target
    raise RuntimeError(
        "No configured summary provider; set the API key referenced by the summary role"
    )


def _load_pending(
    database: Database,
    provider: str,
    model: str,
    *,
    force: bool,
    limit: int,
) -> list[SectionItem]:
    query = """
        SELECT sec.id, sec.title, sec.content, sec.content_sha256
        FROM sections AS sec
        WHERE ? = 1
           OR NOT EXISTS (
                SELECT 1
                FROM section_summaries AS ss
                WHERE ss.section_id = sec.id
                  AND ss.status = 'success'
                  AND ss.content_sha256 = sec.content_sha256
           )
        ORDER BY sec.rowid
    """
    # Keep the old arguments for callers, but reuse a successful
    # content-addressed result when an Ark endpoint is rotated after a quota
    # error. ``--force`` remains the explicit opt-in for a full rebuild.
    del provider, model
    params: list[Any] = [int(force)]
    if limit:
        query += " LIMIT ?"
        params.append(limit)
    rows = database.fetch_all(query, params)
    return [
        SectionItem(
            section_id=str(row["id"]),
            title=str(row["title"]),
            content=str(row["content"]),
            content_sha256=str(row["content_sha256"]),
        )
        for row in rows
    ]


def _user_prompt(item: SectionItem, max_input_chars: int) -> str:
    content = item.content
    if len(content) > max_input_chars:
        content = content[:max_input_chars] + "\n[原文已截断；不要根据省略部分补全事实]"
    return f"文档 section_id: {item.section_id}\n标题: {item.title}\n原文:\n{content}"


def _persist(
    database: Database,
    item: SectionItem,
    provider: str,
    model: str,
    *,
    status: str,
    payload: dict[str, Any] | None = None,
    error_code: str | None = None,
) -> None:
    summary_id = stable_id("summary", item.section_id, provider, model, length=40)
    database.execute(
        """
        INSERT INTO section_summaries(
            id, section_id, provider, model, content_sha256, status,
            summary_json, error_code, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(section_id, provider, model) DO UPDATE SET
            id=excluded.id,
            content_sha256=excluded.content_sha256,
            status=excluded.status,
            summary_json=excluded.summary_json,
            error_code=excluded.error_code,
            updated_at=CURRENT_TIMESTAMP
        """,
        (
            summary_id,
            item.section_id,
            provider,
            model,
            item.content_sha256,
            status,
            json.dumps(payload or {}, ensure_ascii=False, sort_keys=True),
            error_code,
        ),
    )


async def _summarize_one(
    item: SectionItem,
    generator: Any,
    database: Database,
    provider: str,
    model: str,
    semaphore: asyncio.Semaphore,
    max_input_chars: int,
) -> str:
    return await _summarize_items(
        [item], generator, database, provider, model, semaphore, max_input_chars
    )


async def _summarize_items(
    items: list[SectionItem],
    generator: Any,
    database: Database,
    provider: str,
    model: str,
    semaphore: asyncio.Semaphore,
    max_input_chars: int,
) -> str:
    if not items:
        raise ValueError("summary group must contain at least one section")
    # Sections with the same title and content receive the same prompt.  One
    # provider call is enough; each section still gets its own sidecar row so
    # provenance and content-addressed resume behavior remain independent.
    item = items[0]
    async with semaphore:
        try:
            payload = await generator.generate_json(
                SUMMARY_SYSTEM, _user_prompt(item, max_input_chars)
            )
            if not isinstance(payload, dict):
                raise ValueError("summary provider returned a non-object")
            for section in items:
                _persist(database, section, provider, model, status="success", payload=payload)
            return "success"
        except Exception as exc:
            # Persist only a stable error class/code, never request content or
            # credentials returned by an HTTP client.
            for section in items:
                _persist(
                    database,
                    section,
                    provider,
                    model,
                    status="failed",
                    error_code=type(exc).__name__,
                )
            return "failed"


async def _summarize_group(
    items: list[SectionItem],
    generator: Any,
    database: Database,
    provider: str,
    model: str,
    semaphore: asyncio.Semaphore,
    max_input_chars: int,
) -> tuple[int, str]:
    result = await _summarize_items(
        items, generator, database, provider, model, semaphore, max_input_chars
    )
    return len(items), result


async def run(args: argparse.Namespace) -> dict[str, int | str]:
    settings = AppSettings.load(args.config.resolve())
    database = Database(args.database.resolve())
    database.migrate()
    provider, target = _summary_target(settings)
    pending = _load_pending(
        database,
        provider,
        target.model,
        force=args.force,
        limit=args.limit,
    )
    print(
        f"[summary start] pending={len(pending)} database={args.database.resolve()} "
        f"workers={args.workers}",
        flush=True,
    )
    if not pending:
        return {
            "provider": provider,
            "model": target.model,
            "total": 0,
            "success": 0,
            "failed": 0,
            "requests": 0,
        }

    groups: dict[tuple[str, str], list[SectionItem]] = {}
    for item in pending:
        groups.setdefault((item.content_sha256, item.title), []).append(item)

    gateway = ModelGateway(settings.model_gateway, settings.llm)
    generator = gateway.for_role("summary")
    if generator is None:
        await gateway.close()
        raise RuntimeError("The summary role is not configured with a usable provider")
    semaphore = asyncio.Semaphore(args.workers)
    try:
        tasks = [
            asyncio.create_task(
                _summarize_group(
                    items,
                    generator,
                    database,
                    provider,
                    target.model,
                    semaphore,
                    args.max_input_chars,
                )
            )
            for items in groups.values()
        ]
        completed_sections = 0
        success = 0
        failed = 0
        for completed in asyncio.as_completed(tasks):
            count, result = await completed
            completed_sections += count
            if result == "success":
                success += count
            else:
                failed += count
            if (
                completed_sections == len(pending)
                or completed_sections % args.progress_every == 0
            ):
                print(
                    f"[summary {completed_sections}/{len(pending)}] "
                    f"requests={len(tasks)} success={success} failed={failed}",
                    flush=True,
                )
    finally:
        await gateway.close()
    return {
        "provider": provider,
        "model": target.model,
        "total": len(pending),
        "success": success,
        "failed": failed,
        "requests": len(groups),
    }


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    try:
        summary = asyncio.run(run(args))
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
