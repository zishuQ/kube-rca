from __future__ import annotations

from pathlib import Path

import pytest

from cloud_diag.db.connection import Database


@pytest.fixture
def database(tmp_path: Path) -> Database:
    value = Database(tmp_path / "test.sqlite3")
    value.migrate()
    return value

