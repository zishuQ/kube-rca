from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cloud_diag.config import AppSettings
from cloud_diag.main import create_app


def test_protected_api_requires_constant_scope_key(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[2]
    app = create_app(
        AppSettings(
            database_path=tmp_path / "api.sqlite3",
            terminology_path=project_root / "configs" / "terminology.yaml",
            api_key="test-key",
        )
    )
    payload = [{"gold": ["a"], "ranked": ["a"]}]
    with TestClient(app) as client:
        unauthorized = client.post("/api/v1/evaluation/retrieval", json=payload)
        authorized = client.post(
            "/api/v1/evaluation/retrieval",
            json=payload,
            headers={"X-API-Key": "test-key"},
        )
    assert unauthorized.status_code == 401
    assert authorized.status_code == 200
    assert authorized.json()["recall_at_5"] == 1.0

