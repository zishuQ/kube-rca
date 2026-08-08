from __future__ import annotations

from pathlib import Path

from cloud_diag.db.connection import Database
from cloud_diag.evaluation.ab import ExperimentDefinition, ExperimentService
from cloud_diag.evaluation.citation_metrics import calculate_citation_metrics
from cloud_diag.evaluation.dataset import EvaluationCase, load_jsonl
from cloud_diag.evaluation.retrieval_metrics import aggregate_retrieval_metrics


def test_retrieval_and_citation_metrics() -> None:
    retrieval = aggregate_retrieval_metrics(
        [({"a", "b"}, ["a", "x", "b"]), ({"z"}, ["x", "z"])]
    )
    assert retrieval.recall_at_5 == 1.0
    assert 0 < retrieval.mrr_at_10 <= 1

    citation = calculate_citation_metrics(
        [{"major": True, "status": "supported", "citation_ids": ["c1"]}],
        [{"id": "c1", "verified": True, "section_id": "a"}],
        {"a"},
    )
    assert citation.major_claim_coverage == 1
    assert citation.citation_correctness == 1


def test_experiment_assignment_is_stable(database: Database) -> None:
    service = ExperimentService(database)
    experiment_id = service.create(
        ExperimentDefinition(name="fusion", variants=["A", "B"], salt="0123456789abcdef")
    )
    first = service.assign(experiment_id, "subject-42")
    second = service.assign(experiment_id, "subject-42")
    assert first.variant == second.variant


def test_starter_dataset_covers_products_and_difficulty_classes() -> None:
    root = Path(__file__).resolve().parents[2]
    records = load_jsonl(root / "eval/datasets/cloud_native_sample.jsonl", EvaluationCase)
    cases = [item for item in records if isinstance(item, EvaluationCase)]
    assert {item.product for item in cases} == {"kubernetes"}
    assert {item.difficulty for item in cases}.issuperset(
        {"single_hop", "multi_hop", "negative", "adversarial"}
    )
