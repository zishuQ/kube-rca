from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Protocol

from cloud_diag.clients.lightrag import LightRAGTrackResponse
from cloud_diag.db.connection import Database
from cloud_diag.ingest.alignment import AlignmentService
from cloud_diag.ingest.chunk_policy import ChunkPolicy
from cloud_diag.ingest.normalizers import DocumentInput, NormalizationContext, NormalizerRegistry
from cloud_diag.provenance.hashing import sha256_text, stable_id
from cloud_diag.provenance.models import NormalizedSection, PersistedSource, SourceDescriptor
from cloud_diag.provenance.policy import OfficialSourcePolicy
from cloud_diag.provenance.source_registry import SourceRegistry


class TextIndexClient(Protocol):
    async def insert_texts(
        self, texts: list[str], file_sources: list[str], chunking: dict[str, object]
    ) -> LightRAGTrackResponse: ...


class IngestionResult(PersistedSource):
    job_ids: list[str]
    track_ids: list[str]


class IngestionService:
    def __init__(
        self,
        database: Database,
        source_registry: SourceRegistry,
        normalizers: NormalizerRegistry,
        alignment: AlignmentService,
        chunk_policy: ChunkPolicy,
        lightrag: TextIndexClient,
        source_policy: OfficialSourcePolicy | None = None,
    ) -> None:
        self.database = database
        self.source_registry = source_registry
        self.normalizers = normalizers
        self.alignment = alignment
        self.chunk_policy = chunk_policy
        self.lightrag = lightrag
        self.source_policy = source_policy or OfficialSourcePolicy()

    async def ingest(
        self, source: SourceDescriptor, documents: list[DocumentInput]
    ) -> IngestionResult:
        self.source_policy.validate(source)
        aggregate_hash = sha256_text("\x1e".join(document.content for document in documents))
        if aggregate_hash != source.content_sha256:
            raise ValueError("Source content_sha256 does not match the submitted documents")

        all_sections: list[NormalizedSection] = []
        section_kinds: list[str] = []
        for document in documents:
            context = NormalizationContext(
                product=source.product,
                language=source.language,
                product_version=source.product_version,
                document_path=document.path,
            )
            normalizer = self.normalizers.for_kind(document.kind)
            sections = normalizer.normalize(document, context)
            all_sections.extend(sections)
            section_kinds.extend([document.kind] * len(sections))
        aligned = self.alignment.decorate(source, all_sections)
        persisted = self.source_registry.persist(source, aligned)
        existing_jobs = self.database.fetch_all(
            """
            SELECT id, lightrag_track_id FROM ingestion_jobs
            WHERE source_version_id = ? AND status NOT IN ('failed', 'failure')
            ORDER BY created_at
            """,
            (persisted.source_version_id,),
        )
        if existing_jobs:
            return IngestionResult(
                **persisted.model_dump(),
                job_ids=[str(row["id"]) for row in existing_jobs],
                track_ids=[
                    str(row["lightrag_track_id"])
                    for row in existing_jobs
                    if row["lightrag_track_id"]
                ],
            )

        grouped: dict[str, list[tuple[str, str]]] = defaultdict(list)
        payload_by_strategy: dict[str, dict[str, object]] = {}
        for section, kind, file_source in zip(
            aligned, section_kinds, persisted.file_sources, strict=True
        ):
            policy = self.chunk_policy.choose(kind)  # type: ignore[arg-type]
            key = json.dumps(policy.as_api_payload(), sort_keys=True)
            payload_by_strategy[key] = policy.as_api_payload()
            grouped[key].append((f"# {section.title}\n\n{section.content}", file_source))

        job_ids: list[str] = []
        track_ids: list[str] = []
        for key, items in grouped.items():
            response = await self.lightrag.insert_texts(
                [item[0] for item in items],
                [item[1] for item in items],
                payload_by_strategy[key],
            )
            track_id = response.track_id or stable_id("track", persisted.source_version_id, key)
            job_id = stable_id("job", persisted.source_version_id, track_id)
            self.database.execute(
                """
                INSERT OR REPLACE INTO ingestion_jobs(
                    id, source_version_id, lightrag_track_id, status, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    persisted.source_version_id,
                    track_id,
                    response.status or "queued",
                    datetime.now(UTC).isoformat(),
                ),
            )
            job_ids.append(job_id)
            track_ids.append(track_id)
        return IngestionResult(**persisted.model_dump(), job_ids=job_ids, track_ids=track_ids)
