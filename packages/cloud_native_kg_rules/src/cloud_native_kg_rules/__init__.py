"""Shared deterministic Kubernetes knowledge-graph rules."""

from cloud_native_kg_rules.extractor import (
    KubernetesRuleExtractor,
    default_extractor,
    spacy_rules_extraction_strategy,
)
from cloud_native_kg_rules.keywords import derive_query_keywords, deterministic_keywords
from cloud_native_kg_rules.reducer import (
    MAX_DESCRIPTION_CHARS,
    MAX_DESCRIPTIONS,
    DescriptionReduction,
    deterministic_description_reducer,
    reduce_descriptions,
)
from cloud_native_kg_rules.types import (
    ENTITY_TYPES,
    RELATION_TYPES,
    KeywordFallback,
    RuleEntity,
    RuleExtraction,
    RuleRelation,
)

__all__ = [
    "ENTITY_TYPES",
    "RELATION_TYPES",
    "MAX_DESCRIPTION_CHARS",
    "MAX_DESCRIPTIONS",
    "DescriptionReduction",
    "KeywordFallback",
    "KubernetesRuleExtractor",
    "RuleEntity",
    "RuleExtraction",
    "RuleRelation",
    "default_extractor",
    "derive_query_keywords",
    "deterministic_description_reducer",
    "deterministic_keywords",
    "reduce_descriptions",
    "spacy_rules_extraction_strategy",
]
