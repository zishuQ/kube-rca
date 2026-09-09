from __future__ import annotations

import asyncio
import os
import uuid
from pathlib import Path

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from cloud_diag.db.connection import Database
from cloud_diag.evaluation.dataset import EvaluationCase, load_jsonl
from cloud_diag.retrieval.bm25 import BM25Retriever
from cloud_diag.retrieval.models import QueryVariant
from cloud_diag.retrieval.terminology import MixedTokenizer


def _database_url() -> str:
    value = os.getenv("CLOUD_DIAG_TEST_DATABASE_URL", "")
    if not value:
        pytest.skip("CLOUD_DIAG_TEST_DATABASE_URL is not configured")
    return value


def _checkpoint_url() -> str:
    value = os.getenv("CLOUD_DIAG_TEST_CHECKPOINT_DATABASE_URL", "")
    if not value:
        pytest.skip("CLOUD_DIAG_TEST_CHECKPOINT_DATABASE_URL is not configured")
    return value


async def test_postgres_baseline_transactions_concurrency_and_bm25() -> None:
    database = Database(_database_url())
    audit = "audit_" + uuid.uuid4().hex
    rollback_id = audit + "_rollback"
    concurrent_ids = [f"{audit}_{index}" for index in range(8)]
    insert_sql = """
        INSERT INTO evaluation_runs(id, dataset_hash, config_hash, metrics_json)
        VALUES (:id, 'audit', 'audit', CAST('{}' AS jsonb))
    """
    try:
        try:
            async with database.transaction() as connection:
                await database.execute(insert_sql, {"id": rollback_id}, connection=connection)
                raise RuntimeError("force rollback")
        except RuntimeError as exc:
            assert str(exc) == "force rollback"

        rolled_back = await database.fetch_one(
            "SELECT count(*) AS count FROM evaluation_runs WHERE id=:id",
            {"id": rollback_id},
        )
        assert rolled_back and rolled_back["count"] == 0

        await asyncio.gather(
            *(database.execute(insert_sql, {"id": item}) for item in concurrent_ids)
        )
        concurrent = await database.fetch_one(
            "SELECT count(*) AS count FROM evaluation_runs WHERE id LIKE :prefix",
            {"prefix": audit + "%"},
        )
        assert concurrent and concurrent["count"] == len(concurrent_ids)

        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parents[2]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))
        head = ScriptDirectory.from_config(config).get_current_head()
        version = await database.fetch_one("SELECT version_num FROM alembic_version")
        assert version and version["version_num"] == head

        hits = await BM25Retriever(database, MixedTokenizer()).search(
            QueryVariant(
                id="audit-query",
                query="Pod OOMKilled memory limit",
                language="en",
                kind="original",
            ),
            limit=5,
        )
        assert len(hits) == 5
        assert all(hit.retriever == "bm25" for hit in hits)
    finally:
        await database.execute(
            "DELETE FROM evaluation_runs WHERE id LIKE :prefix",
            {"prefix": audit + "%"},
        )
        await database.close()


async def test_async_postgres_saver_round_trip_and_cleanup() -> None:
    context = AsyncPostgresSaver.from_conn_string(_checkpoint_url())
    saver = await context.__aenter__()
    thread_id = "audit_" + uuid.uuid4().hex
    try:
        await saver.setup()
        config: RunnableConfig = {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": "audit",
            }
        }
        stored = await saver.aput(
            config,
            empty_checkpoint(),
            {"source": "input", "step": 0, "parents": {}},
            {},
        )
        restored = await saver.aget_tuple(stored)
        assert restored is not None
        assert restored.config["configurable"]["thread_id"] == thread_id

        await saver.adelete_thread(thread_id)
        assert await saver.aget_tuple(stored) is None
    finally:
        await saver.adelete_thread(thread_id)
        await context.__aexit__(None, None, None)


async def test_regression_dataset_references_imported_official_sections() -> None:
    database = Database(_database_url())
    dataset = Path(__file__).resolve().parents[2] / "eval/datasets/cloud_native_sample.jsonl"
    cases = [
        item
        for item in load_jsonl(dataset, EvaluationCase)
        if isinstance(item, EvaluationCase)
    ]
    try:
        for case in cases:
            for evidence in case.gold_evidence:
                row = await database.fetch_one(
                    """
                    SELECT src.id AS source_id, sec.id AS section_id,
                           src.canonical_url, sv.commit_sha
                    FROM sections sec
                    JOIN source_versions sv ON sv.id=sec.source_version_id
                    JOIN sources src ON src.id=sv.source_id
                    WHERE src.id=:source_id AND sec.id=:section_id
                    """,
                    {
                        "source_id": evidence.source_id,
                        "section_id": evidence.section_id,
                    },
                )
                assert row is not None, f"missing evidence for {case.id}"
                assert row["canonical_url"] == evidence.url
                assert row["commit_sha"] == evidence.commit_sha
    finally:
        await database.close()
