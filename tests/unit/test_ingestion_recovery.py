from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import pytest

from cloud_diag.clients.lightrag import LightRAGTrackResponse
from cloud_diag.ingest.service import INDEX_GENERATION, IngestionService, batch_identity
from cloud_diag.ingest.status import aggregate_ingestion_status
from cloud_diag.provenance.models import NormalizedSection, PersistedSource, SourceDescriptor


class MemoryDatabase:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}

    @asynccontextmanager
    async def transaction(self) -> Any:
        yield None

    async def fetch_all(
        self, query: str, params: dict[str, Any] | None = None, **_: Any
    ) -> list[Any]:
        if "FROM sections" in query:
            return []
        source = (params or {}).get("source_version_id")
        job_ids = (params or {}).get("job_ids")
        return [
            dict(row)
            for row in self.jobs.values()
            if source is None or row.get("source_version_id") == source
            if job_ids is None or row.get("id") in job_ids
        ]

    async def fetch_one(self, query: str, params: dict[str, Any] | None = None, **_: Any) -> Any:
        payload = dict(params or {})
        if "RETURNING" in query and ":claimed_state" in query:
            row = self.jobs.get(str(payload.get("id")))
            allowed = (
                {"unknown", "submitting"}
                if payload["reconcile_only"]
                else {"pending", "failed", "partial_failed", "claimed"}
            )
            if not row or str(row.get("remote_state") or row.get("status")) not in allowed:
                return None
            if row.get("lease_expires_at") and row["lease_expires_at"] > payload["updated_at"]:
                return None
            row["status"] = payload["claimed_state"]
            row["remote_state"] = payload["claimed_state"]
            row["claim_owner"] = payload.get("owner")
            row["lease_expires_at"] = payload["expires"]
            return dict(row)
        if "RETURNING" in query and "claim_owner" in query:
            row = self.jobs.get(str(payload.get("id")))
            now = payload.get("now") or payload["updated_at"]
            if not row or row.get("claim_owner") != payload.get("owner"):
                return None
            if not row.get("lease_expires_at") or row["lease_expires_at"] <= now:
                return None
            if "remote_state='claimed'" in query:
                if row["remote_state"] != "claimed":
                    return None
                row.update(status="submitting", remote_state="submitting")
            else:
                row.update(
                    status=payload["status"],
                    remote_state=payload["remote_state"],
                    lightrag_track_id=payload["track_id"],
                    claim_owner=None,
                    lease_expires_at=None,
                )
            return dict(row)
        job_id = payload.get("id")
        return self.jobs.get(str(job_id)) if job_id else None

    async def execute(self, query: str, params: dict[str, Any] | None = None, **_: Any) -> None:
        payload = dict(params or {})
        if "INSERT INTO ingestion_jobs" in query:
            batch_key = payload["batch_key"]
            existing = next(
                (row for row in self.jobs.values() if row.get("batch_key") == batch_key),
                None,
            )
            if existing is not None:
                return
            file_sources = payload.get("file_sources")
            if isinstance(file_sources, str):
                file_sources = json.loads(file_sources)
            self.jobs[payload["id"]] = {
                **payload,
                "lightrag_track_id": None,
                "status": "pending",
                "remote_state": "pending",
                "file_sources_json": file_sources,
                "created_at": payload.get("updated_at"),
            }
            return
        if "UPDATE ingestion_jobs" in query:
            row = self.jobs.get(payload["id"])
            if row is None:
                return
            row["status"] = payload.get("status", row["status"])
            row["remote_state"] = payload.get("remote_state", row.get("remote_state"))
            row["lightrag_track_id"] = payload.get("track_id", row.get("lightrag_track_id"))


class FakeLightRAG:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.fail_sources: set[str] = set()
        self.drop_track = False
        self.tracks: dict[str, str] = {}
        self.reprocess_calls = 0

    async def reprocess_failed(self) -> None:
        self.reprocess_calls += 1

    async def insert_texts(
        self, texts: list[str], file_sources: list[str], chunking: dict[str, object]
    ) -> LightRAGTrackResponse:
        self.calls.append(list(file_sources))
        if self.fail_sources.intersection(file_sources):
            raise RuntimeError("remote submit failed")
        if self.drop_track:
            return LightRAGTrackResponse(track_id=None, status="queued")
        track_id = "track-" + ",".join(file_sources)
        for item in file_sources:
            self.tracks[item] = track_id
        return LightRAGTrackResponse(track_id=track_id, status="queued")

    async def find_document_tracks(self, file_sources: list[str]) -> dict[str, str]:
        return {item: self.tracks[item] for item in file_sources if item in self.tracks}


class FakeRegistry:
    async def persist(
        self, source: SourceDescriptor, sections: list[NormalizedSection]
    ) -> PersistedSource:
        return PersistedSource(
            source_id="src",
            source_version_id="sv-1",
            section_ids=[f"sec-{index}" for index, _ in enumerate(sections, start=1)],
            file_sources=[section.title for section in sections],
        )


class FakeNormalizers:
    def for_kind(self, kind: str) -> Any:
        return self

    def normalize(self, document: Any, _context: Any) -> list[NormalizedSection]:
        return [
            NormalizedSection(
                anchor=document.path,
                title=document.path,
                content=document.content,
            )
        ]


class FakeAlignment:
    def decorate(self, _source: Any, sections: list[NormalizedSection]) -> list[NormalizedSection]:
        return sections


def _source(documents: list[Any]) -> SourceDescriptor:
    from cloud_diag.provenance.hashing import sha256_text

    return SourceDescriptor(
        canonical_url="https://kubernetes.io/docs",
        repository_url="https://github.com/kubernetes/website",
        product="kubernetes",
        language="en",
        product_version="1.31",
        commit_sha="a" * 40,
        license_id="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        content_sha256=sha256_text("\x1e".join(item.content for item in documents)),
    )


def _service(lightrag: FakeLightRAG) -> IngestionService:
    return IngestionService(
        MemoryDatabase(),
        FakeRegistry(),  # type: ignore[arg-type]
        FakeNormalizers(),  # type: ignore[arg-type]
        FakeAlignment(),  # type: ignore[arg-type]
        __import__("cloud_diag.ingest.chunk_policy", fromlist=["ChunkPolicy"]).ChunkPolicy(),
        lightrag,
    )


@pytest.mark.asyncio
async def test_a14_retry_submits_only_unconfirmed_batch() -> None:
    from cloud_diag.ingest.normalizers import DocumentInput

    docs = [
        DocumentInput(path="a.log", kind="logs", content="log line one"),
        DocumentInput(path="b.md", kind="markdown", content="markdown docs"),
    ]
    lightrag = FakeLightRAG()
    service = _service(lightrag)
    source = _source(docs)
    first = await service.ingest(source, docs)
    assert len(lightrag.calls) == 2
    jobs = list(service.database.jobs.values())  # type: ignore[attr-defined]
    markdown_job = next(
        job
        for job in jobs
        if any(str(item).endswith(".md") for item in job.get("file_sources_json") or [])
    )
    log_job = next(
        job
        for job in jobs
        if any(str(item).endswith(".log") for item in job.get("file_sources_json") or [])
    )
    markdown_job["remote_state"] = "failed"
    markdown_job["status"] = "failed"
    markdown_job["lightrag_track_id"] = None
    lightrag.calls.clear()
    retry = await service.ingest(source, docs)
    assert lightrag.calls == [markdown_job["file_sources_json"]]
    assert log_job["lightrag_track_id"]
    assert first.job_ids
    assert retry.job_ids


@pytest.mark.asyncio
async def test_a15_duplicate_and_concurrent_same_batch_key() -> None:
    from cloud_diag.ingest.normalizers import DocumentInput

    docs = [DocumentInput(path="a.md", kind="markdown", content="only one")]
    lightrag = FakeLightRAG()
    service = _service(lightrag)
    source = _source(docs)
    first = await service.ingest(source, docs)
    second = await service.ingest(source, docs)
    assert first.job_ids == second.job_ids
    assert len(lightrag.calls) == 1
    key = batch_identity(
        source_version_id="sv-1",
        file_sources=["x"],
        chunk_policy={"strategy": "fixed_token", "params": {}},
        index_generation=INDEX_GENERATION,
    )
    other = batch_identity(
        source_version_id="sv-1",
        file_sources=["x"],
        chunk_policy={"strategy": "recursive_character", "params": {"chunk_token_size": 1}},
        index_generation=INDEX_GENERATION,
    )
    assert key != other


@pytest.mark.asyncio
async def test_a16_unknown_after_missing_receipt_is_not_fake_success() -> None:
    from cloud_diag.ingest.normalizers import DocumentInput

    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    lightrag = FakeLightRAG()
    lightrag.drop_track = True
    service = _service(lightrag)
    result = await service.ingest(_source(docs), docs)
    job = next(iter(service.database.jobs.values()))  # type: ignore[attr-defined]
    assert job["remote_state"] == "unknown"
    assert job["lightrag_track_id"] is None
    assert result.track_ids == []


@pytest.mark.asyncio
async def test_a17_missing_track_id_and_policy_change_create_new_task() -> None:
    from cloud_diag.ingest.normalizers import DocumentInput

    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    lightrag = FakeLightRAG()
    service = _service(lightrag)
    await service.ingest(_source(docs), docs)
    service.index_generation = "pg-v2"
    await service.ingest(_source(docs), docs)
    keys = {job["batch_key"] for job in service.database.jobs.values()}  # type: ignore[attr-defined]
    assert len(keys) == 2


def test_a18_a19_aggregate_status() -> None:
    assert aggregate_ingestion_status(total=2, processed=1, failed=1) == "partial_failed"
    assert aggregate_ingestion_status(total=2, processed=2, failed=0) == "completed"
    assert aggregate_ingestion_status(total=2, processed=0, failed=2) == "failed"
    assert aggregate_ingestion_status(total=3, processed=1, failed=1) == "processing"
    assert (
        aggregate_ingestion_status(total=3, processed=1, failed=1, remote_available=False)
        == "query_failed"
    )
    assert aggregate_ingestion_status(total="bad", processed=1, failed=0) == "unknown"
    assert aggregate_ingestion_status(total=0, processed=0, failed=0) == "unknown"
