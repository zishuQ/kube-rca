from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.api.schemas import IngestionStatus, IngestRequest
from cloud_diag.ingest.service import IngestionResult

router = APIRouter(
    prefix="/api/v1/ingest",
    tags=["ingestion"],
    dependencies=[Depends(require_api_key)],
)


def _status_count(summary: dict[object, object], name: str) -> int:
    return sum(
        value
        for key, value in summary.items()
        if str(key).lower().rsplit(".", 1)[-1] == name
        and isinstance(value, int)
        and not isinstance(value, bool)
    )


@router.post("", response_model=IngestionResult)
async def ingest(payload: IngestRequest, request: Request) -> IngestionResult:
    container = get_container(request)
    return await container.ingestion.ingest(payload.source, payload.documents)


@router.get("/{job_id}", response_model=IngestionStatus)
async def ingestion_status(job_id: str, request: Request) -> IngestionStatus:
    container = get_container(request)
    row = container.database.fetch_one(
        "SELECT id, lightrag_track_id, status FROM ingestion_jobs WHERE id = ?", (job_id,)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    remote: dict[str, object] | None = None
    track_id = row["lightrag_track_id"]
    local_status = str(row["status"])
    if track_id:
        try:
            remote = await container.lightrag.track_status(str(track_id))
            summary = remote.get("status_summary", {})
            total = remote.get("total_count", 0)
            if isinstance(summary, dict) and isinstance(total, int) and total > 0:
                processed = _status_count(summary, "processed")
                failed = _status_count(summary, "failed")
                if processed == total:
                    local_status = "completed"
                elif failed == total:
                    local_status = "failed"
                else:
                    local_status = "processing"
                container.database.execute(
                    "UPDATE ingestion_jobs SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (local_status, job_id),
                )
        except Exception:
            remote = {"status": "unavailable"}
    return IngestionStatus(
        job_id=str(row["id"]),
        track_id=str(track_id) if track_id else None,
        local_status=local_status,
        lightrag_status=remote,
    )
