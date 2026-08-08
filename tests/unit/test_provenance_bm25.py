from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cloud_diag.db.connection import Database
from cloud_diag.provenance.hashing import sha256_text
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.bm25 import BM25Retriever
from cloud_diag.retrieval.models import QueryVariant
from cloud_diag.retrieval.terminology import MixedTokenizer


def source(content: str) -> SourceDescriptor:
    return SourceDescriptor(
        canonical_url="https://kubernetes.io/docs/tasks/debug/debug-application/",
        repository_url="https://github.com/kubernetes/website",
        product="kubernetes",
        source_tier="official",
        language="zh-CN",
        product_version="1.31",
        commit_sha="a" * 40,
        license_id="CC-BY-4.0",
        license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
        content_sha256=sha256_text(content),
        fetched_at=datetime.now(UTC),
    )


def test_source_registry_and_chinese_fts(database: Database) -> None:
    tokenizer = MixedTokenizer()
    registry = SourceRegistry(database, tokenizer.to_fts)
    content = "当容器超过内存限制时，状态中可能出现 OOMKilled。"
    stored = registry.persist(
        source(content),
        [NormalizedSection(anchor="memory", title="排查内存限制", content=content)],
    )
    assert len(stored.section_ids) == 1
    restored = registry.get_by_file_source(stored.file_sources[0])
    assert restored is not None
    assert restored.commit_sha == "a" * 40
    assert restored.license_id == "CC-BY-4.0"

    retriever = BM25Retriever(database, tokenizer)
    hits = retriever.search(
        QueryVariant(
            id="qv_test",
            query="容器内存不足 OOMKilled",
            language="zh-CN",
            kind="original",
        )
    )
    assert hits
    assert hits[0].section_id == stored.section_ids[0]
    assert hits[0].source_tier == "official"

    legacy = source(content).model_copy(
        update={
            "product": "helm",
            "canonical_url": "https://helm.sh/docs/legacy/",
            "repository_url": "https://github.com/helm/helm-www",
        }
    )
    registry.persist(
        legacy,
        [NormalizedSection(anchor="legacy", title="Legacy", content=content)],
    )
    assert all(item.product == "kubernetes" for item in retriever.search(
        QueryVariant(id="scope", query="容器内存不足 OOMKilled", language="zh-CN", kind="original")
    ))


def test_source_registry_replace_removes_stale_sections_and_keeps_aliases(
    database: Database,
) -> None:
    tokenizer = MixedTokenizer()
    registry = SourceRegistry(database, tokenizer.to_fts)
    original = source("retired artifact")
    original = original.model_copy(
        update={"metadata": {"document_id": "helm:refresh", "source_path": "old.md"}}
    )
    first = registry.persist(
        original,
        [NormalizedSection(anchor="old", title="Old", content="retired artifact")],
    )

    stored = registry.persist(
        original,
        [NormalizedSection(anchor="new", title="New", content="new evidence")],
        replace=True,
    )

    assert len(database.fetch_all("SELECT id FROM sections")) == 1
    assert registry.get_section(stored.section_ids[0]) is not None
    assert registry.get_section(first.section_ids[0]) is None
    retriever = BM25Retriever(database, tokenizer)
    assert not retriever.search(
        QueryVariant(id="old", query="retired artifact", language="en", kind="original")
    )
    assert retriever.search(
        QueryVariant(id="new", query="new evidence", language="en", kind="original")
    )
    assert [
        item["document_id"]
        for item in registry.get_source_documents(stored.source_version_id)
    ] == ["helm:refresh"]


def test_deduplicated_source_version_keeps_manifest_aliases(database: Database) -> None:
    tokenizer = MixedTokenizer()
    registry = SourceRegistry(database, tokenizer.to_fts)
    content = "same fallback content"
    first = source(content).model_copy(
        update={
            "metadata": {
                "document_id": "helm:first",
                "source_path": "versioned_docs/version-3/sdk/index.mdx",
                "source_url": "https://github.com/helm/helm-www/blob/commit/index.mdx",
            }
        }
    )
    second = first.model_copy(
        update={
            "metadata": {
                "document_id": "helm:alias",
                "source_path": "i18n/ko/docusaurus-plugin-content-docs/version-3/sdk/index.mdx",
                "source_url": "https://github.com/helm/helm-www/blob/commit/i18n/index.mdx",
            }
        }
    )
    section = NormalizedSection(anchor="document", title="SDK", content=content)
    stored = registry.persist(first, [section])
    repeated = registry.persist(second, [section])

    assert repeated.source_version_id == stored.source_version_id
    assert len(database.fetch_all("SELECT id FROM source_versions")) == 1
    assert len(database.fetch_all("SELECT id FROM sections")) == 1
    aliases = registry.get_source_documents(stored.source_version_id)
    assert [item["document_id"] for item in aliases] == ["helm:alias", "helm:first"]


def test_official_source_requires_full_commit() -> None:
    with pytest.raises(ValidationError):
        SourceDescriptor(
            canonical_url="https://kubernetes.io/docs/",
            repository_url="https://github.com/kubernetes/website",
            product="kubernetes",
            source_tier="official",
            language="en",
            product_version="1.31",
            commit_sha="main",
            license_id="CC-BY-4.0",
            license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
            content_sha256="0" * 64,
        )
