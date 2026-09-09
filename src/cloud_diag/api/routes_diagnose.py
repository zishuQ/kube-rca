from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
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
        role: (choice.provider, choice.model) for role, choice in payload.model_overrides.items()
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
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="EXECUTION_TIMEOUT") from exc


@router.get("")
async def list_diagnoses(
    request: Request, limit: int = Query(default=40, ge=1, le=100)
) -> list[dict[str, object]]:
    """List durable diagnosis summaries used by the history sidebar."""
    rows = await get_container(request).database.fetch_all(
        """
        SELECT qr.id, qr.query_text, qr.route, qr.status, qr.started_at,
               qr.finished_at, qr.elapsed_ms
        FROM query_runs qr
        LEFT JOIN agent_runs ar ON ar.run_id = qr.id
        WHERE qr.status = 'completed'
          AND (qr.config_json ? 'result' OR ar.result_json IS NOT NULL)
        ORDER BY qr.started_at DESC
        LIMIT :limit
        """,
        {"limit": limit},
    )
    return [
        {
            "id": str(row["id"]),
            "query": str(row["query_text"]),
            "route": str(row["route"]),
            "status": str(row["status"]),
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "elapsed_ms": row["elapsed_ms"],
        }
        for row in rows
    ]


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
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="EXECUTION_TIMEOUT") from exc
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
    if await container.diagnosis.events.get(run_id) is None:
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
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="EXECUTION_TIMEOUT") from exc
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
    result = await get_container(request).diagnosis.get_stream_result(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Diagnosis result not available")
    return result


async def _stream_events(container: Container, run_id: str, sequence: int) -> AsyncIterator[str]:
    diagnosis = container.diagnosis
    settings = container.settings.agentic_rag
    heartbeat_at = asyncio.get_running_loop().time()
    while True:
        events = await diagnosis.events.list_after(run_id, sequence)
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
        run = await diagnosis.events.get(run_id)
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
    run = await container.database.fetch_one(
        "SELECT * FROM query_runs WHERE id = :run_id", {"run_id": run_id}
    )
    if not run:
        raise HTTPException(status_code=404, detail="Diagnosis run not found")
    claims = await container.database.fetch_all(
        "SELECT * FROM claims WHERE run_id = :run_id", {"run_id": run_id}
    )
    citations = await container.database.fetch_all(
        "SELECT * FROM citations WHERE run_id = :run_id", {"run_id": run_id}
    )
    nodes = await container.database.fetch_all(
        "SELECT * FROM evidence_nodes WHERE run_id = :run_id", {"run_id": run_id}
    )
    edges = await container.database.fetch_all(
        "SELECT * FROM evidence_edges WHERE run_id = :run_id", {"run_id": run_id}
    )
    config = _json_object(run["config_json"])
    result = config.get("result")
    if not isinstance(result, dict):
        agent_run = await container.database.fetch_one(
            "SELECT result_json FROM agent_runs WHERE run_id = :run_id", {"run_id": run_id}
        )
        result = _json_object(agent_run["result_json"]) if agent_run else None
    return {
        "run": dict(run),
        "result": result,
        "claims": [dict(row) for row in claims],
        "citations": [dict(row) for row in citations],
        "evidence_graph": {
            "nodes": [
                {
                    "id": row["id"],
                    "node_type": row["node_type"],
                    "label": row["label"],
                    "data": _json_object(row["data_json"]),
                }
                for row in nodes
            ],
            "edges": [
                {
                    "id": row["id"],
                    "source": row["source_node_id"],
                    "target": row["target_node_id"],
                    "edge_type": row["edge_type"],
                    "data": _json_object(row["data_json"]),
                }
                for row in edges
            ],
        },
    }


def _json_object(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return decoded if isinstance(decoded, dict) else {}
    return {}
