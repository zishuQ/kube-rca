from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

DiagnosticIntent = Literal["CAUSE", "DIAGNOSE", "REMEDIATE", "VERIFY"]
_LEGACY_INTENTS = {
    "root_cause": "CAUSE", "cause": "CAUSE",
    "troubleshooting": "DIAGNOSE", "diagnose": "DIAGNOSE",
    "remediation": "REMEDIATE", "remediate": "REMEDIATE",
    "verification": "VERIFY", "verify": "VERIFY",
    "planner": "CAUSE",
}


class QueryVariant(BaseModel):
    id: str
    query: str = Field(min_length=1, max_length=4000)
    # query is kept for API compatibility; each retriever uses its own view.
    lexical_query: str | None = Field(default=None, min_length=1, max_length=4000)
    semantic_query: str | None = Field(default=None, min_length=1, max_length=4000)
    language: Literal["zh-CN", "en", "mixed"]
    kind: Literal[
        "original",
        "bilingual",
        "official_terms",
        "root_cause",
        "troubleshooting",
        "remediation",
        "verification",
        "planner",
        "CAUSE",
        "DIAGNOSE",
        "REMEDIATE",
        "VERIFY",
    ]
    intent: DiagnosticIntent = "CAUSE"
    protected_terms: list[str] = Field(default_factory=list)
    high_level_keywords: list[str] = Field(default_factory=list)
    low_level_keywords: list[str] = Field(default_factory=list)

    @field_validator("intent", mode="before")
    @classmethod
    def normalize_intent(cls, value: object) -> object:
        if isinstance(value, str):
            return _LEGACY_INTENTS.get(value.casefold(), value.upper())
        return value

    @model_validator(mode="after")
    def default_query_views(self) -> QueryVariant:
        if not self.lexical_query:
            self.lexical_query = self.query
        if not self.semantic_query:
            self.semantic_query = self.query
        protected = " ".join(self.protected_terms)
        if protected:
            for field_name in ("lexical_query", "semantic_query"):
                value = getattr(self, field_name)
                if value and not all(
                    term.casefold() in value.casefold() for term in self.protected_terms
                ):
                    setattr(self, field_name, f"{value} {protected}"[:4000])
        return self


class EvidenceCoverage(BaseModel):
    required_intents: list[DiagnosticIntent] = Field(default_factory=list)
    covered_intents: list[DiagnosticIntent] = Field(default_factory=list)
    missing_intents: list[DiagnosticIntent] = Field(default_factory=list)
    required_retrievers: list[str] = Field(default_factory=list)
    covered_retrievers: list[str] = Field(default_factory=list)
    missing_retrievers: list[str] = Field(default_factory=list)
    complete: bool = False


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
    explanation: str | None = None


class RetrievalBundle(BaseModel):
    candidates: list[Candidate]
    trace: list[RetrievalEvent] = Field(default_factory=list)
    entities: list[dict[str, Any]] = Field(default_factory=list)
    relationships: list[dict[str, Any]] = Field(default_factory=list)
    evidence_coverage: EvidenceCoverage | None = None
    degraded: bool = False
