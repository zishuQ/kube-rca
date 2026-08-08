from cloud_diag.retrieval.metadata import HybridEntityExtractor, extract_kubernetes_entities


def test_rule_metadata_extracts_high_signal_kubernetes_identifiers() -> None:
    entities = extract_kubernetes_entities(
        """apiVersion: v1
kind: Pod
metadata:
  name: api-server
  namespace: prod
spec:
  readinessProbe: {}
status: CrashLoopBackOff
kubectl describe pod api-server --namespace prod
""",
        "Pod troubleshooting",
    )

    names = {item["entity_name"] for item in entities}
    assert {"Pod", "api-server", "prod", "CrashLoopBackOff", "readinessProbe"}.issubset(names)
    assert all(item["source"] == "deterministic" for item in entities)


def test_hybrid_extractor_adds_bilingual_terms_and_high_confidence_relations() -> None:
    extraction = HybridEntityExtractor().extract(
        """kind: Pod
metadata:
  name: api-server
  namespace: prod
readinessProbe: {}
status: CrashLoopBackOff
""",
        "Pod troubleshooting",
        {"resource_kind": "Pod", "resource_name": "api-server"},
    )

    names = {item.canonical_name for item in extraction.entities}
    relation_types = {item.relation_type for item in extraction.relations}
    assert {"Pod", "api-server", "prod", "readinessProbe", "CrashLoopBackOff"} <= names
    assert "RESOURCE_IS_KIND" in relation_types
    assert "RESOURCE_IN_NAMESPACE" in relation_types
    assert "ERROR_AFFECTS_RESOURCE" in relation_types
