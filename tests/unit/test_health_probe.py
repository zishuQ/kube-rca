from __future__ import annotations

import json

import httpx
from pytest import raises

from cloud_diag.clients.lightrag import LightRAGClient, LightRAGError
from cloud_diag.config import LightRAGSettings


async def test_embedding_probe_uses_generation_free_naive_query() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/query/data"
        payload = json.loads(request.content)
        assert payload["mode"] == "naive"
        assert payload["top_k"] == 1
        assert payload["chunk_top_k"] == 1
        assert payload["enable_rerank"] is False
        assert payload["hl_keywords"] == ["Kubernetes"]
        assert payload["ll_keywords"] == ["readiness"]
        return httpx.Response(200, json={"status": "success", "data": {}})

    client = LightRAGClient(
        LightRAGSettings(base_url="http://lightrag.test"),
        httpx.MockTransport(handler),
    )
    await client.probe_embedding()
    await client.close()


async def test_embedding_probe_fails_closed_on_non_success_status() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "failed", "data": {}})

    client = LightRAGClient(
        LightRAGSettings(base_url="http://lightrag.test"),
        httpx.MockTransport(handler),
    )
    with raises(LightRAGError, match="embedding probe"):
        await client.probe_embedding()
    await client.close()
