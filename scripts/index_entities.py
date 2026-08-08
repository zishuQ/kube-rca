"""Build or resume the low-cost hybrid Kubernetes entity sidecar index."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cloud_diag.bootstrap import load_env  # noqa: E402
from cloud_diag.db.connection import Database  # noqa: E402
from cloud_diag.retrieval.entity_index import EntityIndex  # noqa: E402
from cloud_diag.retrieval.metadata import HybridEntityExtractor  # noqa: E402
from cloud_diag.retrieval.terminology import TerminologyGuard  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path("data/cloud_diag.sqlite3"),
    )
    parser.add_argument("--batch-size", type=int, default=100, choices=range(1, 1001))
    parser.add_argument("--progress-every", type=int, default=100, choices=range(1, 10001))
    parser.add_argument("--limit", type=int, default=0, choices=range(0, 1_000_001))
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild successful rows too; the default resumes only pending/stale rows.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry rows previously marked failed; default leaves them for inspection.",
    )
    return parser.parse_args(argv)


def _terminology() -> TerminologyGuard | None:
    candidates = [
        Path("configs/terminology.yaml"),
        ROOT / "configs" / "terminology.yaml",
    ]
    for path in candidates:
        if path.is_file():
            return TerminologyGuard.load(path)
    return None


def _pending_query(
    indexer: EntityIndex, args: argparse.Namespace, limit: int
) -> tuple[str, tuple[Any, ...]]:
    if args.force:
        return (
            """
            SELECT sec.id, sec.content_sha256, sec.title, sec.content, sec.metadata_json
            FROM sections AS sec
            ORDER BY sec.rowid
            LIMIT ?
            """,
            (limit,),
        )
    failed_clause = (
        "" if args.retry_failed else "AND (idx.status IS NULL OR idx.status <> 'failed')"
    )
    query = f"""
        SELECT sec.id, sec.content_sha256, sec.title, sec.content, sec.metadata_json
        FROM sections AS sec
        LEFT JOIN section_entity_index AS idx ON idx.section_id = sec.id
        WHERE (
            idx.section_id IS NULL
            OR idx.status <> 'success'
            OR idx.extractor_version <> ?
            OR idx.content_sha256 <> sec.content_sha256
        )
        {failed_clause}
        ORDER BY sec.rowid
        LIMIT ?
    """
    return query, (indexer.extractor.version, limit)


def run(args: argparse.Namespace) -> dict[str, int]:
    database_path = args.database.expanduser().resolve()
    database = Database(database_path)
    database.migrate()
    indexer = EntityIndex(database, HybridEntityExtractor(_terminology()))
    selection_limit = args.limit or -1
    count_query, count_params = _pending_query(indexer, args, -1)
    count_row = database.fetch_one(
        f"SELECT COUNT(*) AS count FROM ({count_query}) AS pending", count_params
    )
    pending_total = int(count_row["count"] or 0) if count_row else 0
    total = min(pending_total, args.limit) if args.limit else pending_total
    progress = indexer.progress()
    print(
        f"[entity-index start] pending={total} total={progress['total']} "
        f"success={progress['success']} failed={progress['failed']} "
        f"backend={indexer.extractor.backend} version={indexer.extractor.version}",
        flush=True,
    )
    indexed = 0
    skipped = 0
    failed = 0
    position = 0
    while True:
        if args.force or args.retry_failed:
            batch_limit = selection_limit
        else:
            batch_limit = (
                args.batch_size
                if selection_limit < 0
                else min(args.batch_size, selection_limit)
            )
        query, params = _pending_query(indexer, args, batch_limit)
        rows = database.fetch_all(query, params)
        if not rows:
            break
        for row in rows:
            position += 1
            try:
                result = indexer.index_section(
                    str(row["id"]),
                    str(row["content_sha256"]),
                    str(row["title"]),
                    str(row["content"]),
                    EntityIndex.decode_metadata(row["metadata_json"]),
                )
                if result.indexed:
                    indexed += 1
                else:
                    skipped += 1
            except Exception as exc:  # keep the batch resumable
                failed += 1
                print(
                    f"[entity-index failed] position={position}/{total} "
                    f"section_id={row['id']} error={type(exc).__name__}",
                    flush=True,
                )
            if position == 1 or position == total or position % args.progress_every == 0:
                print(
                    f"[entity-index {position}/{total}] indexed={indexed} "
                    f"skipped={skipped} failed={failed}",
                    flush=True,
                )
        if selection_limit > 0:
            selection_limit -= len(rows)
            if selection_limit <= 0:
                break
        if args.force or args.retry_failed:
            # Force mode intentionally selects a fixed snapshot once; otherwise
            # the same successful rows would be selected on every batch.
            break
    final = indexer.progress()
    summary = {
        "selected": total,
        "indexed": indexed,
        "skipped": skipped,
        "failed": failed,
        **final,
    }
    print(f"[entity-index done] {json.dumps(summary, ensure_ascii=False, sort_keys=True)}")
    return summary


if __name__ == "__main__":
    run(parse_args())
