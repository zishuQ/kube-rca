from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from typing import Literal

from cloud_diag.clients.reranker import RerankerClient
from cloud_diag.config import RetrievalSettings
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.bm25 import BM25Retriever
from cloud_diag.retrieval.hyde import HyDEGenerator
from cloud_diag.retrieval.lightrag import LightRAGRetriever
from cloud_diag.retrieval.models import (
    Candidate,
    DiagnosticIntent,
    EvidenceCoverage,
    QueryVariant,
    RetrievalBundle,
    RetrievalEvent,
)
from cloud_diag.retrieval.rrf import reciprocal_rank_fusion
from cloud_diag.retrieval.scope import RetrievalScope, filter_candidates, scope_event


class RetrievalEngine:
    def __init__(
        self,
        bm25: BM25Retriever,
        lightrag: LightRAGRetriever,
        reranker: RerankerClient,
        registry: SourceRegistry,
        settings: RetrievalSettings,
        hyde: HyDEGenerator | None = None,
    ) -> None:
        self.bm25 = bm25
        self.lightrag = lightrag
        self.reranker = reranker
        self.registry = registry
        self.settings = settings
        self.hyde = hyde

    async def fast_search(
        self,
        query: str,
        variants: Sequence[QueryVariant],
        scope: RetrievalScope | None = None,
    ) -> RetrievalBundle:
        tasks: list[asyncio.Task[RetrievalBundle]] = []
        for variant in variants:
            tasks.append(asyncio.create_task(self.search_bm25(variant, scope=scope)))
            tasks.append(asyncio.create_task(self.search_lightrag(variant, "mix", scope=scope)))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        bundles: list[RetrievalBundle] = []
        degraded = False
        for result in results:
            if isinstance(result, BaseException):
                degraded = True
                continue
            bundles.append(result)
        return await self.finalize(
            query,
            bundles,
            degraded=degraded,
            limit=self.settings.fast_evidence_limit,
            required_intents=[variant.intent for variant in variants],
            required_retrievers=["bm25", "lightrag"],
            scope=scope,
        )

    async def search_bm25(
        self, variant: QueryVariant, scope: RetrievalScope | None = None
    ) -> RetrievalBundle:
        started = time.monotonic()
        candidates = await self.bm25.search(variant, self.settings.bm25_limit, scope=scope)
        return RetrievalBundle(
            candidates=candidates,
            trace=[
                RetrievalEvent(
                    action="SEARCH_BM25",
                    query=variant.lexical_query or variant.query,
                    variant_id=variant.id,
                    result_count=len(candidates),
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                    reason_code="LEXICAL_MATCH",
                    explanation="按查询词匹配官方文档，优先确认明确术语、错误码和配置字段。",
                )
            ],
        )

    async def search_lightrag(
        self,
        variant: QueryVariant,
        mode: Literal["local", "global", "hybrid", "naive", "mix"],
        scope: RetrievalScope | None = None,
    ) -> RetrievalBundle:
        started = time.monotonic()
        result = await self.lightrag.search(variant, mode, self.settings.bm25_limit, scope=scope)
        result.trace.append(
            RetrievalEvent(
                action=f"SEARCH_LIGHTRAG_{mode.upper()}",
                query=variant.semantic_query or variant.query,
                variant_id=variant.id,
                result_count=len(result.candidates),
                elapsed_ms=int((time.monotonic() - started) * 1000),
                reason_code="NATIVE_GRAPH_VECTOR",
                explanation="用 chunk 向量、实体和关系扩展到相关故障机制与处理文档。",
            )
        )
        return result

    async def search_lightrag_hyde(
        self, variant: QueryVariant, scope: RetrievalScope | None = None
    ) -> RetrievalBundle:
        """One optional, vector-only expansion that never exposes its text."""
        started = time.monotonic()
        hypothesis = await self.hyde.generate(variant) if self.hyde is not None else None
        if not hypothesis:
            return RetrievalBundle(
                candidates=[],
                trace=[
                    RetrievalEvent(
                        action="SEARCH_LIGHTRAG_HYDE",
                        query="",
                        variant_id=variant.id,
                        result_count=0,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        status="skipped",
                        reason_code="HYDE_UNAVAILABLE",
                        explanation="假设机制扩展未生成，已继续使用原始查询检索。",
                    )
                ],
            )
        result = await self.lightrag.search_hyde(
            variant, hypothesis, "mix", self.settings.bm25_limit, scope=scope
        )
        result.trace.append(
            RetrievalEvent(
                action="SEARCH_LIGHTRAG_HYDE",
                query="",
                variant_id=variant.id,
                result_count=len(result.candidates),
                elapsed_ms=int((time.monotonic() - started) * 1000),
                reason_code="HYPOTHETICAL_MECHANISM_EXPANSION",
                explanation="已用假设机制扩展语义检索；该文本未作为证据、引用或知识图谱内容。",
            )
        )
        return result

    async def aligned_candidates(self, candidates: Sequence[Candidate]) -> RetrievalBundle:
        result: list[Candidate] = []
        seen: set[str] = set()
        for original in candidates[:5]:
            for rank, section in enumerate(
                await self.registry.get_aligned(original.section_id), start=1
            ):
                if section.id in seen:
                    continue
                seen.add(section.id)
                result.append(
                    Candidate(
                        id=stable_id("hit", "alignment", original.id, section.id, length=24),
                        section_id=section.id,
                        text=section.content,
                        title=section.title,
                        file_source=section.file_source,
                        language=section.language,
                        source_url=section.canonical_url,
                        source_anchor=section.anchor,
                        source_tier=section.source_tier,  # type: ignore[arg-type]
                        product=section.product,
                        product_version=section.product_version,
                        commit_sha=section.commit_sha,
                        content_sha256=section.content_sha256,
                        retriever="alignment",
                        query_variant_id=original.query_variant_id,
                        rank=rank,
                        metadata={"aligned_from": original.section_id},
                    )
                )
        return RetrievalBundle(candidates=result)

    async def finalize(
        self,
        query: str,
        bundles: Sequence[RetrievalBundle],
        *,
        degraded: bool = False,
        limit: int | None = None,
        required_intents: Sequence[DiagnosticIntent] | None = None,
        required_retrievers: Sequence[str] | None = None,
        scope: RetrievalScope | None = None,
    ) -> RetrievalBundle:
        final_limit = limit or self.settings.fast_evidence_limit
        # Keep the active corpus boundary at fusion as a final guard for stale
        # LightRAG vectors or legacy callers that return an archived product.
        all_candidates = [
            candidate
            for bundle in bundles
            for candidate in bundle.candidates
            if candidate.product == "kubernetes"
        ]
        before_scope = len(all_candidates)
        all_candidates = filter_candidates(all_candidates, scope)
        aligned = await self.aligned_candidates(all_candidates)
        all_candidates.extend(aligned.candidates)
        fused = reciprocal_rank_fusion(
            all_candidates,
            k=self.settings.rrf_k,
            weights={
                "bm25": self.settings.bm25_weight,
                "lightrag_mix": self.settings.lightrag_weight,
                "lightrag_local": self.settings.lightrag_weight,
                "lightrag_global": self.settings.lightrag_weight,
                "lightrag_hybrid": self.settings.lightrag_weight,
                "lightrag_naive": self.settings.lightrag_weight,
                "lightrag_hyde": self.settings.hyde_weight,
                "alignment": self.settings.alignment_weight,
            },
            limit=self.settings.fused_limit,
        )
        rerank_input = _unique_candidates(fused)
        rerank_status = "fallback"
        try:
            if hasattr(self.reranker, "rerank_with_status"):
                final, rerank_status = await self.reranker.rerank_with_status(query, rerank_input)
            else:
                final = await self.reranker.rerank(query, rerank_input)
                rerank_status = "ok"
        except Exception:
            final = rerank_input[: self.settings.fused_limit]
            degraded = True
        if rerank_status == "fallback":
            degraded = True
        final, coverage = _select_intent_coverage(
            final,
            required_intents or _required_intents(all_candidates),
            final_limit,
            required_retrievers or ["bm25", "lightrag"],
        )
        before_diversity = len(final)
        final = _diversify_candidates(final, final_limit)
        required = required_intents or _required_intents(all_candidates)
        _, coverage = _select_intent_coverage(
            final,
            required,
            final_limit,
            required_retrievers or ["bm25", "lightrag"],
        )
        trace = [event for bundle in bundles for event in bundle.trace]
        if scope is not None and scope.active:
            trace.append(scope_event(before_scope, len(all_candidates), scope))
        trace.append(
            RetrievalEvent(
                action="RERANKER",
                query="final evidence set",
                variant_id="fusion",
                result_count=len(final),
                elapsed_ms=0,
                status="ok" if rerank_status == "ok" else "skipped",
                reason_code="RERANK_OK" if rerank_status == "ok" else "RERANK_RRF_FALLBACK",
                explanation=(
                    "Ollama reranker reordered fused evidence."
                    if rerank_status == "ok"
                    else "Reranker unavailable; retained rank-only RRF ordering."
                ),
            )
        )
        trace.append(
            RetrievalEvent(
                action="EVIDENCE_COVERAGE",
                query="final evidence set",
                variant_id="fusion",
                result_count=len(coverage.covered_intents) + len(coverage.covered_retrievers),
                elapsed_ms=0,
                status="ok" if coverage.complete else "skipped",
                reason_code="INTENTS_COMPLETE" if coverage.complete else "INTENTS_MISSING",
                explanation=(
                    "All required diagnostic intents have evidence."
                    if coverage.complete
                    else (
                        f"Missing intents: {', '.join(coverage.missing_intents)}; "
                        f"retrievers: {', '.join(coverage.missing_retrievers)}."
                    )
                ),
            )
        )
        trace.append(
            RetrievalEvent(
                action="DIVERSITY_FILTER",
                query="final evidence set",
                variant_id="fusion",
                result_count=len(final),
                elapsed_ms=0,
                reason_code=(
                    "DIVERSITY_PRESERVED"
                    if len(final) == before_diversity
                    else "DUPLICATES_REMOVED"
                ),
                explanation="去除重复 section 和近乎相同内容，并优先保留不同来源与语言的证据。",
            )
        )
        return RetrievalBundle(
            candidates=final,
            trace=trace,
            entities=[entity for bundle in bundles for entity in bundle.entities],
            relationships=[relation for bundle in bundles for relation in bundle.relationships],
            evidence_coverage=coverage,
            degraded=degraded or any(bundle.degraded for bundle in bundles),
        )


def _required_intents(candidates: Sequence[Candidate]) -> list[DiagnosticIntent]:
    ordered: list[DiagnosticIntent] = []
    for candidate in candidates:
        for raw in candidate.metadata.get(
            "intent_hits", candidate.metadata.get("intents", [])
        ):
            if raw in {"CAUSE", "DIAGNOSE", "REMEDIATE", "VERIFY"} and raw not in ordered:
                ordered.append(raw)
    return ordered


def _select_intent_coverage(
    candidates: Sequence[Candidate],
    required: Sequence[DiagnosticIntent],
    limit: int,
    required_retrievers: Sequence[str],
) -> tuple[list[Candidate], EvidenceCoverage]:
    required_order = list(dict.fromkeys(required))
    retriever_order = list(dict.fromkeys(required_retrievers))
    selected: list[Candidate] = []
    selected_ids: set[str] = set()
    covered: set[DiagnosticIntent] = set()
    covered_retrievers: set[str] = set()
    # Direct evidence wins ties over a HyDE-only hit; reranker order is otherwise preserved.
    ordered = sorted(
        enumerate(candidates),
        key=lambda item: (not bool(item[1].metadata.get("direct_retrieval", True)), item[0]),
    )
    for _index, candidate in ordered:
        intents = {
            raw
            for raw in candidate.metadata.get(
                "intent_hits", candidate.metadata.get("intents", [])
            )
            if raw in {"CAUSE", "DIAGNOSE", "REMEDIATE", "VERIFY"}
        }
        retrievers = _candidate_retriever_families(candidate)
        if (intents - covered or retrievers - covered_retrievers) and len(selected) < limit:
            selected.append(candidate)
            selected_ids.add(candidate.id)
            covered.update(intents)
            covered_retrievers.update(retrievers)
    for _index, candidate in ordered:
        if len(selected) >= limit:
            break
        if candidate.id not in selected_ids:
            selected.append(candidate)
            selected_ids.add(candidate.id)
    covered_ordered = [intent for intent in required_order if intent in covered]
    missing = [intent for intent in required_order if intent not in covered]
    covered_retriever_ordered = [
        family for family in retriever_order if family in covered_retrievers
    ]
    missing_retrievers = [
        family for family in retriever_order if family not in covered_retrievers
    ]
    return selected, EvidenceCoverage(
        required_intents=required_order,
        covered_intents=covered_ordered,
        missing_intents=missing,
        required_retrievers=retriever_order,
        covered_retrievers=covered_retriever_ordered,
        missing_retrievers=missing_retrievers,
        complete=not missing and not missing_retrievers,
    )


def _candidate_retriever_families(candidate: Candidate) -> set[str]:
    # RRF provenance may list several streams for one section. It is useful
    # for auditing, but does not make the section two different evidence
    # items. Coverage therefore uses the actual representative retriever.
    name = candidate.retriever
    family = (
        "bm25"
        if name == "bm25"
        else "hyde"
        if name == "lightrag_hyde"
        else "lightrag"
        if name.startswith("lightrag")
        else name
    )
    return {family}


def _unique_candidates(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Collapse repeated hits before reranking so one section cannot fill the answer."""

    result: list[Candidate] = []
    seen_sections: set[str] = set()
    seen_content: set[str] = set()
    for candidate in candidates:
        section_key = candidate.section_id or f"{candidate.source_url}#{candidate.source_anchor}"
        content_key = " ".join(candidate.text.casefold().split())[:1200]
        if section_key in seen_sections or content_key in seen_content:
            continue
        seen_sections.add(section_key)
        seen_content.add(content_key)
        result.append(candidate)
    return result


def _diversify_candidates(candidates: Sequence[Candidate], limit: int) -> list[Candidate]:
    """Prefer distinct sources/languages while retaining the strongest evidence."""

    unique = _unique_candidates(candidates)
    if len(unique) <= limit:
        return unique

    selected: list[Candidate] = []
    selected_ids: set[str] = set()
    source_counts: dict[str, int] = {}
    languages: set[str] = set()

    # First pass gives each source and language a chance before filling by score.
    for prefer_new_language in (True, False):
        for candidate in unique:
            source = candidate.source_url.split("#", 1)[0]
            if candidate.id in selected_ids or source_counts.get(source, 0) >= 3:
                continue
            if prefer_new_language and candidate.language in languages:
                continue
            selected.append(candidate)
            selected_ids.add(candidate.id)
            source_counts[source] = source_counts.get(source, 0) + 1
            languages.add(candidate.language)
            if len(selected) >= limit:
                return selected

    for candidate in unique:
        source = candidate.source_url.split("#", 1)[0]
        if candidate.id in selected_ids or source_counts.get(source, 0) >= 3:
            continue
        selected.append(candidate)
        selected_ids.add(candidate.id)
        source_counts[source] = source_counts.get(source, 0) + 1
        languages.add(candidate.language)
        if len(selected) >= limit:
            break
    return selected
