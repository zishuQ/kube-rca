from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

from cloud_diag.config import (
    AppSettings,
    LightRAGSettings,
    ModelGatewaySettings,
    PlannerSettings,
    ProviderSettings,
)
from cloud_diag.main import create_app


def _runtime() -> tuple[str, str, str, str]:
    database_url = os.getenv("CLOUD_DIAG_TEST_DATABASE_URL", "")
    checkpoint_url = os.getenv("CLOUD_DIAG_TEST_CHECKPOINT_DATABASE_URL", "")
    lightrag_url = os.getenv("LIGHTRAG_TEST_BASE_URL", "").rstrip("/")
    lightrag_key = os.getenv("LIGHTRAG_TEST_API_KEY", "")
    if not all((database_url, checkpoint_url, lightrag_url, lightrag_key)):
        pytest.skip("PostgreSQL and LightRAG live runtime variables are not configured")
    return database_url, checkpoint_url, lightrag_url, lightrag_key


async def test_live_api_auth_fast_dual_retrieval_and_persisted_contract() -> None:
    database_url, checkpoint_url, lightrag_url, lightrag_key = _runtime()
    root = Path(__file__).resolve().parents[2]
    api_key = "live-application-contract-key"
    settings = AppSettings(
        database_url=database_url,
        checkpoint_database_url=checkpoint_url,
        terminology_path=root / "configs/terminology.yaml",
        api_key=api_key,
        lightrag=LightRAGSettings(
            base_url=lightrag_url,
            api_key=lightrag_key,
            timeout_seconds=60,
        ),
        model_gateway=ModelGatewaySettings(
            providers={
                "contract": ProviderSettings(
                    base_url="https://provider.invalid/v1",
                    api_key="provider-secret-canary",
                )
            }
        ),
        planner=PlannerSettings(fast_timeout_ms=10_000),
    )
    app = create_app(settings)
    run_id = ""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            timeout=120,
            trust_env=False,
        ) as client:
            unauthorized = await client.post(
                "/api/v1/diagnoses",
                json={"question": "Why was this Kubernetes Pod OOMKilled?"},
            )
            assert unauthorized.status_code == 401

            providers_unauthorized = await client.get("/api/v1/providers")
            assert providers_unauthorized.status_code == 401
            providers = await client.get(
                "/api/v1/providers", headers={"X-API-Key": api_key}
            )
            providers.raise_for_status()
            assert "legacy_mode" not in providers.json()
            assert providers.json()["providers"][0]["has_api_key"] is True
            assert "provider-secret-canary" not in providers.text

            response = await client.post(
                "/api/v1/diagnoses",
                headers={"X-API-Key": api_key},
                json={
                    "question": "Why was this Kubernetes Pod OOMKilled?",
                    "force_depth": "fast",
                },
            )
            response.raise_for_status()
            payload = response.json()
            run_id = payload["run_id"]
            assert {
                "run_id",
                "route",
                "variants",
                "answer",
                "evidence_graph",
                "retrieved_section_ids",
                "retrieval_trace",
                "planner_trace",
                "model_trace",
                "elapsed_ms",
            } <= payload.keys()
            assert payload["route"]["depth"] == "fast"
            assert payload["retrieved_section_ids"]
            assert payload["answer"]["citations"]
            assert all(item["high_level_keywords"] for item in payload["variants"])
            assert all(item["low_level_keywords"] for item in payload["variants"])
            actions = {item["action"] for item in payload["retrieval_trace"]}
            assert "SEARCH_BM25" in actions
            assert "SEARCH_LIGHTRAG_MIX" in actions

            persisted = await client.get(
                f"/api/v1/diagnoses/{run_id}", headers={"X-API-Key": api_key}
            )
            persisted.raise_for_status()
            assert persisted.json()["run"]["status"] == "completed"
            assert persisted.json()["claims"]
            assert persisted.json()["citations"]

        if run_id:
            await app.state.container.database.execute(
                "DELETE FROM query_runs WHERE id = :run_id", {"run_id": run_id}
            )
