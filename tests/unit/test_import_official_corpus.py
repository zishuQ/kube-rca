from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

from cloud_diag.clients.lightrag import LightRAGTrackResponse
from cloud_diag.db.connection import Database
from cloud_diag.provenance.models import NormalizedSection

_SCRIPT = Path(__file__).parents[2] / "scripts" / "import_official_corpus.py"
_SPEC = importlib.util.spec_from_file_location("import_official_corpus", _SCRIPT)
assert _SPEC and _SPEC.loader
importer = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = importer
_SPEC.loader.exec_module(importer)


class FakeLightRAGClient:
    requests: list[tuple[list[str], list[str], dict[str, object]]] = []

    def __init__(self, _settings: object) -> None:
        self.requests = []
        type(self).requests = self.requests

    async def insert_texts(
        self, texts: list[str], file_sources: list[str], chunking: dict[str, object]
    ) -> LightRAGTrackResponse:
        self.requests.append((texts, file_sources, chunking))
        return LightRAGTrackResponse(track_id="track-alias", status="queued")

    async def close(self) -> None:
        return None


class TrackStatusClient:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def track_status(self, track_id: str) -> dict[str, object]:
        self.calls.append(track_id)
        return self.payload


class RetryingClient:
    def __init__(self) -> None:
        self.calls = 0

    async def insert_texts(
        self, _texts: list[str], _file_sources: list[str], _chunking: dict[str, object]
    ) -> LightRAGTrackResponse:
        self.calls += 1
        if self.calls == 1:
            raise httpx.ReadTimeout("server response was delayed")
        return LightRAGTrackResponse(track_id="retry-track", status="queued")


def _record(document_id: str, source_path: str) -> dict[str, object]:
    return {
        "canonical_url": "https://helm.sh/docs/shared/",
        "commit_sha": "a" * 40,
        "document_id": document_id,
        "front_matter": {},
        "is_troubleshooting": False,
        "language": "en",
        "license": "LICENSE",
        "normalized_path": f"normalized/{source_path}",
        "original_path": f"raw/{source_path}",
        "paired_document_id": "",
        "product": "helm",
        "sha256_normalized": "b" * 64,
        "sha256_original": "c" * 64,
        "source_path": source_path,
        "source_repository": "https://github.com/helm/helm-www.git",
        "source_url": f"https://helm.sh/docs/shared/{source_path}",
        "tags": [],
        "title": "Shared fallback",
        "translation_status": "",
        "version": "v3",
    }


def test_select_records_supports_diagnostic_core_filters() -> None:
    records = [
        {
            "product": "kubernetes",
            "is_troubleshooting": True,
            "source_path": "content/en/docs/troubleshooting.md",
            "version": "",
        },
        {
            "product": "kubernetes",
            "is_troubleshooting": False,
            "source_path": "content/en/docs/concepts.md",
            "version": "",
        },
        {
            "product": "helm",
            "is_troubleshooting": True,
            "source_path": "i18n/ru/docusaurus-plugin-content-docs/current/faq.md",
            "version": "helm-v4",
        },
        {
            "product": "helm",
            "is_troubleshooting": True,
            "source_path": "i18n/zh/docusaurus-plugin-content-docs/current/faq.md",
            "version": "helm-v4",
        },
        {
            "product": "helm",
            "is_troubleshooting": True,
            "source_path": "versioned_docs/version-3/faq.md",
            "version": "helm-v3",
        },
    ]
    args = importer.parse_args(
        ["--troubleshooting-only", "--exclude-helm-i18n-non-zh", "--helm-version", "helm-v4"]
    )

    selected = importer.select_records(records, args)

    assert [record["source_path"] for record in selected] == [
        "content/en/docs/troubleshooting.md",
        "i18n/zh/docusaurus-plugin-content-docs/current/faq.md",
    ]


def test_default_selection_is_kubernetes_only() -> None:
    records = [
        {"product": "kubernetes", "is_troubleshooting": False, "source_path": "k8s.md"},
        {"product": "helm", "is_troubleshooting": False, "source_path": "helm.md"},
        {"product": "docker", "is_troubleshooting": False, "source_path": "docker.md"},
    ]
    args = importer.parse_args([])
    assert importer.select_records(records, args) == [records[0]]


def test_unpaired_kubernetes_page_does_not_get_a_bilingual_page_key() -> None:
    record = {
        "product": "kubernetes",
        "source_path": "content/en/examples/pod.yaml",
        "canonical_url": "https://kubernetes.io/docs/examples/pod/",
        "paired_document_id": "",
    }
    assert importer._alignment_page_key(record) == record["canonical_url"]

    record["paired_document_id"] = "kubernetes:content/zh-cn/examples/pod.yaml"
    assert importer._alignment_page_key(record) == "content/<language>/examples/pod.yaml"


def test_equal_length_paired_sections_use_symmetric_position_keys() -> None:
    left = [
        NormalizedSection(
            anchor="preamble", title="Page", content="English", metadata={"heading_level": 0}
        ),
        NormalizedSection(
            anchor="pod-lifecycle",
            title="Pod lifecycle",
            content="English",
            metadata={"heading_level": 2},
        ),
    ]
    right = [
        NormalizedSection(
            anchor="preamble", title="页面", content="中文", metadata={"heading_level": 0}
        ),
        NormalizedSection(
            anchor="pod-lifecycle-zh",
            title="Pod 生命周期",
            content="中文",
            metadata={"heading_level": 2},
        ),
    ]
    left_map, right_map, left_conf, right_conf, strategy = importer._pair_section_alignment(
        left, right
    )
    assert strategy == "paired_position"
    assert left_map["pod-lifecycle"] == right_map["pod-lifecycle-zh"] == "position:1"
    assert left_conf["pod-lifecycle"] == right_conf["pod-lifecycle-zh"] == 0.78


@pytest.mark.asyncio
async def test_aliases_are_submitted_to_lightrag_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    records = [
        _record("helm:first", "versioned_docs/version-3/shared.mdx"),
        _record("helm:alias", "i18n/ko/versioned_docs/version-3/shared.mdx"),
    ]
    monkeypatch.setattr(importer, "load_manifest", lambda _path: records)
    monkeypatch.setattr(
        importer,
        "_verify_record",
        lambda _corpus_dir, _record: (Path("shared.mdx"), "# Shared fallback\n\nsame content"),
    )
    monkeypatch.setattr(importer, "LightRAGClient", FakeLightRAGClient)
    args = importer.parse_args(["--product", "helm", "--database", str(tmp_path / "db.sqlite3")])

    summary = await importer.run(args)

    assert summary["skipped"] == 1
    assert FakeLightRAGClient.requests
    assert len(FakeLightRAGClient.requests) == 1
    database = Database(tmp_path / "db.sqlite3")
    assert database.fetch_one("SELECT COUNT(*) AS n FROM sections")["n"] == 1
    assert database.fetch_one("SELECT COUNT(*) AS n FROM source_documents")["n"] == 2


@pytest.mark.asyncio
async def test_stale_success_job_does_not_block_a_new_lightrag_volume(tmp_path: Path) -> None:
    database = Database(tmp_path / "stale-job.sqlite3")
    database.migrate()
    database.execute(
        """
        INSERT INTO sources(
            id, canonical_url, repository_url, product, source_tier,
            license_id, license_url
        ) VALUES ('src-1', 'https://kubernetes.io/a', 'https://github.com/kubernetes/website',
                  'kubernetes', 'official', 'CC-BY-4.0', 'https://kubernetes.io/license/')
        """
    )
    database.execute(
        """
        INSERT INTO source_versions(
            id, source_id, language, product_version, commit_sha,
            content_sha256, fetched_at
        ) VALUES ('ver-1', 'src-1', 'en', 'current', 'a', 'b', CURRENT_TIMESTAMP)
        """
    )
    database.execute(
        """
        INSERT INTO ingestion_jobs(id, source_version_id, lightrag_track_id, status)
        VALUES ('job-1', 'ver-1', 'old-track', 'success')
        """
    )
    client = TrackStatusClient({"track_id": "old-track", "documents": [], "total_count": 0})

    assert not await importer._has_current_lightrag_job(database, "ver-1", client, {})
    assert client.calls == ["old-track"]
    row = database.fetch_one(
        "SELECT status FROM ingestion_jobs WHERE source_version_id = ?",
        ("ver-1",),
    )
    assert row and row["status"] == "stale"


@pytest.mark.asyncio
async def test_track_is_current_only_when_all_source_sections_are_present(
    tmp_path: Path,
) -> None:
    database = Database(tmp_path / "complete-track.sqlite3")
    database.migrate()
    database.execute(
        """
        INSERT INTO sources(
            id, canonical_url, repository_url, product, source_tier,
            license_id, license_url
        ) VALUES ('src-1', 'https://kubernetes.io/track', 'https://github.com/kubernetes/website',
                  'kubernetes', 'official', 'CC-BY-4.0', 'https://kubernetes.io/license/')
        """
    )
    database.execute(
        """
        INSERT INTO source_versions(
            id, source_id, language, product_version, commit_sha,
            content_sha256, fetched_at
        ) VALUES ('ver-1', 'src-1', 'en', 'current', 'a', 'b', CURRENT_TIMESTAMP)
        """
    )
    database.execute(
        """
        INSERT INTO ingestion_jobs(id, source_version_id, lightrag_track_id, status)
        VALUES ('job-1', 'ver-1', 'track-1', 'queued')
        """
    )
    client = TrackStatusClient(
        {
            "track_id": "track-1",
            "total_count": 2,
            "documents": [
                {"file_path": "section-a.md"},
                {"file_path": "section-b.md"},
            ],
        }
    )
    cache: dict[str, frozenset[str] | None] = {}

    assert await importer._has_current_lightrag_job(
        database, "ver-1", client, cache, ["section-a.md"]
    )
    assert await importer._has_current_lightrag_job(
        database, "ver-1", client, cache, ["section-a.md", "section-b.md"]
    )
    assert not await importer._has_current_lightrag_job(
        database, "ver-1", client, cache, ["section-a.md", "section-c.md"]
    )
    assert client.calls == ["track-1"]
    assert importer._sections_missing_from_known_tracks(
        database,
        "ver-1",
        [("A", "section-a.md"), ("B", "section-b.md"), ("C", "section-c.md")],
        cache,
    ) == [("C", "section-c.md")]


@pytest.mark.asyncio
async def test_flush_retries_transient_timeout_and_records_one_track(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = Database(tmp_path / "retry.sqlite3")
    database.migrate()
    database.execute(
        """
        INSERT INTO sources(
            id, canonical_url, repository_url, product, source_tier,
            license_id, license_url
        ) VALUES ('src-1', 'https://kubernetes.io/retry', 'https://github.com/kubernetes/website',
                  'kubernetes', 'official', 'CC-BY-4.0', 'https://kubernetes.io/license/')
        """
    )
    database.execute(
        """
        INSERT INTO source_versions(
            id, source_id, language, product_version, commit_sha,
            content_sha256, fetched_at
        ) VALUES ('ver-1', 'src-1', 'en', 'current', 'a', 'b', CURRENT_TIMESTAMP)
        """
    )
    client = RetryingClient()

    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(importer.asyncio, "sleep", no_sleep)
    track_id = await importer._flush(
        database,
        client,  # type: ignore[arg-type]
        [
            importer.PendingText(
                source_version_id="ver-1", text="section", file_source="section-a.md"
            )
        ],
        {"strategy": "recursive_character"},
        retries=1,
    )

    assert track_id == "retry-track"
    assert client.calls == 2
    row = database.fetch_one(
        "SELECT lightrag_track_id, status FROM ingestion_jobs WHERE source_version_id = ?",
        ("ver-1",),
    )
    assert row and row["lightrag_track_id"] == "retry-track" and row["status"] == "queued"
