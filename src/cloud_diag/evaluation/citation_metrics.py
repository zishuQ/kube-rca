from __future__ import annotations

from pydantic import BaseModel


class CitationMetrics(BaseModel):
    major_claim_coverage: float
    citation_resolvability: float
    citation_correctness: float
    speculation_label_precision: float
    claim_count: int
    citation_count: int


def calculate_citation_metrics(
    claims: list[dict[str, object]],
    citations: list[dict[str, object]],
    gold_section_ids: set[str],
) -> CitationMetrics:
    citation_by_id = {str(item.get("id")): item for item in citations}
    major = [item for item in claims if bool(item.get("major", True))]
    covered = 0
    correctly_speculative = 0
    speculative = 0
    for claim in major:
        raw_ids = claim.get("citation_ids", [])
        ids = [str(value) for value in raw_ids] if isinstance(raw_ids, list) else []
        valid_ids = [value for value in ids if value in citation_by_id]
        if valid_ids or claim.get("status") == "speculation":
            covered += 1
        if claim.get("status") == "speculation":
            speculative += 1
            if not valid_ids:
                correctly_speculative += 1
    resolvable = [item for item in citations if item.get("verified") is True]
    correct = [
        item for item in resolvable if str(item.get("section_id")) in gold_section_ids
    ]
    return CitationMetrics(
        major_claim_coverage=covered / len(major) if major else 1.0,
        citation_resolvability=len(resolvable) / len(citations) if citations else 1.0,
        citation_correctness=len(correct) / len(resolvable) if resolvable else 0.0,
        speculation_label_precision=(
            correctly_speculative / speculative if speculative else 1.0
        ),
        claim_count=len(claims),
        citation_count=len(citations),
    )


def terminology_preservation(expected_terms: list[str], answer: str) -> float:
    if not expected_terms:
        return 1.0
    return sum(term in answer for term in expected_terms) / len(expected_terms)
