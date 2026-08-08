from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request

from cloud_diag import __version__
from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    container = get_container(request)
    database_status = "ok"
    try:
        row = container.database.fetch_one("SELECT 1 AS ok")
        if not row or row["ok"] != 1:
            database_status = "error"
    except Exception:
        database_status = "error"
    lightrag_status = "unavailable"
    try:
        async with asyncio.timeout(2):
            payload = await container.lightrag.health()
        lightrag_status = str(payload.get("status", "ok"))
    except Exception:
        lightrag_status = "unavailable"
    status = "ok" if database_status == "ok" and lightrag_status != "unavailable" else "degraded"
    return HealthResponse(
        status=status,
        database=database_status,
        lightrag=lightrag_status,
        version=__version__,
    )


@router.get("/ready", dependencies=[Depends(require_api_key)])
async def ready(request: Request) -> dict[str, str]:
    container = get_container(request)
    container.database.fetch_one("SELECT 1")
    await container.lightrag.health()
    capabilities = await container.lightrag.verify_compatibility()
    response = {"status": "ready"}
    if capabilities is not None:
        response["lightrag_version"] = capabilities.lightrag_version
        response["lightrag_commit"] = capabilities.lightrag_commit
        response["extension_version"] = capabilities.extension_version
    return response
