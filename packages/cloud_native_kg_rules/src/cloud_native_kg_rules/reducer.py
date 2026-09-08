"""Deterministic description reduction for graph-node and edge merges."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

MAX_DESCRIPTIONS = 8
MAX_DESCRIPTION_CHARS = 2048
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class DescriptionReduction:
    """The rendered description plus the amount intentionally omitted."""

    text: str
    kept_count: int
    omitted_count: int


def reduce_descriptions(
    descriptions: Iterable[str],
    *,
    separator: str = "\n",
    max_descriptions: int = MAX_DESCRIPTIONS,
    max_chars: int = MAX_DESCRIPTION_CHARS,
) -> DescriptionReduction:
    """Normalize, deduplicate, sort, and cap descriptions without an LLM.

    The returned marker is deliberately part of the stored description.  It
    makes lossy reduction visible to callers rebuilding provenance from the
    native LightRAG graph, while preserving stable output across process
    restarts and concurrent ingestion order.
    """

    if max_descriptions < 1:
        raise ValueError("max_descriptions must be at least one")
    if max_chars < 32:
        raise ValueError("max_chars must be at least 32")

    cleaned: dict[str, str] = {}
    for raw in descriptions:
        if not isinstance(raw, str):
            continue
        value = _WHITESPACE.sub(" ", raw).strip()
        if not value:
            continue
        # LightRAG stores multiple descriptions in one scalar field.  Keep an
        # accidental separator in an input from creating a fake extra fragment.
        if separator:
            value = value.replace(separator, " ")
        cleaned.setdefault(value.casefold(), value)

    ordered = sorted(cleaned.values(), key=lambda value: (value.casefold(), value))
    selected = ordered[:max_descriptions]
    omitted = len(ordered) - len(selected)
    truncated = False

    while selected:
        marker = _marker(omitted, truncated)
        pieces = [*selected, marker] if marker else list(selected)
        rendered = separator.join(pieces)
        if len(rendered) <= max_chars:
            return DescriptionReduction(rendered, len(selected), omitted)
        if len(selected) > 1:
            selected.pop()
            omitted += 1
            continue

        # A single useful description is larger than the persistent graph
        # budget.  Retain its deterministic prefix and make that loss explicit.
        truncated = True
        marker = _marker(omitted, truncated)
        available = max_chars - len(marker) - len(separator)
        if available <= 0:
            return DescriptionReduction(marker[:max_chars], 0, omitted + 1)
        selected[0] = selected[0][:available].rstrip()
        rendered = separator.join([selected[0], marker])
        return DescriptionReduction(rendered[:max_chars], 1, omitted)

    marker = _marker(omitted, False)
    return DescriptionReduction(marker[:max_chars], 0, omitted)


def _marker(omitted: int, truncated: bool) -> str:
    details: list[str] = []
    if omitted:
        noun = "description" if omitted == 1 else "descriptions"
        details.append(f"{omitted} {noun} omitted")
    if truncated:
        details.append("description truncated")
    return f"[{' ; '.join(details)}]" if details else ""


async def deterministic_description_reducer(
    *,
    description_type: str,
    entity_or_relation_name: str,
    descriptions: Iterable[str],
    separator: str,
    **_: object,
) -> str:
    """LightRAG reducer strategy entry point.

    ``description_type`` and ``entity_or_relation_name`` are accepted as part
    of the public strategy protocol even though deterministic reduction does
    not need to inspect them.
    """

    del description_type, entity_or_relation_name
    return reduce_descriptions(descriptions, separator=separator).text
