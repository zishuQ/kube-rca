from __future__ import annotations

from cloud_diag.planner.actions import PlanAction, RetrievalAction
from cloud_diag.retrieval.models import QueryVariant, RetrievalBundle


class PlannerPolicy:
    """Deterministic policy; exposes reason codes, never free-form reasoning."""

    def next_action(
        self,
        variants: list[QueryVariant],
        bundles: list[RetrievalBundle],
        completed: set[RetrievalAction],
    ) -> PlanAction:
        variant_ids = [variant.id for variant in variants]
        if RetrievalAction.SEARCH_BM25 not in completed:
            return PlanAction(
                action=RetrievalAction.SEARCH_BM25,
                variant_ids=variant_ids,
                reason_code="LEXICAL_BASELINE",
            )
        if RetrievalAction.SEARCH_LIGHTRAG_MIX not in completed:
            return PlanAction(
                action=RetrievalAction.SEARCH_LIGHTRAG_MIX,
                variant_ids=variant_ids,
                reason_code="GRAPH_VECTOR_BASELINE",
            )

        candidate_count = sum(len(bundle.candidates) for bundle in bundles)
        has_graph_context = any(bundle.entities or bundle.relationships for bundle in bundles)
        if candidate_count < 8 and RetrievalAction.EXPAND_BILINGUAL not in completed:
            return PlanAction(
                action=RetrievalAction.EXPAND_BILINGUAL,
                variant_ids=variant_ids,
                reason_code="LOW_RECALL_BILINGUAL",
            )
        if candidate_count < 8 and RetrievalAction.SEARCH_LIGHTRAG_NAIVE not in completed:
            return PlanAction(
                action=RetrievalAction.SEARCH_LIGHTRAG_NAIVE,
                variant_ids=variant_ids,
                reason_code="LOW_RECALL",
            )
        if has_graph_context and RetrievalAction.SEARCH_LIGHTRAG_LOCAL not in completed:
            return PlanAction(
                action=RetrievalAction.SEARCH_LIGHTRAG_LOCAL,
                variant_ids=variant_ids[:2],
                reason_code="LOCAL_GRAPH_FOLLOWUP",
            )
        if has_graph_context and RetrievalAction.SEARCH_LIGHTRAG_GLOBAL not in completed:
            return PlanAction(
                action=RetrievalAction.SEARCH_LIGHTRAG_GLOBAL,
                variant_ids=variant_ids[:2],
                reason_code="GLOBAL_GRAPH_FOLLOWUP",
            )
        if has_graph_context and RetrievalAction.SEARCH_LIGHTRAG_HYBRID not in completed:
            return PlanAction(
                action=RetrievalAction.SEARCH_LIGHTRAG_HYBRID,
                variant_ids=variant_ids[:2],
                reason_code="HYBRID_GRAPH_FOLLOWUP",
            )
        if RetrievalAction.FOLLOW_ALIGNED_SECTION not in completed:
            return PlanAction(
                action=RetrievalAction.FOLLOW_ALIGNED_SECTION,
                variant_ids=variant_ids,
                reason_code="BILINGUAL_ALIGNMENT",
            )
        return PlanAction(action=RetrievalAction.STOP, reason_code="ENOUGH_EVIDENCE")
