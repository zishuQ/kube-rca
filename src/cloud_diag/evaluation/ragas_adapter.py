from __future__ import annotations

from typing import Any


class RagasUnavailable(RuntimeError):
    pass


def evaluate_with_ragas(records: list[dict[str, Any]]) -> dict[str, float]:
    """Adapter around RAGAS; installed only with the project's ``eval`` extra."""
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import context_precision, context_recall, faithfulness
    except ImportError as exc:
        raise RagasUnavailable("Install the eval extra to run RAGAS metrics") from exc
    dataset = Dataset.from_list(records)
    result = evaluate(
        dataset,
        metrics=[faithfulness, context_precision, context_recall],
    )
    output = result.to_pandas().mean(numeric_only=True).to_dict()
    return {str(key): float(value) for key, value in output.items()}

