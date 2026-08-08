from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.evaluation.ab import (
    ExperimentAssignment,
    ExperimentDefinition,
    ExperimentService,
)
from cloud_diag.evaluation.retrieval_metrics import RetrievalMetrics, aggregate_retrieval_metrics

router = APIRouter(prefix="/api/v1", tags=["evaluation"], dependencies=[Depends(require_api_key)])


class LightRAGBaselineRequest(BaseModel):
    query: str = Field(min_length=3, max_length=20_000)
    mode: Literal["local", "global", "hybrid", "naive", "mix"] = "mix"


@router.post("/experiments")
async def create_experiment(payload: ExperimentDefinition, request: Request) -> dict[str, str]:
    service = ExperimentService(get_container(request).database)
    return {"experiment_id": service.create(payload)}


@router.get("/experiments/{experiment_id}/assignment", response_model=ExperimentAssignment)
async def assign_experiment(
    experiment_id: str,
    request: Request,
    subject_id: str = Query(min_length=1, max_length=200),
) -> ExperimentAssignment:
    service = ExperimentService(get_container(request).database)
    return service.assign(experiment_id, subject_id)


@router.post("/evaluation/retrieval", response_model=RetrievalMetrics)
async def retrieval_metrics(
    payload: list[dict[str, list[str]]],
) -> RetrievalMetrics:
    samples = [
        (set(item.get("gold", [])), item.get("ranked", []))
        for item in payload
    ]
    return aggregate_retrieval_metrics(samples)


@router.post("/baselines/lightrag")
async def lightrag_baseline(
    payload: LightRAGBaselineRequest, request: Request
) -> dict[str, object]:
    """LightRAG-only A/B arm using its built-in reranker and references."""
    result = await get_container(request).lightrag.query(
        payload.query, payload.mode, enable_rerank=True
    )
    return result.model_dump()
