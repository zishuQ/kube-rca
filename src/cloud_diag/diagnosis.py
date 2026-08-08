from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import DiagnosticAnswer, EvidenceGraph
from cloud_diag.compat import LIGHTRAG_COMMIT, LIGHTRAG_VERSION
from cloud_diag.config import AppSettings, ModelRole
from cloud_diag.db.connection import Database
from cloud_diag.ingest.normalizers import DocumentInput, NormalizationContext, NormalizerRegistry
from cloud_diag.ingest.redaction import redact_secrets
from cloud_diag.planner.actions import PlannerTrace
from cloud_diag.planner.budget import BudgetExceeded, PlannerBudget
from cloud_diag.planner.executor import BoundedPlanner
from cloud_diag.provenance.hashing import sha256_text, stable_id
from cloud_diag.providers.models import ModelCallTrace
from cloud_diag.providers.tracing import capture_model_calls
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle, RetrievalEvent
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.router import DepthRouter, RouteDecision


class IncidentArtifacts(BaseModel):
    logs: list[str] = Field(default_factory=list, max_length=10)
    yaml: list[str] = Field(default_factory=list, max_length=10)
    events: list[str] = Field(default_factory=list, max_length=10)


class ModelOverride(BaseModel):
    """One allowlisted provider/model choice for this diagnosis run."""

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)


class DiagnosisRequest(BaseModel):
    question: str = Field(min_length=2, max_length=20_000)
    artifacts: IncidentArtifacts = Field(default_factory=IncidentArtifacts)
    force_depth: Literal["fast", "deep"] | None = None
    subject_id: str | None = Field(default=None, max_length=200)
    products: list[Literal["kubernetes"]] = Field(
        default_factory=list, max_length=3
    )
    product_versions: list[str] = Field(default_factory=list, max_length=10)
    model_overrides: dict[ModelRole, ModelOverride] = Field(
        default_factory=dict, max_length=4
    )


class DiagnosisResult(BaseModel):
    run_id: str
    route: RouteDecision
    variants: list[QueryVariant]
    answer: DiagnosticAnswer
    evidence_graph: EvidenceGraph
    retrieved_section_ids: list[str]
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

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        with capture_model_calls() as model_trace:
            return await self._diagnose(request, model_trace)

    async def _diagnose(
        self, request: DiagnosisRequest, model_trace: list[ModelCallTrace]
    ) -> DiagnosisResult:
        started = time.monotonic()
        run_id = stable_id(
            "run", datetime.now(UTC).isoformat(), request.question, length=24
        )
        incident_candidates, artifact_kinds, incident_clues = self._incident_evidence(
            run_id, request.artifacts
        )
        route = self.router.decide(request.question, artifact_kinds)
        if request.force_depth:
            route = RouteDecision(depth=request.force_depth, reason_codes=["USER_OVERRIDE"])
        budget = self._budget(route.depth)
        budget.consume_rewrite()
        retrieval_query = request.question
        if incident_clues:
            retrieval_query = f"{request.question}\n故障信号：{' '.join(incident_clues)}"
        if request.products or request.product_versions:
            retrieval_query += (
                f"\n目标产品：{' '.join(request.products)} "
                f"目标版本：{' '.join(request.product_versions)}"
            )
        try:
            async with asyncio.timeout(budget.remaining_seconds):
                variants = await self.rewriter.rewrite(
                    retrieval_query, self.settings.planner.max_variants_per_rewrite
                )
        except TimeoutError:
            variants = self.rewriter.fallback(
                retrieval_query, self.settings.planner.max_variants_per_rewrite
            )
        self._start_run(
            run_id,
            request.question,
            route,
            variants,
            request.model_overrides,
        )
        planner_trace: PlannerTrace | None = None
        try:
            if route.depth == "deep":
                bundle, planner_trace = await self.planner.run(
                    retrieval_query,
                    variants,
                    self.retrieval,
                    budget,
                    self.rewriter,
                )
            else:
                try:
                    async with asyncio.timeout(budget.remaining_seconds):
                        bundle = await self.retrieval.fast_search(retrieval_query, variants)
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
            if request.products or request.product_versions:
                before = len(bundle.candidates)
                bundle.candidates = [
                    candidate
                    for candidate in bundle.candidates
                    if (not request.products or candidate.product in request.products)
                    and (
                        not request.product_versions
                        or candidate.product_version in request.product_versions
                    )
                ]
                bundle.trace.append(
                    RetrievalEvent(
                        action="FILTER_SOURCE_SCOPE",
                        query="configured product/version scope",
                        variant_id="scope",
                        result_count=len(bundle.candidates),
                        elapsed_ms=0,
                        reason_code=(
                            "SCOPE_FILTERED"
                            if len(bundle.candidates) < before
                            else "SCOPE_OK"
                        ),
                    )
                )
            candidates = incident_candidates + bundle.candidates
            answer = await self.composer.compose(
                run_id,
                request.question,
                candidates,
                degraded=bundle.degraded,
            )
            graph = self.graph_builder.build(
                run_id,
                request.question,
                answer,
                candidates,
                bundle.entities,
                planner_trace,
            )
            elapsed_ms = int((time.monotonic() - started) * 1000)
            self._persist_result(run_id, bundle, answer, graph, elapsed_ms)
            self._persist_model_trace(run_id, model_trace)
            return DiagnosisResult(
                run_id=run_id,
                route=route,
                variants=variants,
                answer=answer,
                evidence_graph=graph,
                retrieved_section_ids=[candidate.section_id for candidate in bundle.candidates],
                retrieval_trace=bundle.trace,
                planner_trace=planner_trace,
                model_trace=model_trace,
                elapsed_ms=elapsed_ms,
            )
        except Exception as exc:
            self._persist_model_trace(run_id, model_trace)
            self.database.execute(
                "UPDATE query_runs SET status='failed', finished_at=?, error=? WHERE id=?",
                (datetime.now(UTC).isoformat(), type(exc).__name__, run_id),
            )
            raise

    def _budget(self, depth: str) -> PlannerBudget:
        settings = self.settings.planner
        if depth == "deep":
            return PlannerBudget(
                max_steps=settings.deep_max_steps,
                max_rewrite_calls=settings.deep_max_rewrite_calls,
                max_elapsed_ms=settings.deep_timeout_ms,
                max_retrieval_tokens=settings.deep_retrieval_tokens,
                max_agent_calls=settings.deep_agent_calls,
            )
        return PlannerBudget(
            max_steps=settings.fast_max_steps,
            max_rewrite_calls=settings.fast_max_rewrite_calls,
            max_elapsed_ms=settings.fast_timeout_ms,
            max_retrieval_tokens=settings.fast_retrieval_tokens,
        )

    def _incident_evidence(
        self, run_id: str, artifacts: IncidentArtifacts
    ) -> tuple[list[Candidate], list[str], list[str]]:
        documents: list[DocumentInput] = []
        for index, value in enumerate(artifacts.logs):
            documents.append(
                DocumentInput(
                    path=f"input/log-{index + 1}.log", kind="logs", content=value
                )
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
        for document in documents:
            content = (
                redact_secrets(document.content)
                if self.settings.redact_incident_inputs
                else document.content
            )
            safe_document = document.model_copy(update={"content": content})
            normalizer = self.normalizers.for_kind(safe_document.kind)
            sections = normalizer.normalize(
                safe_document,
                NormalizationContext(
                    product="other",
                    language="mixed",
                    product_version="incident",
                    document_path=safe_document.path,
                ),
            )
            for section in sections[:20]:
                section_id = stable_id(
                    "incident", run_id, safe_document.path, section.anchor, length=32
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
                clues.extend(_extract_clues(section.content))
        artifact_kinds: list[str] = [str(document.kind) for document in documents]
        return candidates[:20], artifact_kinds, list(dict.fromkeys(clues))[:20]

    def _start_run(
        self,
        run_id: str,
        question: str,
        route: RouteDecision,
        variants: list[QueryVariant],
        model_overrides: dict[ModelRole, ModelOverride] | None = None,
    ) -> None:
        source_versions = self.database.fetch_all(
            "SELECT id, content_sha256, commit_sha FROM source_versions ORDER BY id"
        )
        corpus_snapshot = sha256_text(
            json.dumps(
                [dict(row) for row in source_versions],
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        self.database.execute(
            """
            INSERT INTO query_runs(
                id, query_text, query_language, route, status, config_json, started_at
            ) VALUES (?, ?, ?, ?, 'running', ?, ?)
            """,
            (
                run_id,
                question,
                "zh-CN" if any("\u4e00" <= char <= "\u9fff" for char in question) else "en",
                route.depth,
                json.dumps(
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
                    sort_keys=True,
                ),
                datetime.now(UTC).isoformat(),
            ),
        )

    def _model_role_catalog(self) -> dict[str, object]:
        if self.settings.model_gateway.enabled:
            return self.settings.model_gateway.safe_catalog()
        if self.settings.llm.enabled:
            return {
                "answer": [{"provider": "legacy", "model": self.settings.llm.model}],
                "rewrite": [{"provider": "legacy", "model": self.settings.llm.model}],
            }
        return {}

    def _persist_model_trace(
        self, run_id: str, model_trace: list[ModelCallTrace]
    ) -> None:
        row = self.database.fetch_one(
            "SELECT config_json FROM query_runs WHERE id = ?", (run_id,)
        )
        if row is None:
            return
        try:
            config = json.loads(str(row["config_json"]))
        except (TypeError, json.JSONDecodeError):
            config = {}
        if not isinstance(config, dict):
            config = {}
        config["model_trace"] = [trace.model_dump(mode="json") for trace in model_trace]
        self.database.execute(
            "UPDATE query_runs SET config_json = ? WHERE id = ?",
            (json.dumps(config, ensure_ascii=False, sort_keys=True), run_id),
        )

    def _persist_result(
        self,
        run_id: str,
        bundle: RetrievalBundle,
        answer: DiagnosticAnswer,
        graph: EvidenceGraph,
        elapsed_ms: int,
    ) -> None:
        with self.database.transaction() as connection:
            for candidate in bundle.candidates:
                connection.execute(
                    """
                    INSERT INTO retrieval_hits(
                        run_id, section_id, retriever, query_variant, rank,
                        raw_score, fused_score, rerank_score, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        candidate.section_id,
                        candidate.retriever,
                        candidate.query_variant_id,
                        candidate.rank,
                        candidate.raw_score,
                        candidate.fused_score,
                        candidate.rerank_score,
                        json.dumps(candidate.metadata, ensure_ascii=False, sort_keys=True),
                    ),
                )
            for claim in answer.claims:
                connection.execute(
                    "INSERT INTO claims(id, run_id, category, text, status, major, confidence) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        claim.id,
                        run_id,
                        claim.category,
                        claim.text,
                        claim.status,
                        int(claim.major),
                        claim.confidence,
                    ),
                )
            for citation in answer.citations:
                connection.execute(
                    """
                    INSERT INTO citations(
                        id, run_id, claim_id, evidence_id, section_id, evidence_kind,
                        title, source_url, source_anchor, language, product_version,
                        commit_sha, license_id, quote, quote_start, quote_end,
                        content_sha256, verified
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        citation.id,
                        run_id,
                        citation.claim_id,
                        citation.evidence_id,
                        citation.section_id,
                        citation.evidence_kind,
                        citation.title,
                        citation.source_url,
                        citation.source_anchor,
                        citation.language,
                        citation.product_version,
                        citation.commit_sha,
                        citation.license_id,
                        citation.quote,
                        citation.quote_start,
                        citation.quote_end,
                        citation.content_sha256,
                        int(citation.verified),
                    ),
                )
            for node in graph.nodes:
                connection.execute(
                    "INSERT INTO evidence_nodes(id, run_id, node_type, label, data_json) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        node.id,
                        run_id,
                        node.node_type,
                        node.label,
                        json.dumps(node.data, ensure_ascii=False),
                    ),
                )
            for edge in graph.edges:
                connection.execute(
                    """
                    INSERT INTO evidence_edges(
                        id, run_id, source_node_id, target_node_id, edge_type, data_json
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        edge.id,
                        run_id,
                        edge.source,
                        edge.target,
                        edge.edge_type,
                        json.dumps(edge.data, ensure_ascii=False),
                    ),
                )
            connection.execute(
                "UPDATE query_runs SET status='completed', finished_at=?, elapsed_ms=? WHERE id=?",
                (datetime.now(UTC).isoformat(), elapsed_ms, run_id),
            )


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
