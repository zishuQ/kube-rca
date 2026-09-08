"""Deterministic query keyword fallback shared by API and LightRAG callers."""

from __future__ import annotations

from cloud_native_kg_rules.extractor import default_extractor, lexical_tokens
from cloud_native_kg_rules.types import KeywordFallback


def deterministic_keywords(query: str, *, limit: int = 12) -> KeywordFallback:
    """Produce high- and low-level keywords without invoking an LLM."""

    normalized = " ".join(query.split())
    if not normalized:
        return KeywordFallback(high_level=(), low_level=())

    extraction = default_extractor().extract(normalized)
    low_level = _stable(
        [entity.name for entity in extraction.entities]
        + [token for token in lexical_tokens(normalized) if len(token) > 1],
        limit,
    )
    high_level = _stable(
        [
            entity.name
            for entity in extraction.entities
            if entity.entity_type
            in {"resource_kind", "diagnostic_signal", "component", "concept", "configuration"}
        ],
        limit,
    )
    if not low_level:
        low_level = (normalized[:4000],)
    if not high_level:
        high_level = ("Kubernetes troubleshooting",)
    return KeywordFallback(high_level=high_level, low_level=low_level)


def derive_query_keywords(query: str, *, limit: int = 12) -> tuple[list[str], list[str]]:
    """Return LightRAG-ready high- and low-level keyword lists.

    This small adapter keeps application callers independent of the package's
    dataclass while retaining deterministic ordering for request hashes and
    regression tests.
    """

    keywords = deterministic_keywords(query, limit=limit)
    return list(keywords.high_level), list(keywords.low_level)


def _stable(values: list[str], limit: int) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip()
        marker = cleaned.casefold()
        if not cleaned or marker in seen:
            continue
        seen.add(marker)
        result.append(cleaned)
        if len(result) >= limit:
            break
    return tuple(result)
