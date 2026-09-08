from __future__ import annotations

from pathlib import Path

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.clients.lightrag import LightRAGClient
from cloud_diag.clients.reranker import RerankerClient
from cloud_diag.config import AppSettings
from cloud_diag.db.connection import Database
from cloud_diag.db.migrations import upgrade as upgrade_database
from cloud_diag.diagnosis import DiagnosisService
from cloud_diag.ingest.alignment import AlignmentService
from cloud_diag.ingest.chunk_policy import ChunkPolicy
from cloud_diag.ingest.incident_classifier import IncidentClassifier
from cloud_diag.ingest.normalizers import default_registry
from cloud_diag.ingest.service import IngestionService
from cloud_diag.planner.agent import PlannerAgent
from cloud_diag.planner.executor import BoundedPlanner
from cloud_diag.planner.followup import FollowupPlanner
from cloud_diag.planner.grader import EvidenceGrader
from cloud_diag.planner.policy import PlannerPolicy
from cloud_diag.provenance.source_registry import SourceRegistry
from cloud_diag.providers.gateway import ModelGateway
from cloud_diag.retrieval.bm25 import BM25Retriever
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.hyde import HyDEGenerator
from cloud_diag.retrieval.lightrag import LightRAGRetriever
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.router import DepthRouter
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard


class Container:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.database = Database(settings.database_url)
        self.tokenizer = MixedTokenizer()
        terminology_path = settings.terminology_path
        if not terminology_path.is_file():
            terminology_path = Path(__file__).resolve().parent / "resources" / "terminology.yaml"
        self.terminology = TerminologyGuard.load(terminology_path)
        self.lightrag = LightRAGClient(settings.lightrag)
        self.model_gateway = ModelGateway(settings.model_gateway)
        self.reranker_client = RerankerClient(settings.reranker)
        self.registry = SourceRegistry(
            self.database,
            self.tokenizer.normalize_for_search,
        )
        self.normalizers = default_registry()
        rewrite_llm = self.model_gateway.for_role("rewrite")
        hyde_llm = self.model_gateway.for_role("hyde")
        planner_llm = self.model_gateway.for_role("planner")
        grader_llm = self.model_gateway.for_role("grader") or planner_llm
        answer_llm = self.model_gateway.for_role("answer")
        self.rewriter = QueryRewriter(self.terminology, self.tokenizer, rewrite_llm)
        self.hyde = HyDEGenerator(
            self.terminology,
            hyde_llm,
            timeout_ms=settings.retrieval.hyde_timeout_ms,
            max_chars=settings.retrieval.hyde_max_chars,
        )
        self.bm25 = BM25Retriever(self.database, self.tokenizer)
        self.lightrag_retriever = LightRAGRetriever(
            self.lightrag,
            self.registry,
            default_mode=settings.lightrag.default_mode,
        )
        self.retrieval = RetrievalEngine(
            self.bm25,
            self.lightrag_retriever,
            self.reranker_client,
            self.registry,
            settings.retrieval,
            self.hyde,
        )
        self.ingestion = IngestionService(
            self.database,
            self.registry,
            self.normalizers,
            AlignmentService(),
            ChunkPolicy(),
            self.lightrag,
        )
        validator = CitationValidator(self.registry)
        self.composer = AnswerComposer(
            validator,
            answer_llm,
            settings.planner.generation_input_tokens,
        )
        self.diagnosis = DiagnosisService(
            self.database,
            settings,
            self.normalizers,
            self.rewriter,
            DepthRouter(),
            self.retrieval,
            BoundedPlanner(
                PlannerPolicy(),
                PlannerAgent(planner_llm) if planner_llm is not None else None,
            ),
            self.composer,
            EvidenceGraphBuilder(),
            EvidenceGrader(
                grader_llm,
                sufficient_coverage=settings.agentic_rag.sufficient_coverage,
                insufficient_coverage=settings.agentic_rag.insufficient_coverage,
                minimum_relevance=settings.agentic_rag.minimum_relevance,
                tokenizer=self.tokenizer,
                terminology=self.terminology,
            ),
            FollowupPlanner(planner_llm),
            IncidentClassifier(planner_llm),
        )

    async def start(self) -> None:
        # Migrations share the application URL and finish before any request
        # can see the repository. LightRAG capability verification is
        # deliberately fail-closed: graph retrieval never silently degrades
        # to its vector-only/naive mode.
        await upgrade_database(self.database.url)
        capabilities = await self.lightrag.verify_compatibility()
        # ``None`` means the client was explicitly configured not to require
        # the cloud-native extension. That mode has no trustworthy graph
        # readiness signal, so it cannot start the graph-backed planner.
        kg_ready = capabilities is not None and capabilities.graph_ready
        await self.diagnosis.start(kg_ready=kg_ready)

    async def close(self) -> None:
        await self.diagnosis.close()
        await self.lightrag.close()
        await self.model_gateway.close()
        await self.reranker_client.close()
        await self.database.close()
