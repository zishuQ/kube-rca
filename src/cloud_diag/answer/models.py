from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    id: str
    evidence_id: str
    claim_id: str
    section_id: str
    evidence_kind: Literal["official_doc", "curated_doc", "incident_input"]
    title: str
    source_url: str
    source_anchor: str | None = None
    language: str
    product_version: str
    commit_sha: str
    license_id: str | None = None
    quote: str
    quote_start: int | None = None
    quote_end: int | None = None
    content_sha256: str
    hash_verified: bool = False
    quote_located: bool = False
    support_status: Literal["supported", "unsupported", "unknown"] = "unknown"
    # `verified` is source-trace only: section hash + exact quote location.
    # It must not promote a Claim to supported by itself.
    verified: bool


class Claim(BaseModel):
    id: str
    category: Literal["observation", "root_cause", "action", "risk"]
    text: str
    status: Literal["supported", "inference", "speculation"]
    major: bool = True
    confidence: float = Field(ge=0, le=1)
    citation_ids: list[str] = Field(default_factory=list)
    support_reason: str | None = None


class DiagnosticAnswer(BaseModel):
    summary: str
    claims: list[Claim]
    citations: list[Citation]
    warnings: list[str] = Field(default_factory=list)
    degraded: bool = False


class EvidenceNode(BaseModel):
    id: str
    node_type: Literal["query", "plan", "symptom", "claim", "evidence", "source", "entity"]
    label: str
    data: dict[str, Any] = Field(default_factory=dict)


class EvidenceEdge(BaseModel):
    id: str
    source: str
    target: str
    edge_type: Literal[
        "SUPPORTS",
        "CONTRADICTS",
        "OBSERVED_IN",
        "DERIVED_FROM",
        "ALIGNED_WITH",
        "ABOUT",
        "PLANS",
        "FOLLOWS",
        "RETURNS",
        "RESOURCE_IS_KIND",
        "RESOURCE_IN_NAMESPACE",
        "HAS_CONFIGURATION",
        "EMITS_SIGNAL",
        "AFFECTS",
        "REQUIRES",
        "RESOLVED_BY",
    ]
    data: dict[str, Any] = Field(default_factory=dict)


class EvidenceGraph(BaseModel):
    nodes: list[EvidenceNode]
    edges: list[EvidenceEdge]
