from __future__ import annotations

import math
from statistics import fmean

from pydantic import BaseModel


class RetrievalMetrics(BaseModel):
    recall_at_5: float
    recall_at_10: float
    recall_at_20: float
    mrr_at_10: float
    ndcg_at_10: float
    sample_count: int


def recall_at_k(gold: set[str], ranked: list[str], k: int) -> float:
    if not gold:
        return 1.0 if not ranked[:k] else 0.0
    return len(gold.intersection(ranked[:k])) / len(gold)


def reciprocal_rank(gold: set[str], ranked: list[str], k: int = 10) -> float:
    for index, section_id in enumerate(ranked[:k], start=1):
        if section_id in gold:
            return 1.0 / index
    return 0.0


def ndcg_at_k(gold: set[str], ranked: list[str], k: int = 10) -> float:
    dcg = sum(
        1.0 / math.log2(index + 1)
        for index, section_id in enumerate(ranked[:k], start=1)
        if section_id in gold
    )
    ideal_count = min(len(gold), k)
    ideal = sum(1.0 / math.log2(index + 1) for index in range(1, ideal_count + 1))
    return dcg / ideal if ideal else 1.0


def aggregate_retrieval_metrics(
    samples: list[tuple[set[str], list[str]]],
) -> RetrievalMetrics:
    if not samples:
        return RetrievalMetrics(
            recall_at_5=0,
            recall_at_10=0,
            recall_at_20=0,
            mrr_at_10=0,
            ndcg_at_10=0,
            sample_count=0,
        )
    return RetrievalMetrics(
        recall_at_5=fmean(recall_at_k(gold, ranked, 5) for gold, ranked in samples),
        recall_at_10=fmean(recall_at_k(gold, ranked, 10) for gold, ranked in samples),
        recall_at_20=fmean(recall_at_k(gold, ranked, 20) for gold, ranked in samples),
        mrr_at_10=fmean(reciprocal_rank(gold, ranked) for gold, ranked in samples),
        ndcg_at_10=fmean(ndcg_at_k(gold, ranked) for gold, ranked in samples),
        sample_count=len(samples),
    )

