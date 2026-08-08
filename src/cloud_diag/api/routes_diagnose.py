from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request

from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.diagnosis import DiagnosisRequest, DiagnosisResult
from cloud_diag.providers.gateway import ModelGatewayError

router = APIRouter(
    prefix="/api/v1/diagnoses", tags=["diagnosis"], dependencies=[Depends(require_api_key)]
)


@router.post("", response_model=DiagnosisResult)
async def diagnose(payload: DiagnosisRequest, request: Request) -> DiagnosisResult:
    container = get_container(request)
    overrides = {
        role: (choice.provider, choice.model)
        for role, choice in payload.model_overrides.items()
    }
    try:
        container.model_gateway.validate_overrides(overrides)
    except ModelGatewayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    with container.model_gateway.use_overrides(overrides):
        return await container.diagnosis.diagnose(payload)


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
