from __future__ import annotations

import os
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict

EXTENSION_VERSION = "0.2.0"
UPSTREAM_VERSION = "1.5.5"
UPSTREAM_COMMIT = "22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc"
AuthDependency = Callable[..., Any]
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})


def vector_only_enabled() -> bool:
    """Return whether ingestion must skip LightRAG KG extraction."""

    return os.getenv("LIGHTRAG_SKIP_KG", "false").strip().lower() in _TRUE_VALUES


def force_skip_kg(process_options: Any) -> Any:
    """Add LightRAG's ``!`` KG-skip marker without changing chunk selectors."""

    if isinstance(process_options, list):
        return [force_skip_kg(option) for option in process_options]
    raw = "" if process_options is None else str(process_options)
    return raw if "!" in raw else f"{raw}!"


def install_vector_only_ingestion(rag: Any) -> None:
    """Guard every enqueue path when vector-only ingestion is enabled.

    The REST text and file routes both eventually call
    ``rag.apipeline_enqueue_documents``. Wrapping that single instance method
    keeps behavior consistent for REST, scans, and SDK callers while the
    pinned upstream source remains untouched.
    """

    if not vector_only_enabled() or getattr(rag, "_cloud_native_vector_only", False):
        return
    original = getattr(rag, "apipeline_enqueue_documents", None)
    if not callable(original):
        raise RuntimeError(
            "Vector-only ingestion is enabled, but LightRAG does not expose "
            "apipeline_enqueue_documents"
        )

    async def enqueue_with_vector_only(*args: Any, **kwargs: Any) -> Any:
        # ``process_options`` is normally keyworded by the REST pipeline, but
        # support the upstream positional signature for direct SDK callers.
        if "process_options" in kwargs:
            kwargs["process_options"] = force_skip_kg(kwargs["process_options"])
        elif len(args) > 6:
            mutable_args = list(args)
            mutable_args[6] = force_skip_kg(mutable_args[6])
            args = tuple(mutable_args)
        else:
            kwargs["process_options"] = "!"
        return await original(*args, **kwargs)

    rag.apipeline_enqueue_documents = enqueue_with_vector_only
    rag._cloud_native_vector_only = True


class ContractPaths(BaseModel):
    model_config = ConfigDict(frozen=True)

    insert_texts: str = "/documents/texts"
    track_status: str = "/documents/track_status/{track_id}"
    query_data: str = "/query/data"
    query: str = "/query"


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
    vector_only_ingestion: bool = False
    retrieval_modes: tuple[str, ...]
    chunk_strategies: tuple[str, ...]
    contracts: ContractPaths


def runtime_lightrag_version() -> str:
    try:
        return version("lightrag-hku")
    except PackageNotFoundError:
        return "not-installed"


def build_capabilities(rag: Any) -> CloudNativeCapabilities:
    return CloudNativeCapabilities(
        extension_version=EXTENSION_VERSION,
        lightrag_version=runtime_lightrag_version(),
        lightrag_commit=os.getenv("LIGHTRAG_UPSTREAM_COMMIT", "unknown"),
        workspace=str(getattr(rag, "workspace", "unknown")),
        vector_only_ingestion=vector_only_enabled(),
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
        return build_capabilities(rag)

    @router.get("/ready")
    async def ready() -> dict[str, str]:
        capabilities_payload = build_capabilities(rag)
        if (
            capabilities_payload.lightrag_version != UPSTREAM_VERSION
            or capabilities_payload.lightrag_commit != UPSTREAM_COMMIT
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="LightRAG source version does not match the cloud-native extension",
            )
        return {
            "status": "ready",
            "lightrag_version": capabilities_payload.lightrag_version,
            "lightrag_commit": capabilities_payload.lightrag_commit,
            "extension_version": EXTENSION_VERSION,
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
    """Register native endpoints without replacing LightRAG core behavior."""

    del doc_manager, api_key
    install_vector_only_ingestion(rag)
    app.include_router(create_router(rag, auth_dependency))
