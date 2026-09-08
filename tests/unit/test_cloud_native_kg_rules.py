from __future__ import annotations

from cloud_native_kg_rules import (
    deterministic_keywords,
    reduce_descriptions,
)
from cloud_native_kg_rules.extractor import default_extractor


def test_yaml_rules_emit_typed_entities_and_relationships_stably() -> None:
    text = """
    apiVersion: v1
    kind: Pod
    metadata:
      name: api-0
      namespace: payments
    spec:
      containers:
      - name: api
        readinessProbe:
          httpGet: {path: /healthz}
    status:
      reason: CrashLoopBackOff
    """
    first = default_extractor().extract(text)
    second = default_extractor().extract(text)
    assert first == second
    assert {entity.entity_type for entity in first.entities} >= {
        "resource_kind",
        "resource_name",
        "namespace",
        "diagnostic_signal",
    }
    relation_types = {relation.relation_type for relation in first.relations}
    assert "RESOURCE_IS_KIND" in relation_types
    assert "RESOURCE_IN_NAMESPACE" in relation_types
    assert "EMITS_SIGNAL" in relation_types
    assert all(0 <= relation.confidence <= 1 for relation in first.relations)


def test_description_reducer_is_bounded_and_marks_omissions() -> None:
    reduction = reduce_descriptions([" z ", "a", "a", "b", "c"], max_descriptions=2)
    assert reduction.text.startswith("a\nb")
    assert reduction.omitted_count == 2
    assert len(reduction.text) <= 2048


def test_keyword_fallback_has_both_levels_without_generation() -> None:
    keywords = deterministic_keywords("Pod CrashLoopBackOff in namespace payments")
    assert keywords.high_level
    assert keywords.low_level
    assert "CrashLoopBackOff" in keywords.low_level
