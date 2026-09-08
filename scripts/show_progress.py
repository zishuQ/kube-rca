"""Report PostgreSQL provenance and native LightRAG indexing progress."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from cloud_diag.bootstrap import load_env  # noqa: E402
from cloud_diag.clients.lightrag import LightRAGClient  # noqa: E402
from cloud_diag.config import AppSettings, LightRAGSettings  # noqa: E402
from cloud_diag.db.connection import Database  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.getenv("CLOUD_DIAG_DATABASE_URL", AppSettings().database_url)
    )
    parser.add_argument("--lightrag-url", default=os.getenv("LIGHTRAG_BASE_URL", "http://localhost:9621"))
    parser.add_argument("--api-key", default=os.getenv("LIGHTRAG_API_KEY", ""))
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> dict[str, object]:
    database = Database(args.database_url)
    client = LightRAGClient(
        LightRAGSettings(base_url=args.lightrag_url, api_key=args.api_key or None)
    )
    try:
        sections = await database.fetch_one("SELECT count(*) AS total FROM sections")
        jobs = await database.fetch_all(
            "SELECT status, count(*) AS total FROM ingestion_jobs GROUP BY status ORDER BY status"
        )
        capabilities = await client.capabilities()
        document_counts = await client.document_status_counts()
        payload: dict[str, object] = {
            "postgres_sections": int(sections["total"]) if sections else 0,
            "postgres_jobs": {str(row["status"]): int(row["total"]) for row in jobs},
            "lightrag_documents": document_counts,
            "graph_ready": capabilities.graph_ready,
            "entities": capabilities.entity_count,
            "relationships": capabilities.relationship_count,
        }
        print(payload)
        return payload
    finally:
        await client.close()
        await database.close()


def main() -> None:
    asyncio.run(run(parse_args()))


if __name__ == "__main__":
    main()
