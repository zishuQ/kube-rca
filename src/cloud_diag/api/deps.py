from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Header, HTTPException, Request, status

from cloud_diag.container import Container


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


async def require_api_key(
    request: Request, x_api_key: Annotated[str | None, Header()] = None
) -> None:
    container = get_container(request)
    configured = container.settings.api_key
    if configured is None:
        return
    supplied = x_api_key or ""
    if not hmac.compare_digest(supplied, configured.get_secret_value()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

