from __future__ import annotations

from collections.abc import Awaitable, Callable

from cloud_native_lightrag_ext import api
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest import MonkeyPatch


class StubRag:
    workspace = "cloud-native-test"

    async def apipeline_enqueue_documents(
        self, *args: object, **kwargs: object
    ) -> dict[str, object]:
        return {"args": args, **kwargs}


async def allow_request() -> None:
    return None


def test_native_extension_exposes_pinned_capability_contract(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("LIGHTRAG_UPSTREAM_COMMIT", api.UPSTREAM_COMMIT)
    monkeypatch.setattr(api, "runtime_lightrag_version", lambda: api.UPSTREAM_VERSION)
    app = FastAPI()
    auth: Callable[..., Awaitable[None]] = allow_request
    api.register(
        app=app,
        rag=StubRag(),
        doc_manager=object(),
        api_key="test-key",
        auth_dependency=auth,
    )

    with TestClient(app) as client:
        capabilities = client.get("/cloud-native/v1/capabilities")
        ready = client.get("/cloud-native/v1/ready")

    assert capabilities.status_code == 200
    payload = capabilities.json()
    assert payload["lightrag_version"] == "1.5.5"
    assert payload["lightrag_commit"] == api.UPSTREAM_COMMIT
    assert payload["core_indexing_overridden"] is False
    assert payload["core_retrieval_overridden"] is False
    assert ready.status_code == 200


def test_native_extension_rejects_mismatched_source(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("LIGHTRAG_UPSTREAM_COMMIT", "wrong-commit")
    monkeypatch.setattr(api, "runtime_lightrag_version", lambda: api.UPSTREAM_VERSION)
    app = FastAPI()
    app.include_router(api.create_router(StubRag(), allow_request))

    with TestClient(app) as client:
        response = client.get("/cloud-native/v1/ready")

    assert response.status_code == 503


async def test_vector_only_extension_forces_kg_skip_on_every_enqueue(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("LIGHTRAG_SKIP_KG", "true")
    rag = StubRag()
    api.install_vector_only_ingestion(rag)

    first = await rag.apipeline_enqueue_documents("text", process_options="R")
    second = await rag.apipeline_enqueue_documents(
        ["text-a", "text-b"], process_options=["F!", "V"]
    )
    third = await rag.apipeline_enqueue_documents("text")

    assert first["process_options"] == "R!"
    assert second["process_options"] == ["F!", "V!"]
    assert third["process_options"] == "!"


async def test_vector_only_extension_leaves_enqueue_unchanged_when_disabled(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("LIGHTRAG_SKIP_KG", "false")
    rag = StubRag()
    api.install_vector_only_ingestion(rag)

    assert not getattr(rag, "_cloud_native_vector_only", False)
