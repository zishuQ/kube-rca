from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from cloud_diag.retrieval.models import Candidate

WorkloadKind = Literal["Deployment", "StatefulSet", "DaemonSet"]

_BINARY_UNITS = {
    "ki": 1024,
    "mi": 1024**2,
    "gi": 1024**3,
    "ti": 1024**4,
    "pi": 1024**5,
    "ei": 1024**6,
}
_DECIMAL_UNITS = {
    "k": 1000,
    "m": 1000**2,
    "g": 1000**3,
    "t": 1000**4,
    "p": 1000**5,
    "e": 1000**6,
}
_JVM_UNITS = {"k": 1024, "m": 1024**2, "g": 1024**3}


@dataclass(frozen=True, slots=True)
class MemoryQuantity:
    raw: str
    bytes: int


@dataclass(slots=True)
class ContainerFacts:
    container: str | None = None
    pod_uid: str | None = None
    heap: MemoryQuantity | None = None
    limit: MemoryQuantity | None = None
    reason: str | None = None
    exit_code: int | None = None
    restart_count: int | None = None
    workload_kind: WorkloadKind | None = None
    workload_name: str | None = None
    namespace: str | None = None
    source_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class HeapLimitRelation:
    status: Literal["less", "equal", "greater", "unknown"]
    heap: MemoryQuantity | None
    limit: MemoryQuantity | None
    reason: str


def parse_kubernetes_quantity(value: str) -> MemoryQuantity | None:
    raw = value.strip().replace(" ", "").strip("'\"")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([eE][+-]?\d+)?([A-Za-z]+)?", raw)
    if not match:
        return None
    number = float(match.group(1) + (match.group(2) or ""))
    suffix = (match.group(3) or "").casefold()
    if suffix == "m":
        amount = int(number * 1_000_000) // 1000
        return MemoryQuantity(raw=raw, bytes=amount) if amount >= 0 else None
    if suffix in _BINARY_UNITS:
        amount = int(number * _BINARY_UNITS[suffix])
    elif suffix in _DECIMAL_UNITS:
        amount = int(number * _DECIMAL_UNITS[suffix])
    elif suffix == "":
        amount = int(number)
    else:
        return None
    if amount < 0:
        return None
    return MemoryQuantity(raw=raw, bytes=amount)


def parse_jvm_xmx(value: str) -> MemoryQuantity | None:
    match = re.search(r"-Xmx(\d+(?:\.\d+)?)([kKmMgG])\b", value)
    if not match:
        return None
    number = float(match.group(1))
    amount = int(number * _JVM_UNITS[match.group(2).casefold()])
    return MemoryQuantity(raw=match.group(0), bytes=amount)


def compare_heap_and_limit(
    heap: MemoryQuantity | None, limit: MemoryQuantity | None
) -> HeapLimitRelation:
    if heap is None or limit is None:
        return HeapLimitRelation("unknown", heap, limit, "HEAP_OR_LIMIT_UNPARSED")
    if heap.bytes > limit.bytes:
        return HeapLimitRelation("greater", heap, limit, "HEAP_EXCEEDS_LIMIT")
    if heap.bytes == limit.bytes:
        return HeapLimitRelation("equal", heap, limit, "HEAP_EQUALS_LIMIT")
    return HeapLimitRelation("less", heap, limit, "HEAP_BELOW_LIMIT")


def extract_container_facts(
    incident_items: list[tuple[str, Candidate]],
    question: str,
) -> ContainerFacts:
    facts = ContainerFacts()
    incident_text = "\n".join(item[1].text for item in incident_items)
    combined = f"{incident_text}\n{question}" if question else incident_text
    facts.pod_uid = _first(r"(?:uid|podUID)\s*[:=]\s*([0-9a-fA-F-]{8,})", incident_text)
    facts.namespace = _first(r"namespace:\s*([a-z0-9.-]+)", combined)
    facts.workload_kind, facts.workload_name = _workload(incident_items, question)
    containers = _split_containers(incident_items)
    if len(containers) == 1:
        facts.container = next(iter(containers))
        facts.heap, facts.limit, facts.reason, facts.exit_code, facts.restart_count = (
            containers[facts.container]
        )
        facts.source_ids = [item[0] for item in incident_items]
        return facts
    if len(containers) > 1:
        # Multiple containers: keep identity but do not join heap/limit across them.
        facts.container = None
        facts.source_ids = [item[0] for item in incident_items]
        reasons = {item[2] for item in containers.values() if item[2]}
        exits = {item[3] for item in containers.values() if item[3] is not None}
        restarts = {item[4] for item in containers.values() if item[4] is not None}
        if len(reasons) == 1:
            facts.reason = next(iter(reasons))
        if len(exits) == 1:
            facts.exit_code = next(iter(exits))
        if len(restarts) == 1:
            facts.restart_count = next(iter(restarts))
        return facts
    facts.heap = parse_jvm_xmx(incident_text)
    limit_raw = _memory_limit_raw(incident_text)
    facts.limit = parse_kubernetes_quantity(limit_raw) if limit_raw else None
    facts.reason = _termination_reason(incident_text)
    facts.exit_code = _int_field(r"exitCode:\s*(-?\d+)", incident_text)
    facts.restart_count = _int_field(r"restartCount:\s*(\d+)", incident_text)
    facts.source_ids = [item[0] for item in incident_items]
    return facts


def _split_containers(
    incident_items: list[tuple[str, Candidate]],
) -> dict[
    str, tuple[MemoryQuantity | None, MemoryQuantity | None, str | None, int | None, int | None]
]:
    result: dict[
        str, tuple[MemoryQuantity | None, MemoryQuantity | None, str | None, int | None, int | None]
    ] = {}
    for _evidence_id, candidate in incident_items:
        for name, block in _container_blocks(candidate.text):
            heap = parse_jvm_xmx(block)
            limit_raw = _memory_limit_raw(block)
            limit = parse_kubernetes_quantity(limit_raw) if limit_raw else None
            reason = _termination_reason(block)
            exit_code = _int_field(r"exitCode:\s*(-?\d+)", block)
            restart_count = _int_field(r"restartCount:\s*(\d+)", block)
            previous = result.get(name)
            if previous is None:
                result[name] = (heap, limit, reason, exit_code, restart_count)
                continue
            result[name] = (
                previous[0] or heap,
                previous[1] or limit,
                previous[2] or reason,
                previous[3] if previous[3] is not None else exit_code,
                previous[4] if previous[4] is not None else restart_count,
            )
    return result


def _container_blocks(text: str) -> list[tuple[str, str]]:
    named = re.findall(
        r"(?:container(?:Statuses)?|name):\s*([A-Za-z0-9][A-Za-z0-9.-]*)",
        text,
    )
    if len(set(named)) >= 2:
        parts = re.split(r"(?=name:\s*[A-Za-z0-9][A-Za-z0-9.-]*)", text)
        blocks: list[tuple[str, str]] = []
        for part in parts:
            match = re.search(r"name:\s*([A-Za-z0-9][A-Za-z0-9.-]*)", part)
            if match:
                blocks.append((match.group(1), part))
        if blocks:
            return blocks
    if named:
        return [(named[0], text)]
    return []


def _memory_limit_raw(text: str) -> str | None:
    match = re.search(
        r"limits:\s*\n(?:[ \t].*\n){0,8}?[ \t]+memory:\s*[\"']?"
        r"(\d+(?:\.\d+)?\s*(?:Ki|Mi|Gi|Ti|Pi|Ei|[kKmMgGtTpPeE]|m)?)",
        text,
    )
    if match:
        return match.group(1)
    match = re.search(
        r"memory(?:Limit)?\s*[:=]\s*[\"']?(\d+(?:\.\d+)?\s*(?:Ki|Mi|Gi|Ti|[kKmMgGtT]))",
        text,
        re.IGNORECASE,
    )
    return match.group(1) if match else None


def _termination_reason(text: str) -> str | None:
    match = re.search(r"(?:reason|lastState[^:\n]*reason)\s*[:=]\s*([A-Za-z]+)", text)
    if match:
        return match.group(1)
    match = re.search(r"\b(OOMKilled|Error|Completed|Unknown)\b", text)
    return match.group(1) if match else None


def _workload(
    incident_items: list[tuple[str, Candidate]], question: str
) -> tuple[WorkloadKind | None, str | None]:
    text = "\n".join([question, *(item[1].text for item in incident_items)])
    titles = " ".join(item[1].title for item in incident_items)
    for kind in ("StatefulSet", "DaemonSet", "Deployment"):
        match = re.search(rf"kind:\s*{kind}\b", text, re.IGNORECASE)
        if match:
            name = _first(r"(?:metadata:\s*\n\s*)?name:\s*([a-z0-9.-]+)", text)
            title_match = re.search(rf"{kind}/([a-z0-9.-]+)", titles, re.IGNORECASE)
            return kind, (title_match.group(1) if title_match else name)
        title_match = re.search(rf"{kind}/([a-z0-9.-]+)", titles, re.IGNORECASE)
        if title_match:
            return kind, title_match.group(1)
    return None, None


def _first(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1) if match else None


def _int_field(pattern: str, text: str) -> int | None:
    match = re.search(pattern, text)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None
