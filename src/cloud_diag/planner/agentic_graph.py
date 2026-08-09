from __future__ import annotations

import json
import operator
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Send
from pydantic import BaseModel, Field

from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import DiagnosticAnswer, EvidenceGraph
from cloud_diag.config import AgenticRAGSettings, PlannerSettings
from cloud_diag.planner.actions import PlanAction, PlannerTrace, RetrievalAction
from cloud_diag.planner.budget import estimate_tokens, optional_timeout
from cloud_diag.planner.events import AgentEventStore
from cloud_diag.planner.followup import FollowupAction, FollowupDecision, FollowupPlanner
from cloud_diag.planner.grader import EvidenceGrade, EvidenceGrader
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.providers.models import ModelCallTrace
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle, RetrievalEvent
from cloud_diag.retrieval.rewrite import QueryRewriter


class CandidateReference(BaseModel):
    id: str
    section_id: str
    chunk_id: str | None = None
    reference_id: str | None = None
    retriever: str
    query_variant_id: str
    rank: int = Field(ge=1)
    raw_score: float | None = None
    fused_score: float | None = None
    rerank_score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_candidate(cls, candidate: Candidate) -> CandidateReference:
        return cls.model_validate(
            candidate.model_dump(
                include={
                    "id",
                    "section_id",
                    "chunk_id",
                    "reference_id",
                    "retriever",
                    "query_variant_id",
                    "rank",
                    "raw_score",
                    "fused_score",
                    "rerank_score",
                    "metadata",
                }
            )
        )


class RetrievalBatch(TypedDict):
    round: int
    action: str
    candidates: list[dict[str, Any]]
    trace: list[dict[str, Any]]
    entities: list[dict[str, Any]]
    relationships: list[dict[str, Any]]
    degraded: bool
    elapsed_ms: int


class DeepRAGState(TypedDict, total=False):
    run_id: str
    graph_version: str
    question: str
    retrieval_query: str
    route: dict[str, Any]
    products: list[str]
    product_versions: list[str]
    input_hash: str
    model_overrides: dict[str, Any]
    variants: list[dict[str, Any]]
    candidate_refs: list[dict[str, Any]]
    final_candidate_refs: list[dict[str, Any]]
    retrieval_batches: Annotated[list[RetrievalBatch], operator.add]
    processed_batch_count: int
    retrieval_round: int
    new_candidate_count: int
    evidence_grade: dict[str, Any]
    followup: dict[str, Any]
    action_history: list[str]
    planner_steps: list[dict[str, Any]]
    control_calls: int
    rewrite_calls: int
    repair_count: int
    retrieval_tokens: int
    active_elapsed_ms: int
    degraded: bool
    stop_reason: str
    entities: list[dict[str, Any]]
    relationships: list[dict[str, Any]]
    answer: dict[str, Any]
    evidence_graph: dict[str, Any]
    result: dict[str, Any]


class DeepGraphContext(TypedDict):
    incident_candidates: list[dict[str, Any]]
    artifact_kinds: list[str]
    incident_clues: list[str]
    model_trace: list[ModelCallTrace]


class _BranchState(TypedDict):
    run_id: str
    round: int
    action: str
    variant: dict[str, Any] | None
    candidate_refs: list[dict[str, Any]]
    remaining_ms: int | None


StartRun = Callable[[str, str, dict[str, Any], list[QueryVariant], dict[str, Any]], None]
PersistResult = Callable[
    [str, RetrievalBundle, DiagnosticAnswer, EvidenceGraph, int], None
]


class DeepAgenticGraph:
    """Checkpointable LangGraph implementation of the complete Deep RAG path."""

    def __init__(
        self,
        *,
        checkpointer: Any,
        settings: AgenticRAGSettings,
        planner_settings: PlannerSettings,
        rewriter: QueryRewriter,
        retrieval: RetrievalEngine,
        registry: SourceRegistry,
        grader: EvidenceGrader,
        followup_planner: FollowupPlanner,
        composer: AnswerComposer,
        graph_builder: EvidenceGraphBuilder,
        events: AgentEventStore,
        start_run: StartRun,
        persist_result: PersistResult,
        kg_ready: bool,
    ) -> None:
        self.settings = settings
        self.planner_settings = planner_settings
        self.rewriter = rewriter
        self.retrieval = retrieval
        self.registry = registry
        self.grader = grader
        self.followup_planner = followup_planner
        self.composer = composer
        self.graph_builder = graph_builder
        self.events = events
        self.start_run = start_run
        self.persist_result = persist_result
        self.kg_ready = kg_ready
        self.graph = self._build().compile(checkpointer=checkpointer)

    def _build(self) -> StateGraph[DeepRAGState, DeepGraphContext, DeepRAGState, DeepRAGState]:
        graph: StateGraph[
            DeepRAGState, DeepGraphContext, DeepRAGState, DeepRAGState
        ] = StateGraph(DeepRAGState, context_schema=DeepGraphContext)
        graph.add_node("prepare", self._prepare)
        graph.add_node("initial_rewrite", self._initial_rewrite)
        graph.add_node("retrieve_branch", self._retrieve_branch)
        graph.add_node("merge_retrieval", self._merge_retrieval)
        graph.add_node("assess_evidence", self._assess_evidence)
        graph.add_node("plan_followup", self._plan_followup)
        graph.add_node("refine_query", self._refine_query)
        graph.add_node("dispatch_followup", cast(Any, self._dispatch_noop))
        graph.add_node("fuse_and_rerank", self._fuse_and_rerank)
        graph.add_node("compose_answer", self._compose_answer)
        graph.add_node("validate_citations", self._validate_citations)
        graph.add_node("prepare_repair", self._prepare_repair)
        graph.add_node("build_evidence_graph", self._build_evidence_graph)
        graph.add_node("idempotent_persist", self._idempotent_persist)

        graph.add_edge(START, "prepare")
        graph.add_edge("prepare", "initial_rewrite")
        graph.add_conditional_edges(
            "initial_rewrite", self._dispatch_initial, ["retrieve_branch"]
        )
        graph.add_edge("retrieve_branch", "merge_retrieval")
        graph.add_edge("merge_retrieval", "assess_evidence")
        graph.add_conditional_edges(
            "assess_evidence",
            self._route_after_assessment,
            {"followup": "plan_followup", "fuse": "fuse_and_rerank"},
        )
        graph.add_conditional_edges(
            "plan_followup",
            self._route_followup,
            {
                "refine": "refine_query",
                "dispatch": "dispatch_followup",
                "fuse": "fuse_and_rerank",
            },
        )
        graph.add_edge("refine_query", "dispatch_followup")
        graph.add_conditional_edges(
            "dispatch_followup", self._dispatch_followup, ["retrieve_branch"]
        )
        graph.add_edge("fuse_and_rerank", "compose_answer")
        graph.add_edge("compose_answer", "validate_citations")
        graph.add_conditional_edges(
            "validate_citations",
            self._route_after_validation,
            {"repair": "prepare_repair", "finish": "build_evidence_graph"},
        )
        graph.add_edge("prepare_repair", "refine_query")
        graph.add_edge("build_evidence_graph", "idempotent_persist")
        graph.add_edge("idempotent_persist", END)
        return graph

    async def run(
        self,
        initial_state: DeepRAGState,
        context: DeepGraphContext,
        *,
        resume: bool = False,
    ) -> DeepRAGState:
        run_id = initial_state["run_id"]
        config: Any = {
            "configurable": {
                "thread_id": run_id,
                "checkpoint_ns": self.settings.graph_version,
            },
            "recursion_limit": self.settings.recursion_limit,
        }
        invocation: DeepRAGState | None = None if resume else initial_state
        result = await self.graph.ainvoke(invocation, config=config, context=context)
        return cast(DeepRAGState, result)

    async def _prepare(self, state: DeepRAGState) -> dict[str, Any]:
        started = time.monotonic()
        self.events.emit(
            state["run_id"],
            "run.started",
            {
                "node": "prepare",
                "graph_version": self.settings.graph_version,
                "status": "running",
            },
        )
        return {
            "graph_version": self.settings.graph_version,
            "retrieval_round": 1,
            "processed_batch_count": 0,
            "candidate_refs": [],
            "final_candidate_refs": [],
            "retrieval_batches": [],
            "action_history": [],
            "planner_steps": [],
            "control_calls": 0,
            "rewrite_calls": 0,
            "repair_count": 0,
            "retrieval_tokens": 0,
            "active_elapsed_ms": self._elapsed(started),
            "degraded": False,
            "stop_reason": "",
            "entities": [],
            "relationships": [],
        }

    async def _initial_rewrite(self, state: DeepRAGState) -> dict[str, Any]:
        started = time.monotonic()
        variants = await self._rewrite_with_timeout(state, state["retrieval_query"])
        route = state["route"]
        self.start_run(
            state["run_id"],
            state["question"],
            route,
            variants,
            state.get("model_overrides", {}),
        )
        self.events.emit(
            state["run_id"],
            "node.completed",
            {
                "node": "initial_rewrite",
                "candidate_count": len(variants),
                "elapsed_ms": self._elapsed(started),
                "status": "completed",
            },
        )
        return {
            "variants": [item.model_dump(mode="json") for item in variants],
            "rewrite_calls": int(state.get("rewrite_calls", 0)) + 1,
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    def _dispatch_initial(self, state: DeepRAGState) -> list[Send]:
        return self._search_sends(state, state.get("variants", []))

    async def _retrieve_branch(
        self, state: _BranchState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        started = time.monotonic()
        action = state["action"]
        variant_payload = state.get("variant")
        variant = QueryVariant.model_validate(variant_payload) if variant_payload else None
        existing = self._hydrate(
            state.get("candidate_refs", []), runtime.context["incident_candidates"]
        )
        try:
            async with optional_timeout(self._seconds(state["remaining_ms"])):
                if action == RetrievalAction.SEARCH_BM25 and variant is not None:
                    bundle = await self.retrieval.search_bm25(variant)
                elif action in {
                    RetrievalAction.SEARCH_LIGHTRAG_MIX,
                    RetrievalAction.SEARCH_LIGHTRAG_NAIVE,
                    RetrievalAction.SEARCH_LIGHTRAG_LOCAL,
                } and variant is not None:
                    mode = cast(
                        Literal["mix", "naive", "local"],
                        {
                            RetrievalAction.SEARCH_LIGHTRAG_MIX: "mix",
                            RetrievalAction.SEARCH_LIGHTRAG_NAIVE: "naive",
                            RetrievalAction.SEARCH_LIGHTRAG_LOCAL: "local",
                        }[cast(RetrievalAction, action)],
                    )
                    bundle = await self.retrieval.search_lightrag(variant, mode)
                elif action == RetrievalAction.FOLLOW_ALIGNED_SECTION:
                    bundle = await self.retrieval.aligned_candidates(existing)
                    bundle.trace.append(
                        RetrievalEvent(
                            action=action,
                            query="alignment lookup",
                            variant_id="alignment",
                            result_count=len(bundle.candidates),
                            elapsed_ms=self._elapsed(started),
                            reason_code="CROSS_LANGUAGE_ALIGNMENT",
                        )
                    )
                elif action == RetrievalAction.FOLLOW_ENTITY_RELATIONS:
                    bundle = await self.retrieval.entity_related_candidates(existing)
                else:
                    bundle = RetrievalBundle(candidates=[], degraded=True)
        except TimeoutError:
            bundle = RetrievalBundle(
                candidates=[],
                trace=[
                    RetrievalEvent(
                        action=str(action),
                        query="bounded retrieval",
                        variant_id=variant.id if variant else "followup",
                        result_count=0,
                        elapsed_ms=self._elapsed(started),
                        status="error",
                        reason_code="MAX_ELAPSED",
                        error_code="TIMEOUT",
                    )
                ],
                degraded=True,
            )
        except Exception as exc:
            bundle = RetrievalBundle(
                candidates=[],
                trace=[
                    RetrievalEvent(
                        action=str(action),
                        query="bounded retrieval",
                        variant_id=variant.id if variant else "followup",
                        result_count=0,
                        elapsed_ms=self._elapsed(started),
                        status="error",
                        reason_code="RETRIEVER_FAILED",
                        error_code=type(exc).__name__[:80],
                    )
                ],
                degraded=True,
            )
        batch: RetrievalBatch = {
            "round": state["round"],
            "action": str(action),
            "candidates": [
                CandidateReference.from_candidate(item).model_dump(mode="json")
                for item in bundle.candidates
            ],
            "trace": [item.model_dump(mode="json") for item in bundle.trace],
            "entities": [_compact_entity(item) for item in bundle.entities],
            "relationships": [_compact_relationship(item) for item in bundle.relationships],
            "degraded": bundle.degraded,
            "elapsed_ms": self._elapsed(started),
        }
        return {"retrieval_batches": [batch]}

    async def _merge_retrieval(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        batches = state.get("retrieval_batches", [])
        processed = int(state.get("processed_batch_count", 0))
        additions = batches[processed:]
        existing = {
            str(item["section_id"]): item for item in state.get("candidate_refs", [])
        }
        before = len(existing)
        for batch in additions:
            for reference in batch["candidates"]:
                existing.setdefault(str(reference["section_id"]), reference)
        references = list(existing.values())
        hydrated_new = self._hydrate(
            [item for batch in additions for item in batch["candidates"]],
            runtime.context["incident_candidates"],
        )
        token_count = int(state.get("retrieval_tokens", 0)) + sum(
            estimate_tokens(item.text) for item in hydrated_new[:12]
        )
        degraded = bool(state.get("degraded")) or any(
            batch["degraded"] for batch in additions
        )
        stop_reason = state.get("stop_reason", "")
        if token_count > self.planner_settings.deep_retrieval_tokens:
            degraded = True
            stop_reason = "MAX_RETRIEVAL_TOKENS"

        steps = list(state.get("planner_steps", []))
        seen_actions = {
            (str(step.get("action")), tuple(step.get("variant_ids", []))) for step in steps
        }
        for batch in additions:
            variant_ids = sorted(
                {
                    str(event.get("variant_id"))
                    for event in batch["trace"]
                    if event.get("variant_id")
                }
            )[:4]
            marker = (batch["action"], tuple(variant_ids))
            allowed_actions = {item.value for item in RetrievalAction}
            if marker in seen_actions or batch["action"] not in allowed_actions:
                continue
            seen_actions.add(marker)
            steps.append(
                PlanAction(
                    action=RetrievalAction(batch["action"]),
                    variant_ids=variant_ids,
                    reason_code=_batch_reason(batch),
                ).model_dump(mode="json")
            )

        entities = _merge_compact(state.get("entities", []), additions, "entities")
        relationships = _merge_compact(
            state.get("relationships", []), additions, "relationships"
        )
        new_count = len(existing) - before
        branch_elapsed = max((batch["elapsed_ms"] for batch in additions), default=0)
        self.events.emit(
            state["run_id"],
            "retrieval.completed",
            {
                "node": "merge_retrieval",
                "retrieval_round": state["retrieval_round"],
                "candidate_count": len(references),
                "degraded": degraded,
                "elapsed_ms": branch_elapsed,
                "reason_codes": [stop_reason] if stop_reason else [],
            },
        )
        return {
            "candidate_refs": references,
            "processed_batch_count": len(batches),
            "new_candidate_count": new_count,
            "retrieval_tokens": token_count,
            "degraded": degraded,
            "stop_reason": stop_reason,
            "planner_steps": steps,
            "entities": entities,
            "relationships": relationships,
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0)) + branch_elapsed,
        }

    async def _assess_evidence(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        started = time.monotonic()
        candidates = self._hydrate(
            state.get("candidate_refs", []), runtime.context["incident_candidates"]
        )
        allow_llm = int(state.get("control_calls", 0)) < self.settings.max_control_calls
        try:
            async with optional_timeout(self._remaining_seconds(state)):
                grade = await self.grader.assess(
                    state["question"], candidates, allow_llm=allow_llm
                )
        except TimeoutError:
            grade = await self.grader.assess(
                state["question"], candidates, allow_llm=False
            )
        calls = int(state.get("control_calls", 0)) + int(grade.llm_used)
        self.events.emit(
            state["run_id"],
            "evidence.graded",
            {
                "node": "assess_evidence",
                "retrieval_round": state["retrieval_round"],
                "candidate_count": len(candidates),
                "coverage": round(grade.coverage, 4),
                "score": round(grade.score, 4),
                "verdict": grade.verdict,
                "reason_codes": grade.reason_codes,
                "elapsed_ms": self._elapsed(started),
            },
        )
        return {
            "evidence_grade": grade.model_dump(mode="json"),
            "control_calls": calls,
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    def _route_after_assessment(self, state: DeepRAGState) -> Literal["followup", "fuse"]:
        grade = EvidenceGrade.model_validate(state["evidence_grade"])
        timeout_ms = self.planner_settings.deep_timeout_ms
        budget_exhausted = (
            state["retrieval_round"] >= self.settings.max_retrieval_rounds
            or (
                timeout_ms is not None
                and int(state.get("active_elapsed_ms", 0)) >= timeout_ms
            )
            or bool(state.get("stop_reason"))
            or (
                state["retrieval_round"] > 1
                and int(state.get("new_candidate_count", 0)) == 0
            )
        )
        return "fuse" if grade.verdict == "sufficient" or budget_exhausted else "followup"

    async def _plan_followup(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        started = time.monotonic()
        grade = EvidenceGrade.model_validate(state["evidence_grade"])
        candidates = self._hydrate(
            state.get("candidate_refs", []), runtime.context["incident_candidates"]
        )
        allow_llm = int(state.get("control_calls", 0)) < self.settings.max_control_calls
        try:
            async with optional_timeout(self._remaining_seconds(state)):
                decision = await self.followup_planner.choose(
                    state["question"],
                    grade,
                    candidates,
                    state.get("action_history", []),
                    kg_ready=self.kg_ready,
                    allow_llm=allow_llm,
                )
        except TimeoutError:
            decision = await self.followup_planner.choose(
                state["question"],
                grade,
                candidates,
                state.get("action_history", []),
                kg_ready=self.kg_ready,
                allow_llm=False,
            )
        if (
            decision.action in {FollowupAction.REFINE_QUERY, FollowupAction.RETRIEVE_MORE}
            and int(state.get("rewrite_calls", 0))
            >= self.planner_settings.deep_max_rewrite_calls
        ):
            decision = FollowupDecision(
                action=(
                    FollowupAction.FOLLOW_ALIGNMENT
                    if FollowupAction.FOLLOW_ALIGNMENT not in state.get("action_history", [])
                    else FollowupAction.STOP
                ),
                reason_code="MAX_REWRITES",
            )
        calls = int(state.get("control_calls", 0)) + int(decision.llm_used)
        history = [*state.get("action_history", []), decision.action.value]
        if history.count(decision.action.value) > 1 and decision.action != FollowupAction.STOP:
            decision = FollowupDecision(
                action=FollowupAction.STOP, reason_code="LOOP_DETECTED"
            )
        next_round = state["retrieval_round"] + int(
            decision.action != FollowupAction.STOP
        )
        self.events.emit(
            state["run_id"],
            "loop.decided",
            {
                "node": "plan_followup",
                "action": decision.action.value,
                "retrieval_round": next_round,
                "reason_codes": [decision.reason_code],
                "elapsed_ms": self._elapsed(started),
            },
        )
        return {
            "followup": decision.model_dump(mode="json"),
            "action_history": history,
            "retrieval_round": next_round,
            "control_calls": calls,
            "stop_reason": (
                decision.reason_code if decision.action == FollowupAction.STOP else ""
            ),
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    def _route_followup(self, state: DeepRAGState) -> Literal["refine", "dispatch", "fuse"]:
        decision = FollowupDecision.model_validate(state["followup"])
        if decision.action == FollowupAction.STOP:
            return "fuse"
        if decision.action in {FollowupAction.REFINE_QUERY, FollowupAction.RETRIEVE_MORE}:
            return "refine"
        return "dispatch"

    async def _refine_query(self, state: DeepRAGState) -> dict[str, Any]:
        started = time.monotonic()
        decision = FollowupDecision.model_validate(state["followup"])
        query = decision.query or state["retrieval_query"]
        generated = await self._rewrite_with_timeout(state, query)
        known = {
            str(item["query"]).casefold().strip() for item in state.get("variants", [])
        }
        variants = [
            item.model_dump(mode="json")
            for item in generated
            if item.query.casefold().strip() not in known
        ][: self.planner_settings.max_variants_per_rewrite]
        if not variants:
            fallback_query = f"{query} evidence remediation"[:4000]
            fallback = QueryVariant(
                id=f"qv-agent-{state['retrieval_round']}",
                query=fallback_query,
                language="mixed",
                kind="planner",
            )
            variants = [fallback.model_dump(mode="json")]
        return {
            "variants": variants,
            "rewrite_calls": int(state.get("rewrite_calls", 0)) + 1,
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    async def _dispatch_noop(self, _state: DeepRAGState) -> dict[str, Any]:
        return {}

    def _dispatch_followup(self, state: DeepRAGState) -> list[Send]:
        decision = FollowupDecision.model_validate(state["followup"])
        if decision.action in {FollowupAction.REFINE_QUERY, FollowupAction.RETRIEVE_MORE}:
            return self._search_sends(state, state.get("variants", []))
        action = (
            RetrievalAction.FOLLOW_ALIGNED_SECTION
            if decision.action == FollowupAction.FOLLOW_ALIGNMENT
            else RetrievalAction.FOLLOW_ENTITY_RELATIONS
        )
        return [self._send(state, action, None)]

    async def _fuse_and_rerank(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        started = time.monotonic()
        bundles = self._hydrate_batches(state, runtime.context["incident_candidates"])
        try:
            async with optional_timeout(self._remaining_seconds(state)):
                bundle = await self.retrieval.finalize(
                    state["retrieval_query"], bundles, degraded=bool(state.get("degraded"))
                )
        except TimeoutError:
            candidates = self._hydrate(
                state.get("candidate_refs", []), runtime.context["incident_candidates"]
            )[: self.retrieval.settings.evidence_limit]
            bundle = RetrievalBundle(candidates=candidates, degraded=True)
        products = set(state.get("products", []))
        versions = set(state.get("product_versions", []))
        if products or versions:
            bundle.candidates = [
                item
                for item in bundle.candidates
                if (not products or item.product in products)
                and (not versions or item.product_version in versions)
            ]
        return {
            "final_candidate_refs": [
                CandidateReference.from_candidate(item).model_dump(mode="json")
                for item in bundle.candidates
            ],
            "degraded": bundle.degraded,
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    async def _compose_answer(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        started = time.monotonic()
        candidates = self._answer_candidates(state, runtime.context)
        try:
            async with optional_timeout(self._remaining_seconds(state)):
                answer = await self.composer.compose(
                    state["run_id"],
                    state["question"],
                    candidates,
                    degraded=bool(state.get("degraded")),
                )
        except TimeoutError:
            answer = await self.composer.compose_extractive(
                state["run_id"], state["question"], candidates
            )
        return {
            "answer": answer.model_dump(mode="json"),
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    async def _validate_citations(self, state: DeepRAGState) -> dict[str, Any]:
        answer = DiagnosticAnswer.model_validate(state["answer"])
        unsupported = [
            claim
            for claim in answer.claims
            if claim.major and (claim.status == "speculation" or not claim.citation_ids)
        ]
        self.events.emit(
            state["run_id"],
            "answer.validated",
            {
                "node": "validate_citations",
                "candidate_count": len(answer.citations),
                "status": "repair_required" if unsupported else "completed",
                "reason_codes": (
                    ["MAJOR_CLAIM_WITHOUT_EVIDENCE"] if unsupported else ["CITATIONS_VALID"]
                ),
            },
        )
        return {}

    def _route_after_validation(self, state: DeepRAGState) -> Literal["repair", "finish"]:
        answer = DiagnosticAnswer.model_validate(state["answer"])
        needs_repair = any(
            claim.major and (claim.status == "speculation" or not claim.citation_ids)
            for claim in answer.claims
        )
        remaining_ms = self._remaining_ms(state)
        has_budget = (
            int(state.get("repair_count", 0)) < self.settings.max_answer_repairs
            and state["retrieval_round"] < self.settings.max_retrieval_rounds
            and (remaining_ms is None or remaining_ms > 1)
        )
        return "repair" if needs_repair and has_budget else "finish"

    async def _prepare_repair(self, state: DeepRAGState) -> dict[str, Any]:
        answer = DiagnosticAnswer.model_validate(state["answer"])
        missing = " ".join(
            claim.text[:240]
            for claim in answer.claims
            if claim.major and (claim.status == "speculation" or not claim.citation_ids)
        )
        decision = FollowupDecision(
            action=FollowupAction.REFINE_QUERY,
            query=f"{state['question']} {missing} official evidence"[:1000],
            reason_code="CITATION_REPAIR_RETRIEVAL",
        )
        return {
            "followup": decision.model_dump(mode="json"),
            "repair_count": int(state.get("repair_count", 0)) + 1,
            "retrieval_round": state["retrieval_round"] + 1,
            "action_history": [
                *state.get("action_history", []),
                "CITATION_REPAIR",
            ],
        }

    async def _build_evidence_graph(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        started = time.monotonic()
        answer = DiagnosticAnswer.model_validate(state["answer"])
        candidates = self._answer_candidates(state, runtime.context)
        trace = self._planner_trace(state)
        graph = self.graph_builder.build(
            state["run_id"],
            state["question"],
            answer,
            candidates,
            state.get("entities", []),
            trace,
        )
        return {
            "evidence_graph": graph.model_dump(mode="json"),
            "active_elapsed_ms": int(state.get("active_elapsed_ms", 0))
            + self._elapsed(started),
        }

    async def _idempotent_persist(
        self, state: DeepRAGState, runtime: Runtime[DeepGraphContext]
    ) -> dict[str, Any]:
        existing = self.events.result(state["run_id"])
        if existing is not None:
            return {"result": existing}
        answer = DiagnosticAnswer.model_validate(state["answer"])
        graph = EvidenceGraph.model_validate(state["evidence_graph"])
        final_candidates = self._hydrate(
            state.get("final_candidate_refs", []), runtime.context["incident_candidates"]
        )
        trace_events = [
            RetrievalEvent.model_validate(event)
            for batch in state.get("retrieval_batches", [])
            for event in batch["trace"]
        ]
        bundle = RetrievalBundle(
            candidates=final_candidates,
            trace=trace_events,
            entities=state.get("entities", []),
            relationships=state.get("relationships", []),
            degraded=bool(state.get("degraded")),
        )
        planner_trace = self._planner_trace(state)
        elapsed = int(state.get("active_elapsed_ms", 0))
        self.persist_result(state["run_id"], bundle, answer, graph, elapsed)
        result = {
            "run_id": state["run_id"],
            "route": state["route"],
            "variants": state.get("variants", []),
            "answer": answer.model_dump(mode="json"),
            "evidence_graph": graph.model_dump(mode="json"),
            "retrieved_section_ids": [item.section_id for item in final_candidates],
            "retrieval_trace": [item.model_dump(mode="json") for item in trace_events],
            "planner_trace": planner_trace.model_dump(mode="json"),
            "model_trace": [
                item.model_dump(mode="json") for item in runtime.context["model_trace"]
            ],
            "elapsed_ms": elapsed,
        }
        self.events.complete_with_event(state["run_id"], result, elapsed)
        return {"result": result}

    def _search_sends(
        self, state: DeepRAGState, variants: list[dict[str, Any]]
    ) -> list[Send]:
        primary = (
            RetrievalAction.SEARCH_LIGHTRAG_MIX
            if self.kg_ready
            else RetrievalAction.SEARCH_LIGHTRAG_NAIVE
        )
        sends: list[Send] = []
        for variant in variants:
            sends.append(self._send(state, RetrievalAction.SEARCH_BM25, variant))
            sends.append(self._send(state, primary, variant))
        return sends[: self.settings.max_parallel_branches]

    def _send(
        self,
        state: DeepRAGState,
        action: RetrievalAction,
        variant: dict[str, Any] | None,
    ) -> Send:
        branch: _BranchState = {
            "run_id": state["run_id"],
            "round": state["retrieval_round"],
            "action": action.value,
            "variant": variant,
            "candidate_refs": state.get("candidate_refs", []),
            "remaining_ms": self._remaining_ms(state),
        }
        return Send("retrieve_branch", branch)

    async def _rewrite_with_timeout(
        self, state: DeepRAGState, query: str
    ) -> list[QueryVariant]:
        try:
            async with optional_timeout(self._remaining_seconds(state)):
                return await self.rewriter.rewrite(
                    query, self.planner_settings.max_variants_per_rewrite
                )
        except Exception:
            return self.rewriter.fallback(
                query, self.planner_settings.max_variants_per_rewrite
            )

    def _hydrate(
        self,
        references: list[dict[str, Any]],
        incident_payloads: list[dict[str, Any]],
    ) -> list[Candidate]:
        incidents = {
            item.section_id: item for item in map(Candidate.model_validate, incident_payloads)
        }
        result: list[Candidate] = []
        for payload in references:
            reference = CandidateReference.model_validate(payload)
            incident = incidents.get(reference.section_id)
            if incident is not None:
                result.append(incident.model_copy(update=reference.model_dump()))
                continue
            section = self.registry.get_section(reference.section_id)
            if section is None:
                continue
            metadata = {**section.metadata, **reference.metadata, "license_id": section.license_id}
            result.append(
                Candidate(
                    **reference.model_dump(exclude={"metadata"}),
                    text=section.content,
                    title=section.title,
                    file_source=section.file_source,
                    language=section.language,
                    source_url=section.canonical_url,
                    source_anchor=section.anchor,
                    source_tier=cast(
                        Literal["official", "curated", "incident"], section.source_tier
                    ),
                    product=section.product,
                    product_version=section.product_version,
                    commit_sha=section.commit_sha,
                    content_sha256=section.content_sha256,
                    metadata=metadata,
                )
            )
        return result

    def _hydrate_batches(
        self, state: DeepRAGState, incident_payloads: list[dict[str, Any]]
    ) -> list[RetrievalBundle]:
        return [
            RetrievalBundle(
                candidates=self._hydrate(batch["candidates"], incident_payloads),
                trace=[RetrievalEvent.model_validate(item) for item in batch["trace"]],
                entities=batch["entities"],
                relationships=batch["relationships"],
                degraded=batch["degraded"],
            )
            for batch in state.get("retrieval_batches", [])
        ]

    def _answer_candidates(
        self, state: DeepRAGState, context: DeepGraphContext
    ) -> list[Candidate]:
        incidents = [Candidate.model_validate(item) for item in context["incident_candidates"]]
        external = self._hydrate(
            state.get("final_candidate_refs", []), context["incident_candidates"]
        )
        return [*incidents, *external]

    def _planner_trace(self, state: DeepRAGState) -> PlannerTrace:
        grade = EvidenceGrade.model_validate(state.get("evidence_grade", {}))
        reason = state.get("stop_reason") or (
            "ENOUGH_EVIDENCE" if grade.verdict == "sufficient" else "MAX_RETRIEVAL_ROUNDS"
        )
        return PlannerTrace(
            steps=[PlanAction.model_validate(item) for item in state.get("planner_steps", [])],
            stopped_reason=reason,
            elapsed_ms=int(state.get("active_elapsed_ms", 0)),
            retrieval_tokens=int(state.get("retrieval_tokens", 0)),
            agent_calls=int(state.get("control_calls", 0)),
            limit_reached=grade.verdict != "sufficient",
        )

    def _remaining_ms(self, state: DeepRAGState) -> int | None:
        timeout_ms = self.planner_settings.deep_timeout_ms
        if timeout_ms is None:
            return None
        return max(
            1,
            timeout_ms - int(state.get("active_elapsed_ms", 0)),
        )

    def _remaining_seconds(self, state: DeepRAGState) -> float | None:
        return self._seconds(self._remaining_ms(state))

    @staticmethod
    def _seconds(milliseconds: int | None) -> float | None:
        return None if milliseconds is None else max(0.001, milliseconds / 1000)

    @staticmethod
    def _elapsed(started: float) -> int:
        return max(0, int((time.monotonic() - started) * 1000))


def _compact_entity(item: dict[str, Any]) -> dict[str, Any]:
    return {
        key: item[key]
        for key in ("entity_id", "entity_name", "entity_type", "source", "confidence")
        if key in item and isinstance(item[key], str | int | float | bool | type(None))
    }


def _compact_relationship(item: dict[str, Any]) -> dict[str, Any]:
    return {
        key: item[key]
        for key in (
            "id",
            "src_id",
            "tgt_id",
            "source_entity_id",
            "target_entity_id",
            "relation_type",
            "confidence",
        )
        if key in item and isinstance(item[key], str | int | float | bool | type(None))
    }


def _merge_compact(
    existing: list[dict[str, Any]],
    batches: list[RetrievalBatch],
    key: Literal["entities", "relationships"],
) -> list[dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    additions = [
        item
        for batch in batches
        for item in (batch["entities"] if key == "entities" else batch["relationships"])
    ]
    for item in [*existing, *additions]:
        marker = str(
            item.get("id")
            or item.get("entity_id")
            or item.get("entity_name")
            or json.dumps(item, sort_keys=True)
        )
        result.setdefault(marker, item)
    return list(result.values())


def _batch_reason(batch: RetrievalBatch) -> str:
    for event in batch["trace"]:
        reason = event.get("reason_code")
        if isinstance(reason, str) and reason:
            normalized = "".join(
                character
                for character in reason.upper()
                if character.isalnum() or character == "_"
            )
            if normalized:
                return normalized[:64]
    return "AGENTIC_RETRIEVAL"
