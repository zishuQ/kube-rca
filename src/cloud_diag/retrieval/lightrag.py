from __future__ import annotations

from pathlib import PurePath
from typing import Literal

from cloud_native_kg_rules import deterministic_keywords

from cloud_diag.clients.lightrag import LightRAGClient
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle
from cloud_diag.retrieval.scope import RetrievalScope, filter_candidates, scope_event


class LightRAGRetriever:
    def __init__(
        self,
        client: LightRAGClient,
        registry: SourceRegistry,
        *,
        default_mode: Literal["local", "global", "hybrid", "naive", "mix"] = "mix",
    ) -> None:
        self.client = client
        self.registry = registry
        self.default_mode = default_mode

    def effective_mode(
        self,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] | None,
    ) -> Literal["local", "global", "hybrid", "naive", "mix"]:
        return mode or self.default_mode

    async def search(
        self,
        variant: QueryVariant,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] | None = None,
        limit: int = 30,
        scope: RetrievalScope | None = None,
    ) -> RetrievalBundle:
        return await self._search(
            variant,
            variant.semantic_query or variant.query,
            mode,
            limit,
            retriever=None,
            scope=scope,
        )

    async def search_hyde(
        self,
        variant: QueryVariant,
        hypothesis: str,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] = "mix",
        limit: int = 30,
        scope: RetrievalScope | None = None,
    ) -> RetrievalBundle:
        """Search with a HyDE vector query while retaining original query keywords."""
        return await self._search(
            variant, hypothesis, mode, limit, retriever="lightrag_hyde", scope=scope
        )

    async def _search(
        self,
        variant: QueryVariant,
        query: str,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] | None,
        limit: int,
        *,
        retriever: str | None,
        scope: RetrievalScope | None = None,
    ) -> RetrievalBundle:
        effective_mode = self.effective_mode(mode)
        fallback_keywords = deterministic_keywords(variant.semantic_query or variant.query)
        request_limit = scope.expanded_limit(limit) if scope and scope.active else limit
        response = await self.client.query_data(
            query,
            effective_mode,
            top_k=request_limit,
            chunk_top_k=request_limit,
            enable_rerank=False,
            hl_keywords=variant.high_level_keywords or list(fallback_keywords.high_level),
            ll_keywords=variant.low_level_keywords or list(fallback_keywords.low_level),
        )
        candidates: list[Candidate] = []
        for chunk in response.data.chunks:
            file_source = chunk.file_path or ""
            section = await self.registry.get_by_file_source(file_source)
            if not section and file_source:
                section = await self.registry.get_by_file_source(PurePath(file_source).name)
            if not section:
                continue
            if section.product != "kubernetes":
                continue
            if scope is not None and not scope.matches(section.product, section.product_version):
                continue
            rank = len(candidates) + 1
            candidates.append(
                Candidate(
                    id=stable_id(
                        "hit",
                        retriever or f"lightrag_{effective_mode}",
                        variant.id,
                        section.id,
                        chunk.chunk_id or str(rank),
                        length=24,
                    ),
                    section_id=section.id,
                    chunk_id=chunk.chunk_id,
                    reference_id=chunk.reference_id,
                    text=chunk.content or section.content,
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
                    retriever=retriever or f"lightrag_{effective_mode}",
                    query_variant_id=variant.id,
                    rank=rank,
                    metadata={
                        "license_id": section.license_id,
                        "lightrag_chunk_id": chunk.chunk_id,
                        "lightrag_reference_id": chunk.reference_id,
                        "lightrag_file_path": file_source,
                        "intent_hits": [variant.intent],
                        "intents": [variant.intent],
                        "direct_retrieval": retriever != "lightrag_hyde",
                    },
                )
            )
        scoped = filter_candidates(candidates, scope)
        trace = []
        if scope is not None and scope.active:
            trace.append(scope_event(len(candidates), len(scoped), scope, expanded=True))
        # Native graph material from a hypothetical query must not enter the
        # answer graph; only the retrieved source documents may compete in RRF.
        if retriever == "lightrag_hyde":
            return RetrievalBundle(candidates=scoped[:limit], trace=trace)
        return RetrievalBundle(
            candidates=scoped[:limit],
            trace=trace,
            entities=[entity.model_dump() for entity in response.data.entities],
            relationships=[relation.model_dump() for relation in response.data.relationships],
        )
