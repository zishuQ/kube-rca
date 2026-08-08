from __future__ import annotations

from datetime import UTC, datetime

from cloud_diag.db.connection import Database
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.entity_index import EntityIndex
from cloud_diag.retrieval.metadata import HybridEntityExtractor
from cloud_diag.retrieval.terminology import MixedTokenizer


def test_entity_index_is_idempotent_and_keeps_relation_provenance(database: Database) -> None:
    index = EntityIndex(database, HybridEntityExtractor())
    registry = SourceRegistry(database, MixedTokenizer().to_fts, index)
    source = SourceDescriptor(
        canonical_url="https://kubernetes.io/docs/example",
        repository_url="https://github.com/kubernetes/website",
        product="kubernetes",
        language="en",
        product_version="1.31",
        commit_sha="a" * 40,
        license_id="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        content_sha256="0" * 64,
        fetched_at=datetime.now(UTC),
        metadata={"document_id": "test:entity-index"},
    )
    section = NormalizedSection(
        anchor="pod",
        title="Pod troubleshooting",
        content="""kind: Pod
metadata:
  name: api-server
  namespace: prod
status: CrashLoopBackOff
""",
        metadata={"resource_kind": "Pod", "resource_name": "api-server"},
    )
    persisted = registry.persist(source, [section])
    assert index.progress()["success"] == 1
    graph = index.section_graph(persisted.section_ids)
    assert graph["entities"]
    assert any(
        relation["relation_type"] == "RESOURCE_IS_KIND"
        for relation in graph["relationships"]
    )

    result = index.index_section(
        persisted.section_ids[0],
        section.content_sha256,
        section.title,
        section.content,
        section.metadata,
    )
    assert result.indexed is False
    assert database.fetch_one("SELECT COUNT(*) AS count FROM entity_mentions")["count"] >= 4
