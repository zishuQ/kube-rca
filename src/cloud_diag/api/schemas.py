from __future__ import annotations

from pydantic import BaseModel, Field

from cloud_diag.ingest.normalizers import DocumentInput
from cloud_diag.provenance.models import SourceDescriptor


class IngestRequest(BaseModel):
    source: SourceDescriptor
    documents: list[DocumentInput] = Field(min_length=1, max_length=200)


class IngestionStatus(BaseModel):
    job_id: str
    track_id: str | None
    local_status: str
    lightrag_status: dict[str, object] | None = None


class HealthResponse(BaseModel):
    status: str
    database: str
    lightrag: str
    version: str

