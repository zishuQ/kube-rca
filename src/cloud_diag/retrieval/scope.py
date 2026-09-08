from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field

from cloud_diag.retrieval.models import Candidate, RetrievalEvent

DEFAULT_EXPANDED_LIMIT = 120


class RetrievalScope(BaseModel):
    """Product/version constraints applied before ranking, grading, and answers."""

    products: list[str] = Field(default_factory=list)
    product_versions: list[str] = Field(default_factory=list)

    @property
    def active(self) -> bool:
        return bool(self.products or self.product_versions)

    def matches(self, product: str, product_version: str) -> bool:
        if self.products and product not in self.products:
            return False
        return not (self.product_versions and product_version not in self.product_versions)

    def expanded_limit(self, requested: int, maximum: int = DEFAULT_EXPANDED_LIMIT) -> int:
        if not self.active:
            return requested
        return min(maximum, max(requested * 4, requested))


def filter_candidates(
    candidates: Sequence[Candidate], scope: RetrievalScope | None
) -> list[Candidate]:
    if scope is None or not scope.active:
        return list(candidates)
    return [
        candidate
        for candidate in candidates
        if scope.matches(candidate.product, candidate.product_version)
    ]


def scope_event(
    before: int, after: int, scope: RetrievalScope | None, *, expanded: bool = False
) -> RetrievalEvent:
    active = scope is not None and scope.active
    if not active:
        reason = "SCOPE_UNRESTRICTED"
    elif after == 0:
        reason = "SCOPE_EMPTY"
    elif after < before:
        reason = "SCOPE_FILTERED"
    else:
        reason = "SCOPE_OK"
    versions = ",".join(scope.product_versions) if scope else ""
    products = ",".join(scope.products) if scope else ""
    explanation = (
        f"Applied retrieval scope products={products or '*'} versions={versions or '*'}"
        + (f"; expanded scan capped at {DEFAULT_EXPANDED_LIMIT}" if expanded else "")
    )
    return RetrievalEvent(
        action="FILTER_SOURCE_SCOPE",
        query=explanation,
        variant_id="scope",
        result_count=after,
        elapsed_ms=0,
        reason_code=reason,
        explanation=explanation,
    )
