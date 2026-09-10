from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from cloud_diag.api.deps import get_container, require_api_key
from cloud_diag.api.schemas import IngestionStatus, IngestRequest
from cloud_diag.ingest.service import IngestionResult
from cloud_diag.ingest.status import aggregate_ingestion_status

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
    row = await container.database.fetch_one(
        "SELECT id, lightrag_track_id, status, remote_state FROM ingestion_jobs WHERE id = :job_id",
        {"job_id": job_id},
    )
    if not row:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    remote: dict[str, object] | None = None
    track_id = row["lightrag_track_id"]
    local_status = str(row["remote_state"] or row["status"])
    query_error: str | None = None
    processed: int | None = None
    failed: int | None = None
    total: int | None = None
    aggregate = local_status
    if not track_id:
        aggregate = "unknown" if local_status in {"unknown", "submitting"} else local_status
    else:
        try:
            remote = await container.lightrag.track_status(str(track_id))
            summary = remote.get("status_summary", {})
            total_raw = remote.get("total_count", 0)
            if isinstance(summary, dict):
                processed = _status_count(summary, "processed")
                failed = _status_count(summary, "failed")
                pending = _status_count(summary, "pending") + _status_count(summary, "processing")
                aggregate = aggregate_ingestion_status(
                    total=total_raw,
                    processed=processed,
                    failed=failed,
                    pending=pending,
                    remote_available=True,
                )
                total = total_raw if isinstance(total_raw, int) else None
                # A previous track's failed/processing state does not prove a
                # new reprocess request was accepted. Completion is conclusive.
                if local_status in {"unknown", "submitting"} and aggregate != "completed":
                    aggregate = "unknown"
                async with container.database.transaction() as connection:
                    updated = await container.database.fetch_one(
                        """
                        UPDATE ingestion_jobs
                        SET status=:status, remote_state=:status, updated_at=now()
                        WHERE id=:job_id
                          AND COALESCE(remote_state, status)=:expected_state
                          AND lightrag_track_id=:track_id
                          AND (lease_expires_at IS NULL OR lease_expires_at <= now())
                        RETURNING status, remote_state
                        """,
                        {
                            "status": aggregate,
                            "job_id": job_id,
                            "expected_state": local_status,
                            "track_id": track_id,
                        },
                        connection=connection,
                    )
                if updated:
                    local_status = str(updated["remote_state"] or updated["status"])
                else:
                    # Another worker owns/changed the row while the HTTP query
                    # was in flight. Do not report the stale result as persisted.
                    current = await container.database.fetch_one(
                        "SELECT status, remote_state FROM ingestion_jobs WHERE id=:job_id",
                        {"job_id": job_id},
                    )
                    if current:
                        local_status = str(current["remote_state"] or current["status"])
                    aggregate = local_status
        except Exception:
            remote = {"status": "unavailable"}
            query_error = "REMOTE_STATUS_UNAVAILABLE"
            aggregate = aggregate_ingestion_status(
                total=0, processed=0, failed=0, remote_available=False
            )
    return IngestionStatus(
        job_id=str(row["id"]),
        track_id=str(track_id) if track_id else None,
        local_status=local_status,
        aggregate_status=aggregate,
        failed_count=failed,
        processed_count=processed,
        total_count=total,
        query_error=query_error,
        lightrag_status=remote,
    )
