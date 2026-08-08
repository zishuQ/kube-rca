from __future__ import annotations

from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import Citation, Claim, DiagnosticAnswer
from cloud_diag.retrieval.models import Candidate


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

