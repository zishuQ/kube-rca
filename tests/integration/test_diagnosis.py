from __future__ import annotations

from pathlib import Path

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.clients.reranker import RerankerClient
from cloud_diag.config import AppSettings, RerankerSettings
from cloud_diag.db.connection import Database
from cloud_diag.diagnosis import DiagnosisRequest, DiagnosisService, IncidentArtifacts
from cloud_diag.ingest.normalizers import default_registry
from cloud_diag.planner.executor import BoundedPlanner
from cloud_diag.planner.policy import PlannerPolicy
from cloud_diag.provenance.hashing import sha256_text
from cloud_diag.provenance.models import NormalizedSection, SourceDescriptor
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.retrieval.bm25 import BM25Retriever
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.models import QueryVariant, RetrievalBundle
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.router import DepthRouter
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard


class EmptyLightRAGRetriever:
    async def search(self, _variant: QueryVariant, _mode: str, _limit: int) -> RetrievalBundle:
        return RetrievalBundle(candidates=[])


async def test_end_to_end_diagnosis_with_bm25_and_verified_citation(
    database: Database, tmp_path: Path
) -> None:
    tokenizer = MixedTokenizer()
    registry = SourceRegistry(database, tokenizer.to_fts)
    content = (
        "CrashLoopBackOff indicates repeated container startup failures. "
        "Inspect container logs and the previous terminated state."
    )
    registry.persist(
        SourceDescriptor(
            canonical_url="https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/",
            repository_url="https://github.com/kubernetes/website",
            product="kubernetes",
            language="en",
            product_version="1.31",
            commit_sha="a" * 40,
            license_id="CC-BY-4.0",
            license_url="https://github.com/kubernetes/website/blob/main/LICENSE",
            content_sha256=sha256_text(content),
        ),
        [
            NormalizedSection(
                anchor="container-restarts", title="Container restarts", content=content
            )
        ],
    )
    guard = TerminologyGuard(
        ["CrashLoopBackOff"], {"容器反复重启": ["CrashLoopBackOff", "container restart"]}
    )
    settings = AppSettings(
        database_path=database.path,
        terminology_path=tmp_path / "unused.yaml",
        reranker=RerankerSettings(base_url=None),
    )
    reranker = RerankerClient(settings.reranker)
    engine = RetrievalEngine(
        BM25Retriever(database, tokenizer),
        EmptyLightRAGRetriever(),  # type: ignore[arg-type]
        reranker,
        registry,
        settings.retrieval,
    )
    service = DiagnosisService(
        database,
        settings,
        default_registry(),
        QueryRewriter(guard, tokenizer),
        DepthRouter(),
        engine,
        BoundedPlanner(PlannerPolicy()),
        AnswerComposer(CitationValidator(registry), None, 16000),
        EvidenceGraphBuilder(),
    )
    result = await service.diagnose(
        DiagnosisRequest(
            question="Pod 一直 CrashLoopBackOff，应该先检查什么？",
            artifacts=IncidentArtifacts(
                events=["reason: BackOff\nmessage: Back-off restarting failed container"]
            ),
            force_depth="fast",
        )
    )
    await reranker.close()
    assert result.route.depth == "fast"
    assert {item.language for item in result.variants}.issuperset({"zh-CN", "en"})
    assert result.answer.citations
    assert all(item.verified for item in result.answer.citations)
    assert result.evidence_graph.nodes
    run = database.fetch_one("SELECT status FROM query_runs WHERE id = ?", (result.run_id,))
    assert run and run["status"] == "completed"
