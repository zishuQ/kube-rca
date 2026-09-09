from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
from test_ingestion_recovery import (
    FakeAlignment,
    FakeLightRAG,
    FakeNormalizers,
    FakeRegistry,
    MemoryDatabase,
    NormalizedSection,
    _service,
    _source,
)
from test_security import _CaptureDB, _CaptureEngine

from cloud_diag.answer.citation_validator import CitationValidator, ClaimDraft
from cloud_diag.answer.oom import (
    compare_heap_and_limit,
    extract_container_facts,
    parse_jvm_xmx,
    parse_kubernetes_quantity,
)
from cloud_diag.config import PlannerSettings
from cloud_diag.diagnosis import DiagnosisRequest, DiagnosisService, IncidentArtifacts
from cloud_diag.ingest.incident_classifier import IncidentClassifier
from cloud_diag.ingest.normalizers import DocumentInput
from cloud_diag.ingest.redaction import redact_question, redact_secrets
from cloud_diag.provenance.hashing import sha256_text
from cloud_diag.retrieval.models import Candidate
from cloud_diag.retrieval.query_budget import bound_internal_query
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard


def _candidate(text: str, *, tier: str = "incident", sid: str = "s1") -> Candidate:
    return Candidate(
        id="h-" + sid,
        section_id=sid,
        text=text,
        title="Pod/app",
        file_source=sid + ".md",
        language="en",
        source_url="https://kubernetes.io/docs/test",
        source_anchor="body",
        source_tier=tier,  # type: ignore[arg-type]
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256=sha256_text(text),
        retriever="incident" if tier == "incident" else "bm25",
        query_variant_id="q1",
        rank=1,
    )


class _Registry:
    def __init__(self, content: str) -> None:
        self.content = content

    async def get_section(self, _sid: str) -> SimpleNamespace:
        return SimpleNamespace(content=self.content, content_sha256=sha256_text(self.content))


def test_r03_quantity_units_preserve_m_vs_M() -> None:
    parsed = {item: parse_kubernetes_quantity(item) for item in ("512M", "1000m", "1Gi")}
    assert parsed["512M"] is not None and parsed["512M"].bytes == 512_000_000
    assert parsed["1000m"] is not None and parsed["1000m"].bytes == 1
    assert parsed["1Gi"] is not None and parsed["1Gi"].bytes == 1073741824
    relation = compare_heap_and_limit(parse_jvm_xmx("-Xmx256m"), parse_kubernetes_quantity("512M"))
    assert relation.status == "less"
    assert parse_kubernetes_quantity("bogus") is None


def test_r04_does_not_merge_same_container_across_pods() -> None:
    pod_a = _candidate(
        "podUID: aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa\ncontainer: app\nJAVA_OPTS: -Xmx2g\n",
        sid="pod-a",
    )
    pod_b = _candidate(
        "podUID: bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb\ncontainer: app\n"
        "limits:\n  memory: 256Mi\nreason: OOMKilled\n",
        sid="pod-b",
    )
    facts = extract_container_facts([("E1", pod_a), ("E2", pod_b)], "")
    assert facts.heap is None or facts.limit is None
    assert facts.pod_uid is None or facts.heap is None


def test_r04_standard_pod_yaml_keeps_heap_and_limit() -> None:
    text = """apiVersion: v1
kind: Pod
metadata:
  name: worker-abc
  uid: aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa
spec:
  containers:
  - name: app
    env:
    - name: JAVA_TOOL_OPTIONS
      value: -Xmx2g
    resources:
      limits:
        memory: 256Mi
status:
  containerStatuses:
  - name: app
    restartCount: 3
    lastState:
      terminated:
        reason: OOMKilled
        exitCode: 137
"""
    facts = extract_container_facts([("E1", _candidate(text))], "")
    assert facts.container == "app"
    assert facts.heap is not None and facts.heap.bytes == 2147483648
    assert facts.limit is not None and facts.limit.bytes == 268435456
    assert facts.reason == "OOMKilled"
    assert facts.exit_code == 137
    assert facts.restart_count == 3


async def test_r01_contradictory_observation_is_not_supported() -> None:
    quote = "OOMKilled was not observed; restartCount: 0."
    result = await CitationValidator(_Registry(quote)).validate(
        "r",
        [
            ClaimDraft(
                category="observation",
                text="OOMKilled 已发生，容器已经重启 100 次。",
                status="supported",
                confidence=0.99,
                evidence_ids=["E1"],
            )
        ],
        {"E1": _candidate(quote)},
    )
    assert result.claims[0].status != "supported"


async def test_r01_copied_quote_does_not_support_added_cause() -> None:
    quote = "Containers have memory limits."
    result = await CitationValidator(_Registry(quote)).validate(
        "r",
        [
            ClaimDraft(
                category="root_cause",
                text=quote + " 因此本次事故已确定是内存不足导致。",
                status="supported",
                confidence=0.99,
                evidence_ids=["E1"],
            )
        ],
        {"E1": _candidate(quote, tier="official")},
    )
    assert result.claims[0].status != "supported"


async def test_r02_json_question_and_multidoc_secrets_are_redacted() -> None:
    sentinel = "REVIEW_JSON_PASSWORD_SENTINEL"
    obj, database, engine = _diagnosis_service()
    request = DiagnosisRequest(
        question="Pod CrashLoopBackOff " + '{"password": "' + sentinel + '"}',
        force_depth="fast",
    )
    result = await obj.diagnose(request)
    dumped = str(database.payloads) + str(engine.queries) + result.model_dump_json()
    assert sentinel not in dumped
    assert sentinel not in redact_question(request.question)
    multi = (
        "kind: Secret\nstringData:\n  credential: REVIEW_MULTI_SECRET\n---\n"
        "kind: ConfigMap\ndata:\n  note: ordinary\n"
    )
    keep = "kind: Secret\nstringData:\n  credential: REVIEW_OOMKilled_SECRET\n"
    assert "REVIEW_MULTI_SECRET" not in redact_secrets(multi)
    assert "ordinary" in redact_secrets(multi)
    assert "REVIEW_OOMKilled_SECRET" not in redact_secrets(keep)


def _diagnosis_service(
    *, classifier: IncidentClassifier | None = None, timeout: int | None = None
) -> tuple[DiagnosisService, _CaptureDB, _CaptureEngine]:
    from cloud_diag.answer.composer import AnswerComposer
    from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
    from cloud_diag.ingest.normalizers import default_registry
    from cloud_diag.retrieval.rewrite import QueryRewriter
    from cloud_diag.retrieval.router import DepthRouter

    database, engine = _CaptureDB(), _CaptureEngine()
    service = DiagnosisService(
        database,  # type: ignore[arg-type]
        SimpleNamespace(
            redact_incident_inputs=True,
            planner=PlannerSettings(fast_timeout_ms=timeout),
            retrieval=SimpleNamespace(model_dump=lambda: {}),
            reranker=SimpleNamespace(model="none"),
            model_gateway=SimpleNamespace(safe_catalog=lambda: {}),
        ),  # type: ignore[arg-type]
        default_registry(),
        QueryRewriter(TerminologyGuard(["CrashLoopBackOff"], {}), MixedTokenizer()),
        DepthRouter(),
        engine,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        AnswerComposer(CitationValidator(object()), None, 4000),  # type: ignore[arg-type]
        EvidenceGraphBuilder(),
        incident_classifier=classifier,
    )
    return service, database, engine


async def test_r05_concurrent_claim_submits_once() -> None:
    remote = FakeLightRAG()
    service = _service(remote)
    job = {
        "id": "j",
        "source_version_id": "sv-1",
        "batch_key": "b",
        "status": "pending",
        "remote_state": "pending",
        "lightrag_track_id": None,
        "file_sources_json": ["a.md"],
    }
    service.database.jobs["j"] = dict(job)  # type: ignore[attr-defined]
    plan = {"items": [("body", "a.md")], "file_sources": ["a.md"], "chunk_policy": {}}
    await asyncio.gather(
        service._advance_job(dict(job), plan),
        service._advance_job(dict(job), plan),
    )
    assert len(remote.calls) == 1


async def test_r06_read_timeout_reconciles_instead_of_failed_repost() -> None:
    class AcceptedThenTimeout(FakeLightRAG):
        def __init__(self) -> None:
            super().__init__()
            self.reconciliations = 0

        async def insert_texts(
            self, texts: list[str], file_sources: list[str], chunking: dict[str, object]
        ):
            response = await super().insert_texts(texts, file_sources, chunking)
            if len(self.calls) == 1:
                raise httpx.ReadTimeout("response lost after acceptance")
            return response

        async def find_document_tracks(self, file_sources: list[str]) -> dict[str, str]:
            self.reconciliations += 1
            return await super().find_document_tracks(file_sources)

    remote = AcceptedThenTimeout()
    service = _service(remote)
    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    source = _source(docs)
    await service.ingest(source, docs)
    after = dict(next(iter(service.database.jobs.values())))  # type: ignore[attr-defined]
    await service.ingest(source, docs)
    assert after["remote_state"] in {"unknown", "unknown_reconciled"}
    assert len(remote.calls) == 1
    assert remote.reconciliations >= 1


async def test_r07_partial_failed_can_retry() -> None:
    remote = FakeLightRAG()
    service = _service(remote)
    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    await service.ingest(_source(docs), docs)
    row = next(iter(service.database.jobs.values()))  # type: ignore[attr-defined]
    row.update(status="partial_failed", remote_state="partial_failed")
    remote.calls.clear()
    await service.ingest(_source(docs), docs)
    assert remote.reprocess_calls == 1 or remote.calls


async def test_r08_classifier_keeps_remainder_and_existing_attachments() -> None:
    raw = "为什么启动失败？\nERROR startup failed\nreason: OOMKilled\nexitCode: 137"

    class PartialLLM:
        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            return {
                "question": "为什么启动失败？",
                "logs": ["ERROR startup failed"],
                "yaml": [],
                "events": [],
            }

    classified = await IncidentClassifier(PartialLLM()).classify(raw)
    dumped = classified.model_dump_json()
    assert "OOMKilled" in dumped and "137" in dumped
    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(PartialLLM()))
    prepared = await service._prepare_request(
        DiagnosisRequest(
            question="为什么启动失败？",
            raw_input=raw,
            artifacts=IncidentArtifacts(logs=["IMPORTANT_EXISTING_ATTACHMENT"]),
        )
    )
    assert "IMPORTANT_EXISTING_ATTACHMENT" in str(prepared.artifacts)
    assert "OOMKilled" in str(prepared.artifacts)


async def test_r09_same_raw_input_keeps_resume_hash() -> None:
    raw = "为什么失败？\nERROR startup failed\nreason: OOMKilled"

    class VariableClassifierLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            self.calls += 1
            return {
                "question": "为什么失败？",
                "logs": [raw] if self.calls == 1 else [],
                "yaml": [],
                "events": [] if self.calls == 1 else [raw],
            }

    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(VariableClassifierLLM()))
    request = DiagnosisRequest(question="为什么失败？", raw_input=raw, force_depth="deep")
    first = await service._prepare_request(request)
    second = await service._prepare_request(request)
    assert service._input_hash(first) == service._input_hash(second)


async def test_r10_classifier_is_inside_fast_deadline() -> None:
    class SlowClassifierLLM:
        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            await asyncio.sleep(0.8)
            return {"question": "为什么失败？", "logs": [], "yaml": [], "events": []}

    service, _, _ = _diagnosis_service(
        classifier=IncidentClassifier(SlowClassifierLLM()), timeout=500
    )
    started = asyncio.get_running_loop().time()
    result = await service.diagnose(
        DiagnosisRequest(question="为什么失败？", raw_input="为什么失败？", force_depth="fast")
    )
    elapsed_ms = round((asyncio.get_running_loop().time() - started) * 1000)
    assert elapsed_ms < 800
    assert result.elapsed_ms < 800


def test_r11_protected_tail_terms_are_kept() -> None:
    query = (
        " ".join(f"padding{i:04}" for i in range(800))
        + " CrashLoopBackOff api-worker-z 1.31 -Xmx256m"
    )
    bounded = bound_internal_query(
        query, guard=TerminologyGuard(["CrashLoopBackOff"], {}), tokenizer=MixedTokenizer()
    )
    assert len(bounded) <= 4000
    assert "CrashLoopBackOff" in bounded
    assert "api-worker-z" in bounded
    assert "1.31" in bounded
    assert "-Xmx256m" in bounded


async def test_r12_ingest_wrapper_is_citable() -> None:
    body = "A container with a memory limit can be terminated when that limit is exceeded."
    remote = FakeLightRAG()
    service = _service(remote)
    sections = [NormalizedSection(anchor="a", title="Memory", content=body)]
    plans = service._plan_batches("sv", sections, ["markdown"], ["section-source.md"])
    submitted = next(iter(plans.values()))["items"][0][0]
    doc = _candidate(submitted, tier="official").model_copy(
        update={"content_sha256": sha256_text(body)}
    )
    result = await CitationValidator(_Registry(body)).validate(
        "r",
        [
            ClaimDraft(
                category="observation",
                text=body,
                status="supported",
                evidence_ids=["E1"],
            )
        ],
        {"E1": doc},
    )
    assert result.citations
    assert result.citations[0].quote_located is True


async def test_r06_importer_does_not_report_complete_when_submit_fails() -> None:
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "importer_fixture", root / "scripts/import_official_corpus.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class DB(MemoryDatabase):
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            super().__init__()

        async def close(self) -> None:
            return None

    class Remote(FakeLightRAG):
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            super().__init__()

        async def document_status_counts(self) -> dict[str, int]:
            return {}

        async def verify_compatibility(self) -> None:
            return None

        async def insert_texts(self, *args: object, **kwargs: object):
            raise httpx.ConnectError("test remote unavailable")

        async def close(self) -> None:
            return None

    class Reg(FakeRegistry):
        def __init__(self, *args: object) -> None:
            return None

    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    module.load_manifest = lambda _p: []
    module.select_records = lambda _records, _args: [
        {"document_id": "d1", "source_path": "a.md"}
    ]
    module.upgrade_database = lambda *_a, **_k: asyncio.sleep(0)
    module.Database = DB
    module.LightRAGClient = Remote
    module.SourceRegistry = Reg
    module.default_registry = lambda: FakeNormalizers()
    module.AlignmentService = FakeAlignment
    module._pair_alignment = lambda *_a, **_k: {}
    module._verified_content = lambda *_a, **_k: "body"
    module._source_descriptor = lambda *_a, **_k: _source(docs)
    args = SimpleNamespace(
        corpus_dir=root / "corpus",
        database_url="postgresql://test/test",
        lightrag_url="http://test.invalid",
        api_key="test",
        wait=True,
        wait_timeout=1,
        poll_seconds=0.1,
        progress_every=1,
    )
    result = await module.run(args)
    assert result["complete"] is False
    assert result["tracks"] == 0
