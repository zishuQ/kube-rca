from __future__ import annotations

import os

import httpx
import pytest


def _runtime() -> tuple[str, str]:
    base_url = os.getenv("LIGHTRAG_TEST_BASE_URL", "").rstrip("/")
    api_key = os.getenv("LIGHTRAG_TEST_API_KEY", "")
    if not base_url or not api_key:
        pytest.skip("LIGHTRAG_TEST_BASE_URL and LIGHTRAG_TEST_API_KEY are not configured")
    return base_url, api_key


async def test_live_lightrag_native_capabilities_are_fail_closed() -> None:
    base_url, api_key = _runtime()
    async with httpx.AsyncClient(
        base_url=base_url,
        headers={"X-API-Key": api_key},
        timeout=30,
        trust_env=False,
    ) as client:
        response = await client.get("/cloud-native/v1/capabilities")
    response.raise_for_status()
    payload = response.json()

    assert payload["kg_extractor"] == "spacy_rules"
    assert payload["description_reducer"] == "deterministic"
    assert payload["generation_enabled"] is False
    assert payload["storage_backends"] == {
        "kv": "PGKVStorage",
        "doc_status": "PGDocStatusStorage",
        "vector": "QdrantVectorDBStorage",
        "graph": "Neo4JStorage",
    }
    assert payload["graph_ready"] is True
    assert payload["entity_count"] > 0
    assert payload["relationship_count"] > 0


@pytest.mark.parametrize("mode", ["local", "global", "hybrid", "mix", "naive"])
async def test_live_query_data_returns_native_mode_without_generation(mode: str) -> None:
    base_url, api_key = _runtime()
    async with httpx.AsyncClient(
        base_url=base_url,
        headers={"X-API-Key": api_key},
        timeout=180,
        trust_env=False,
    ) as client:
        response = await client.post(
            "/query/data",
            json={
                "query": "Kubernetes Pod OOMKilled memory limit diagnosis",
                "mode": mode,
                "top_k": 10,
                "chunk_top_k": 10,
                "enable_rerank": False,
                "include_references": True,
                "include_chunk_content": True,
                "hl_keywords": ["Kubernetes", "resource pressure"],
                "ll_keywords": ["Pod", "OOMKilled", "memory limit"],
            },
        )
    response.raise_for_status()
    payload = response.json()
    assert payload["status"] == "success"
    data = payload["data"]
    assert data["chunks"]
    assert all(item.get("chunk_id") and item.get("file_path") for item in data["chunks"])
    assert data["references"]

    if mode == "naive":
        return
    assert data["entities"]
    assert data["relationships"]
    assert all(
        _real_provenance(item.get("source_id"))
        and _real_provenance(item.get("file_path"))
        for item in [*data["entities"], *data["relationships"]]
    )


def _real_provenance(raw: object) -> list[str]:
    return [
        part
        for part in str(raw or "").split("<SEP>")
        if part
        and not (part.startswith("...") and part.endswith(("(KEEP Old)", "(FIFO)")))
    ]
