from __future__ import annotations

from cloud_diag.clients.lightrag import LightRAGTrackResponse
from cloud_diag.db.connection import Database
from cloud_diag.ingest.alignment import AlignmentService
from cloud_diag.ingest.chunk_policy import ChunkPolicy
from cloud_diag.ingest.normalizers import DocumentInput, default_registry
from cloud_diag.ingest.service import IngestionService
from cloud_diag.provenance.hashing import sha256_text
from cloud_diag.provenance.models import SourceDescriptor
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.terminology import MixedTokenizer


class FakeIndexClient:
    def __init__(self) -> None:
        self.requests: list[tuple[list[str], list[str], dict[str, object]]] = []

    async def insert_texts(
        self, texts: list[str], file_sources: list[str], chunking: dict[str, object]
    ) -> LightRAGTrackResponse:
        self.requests.append((texts, file_sources, chunking))
        return LightRAGTrackResponse(track_id="track-integration", status="queued")


async def test_normalize_persist_and_submit_to_lightrag(database: Database) -> None:
    content = "# Probe failures\nReadinessProbe errors remove an endpoint from service traffic."
    source = SourceDescriptor(
        canonical_url="https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/",
        repository_url="https://github.com/kubernetes/website",
        product="kubernetes",
        source_tier="official",
        language="en",
        product_version="1.31",
        commit_sha="a" * 40,
        license_id="CC-BY-4.0",
        license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
        content_sha256=sha256_text(content),
        metadata={"alignment_key": "probes"},
    )
    fake = FakeIndexClient()
    registry = SourceRegistry(database, MixedTokenizer().to_fts)
    service = IngestionService(
        database,
        registry,
        default_registry(),
        AlignmentService(),
        ChunkPolicy(),
        fake,
    )
    result = await service.ingest(
        source, [DocumentInput(path="probe.md", kind="markdown", content=content)]
    )
    assert result.track_ids == ["track-integration"]
    assert fake.requests[0][2]["strategy"] == "recursive_character"
    assert fake.requests[0][2]["params"] == {
        "chunk_token_size": 900,
        "chunk_overlap_token_size": 100,
    }
    restored = registry.get_by_file_source(fake.requests[0][1][0])
    assert restored is not None
    assert restored.commit_sha == "a" * 40
    repeated = await service.ingest(
        source, [DocumentInput(path="probe.md", kind="markdown", content=content)]
    )
    assert repeated.job_ids == result.job_ids
    assert len(fake.requests) == 1
