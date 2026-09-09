from __future__ import annotations

import re
from typing import Protocol

from pydantic import BaseModel, Field, ValidationError


class JSONGenerator(Protocol):
    async def generate_json(self, system: str, user: str) -> dict[str, object]: ...


class ClassifiedIncident(BaseModel):
    question: str = ""
    logs: list[str] = Field(default_factory=list, max_length=10)
    yaml: list[str] = Field(default_factory=list, max_length=10)
    events: list[str] = Field(default_factory=list, max_length=10)


class _ClassificationPayload(BaseModel):
    question: str = ""
    logs: list[str] = Field(default_factory=list, max_length=10)
    yaml: list[str] = Field(default_factory=list, max_length=10)
    events: list[str] = Field(default_factory=list, max_length=10)


class IncidentClassifier:
    """Classify one pasted incident without inventing or rewriting its evidence."""

    def __init__(self, llm: JSONGenerator | None = None) -> None:
        self.llm = llm

    def classify_heuristic(self, raw_input: str) -> ClassifiedIncident:
        return _heuristic_classify(raw_input.strip())

    async def classify(self, raw_input: str) -> ClassifiedIncident:
        value = raw_input.strip()
        fallback = self.classify_heuristic(value)
        if not self.llm or not value:
            return fallback
        try:
            payload = await self.llm.generate_json(
                "You classify one Kubernetes incident paste. Return JSON only. "
                "Do not summarize, translate, redact, edit, or invent content. "
                "Put the user's natural-language request in question; copy exact source blocks "
                "into logs, yaml, or events only when their type is clear. Keep ambiguous lines "
                "in question so no evidence is discarded.",
                "Classify this raw user input exactly:\n" + value,
            )
            parsed = _ClassificationPayload.model_validate(payload)
        except TimeoutError:
            raise
        except (Exception, ValidationError):
            return fallback
        result = ClassifiedIncident(
            question=parsed.question.strip() or fallback.question,
            logs=_clean_blocks(parsed.logs),
            yaml=_clean_blocks(parsed.yaml),
            events=_clean_blocks(parsed.events),
        )
        if not _contains_source(result, value):
            return fallback
        # A YAML/JSON value detached from its key is no longer the same evidence.
        # Keep structured or incompletely partitioned input as a complete document.
        if not _structured_blocks_intact(value, result) or not _complete_line_partition(
            value, result
        ):
            fallback.question = result.question
            if not any((fallback.logs, fallback.yaml, fallback.events)):
                fallback.logs = [value]
            return fallback
        return result


def _clean_blocks(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


def _contains_source(result: ClassifiedIncident, raw_input: str) -> bool:
    # The model may only return exact fragments from the input. This guards
    # against accidental evidence fabrication while still allowing grouping.
    return all(
        value in raw_input
        for value in [result.question, *result.logs, *result.yaml, *result.events]
        if value
    )


def _complete_line_partition(raw_input: str, result: ClassifiedIncident) -> bool:
    covered = bytearray(len(raw_input))
    fragments = [result.question, *result.logs, *result.yaml, *result.events]
    for fragment in fragments:
        if not fragment:
            continue
        start = raw_input.find(fragment)
        end = start + len(fragment)
        if start < 0 or (start and raw_input[start - 1] != "\n"):
            return False
        if end < len(raw_input) and raw_input[end] != "\n":
            return False
        covered[start:end] = b"\x01" * len(fragment)
    return all(mark or char.isspace() for mark, char in zip(covered, raw_input, strict=True))


def _structured_blocks_intact(raw_input: str, result: ClassifiedIncident) -> bool:
    blocks = [*result.logs, *result.yaml, *result.events]
    if raw_input.lstrip().startswith(("{", "[")):
        return raw_input in blocks
    # A YAML document is a contiguous region; a classification boundary cannot
    # detach an indented subtree or top-level field from its resource identity.
    region: list[str] = []
    for line in [*raw_input.splitlines(), "__end_of_input__"]:
        yaml_line = bool(re.match(r"^(?:\s|[\w.-]+\s*:|---\s*$|\.\.\.\s*$|-\s)", line))
        if yaml_line and (region or re.match(r"^(?:apiVersion|kind|metadata|spec):", line)):
            region.append(line)
            continue
        if region:
            text = "\n".join(region).strip()
            if not any(text in block for block in blocks):
                return False
            region = []
    return True


def _heuristic_classify(raw_input: str) -> ClassifiedIncident:
    lines = raw_input.splitlines()
    yaml_lines = [line for line in lines if re.match(r"^\s*(apiVersion|kind|metadata|spec):", line)]
    event_lines = [line for line in lines if re.match(r"^\s*(Normal|Warning)\s+\S+\s+", line)]
    has_yaml = bool(yaml_lines)
    has_events = bool(event_lines) or "Events:" in raw_input
    has_logs = bool(
        re.search(
            r"\b(ERROR|FATAL|panic|exception|CrashLoopBackOff|OOMKilled)\b",
            raw_input,
            re.I,
        )
    )
    question = raw_input
    return ClassifiedIncident(
        question=question,
        logs=[raw_input] if has_logs and not has_yaml and not has_events else [],
        yaml=[raw_input] if has_yaml and not has_events else [],
        events=[raw_input] if has_events and not has_yaml else [],
    )
