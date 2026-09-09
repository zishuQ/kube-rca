from __future__ import annotations

from pathlib import Path

from cloud_diag.evaluation.citation_metrics import calculate_citation_metrics
from cloud_diag.evaluation.dataset import EvaluationCase, load_jsonl
from cloud_diag.evaluation.retrieval_metrics import aggregate_retrieval_metrics, ndcg_at_k
from cloud_diag.evaluation.runner import evaluate


def test_retrieval_and_citation_metrics() -> None:
    retrieval = aggregate_retrieval_metrics(
        [({"a", "b"}, ["a", "x", "b"]), ({"z"}, ["x", "z"])]
    )
    assert retrieval.recall_at_5 == 1.0
    assert 0 < retrieval.mrr_at_10 <= 1

    citation = calculate_citation_metrics(
        [{"major": True, "status": "supported", "citation_ids": ["c1"]}],
        [
            {
                "id": "c1",
                "verified": True,
                "section_id": "a",
                "support_status": "supported",
            }
        ],
        {"a"},
    )
    assert citation.major_claim_coverage == 1
    assert citation.citation_correctness == 1


def test_starter_dataset_covers_products_and_difficulty_classes() -> None:
    root = Path(__file__).resolve().parents[2]
    records = load_jsonl(root / "eval/datasets/cloud_native_sample.jsonl", EvaluationCase)
    cases = [item for item in records if isinstance(item, EvaluationCase)]
    assert {item.product for item in cases} == {"kubernetes"}
    assert {item.difficulty for item in cases}.issuperset(
        {"single_hop", "multi_hop", "negative", "adversarial"}
    )
    assert not any(
        "replace-after-corpus-import" in evidence.section_id
        for item in cases
        for evidence in item.gold_evidence
    )
    expected_scenarios = {
        "CrashLoopBackOff",
        "OOMKilled",
        "ReadinessProbe",
        "ImagePullBackOff",
        "FailedScheduling",
    }
    covered_terms = {term for item in cases for term in item.expected_terms}
    assert expected_scenarios.issubset(covered_terms)


def test_a30_duplicate_ranks_do_not_inflate_ndcg() -> None:
    unique = ndcg_at_k({"S1"}, ["S1"])
    duplicated = ndcg_at_k({"S1"}, ["S1", "S1"])
    assert unique == duplicated == 1.0
    later_dup = ndcg_at_k({"S1"}, ["S2", "S1", "S1"])
    assert 0 < later_dup <= 1
    assert ndcg_at_k(set(), []) == 1.0
    assert ndcg_at_k(set(), ["S1"]) == 0.0
    assert ndcg_at_k({"S1"}, []) == 0.0


def test_a31_speculation_without_citations_is_zero_grounded_coverage() -> None:
    zero = calculate_citation_metrics(
        [{"major": True, "status": "speculation", "citation_ids": []}],
        [],
        {"S1"},
    )
    assert zero.major_claim_coverage == 0
    assert zero.speculation_rate == 1
    unverified = calculate_citation_metrics(
        [{"major": True, "status": "supported", "citation_ids": ["c1"]}],
        [{"id": "c1", "verified": False, "section_id": "S1", "support_status": "unknown"}],
        {"S1"},
    )
    assert unverified.major_claim_coverage == 0
    missing_status = calculate_citation_metrics(
        [{"major": True, "status": "supported", "citation_ids": ["c1"]}],
        [{"id": "c1", "verified": True, "section_id": "S1"}],
        {"S1"},
    )
    assert missing_status.grounded_major_claim_coverage == 0
    positive = calculate_citation_metrics(
        [{"major": True, "status": "supported", "citation_ids": ["c1"]}],
        [
            {
                "id": "c1",
                "verified": True,
                "section_id": "S1",
                "support_status": "supported",
            }
        ],
        {"S1"},
    )
    assert positive.major_claim_coverage == 1


def test_a32_missing_and_unknown_prediction_ids_are_reported(tmp_path: Path) -> None:
    dataset = tmp_path / "cases.jsonl"
    predictions = tmp_path / "preds.jsonl"
    dataset.write_text(
        '{"id":"c1","language":"en","product":"kubernetes","product_versions":["1.31"],'
        '"input_type":["question"],"question":"q","gold_evidence":[],"difficulty":"single_hop"}\n'
        '{"id":"c2","language":"en","product":"kubernetes","product_versions":["1.31"],'
        '"input_type":["question"],"question":"q","gold_evidence":[],"difficulty":"negative"}\n',
        encoding="utf-8",
    )
    predictions.write_text(
        '{"id":"c1","ranked_section_ids":["S1"]}\n'
        '{"id":"c1","ranked_section_ids":["S1"]}\n'
        '{"id":"unknown","ranked_section_ids":["Sx"]}\n',
        encoding="utf-8",
    )
    result = evaluate(dataset, predictions)
    assert result["missing_predictions"] == 1
    assert result["missing_prediction_ids"] == ["c2"]
    assert result["unknown_prediction_ids"] == ["unknown"]
    assert result["duplicate_prediction_ids"] == ["c1"]
    assert result["retrieval"]["sample_count"] == 2
