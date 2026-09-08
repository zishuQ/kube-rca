from __future__ import annotations

from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import Citation, Claim, DiagnosticAnswer
from cloud_diag.retrieval.models import Candidate, RetrievalEvent


def _answer() -> DiagnosticAnswer:
    return DiagnosticAnswer(
        summary="Inspect the pod logs.",
        claims=[
            Claim(
                id="claim_run_specific",
                category="action",
                text="Inspect the pod logs.",
                status="supported",
                confidence=0.9,
                citation_ids=["citation_run_specific"],
            )
        ],
        citations=[
            Citation(
                id="citation_run_specific",
                evidence_id="hit_run_specific",
                claim_id="claim_run_specific",
                section_id="section-shared",
                evidence_kind="official_doc",
                title="Pod logs",
                source_url="https://kubernetes.io/docs/tasks/debug/debug-application/",
                source_anchor="logs",
                language="en",
                product_version="1.31",
                commit_sha="a" * 40,
                license_id="CC-BY-4.0",
                quote="Inspect the pod logs.",
                content_sha256="b" * 64,
                verified=True,
            )
        ],
    )


def _candidate() -> Candidate:
    return Candidate(
        id="hit_run_specific",
        section_id="section-shared",
        text="Inspect the pod logs.",
        title="Pod logs",
        file_source="docs/debug.md",
        language="en",
        source_url="https://kubernetes.io/docs/tasks/debug/debug-application/",
        source_anchor="logs",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
    )


def test_evidence_and_source_nodes_are_scoped_to_run() -> None:
    builder = EvidenceGraphBuilder()
    answer = _answer()
    candidate = _candidate()

    first = builder.build("run-one", "question", answer, [candidate])
    second = builder.build("run-two", "question", answer, [candidate])

    first_ids = {node.id for node in first.nodes if node.node_type in {"evidence", "source"}}
    second_ids = {node.id for node in second.nodes if node.node_type in {"evidence", "source"}}
    assert first_ids
    assert first_ids.isdisjoint(second_ids)


def test_merged_native_relation_types_remain_distinct_evidence_edges() -> None:
    graph = EvidenceGraphBuilder().build(
        "run-native-relations",
        "Why is the Pod OOMKilled?",
        _answer(),
        [_candidate()],
        entities=[
            {
                "entity_name": "OOMKilled",
                "entity_type": "diagnostic_signal",
                "source_id": "chunk-1<SEP>chunk-2",
                "file_path": "docs/debug.md",
            },
            {
                "entity_name": "Pod",
                "entity_type": "resource_kind",
                "source_id": "chunk-1",
                "file_path": "docs/debug.md",
            },
        ],
        relationships=[
            {
                "src_id": "OOMKilled",
                "tgt_id": "Pod",
                "relation_type": "AFFECTS,EMITS_SIGNAL",
                "source_id": "chunk-1<SEP>chunk-2",
                "file_path": "docs/debug.md<SEP>...truncated...(KEEP Old)",
                "weight": 1.7,
            }
        ],
    )

    native_edges = [
        edge for edge in graph.edges if edge.edge_type in {"AFFECTS", "EMITS_SIGNAL"}
    ]
    assert {edge.edge_type for edge in native_edges} == {"AFFECTS", "EMITS_SIGNAL"}
    assert all(edge.data["chunk_ids"] == ["chunk-1", "chunk-2"] for edge in native_edges)
    assert all(
        edge.data["file_sources"] == ["docs/debug.md"] for edge in native_edges
    )


def test_retrieval_view_contains_only_completed_retrieval_events() -> None:
    graph = EvidenceGraphBuilder().build(
        "run-real-trace",
        "Why is the Pod OOMKilled?",
        _answer(),
        [_candidate()],
        retrieval_trace=[
            RetrievalEvent(
                action="SEARCH_BM25",
                query="OOMKilled payment-api",
                variant_id="qv",
                result_count=1,
                elapsed_ms=12,
            ),
            RetrievalEvent(
                action="SEARCH_LIGHTRAG_MIX",
                query="Pod memory limit relation",
                variant_id="qv",
                result_count=0,
                elapsed_ms=21,
            ),
            RetrievalEvent(
                action="DIVERSITY_FILTER",
                query="final evidence set",
                variant_id="fusion",
                result_count=1,
                elapsed_ms=0,
            ),
            RetrievalEvent(
                action="SEARCH_LIGHTRAG_HYDE",
                query="",
                variant_id="qv",
                result_count=0,
                elapsed_ms=3,
                status="skipped",
            ),
        ],
    )

    plans = [node for node in graph.nodes if node.node_type == "plan"]
    assert [node.data["action"] for node in plans] == [
        "SEARCH_BM25", "SEARCH_LIGHTRAG_MIX"
    ]
    assert all("query" in node.data and "result_count" in node.data for node in plans)
    assert not any(edge.edge_type == "FOLLOWS" for edge in graph.edges)
    returned = [edge for edge in graph.edges if edge.edge_type == "RETURNS"]
    assert len(returned) == 1
