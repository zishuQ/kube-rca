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
    aggregate_status: str | None = None
    failed_count: int | None = None
    processed_count: int | None = None
    total_count: int | None = None
    query_error: str | None = None
    lightrag_status: dict[str, object] | None = None


class HealthResponse(BaseModel):
    status: str
    database: str
    lightrag: str
    version: str
    postgres: str = "unknown"
    qdrant: str = "unknown"
    neo4j: str = "unknown"
    embedding: str = "unknown"
    provider: str = "not_configured"
    graph_ready: bool = False
    reranker: str = "disabled"
