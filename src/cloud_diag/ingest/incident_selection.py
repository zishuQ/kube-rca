from __future__ import annotations

import re
from collections import Counter, deque

from cloud_diag.retrieval.models import Candidate

INCIDENT_CANDIDATE_LIMIT = 20
_SIGNAL = re.compile(
    r"OOMKilled|CrashLoopBackOff|FailedScheduling|Evicted|ImagePullBackOff|"
    r"\b(?:ERROR|FATAL|panic|failed|Warning)\b",
    re.I,
)


def select_incident_evidence(candidates: list[Candidate]) -> list[Candidate]:
    """Cover each input before taking another section from the same input.

    Caller orders inputs with classified raw material first and interleaves
    kinds. Within an input, fault signals precede ordinary sections. Omission
    metadata accompanies every selected candidate, including after hydration.
    """
    groups: dict[str, list[Candidate]] = {}
    for candidate in candidates:
        groups.setdefault(candidate.file_source, []).append(candidate)
    queues = [
        deque(sorted(items, key=lambda item: not bool(_SIGNAL.search(item.text))))
        for items in groups.values()
    ]
    selected: list[Candidate] = []
    while queues and len(selected) < INCIDENT_CANDIDATE_LIMIT:
        for queue in queues:
            if queue and len(selected) < INCIDENT_CANDIDATE_LIMIT:
                selected.append(queue.popleft())
        queues = [queue for queue in queues if queue]
    omitted = Counter(item.file_source for queue in queues for item in queue)
    coverage = {
        "total_sections": len(candidates),
        "selected_sections": len(selected),
        "omitted_sections": len(candidates) - len(selected),
        "omitted_by_source": dict(omitted),
    }
    return [
        item.model_copy(
            update={
                "rank": index,
                "metadata": {**item.metadata, "incident_selection": coverage},
            }
        )
        for index, item in enumerate(selected, start=1)
    ]


def incident_evidence_warnings(candidates: list[Candidate]) -> list[str]:
    for candidate in candidates:
        if candidate.source_tier != "incident":
            continue
        coverage = candidate.metadata.get("incident_selection")
        if isinstance(coverage, dict) and coverage.get("omitted_sections", 0):
            sources = coverage.get("omitted_by_source", {})
            return [
                "INCIDENT_EVIDENCE_TRUNCATED: "
                f"已选择 {coverage['selected_sections']}/{coverage['total_sections']} 个证据片段；"
                f"省略 {coverage['omitted_sections']} 个。未完整纳入的附件："
                + ", ".join(f"{path} ({count})" for path, count in sources.items())
            ]
    return []
