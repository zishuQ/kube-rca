from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from cloud_diag import __version__
from cloud_diag.api.routes_diagnose import router as diagnosis_router
from cloud_diag.api.routes_diagnose import run_router
from cloud_diag.api.routes_evaluation import router as evaluation_router
from cloud_diag.api.routes_health import router as health_router
from cloud_diag.api.routes_ingest import router as ingest_router
from cloud_diag.api.routes_providers import router as providers_router
from cloud_diag.clients.lightrag import LightRAGError
from cloud_diag.config import AppSettings
from cloud_diag.container import Container


def create_app(settings: AppSettings | None = None) -> FastAPI:
    resolved = settings or AppSettings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = Container(resolved)
        try:
            await app.state.container.start()
            yield
        finally:
            await app.state.container.close()

    app = FastAPI(
        title=resolved.app_name,
        version=__version__,
        description="Explainable bilingual Agentic RAG for Kubernetes",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key", "Last-Event-ID"],
        expose_headers=["X-Agent-Run-ID"],
    )
    app.include_router(health_router)
    app.include_router(ingest_router)
    app.include_router(diagnosis_router)
    app.include_router(run_router)
    app.include_router(evaluation_router)
    app.include_router(providers_router)

    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(LightRAGError)
    async def lightrag_error_handler(_request: Request, _exc: LightRAGError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": "Retrieval service unavailable"})

    return app


def run() -> None:
    uvicorn.run("cloud_diag.main:create_app", factory=True, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    run()
