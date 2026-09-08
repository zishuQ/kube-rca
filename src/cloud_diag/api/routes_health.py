from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status

from cloud_diag import __version__
from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    container = get_container(request)
    database_status = "error"
    try:
        if await container.database.ping():
            database_status = "ok"
    except Exception:
        pass
    lightrag_status = "unavailable"
    qdrant_status = "unknown"
    neo4j_status = "unknown"
    embedding_status = "unknown"
    graph_ready = False
    reranker_status = "disabled"
    try:
        async with asyncio.timeout(2):
            payload = await container.lightrag.health()
        lightrag_status = str(payload.get("status", "ok"))
        components = payload.get("components")
        if isinstance(components, dict):
            qdrant_status = _component_status(components.get("qdrant"))
            neo4j_status = _component_status(components.get("neo4j"))
            embedding_status = _component_status(components.get("embedding"))
        capabilities = await container.lightrag.capabilities()
        graph_ready = capabilities.graph_ready
        qdrant_status = _capability_status(qdrant_status, capabilities, "qdrant")
        neo4j_status = _capability_status(neo4j_status, capabilities, "neo4j")
    except Exception:
        pass
    if container.settings.reranker.enabled:
        try:
            async with asyncio.timeout(container.settings.reranker.timeout_seconds + 0.5):
                reranker_status = "ok" if await container.reranker_client.probe() else "error"
        except Exception:
            reranker_status = "error"
    if lightrag_status != "unavailable":
        try:
            async with asyncio.timeout(10):
                await container.lightrag.probe_embedding()
            embedding_status = "ok"
            if qdrant_status == "unknown":
                qdrant_status = "ok"
        except Exception:
            embedding_status = "error"
    provider_status = (
        "configured"
        if any(
            provider.configured
            for provider in container.settings.model_gateway.providers.values()
        )
        else "not_configured"
    )
    healthy = (
        database_status == "ok"
        and lightrag_status != "unavailable"
        and graph_ready
        and qdrant_status != "error"
        and neo4j_status != "error"
        and embedding_status == "ok"
    )
    return HealthResponse(
        status="ok" if healthy else "degraded",
        database=database_status,
        lightrag=lightrag_status,
        version=__version__,
        postgres=database_status,
        qdrant=qdrant_status,
        neo4j=neo4j_status,
        embedding=embedding_status,
        provider=provider_status,
        graph_ready=graph_ready,
        reranker=reranker_status,
    )


@router.get("/ready", dependencies=[Depends(require_api_key)])
async def ready(request: Request) -> dict[str, str]:
    container = get_container(request)
    if not await container.database.ping():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="POSTGRES_UNAVAILABLE",
        )
    await container.lightrag.health()
    capabilities = await container.lightrag.verify_compatibility()
    if capabilities is None or not capabilities.graph_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GRAPH_NOT_READY",
        )
    try:
        async with asyncio.timeout(10):
            await container.lightrag.probe_embedding()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="EMBEDDING_UNAVAILABLE",
        ) from exc
    response = {"status": "ready"}
    response["lightrag_version"] = capabilities.lightrag_version
    response["lightrag_commit"] = capabilities.lightrag_commit
    response["extension_version"] = capabilities.extension_version
    response["entity_count"] = str(capabilities.entity_count)
    response["relationship_count"] = str(capabilities.relationship_count)
    return response


def _component_status(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("status")
    if isinstance(value, bool):
        return "ok" if value else "error"
    if isinstance(value, str):
        return value.lower()
    return "unknown"


def _capability_status(current: str, capabilities: object, backend: str) -> str:
    if current != "unknown":
        return current
    storage = getattr(capabilities, "storage_backends", {})
    if isinstance(storage, dict) and storage.get("vector" if backend == "qdrant" else "graph"):
        return "ok"
    return current
