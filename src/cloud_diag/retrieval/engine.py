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
from cloud_diag.retrieval.entity_index import EntityIndex
from cloud_diag.retrieval.lightrag import LightRAGRetriever
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle, RetrievalEvent
from cloud_diag.retrieval.rrf import reciprocal_rank_fusion


class RetrievalEngine:
    def __init__(
        self,
        bm25: BM25Retriever,
        lightrag: LightRAGRetriever,
        reranker: RerankerClient,
        registry: SourceRegistry,
        settings: RetrievalSettings,
        entity_index: EntityIndex | None = None,
    ) -> None:
        self.bm25 = bm25
        self.lightrag = lightrag
        self.reranker = reranker
        self.registry = registry
        self.settings = settings
        self.entity_index = entity_index

    async def fast_search(self, query: str, variants: Sequence[QueryVariant]) -> RetrievalBundle:
        tasks: list[asyncio.Task[RetrievalBundle]] = []
        for variant in variants:
            tasks.append(asyncio.create_task(self.search_bm25(variant)))
            tasks.append(asyncio.create_task(self.search_lightrag(variant, "mix")))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        bundles: list[RetrievalBundle] = []
        degraded = False
        for result in results:
            if isinstance(result, BaseException):
                degraded = True
                continue
            bundles.append(result)
        return await self.finalize(query, bundles, degraded=degraded)

    async def search_bm25(self, variant: QueryVariant) -> RetrievalBundle:
        started = time.monotonic()
        candidates = await asyncio.to_thread(
            self.bm25.search, variant, self.settings.bm25_limit
        )
        return self._with_entity_context(RetrievalBundle(
            candidates=candidates,
            trace=[
                RetrievalEvent(
                    action="SEARCH_BM25",
                    query=variant.query,
                    variant_id=variant.id,
                    result_count=len(candidates),
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                )
            ],
        ))

    async def search_lightrag(
        self,
        variant: QueryVariant,
        mode: Literal["local", "global", "hybrid", "naive", "mix"],
    ) -> RetrievalBundle:
        started = time.monotonic()
        result = await self.lightrag.search(variant, mode, self.settings.bm25_limit)
        result.trace.append(
            RetrievalEvent(
                action=f"SEARCH_LIGHTRAG_{mode.upper()}",
                query=variant.query,
                variant_id=variant.id,
                result_count=len(result.candidates),
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        )
        return self._with_entity_context(result)

    def _with_entity_context(self, bundle: RetrievalBundle) -> RetrievalBundle:
        if self.entity_index is None or not bundle.candidates:
            return bundle
        graph = self.entity_index.section_graph(
            [candidate.section_id for candidate in bundle.candidates]
        )
        entities = _merge_dict_items(bundle.entities, graph["entities"], "entity_id")
        relationships = _merge_dict_items(
            bundle.relationships,
            graph["relationships"],
            "id",
        )
        return bundle.model_copy(update={"entities": entities, "relationships": relationships})

    async def entity_related_candidates(
        self, candidates: Sequence[Candidate], limit: int = 12
    ) -> RetrievalBundle:
        if self.entity_index is None:
            return RetrievalBundle(candidates=[])
        started = time.monotonic()
        seed_ids = [candidate.section_id for candidate in candidates[:8]]
        matches = self.entity_index.related_sections(seed_ids, limit=limit)
        result: list[Candidate] = []
        seen: set[str] = set(seed_ids)
        for match in matches:
            section_id = str(match["section_id"])
            if section_id in seen:
                continue
            section = self.registry.get_section(section_id)
            if section is None or section.product != "kubernetes":
                continue
            seen.add(section_id)
            result.append(
                Candidate(
                    id=stable_id("hit", "entity_graph", section_id, length=24),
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
                    retriever="entity_graph",
                    query_variant_id="entity_graph",
                    rank=len(result) + 1,
                    metadata={
                        "matched_entity": match.get("matched_entity"),
                        "entity_type": match.get("entity_type"),
                        "entity_graph_frequency": match.get("frequency"),
                    },
                )
            )
            if len(result) >= limit:
                break
        return self._with_entity_context(
            RetrievalBundle(
                candidates=result,
                trace=[
                    RetrievalEvent(
                        action="FOLLOW_ENTITY_RELATIONS",
                        query="entity graph neighbors",
                        variant_id="entity_graph",
                        result_count=len(result),
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        reason_code="HIGH_SIGNAL_ENTITY_NEIGHBORS",
                    )
                ],
            )
        )

    async def aligned_candidates(self, candidates: Sequence[Candidate]) -> RetrievalBundle:
        result: list[Candidate] = []
        seen: set[str] = set()
        for original in candidates[:5]:
            for rank, section in enumerate(self.registry.get_aligned(original.section_id), start=1):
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
        self, query: str, bundles: Sequence[RetrievalBundle], *, degraded: bool = False
    ) -> RetrievalBundle:
        # Keep the active corpus boundary at fusion as a final guard for stale
        # LightRAG vectors or legacy callers that return an archived product.
        all_candidates = [
            candidate
            for bundle in bundles
            for candidate in bundle.candidates
            if candidate.product == "kubernetes"
        ]
        aligned = await self.aligned_candidates(all_candidates)
        all_candidates.extend(aligned.candidates)
        fused = reciprocal_rank_fusion(
            all_candidates,
            k=self.settings.rrf_k,
            weights={
                "bm25": self.settings.bm25_weight,
                "lightrag_mix": self.settings.lightrag_weight,
                "lightrag_local": self.settings.lightrag_weight,
                "lightrag_naive": self.settings.lightrag_weight,
                "alignment": self.settings.alignment_weight,
                "entity_graph": self.settings.entity_graph_weight,
            },
            limit=self.settings.fused_limit,
        )
        try:
            final = await self.reranker.rerank(query, fused)
        except Exception:
            final = fused[: self.settings.evidence_limit]
            degraded = True
        final = final[: self.settings.evidence_limit]
        return RetrievalBundle(
            candidates=final,
            trace=[event for bundle in bundles for event in bundle.trace],
            entities=[entity for bundle in bundles for entity in bundle.entities],
            relationships=[relation for bundle in bundles for relation in bundle.relationships],
            degraded=degraded or any(bundle.degraded for bundle in bundles),
        )


def _merge_dict_items(
    original: Sequence[dict[str, object]],
    additions: Sequence[dict[str, object]],
    key: str,
) -> list[dict[str, object]]:
    merged: dict[str, dict[str, object]] = {}
    for item in [*original, *additions]:
        marker = str(item.get(key) or item.get("entity_name") or repr(sorted(item.items())))
        if marker not in merged:
            merged[marker] = dict(item)
        else:
            existing = merged[marker]
            for item_key, value in item.items():
                if item_key == "section_ids" and isinstance(value, list):
                    current = existing.setdefault(item_key, [])
                    if isinstance(current, list):
                        current.extend(value)
                        existing[item_key] = list(dict.fromkeys(current))
                elif item_key not in existing or existing[item_key] in (None, ""):
                    existing[item_key] = value
    return list(merged.values())
