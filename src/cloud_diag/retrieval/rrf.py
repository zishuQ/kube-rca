from __future__ import annotations

from collections import defaultdict

from cloud_diag.retrieval.models import Candidate


def reciprocal_rank_fusion(
    candidates: list[Candidate],
    *,
    k: int = 60,
    weights: dict[str, float] | None = None,
    limit: int = 40,
) -> list[Candidate]:
    """Fuse flattened retrieval streams with strict reciprocal-rank fusion.

    ``Candidate.rank`` is local to a ``retriever + query_variant_id`` stream.
    Streams are rebuilt in rank order before fusion so duplicate sections do
    not receive multiple contributions or consume a unique rank. Raw scores
    are intentionally ignored: RRF is rank-only and therefore still works
    when a backend omits them.
    """
    if k < 0:
        raise ValueError("RRF constant k must be non-negative")

    weights = weights or {}
    scores: dict[str, float] = defaultdict(float)
    representatives: dict[str, Candidate] = {}
    source_ranks: dict[str, dict[str, int]] = defaultdict(dict)
    intent_hits: dict[str, set[str]] = defaultdict(set)
    direct_hits: dict[str, bool] = defaultdict(bool)
    first_seen: dict[str, int] = {}
    streams: dict[str, list[tuple[int, int, Candidate]]] = defaultdict(list)

    for seen_index, candidate in enumerate(candidates):
        source = f"{candidate.retriever}:{candidate.query_variant_id}"
        streams[source].append((candidate.rank, seen_index, candidate))
        first_seen.setdefault(candidate.section_id, seen_index)
        raw_intents = candidate.metadata.get(
            "intent_hits", candidate.metadata.get("intents", [])
        )
        if isinstance(raw_intents, list):
            intent_hits[candidate.section_id].update(str(item) for item in raw_intents)
        direct_hits[candidate.section_id] = direct_hits[candidate.section_id] or bool(
            candidate.metadata.get("direct_retrieval", candidate.retriever != "lightrag_hyde")
        )

    for source, stream in streams.items():
        unique_sections: dict[str, tuple[int, int, Candidate]] = {}
        for rank, seen_index, candidate in sorted(stream, key=lambda item: (item[0], item[1])):
            # The first occurrence in rank order is the only occurrence that
            # contributes and therefore the only one that consumes a rank.
            unique_sections.setdefault(candidate.section_id, (rank, seen_index, candidate))

        for unique_rank, (_original_rank, _seen_index, candidate) in enumerate(
            unique_sections.values(), start=1
        ):
            section_id = candidate.section_id
            source_ranks[section_id][source] = unique_rank
            scores[section_id] += weights.get(candidate.retriever, 1.0) / (k + unique_rank)
            representative = representatives.get(section_id)
            if representative is None or len(candidate.text) > len(representative.text):
                representatives[section_id] = candidate

    fused: list[Candidate] = []
    for section_id, representative in representatives.items():
        fused.append(
            representative.model_copy(
                update={
                    "fused_score": scores[section_id],
                    "metadata": {
                        **representative.metadata,
                        "rrf_sources": source_ranks[section_id],
                        "intent_hits": sorted(intent_hits[section_id]),
                        "intents": sorted(intent_hits[section_id]),
                        "direct_retrieval": direct_hits[section_id],
                    },
                }
            )
        )
    fused.sort(
        key=lambda item: (
            -(item.fused_score or 0.0),
            first_seen.get(item.section_id, len(first_seen)),
        )
    )
    return [item.model_copy(update={"rank": index}) for index, item in enumerate(fused[:limit], 1)]
