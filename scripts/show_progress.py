"""Show SQLite summary and LightRAG vector-ingestion progress.

The corpus importer returns as soon as LightRAG accepts a batch.  LightRAG
continues embedding those documents asynchronously, so this command polls the
track-status endpoint and reports the actual processed/failed counts.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cloud_diag.bootstrap import load_env  # noqa: E402
from cloud_diag.clients.lightrag import LightRAGClient, LightRAGError  # noqa: E402
from cloud_diag.config import LightRAGSettings  # noqa: E402
from cloud_diag.db.connection import Database  # noqa: E402
from cloud_diag.retrieval.metadata import HybridEntityExtractor  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("CLOUD_DIAG_DATABASE", str(ROOT / "data" / "cloud_diag.sqlite3"))),
    )
    parser.add_argument(
        "--lightrag-url",
        default=os.getenv("LIGHTRAG_BASE_URL", "http://localhost:9621"),
    )
    parser.add_argument("--api-key", default=os.getenv("LIGHTRAG_API_KEY", ""))
    parser.add_argument(
        "--lightrag-timeout",
        type=float,
        default=10.0,
        help="HTTP timeout in seconds for each LightRAG status request (default: 10)",
    )
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Keep polling until interrupted (useful while the importer is running)",
    )
    parser.add_argument(
        "--no-lightrag",
        action="store_true",
        help="Only show SQLite summary progress; do not contact LightRAG",
    )
    args = parser.parse_args(argv)
    if args.interval <= 0 or args.interval > 3600:
        parser.error("--interval must be between 0 and 3600 seconds")
    if not 1 <= args.lightrag_timeout <= 120:
        parser.error("--lightrag-timeout must be between 1 and 120 seconds")
    return args


def _sqlite_progress(database: Database) -> str:
    try:
        summary = database.fetch_one(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN EXISTS (
                       SELECT 1 FROM section_summaries AS ss
                       WHERE ss.section_id = sec.id
                         AND ss.status = 'success'
                         AND ss.content_sha256 = sec.content_sha256
                   ) THEN 1 ELSE 0 END) AS success,
                   SUM(CASE WHEN NOT EXISTS (
                       SELECT 1 FROM section_summaries AS ss
                       WHERE ss.section_id = sec.id
                         AND ss.status = 'success'
                         AND ss.content_sha256 = sec.content_sha256
                   ) AND EXISTS (
                       SELECT 1 FROM section_summaries AS ss
                       WHERE ss.section_id = sec.id
                         AND ss.status = 'failed'
                         AND ss.content_sha256 = sec.content_sha256
                   ) THEN 1 ELSE 0 END) AS failed
            FROM sections AS sec
            """
        )
    except Exception:
        summary = None
    total = int(summary["total"] if summary else 0)
    done = int(summary["success"] if summary else 0)
    failed = int(summary["failed"] if summary else 0)
    return f"[sqlite] summaries={done + failed}/{total} success={done} failed={failed}"


def _entity_progress(database: Database) -> str:
    try:
        row = database.fetch_one(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN idx.status = 'success'
                                 AND idx.extractor_version = ?
                                 AND idx.content_sha256 = sec.content_sha256
                            THEN 1 ELSE 0 END) AS success,
                   SUM(CASE WHEN idx.status = 'failed' THEN 1 ELSE 0 END) AS failed
            FROM sections AS sec
            LEFT JOIN section_entity_index AS idx ON idx.section_id = sec.id
            """,
            (HybridEntityExtractor.version,),
        )
    except Exception:
        return "[entity] index=unavailable"
    total = int(row["total"] or 0) if row else 0
    success = int(row["success"] or 0) if row else 0
    failed = int(row["failed"] or 0) if row else 0
    pending = max(total - success - failed, 0)
    return f"[entity] indexed={success}/{total} pending={pending} failed={failed}"


def _status_counts(payload: dict[str, Any]) -> tuple[int, int, int, Counter[str]]:
    total = payload.get("total_count", 0)
    raw = payload.get("status_summary", {})
    total_count = int(total) if isinstance(total, int) and not isinstance(total, bool) else 0
    counts: Counter[str] = Counter()
    if isinstance(raw, dict):
        for status, count in raw.items():
            try:
                canonical = str(status).lower().rsplit(".", 1)[-1]
                counts[canonical] += int(count)
            except (TypeError, ValueError):
                continue
    processed = sum(
        count for status, count in counts.items() if status in {"processed", "success", "completed"}
    )
    failed = sum(
        count for status, count in counts.items() if status in {"failed", "failure", "error"}
    )
    return total_count, processed, failed, counts


async def _lightrag_progress(client: LightRAGClient, database: Database) -> str:
    section_row = database.fetch_one("SELECT COUNT(*) AS total FROM sections")
    section_count = int(section_row["total"] if section_row else 0)
    try:
        counts = await client.document_status_counts()
    except (LightRAGError, httpx.HTTPError, OSError):
        counts = {}
    if counts:
        registered = counts.get("all", sum(v for k, v in counts.items() if k != "all"))
        processed = counts.get("processed", 0)
        failed = counts.get("failed", 0)
        active = sum(
            counts.get(status, 0)
            for status in ("pending", "parsing", "analyzing", "processing", "preprocessed")
        )
        unregistered = max(section_count - registered, 0)
        return (
            f"[vector] registered={registered}/{section_count} processed={processed} "
            f"active={active} failed={failed} unregistered={unregistered} "
            f"statuses={counts}"
        )

    # Compatibility fallback for older LightRAG servers without status_counts.
    rows = database.fetch_all(
        """
        SELECT lightrag_track_id, COUNT(*) AS jobs
        FROM ingestion_jobs
        WHERE lightrag_track_id IS NOT NULL AND lightrag_track_id <> ''
        GROUP BY lightrag_track_id
        ORDER BY lightrag_track_id
        """
    )
    if not rows:
        return "[vector] no LightRAG tracks recorded yet"
    semaphore = asyncio.Semaphore(8)

    async def poll(row: Any) -> tuple[str, str | None, bool]:
        track_id = str(row["lightrag_track_id"])
        async with semaphore:
            try:
                payload = await client.track_status(track_id)
                total, processed, failed, counts = _status_counts(payload)
                if total == 0 and not counts:
                    return track_id, None, True
                pending = max(total - processed - failed, 0)
                return (
                    track_id,
                    f"track={track_id} {processed}/{total} processed={processed} "
                    f"pending={pending} failed={failed} statuses={dict(counts)}",
                    False,
                )
            except (LightRAGError, httpx.HTTPError, OSError) as exc:
                return track_id, f"track={track_id} unavailable={type(exc).__name__}", False

    tasks = [asyncio.create_task(poll(row)) for row in rows]
    results: list[tuple[str, str | None, bool]] = []
    progress_step = max(1, len(tasks) // 10)
    for index, task in enumerate(asyncio.as_completed(tasks), 1):
        results.append(await task)
        if index == 1 or index % progress_step == 0 or index == len(tasks):
            print(f"[vector scan] tracks={index}/{len(tasks)}", flush=True)

    parts = [result[1] for result in sorted(results) if result[1] is not None]
    stale_tracks = sum(result[2] for result in results)
    if not parts:
        return f"[vector] current_tracks=0 stale_or_empty_tracks={stale_tracks}"
    suffix = f" stale_or_empty_tracks={stale_tracks}" if stale_tracks else ""
    return "[vector] " + " | ".join(parts) + suffix


async def run(args: argparse.Namespace) -> None:
    database = Database(args.database.resolve())
    database.migrate()
    client: LightRAGClient | None = None
    if not args.no_lightrag:
        client = LightRAGClient(
            LightRAGSettings(
                base_url=args.lightrag_url,
                api_key=args.api_key or None,
                timeout_seconds=args.lightrag_timeout,
            )
        )
    try:
        while True:
            print(_sqlite_progress(database), flush=True)
            print(_entity_progress(database), flush=True)
            if client is not None:
                print(await _lightrag_progress(client, database), flush=True)
            if not args.watch:
                return
            await asyncio.sleep(args.interval)
    finally:
        if client is not None:
            await client.close()


def main(argv: list[str] | None = None) -> None:
    asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    main()
