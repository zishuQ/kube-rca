from __future__ import annotations

from pathlib import PurePath
from typing import Literal

from cloud_diag.clients.lightrag import LightRAGClient
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle


class LightRAGRetriever:
    def __init__(
        self,
        client: LightRAGClient,
        registry: SourceRegistry,
        *,
        default_mode: Literal["local", "global", "hybrid", "naive", "mix"] = "mix",
        vector_only: bool = False,
    ) -> None:
        self.client = client
        self.registry = registry
        self.default_mode = default_mode
        self.vector_only = vector_only

    def effective_mode(
        self,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] | None,
    ) -> Literal["local", "global", "hybrid", "naive", "mix"]:
        requested = mode or self.default_mode
        # A vector-only index has no entities, relations, or keyword cache.
        # Force every graph-oriented request to the supported vector path so
        # query-time retrieval does not call an extraction/keyword LLM.
        if self.vector_only and requested != "naive":
            return "naive"
        return requested

    async def search(
        self,
        variant: QueryVariant,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] | None = None,
        limit: int = 30,
    ) -> RetrievalBundle:
        effective_mode = self.effective_mode(mode)
        response = await self.client.query_data(
            variant.query,
            effective_mode,
            top_k=limit,
            chunk_top_k=limit,
            enable_rerank=False,
        )
        candidates: list[Candidate] = []
        for chunk in response.data.chunks:
            file_source = chunk.file_path or ""
            section = self.registry.get_by_file_source(file_source)
            if not section and file_source:
                section = self.registry.get_by_file_source(PurePath(file_source).name)
            if not section:
                continue
            if section.product != "kubernetes":
                continue
            rank = len(candidates) + 1
            candidates.append(
                Candidate(
                    id=stable_id(
                        "hit",
                        f"lightrag_{effective_mode}",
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
                    retriever=f"lightrag_{effective_mode}",
                    query_variant_id=variant.id,
                    rank=rank,
                    metadata={"license_id": section.license_id},
                )
            )
        return RetrievalBundle(
            candidates=candidates,
            entities=[entity.model_dump() for entity in response.data.entities],
            relationships=[relation.model_dump() for relation in response.data.relationships],
        )
