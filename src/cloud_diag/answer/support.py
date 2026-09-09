from __future__ import annotations

import re
from typing import Literal

from cloud_diag.answer.models import Citation

SupportStatus = Literal["supported", "unsupported", "unknown"]

_SOURCE_WRAPPER = re.compile(r"\A# [^\n]+\n+|\n+<!-- cloud-native-source:[^>]+ -->\s*\Z")
_NEGATION = re.compile(
    r"(?:\bnot\b|\bnever\b|wasn't|was not|未(?:发生|观察到|出现)?|没有|并非|未观察到)",
    re.I,
)
_CAUSE_MARKERS = re.compile(
    r"(因此|所以|导致|根因|caused by|therefore|hence|because of this|已确定是)",
    re.I,
)
_COUNT = re.compile(
    r"(?:restartCount|重启)\s*(?:[:=为])?\s*(\d+)|重启\s*(\d+)\s*次",
    re.I,
)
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
    (whitespace, matching quotes, or the ingest title/source comment this system adds).
    """

    if not candidate_text or not full_content:
        return None
    variants = _reversible_unwrap(candidate_text)
    for quote in variants:
        located = _find_exact(quote, full_content)
        if located is not None:
            return located
    return None


def support_status_for_claim(
    claim_text: str,
    category: str,
    citations: list[Citation],
) -> tuple[SupportStatus, str | None]:
    """Conservative support check: topic overlap is relevance, not support.

    Without a semantic verifier, only atomic facts that appear in the quote with
    matching polarity and numbers may be `supported`. Extra causal claims stay
    unknown; contradictions are unsupported.
    """

    if not citations:
        return "unknown", "NO_LOCATED_EVIDENCE"
    quotes = [citation.quote for citation in citations if citation.quote]
    quote_text = "\n".join(quotes)
    document = any(
        citation.evidence_kind in {"official_doc", "curated_doc"} for citation in citations
    )
    official = any(citation.evidence_kind == "official_doc" for citation in citations)
    if category in {"root_cause", "action", "risk"} and not document:
        return "unknown", "DOCUMENT_EVIDENCE_REQUIRED"
    if _numeric_conflict(claim_text, quote_text):
        return "unsupported", "NUMERIC_FACT_CONFLICT"
    if _polarity_conflict(claim_text, quote_text):
        return "unsupported", "NEGATION_CONFLICT"
    extras = _extra_assertions(claim_text, quote_text)
    if extras:
        return "unknown", "CLAIM_ADDS_UNVERIFIED_FACTS"
    if category == "observation" and _atomic_facts_covered(claim_text, quote_text):
        return "supported", None
    if category in {"root_cause", "action", "risk"}:
        if official and _atomic_facts_covered(claim_text, quote_text) and not extras:
            if _CAUSE_MARKERS.search(claim_text) and not _CAUSE_MARKERS.search(quote_text):
                return "unknown", "CAUSAL_CLAIM_NOT_IN_QUOTE"
            return "supported", None
        return "unknown", "SUPPORT_RELATION_UNVERIFIED"
    return "unknown", "SUPPORT_RELATION_UNVERIFIED"


def _reversible_unwrap(value: str) -> list[str]:
    stripped = value.strip()
    variants = [stripped, value]
    unwrapped = _SOURCE_WRAPPER.sub("", stripped).strip()
    if unwrapped:
        variants.append(unwrapped)
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in {"'", '"', "`"}:
        variants.append(stripped[1:-1].strip())
    return list(dict.fromkeys(item for item in variants if item))


def _find_exact(quote: str, full_content: str) -> tuple[str, int] | None:
    if not quote:
        return None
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
    return {term.casefold() for term in _TOPIC_TERMS if term.casefold() in text.casefold()}


def _term_polarity(text: str, term: str) -> Literal["pos", "neg", "absent"]:
    pattern = re.compile(re.escape(term), re.I)
    match = pattern.search(text)
    if not match:
        return "absent"
    window = text[max(0, match.start() - 24) : match.end() + 24]
    if _NEGATION.search(window):
        return "neg"
    return "pos"


def _polarity_conflict(claim: str, quote: str) -> bool:
    for term in _TOPIC_TERMS:
        claim_p = _term_polarity(claim, term)
        quote_p = _term_polarity(quote, term)
        if claim_p != "absent" and quote_p != "absent" and claim_p != quote_p:
            return True
    return False


def _numeric_conflict(claim: str, quote: str) -> bool:
    claim_counts = {int(a or b) for a, b in _COUNT.findall(claim) if (a or b)}
    quote_counts = {int(a or b) for a, b in _COUNT.findall(quote) if (a or b)}
    return bool(claim_counts and quote_counts and claim_counts.isdisjoint(quote_counts))


def _extra_assertions(claim: str, quote: str) -> bool:
    if _CAUSE_MARKERS.search(claim) and not _CAUSE_MARKERS.search(quote):
        return True
    claim_topics = _topics(claim)
    quote_topics = _topics(quote)
    return bool(claim_topics - quote_topics)


def _atomic_facts_covered(claim: str, quote: str) -> bool:
    """Claim may be supported only when it does not go beyond quoted facts."""

    if not quote.strip() or not claim.strip():
        return False
    if _extra_assertions(claim, quote) or _polarity_conflict(claim, quote):
        return False
    if _numeric_conflict(claim, quote):
        return False
    compact_claim = re.sub(r"\s+", "", claim)
    compact_quote = re.sub(r"\s+", "", quote)
    # A substring can omit a condition, negation, subject or qualifier. Without
    # a semantic verifier, only a complete quoted statement is a safe restatement.
    if compact_claim and compact_claim == compact_quote:
        return True
    if not _topics(claim):
        return False
    return False
