from __future__ import annotations

import re
from typing import Literal

from cloud_diag.answer.models import Citation

SupportStatus = Literal["supported", "unsupported", "unknown"]

_TOPIC_TERMS = (
    "OOMKilled",
    "CrashLoopBackOff",
    "ReadinessProbe",
    "LivenessProbe",
    "ImagePullBackOff",
    "FailedScheduling",
    "DNS",
    "CoreDNS",
    "NXDOMAIN",
    "firewall",
    "防火墙",
    "内存",
    "域名",
    "解析",
    "调度",
    "镜像",
    "探针",
    "memory",
    "heap",
    "-Xmx",
)


def locate_quote(candidate_text: str, full_content: str) -> tuple[str, int] | None:
    """Return the exact quote and character offset, or None when it cannot be located.

    Only exact substring matches are accepted after stripping a reversible wrapper
    (surrounding whitespace or a single pair of matching quotes). Fuzzy similarity
    is intentionally not used.
    """

    if not candidate_text or not full_content:
        return None
    variants = _reversible_unwrap(candidate_text)
    for quote in variants:
        if not quote:
            continue
        start = full_content.find(quote)
        if start >= 0:
            return quote, start
        collapsed_source, index_map = _collapse_ws(full_content)
        collapsed_quote, _ = _collapse_ws(quote)
        start = collapsed_source.find(collapsed_quote)
        if start >= 0 and collapsed_quote:
            original_start = index_map[start]
            original_end = index_map[start + len(collapsed_quote) - 1] + 1
            exact = full_content[original_start:original_end]
            if _collapse_ws(exact)[0] == collapsed_quote:
                return exact, original_start
    return None


def support_status_for_claim(
    claim_text: str,
    category: str,
    citations: list[Citation],
) -> tuple[SupportStatus, str | None]:
    """Conservative support check: only deterministic overlapping facts can support.

    Causal or unrelated conclusions stay unknown or unsupported. Absence of a
    semantic verifier must not produce `supported`.
    """

    if not citations:
        return "unknown", "NO_LOCATED_EVIDENCE"
    claim_topics = _topics(claim_text)
    quote_topics: set[str] = set()
    official = False
    document = False
    for citation in citations:
        quote_topics.update(_topics(citation.quote))
        if citation.evidence_kind == "official_doc":
            official = True
            document = True
        elif citation.evidence_kind == "curated_doc":
            document = True
    if category in {"root_cause", "action", "risk"} and not document:
        return "unknown", "DOCUMENT_EVIDENCE_REQUIRED"
    if claim_topics and quote_topics and claim_topics.isdisjoint(quote_topics):
        return "unsupported", "CLAIM_TOPICS_ABSENT_FROM_QUOTE"
    if category == "observation" and claim_topics and claim_topics <= quote_topics:
        return "supported", None
    if category == "observation" and _quoted_fact_restated(claim_text, citations):
        return "supported", None
    if category in {"root_cause", "action", "risk"}:
        if official and _quoted_fact_restated(claim_text, citations):
            return "supported", None
        return "unknown", "SUPPORT_RELATION_UNVERIFIED"
    return "unknown", "SUPPORT_RELATION_UNVERIFIED"


def _reversible_unwrap(value: str) -> list[str]:
    stripped = value.strip()
    variants = [stripped, value]
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in {"'", '"', "`"}:
        variants.append(stripped[1:-1].strip())
    return list(dict.fromkeys(item for item in variants if item))


def _collapse_ws(value: str) -> tuple[str, list[int]]:
    collapsed: list[str] = []
    index_map: list[int] = []
    previous_space = False
    for index, char in enumerate(value):
        if char.isspace():
            if previous_space or not collapsed:
                continue
            collapsed.append(" ")
            index_map.append(index)
            previous_space = True
            continue
        previous_space = False
        collapsed.append(char)
        index_map.append(index)
    return "".join(collapsed).strip(), index_map


def _topics(text: str) -> set[str]:
    found = {term.casefold() for term in _TOPIC_TERMS if term.casefold() in text.casefold()}
    found.update(
        match.group(0).casefold() for match in re.finditer(r"[A-Z][A-Za-z0-9_-]{3,}", text)
    )
    return found


def _quoted_fact_restated(claim_text: str, citations: list[Citation]) -> bool:
    compact = re.sub(r"\s+", "", claim_text)
    for citation in citations:
        quote = citation.quote.strip()
        if quote and quote in claim_text:
            return True
        if len(quote) >= 12 and re.sub(r"\s+", "", quote) in compact:
            return True
    return False
