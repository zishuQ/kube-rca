from __future__ import annotations

import asyncio

from cloud_native_kg_rules import (
    ENTITY_TYPES,
    RELATION_TYPES,
    default_extractor,
    deterministic_keywords,
    reduce_descriptions,
)


def test_extracts_yaml_log_and_command_provenance() -> None:
    extractor = default_extractor()
    results = asyncio.run(
        extractor.extract_lightrag_chunks(
            chunks={
                "chunk-7": {
                    "chunk_order_index": 1,
                    "file_path": "kubernetes/pod.md",
                    "content": """kind: Pod
metadata:
  name: api-server
  namespace: prod
spec:
  readinessProbe: {}
status: CrashLoopBackOff
kubectl describe pod api-server --namespace prod
""",
                }
            },
            global_config={},
        )
    )

    nodes, edges = results[0]
    assert {item["entity_type"] for values in nodes.values() for item in values} <= set(
        ENTITY_TYPES
    )
    assert {"Pod", "api-server", "prod", "CrashLoopBackOff", "readinessProbe"} <= set(nodes)
    edge_values = [item for values in edges.values() for item in values]
    assert {item["relation_type"] for item in edge_values} <= set(RELATION_TYPES)
    assert "RESOURCE_IS_KIND" in {item["relation_type"] for item in edge_values}
    assert all(item["source_id"] == "chunk-7" for item in edge_values)
    assert all(item["file_path"] == "kubernetes/pod.md" for item in edge_values)
    assert all(0 < item["weight"] <= 1 for item in edge_values)


def test_extracts_bilingual_aliases_and_stable_keywords() -> None:
    extracted = default_extractor().extract(
        "\u5bb9\u5668\u53cd\u590d\u91cd\u542f OOMKilled \u5c31\u7eea\u63a2\u9488"
    )
    names = {item.name for item in extracted.entities}
    assert {"CrashLoopBackOff", "OOMKilled", "readinessProbe"} <= names

    keywords = deterministic_keywords("Pod \u5bb9\u5668\u53cd\u590d\u91cd\u542f CrashLoopBackOff")
    assert keywords.high_level
    assert "CrashLoopBackOff" in keywords.low_level


def test_reducer_is_stable_bounded_and_records_omissions() -> None:
    values = [f"description {index}" for index in range(12, 0, -1)]
    reduced = reduce_descriptions(values, separator=" | ")
    assert reduced.kept_count == 8
    assert reduced.omitted_count == 4
    assert "4 descriptions omitted" in reduced.text
    assert len(reduced.text) <= 2048
    assert reduced.text == reduce_descriptions(reversed(values), separator=" | ").text


def test_sensitive_and_oversized_flags_are_safe_graph_identifiers() -> None:
    extraction = default_extractor().extract(
        "kubectl get pods --token=" + "a" * 900 + " --custom=" + "b" * 700
    )
    names = {entity.name for entity in extraction.entities}
    assert "--token" in names
    assert not any("a" * 20 in name for name in names)
    assert all(len(name) <= 256 for name in names)
    assert all(len(name.encode("utf-8")) <= 512 for name in names)
