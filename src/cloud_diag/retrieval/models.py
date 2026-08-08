from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class QueryVariant(BaseModel):
    id: str
    query: str = Field(min_length=1, max_length=4000)
    language: Literal["zh-CN", "en", "mixed"]
    kind: Literal["original", "bilingual", "official_terms", "planner"]
    protected_terms: list[str] = Field(default_factory=list)


class Candidate(BaseModel):
    id: str
    section_id: str
    chunk_id: str | None = None
    reference_id: str | None = None
    text: str
    title: str
    file_source: str
    language: str
    source_url: str
    source_anchor: str
    source_tier: Literal["official", "curated", "incident"]
    product: str
    product_version: str
    commit_sha: str
    content_sha256: str
    retriever: str
    query_variant_id: str
    rank: int = Field(ge=1)
    raw_score: float | None = None
    fused_score: float | None = None
    rerank_score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def citation_url(self) -> str:
        if not self.source_anchor:
            return self.source_url
        separator = "" if self.source_url.endswith("#") else "#"
        return f"{self.source_url}{separator}{self.source_anchor}"


class RetrievalEvent(BaseModel):
    action: str
    query: str
    variant_id: str
    result_count: int
    elapsed_ms: int
    status: Literal["ok", "error", "skipped"] = "ok"
    reason_code: str | None = None
    error_code: str | None = None


class RetrievalBundle(BaseModel):
    candidates: list[Candidate]
    trace: list[RetrievalEvent] = Field(default_factory=list)
    entities: list[dict[str, Any]] = Field(default_factory=list)
    relationships: list[dict[str, Any]] = Field(default_factory=list)
    degraded: bool = False

