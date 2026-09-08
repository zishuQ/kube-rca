from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from cloud_diag.answer.models import Citation, Claim
from cloud_diag.answer.support import locate_quote, support_status_for_claim
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.models import Candidate


class ClaimDraft(BaseModel):
    category: Literal["observation", "root_cause", "action", "risk"]
    text: str = Field(min_length=1, max_length=2000)
    status: Literal["supported", "inference", "speculation"] = "inference"
    major: bool = True
    confidence: float = Field(default=0.5, ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)


class ValidatedClaims(BaseModel):
    claims: list[Claim]
    citations: list[Citation]
    warnings: list[str]


class CitationValidator:
    def __init__(self, registry: SourceRegistry) -> None:
        self.registry = registry

    async def validate(
        self, run_id: str, drafts: list[ClaimDraft], evidence: dict[str, Candidate]
    ) -> ValidatedClaims:
        claims: list[Claim] = []
        citations: list[Citation] = []
        warnings: list[str] = []
        for index, draft in enumerate(drafts, start=1):
            claim_id = stable_id("claim", run_id, str(index), draft.text, length=24)
            located: list[Citation] = []
            for evidence_id in dict.fromkeys(draft.evidence_ids):
                candidate = evidence.get(evidence_id)
                if not candidate:
                    warnings.append(f"{claim_id}: INVALID_EVIDENCE_ID")
                    continue
                citation = await self._build_citation(run_id, claim_id, evidence_id, candidate)
                if citation.quote_located and citation.hash_verified:
                    located.append(citation)
                else:
                    warnings.append(f"{claim_id}: UNVERIFIED_CITATION")
                    if citation.quote:
                        warnings.append(f"{claim_id}: QUOTE_NOT_SUBSTITUTED")

            support, support_reason = support_status_for_claim(draft.text, draft.category, located)
            for citation in located:
                citation.support_status = support
            status = draft.status
            requires_document = draft.category in {"root_cause", "action", "risk"}
            has_document = any(
                citation.evidence_kind in {"official_doc", "curated_doc"} for citation in located
            )
            has_official = any(citation.evidence_kind == "official_doc" for citation in located)
            if draft.major and not located:
                status = "speculation"
                warnings.append(f"{claim_id}: MAJOR_CLAIM_WITHOUT_EVIDENCE")
            if requires_document and not has_document:
                status = "speculation"
                warnings.append(f"{claim_id}: DOCUMENT_EVIDENCE_REQUIRED")
            elif requires_document and status == "supported" and not has_official:
                status = "inference"
                warnings.append(f"{claim_id}: OFFICIAL_EVIDENCE_REQUIRED_FOR_SUPPORT")
            if support == "unsupported":
                status = "speculation"
                warnings.append(f"{claim_id}: {support_reason or 'CLAIM_UNSUPPORTED_BY_EVIDENCE'}")
            elif support == "unknown":
                if status == "supported":
                    status = "inference" if has_document else "speculation"
                warnings.append(f"{claim_id}: {support_reason or 'SUPPORT_RELATION_UNVERIFIED'}")
                if requires_document:
                    warnings.append(f"{claim_id}: NEXT_VERIFY_SUPPORT_RELATION")
            elif support == "supported" and status == "speculation":
                status = "inference"

            if status == "speculation":
                confidence = min(draft.confidence, 0.49)
            elif status == "inference":
                confidence = min(draft.confidence, 0.79)
            else:
                confidence = draft.confidence
            citations.extend(located)
            claims.append(
                Claim(
                    id=claim_id,
                    category=draft.category,
                    text=draft.text,
                    status=status,
                    major=draft.major,
                    confidence=confidence,
                    citation_ids=[citation.id for citation in located],
                    support_reason=support_reason,
                )
            )
        return ValidatedClaims(claims=claims, citations=citations, warnings=warnings)

    async def _build_citation(
        self,
        run_id: str,
        claim_id: str,
        evidence_id: str,
        candidate: Candidate,
    ) -> Citation:
        if candidate.source_tier == "incident":
            full_content = candidate.text
            hash_matches = True
            evidence_kind = "incident_input"
            license_id = None
        else:
            section = await self.registry.get_section(candidate.section_id)
            full_content = section.content if section else ""
            hash_matches = bool(section and section.content_sha256 == candidate.content_sha256)
            evidence_kind = "official_doc" if candidate.source_tier == "official" else "curated_doc"
            license_id = candidate.metadata.get("license_id")

        located = locate_quote(candidate.text, full_content)
        quote = located[0] if located else ""
        quote_start = located[1] if located else None
        quote_located = located is not None
        verified = bool(quote_located and hash_matches)
        citation_id = stable_id("cite", run_id, claim_id, evidence_id, length=24)
        return Citation(
            id=citation_id,
            evidence_id=evidence_id,
            claim_id=claim_id,
            section_id=candidate.section_id,
            evidence_kind=evidence_kind,  # type: ignore[arg-type]
            title=candidate.title,
            source_url=candidate.citation_url,
            source_anchor=candidate.source_anchor or None,
            language=candidate.language,
            product_version=candidate.product_version,
            commit_sha=candidate.commit_sha,
            license_id=str(license_id) if license_id else None,
            quote=quote,
            quote_start=quote_start,
            quote_end=(quote_start + len(quote)) if quote_start is not None else None,
            content_sha256=candidate.content_sha256,
            hash_verified=hash_matches,
            quote_located=quote_located,
            support_status="unknown",
            verified=verified,
        )
