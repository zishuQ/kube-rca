from __future__ import annotations

import re

from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard, contains_cjk

INTERNAL_QUERY_LIMIT = 4000
CLUE_BUDGET = 240
PROTECTED_PATTERN = re.compile(
    r"\b(?:CrashLoopBackOff|OOMKilled|ReadinessProbe|LivenessProbe|ImagePullBackOff|"
    r"ErrImagePull|FailedScheduling|CreateContainerConfigError|Evicted|"
    r"NXDOMAIN|SERVFAIL|exitCode\s*[:=]\s*\d+|restartCount\s*[:=]\s*\d+)\b"
    r"|\bv?\d+\.\d+(?:\.\d+)?\b"
    r"|[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+"
    r"|[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])",
    re.IGNORECASE,
)


def bound_internal_query(
    text: str,
    *,
    protected: list[str] | None = None,
    extra: str = "",
    limit: int = INTERNAL_QUERY_LIMIT,
    extra_budget: int = CLUE_BUDGET,
    guard: TerminologyGuard | None = None,
    tokenizer: MixedTokenizer | None = None,
) -> str:
    """Keep an internal retrieval query within `limit` without dropping protected terms.

    The public question contract remains 20_000 characters. This bound is only for
    QueryVariant / retriever payloads.
    """

    source = " ".join(text.split())
    extras = " ".join(extra.split())
    terms = list(dict.fromkeys([*(protected or []), *(guard.extract(source) if guard else [])]))
    for match in PROTECTED_PATTERN.finditer(source):
        terms.append(match.group(0))
    if tokenizer is not None and contains_cjk(source):
        terms.extend(token for token in tokenizer.tokens(source) if len(token) >= 2)
    terms = list(dict.fromkeys(term for term in terms if term))
    reserved = " ".join(terms)
    clue = extras[:extra_budget].rstrip()
    if len(source) + (1 + len(clue) if clue else 0) <= limit:
        return f"{source} {clue}".strip() if clue else source
    body_budget = max(32, limit - len(reserved) - len(clue) - 2)
    body = _head_preserving_terms(source, body_budget, terms)
    parts = [part for part in (body, reserved, clue) if part]
    bounded = " ".join(dict.fromkeys(parts))
    if len(bounded) <= limit:
        return bounded
    return bounded[:limit].rstrip()


def _head_preserving_terms(text: str, budget: int, terms: list[str]) -> str:
    if len(text) <= budget:
        return text
    head = text[:budget]
    missing = [term for term in terms if term and term.casefold() not in head.casefold()]
    if not missing:
        return head.rstrip()
    suffix = " ".join(missing)
    keep = max(0, budget - len(suffix) - 1)
    return f"{text[:keep].rstrip()} {suffix}".strip()
