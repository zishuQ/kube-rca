from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import Citation, Claim, DiagnosticAnswer
from cloud_diag.config import AgenticRAGSettings, PlannerSettings, RetrievalSettings
from cloud_diag.planner.agentic_graph import (
    DeepAgenticGraph,
    _citation_diversity,
    _needs_citation_diversity_repair,
)
from cloud_diag.planner.followup import FollowupPlanner
from cloud_diag.planner.grader import EvidenceGrader
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle, RetrievalEvent


class _Registry:
    def __init__(self) -> None:
        self.sections = {
            "sec-1": self._section(
                "sec-1",
                "https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/",
                "A Pod that exceeds its memory limit can be terminated with OOMKilled.",
            ),
            "sec-2": self._section(
                "sec-2",
                "https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/",
                "Inspect Pod memory requests and limits before changing the workload.",
            ),
        }

    @staticmethod
    def _section(section_id: str, url: str, content: str) -> SimpleNamespace:
        return SimpleNamespace(
            id=section_id,
            content=content,
            title="Kubernetes memory resources",
            file_source=f"{section_id}.md",
            language="en",
            canonical_url=url,
            anchor="memory",
            source_tier="official",
            product="kubernetes",
            product_version="1.31",
            commit_sha="a" * 40,
            content_sha256=("b" if section_id == "sec-1" else "c") * 64,
            metadata={},
            license_id="Apache-2.0",
        )

    async def get_section(self, section_id: str) -> SimpleNamespace | None:
        return self.sections.get(section_id)


class _Rewriter:
    calls = 0

    async def rewrite(self, query: str, _max_variants: int) -> list[QueryVariant]:
        self.calls += 1
        return [
            QueryVariant(
                id=f"qv-{self.calls}",
                query=query,
                language="en",
                kind="original" if self.calls == 1 else "planner",
                high_level_keywords=["Kubernetes", "resource pressure"],
                low_level_keywords=["Pod", "OOMKilled", "memory limit"],
            )
        ]

    def fallback(self, query: str, max_variants: int) -> list[QueryVariant]:
        return [
            QueryVariant(
                id="qv-fallback",
                query=query,
                language="en",
                kind="planner",
            )
        ][:max_variants]


class _Retrieval:
    def __init__(self, registry: _Registry) -> None:
        self.registry = registry
        self.settings = RetrievalSettings(fast_evidence_limit=4, deep_evidence_limit=4)
        self.calls: list[str] = []

    def _candidate(self, section_id: str, retriever: str, variant: QueryVariant) -> Candidate:
        section = self.registry.sections[section_id]
        return Candidate(
            id=f"hit-{retriever}-{section_id}",
            section_id=section_id,
            chunk_id=f"chunk-{section_id}",
            reference_id=f"ref-{section_id}",
            text=section.content,
            title=section.title,
            file_source=section.file_source,
            language=section.language,
            source_url=section.canonical_url,
            source_anchor=section.anchor,
            source_tier="official",
            product=section.product,
            product_version=section.product_version,
            commit_sha=section.commit_sha,
            content_sha256=section.content_sha256,
            retriever=retriever,
            query_variant_id=variant.id,
            rank=1,
            metadata={"license_id": section.license_id},
        )

    @staticmethod
    def _is_followup(variant: QueryVariant) -> bool:
        return variant.kind == "planner"

    async def search_bm25(
        self, variant: QueryVariant, scope: object | None = None
    ) -> RetrievalBundle:
        self.calls.append("bm25:followup" if self._is_followup(variant) else "bm25:initial")
        section_id = "sec-2" if self._is_followup(variant) else "sec-1"
        return RetrievalBundle(
            candidates=[self._candidate(section_id, "bm25", variant)],
            trace=[
                RetrievalEvent(
                    action="SEARCH_BM25",
                    query=variant.query,
                    variant_id=variant.id,
                    result_count=1,
                    elapsed_ms=1,
                )
            ],
        )

    async def search_lightrag(
        self, variant: QueryVariant, mode: str, scope: object | None = None
    ) -> RetrievalBundle:
        self.calls.append(f"{mode}:followup" if self._is_followup(variant) else f"{mode}:initial")
        section_id = "sec-2" if self._is_followup(variant) else "sec-1"
        return RetrievalBundle(
            candidates=[self._candidate(section_id, f"lightrag_{mode}", variant)],
            entities=[
                {
                    "entity_name": "Pod",
                    "entity_type": "resource_kind",
                    "source_id": f"chunk-{section_id}",
                    "file_path": f"{section_id}.md",
                },
                {
                    "entity_name": "OOMKilled",
                    "entity_type": "diagnostic_signal",
                    "source_id": f"chunk-{section_id}",
                    "file_path": f"{section_id}.md",
                },
            ],
            relationships=[
                {
                    "src_id": "OOMKilled",
                    "tgt_id": "Pod",
                    "relation_type": "AFFECTS",
                    "source_id": f"chunk-{section_id}",
                    "file_path": f"{section_id}.md",
                    "weight": 0.9,
                }
            ],
            trace=[
                RetrievalEvent(
                    action=f"SEARCH_LIGHTRAG_{mode.upper()}",
                    query=variant.query,
                    variant_id=variant.id,
                    result_count=1,
                    elapsed_ms=1,
                )
            ],
        )

    async def aligned_candidates(self, _candidates: list[Candidate]) -> RetrievalBundle:
        return RetrievalBundle(candidates=[])

    async def finalize(
        self,
        _query: str,
        bundles: list[RetrievalBundle],
        *,
        degraded: bool = False,
        limit: int | None = None,
        **_: object,
    ) -> RetrievalBundle:
        candidates: dict[str, Candidate] = {}
        for bundle in bundles:
            for candidate in bundle.candidates:
                candidates.setdefault(candidate.section_id, candidate)
        return RetrievalBundle(candidates=list(candidates.values()), degraded=degraded)


class _Composer:
    async def compose(
        self,
        run_id: str,
        _question: str,
        candidates: list[Candidate],
        *,
        degraded: bool = False,
    ) -> DiagnosticAnswer:
        candidate = candidates[0]
        claim_id = f"claim-{run_id}"
        citation = Citation(
            id=f"cite-{run_id}",
            evidence_id="E1",
            claim_id=claim_id,
            section_id=candidate.section_id,
            evidence_kind="official_doc",
            title=candidate.title,
            source_url=candidate.citation_url,
            source_anchor=candidate.source_anchor,
            language=candidate.language,
            product_version=candidate.product_version,
            commit_sha=candidate.commit_sha,
            license_id="Apache-2.0",
            quote=candidate.text,
            quote_start=0,
            quote_end=len(candidate.text),
            content_sha256=candidate.content_sha256,
            verified=True,
        )
        return DiagnosticAnswer(
            summary="The Pod exceeded its memory limit and was OOMKilled.",
            claims=[
                Claim(
                    id=claim_id,
                    category="root_cause",
                    text="The Pod exceeded its memory limit and was OOMKilled.",
                    status="supported",
                    confidence=0.9,
                    citation_ids=[citation.id],
                )
            ],
            citations=[citation],
            degraded=degraded,
        )

    async def compose_extractive(
        self,
        run_id: str,
        question: str,
        candidates: list[Candidate],
        *,
        degraded: bool = True,
    ) -> DiagnosticAnswer:
        return await self.compose(run_id, question, candidates, degraded=degraded)


class _Events:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.completed: dict[str, Any] | None = None

    async def emit(self, _run_id: str, event: str, payload: dict[str, Any]) -> None:
        self.events.append((event, payload))

    async def result(self, _run_id: str) -> dict[str, Any] | None:
        return self.completed

    async def complete_with_event(
        self, _run_id: str, result: dict[str, Any], _elapsed_ms: int
    ) -> None:
        self.completed = result


def test_full_diagnosis_requires_diverse_official_citations() -> None:
    claims = [
        Claim(
            id=f"claim-{category}",
            category=category,  # type: ignore[arg-type]
            text=category,
            status="supported",
            confidence=0.9,
            citation_ids=[f"cite-{category}"],
        )
        for category in ("root_cause", "action", "risk")
    ]
    answer = DiagnosticAnswer(
        summary="diagnosis",
        claims=claims,
        citations=[
            Citation(
                id=f"cite-{category}",
                evidence_id=f"E{index}",
                claim_id=f"claim-{category}",
                section_id="one-section",
                evidence_kind="official_doc",
                title="one official document",
                source_url="https://kubernetes.io/docs/tasks/debug/",
                source_anchor=None,
                language="en",
                product_version="1.31",
                commit_sha="a" * 40,
                license_id="Apache-2.0",
                quote="evidence",
                quote_start=0,
                quote_end=8,
                content_sha256="b" * 64,
                verified=True,
            )
            for index, category in enumerate(("root_cause", "action", "risk"), start=1)
        ],
    )

    diversity = _citation_diversity(answer)

    assert diversity == {"document_sections": 1, "source_urls": 1}
    assert _needs_citation_diversity_repair(answer, diversity) is True


@pytest.mark.parametrize("resume_without_checkpoint", [False, True])
async def test_deep_graph_retrieves_grades_supplements_regrades_and_answers(
    resume_without_checkpoint: bool,
) -> None:
    registry = _Registry()
    retrieval = _Retrieval(registry)
    rewriter = _Rewriter()
    events = _Events()
    persisted: list[str] = []

    async def start_run(*_args: Any) -> None:
        return None

    async def persist_result(run_id: str, *_args: Any) -> None:
        persisted.append(run_id)

    graph = DeepAgenticGraph(
        checkpointer=InMemorySaver(),
        settings=AgenticRAGSettings(max_retrieval_rounds=3, max_parallel_branches=4),
        planner_settings=PlannerSettings(
            deep_timeout_ms=None,
            deep_max_rewrite_calls=3,
            max_variants_per_rewrite=2,
        ),
        rewriter=rewriter,  # type: ignore[arg-type]
        retrieval=retrieval,  # type: ignore[arg-type]
        registry=registry,  # type: ignore[arg-type]
        grader=EvidenceGrader(None),
        followup_planner=FollowupPlanner(None),
        composer=_Composer(),  # type: ignore[arg-type]
        graph_builder=EvidenceGraphBuilder(),
        events=events,  # type: ignore[arg-type]
        start_run=start_run,
        persist_result=persist_result,
        kg_ready=True,
    )
    state = await graph.run(
        {
            "run_id": "run-deep-loop",
            "graph_version": graph.settings.graph_version,
            "question": "Pod OOMKilled memory limit",
            "retrieval_query": "Pod OOMKilled memory limit",
            "route": {"depth": "deep", "reason_codes": ["TEST"]},
            "products": ["kubernetes"],
            "product_versions": [],
            "input_hash": "audit",
            "model_overrides": {},
        },
        {
            "incident_candidates": [],
            "artifact_kinds": [],
            "incident_clues": [],
            "model_trace": [],
        },
        resume=resume_without_checkpoint,
    )

    grades = [payload for event, payload in events.events if event == "evidence.graded"]
    assert [item["verdict"] for item in grades] == ["insufficient", "sufficient"]
    assert grades[0]["source_coverage"] == 0.5
    assert grades[1]["source_coverage"] == 1.0
    assert retrieval.calls == [
        "bm25:initial",
        "mix:initial",
        "bm25:followup",
        "mix:followup",
    ]
    assert rewriter.calls == 2
    assert state["retrieval_round"] == 2
    assert state["result"]["answer"]["claims"][0]["status"] == "supported"
    assert persisted == ["run-deep-loop"]
    resumed = await graph.run(
        {"run_id": "run-deep-loop"},
        {"incident_candidates": [], "artifact_kinds": [], "incident_clues": [], "model_trace": []},
        resume=True,
    )
    assert resumed["result"] == state["result"]
    assert persisted == ["run-deep-loop"]
    assert rewriter.calls == 2
