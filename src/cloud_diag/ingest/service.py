from __future__ import annotations

import json
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from cloud_diag.clients.lightrag import LightRAGTrackResponse
from cloud_diag.db.connection import Database
from cloud_diag.ingest.alignment import AlignmentService
from cloud_diag.ingest.chunk_policy import ChunkPolicy
from cloud_diag.ingest.normalizers import DocumentInput, NormalizationContext, NormalizerRegistry
from cloud_diag.provenance.hashing import sha256_text, stable_id
from cloud_diag.provenance.models import NormalizedSection, PersistedSource, SourceDescriptor
from cloud_diag.provenance.policy import OfficialSourcePolicy
from cloud_diag.provenance.source_registry import SourceRegistry

INDEX_GENERATION = "pg-v1"
CLAIMABLE_STATES = ("pending", "failed", "unknown", "partial_failed")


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
        retry_failed_tracks: bool = False,
        indexed_tracks: dict[str, str] | None = None,
        index_generation: str = INDEX_GENERATION,
    ) -> None:
        self.database = database
        self.source_registry = source_registry
        self.normalizers = normalizers
        self.alignment = alignment
        self.chunk_policy = chunk_policy
        self.lightrag = lightrag
        self.source_policy = source_policy or OfficialSourcePolicy()
        self.retry_failed_tracks = retry_failed_tracks
        self.indexed_tracks = indexed_tracks
        self.index_generation = index_generation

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
        persisted = await self.source_registry.persist(source, aligned)
        planned = self._plan_batches(
            persisted.source_version_id, aligned, section_kinds, persisted.file_sources
        )
        await self._ensure_batch_rows(persisted.source_version_id, planned)
        jobs = await self._load_jobs(persisted.source_version_id)
        job_ids: list[str] = []
        track_ids: list[str] = []
        for job in jobs:
            updated = await self._advance_job(job, planned.get(str(job["batch_key"])))
            job_ids.append(str(updated["id"]))
            track_id = updated.get("lightrag_track_id")
            if track_id:
                track_ids.append(str(track_id))
        return IngestionResult(**persisted.model_dump(), job_ids=job_ids, track_ids=track_ids)

    def _plan_batches(
        self,
        source_version_id: str,
        sections: list[NormalizedSection],
        section_kinds: list[str],
        file_sources: list[str],
    ) -> dict[str, dict[str, Any]]:
        grouped: dict[str, list[tuple[str, str]]] = defaultdict(list)
        payload_by_key: dict[str, dict[str, object]] = {}
        for section, kind, file_source in zip(sections, section_kinds, file_sources, strict=True):
            policy = self.chunk_policy.choose(kind)  # type: ignore[arg-type]
            payload = policy.as_api_payload()
            group_key = sha256_text(
                json.dumps(
                    {
                        "chunk_policy": payload,
                        "index_generation": self.index_generation,
                    },
                    sort_keys=True,
                )
            )
            payload_by_key[group_key] = payload
            source_marker = f"<!-- cloud-native-source:{file_source} -->"
            grouped[group_key].append(
                (f"# {section.title}\n\n{section.content}\n\n{source_marker}", file_source)
            )
        planned: dict[str, dict[str, Any]] = {}
        for group_key, items in grouped.items():
            payload = payload_by_key[group_key]
            identity = batch_identity(
                source_version_id=source_version_id,
                file_sources=[item[1] for item in items],
                chunk_policy=payload,
                index_generation=self.index_generation,
                content_sha256=sha256_text("\x1e".join(item[0] for item in items)),
            )
            planned[identity] = {
                "batch_key": identity,
                "chunk_policy": payload,
                "items": items,
                "file_sources": [item[1] for item in items],
            }
        return planned

    async def _ensure_batch_rows(
        self, source_version_id: str, planned: dict[str, dict[str, Any]]
    ) -> None:
        now = datetime.now(UTC)
        async with self.database.transaction() as connection:
            for batch in planned.values():
                job_id = stable_id("job", source_version_id, batch["batch_key"])
                await self.database.execute(
                    """
                    INSERT INTO ingestion_jobs(
                        id, source_version_id, lightrag_track_id, status, updated_at,
                        batch_key, chunk_policy_json, index_generation, file_sources_json,
                        remote_state
                    ) VALUES (
                        :id, :source_version_id, NULL, 'pending', :updated_at,
                        :batch_key, CAST(:chunk_policy AS jsonb), :index_generation,
                        CAST(:file_sources AS jsonb), 'pending'
                    )
                    ON CONFLICT (batch_key) WHERE batch_key IS NOT NULL DO NOTHING
                    """,
                    {
                        "id": job_id,
                        "source_version_id": source_version_id,
                        "updated_at": now,
                        "batch_key": batch["batch_key"],
                        "chunk_policy": json.dumps(batch["chunk_policy"], sort_keys=True),
                        "index_generation": self.index_generation,
                        "file_sources": json.dumps(batch["file_sources"]),
                    },
                    connection=connection,
                )

    async def _load_jobs(self, source_version_id: str) -> list[Any]:
        return await self.database.fetch_all(
            """
            SELECT id, source_version_id, lightrag_track_id, status, batch_key,
                   chunk_policy_json, index_generation, file_sources_json, remote_state
            FROM ingestion_jobs
            WHERE source_version_id = :source_version_id
            ORDER BY created_at
            """,
            {"source_version_id": source_version_id},
        )

    async def _advance_job(
        self, job: Any, planned: dict[str, Any] | None
    ) -> dict[str, Any]:
        current = dict(job)
        remote_state = str(current.get("remote_state") or current.get("status") or "pending")
        if remote_state == "submitting":
            remote_state = "unknown"
        if remote_state in {"confirmed", "completed"} and current.get("lightrag_track_id"):
            return current
        file_sources = _file_sources(current, planned)
        if self.indexed_tracks is not None and file_sources:
            known = {
                self.indexed_tracks[item] for item in file_sources if item in self.indexed_tracks
            }
            missing = [item for item in file_sources if item not in self.indexed_tracks]
            if not missing and len(known) == 1:
                return await self._mark_job(
                    current,
                    status="confirmed",
                    remote_state="confirmed",
                    track_id=next(iter(known)),
                )
        if remote_state == "unknown":
            reconciled = await self._reconcile(current, file_sources)
            if reconciled is not None:
                return reconciled
        if remote_state in {"confirmed", "completed", "submitted"} and current.get(
            "lightrag_track_id"
        ):
            return current
        if planned is None:
            return current
        owner = uuid.uuid4().hex
        claimed = await self._claim_job(current, owner)
        if not claimed:
            refreshed = await self.database.fetch_one(
                "SELECT * FROM ingestion_jobs WHERE id = :id", {"id": current["id"]}
            )
            return dict(refreshed) if refreshed else current
        if remote_state == "partial_failed" and claimed.get("lightrag_track_id"):
            return await self._reprocess_job(dict(claimed))
        return await self._submit_job(dict(claimed), planned)

    async def _claim_job(self, job: dict[str, Any], owner: str) -> dict[str, Any] | None:
        now = datetime.now(UTC)
        async with self.database.transaction() as connection:
            row = await self.database.fetch_one(
                """
                UPDATE ingestion_jobs
                SET status = 'submitting',
                    remote_state = 'submitting',
                    claim_owner = :owner,
                    updated_at = :updated_at
                WHERE id = :id
                  AND COALESCE(remote_state, status) IN
                    ('pending', 'failed', 'unknown', 'partial_failed')
                RETURNING *
                """,
                {"id": job["id"], "owner": owner, "updated_at": now},
                connection=connection,
            )
        return dict(row) if row else None

    async def _reprocess_job(self, job: dict[str, Any]) -> dict[str, Any]:
        reprocess = getattr(self.lightrag, "reprocess_failed", None)
        track_id = job.get("lightrag_track_id")
        if reprocess is None:
            return await self._mark_job(
                job, status="unknown", remote_state="unknown", track_id=track_id
            )
        try:
            await reprocess()
        except (httpx.TimeoutException, TimeoutError):
            return await self._mark_job(
                job, status="unknown", remote_state="unknown", track_id=track_id
            )
        except Exception:
            return await self._mark_job(
                job, status="failed", remote_state="failed", track_id=track_id
            )
        return await self._mark_job(
            job, status="submitted", remote_state="submitted", track_id=track_id
        )

    async def _submit_job(
        self, job: dict[str, Any], planned: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            response = await self.lightrag.insert_texts(
                [item[0] for item in planned["items"]],
                [item[1] for item in planned["items"]],
                planned["chunk_policy"],
            )
        except (httpx.TimeoutException, TimeoutError):
            marked = await self._mark_job(
                job,
                status="unknown",
                remote_state="unknown",
                track_id=job.get("lightrag_track_id"),
            )
            reconciled = await self._reconcile(marked, planned.get("file_sources") or [])
            return reconciled or marked
        except Exception:
            return await self._mark_job(
                job, status="failed", remote_state="failed", track_id=None
            )
        track_id = response.track_id or None
        if not track_id:
            return await self._mark_job(
                job, status="unknown", remote_state="unknown", track_id=None
            )
        if self.indexed_tracks is not None:
            for file_source in planned["file_sources"]:
                self.indexed_tracks[file_source] = track_id
        return await self._mark_job(
            job,
            status=response.status or "submitted",
            remote_state="submitted",
            track_id=track_id,
        )

    async def _reconcile(
        self, job: dict[str, Any], file_sources: list[str]
    ) -> dict[str, Any] | None:
        finder = getattr(self.lightrag, "find_document_tracks", None)
        if finder is None or not file_sources:
            return None
        try:
            found = await finder(file_sources)
        except Exception:
            return None
        tracks = {found.get(item) for item in file_sources}
        tracks.discard(None)
        if len(tracks) == 1 and len(found) == len(file_sources):
            return await self._mark_job(
                job,
                status="submitted",
                remote_state="unknown_reconciled",
                track_id=next(iter(tracks)),
            )
        return None

    async def _mark_job(
        self,
        job: dict[str, Any],
        *,
        status: str,
        remote_state: str,
        track_id: str | None,
    ) -> dict[str, Any]:
        await self.database.execute(
            """
            UPDATE ingestion_jobs
            SET status = :status,
                remote_state = :remote_state,
                lightrag_track_id = :track_id,
                updated_at = :updated_at
            WHERE id = :id
            """,
            {
                "id": job["id"],
                "status": status,
                "remote_state": remote_state,
                "track_id": track_id,
                "updated_at": datetime.now(UTC),
            },
        )
        updated = dict(job)
        updated["status"] = status
        updated["remote_state"] = remote_state
        updated["lightrag_track_id"] = track_id
        return updated


def batch_identity(
    *,
    source_version_id: str,
    file_sources: list[str],
    chunk_policy: dict[str, object],
    index_generation: str,
    content_sha256: str | None = None,
) -> str:
    payload = {
        "source_version_id": source_version_id,
        "file_sources": list(file_sources),
        "chunk_policy": chunk_policy,
        "index_generation": index_generation,
    }
    if content_sha256:
        payload["content_sha256"] = content_sha256
    return sha256_text(json.dumps(payload, sort_keys=True))


def _file_sources(job: dict[str, Any], planned: dict[str, Any] | None) -> list[str]:
    if planned is not None:
        return list(planned["file_sources"])
    raw = job.get("file_sources_json")
    if isinstance(raw, list):
        return [str(item) for item in raw]
    if isinstance(raw, str) and raw:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    return []
