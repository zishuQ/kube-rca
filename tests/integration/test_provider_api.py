from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cloud_diag.config import (
    AppSettings,
    ModelGatewaySettings,
    ModelRoleSettings,
    ModelTarget,
    ProviderSettings,
)
from cloud_diag.main import create_app


def test_provider_catalog_is_redacted_and_protected(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[2]
    settings = AppSettings(
        database_path=tmp_path / "provider-api.sqlite3",
        terminology_path=project_root / "configs" / "terminology.yaml",
        api_key="application-key",
        model_gateway=ModelGatewaySettings(
            providers={
                "openai": ProviderSettings(
                    adapter="openai_responses",
                    base_url="https://api.openai.com/v1",
                    api_key="provider-secret",
                    timeout_seconds=None,
                )
            },
            roles={
                "answer": ModelRoleSettings(
                    targets=[ModelTarget(provider="openai", model="gpt-5.6-terra")]
                )
            },
        ),
    )
    with TestClient(create_app(settings)) as client:
        unauthorized = client.get("/api/v1/providers")
        response = client.get(
            "/api/v1/providers", headers={"X-API-Key": "application-key"}
        )
    assert unauthorized.status_code == 401
    assert response.status_code == 200
    assert response.json()["providers"][0]["has_api_key"] is True
    assert response.json()["providers"][0]["timeout_seconds"] is None
    assert "provider-secret" not in response.text
