from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal, DecimalException, localcontext
from typing import Any, Literal, cast

import yaml

from cloud_diag.retrieval.models import Candidate

WorkloadKind = Literal["Deployment", "StatefulSet", "DaemonSet", "Pod"]

_BINARY_UNITS = {
    "Ki": 1024,
    "Mi": 1024**2,
    "Gi": 1024**3,
    "Ti": 1024**4,
    "Pi": 1024**5,
    "Ei": 1024**6,
}
_DECIMAL_UNITS = {
    "k": 1000,
    "K": 1000,
    "M": 1000**2,
    "G": 1000**3,
    "T": 1000**4,
    "P": 1000**5,
    "E": 1000**6,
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
    """Parse a Kubernetes resource Quantity. ``m`` is milli; ``M`` is decimal mega."""

    raw = value.strip().replace(" ", "").strip("'\"")
    if len(raw) > 128:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([eE][+-]?\d+)?([A-Za-z]+)?", raw)
    if not match or (match.group(2) and match.group(3)):
        return None
    try:
        with localcontext() as context:
            context.prec = 40
            context.Emax = 64
            context.Emin = -64
            number = Decimal(match.group(1) + (match.group(2) or ""))
            if not number.is_finite() or number < 0 or number.adjusted() > 18:
                return None
            amount = _quantity_bytes(number, match.group(3) or "")
            if not amount.is_finite() or amount < 0 or amount > 2**63 - 1:
                return None
            return MemoryQuantity(raw=raw, bytes=int(amount))
    except (DecimalException, ValueError, OverflowError):
        return None


def _quantity_bytes(number: Decimal, suffix: str) -> Decimal:
    if suffix == "m":
        return (number / Decimal(1000)).to_integral_value(rounding=ROUND_CEILING)
    if suffix in _BINARY_UNITS:
        return (number * Decimal(_BINARY_UNITS[suffix])).to_integral_value(rounding=ROUND_CEILING)
    folded = {key.casefold(): key for key in _BINARY_UNITS}
    if suffix.casefold() in folded and suffix.endswith(("i", "I")):
        canonical = folded[suffix.casefold()]
        return (number * Decimal(_BINARY_UNITS[canonical])).to_integral_value(
            rounding=ROUND_CEILING
        )
    if suffix in _DECIMAL_UNITS:
        return (number * Decimal(_DECIMAL_UNITS[suffix])).to_integral_value(rounding=ROUND_CEILING)
    if suffix == "":
        return number.to_integral_value(rounding=ROUND_CEILING)
    raise ValueError(f"unsupported quantity suffix {suffix!r}")


def parse_jvm_xmx(value: str) -> MemoryQuantity | None:
    match = re.search(r"-Xmx(\d+(?:\.\d+)?)([kKmMgG])\b", value)
    if not match:
        return None
    number = Decimal(match.group(1))
    amount = int(number * Decimal(_JVM_UNITS[match.group(2).casefold()]))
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
    parsed: list[tuple[str, _ParsedContainer]] = []
    for evidence_id, candidate in incident_items:
        for item in _parse_candidate(candidate.text):
            item.source_ids = [evidence_id]
            parsed.append((evidence_id, item))
    identities = {(item.pod_uid, item.container) for _, item in parsed if item.container}
    if len({uid for uid, _ in identities if uid}) > 1:
        return ContainerFacts(source_ids=[item[0] for item in incident_items])
    if len(parsed) == 1:
        facts = _facts_from_parsed(parsed[0][0], parsed[0][1], incident_items)
        if facts.workload_kind is None:
            kind, name = _workload(incident_items, question)
            facts.workload_kind = kind
            facts.workload_name = facts.workload_name or name
        if facts.namespace is None:
            facts.namespace = _first(r"namespace:\s*([a-z0-9.-]+)", question) or facts.namespace
        return facts
    if (
        len({item.container for _, item in parsed if item.container}) == 1
        and len({item.pod_uid for _, item in parsed if item.pod_uid}) <= 1
    ):
        merged = _merge_same_identity(parsed)
        if merged is not None:
            return _facts_from_parsed(parsed[0][0], merged, incident_items)
    if not parsed:
        return _unstructured_facts(incident_items, question)
    return ContainerFacts(source_ids=[item[0] for item in incident_items])


@dataclass(slots=True)
class _ParsedContainer:
    container: str | None = None
    pod_uid: str | None = None
    namespace: str | None = None
    heap: MemoryQuantity | None = None
    limit: MemoryQuantity | None = None
    reason: str | None = None
    exit_code: int | None = None
    restart_count: int | None = None
    workload_kind: WorkloadKind | None = None
    workload_name: str | None = None
    source_ids: list[str] = field(default_factory=list)


def _facts_from_parsed(
    evidence_id: str,
    parsed: _ParsedContainer,
    incident_items: list[tuple[str, Candidate]],
) -> ContainerFacts:
    return ContainerFacts(
        container=parsed.container,
        pod_uid=parsed.pod_uid,
        heap=parsed.heap,
        limit=parsed.limit,
        reason=parsed.reason,
        exit_code=parsed.exit_code,
        restart_count=parsed.restart_count,
        workload_kind=parsed.workload_kind,
        workload_name=parsed.workload_name,
        namespace=parsed.namespace,
        source_ids=list(
            dict.fromkeys(
                parsed.source_ids
                or ([evidence_id] if evidence_id else [item[0] for item in incident_items])
            )
        ),
    )


def _merge_same_identity(
    parsed: list[tuple[str, _ParsedContainer]],
) -> _ParsedContainer | None:
    if not parsed:
        return None
    merged = parsed[0][1]
    for _, item in parsed[1:]:
        if not _same_identity(merged, item):
            return None
        for name in ("heap", "limit", "reason", "exit_code", "restart_count"):
            left, right = getattr(merged, name), getattr(item, name)
            if left is not None and right is not None:
                if isinstance(left, MemoryQuantity) and isinstance(right, MemoryQuantity):
                    if left.bytes != right.bytes:
                        return None
                elif left != right:
                    return None
        merged.heap = merged.heap or item.heap
        merged.limit = merged.limit or item.limit
        merged.reason = merged.reason or item.reason
        merged.exit_code = merged.exit_code if merged.exit_code is not None else item.exit_code
        merged.restart_count = (
            merged.restart_count if merged.restart_count is not None else item.restart_count
        )
        merged.pod_uid = merged.pod_uid or item.pod_uid
        merged.namespace = merged.namespace or item.namespace
        merged.workload_kind = merged.workload_kind or item.workload_kind
        merged.workload_name = merged.workload_name or item.workload_name
        merged.container = merged.container or item.container
        merged.source_ids = list(dict.fromkeys([*merged.source_ids, *item.source_ids]))
    return merged


def _same_identity(left: _ParsedContainer, right: _ParsedContainer) -> bool:
    if not left.container or left.container != right.container:
        return False
    for name in ("namespace", "workload_kind", "workload_name"):
        a, b = getattr(left, name), getattr(right, name)
        if a and b and a != b:
            return False
    if left.pod_uid or right.pod_uid:
        return bool(left.pod_uid and left.pod_uid == right.pod_uid)
    return bool(
        left.namespace
        and left.namespace == right.namespace
        and left.workload_kind == right.workload_kind == "Pod"
        and left.workload_name
        and left.workload_name == right.workload_name
    )


def _parse_candidate(text: str) -> list[_ParsedContainer]:
    documents = _load_documents(text)
    parsed: list[_ParsedContainer] = []
    for document in documents:
        parsed.extend(_parse_workload(document))
    if parsed:
        return parsed
    fallback = _unstructured_container(text)
    return [fallback] if fallback.container or fallback.heap or fallback.limit else []


def _load_documents(text: str) -> list[Any]:
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, dict):
            return [loaded]
        if isinstance(loaded, list):
            return [item for item in loaded if isinstance(item, dict)]
    try:
        loaded = list(yaml.safe_load_all(text))
    except yaml.YAMLError:
        return []
    return [item for item in loaded if isinstance(item, dict)]


def _parse_workload(document: dict[str, Any]) -> list[_ParsedContainer]:
    kind = str(document.get("kind") or "")
    metadata: dict[str, Any] = (
        document["metadata"] if isinstance(document.get("metadata"), dict) else {}
    )
    spec: dict[str, Any] = document["spec"] if isinstance(document.get("spec"), dict) else {}
    status: dict[str, Any] = document["status"] if isinstance(document.get("status"), dict) else {}
    pod_uid = str(metadata.get("uid") or "") or None
    namespace = str(metadata.get("namespace") or "") or None
    workload_name = str(metadata.get("name") or "") or None
    workload_kind = cast(
        WorkloadKind | None,
        kind if kind in {"Deployment", "StatefulSet", "DaemonSet", "Pod"} else None,
    )
    containers = spec.get("containers")
    if kind in {"Deployment", "StatefulSet", "DaemonSet"}:
        template: dict[str, Any] = (
            spec["template"] if isinstance(spec.get("template"), dict) else {}
        )
        pod_spec: dict[str, Any] = (
            template["spec"] if isinstance(template.get("spec"), dict) else {}
        )
        containers = pod_spec.get("containers")
        metadata = template["metadata"] if isinstance(template.get("metadata"), dict) else metadata
    if not isinstance(containers, list):
        return []
    statuses = {
        str(item.get("name") or ""): item
        for item in status.get("containerStatuses") or []
        if isinstance(item, dict)
    }
    result: list[_ParsedContainer] = []
    for container in containers:
        if not isinstance(container, dict):
            continue
        name = str(container.get("name") or "") or None
        if not name:
            continue
        result.append(
            _ParsedContainer(
                container=name,
                pod_uid=pod_uid,
                namespace=namespace,
                heap=parse_jvm_xmx(_container_env_text(container)),
                limit=_container_memory_limit(container),
                reason=_status_reason(statuses.get(name)),
                exit_code=_status_exit(statuses.get(name)),
                restart_count=_status_restarts(statuses.get(name)),
                workload_kind=workload_kind,
                workload_name=workload_name,
            )
        )
    return result


def _container_env_text(container: dict[str, Any]) -> str:
    parts = [str(container.get("command") or ""), str(container.get("args") or "")]
    env = container.get("env")
    if isinstance(env, list):
        for item in env:
            if isinstance(item, dict):
                parts.append(str(item.get("value") or ""))
    return " ".join(parts)


def _container_memory_limit(container: dict[str, Any]) -> MemoryQuantity | None:
    resources = container.get("resources")
    if not isinstance(resources, dict):
        return None
    limits = resources.get("limits")
    if not isinstance(limits, dict):
        return None
    raw = limits.get("memory")
    if raw is None:
        return None
    return parse_kubernetes_quantity(str(raw))


def _termination(status: dict[str, Any] | None) -> dict[str, Any] | None:
    """Select one termination record; never combine current and previous fields."""
    if not status:
        return None
    for key in ("state", "lastState"):
        block = status.get(key)
        if isinstance(block, dict):
            terminated = block.get("terminated")
            if isinstance(terminated, dict):
                return terminated
    return None


def _status_reason(status: dict[str, Any] | None) -> str | None:
    terminated = _termination(status)
    if terminated and terminated.get("reason"):
        return str(terminated["reason"])
    return None


def _status_exit(status: dict[str, Any] | None) -> int | None:
    terminated = _termination(status)
    if terminated and terminated.get("exitCode") is not None:
        try:
            return int(terminated["exitCode"])
        except (TypeError, ValueError):
            return None
    return None


def _status_restarts(status: dict[str, Any] | None) -> int | None:
    if not status or status.get("restartCount") is None:
        return None
    try:
        return int(status["restartCount"])
    except (TypeError, ValueError):
        return None


def _unstructured_container(text: str) -> _ParsedContainer:
    return _ParsedContainer(
        container=_first(r"(?:container(?:Statuses)?):\s*([A-Za-z0-9][A-Za-z0-9.-]*)", text),
        pod_uid=_first(r"(?:uid|podUID)\s*[:=]\s*([0-9a-fA-F-]{8,})", text),
        namespace=_first(r"namespace:\s*([a-z0-9.-]+)", text),
        heap=parse_jvm_xmx(text),
        limit=parse_kubernetes_quantity(_memory_limit_raw(text) or "")
        if _memory_limit_raw(text)
        else None,
        reason=_termination_reason(text),
        exit_code=_int_field(r"exitCode:\s*(-?\d+)", text),
        restart_count=_int_field(r"restartCount:\s*(\d+)", text),
    )


def _unstructured_facts(
    incident_items: list[tuple[str, Candidate]], question: str
) -> ContainerFacts:
    incident_text = "\n".join(item[1].text for item in incident_items)
    parsed = [_unstructured_container(item[1].text) for item in incident_items]
    uids = {item.pod_uid for item in parsed if item.pod_uid}
    if len(uids) > 1:
        return ContainerFacts(source_ids=[item[0] for item in incident_items])
    if len(incident_items) == 1:
        item = parsed[0]
        kind, name = _workload(incident_items, question)
        return ContainerFacts(
            container=item.container,
            pod_uid=item.pod_uid,
            heap=item.heap,
            limit=item.limit,
            reason=item.reason,
            exit_code=item.exit_code,
            restart_count=item.restart_count,
            workload_kind=kind,
            workload_name=name,
            namespace=item.namespace,
            source_ids=[incident_items[0][0]],
        )
    return ContainerFacts(
        heap=parse_jvm_xmx(incident_text) if len(incident_items) <= 1 else None,
        limit=None,
        reason=_termination_reason(incident_text) if len(uids) <= 1 else None,
        source_ids=[item[0] for item in incident_items],
    )


def _memory_limit_raw(text: str) -> str | None:
    match = re.search(
        r"limits:\s*\n(?:[ \t].*\n){0,8}?[ \t]+memory:\s*[\"']?"
        r"(\d+(?:\.\d+)?\s*(?:Ki|Mi|Gi|Ti|Pi|Ei|[kKMGTPE]|m)?)",
        text,
    )
    if match:
        return match.group(1)
    match = re.search(
        r"memory(?:Limit)?\s*[:=]\s*[\"']?(\d+(?:\.\d+)?\s*(?:Ki|Mi|Gi|Ti|[kKMGTPE]))",
        text,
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
    for kind in ("StatefulSet", "DaemonSet", "Deployment", "Pod"):
        match = re.search(rf"kind:\s*{kind}\b", text, re.IGNORECASE)
        if match:
            name = _first(r"metadata:\s*\n(?:[ \t].*\n)*?[ \t]+name:\s*([a-z0-9.-]+)", text)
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
