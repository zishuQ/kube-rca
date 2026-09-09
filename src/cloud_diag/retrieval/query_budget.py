from __future__ import annotations

import re

from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard, contains_cjk

INTERNAL_QUERY_LIMIT = 4000
CLUE_BUDGET = 240
_SIGNAL_PATTERN = re.compile(
    r"\b(?:CrashLoopBackOff|OOMKilled|ReadinessProbe|LivenessProbe|ImagePullBackOff|"
    r"ErrImagePull|FailedScheduling|CreateContainerConfigError|Evicted|"
    r"NXDOMAIN|SERVFAIL)\b"
    r"|exitCode\s*[:=]\s*\d+|restartCount\s*[:=]\s*\d+"
    r"|-Xmx\d+(?:\.\d+)?[kKmMgG]\b",
    re.IGNORECASE,
)
_VERSION_PATTERN = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?\b")
_RESOURCE_PATTERN = re.compile(
    r"\b[a-z][a-z0-9]{0,20}-[a-z0-9](?:[a-z0-9-]{0,40}[a-z0-9])\b"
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

    Priority: error codes and numeric parameters, then resource identities and
    versions, then configured terminology. Ordinary tokens are not reserved.
    """

    source = " ".join(text.split())
    extras = " ".join(extra.split())
    clue = extras[:extra_budget].rstrip()
    if len(source) + (1 + len(clue) if clue else 0) <= limit:
        return f"{source} {clue}".strip() if clue else source

    high = _unique(
        [
            *(protected or []),
            *(match.group(0) for match in _SIGNAL_PATTERN.finditer(source)),
        ]
    )
    medium = _unique(
        [
            *(match.group(0) for match in _VERSION_PATTERN.finditer(source)),
            *(match.group(0) for match in _RESOURCE_PATTERN.finditer(source)),
        ]
    )
    low = _unique(
        [
            *(guard.extract(source) if guard else []),
            *(
                token
                for token in (
                    tokenizer.tokens(source) if tokenizer and contains_cjk(source) else []
                )
                if len(token) >= 2
            ),
        ]
    )
    reserved_parts: list[str] = []
    reserved_budget = max(64, min(1200, limit // 3))
    for group in (high, medium, low):
        for term in group:
            candidate = " ".join([*reserved_parts, term]).strip()
            if len(candidate) > reserved_budget:
                continue
            reserved_parts.append(term)
    reserved = " ".join(_unique(reserved_parts))
    clue_keep = clue[: min(len(clue), extra_budget, max(0, limit - len(reserved) - 64))]
    body_budget = max(32, limit - len(reserved) - len(clue_keep) - 2)
    body = source[:body_budget].rstrip()
    bounded = " ".join(part for part in (body, reserved, clue_keep) if part)
    if len(bounded) <= limit:
        return bounded
    # Prefer reserved tail over generic head when the budget is exhausted.
    keep_reserved = reserved[:limit].rstrip()
    return keep_reserved or bounded[:limit].rstrip()


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
