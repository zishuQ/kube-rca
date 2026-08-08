from __future__ import annotations

from cloud_diag.answer.citation_validator import CitationValidator, ClaimDraft
from cloud_diag.db.connection import Database
from cloud_diag.provenance.hashing import sha256_text
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.models import Candidate
from cloud_diag.retrieval.terminology import MixedTokenizer


def test_claim_citation_is_resolved_against_immutable_section(database: Database) -> None:
    content = "ReadinessProbe 失败会使 Pod 从 Service endpoints 中移除。"
    registry = SourceRegistry(database, MixedTokenizer().to_fts)
    persisted = registry.persist(
        SourceDescriptor(
            canonical_url="https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/",
            repository_url="https://github.com/kubernetes/website",
            product="kubernetes",
            language="zh-CN",
            product_version="1.31",
            commit_sha="a" * 40,
            license_id="CC-BY-4.0",
            license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
            content_sha256=sha256_text(content),
        ),
        [NormalizedSection(anchor="readiness", title="ReadinessProbe", content=content)],
    )
    section = registry.get_section(persisted.section_ids[0])
    assert section is not None
    evidence = Candidate(
        id="hit",
        section_id=section.id,
        text=section.content,
        title=section.title,
        file_source=section.file_source,
        language=section.language,
        source_url=section.canonical_url,
        source_anchor=section.anchor,
        source_tier="official",
        product=section.product,
        product_version=section.product_version,
        commit_sha=section.commit_sha,
        content_sha256=section.content_sha256,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
        metadata={"license_id": section.license_id},
    )
    result = CitationValidator(registry).validate(
        "run",
        [
            ClaimDraft(
                category="root_cause",
                text="ReadinessProbe 失败会影响流量接入。",
                status="supported",
                confidence=0.9,
                evidence_ids=["E1"],
            ),
            ClaimDraft(
                category="action",
                text="执行未经证据支持的修改。",
                status="supported",
                confidence=0.9,
                evidence_ids=["missing"],
            ),
        ],
        {"E1": evidence},
    )
    assert result.claims[0].status == "supported"
    assert result.citations[0].verified is True
    assert result.citations[0].content_sha256 == sha256_text(content)
    assert result.claims[1].status == "speculation"

