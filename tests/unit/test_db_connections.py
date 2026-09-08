from __future__ import annotations

import inspect
import os

import pytest

from cloud_diag.db.connection import Database


def test_a33_helpers_close_owned_connections() -> None:
    fetch_one = inspect.getsource(Database.fetch_one)
    fetch_all = inspect.getsource(Database.fetch_all)
    execute = inspect.getsource(Database.execute)
    transaction = inspect.getsource(Database.transaction)
    close = inspect.getsource(Database.close)
    assert "async with self.engine.connect()" in fetch_one
    assert "async with self.engine.connect()" in fetch_all
    assert "async with self.engine.begin()" in execute
    assert "async with self.engine.begin()" in transaction
    assert "engine.dispose" in close


@pytest.mark.asyncio
async def test_a34_transaction_commit_and_rollback() -> None:
    url = os.getenv("CLOUD_DIAG_TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("CLOUD_DIAG_TEST_DATABASE_URL is not configured")
    database = Database(url)
    insert_sql = """
        INSERT INTO evaluation_runs(id, dataset_hash, config_hash, metrics_json)
        VALUES (:id, 'conn', 'conn', CAST('{}' AS jsonb))
    """
    ok_id = "conn_ok_" + os.urandom(4).hex()
    bad_id = "conn_bad_" + os.urandom(4).hex()
    try:
        async with database.transaction() as connection:
            await database.execute(insert_sql, {"id": ok_id}, connection=connection)
        kept = await database.fetch_one(
            "SELECT count(*) AS count FROM evaluation_runs WHERE id=:id", {"id": ok_id}
        )
        assert kept and kept["count"] == 1
        with pytest.raises(RuntimeError):
            async with database.transaction() as connection:
                await database.execute(insert_sql, {"id": bad_id}, connection=connection)
                raise RuntimeError("force rollback")
        rolled = await database.fetch_one(
            "SELECT count(*) AS count FROM evaluation_runs WHERE id=:id", {"id": bad_id}
        )
        assert rolled and rolled["count"] == 0
    finally:
        await database.execute("DELETE FROM evaluation_runs WHERE id = :id", {"id": ok_id})
        await database.close()
