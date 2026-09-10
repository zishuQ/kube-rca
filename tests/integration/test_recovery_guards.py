"""Isolated PostgreSQL gates; never reuse or migrate application tables."""

from __future__ import annotations

import asyncio
import importlib.util
import os
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.engine import make_url

from cloud_diag.api import routes_ingest
from cloud_diag.db.connection import Database
from cloud_diag.ingest.service import IngestionService
from cloud_diag.planner.events import AgentEventStore


def _migration():
    root = Path(__file__).resolve().parents[2]
    path = root / "migrations/versions/0004_recovery_snapshots.py"
    spec = importlib.util.spec_from_file_location("recovery_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _upgrade(database):
    async with database.transaction() as connection:

        def run(sync_connection):
            with Operations.context(MigrationContext.configure(sync_connection)):
                _migration().upgrade()

        await connection.run_sync(run)


@pytest.fixture
async def recovery_db():
    url = os.getenv("CLOUD_DIAG_TEST_DATABASE_URL")
    if not url:
        pytest.skip("CLOUD_DIAG_TEST_DATABASE_URL is not configured")
    schema = "review_recovery_" + uuid.uuid4().hex
    admin = Database(url)
    scoped_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    database = Database(scoped_url.render_as_string(hide_password=False))
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        await database.execute("""
            CREATE TABLE ingestion_jobs (
                id text PRIMARY KEY, status text NOT NULL, remote_state text,
                claim_owner text, lightrag_track_id text, updated_at timestamptz DEFAULT now()
            )
        """)
        await database.execute("""
            CREATE TABLE agent_runs (
                run_id text PRIMARY KEY, input_hash text NOT NULL, graph_version text NOT NULL,
                status text NOT NULL, last_event_sequence integer NOT NULL DEFAULT 0,
                result_json jsonb, error_code text, created_at timestamptz DEFAULT now(),
                updated_at timestamptz DEFAULT now()
            )
        """)
        await database.execute(
            "INSERT INTO ingestion_jobs(id,status,remote_state) VALUES ('old','pending','pending')"
        )
        await _upgrade(database)
        yield database
    finally:
        await database.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def test_recovery_migration_preserves_rows_and_can_repeat(recovery_db):
    await _upgrade(recovery_db)
    row = await recovery_db.fetch_one("SELECT * FROM ingestion_jobs WHERE id='old'")
    assert row["status"] == "pending" and row["lease_expires_at"] is None
    columns = await recovery_db.fetch_all(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema=current_schema() AND table_name='agent_runs'"
    )
    assert "request_snapshot" in {row["column_name"] for row in columns}


async def test_postgres_claim_race_expiry_and_stale_owner(recovery_db):
    service = IngestionService(recovery_db, None, None, None, None, None)
    job = {"id": "old"}
    claims = await asyncio.gather(*(service._claim_job(job, f"worker-{i}") for i in range(8)))
    winners = [row for row in claims if row is not None]
    assert len(winners) == 1
    first = winners[0]
    await recovery_db.execute(
        "UPDATE ingestion_jobs SET lease_expires_at=now()-interval '1 second' WHERE id='old'"
    )
    replacement = await service._claim_job(job, "replacement")
    assert replacement is not None
    assert await service._begin_submission(first) is None
    await service._mark_job(first, status="failed", remote_state="failed", track_id=None)
    row = await recovery_db.fetch_one("SELECT * FROM ingestion_jobs WHERE id='old'")
    assert row["claim_owner"] == "replacement"
    begun = await service._begin_submission(replacement)
    assert begun["remote_state"] == "submitting"
    assert await service._claim_job(job, "third") is None


async def test_postgres_snapshot_is_persisted_once(recovery_db):
    events = AgentEventStore(recovery_db)
    snapshot = {"question": "why", "artifacts": {"logs": ["password=[REDACTED]"]}}
    await events.create("run", "hash", "graph-v1", request_snapshot=snapshot)
    await events.create("run", "different", "graph-v2", request_snapshot={"question": "changed"})
    record = await events.get("run")
    assert record.input_hash == "hash"
    assert record.request_snapshot == snapshot


async def test_postgres_status_poll_cannot_overwrite_new_claim(recovery_db, monkeypatch):
    await recovery_db.execute(
        "UPDATE ingestion_jobs SET status='failed',remote_state='failed',"
        "lightrag_track_id='old-track' WHERE id='old'"
    )
    entered, release = asyncio.Event(), asyncio.Event()

    async def track_status(_):
        entered.set()
        await release.wait()
        return {"total_count": 1, "status_summary": {"failed": 1}}

    container = SimpleNamespace(
        database=recovery_db, lightrag=SimpleNamespace(track_status=track_status)
    )
    monkeypatch.setattr(routes_ingest, "get_container", lambda _: container)
    task = asyncio.create_task(routes_ingest.ingestion_status("old", None))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        service = IngestionService(recovery_db, None, None, None, None, None)
        claim = await service._claim_job({"id": "old"}, "new-worker")
        assert claim is not None
        begun = await service._begin_submission(claim)
        assert begun is not None
        release.set()
        result = await asyncio.wait_for(task, 5)
        assert result.local_status == "submitting"
        row = await recovery_db.fetch_one("SELECT * FROM ingestion_jobs WHERE id='old'")
        assert row["remote_state"] == "submitting"
        assert row["claim_owner"] == "new-worker"
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)


async def test_postgres_unknown_retry_stays_unknown_until_completed(recovery_db, monkeypatch):
    await recovery_db.execute(
        "UPDATE ingestion_jobs SET status='unknown',remote_state='unknown',"
        "lightrag_track_id='old-track' WHERE id='old'"
    )
    remote = SimpleNamespace(
        track_status=AsyncMock(
            return_value={
                "total_count": 1,
                "status_summary": {"failed": 1},
            }
        )
    )
    monkeypatch.setattr(
        routes_ingest,
        "get_container",
        lambda _: SimpleNamespace(
            database=recovery_db,
            lightrag=remote,
        ),
    )
    result = await routes_ingest.ingestion_status("old", None)
    assert result.local_status == "unknown"
    remote.track_status.return_value = {"total_count": 1, "status_summary": {"processed": 1}}
    result = await routes_ingest.ingestion_status("old", None)
    assert result.local_status == "completed"
