from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.config import ModelRole
from cloud_diag.container import Container
from cloud_diag.diagnosis import DiagnosisRequest, DiagnosisResult, IncidentArtifactError
from cloud_diag.providers.gateway import ModelGatewayError

router = APIRouter(
    prefix="/api/v1/diagnoses", tags=["diagnosis"], dependencies=[Depends(require_api_key)]
)
run_router = APIRouter(
    prefix="/api/v1/diagnosis-runs",
    tags=["diagnosis"],
    dependencies=[Depends(require_api_key)],
)


def _validated_overrides(payload: DiagnosisRequest) -> dict[ModelRole, tuple[str, str]]:
    return {
        role: (choice.provider, choice.model)
        for role, choice in payload.model_overrides.items()
    }


@router.post("", response_model=DiagnosisResult)
async def diagnose(payload: DiagnosisRequest, request: Request) -> DiagnosisResult:
    container = get_container(request)
    overrides = _validated_overrides(payload)
    try:
        container.model_gateway.validate_overrides(overrides)
    except ModelGatewayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        with container.model_gateway.use_overrides(overrides):
            return await container.diagnosis.diagnose(payload)
    except IncidentArtifactError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/stream")
async def diagnose_stream(payload: DiagnosisRequest, request: Request) -> StreamingResponse:
    container = get_container(request)
    overrides = _validated_overrides(payload)
    try:
        container.model_gateway.validate_overrides(overrides)
    except ModelGatewayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        with container.model_gateway.use_overrides(overrides):
            run_id = await container.diagnosis.start_stream(payload)
    except IncidentArtifactError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return StreamingResponse(
        _stream_events(container, run_id, 0),
        media_type="text/event-stream",
        headers={
            "X-Agent-Run-ID": run_id,
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@run_router.get("/{run_id}/events")
async def replay_events(
    run_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    container = get_container(request)
    if container.diagnosis.events.get(run_id) is None:
        raise HTTPException(status_code=404, detail="Diagnosis run not found")
    sequence = _event_sequence(last_event_id)
    return StreamingResponse(
        _stream_events(container, run_id, sequence),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@run_router.post("/{run_id}/resume")
async def resume_diagnosis(
    run_id: str,
    payload: DiagnosisRequest,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    container = get_container(request)
    overrides = _validated_overrides(payload)
    try:
        container.model_gateway.validate_overrides(overrides)
        with container.model_gateway.use_overrides(overrides):
            await container.diagnosis.resume_stream(run_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=410, detail="RESUME_EXPIRED") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return StreamingResponse(
        _stream_events(container, run_id, _event_sequence(last_event_id)),
        media_type="text/event-stream",
        headers={
            "X-Agent-Run-ID": run_id,
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@run_router.get("/{run_id}/result", response_model=DiagnosisResult)
async def get_stream_result(run_id: str, request: Request) -> DiagnosisResult:
    result = get_container(request).diagnosis.get_stream_result(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Diagnosis result not available")
    return result


async def _stream_events(
    container: Container, run_id: str, sequence: int
) -> AsyncIterator[str]:
    diagnosis = container.diagnosis
    settings = container.settings.agentic_rag
    heartbeat_at = asyncio.get_running_loop().time()
    while True:
        events = diagnosis.events.list_after(run_id, sequence)
        for event in events:
            sequence = event.sequence
            data = json.dumps(
                {
                    "version": 1,
                    "run_id": event.run_id,
                    "sequence": event.sequence,
                    "timestamp": event.created_at,
                    **event.payload,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            yield f"id: {event.sequence}\nevent: {event.event_type}\ndata: {data}\n\n"
        run = diagnosis.events.get(run_id)
        terminal = {"completed", "failed", "interrupted", "expired"}
        if run is None or (run.status in terminal and not events):
            break
        now = asyncio.get_running_loop().time()
        if now - heartbeat_at >= settings.stream_heartbeat_seconds:
            heartbeat_at = now
            yield ": heartbeat\n\n"
        await asyncio.sleep(settings.stream_poll_ms / 1000)


def _event_sequence(value: str | None) -> int:
    try:
        return max(0, int(value or "0"))
    except ValueError:
        return 0


@router.get("/{run_id}")
async def get_diagnosis(run_id: str, request: Request) -> dict[str, object]:
    container = get_container(request)
    run = container.database.fetch_one("SELECT * FROM query_runs WHERE id = ?", (run_id,))
    if not run:
        raise HTTPException(status_code=404, detail="Diagnosis run not found")
    claims = container.database.fetch_all("SELECT * FROM claims WHERE run_id = ?", (run_id,))
    citations = container.database.fetch_all("SELECT * FROM citations WHERE run_id = ?", (run_id,))
    nodes = container.database.fetch_all("SELECT * FROM evidence_nodes WHERE run_id = ?", (run_id,))
    edges = container.database.fetch_all("SELECT * FROM evidence_edges WHERE run_id = ?", (run_id,))
    return {
        "run": dict(run),
        "claims": [dict(row) for row in claims],
        "citations": [dict(row) for row in citations],
        "evidence_graph": {
            "nodes": [
                {
                    "id": row["id"],
                    "node_type": row["node_type"],
                    "label": row["label"],
                    "data": json.loads(row["data_json"]),
                }
                for row in nodes
            ],
            "edges": [
                {
                    "id": row["id"],
                    "source": row["source_node_id"],
                    "target": row["target_node_id"],
                    "edge_type": row["edge_type"],
                    "data": json.loads(row["data_json"]),
                }
                for row in edges
            ],
        },
    }
