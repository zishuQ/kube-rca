from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class GoldEvidence(BaseModel):
    source_id: str
    section_id: str
    url: str
    language: Literal["zh-CN", "en", "mixed"]
    commit_sha: str


class EvaluationArtifacts(BaseModel):
    logs: list[str] = Field(default_factory=list)
    yaml: list[str] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)


class EvaluationCase(BaseModel):
    id: str
    language: Literal["zh-CN", "en", "mixed"]
    product: Literal["kubernetes"]
    product_versions: list[str]
    input_type: list[str]
    question: str
    artifacts: EvaluationArtifacts = Field(default_factory=EvaluationArtifacts)
    gold_evidence: list[GoldEvidence]
    gold_claims: list[str] = Field(default_factory=list)
    acceptable_inferences: list[str] = Field(default_factory=list)
    expected_terms: list[str] = Field(default_factory=list)
    difficulty: Literal["single_hop", "multi_hop", "negative", "adversarial"]
    tags: list[str] = Field(default_factory=list)


class EvaluationPrediction(BaseModel):
    id: str
    ranked_section_ids: list[str]
    answer: str = ""
    claims: list[dict[str, object]] = Field(default_factory=list)
    citations: list[dict[str, object]] = Field(default_factory=list)
    elapsed_ms: int | None = None


def load_jsonl(path: Path, model: type[BaseModel]) -> list[BaseModel]:
    records: list[BaseModel] = []
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                records.append(model.model_validate(json.loads(line)))
            except Exception as exc:
                raise ValueError(f"Invalid JSONL record at line {line_number}") from exc
    return records
