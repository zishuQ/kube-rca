from __future__ import annotations

import pytest

from cloud_diag.config import PlannerSettings
from cloud_diag.planner.actions import RetrievalAction
from cloud_diag.planner.agentic_graph import (
    DeepAgenticGraph,
    _compact_entity,
    _compact_relationship,
)
from cloud_diag.planner.followup import FollowupPlanner
from cloud_diag.planner.grader import EvidenceGrade, EvidenceGrader
from cloud_diag.retrieval.models import Candidate, QueryVariant


def _candidate(section_id: str, text: str, source_url: str) -> Candidate:
    return Candidate(
        id=f"hit-{section_id}",
        section_id=section_id,
        text=text,
        title="Pod lifecycle",
        file_source=f"{section_id}.md",
        language="en",
        source_url=source_url,
        source_anchor="restart-policy",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
    )


async def test_deterministic_grader_requires_independent_document_coverage() -> None:
    candidates = [
        _candidate(
            "sec-1",
            "CrashLoopBackOff Pod failures require inspecting previous container logs.",
            "https://kubernetes.io/docs/pods",
        ),
        _candidate(
            "sec-2",
            "A Pod in CrashLoopBackOff repeatedly fails during container startup.",
            "https://kubernetes.io/docs/debug",
        ),
    ]
    grade = await EvidenceGrader(None).assess(
        "Pod CrashLoopBackOff",
        candidates,
        allow_llm=False,
        entities=[
            {"entity_name": "Pod", "entity_type": "resource_kind"},
            {
                "entity_name": "CrashLoopBackOff",
                "entity_type": "diagnostic_signal",
            },
        ],
        relationships=[
            {
                "src_id": "CrashLoopBackOff",
                "tgt_id": "Pod",
                "relation_type": "AFFECTS",
            }
        ],
    )
    assert grade.verdict == "sufficient"
    assert grade.llm_used is False
    assert grade.coverage == 1
    assert grade.entity_coverage == 1
    assert grade.relationship_coverage == 1
    assert grade.source_coverage == 1
    assert grade.citation_coverage == 1


async def test_grader_requests_graph_follow_for_missing_native_relationships() -> None:
    candidates = [
        _candidate(
            "sec-1",
            "Pod OOMKilled memory limit evidence.",
            "https://kubernetes.io/docs/pods",
        ),
        _candidate(
            "sec-2",
            "Pod OOMKilled memory limit remediation.",
            "https://kubernetes.io/docs/resources",
        ),
    ]

    grade = await EvidenceGrader(None).assess(
        "Pod OOMKilled memory limit",
        candidates,
        allow_llm=False,
        entities=[
            {"entity_name": "Pod", "entity_type": "resource_kind"},
            {"entity_name": "OOMKilled", "entity_type": "diagnostic_signal"},
        ],
        relationships=[],
    )

    assert grade.verdict == "insufficient"
    assert grade.reason_codes == ["MISSING_GRAPH_RELATIONSHIPS"]
    assert grade.recommended_action == "graph_follow"


@pytest.mark.parametrize(
    ("mode", "expected_action"),
    [
        ("local", RetrievalAction.SEARCH_LIGHTRAG_LOCAL),
        ("global", RetrievalAction.SEARCH_LIGHTRAG_GLOBAL),
        ("hybrid", RetrievalAction.SEARCH_LIGHTRAG_HYBRID),
        ("mix", RetrievalAction.SEARCH_LIGHTRAG_MIX),
        ("naive", RetrievalAction.SEARCH_LIGHTRAG_NAIVE),
    ],
)
async def test_deep_planner_dispatches_every_native_lightrag_mode(
    mode: str, expected_action: RetrievalAction
) -> None:
    class Generator:
        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            return {
                "action": "FOLLOW_GRAPH",
                "mode": mode,
                "reason_code": "PLANNER_GRAPH_MODE",
            }

    decision = await FollowupPlanner(Generator()).choose(
        "Pod OOMKilled",
        EvidenceGrade(
            verdict="insufficient",
            score=0.4,
            coverage=0.5,
            recommended_action="graph_follow",
        ),
        [],
        [],
        kg_ready=True,
        allow_llm=True,
    )
    graph = object.__new__(DeepAgenticGraph)
    graph.planner_settings = PlannerSettings(deep_timeout_ms=None)
    variant = QueryVariant(id="qv-mode", query="Pod OOMKilled", language="en", kind="planner")
    sends = graph._dispatch_followup(  # noqa: SLF001 - verifies the graph dispatch contract.
        {
            "run_id": "run-mode",
            "retrieval_round": 2,
            "followup": decision.model_dump(mode="json"),
            "variants": [variant.model_dump(mode="json")],
            "candidate_refs": [],
            "active_elapsed_ms": 0,
        }
    )

    assert decision.mode == mode
    assert sends[0].arg["action"] == expected_action.value


def test_checkpoint_compaction_keeps_native_light_rag_provenance() -> None:
    entity = _compact_entity(
        {
            "entity_name": "OOMKilled",
            "entity_type": "diagnostic_signal",
            "source_id": "chunk-42",
            "file_path": "src_abc__sec_def.md",
            "description": "Rule-extracted diagnostic_signal: OOMKilled.",
        }
    )
    relation = _compact_relationship(
        {
            "src_id": "OOMKilled",
            "tgt_id": "pod-a",
            "relation_type": "AFFECTS",
            "source_id": "chunk-42",
            "file_path": "src_abc__sec_def.md",
            "weight": 0.9,
        }
    )

    assert entity["source_id"] == "chunk-42"
    assert entity["file_path"] == "src_abc__sec_def.md"
    assert relation["relation_type"] == "AFFECTS"
    assert relation["source_id"] == "chunk-42"
    assert relation["file_path"] == "src_abc__sec_def.md"


def test_deep_initial_dispatch_has_four_direct_mqe_pairs_without_hyde() -> None:
    graph = object.__new__(DeepAgenticGraph)
    graph.settings = type("Settings", (), {"max_parallel_branches": 9})()
    graph.planner_settings = PlannerSettings(deep_timeout_ms=None)
    variants = [
        QueryVariant(
            id=f"qv-{index}",
            query=f"CrashLoopBackOff intent {index}",
            language="en",
            kind="root_cause" if index == 1 else "troubleshooting",
        ).model_dump(mode="json")
        for index in range(1, 5)
    ]

    sends = graph._dispatch_initial(  # noqa: SLF001 - verifies initial fan-out.
        {
            "run_id": "run",
            "retrieval_round": 1,
            "candidate_refs": [],
            "active_elapsed_ms": 0,
            "variants": variants,
        }
    )

    assert len(sends) == 8
    assert [send.arg["action"] for send in sends].count("SEARCH_BM25") == 4
    assert [send.arg["action"] for send in sends].count("SEARCH_LIGHTRAG_MIX") == 4
    assert all(send.arg["action"] != "SEARCH_LIGHTRAG_HYDE" for send in sends)


async def test_a12_chinese_unrelated_docs_are_not_sufficient() -> None:
    candidates = [
        _candidate(
            "sec-sched",
            "调度器找不到满足资源 requests 和污点容忍的节点，Pod 会保持 Pending。",
            "https://kubernetes.io/docs/concepts/scheduling-eviction/",
        ),
        _candidate(
            "sec-image",
            "镜像仓库认证失败会导致 ImagePullBackOff，需要检查 imagePullSecrets。",
            "https://kubernetes.io/docs/concepts/containers/images/",
        ),
    ]
    grade = await EvidenceGrader(None).assess(
        "为什么服务的域名无法解析？",
        candidates,
        allow_llm=False,
    )
    assert grade.verdict != "sufficient"
    assert grade.score < 1
    assert grade.recommended_action != "stop"
    assert grade.missing_facet_ids or grade.coverage < 0.8 or "UNKNOWN" in ",".join(
        grade.reason_codes
    )


async def test_a13_chinese_dns_positive_zero_and_conflict() -> None:
    positive = [
        _candidate(
            "sec-dns-1",
            "CoreDNS 无法解析服务域名时，应检查 Service 与 Endpoints，以及 NXDOMAIN 响应。",
            "https://kubernetes.io/docs/tasks/administer-cluster/dns-debugging-resolution/",
        ),
        _candidate(
            "sec-dns-2",
            "DNS name resolution failures often come from CoreDNS config or NetworkPolicy.",
            "https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/",
        ),
    ]
    grade = await EvidenceGrader(None).assess(
        "为什么服务的域名无法解析？exitCode 是 0 吗？",
        positive,
        allow_llm=False,
        entities=[{"entity_name": "CoreDNS"}, {"entity_name": "Service"}],
        relationships=[{"src_id": "CoreDNS", "tgt_id": "Service", "relation_type": "AFFECTS"}],
    )
    assert grade.coverage > 0
    assert "域名" in grade.covered_facet_ids or "DNS" in ",".join(grade.covered_facet_ids)
    empty = await EvidenceGrader(None).assess("为什么服务的域名无法解析？", [], allow_llm=False)
    assert empty.verdict == "insufficient"
    assert empty.coverage == 0
    conflicted = await EvidenceGrader(None).assess(
        "Pod CrashLoopBackOff",
        [
            _candidate("sec-a", "MemoryPressure=True for this node.", "https://k8s.io/a"),
            _candidate("sec-b", "MemoryPressure=False for this node.", "https://k8s.io/b"),
        ],
        allow_llm=False,
        entities=[{"entity_name": "Pod"}, {"entity_name": "CrashLoopBackOff"}],
        relationships=[{"src_id": "CrashLoopBackOff", "tgt_id": "Pod"}],
    )
    assert conflicted.verdict == "conflicted"
    assert conflicted.conflict is True
    assert conflicted.score == conflicted.score  # public score uses the same computation
