from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from importlib.metadata import PackageNotFoundError, version
from inspect import isawaitable
from typing import Any, cast

from cloud_native_kg_rules import (
    deterministic_description_reducer,
    spacy_rules_extraction_strategy,
)
from fastapi import APIRouter, Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

EXTENSION_VERSION = "0.2.0"
UPSTREAM_VERSION = "1.5.5"
UPSTREAM_COMMIT = "22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc"
AuthDependency = Callable[..., Any]

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})
_EXTRACTION_STRATEGY = "spacy_rules"
_DESCRIPTION_REDUCER = "deterministic"
_REQUIRED_STORAGE_BACKENDS = {
    "kv": "PGKVStorage",
    "doc_status": "PGDocStatusStorage",
    "vector": "QdrantVectorDBStorage",
    "graph": "Neo4JStorage",
}


class ContractPaths(BaseModel):
    model_config = ConfigDict(frozen=True)

    insert_texts: str = "/documents/texts"
    track_status: str = "/documents/track_status/{track_id}"
    query_data: str = "/query/data"


class CloudNativeCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    extension: str = "cloud-native-lightrag"
    extension_version: str
    lightrag_version: str
    lightrag_commit: str
    workspace: str
    source_build: bool = True
    core_indexing_overridden: bool = False
    core_retrieval_overridden: bool = False
    kg_extractor: str
    description_reducer: str
    generation_enabled: bool
    storage_backends: dict[str, str] = Field(default_factory=dict)
    graph_ready: bool
    entity_count: int = 0
    relationship_count: int = 0
    retrieval_modes: tuple[str, ...]
    chunk_strategies: tuple[str, ...]
    contracts: ContractPaths


def _configured_name(environment_key: str, default: str) -> str:
    value = os.getenv(environment_key, default).strip().lower()
    if not value:
        raise RuntimeError(f"{environment_key} must be configured")
    return value


def _configured_generation_enabled() -> bool:
    raw = os.getenv("LIGHTRAG_GENERATION_ENABLED", "false").strip().lower()
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    raise RuntimeError(
        "LIGHTRAG_GENERATION_ENABLED must be one of true/false, 1/0, yes/no, or on/off"
    )


def _require_method(rag: Any, name: str) -> Callable[..., Any]:
    method = getattr(rag, name, None)
    if not callable(method):
        raise RuntimeError(
            f"Pinned LightRAG does not expose required native API {name}(); "
            "apply the cloud-native LightRAG strategy patch"
        )
    return cast(Callable[..., Any], method)


def install_native_kg(rag: Any) -> None:
    """Install the deterministic extraction/reduction contract on a LightRAG instance.

    The extension owns this configuration at startup.  LightRAG's public hooks
    keep the ordinary chunk/status/vector/graph pipeline intact while replacing
    only the generative extraction and merge steps.
    """

    extractor = _configured_name("LIGHTRAG_KG_EXTRACTOR", _EXTRACTION_STRATEGY)
    reducer = _configured_name("LIGHTRAG_DESCRIPTION_REDUCER", _DESCRIPTION_REDUCER)
    if extractor != _EXTRACTION_STRATEGY:
        raise RuntimeError(
            f"Unsupported LIGHTRAG_KG_EXTRACTOR={extractor!r}; "
            f"only {_EXTRACTION_STRATEGY!r} is installed"
        )
    if reducer != _DESCRIPTION_REDUCER:
        raise RuntimeError(
            f"Unsupported LIGHTRAG_DESCRIPTION_REDUCER={reducer!r}; "
            f"only {_DESCRIPTION_REDUCER!r} is installed"
        )
    if _configured_generation_enabled():
        raise RuntimeError(
            "LIGHTRAG_GENERATION_ENABLED=true is forbidden; "
            "LightRAG generation is disabled for this deployment"
        )

    register_extractor = _require_method(rag, "register_extraction_strategy")
    register_reducer = _require_method(rag, "register_description_reducer")
    disable_generation = _require_method(rag, "disable_llm_generation")
    register_extractor(_EXTRACTION_STRATEGY, spacy_rules_extraction_strategy)
    register_reducer(_DESCRIPTION_REDUCER, deterministic_description_reducer)
    disable_generation()

    # Verify the state that will be exposed to clients.  This catches a
    # partially applied vendor patch during image startup rather than allowing
    # a silently generative or untyped ingestion process to run.
    status_reader = _require_method(rag, "get_kg_strategy_status")
    strategy_status = status_reader()
    if not isinstance(strategy_status, Mapping):
        raise RuntimeError("LightRAG strategy status must be a mapping")
    if strategy_status.get("kg_extractor") != _EXTRACTION_STRATEGY:
        raise RuntimeError("LightRAG did not activate the spacy_rules extractor")
    if strategy_status.get("description_reducer") != _DESCRIPTION_REDUCER:
        raise RuntimeError("LightRAG did not activate the deterministic reducer")
    if bool(strategy_status.get("generation_enabled", True)):
        raise RuntimeError("LightRAG generation remained enabled after startup")


def _strategy_status(rag: Any) -> Mapping[str, Any]:
    reader = _require_method(rag, "get_kg_strategy_status")
    result = reader()
    if not isinstance(result, Mapping):
        raise RuntimeError("LightRAG strategy status must be a mapping")
    return result


def _storage_backend_name(rag: Any, attribute: str) -> str:
    value = getattr(rag, attribute, None)
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, type):
        return value.__name__
    if value is None:
        return "unknown"
    return type(value).__name__


def _storage_backends(rag: Any) -> dict[str, str]:
    return {
        "kv": _storage_backend_name(rag, "kv_storage"),
        "doc_status": _storage_backend_name(rag, "doc_status_storage"),
        "vector": _storage_backend_name(rag, "vector_storage"),
        "graph": _storage_backend_name(rag, "graph_storage"),
    }


def _has_native_runtime_contract(capabilities: CloudNativeCapabilities) -> bool:
    return (
        capabilities.kg_extractor == _EXTRACTION_STRATEGY
        and capabilities.description_reducer == _DESCRIPTION_REDUCER
        and not capabilities.generation_enabled
        and capabilities.storage_backends == _REQUIRED_STORAGE_BACKENDS
    )


def _graph_counts(graph_statistics: Mapping[str, Any] | None) -> tuple[int, int]:
    if graph_statistics is None:
        return 0, 0
    raw_nodes = graph_statistics.get("node_count", graph_statistics.get("entity_count", 0))
    raw_relations = graph_statistics.get(
        "relation_count", graph_statistics.get("relationship_count", 0)
    )
    try:
        nodes = int(raw_nodes)
        relations = int(raw_relations)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("LightRAG graph statistics must contain integer counts") from exc
    if nodes < 0 or relations < 0:
        raise RuntimeError("LightRAG graph statistics cannot be negative")
    return nodes, relations


async def _read_graph_statistics(rag: Any) -> tuple[int, int]:
    reader = _require_method(rag, "get_graph_statistics")
    result = reader()
    if isawaitable(result):
        result = await result
    if not isinstance(result, Mapping):
        raise RuntimeError("LightRAG graph statistics must be a mapping")
    return _graph_counts(result)


def runtime_lightrag_version() -> str:
    try:
        return version("lightrag-hku")
    except PackageNotFoundError:
        return "not-installed"


def build_capabilities(
    rag: Any,
    *,
    graph_statistics: Mapping[str, Any] | None = None,
) -> CloudNativeCapabilities:
    """Build the stable capability payload for the extension and app clients."""

    strategy_status = _strategy_status(rag)
    entity_count, relationship_count = _graph_counts(graph_statistics)
    generation_enabled = bool(strategy_status.get("generation_enabled", True))
    return CloudNativeCapabilities(
        extension_version=EXTENSION_VERSION,
        lightrag_version=runtime_lightrag_version(),
        lightrag_commit=os.getenv("LIGHTRAG_UPSTREAM_COMMIT", "unknown"),
        workspace=str(getattr(rag, "workspace", "unknown")),
        kg_extractor=str(strategy_status.get("kg_extractor", "unknown")),
        description_reducer=str(strategy_status.get("description_reducer", "unknown")),
        generation_enabled=generation_enabled,
        storage_backends=_storage_backends(rag),
        graph_ready=entity_count > 0 and relationship_count > 0,
        entity_count=entity_count,
        relationship_count=relationship_count,
        retrieval_modes=("local", "global", "hybrid", "naive", "mix"),
        chunk_strategies=(
            "token_size",
            "recursive_character",
            "semantic_vector",
            "paragraph_semantic",
        ),
        contracts=ContractPaths(),
    )


def create_router(rag: Any, auth_dependency: AuthDependency) -> APIRouter:
    router = APIRouter(
        prefix="/cloud-native/v1",
        tags=["cloud-native-extension"],
        dependencies=[Depends(auth_dependency)],
    )

    @router.get("/capabilities", response_model=CloudNativeCapabilities)
    async def capabilities() -> CloudNativeCapabilities:
        try:
            entity_count, relationship_count = await _read_graph_statistics(rag)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"GRAPH_UNAVAILABLE: {exc}",
            ) from exc
        return build_capabilities(
            rag,
            graph_statistics={
                "node_count": entity_count,
                "relation_count": relationship_count,
            },
        )

    @router.get("/ready")
    async def ready() -> dict[str, str]:
        try:
            entity_count, relationship_count = await _read_graph_statistics(rag)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"GRAPH_UNAVAILABLE: {exc}",
            ) from exc
        capabilities_payload = build_capabilities(
            rag,
            graph_statistics={
                "node_count": entity_count,
                "relation_count": relationship_count,
            },
        )
        if (
            capabilities_payload.lightrag_version != UPSTREAM_VERSION
            or capabilities_payload.lightrag_commit != UPSTREAM_COMMIT
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="LightRAG source version does not match the cloud-native extension",
            )
        if not _has_native_runtime_contract(capabilities_payload):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="NATIVE_KG_CONFIGURATION_INVALID",
            )
        if not capabilities_payload.graph_ready:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GRAPH_NOT_READY",
            )
        return {
            "status": "ready",
            "lightrag_version": capabilities_payload.lightrag_version,
            "lightrag_commit": capabilities_payload.lightrag_commit,
            "extension_version": EXTENSION_VERSION,
            "entity_count": str(capabilities_payload.entity_count),
            "relationship_count": str(capabilities_payload.relationship_count),
        }

    return router


def register(
    *,
    app: FastAPI,
    rag: Any,
    doc_manager: Any,
    api_key: str | None,
    auth_dependency: AuthDependency,
) -> None:
    """Register native endpoints and install the deterministic KG contract."""

    del doc_manager, api_key
    install_native_kg(rag)
    app.include_router(create_router(rag, auth_dependency))
