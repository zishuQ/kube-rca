from __future__ import annotations

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.db.connection import Database
from cloud_diag.provenance.hashing import sha256_text
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.models import Candidate
from cloud_diag.retrieval.terminology import MixedTokenizer


def _incident(section_id: str, title: str, text: str, rank: int) -> Candidate:
    return Candidate(
        id=f"hit-{section_id}",
        section_id=section_id,
        text=text,
        title=title,
        file_source=f"input/{section_id}.yaml",
        language="mixed",
        source_url=f"incident://run/{section_id}.yaml",
        source_anchor=section_id,
        source_tier="incident",
        product="incident",
        product_version="current-input",
        commit_sha="incident-input",
        content_sha256=sha256_text(text),
        retriever="incident",
        query_variant_id="incident",
        rank=rank,
    )


def _official_memory_evidence(database: Database) -> tuple[SourceRegistry, Candidate]:
    content = (
        "A container is not allowed to use more than its memory limit. "
        "If it continues consuming memory beyond that limit, it is terminated and may restart."
    )
    registry = SourceRegistry(database, MixedTokenizer().to_fts)
    persisted = registry.persist(
        SourceDescriptor(
            canonical_url="https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/",
            repository_url="https://github.com/kubernetes/website",
            product="kubernetes",
            language="en",
            product_version="1.31",
            commit_sha="a" * 40,
            license_id="CC-BY-4.0",
            license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
            content_sha256=sha256_text(content),
        ),
        [NormalizedSection(anchor="memory-limit", title="Memory limits", content=content)],
    )
    section = registry.get_section(persisted.section_ids[0])
    assert section is not None
    return registry, Candidate(
        id="hit-memory-doc",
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


async def test_oom_fallback_contains_root_cause_remediation_and_validation(
    database: Database,
) -> None:
    registry, official = _official_memory_evidence(database)
    deployment = _incident(
        "deployment",
        "Deployment/payment-api",
        """apiVersion: apps/v1
kind: Deployment
metadata:
  name: payment-api
  namespace: checkout
spec:
  template:
    spec:
      containers:
      - name: app
        env:
        - name: JAVA_TOOL_OPTIONS
          value: -Xms512m -Xmx768m
        resources:
          requests:
            memory: 256Mi
          limits:
            cpu: "1"
            memory: 512Mi
""",
        1,
    )
    pod = _incident(
        "pod",
        "Pod/payment-api-abc",
        """status:
  containerStatuses:
  - restartCount: 9
    lastState:
      terminated:
        reason: OOMKilled
        exitCode: 137
""",
        2,
    )
    composer = AnswerComposer(CitationValidator(registry), None, 16_000)

    result = await composer.compose(
        "run-oom",
        "payment-api 发布后持续 OOMKilled，如何止血和修复？",
        [deployment, pod, official],
    )

    categories = [claim.category for claim in result.claims]
    assert categories.count("root_cause") == 1
    assert categories.count("action") >= 2
    assert "-Xmx=768m" in result.summary
    assert "memory limit=512Mi" in result.summary
    assert any("rollout undo deployment/payment-api" in claim.text for claim in result.claims)
    assert any("restartCount" in claim.text and "回滚" in claim.text for claim in result.claims)
    assert "GENERATION_DEGRADED" in result.warnings
