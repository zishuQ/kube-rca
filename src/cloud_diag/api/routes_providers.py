from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.providers.models import ProviderCatalog, ProviderProbeResult

router = APIRouter(
    prefix="/api/v1/providers",
    tags=["providers"],
    dependencies=[Depends(require_api_key)],
)


@router.get("", response_model=ProviderCatalog)
async def list_providers(request: Request) -> ProviderCatalog:
    return get_container(request).model_gateway.catalog()


@router.post("/{provider_id}/test", response_model=ProviderProbeResult)
async def test_provider(provider_id: str, request: Request) -> ProviderProbeResult:
    gateway = get_container(request).model_gateway
    try:
        return await gateway.probe(provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Provider not found") from exc
