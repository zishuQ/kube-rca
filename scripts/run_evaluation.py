from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import httpx

from cloud_diag.bootstrap import load_env


def main() -> None:
    load_env()
    parser = argparse.ArgumentParser(description="Run a JSONL dataset through the diagnosis API")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--api-key", default=os.getenv("CLOUD_DIAG_API_KEY", ""))
    parser.add_argument("--force-depth", choices=["fast", "deep"])
    args = parser.parse_args()

    headers = {"Content-Type": "application/json"}
    if args.api_key:
        headers["X-API-Key"] = args.api_key
    predictions: list[dict[str, Any]] = []
    with httpx.Client(
        base_url=args.base_url.rstrip("/"), headers=headers, timeout=90, trust_env=False
    ) as client:
        for case in _records(args.dataset):
            request = {
                "question": case["question"],
                "artifacts": case.get("artifacts", {}),
                "products": [case["product"]],
                "product_versions": case.get("product_versions", []),
                **({"force_depth": args.force_depth} if args.force_depth else {}),
            }
            response = client.post("/api/v1/diagnoses", json=request)
            response.raise_for_status()
            result = response.json()
            answer = result["answer"]
            predictions.append(
                {
                    "id": case["id"],
                    "ranked_section_ids": result["retrieved_section_ids"],
                    "answer": "\n".join(
                        [answer["summary"], *[item["text"] for item in answer["claims"]]]
                    ),
                    "claims": answer["claims"],
                    "citations": answer["citations"],
                    "elapsed_ms": result["elapsed_ms"],
                }
            )
    args.output.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in predictions),
        encoding="utf-8",
    )


def _records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


if __name__ == "__main__":
    main()
