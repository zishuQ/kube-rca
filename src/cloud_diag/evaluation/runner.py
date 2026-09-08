from __future__ import annotations

import argparse
import json
from pathlib import Path

from cloud_diag.evaluation.citation_metrics import (
    calculate_citation_metrics,
    terminology_preservation,
)
from cloud_diag.evaluation.dataset import EvaluationCase, EvaluationPrediction, load_jsonl
from cloud_diag.evaluation.retrieval_metrics import aggregate_retrieval_metrics


def evaluate(dataset_path: Path, predictions_path: Path) -> dict[str, object]:
    cases = [
        item
        for item in load_jsonl(dataset_path, EvaluationCase)
        if isinstance(item, EvaluationCase)
    ]
    predictions = [
        item
        for item in load_jsonl(predictions_path, EvaluationPrediction)
        if isinstance(item, EvaluationPrediction)
    ]
    seen_ids: list[str] = []
    duplicate_prediction_ids: list[str] = []
    prediction_by_id: dict[str, EvaluationPrediction] = {}
    for item in predictions:
        if item.id in prediction_by_id:
            duplicate_prediction_ids.append(item.id)
            continue
        prediction_by_id[item.id] = item
        seen_ids.append(item.id)
    case_ids = {case.id for case in cases}
    missing_ids = sorted(case_ids - set(prediction_by_id))
    unknown_ids = sorted(set(prediction_by_id) - case_ids)
    retrieval_samples: list[tuple[set[str], list[str]]] = []
    citation_rows: list[dict[str, float]] = []
    terminology_scores: list[float] = []
    for case in cases:
        prediction = prediction_by_id.get(case.id)
        if not prediction:
            retrieval_samples.append(({item.section_id for item in case.gold_evidence}, []))
            terminology_scores.append(0.0 if case.expected_terms else 1.0)
            continue
        gold = {item.section_id for item in case.gold_evidence}
        retrieval_samples.append((gold, prediction.ranked_section_ids))
        metrics = calculate_citation_metrics(prediction.claims, prediction.citations, gold)
        citation_rows.append(metrics.model_dump())
        terminology_scores.append(terminology_preservation(case.expected_terms, prediction.answer))
    retrieval = aggregate_retrieval_metrics(retrieval_samples)
    citation_average = _average_rows(citation_rows)
    return {
        "retrieval": retrieval.model_dump(),
        "citation": citation_average,
        "terminology_preservation": (
            sum(terminology_scores) / len(terminology_scores) if terminology_scores else 0.0
        ),
        "missing_predictions": len(missing_ids),
        "missing_prediction_ids": missing_ids,
        "unknown_prediction_ids": unknown_ids,
        "duplicate_prediction_ids": duplicate_prediction_ids,
        "metrics_version": "eval-runner-v2",
    }


def _average_rows(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    keys = [
        "major_claim_coverage",
        "grounded_major_claim_coverage",
        "citation_resolvability",
        "citation_correctness",
        "speculation_rate",
        "abstention_rate",
        "speculation_label_precision",
    ]
    return {key: sum(row[key] for row in rows) / len(rows) for key in keys}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate cloud-native RAG predictions")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(args.dataset, args.predictions)
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(serialized + "\n", encoding="utf-8")
    else:
        print(serialized)


if __name__ == "__main__":
    main()
