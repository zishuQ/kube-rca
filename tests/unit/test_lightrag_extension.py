from __future__ import annotations

from collections.abc import Awaitable, Callable

from cloud_native_lightrag_ext import api
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest import MonkeyPatch, raises


class StubRag:
    workspace = "cloud-native-test"
    kv_storage = "PGKVStorage"
    doc_status_storage = "PGDocStatusStorage"
    vector_storage = "QdrantVectorDBStorage"
    graph_storage = "Neo4JStorage"

    def __init__(
        self, *, nodes: int = 3, relations: int = 2, graph_error: Exception | None = None
    ) -> None:
        self._nodes = nodes
        self._relations = relations
        self._graph_error = graph_error
        self._status: dict[str, object] = {
            "kg_extractor": "llm",
            "description_reducer": "llm",
            "generation_enabled": True,
        }

    def register_extraction_strategy(self, name: str, strategy: object) -> None:
        assert callable(strategy)
        self._status["kg_extractor"] = name

    def register_description_reducer(self, name: str, reducer: object) -> None:
        assert callable(reducer)
        self._status["description_reducer"] = name

    def disable_llm_generation(self) -> None:
        self._status["generation_enabled"] = False

    def get_kg_strategy_status(self) -> dict[str, object]:
        return dict(self._status)

    async def get_graph_statistics(self) -> dict[str, int]:
        if self._graph_error is not None:
            raise self._graph_error
        return {"node_count": self._nodes, "relation_count": self._relations}


async def allow_request() -> None:
    return None


def _configure_pinned_runtime(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("LIGHTRAG_UPSTREAM_COMMIT", api.UPSTREAM_COMMIT)
    monkeypatch.setenv("LIGHTRAG_KG_EXTRACTOR", "spacy_rules")
    monkeypatch.setenv("LIGHTRAG_DESCRIPTION_REDUCER", "deterministic")
    monkeypatch.setenv("LIGHTRAG_GENERATION_ENABLED", "false")
    monkeypatch.setattr(api, "runtime_lightrag_version", lambda: api.UPSTREAM_VERSION)


def test_native_extension_exposes_deterministic_graph_contract(
    monkeypatch: MonkeyPatch,
) -> None:
    _configure_pinned_runtime(monkeypatch)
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
    assert payload["lightrag_version"] == api.UPSTREAM_VERSION
    assert payload["lightrag_commit"] == api.UPSTREAM_COMMIT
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
    assert payload["entity_count"] == 3
    assert payload["relationship_count"] == 2
    assert payload["core_indexing_overridden"] is False
    assert payload["core_retrieval_overridden"] is False
    assert ready.status_code == 200


def test_native_extension_rejects_mismatched_source(monkeypatch: MonkeyPatch) -> None:
    _configure_pinned_runtime(monkeypatch)
    monkeypatch.setenv("LIGHTRAG_UPSTREAM_COMMIT", "wrong-commit")
    rag = StubRag()
    api.install_native_kg(rag)
    app = FastAPI()
    app.include_router(api.create_router(rag, allow_request))

    with TestClient(app) as client:
        response = client.get("/cloud-native/v1/ready")

    assert response.status_code == 503


def test_native_extension_rejects_empty_graph(monkeypatch: MonkeyPatch) -> None:
    _configure_pinned_runtime(monkeypatch)
    rag = StubRag(nodes=1, relations=0)
    api.install_native_kg(rag)
    app = FastAPI()
    app.include_router(api.create_router(rag, allow_request))

    with TestClient(app) as client:
        capabilities = client.get("/cloud-native/v1/capabilities")
        ready = client.get("/cloud-native/v1/ready")

    assert capabilities.status_code == 200
    assert capabilities.json()["graph_ready"] is False
    assert ready.status_code == 503
    assert ready.json()["detail"] == "GRAPH_NOT_READY"


def test_native_extension_rejects_non_native_runtime_contract(
    monkeypatch: MonkeyPatch,
) -> None:
    _configure_pinned_runtime(monkeypatch)
    rag = StubRag()
    api.install_native_kg(rag)
    rag.vector_storage = "UnexpectedVectorStorage"
    app = FastAPI()
    app.include_router(api.create_router(rag, allow_request))

    with TestClient(app) as client:
        ready = client.get("/cloud-native/v1/ready")

    assert ready.status_code == 503
    assert ready.json()["detail"] == "NATIVE_KG_CONFIGURATION_INVALID"


def test_native_extension_never_hides_a_graph_failure(monkeypatch: MonkeyPatch) -> None:
    _configure_pinned_runtime(monkeypatch)
    rag = StubRag(graph_error=RuntimeError("neo4j unavailable"))
    api.install_native_kg(rag)
    app = FastAPI()
    app.include_router(api.create_router(rag, allow_request))

    with TestClient(app) as client:
        capabilities = client.get("/cloud-native/v1/capabilities")
        ready = client.get("/cloud-native/v1/ready")

    assert capabilities.status_code == 503
    assert ready.status_code == 503
    assert capabilities.json()["detail"].startswith("GRAPH_UNAVAILABLE:")
    assert ready.json()["detail"].startswith("GRAPH_UNAVAILABLE:")


def test_native_extension_rejects_generation_or_unsupported_strategy(
    monkeypatch: MonkeyPatch,
) -> None:
    _configure_pinned_runtime(monkeypatch)
    monkeypatch.setenv("LIGHTRAG_GENERATION_ENABLED", "true")
    with raises(RuntimeError, match="generation"):
        api.install_native_kg(StubRag())

    monkeypatch.setenv("LIGHTRAG_GENERATION_ENABLED", "false")
    monkeypatch.setenv("LIGHTRAG_KG_EXTRACTOR", "llm")
    with raises(RuntimeError, match="KG_EXTRACTOR"):
        api.install_native_kg(StubRag())
