"""Public data contracts for the deterministic Kubernetes KG rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypeAlias

ENTITY_TYPES: tuple[str, ...] = (
    "resource_kind",
    "resource_name",
    "namespace",
    "component",
    "diagnostic_signal",
    "configuration",
    "command",
    "concept",
)

RELATION_TYPES: tuple[str, ...] = (
    "RESOURCE_IS_KIND",
    "RESOURCE_IN_NAMESPACE",
    "HAS_CONFIGURATION",
    "EMITS_SIGNAL",
    "AFFECTS",
    "REQUIRES",
    "RESOLVED_BY",
)


@dataclass(frozen=True, slots=True)
class RuleEntity:
    """A Kubernetes entity produced without a generative model."""

    name: str
    entity_type: str
    description: str
    confidence: float
    extractor: str = "spacy_rules"


@dataclass(frozen=True, slots=True)
class RuleRelation:
    """A typed, provenance-ready relationship produced by a deterministic rule."""

    source: str
    source_type: str
    target: str
    target_type: str
    relation_type: str
    description: str
    confidence: float
    extractor: str = "spacy_rules"


@dataclass(frozen=True, slots=True)
class RuleExtraction:
    """Stable entity and relation output for a single text fragment."""

    entities: tuple[RuleEntity, ...]
    relations: tuple[RuleRelation, ...]


@dataclass(frozen=True, slots=True)
class KeywordFallback:
    """Deterministic LightRAG high- and low-level query keywords."""

    high_level: tuple[str, ...]
    low_level: tuple[str, ...]


LightRAGNodeMap: TypeAlias = dict[str, list[dict[str, Any]]]
LightRAGEdgeMap: TypeAlias = dict[tuple[str, str], list[dict[str, Any]]]
LightRAGChunkResults: TypeAlias = list[tuple[LightRAGNodeMap, LightRAGEdgeMap]]
