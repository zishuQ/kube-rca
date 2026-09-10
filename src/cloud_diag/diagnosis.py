from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from functools import partial
from itertools import zip_longest
from typing import Any, Literal, cast

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pydantic import BaseModel, Field, PrivateAttr

from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import DiagnosticAnswer, EvidenceGraph
from cloud_diag.compat import LIGHTRAG_COMMIT, LIGHTRAG_VERSION
from cloud_diag.config import AppSettings, ModelRole
from cloud_diag.db.connection import Database
from cloud_diag.ingest.incident_classifier import IncidentClassifier
from cloud_diag.ingest.incident_selection import select_incident_evidence
from cloud_diag.ingest.normalizers import DocumentInput, NormalizationContext, NormalizerRegistry
from cloud_diag.ingest.redaction import (
    REDACTION_POLICY_VERSION,
    redact_question,
    redact_secrets,
)
from cloud_diag.planner.actions import PlannerTrace
from cloud_diag.planner.agentic_graph import DeepAgenticGraph, DeepGraphContext, DeepRAGState
from cloud_diag.planner.budget import BudgetExceeded, PlannerBudget, optional_timeout
from cloud_diag.planner.events import AgentEventStore
from cloud_diag.planner.executor import BoundedPlanner
from cloud_diag.planner.followup import FollowupPlanner
from cloud_diag.planner.grader import EvidenceGrader
from cloud_diag.provenance.hashing import sha256_text, stable_id
from cloud_diag.providers.models import ModelCallTrace
from cloud_diag.providers.tracing import capture_model_calls
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.models import (
    Candidate,
    EvidenceCoverage,
    QueryVariant,
    RetrievalBundle,
    RetrievalEvent,
)
from cloud_diag.retrieval.query_budget import bound_internal_query
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.router import DepthRouter, RouteDecision
from cloud_diag.retrieval.scope import RetrievalScope

logger = logging.getLogger(__name__)


class IncidentArtifacts(BaseModel):
    logs: list[str] = Field(default_factory=list, max_length=10)
    yaml: list[str] = Field(default_factory=list, max_length=10)
    events: list[str] = Field(default_factory=list, max_length=10)


class IncidentArtifactError(ValueError):
    pass


class ModelOverride(BaseModel):
    """One allowlisted provider/model choice for this diagnosis run."""

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)


class DiagnosisRequest(BaseModel):
    _original_input_hash: str | None = PrivateAttr(default=None)
    question: str = Field(min_length=2, max_length=20_000)
    raw_input: str | None = Field(default=None, min_length=2, max_length=2_000_000)
    artifacts: IncidentArtifacts = Field(default_factory=IncidentArtifacts)
    force_depth: Literal["fast", "deep"] | None = None
    subject_id: str | None = Field(default=None, max_length=200)
    products: list[Literal["kubernetes"]] = Field(default_factory=list, max_length=3)
    product_versions: list[str] = Field(default_factory=list, max_length=10)
    model_overrides: dict[ModelRole, ModelOverride] = Field(default_factory=dict, max_length=6)


class PreparedIncidentArtifacts(IncidentArtifacts):
    # Public limits apply before classification. Internal merging must not turn
    # separately valid documents into an oversized document or discard blocks.
    logs: list[str] = Field(default_factory=list)
    yaml: list[str] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)


class DiagnosisSnapshot(DiagnosisRequest):
    # Redaction can expand strings; old snapshots can also contain a long
    # classified question. The external request validator is not a storage schema.
    question: str = Field(min_length=1)
    raw_input: str | None = None
    artifacts: PreparedIncidentArtifacts = Field(default_factory=PreparedIncidentArtifacts)


class DiagnosisResult(BaseModel):
    run_id: str
    route: RouteDecision
    variants: list[QueryVariant]
    answer: DiagnosticAnswer
    evidence_graph: EvidenceGraph
    retrieved_section_ids: list[str]
    evidence_coverage: EvidenceCoverage = Field(default_factory=EvidenceCoverage)
    retrieval_trace: list[RetrievalEvent]
    planner_trace: PlannerTrace | None = None
    model_trace: list[ModelCallTrace] = Field(default_factory=list)
    elapsed_ms: int


class DiagnosisService:
    def __init__(
        self,
        database: Database,
        settings: AppSettings,
        normalizers: NormalizerRegistry,
        rewriter: QueryRewriter,
        router: DepthRouter,
        retrieval: RetrievalEngine,
        planner: BoundedPlanner,
        composer: AnswerComposer,
        graph_builder: EvidenceGraphBuilder,
        grader: EvidenceGrader | None = None,
        followup_planner: FollowupPlanner | None = None,
        incident_classifier: IncidentClassifier | None = None,
    ) -> None:
        self.database = database
        self.settings = settings
        self.normalizers = normalizers
        self.rewriter = rewriter
        self.router = router
        self.retrieval = retrieval
        self.planner = planner
        self.composer = composer
        self.graph_builder = graph_builder
        self.events = AgentEventStore(database)
        self.grader = grader or EvidenceGrader(None)
        self.followup_planner = followup_planner or FollowupPlanner(None)
        self.incident_classifier = incident_classifier or IncidentClassifier(None)
        self.deep_graph: DeepAgenticGraph | None = None
        self._checkpointer_context: AbstractAsyncContextManager[AsyncPostgresSaver] | None = None
        self._start_lock = asyncio.Lock()
        self._background_tasks: dict[str, asyncio.Task[None]] = {}
        self._kg_ready = False

    async def start(self, *, kg_ready: bool | None = None) -> None:
        if self.deep_graph is not None:
            return
        async with self._start_lock:
            if self.deep_graph is not None:
                return
            os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")
            os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
            os.environ.setdefault("LANGSMITH_TRACING", "false")
            context = AsyncPostgresSaver.from_conn_string(self.settings.checkpoint_database_url)
            saver = await context.__aenter__()
            await saver.setup()
            self._checkpointer_context = cast(
                AbstractAsyncContextManager[AsyncPostgresSaver], context
            )
            self._kg_ready = self._kg_ready if kg_ready is None else kg_ready
            self.deep_graph = DeepAgenticGraph(
                checkpointer=saver,
                settings=self.settings.agentic_rag,
                planner_settings=self.settings.planner,
                rewriter=self.rewriter,
                retrieval=self.retrieval,
                registry=self.retrieval.registry,
                grader=self.grader,
                followup_planner=self.followup_planner,
                composer=self.composer,
                graph_builder=self.graph_builder,
                events=self.events,
                start_run=self._graph_start_run,
                persist_result=self._persist_result,
                persist_snapshot=self._persist_snapshot,
                kg_ready=self._kg_ready,
            )
            await self.events.interrupt_running()
            expired = await self.events.cleanup(
                self.settings.agentic_rag.completed_checkpoint_ttl_hours,
                self.settings.agentic_rag.interrupted_checkpoint_ttl_hours,
                self.settings.agentic_rag.event_retention_hours,
            )
            for run_id in expired:
                try:
                    await saver.adelete_thread(run_id)
                except Exception:
                    logger.warning(
                        "Unable to delete expired LangGraph checkpoint; will retry",
                        exc_info=True,
                    )
                    continue
                await self.events.mark_checkpoint_deleted(run_id)

    async def close(self) -> None:
        for task in self._background_tasks.values():
            if not task.done():
                task.cancel()
        if self._background_tasks:
            await asyncio.gather(*self._background_tasks.values(), return_exceptions=True)
        self._background_tasks.clear()
        if self._checkpointer_context is not None:
            await self._checkpointer_context.__aexit__(None, None, None)
            self._checkpointer_context = None
            self.deep_graph = None

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        with capture_model_calls() as model_trace:
            return await self._diagnose(request, model_trace)

    async def _diagnose(
        self, request: DiagnosisRequest, model_trace: list[ModelCallTrace]
    ) -> DiagnosisResult:
        started = time.monotonic()
        budget = self._budget("deep" if request.force_depth == "deep" else "fast", started=started)
        request = await self._prepare_request(request, remaining=budget.remaining_seconds)
        run_id = stable_id("run", datetime.now(UTC).isoformat(), request.question, length=24)
        incident_candidates, artifact_kinds, incident_clues = self._incident_evidence(
            run_id, request.artifacts
        )
        route = self.router.decide(request.question, artifact_kinds)
        if request.force_depth:
            route = RouteDecision(depth=request.force_depth, reason_codes=["USER_OVERRIDE"])
        retrieval_query = self._retrieval_query(request, incident_clues)
        if route.depth == "deep":
            return await self._diagnose_deep(
                request,
                run_id,
                route,
                retrieval_query,
                incident_candidates,
                artifact_kinds,
                model_trace,
                budget=self._budget("deep", started=started),
            )

        budget.consume_rewrite()
        try:
            async with optional_timeout(budget.remaining_seconds):
                variants = await self.rewriter.rewrite(
                    retrieval_query, self.settings.planner.fast_mqe_variants
                )
        except TimeoutError:
            variants = self.rewriter.fallback(
                retrieval_query, self.settings.planner.fast_mqe_variants
            )
        await self._start_run(
            run_id,
            request.question,
            route,
            variants,
            request.model_overrides,
        )
        planner_trace: PlannerTrace | None = None
        try:
            try:
                async with optional_timeout(budget.remaining_seconds):
                    bundle = await self.retrieval.fast_search(
                        retrieval_query, variants, scope=self._scope(request)
                    )
            except TimeoutError:
                bundle = RetrievalBundle(candidates=[], degraded=True)
            bounded: list[Candidate] = []
            for candidate in bundle.candidates:
                try:
                    budget.add_context(candidate.text)
                except BudgetExceeded:
                    bundle.degraded = True
                    break
                bounded.append(candidate)
            bundle.candidates = bounded
            candidates = incident_candidates + bundle.candidates
            try:
                async with optional_timeout(budget.remaining_for(0.05)):
                    answer = await self.composer.compose(
                        run_id,
                        request.question,
                        candidates,
                        degraded=bundle.degraded,
                    )
            except TimeoutError:
                answer = await self.composer.compose_extractive(
                    run_id, request.question, candidates, degraded=True
                )
                answer = answer.model_copy(
                    update={
                        "degraded": True,
                        "warnings": list(dict.fromkeys([*answer.warnings, "GENERATION_TIMEOUT"])),
                    }
                )
            graph = self.graph_builder.build(
                run_id,
                request.question,
                answer,
                candidates,
                bundle.entities,
                bundle.relationships,
                planner_trace,
                bundle.trace,
            )
            elapsed_ms = int((time.monotonic() - started) * 1000)
            await self._persist_result(run_id, bundle, answer, graph, elapsed_ms)
            await self._persist_model_trace(run_id, model_trace)
            result = DiagnosisResult(
                run_id=run_id,
                route=route,
                variants=variants,
                answer=answer,
                evidence_graph=graph,
                retrieved_section_ids=[candidate.section_id for candidate in bundle.candidates],
                evidence_coverage=bundle.evidence_coverage or EvidenceCoverage(),
                retrieval_trace=bundle.trace,
                planner_trace=planner_trace,
                model_trace=model_trace,
                elapsed_ms=elapsed_ms,
            )
            await self._persist_snapshot(run_id, result.model_dump(mode="json"))
            return result
        except Exception as exc:
            await self._persist_model_trace(run_id, model_trace)
            await self.database.execute(
                """
                UPDATE query_runs SET status='failed', finished_at=:finished_at, error=:error
                WHERE id=:run_id
                """,
                {
                    "finished_at": datetime.now(UTC),
                    "error": type(exc).__name__,
                    "run_id": run_id,
                },
            )
            raise

    async def _diagnose_deep(
        self,
        request: DiagnosisRequest,
        run_id: str,
        route: RouteDecision,
        retrieval_query: str,
        incident_candidates: list[Candidate],
        artifact_kinds: list[str],
        model_trace: list[ModelCallTrace],
        *,
        resume: bool = False,
        lease_acquired: bool = False,
        budget: PlannerBudget | None = None,
    ) -> DiagnosisResult:
        budget = budget or self._budget("deep")
        owns_run = lease_acquired
        try:
            async with optional_timeout(budget.remaining_seconds):
                await self.start()
                assert self.deep_graph is not None
                input_hash = self._input_hash(request)
                await self.events.create(
                    run_id,
                    input_hash,
                    self.settings.agentic_rag.graph_version,
                    request_snapshot=request.model_dump(mode="json"),
                )
                owner = f"sync-{uuid.uuid4().hex}"
                if not lease_acquired and not await self.events.acquire(run_id, owner):
                    existing = await self.events.result(run_id)
                    if existing is not None:
                        return DiagnosisResult.model_validate(existing)
                    raise RuntimeError("Diagnosis run is already active")
                owns_run = True
                initial = self._deep_initial_state(
                    request, run_id, route, retrieval_query, input_hash
                )
                initial["active_elapsed_ms"] = budget.elapsed_ms
                context = self._deep_context(incident_candidates, artifact_kinds, model_trace)
                state = await self.deep_graph.run(initial, context, resume=resume)
            result = DiagnosisResult.model_validate(state["result"])
            result.model_trace = list(model_trace)
            await self._persist_model_trace(run_id, model_trace)
            await self.events.complete(run_id, result.model_dump(mode="json"))
            return result
        except TimeoutError:
            if not owns_run:
                raise
            await self.events.fail(run_id, "EXECUTION_TIMEOUT", interrupted=True)
            await self.events.emit(
                run_id,
                "run.failed",
                {
                    "node": "graph",
                    "status": "interrupted",
                    "error_code": "EXECUTION_TIMEOUT",
                    "recoverable": True,
                },
            )
            raise
        except asyncio.CancelledError:
            if not owns_run:
                raise
            await self.events.fail(run_id, "EXECUTION_CANCELLED", interrupted=True)
            await self.events.emit(
                run_id,
                "run.failed",
                {
                    "node": "graph",
                    "status": "interrupted",
                    "error_code": "EXECUTION_CANCELLED",
                    "recoverable": True,
                },
            )
            raise
        except Exception as exc:
            if not owns_run:
                raise
            await self.events.fail(run_id, type(exc).__name__)
            if await self.events.get(run_id):
                await self.events.emit(
                    run_id,
                    "run.failed",
                    {
                        "node": "graph",
                        "status": "failed",
                        "error_code": type(exc).__name__,
                        "recoverable": True,
                    },
                )
            row = await self.database.fetch_one(
                "SELECT id FROM query_runs WHERE id=:run_id", {"run_id": run_id}
            )
            if row:
                await self.database.execute(
                    """
                    UPDATE query_runs SET status='failed', finished_at=:finished_at, error=:error
                    WHERE id=:run_id
                    """,
                    {
                        "finished_at": datetime.now(UTC),
                        "error": type(exc).__name__,
                        "run_id": run_id,
                    },
                )
            raise

    async def start_stream(self, request: DiagnosisRequest) -> str:
        budget = self._budget("deep")
        async with optional_timeout(budget.remaining_seconds):
            await self.start()
        request = await self._prepare_request(request, remaining=budget.remaining_for(0.05))
        run_id = stable_id("run", datetime.now(UTC).isoformat(), request.question, length=24)
        incident_candidates, artifact_kinds, incident_clues = self._incident_evidence(
            run_id, request.artifacts
        )
        route = RouteDecision(depth="deep", reason_codes=["STREAM_DEEP"])
        retrieval_query = self._retrieval_query(request, incident_clues)
        input_hash = self._input_hash(request)
        await self.events.create(
            run_id,
            input_hash,
            self.settings.agentic_rag.graph_version,
            request_snapshot=request.model_dump(mode="json"),
        )
        owner = f"stream-{uuid.uuid4().hex}"
        if not await self.events.acquire(run_id, owner):
            raise RuntimeError("Diagnosis run is already active")
        self._background_tasks[run_id] = asyncio.create_task(
            self._background_deep(
                request,
                run_id,
                route,
                retrieval_query,
                incident_candidates,
                artifact_kinds,
                resume=False,
                budget=budget,
            )
        )
        self._background_tasks[run_id].add_done_callback(
            partial(self._discard_background_task, run_id)
        )
        return run_id

    async def resume_stream(self, run_id: str, request: DiagnosisRequest) -> str:
        budget = self._budget("deep")
        async with optional_timeout(budget.remaining_seconds):
            await self.start()
        # Bind the original, sanitized request before any model-dependent work.
        sanitized = (
            self._redact_request(request) if self.settings.redact_incident_inputs else request
        )
        record = await self.events.get(run_id)
        if record is None:
            raise KeyError(run_id)
        if record.status == "expired":
            raise KeyError(run_id)
        if record.graph_version != self.settings.agentic_rag.graph_version:
            raise ValueError("GRAPH_VERSION_MISMATCH")
        if self._input_hash(sanitized) != record.input_hash:
            raise ValueError("INPUT_HASH_MISMATCH")
        if record.status == "completed":
            return run_id
        if record.request_snapshot is None:
            raise ValueError("RESUME_INPUT_SNAPSHOT_UNAVAILABLE")
        request = DiagnosisSnapshot.model_validate(record.request_snapshot)
        request._original_input_hash = record.input_hash
        incident_candidates, artifact_kinds, incident_clues = self._incident_evidence(
            run_id, request.artifacts
        )
        active = self._background_tasks.get(run_id)
        if active is not None and not active.done():
            return run_id
        owner = f"resume-{uuid.uuid4().hex}"
        if not await self.events.acquire(run_id, owner):
            raise RuntimeError("Diagnosis run is already active")
        route = RouteDecision(depth="deep", reason_codes=["CHECKPOINT_RESUME"])
        self._background_tasks[run_id] = asyncio.create_task(
            self._background_deep(
                request,
                run_id,
                route,
                self._retrieval_query(request, incident_clues),
                incident_candidates,
                artifact_kinds,
                resume=True,
                budget=budget,
            )
        )
        self._background_tasks[run_id].add_done_callback(
            partial(self._discard_background_task, run_id)
        )
        return run_id

    def _discard_background_task(self, run_id: str, _task: asyncio.Task[None]) -> None:
        self._background_tasks.pop(run_id, None)

    async def _background_deep(
        self,
        request: DiagnosisRequest,
        run_id: str,
        route: RouteDecision,
        retrieval_query: str,
        incident_candidates: list[Candidate],
        artifact_kinds: list[str],
        *,
        resume: bool,
        budget: PlannerBudget | None = None,
    ) -> None:
        with capture_model_calls() as model_trace:
            try:
                await self._diagnose_deep(
                    request,
                    run_id,
                    route,
                    retrieval_query,
                    incident_candidates,
                    artifact_kinds,
                    model_trace,
                    resume=resume,
                    lease_acquired=True,
                    budget=budget,
                )
            except Exception:
                return

    async def get_stream_result(self, run_id: str) -> DiagnosisResult | None:
        payload = await self.events.result(run_id)
        return DiagnosisResult.model_validate(payload) if payload else None

    def _deep_initial_state(
        self,
        request: DiagnosisRequest,
        run_id: str,
        route: RouteDecision,
        retrieval_query: str,
        input_hash: str,
    ) -> DeepRAGState:
        return {
            "run_id": run_id,
            "graph_version": self.settings.agentic_rag.graph_version,
            "question": request.question,
            "retrieval_query": retrieval_query,
            "route": route.model_dump(mode="json"),
            "products": list(request.products),
            "product_versions": list(request.product_versions),
            "input_hash": input_hash,
            "model_overrides": {
                role: choice.model_dump(mode="json")
                for role, choice in request.model_overrides.items()
            },
        }

    @staticmethod
    def _deep_context(
        incident_candidates: list[Candidate],
        artifact_kinds: list[str],
        model_trace: list[ModelCallTrace],
    ) -> DeepGraphContext:
        return {
            "incident_candidates": [item.model_dump(mode="json") for item in incident_candidates],
            "artifact_kinds": artifact_kinds,
            "incident_clues": [
                clue for candidate in incident_candidates for clue in _extract_clues(candidate.text)
            ][:20],
            "model_trace": model_trace,
        }

    @staticmethod
    def _scope(request: DiagnosisRequest) -> RetrievalScope:
        return RetrievalScope(
            products=list(request.products),
            product_versions=list(request.product_versions),
        )

    def _retrieval_query(self, request: DiagnosisRequest, incident_clues: list[str]) -> str:
        extra = f"故障信号：{' '.join(incident_clues)}" if incident_clues else ""
        return bound_internal_query(
            request.question,
            extra=extra,
            guard=self.rewriter.guard,
            tokenizer=self.rewriter.tokenizer,
        )

    async def _prepare_request(
        self, request: DiagnosisRequest, *, remaining: float | None = None
    ) -> DiagnosisRequest:
        started = time.monotonic()
        sanitized = (
            self._redact_request(request) if self.settings.redact_incident_inputs else request
        )
        original_hash = self._input_hash(sanitized)
        if remaining is not None:
            remaining -= time.monotonic() - started
        try:
            async with optional_timeout(remaining):
                prepared = await self._classify_raw_input(sanitized)
        except TimeoutError:
            prepared = await self._classify_raw_input(sanitized, allow_llm=False)
        snapshot = DiagnosisSnapshot.model_validate(prepared.model_dump(mode="json"))
        snapshot._original_input_hash = original_hash
        return snapshot

    def _redact_request(self, request: DiagnosisRequest) -> DiagnosisRequest:
        return request.model_copy(
            update={
                "question": redact_question(request.question),
                "raw_input": redact_secrets(request.raw_input) if request.raw_input else None,
                "artifacts": IncidentArtifacts(
                    logs=[redact_secrets(item) for item in request.artifacts.logs],
                    yaml=[redact_secrets(item) for item in request.artifacts.yaml],
                    events=[redact_secrets(item) for item in request.artifacts.events],
                ),
            }
        )

    def _input_hash(self, request: DiagnosisRequest) -> str:
        if request._original_input_hash is not None:
            return request._original_input_hash
        artifacts: list[dict[str, object]] = []
        groups = (
            ("logs", request.artifacts.logs),
            ("yaml", request.artifacts.yaml),
            ("events", request.artifacts.events),
        )
        for kind, values in groups:
            for index, value in enumerate(values):
                content = redact_secrets(value) if self.settings.redact_incident_inputs else value
                artifacts.append(
                    {
                        "kind": kind,
                        "order": index,
                        "content_sha256": sha256_text(content),
                    }
                )
        raw_input = request.raw_input or ""
        manifest = {
            "version": REDACTION_POLICY_VERSION,
            "question": request.question,
            "raw_input_sha256": sha256_text(raw_input) if raw_input else "",
            "force_depth": request.force_depth,
            "products": request.products,
            "product_versions": request.product_versions,
            "model_overrides": {
                role: choice.model_dump(mode="json")
                for role, choice in sorted(request.model_overrides.items())
            },
            "artifacts": artifacts,
        }
        return sha256_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True))

    async def _classify_raw_input(
        self, request: DiagnosisRequest, *, allow_llm: bool = True
    ) -> DiagnosisRequest:
        if not request.raw_input:
            return request
        if allow_llm:
            classified = await self.incident_classifier.classify(request.raw_input)
        else:
            classified = self.incident_classifier.classify_heuristic(request.raw_input)
        if not any((classified.logs, classified.yaml, classified.events)):
            classified.logs = [request.raw_input]
        elif (
            classified.question
            and classified.question != request.question
            and not any(
                classified.question in block
                for block in [*classified.logs, *classified.yaml, *classified.events]
            )
        ):
            classified.logs = [*classified.logs, classified.question]
        return request.model_copy(
            update={
                # Preserve the explicit question; classified material belongs
                # in attachments, not in the bounded public question field.
                "artifacts": PreparedIncidentArtifacts(
                    logs=_merge_blocks(request.artifacts.logs, classified.logs),
                    yaml=_merge_blocks(request.artifacts.yaml, classified.yaml),
                    events=_merge_blocks(request.artifacts.events, classified.events),
                ),
            }
        )

    async def _graph_start_run(
        self,
        run_id: str,
        question: str,
        route: dict[str, Any],
        variants: list[QueryVariant],
        overrides: dict[str, Any],
    ) -> None:
        await self._start_run(
            run_id,
            question,
            RouteDecision.model_validate(route),
            variants,
            {
                cast(ModelRole, role): ModelOverride.model_validate(choice)
                for role, choice in overrides.items()
            },
        )

    def _budget(self, depth: str, *, started: float | None = None) -> PlannerBudget:
        settings = self.settings.planner
        if depth == "deep":
            budget = PlannerBudget(
                max_steps=settings.deep_max_steps,
                max_rewrite_calls=settings.deep_max_rewrite_calls,
                max_elapsed_ms=settings.deep_timeout_ms,
                max_retrieval_tokens=settings.deep_retrieval_tokens,
                max_agent_calls=settings.deep_agent_calls,
            )
        else:
            budget = PlannerBudget(
                max_steps=settings.fast_max_steps,
                max_rewrite_calls=settings.fast_max_rewrite_calls,
                max_elapsed_ms=settings.fast_timeout_ms,
                max_retrieval_tokens=settings.fast_retrieval_tokens,
            )
        if started is not None:
            budget.started = started
        return budget

    def _incident_evidence(
        self, run_id: str, artifacts: IncidentArtifacts
    ) -> tuple[list[Candidate], list[str], list[str]]:
        documents: list[DocumentInput] = []
        for index, value in enumerate(artifacts.logs):
            documents.append(
                DocumentInput(path=f"input/log-{index + 1}.log", kind="logs", content=value)
            )
        for index, value in enumerate(artifacts.yaml):
            documents.append(
                DocumentInput(
                    path=f"input/manifest-{index + 1}.yaml",
                    kind="kubernetes_yaml",
                    content=value,
                )
            )
        for index, value in enumerate(artifacts.events):
            documents.append(
                DocumentInput(path=f"input/events-{index + 1}.yaml", kind="events", content=value)
            )

        candidates: list[Candidate] = []
        clues: list[str] = []
        # Interleave attachment kinds so a full logs list cannot starve YAML
        # and events. Classified blocks are first within each kind.
        groups = [
            [document for document in documents if document.kind == kind]
            for kind in ("logs", "kubernetes_yaml", "events")
        ]
        documents = [item for row in zip_longest(*groups) for item in row if item is not None]
        for document in documents:
            content = (
                redact_secrets(document.content)
                if self.settings.redact_incident_inputs
                else document.content
            )
            safe_document = document.model_copy(update={"content": content})
            normalizer = self.normalizers.for_kind(safe_document.kind)
            try:
                sections = normalizer.normalize(
                    safe_document,
                    NormalizationContext(
                        product="other",
                        language="mixed",
                        product_version="incident",
                        document_path=safe_document.path,
                    ),
                )
            except ValueError as exc:
                raise IncidentArtifactError(
                    f"Invalid {safe_document.kind} attachment: {safe_document.path}"
                ) from exc
            for section in sections:
                section_id = stable_id(
                    "incident",
                    run_id,
                    safe_document.path,
                    section.anchor,
                    sha256_text(section.content),
                    length=32,
                )
                candidates.append(
                    Candidate(
                        id=stable_id("hit", section_id, length=24),
                        section_id=section_id,
                        text=section.content,
                        title=section.title,
                        file_source=safe_document.path,
                        language="mixed",
                        source_url=f"incident://{run_id}/{safe_document.path}",
                        source_anchor=section.anchor,
                        source_tier="incident",
                        product="incident",
                        product_version="current-input",
                        commit_sha="incident-input",
                        content_sha256=sha256_text(section.content),
                        retriever="incident",
                        query_variant_id="incident",
                        rank=len(candidates) + 1,
                        metadata=section.metadata,
                    )
                )
        artifact_kinds: list[str] = [str(document.kind) for document in documents]
        selected = select_incident_evidence(candidates)
        for candidate in selected:
            clues.extend(_extract_clues(candidate.text))
        return selected, artifact_kinds, list(dict.fromkeys(clues))[:20]

    async def _start_run(
        self,
        run_id: str,
        question: str,
        route: RouteDecision,
        variants: list[QueryVariant],
        model_overrides: dict[ModelRole, ModelOverride] | None = None,
    ) -> None:
        source_versions = await self.database.fetch_all(
            "SELECT id, content_sha256, commit_sha FROM source_versions ORDER BY id"
        )
        corpus_snapshot = sha256_text(
            json.dumps(
                [dict(row) for row in source_versions],
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        await self.database.execute(
            """
            INSERT INTO query_runs(
                id, query_text, query_language, route, status, config_json, started_at
            ) VALUES (
                :run_id, :question, :language, :route, 'running',
                CAST(:config AS jsonb), :started_at
            )
            ON CONFLICT(id) DO UPDATE SET
                query_text=excluded.query_text,
                query_language=excluded.query_language,
                route=excluded.route,
                status='running',
                config_json=excluded.config_json,
                error=NULL
            """,
            {
                "run_id": run_id,
                "question": question,
                "language": "zh-CN"
                if any("\u4e00" <= char <= "\u9fff" for char in question)
                else "en",
                "route": route.depth,
                "config": json.dumps(
                    {
                        "route_reasons": route.reason_codes,
                        "retrieval": self.settings.retrieval.model_dump(),
                        "planner": self.settings.planner.model_dump(),
                        "lightrag": {
                            "version": LIGHTRAG_VERSION,
                            "commit": LIGHTRAG_COMMIT,
                        },
                        "model_roles": self._model_role_catalog(),
                        "reranker_model": self.settings.reranker.model,
                        "corpus_snapshot_sha256": corpus_snapshot,
                        "query_variants": [variant.model_dump() for variant in variants],
                        "model_overrides": {
                            role: choice.model_dump()
                            for role, choice in (model_overrides or {}).items()
                        },
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "started_at": datetime.now(UTC),
            },
        )

    def _model_role_catalog(self) -> dict[str, object]:
        return self.settings.model_gateway.safe_catalog()

    async def _persist_model_trace(self, run_id: str, model_trace: list[ModelCallTrace]) -> None:
        row = await self.database.fetch_one(
            "SELECT config_json FROM query_runs WHERE id = :run_id", {"run_id": run_id}
        )
        if row is None:
            return
        raw_config = row["config_json"]
        config = dict(raw_config) if isinstance(raw_config, dict) else {}
        config["model_trace"] = [trace.model_dump(mode="json") for trace in model_trace]
        await self.database.execute(
            "UPDATE query_runs SET config_json = CAST(:config AS jsonb) WHERE id = :run_id",
            {"config": json.dumps(config, ensure_ascii=False, sort_keys=True), "run_id": run_id},
        )

    async def _persist_snapshot(self, run_id: str, result: dict[str, Any]) -> None:
        """Keep the complete API result with the durable run metadata for history reloads."""
        row = await self.database.fetch_one(
            "SELECT config_json FROM query_runs WHERE id = :run_id", {"run_id": run_id}
        )
        if row is None:
            return
        raw_config = row["config_json"]
        config = dict(raw_config) if isinstance(raw_config, dict) else {}
        config["result"] = result
        await self.database.execute(
            "UPDATE query_runs SET config_json = CAST(:config AS jsonb) WHERE id = :run_id",
            {"config": json.dumps(config, ensure_ascii=False, sort_keys=True), "run_id": run_id},
        )

    async def _persist_result(
        self,
        run_id: str,
        bundle: RetrievalBundle,
        answer: DiagnosticAnswer,
        graph: EvidenceGraph,
        elapsed_ms: int,
    ) -> None:
        async with self.database.transaction() as connection:
            for table in (
                "evidence_edges",
                "evidence_nodes",
                "citations",
                "claims",
                "retrieval_hits",
            ):
                await self.database.execute(
                    f"DELETE FROM {table} WHERE run_id=:run_id",
                    {"run_id": run_id},
                    connection=connection,
                )
            await self.database.execute_many(
                """
                INSERT INTO retrieval_hits(
                    run_id, section_id, retriever, query_variant, rank,
                    raw_score, fused_score, rerank_score, metadata_json
                ) VALUES (
                    :run_id, :section_id, :retriever, :query_variant, :rank,
                    :raw_score, :fused_score, :rerank_score, CAST(:metadata AS jsonb)
                )
                """,
                [
                    {
                        "run_id": run_id,
                        "section_id": candidate.section_id,
                        "retriever": candidate.retriever,
                        "query_variant": candidate.query_variant_id,
                        "rank": candidate.rank,
                        "raw_score": candidate.raw_score,
                        "fused_score": candidate.fused_score,
                        "rerank_score": candidate.rerank_score,
                        "metadata": json.dumps(
                            candidate.metadata,
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    }
                    for candidate in bundle.candidates
                ],
                connection=connection,
            )
            await self.database.execute_many(
                """
                INSERT INTO claims(
                    id, run_id, category, text, status, major, confidence, support_reason
                )
                VALUES (
                    :id, :run_id, :category, :text, :status, :major, :confidence, :support_reason
                )
                """,
                [
                    {
                        "id": claim.id,
                        "run_id": run_id,
                        "category": claim.category,
                        "text": claim.text,
                        "status": claim.status,
                        "major": claim.major,
                        "confidence": claim.confidence,
                        "support_reason": claim.support_reason,
                    }
                    for claim in answer.claims
                ],
                connection=connection,
            )
            await self.database.execute_many(
                """
                INSERT INTO citations(
                    id, run_id, claim_id, evidence_id, section_id, evidence_kind,
                    title, source_url, source_anchor, language, product_version,
                    commit_sha, license_id, quote, quote_start, quote_end,
                    content_sha256, verified, hash_verified, quote_located, support_status
                ) VALUES (
                    :id, :run_id, :claim_id, :evidence_id, :section_id, :evidence_kind,
                    :title, :source_url, :source_anchor, :language, :product_version,
                    :commit_sha, :license_id, :quote, :quote_start, :quote_end,
                    :content_sha256, :verified, :hash_verified, :quote_located, :support_status
                )
                """,
                [
                    {
                        "id": citation.id,
                        "run_id": run_id,
                        "claim_id": citation.claim_id,
                        "evidence_id": citation.evidence_id,
                        "section_id": citation.section_id,
                        "evidence_kind": citation.evidence_kind,
                        "title": citation.title,
                        "source_url": citation.source_url,
                        "source_anchor": citation.source_anchor,
                        "language": citation.language,
                        "product_version": citation.product_version,
                        "commit_sha": citation.commit_sha,
                        "license_id": citation.license_id,
                        "quote": citation.quote,
                        "quote_start": citation.quote_start,
                        "quote_end": citation.quote_end,
                        "content_sha256": citation.content_sha256,
                        "verified": citation.verified,
                        "hash_verified": citation.hash_verified,
                        "quote_located": citation.quote_located,
                        "support_status": citation.support_status,
                    }
                    for citation in answer.citations
                ],
                connection=connection,
            )
            await self.database.execute_many(
                """
                INSERT INTO evidence_nodes(id, run_id, node_type, label, data_json)
                VALUES (:id, :run_id, :node_type, :label, CAST(:data AS jsonb))
                """,
                [
                    {
                        "id": node.id,
                        "run_id": run_id,
                        "node_type": node.node_type,
                        "label": node.label,
                        "data": json.dumps(node.data, ensure_ascii=False, sort_keys=True),
                    }
                    for node in graph.nodes
                ],
                connection=connection,
            )
            await self.database.execute_many(
                """
                INSERT INTO evidence_edges(
                    id, run_id, source_node_id, target_node_id, edge_type, data_json
                ) VALUES (:id, :run_id, :source, :target, :edge_type, CAST(:data AS jsonb))
                """,
                [
                    {
                        "id": edge.id,
                        "run_id": run_id,
                        "source": edge.source,
                        "target": edge.target,
                        "edge_type": edge.edge_type,
                        "data": json.dumps(edge.data, ensure_ascii=False, sort_keys=True),
                    }
                    for edge in graph.edges
                ],
                connection=connection,
            )
            await self.database.execute(
                """
                UPDATE query_runs
                SET status='completed', finished_at=:finished_at, elapsed_ms=:elapsed_ms
                WHERE id=:run_id
                """,
                {
                    "run_id": run_id,
                    "finished_at": datetime.now(UTC),
                    "elapsed_ms": elapsed_ms,
                },
                connection=connection,
            )


def _unique_blocks(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value.strip()))


def _merge_blocks(original: list[str], classified: list[str]) -> list[str]:
    return _unique_blocks([*classified, *original])


def _extract_clues(text: str) -> list[str]:
    known = [
        "CrashLoopBackOff",
        "OOMKilled",
        "ReadinessProbe",
        "LivenessProbe",
        "ImagePullBackOff",
        "ErrImagePull",
        "FailedScheduling",
        "Evicted",
    ]
    result = [term for term in known if term.lower() in text.lower()]
    for line in text.splitlines():
        if any(token in line.lower() for token in ("error", "failed", "reason:", "panic", "fatal")):
            result.append(line.strip()[:240])
    return result
