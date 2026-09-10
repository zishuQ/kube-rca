from __future__ import annotations

import asyncio
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from test_ingestion_recovery import FakeLightRAG, _service, _source
from test_rereview_regressions import _candidate, _diagnosis_service, _Registry

from cloud_diag.answer.citation_validator import CitationValidator, ClaimDraft
from cloud_diag.answer.composer import _oom_fallback
from cloud_diag.answer.oom import extract_container_facts, parse_kubernetes_quantity
from cloud_diag.diagnosis import DiagnosisRequest, IncidentArtifacts
from cloud_diag.ingest.incident_classifier import IncidentClassifier
from cloud_diag.ingest.normalizers import DocumentInput
from cloud_diag.ingest.redaction import redact_secrets
from cloud_diag.planner.events import AgentRun


@pytest.mark.parametrize(
    "quote,claim,category",
    [
        (
            "If the memory limit is exceeded, the container is OOMKilled.",
            "the container is OOMKilled.",
            "observation",
        ),
        (
            "Do not run kubectl delete namespace production.",
            "kubectl delete namespace production.",
            "action",
        ),
        ("Only Pod A is OOMKilled.", "Pod A is OOMKilled.", "observation"),
    ],
)
async def test_t01_substrings_cannot_drop_qualifiers(quote, claim, category):
    answer = await CitationValidator(_Registry(quote)).validate(
        "run",
        [ClaimDraft(category=category, text=claim, status="supported", evidence_ids=["E1"])],
        {"E1": _candidate(quote, tier="official")},
    )
    assert answer.claims[0].status != "supported"


@pytest.mark.parametrize(
    "quote",
    [
        "If the memory limit is exceeded, the container is OOMKilled.",
        "Do not run kubectl delete namespace production.",
    ],
)
async def test_t01_complete_qualified_statement_remains_citable(quote):
    answer = await CitationValidator(_Registry(quote)).validate(
        "run",
        [ClaimDraft(category="observation", text=quote, status="supported", evidence_ids=["E1"])],
        {"E1": _candidate(quote, tier="official")},
    )
    assert answer.claims[0].status == "supported"


@pytest.mark.parametrize(
    "text",
    [
        "检查：\n```yaml\nkind: Secret\nstringData:\n  credential: TEST_PRIVATE_VALUE\n```",
        json.dumps({"message": 'request {"password":"TEST_PRIVATE_VALUE"}'}),
        'prefix {"one":{"two":{"password":"TEST_PRIVATE_VALUE"}}}',
    ],
)
async def test_t02_wrapped_secrets_do_not_reach_sinks(text):
    service, database, engine = _diagnosis_service()
    result = await service.diagnose(DiagnosisRequest(question=text, force_depth="fast"))
    assert "TEST_PRIVATE_VALUE" not in str(database.payloads)
    assert "TEST_PRIVATE_VALUE" not in str(engine.queries)
    assert "TEST_PRIVATE_VALUE" not in result.model_dump_json()


def test_t02_redaction_preserves_json_shape_and_is_bounded():
    original = [{"message": 'body {"password":"TEST_PRIVATE_VALUE"}'}]
    redacted = redact_secrets(json.dumps(original))
    decoded = json.loads(redacted)
    assert isinstance(decoded, list) and len(decoded) == 1
    nested = json.loads(decoded[0]["message"].removeprefix("body "))
    assert nested["password"] == "[REDACTED]"
    assert redact_secrets(redacted) == redacted
    cycle = yaml.safe_load(redact_secrets("root: &root\n  child: *root\n"))
    assert cycle["root"]["child"] == "[REDACTED]"


def test_t02_yaml_alias_expansion_has_a_work_budget():
    value = "leaf"
    for _ in range(20):
        value = [value, value]
    original = yaml.safe_dump({"tree": value})
    redacted = redact_secrets(original)
    assert "[REDACTED]" in redacted
    assert len(redacted) < 500_000


def _pod(name="worker", namespace="default", *, uid=None, heap=None, limit=None):
    container = {"name": "app"}
    if heap:
        container["env"] = [{"name": "JAVA_TOOL_OPTIONS", "value": heap}]
    if limit:
        container["resources"] = {"limits": {"memory": limit}}
    metadata = {"name": name, "namespace": namespace}
    if uid:
        metadata["uid"] = uid
    return yaml.safe_dump(
        {"kind": "Pod", "metadata": metadata, "spec": {"containers": [container]}}, sort_keys=False
    )


def test_t03_no_uid_does_not_make_different_pods_identical():
    items = [
        ("E1", _candidate(_pod("a", "team-a", heap="-Xmx2g"))),
        ("E2", _candidate(_pod("b", "team-b", limit="256Mi"))),
    ]
    facts = extract_container_facts(items, "")
    assert facts.heap is None and facts.limit is None


@pytest.mark.parametrize("uid", [None, "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"])
def test_t03_same_resource_merges_all_provenance(uid):
    items = [
        ("E1", _candidate(_pod(uid=uid, heap="-Xmx2g"))),
        ("E2", _candidate(_pod(uid=uid, limit="256Mi"))),
    ]
    facts = extract_container_facts(items, "")
    assert facts.heap and facts.limit
    assert facts.source_ids == ["E1", "E2"]


def test_t03_conflicting_snapshots_are_not_silently_merged():
    facts = extract_container_facts(
        [
            ("E1", _candidate(_pod(heap="-Xmx2g"))),
            ("E2", _candidate(_pod(heap="-Xmx1g", limit="256Mi"))),
        ],
        "",
    )
    assert facts.heap is None


def test_t03_composed_cause_keeps_both_fact_sources():
    items = [
        ("E1", _candidate(_pod(heap="-Xmx2g"))),
        ("E2", _candidate(_pod(limit="256Mi"))),
    ]
    drafts = _oom_fallback("OOMKilled", items, [])
    cause = next(item for item in drafts if item.category == "root_cause")
    assert {"E1", "E2"} <= set(cause.evidence_ids)


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.RemoteProtocolError, ValueError])
async def test_t04_ambiguous_post_and_unavailable_reconciliation_never_repost(error):
    class Remote(FakeLightRAG):
        async def insert_texts(self, *args, **kwargs):
            await super().insert_texts(*args, **kwargs)
            raise error("response lost or malformed")

        async def find_document_tracks(self, sources):
            raise httpx.ConnectError("reconciliation unavailable")

    remote = Remote()
    service = _service(remote)
    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    await service.ingest(_source(docs), docs)
    await service.ingest(_source(docs), docs)
    assert len(remote.calls) == 1
    assert next(iter(service.database.jobs.values()))["remote_state"] == "unknown"


def _pending(service):
    job = dict(
        id="job",
        status="pending",
        remote_state="pending",
        lightrag_track_id=None,
        file_sources_json=["a.md"],
    )
    service.database.jobs["job"] = dict(job)
    return job


async def test_t04_expired_pre_post_claim_is_recoverable_and_old_owner_is_fenced():
    remote = FakeLightRAG()
    service = _service(remote)
    original = await service._claim_job(_pending(service), "dead-owner")
    row = service.database.jobs["job"]
    assert row["remote_state"] == "claimed"
    row["lease_expires_at"] = datetime.now(UTC) - timedelta(seconds=1)
    replacement = await service._claim_job(dict(row), "new-owner")
    assert replacement is not None
    assert await service._begin_submission(original) is None
    await service._mark_job(original, status="failed", remote_state="failed", track_id=None)
    assert row["claim_owner"] == "new-owner"
    row["lease_expires_at"] = datetime.now(UTC) - timedelta(seconds=1)
    plan = dict(items=[("body", "a.md")], file_sources=["a.md"], chunk_policy={})
    result = await service._advance_job(dict(row), plan)
    assert result["remote_state"] == "submitted" and len(remote.calls) == 1


async def test_t04_expired_network_phase_requires_reconciliation():
    remote = FakeLightRAG()
    service = _service(remote)
    claim = await service._claim_job(_pending(service), "dead-owner")
    await service._begin_submission(claim)
    row = service.database.jobs["job"]
    row["lease_expires_at"] = datetime.now(UTC) - timedelta(seconds=1)
    plan = dict(items=[("body", "a.md")], file_sources=["a.md"], chunk_policy={})
    result = await service._advance_job(dict(row), plan)
    assert result["remote_state"] == "unknown" and not remote.calls
    remote.tracks["a.md"] = "accepted-track"
    result = await service._advance_job(result, plan)
    assert result["lightrag_track_id"] == "accepted-track" and not remote.calls


class _Events:
    def __init__(self):
        self.records = {}

    async def create(self, run_id, input_hash, graph_version, *, request_snapshot=None):
        self.records.setdefault(
            run_id,
            AgentRun(
                run_id=run_id,
                input_hash=input_hash,
                graph_version=graph_version,
                status="created",
                last_event_sequence=0,
                request_snapshot=request_snapshot,
            ),
        )

    async def get(self, run_id):
        return self.records.get(run_id)

    async def acquire(self, *_):
        return True


async def test_t05_resume_reuses_snapshot_and_rejects_changed_explicit_input():
    class LLM:
        calls = 0

        async def generate_json(self, *_):
            self.calls += 1
            return {"question": "为什么失败？", "logs": ["ERROR failed"]}

    llm = LLM()
    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(llm))
    service.settings.agentic_rag = SimpleNamespace(graph_version="test")
    service.start = AsyncMock()
    service.events = _Events()
    service._background_deep = AsyncMock()
    request = DiagnosisRequest(
        question="为什么失败？",
        raw_input="为什么失败？\nERROR failed",
        artifacts=IncidentArtifacts(logs=["reason: Error", "password=TEST_PRIVATE_VALUE"]),
    )
    run_id = await service.start_stream(request)
    await asyncio.gather(*service._background_tasks.values())
    snapshot = service.events.records[run_id].request_snapshot
    assert "TEST_PRIVATE_VALUE" not in str(snapshot)
    service.events.records[run_id].status = "interrupted"
    await service.resume_stream(run_id, request)
    await asyncio.gather(*service._background_tasks.values())
    assert llm.calls == 1
    resumed = service._background_deep.call_args.args[0]
    assert resumed.model_dump(mode="json") == snapshot
    changed = request.model_copy(
        update={"artifacts": IncidentArtifacts(logs=["reason: OOMKilled"])}
    )
    with pytest.raises(ValueError, match="INPUT_HASH_MISMATCH"):
        await service.resume_stream(run_id, changed)
    changed_question = request.model_copy(update={"question": "另一个问题"})
    with pytest.raises(ValueError, match="INPUT_HASH_MISMATCH"):
        await service.resume_stream(run_id, changed_question)


async def test_t06_partial_yaml_classification_keeps_field_binding():
    class LLM:
        async def generate_json(self, *_):
            return {"question": "kind: Pod", "yaml": ["512Mi"]}

    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(LLM()))
    raw = _pod(heap="-Xmx2g", limit="512Mi")
    prepared = await service._prepare_request(
        DiagnosisRequest(question="请检查配置", raw_input=raw)
    )
    candidates, _, _ = service._incident_evidence("run", prepared.artifacts)
    facts = extract_container_facts([(f"E{i}", c) for i, c in enumerate(candidates)], "")
    assert facts.limit and facts.limit.bytes == 536870912
    assert facts.heap and facts.heap.bytes == 2147483648


async def test_t06_ten_explicit_attachments_plus_classified_input_remain_valid():
    service, _, _ = _diagnosis_service()
    request = DiagnosisRequest(
        question="为什么失败？",
        raw_input="ERROR new failure",
        force_depth="fast",
        artifacts=IncidentArtifacts(logs=[f"existing line {i}" for i in range(10)]),
    )
    prepared = await service._prepare_request(request)
    assert len(request.artifacts.logs) == 10  # Public limit remains unchanged.
    assert len(prepared.artifacts.logs) == 11  # Internal inputs retain block boundaries.
    assert all(f"existing line {i}" in str(prepared.artifacts) for i in range(10))
    assert "ERROR new failure" in str(prepared.artifacts)
    assert (await service.diagnose(request)).run_id


async def test_t07_stream_classifier_is_cancelled_before_deep_deadline():
    cancelled = asyncio.Event()

    class LLM:
        async def generate_json(self, *_):
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()

    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(LLM()))
    service.settings.planner.deep_timeout_ms = 2000
    service.settings.agentic_rag = SimpleNamespace(graph_version="test")
    service.start = AsyncMock()
    service.events = _Events()
    service._background_deep = AsyncMock()
    start = asyncio.get_running_loop().time()
    await service.start_stream(DiagnosisRequest(question="为什么失败？", raw_input="为什么失败？"))
    await asyncio.gather(*service._background_tasks.values())
    assert cancelled.is_set()
    assert asyncio.get_running_loop().time() - start < 2.5
    assert service._background_deep.call_args.kwargs["budget"].elapsed_ms >= 1900


async def test_t07_deep_graph_obeys_remaining_entry_budget():
    service, _, _ = _diagnosis_service()
    service.settings.agentic_rag = SimpleNamespace(graph_version="test")
    service.start = AsyncMock()
    service.events = _Events()
    service.events.fail = AsyncMock()
    service.events.emit = AsyncMock()
    service.deep_graph = SimpleNamespace(run=AsyncMock(side_effect=lambda *a, **k: None))

    async def slow_graph(*args, **kwargs):
        await asyncio.sleep(10)

    service.deep_graph.run = slow_graph
    request = await service._prepare_request(
        DiagnosisRequest(question="为什么失败？", force_depth="deep")
    )
    from cloud_diag.retrieval.router import RouteDecision

    budget = service._budget("deep")
    budget.max_elapsed_ms = 2000
    budget.started -= 1.95
    with pytest.raises(TimeoutError):
        await service._diagnose_deep(
            request,
            "run",
            RouteDecision(depth="deep", reason_codes=[]),
            "为什么失败？",
            [],
            [],
            [],
            budget=budget,
        )
    service.events.fail.assert_awaited_once_with("run", "EXECUTION_TIMEOUT", interrupted=True)


async def test_t07_expired_stream_budget_emits_terminal_event_before_graph_start():
    service, _, _ = _diagnosis_service()
    service.events.fail = AsyncMock()
    service.events.emit = AsyncMock()
    budget = service._budget("deep")
    budget.max_elapsed_ms = 2000
    budget.started -= 3
    from cloud_diag.retrieval.router import RouteDecision

    await service._background_deep(
        DiagnosisRequest(question="为什么失败？"),
        "run",
        RouteDecision(depth="deep", reason_codes=[]),
        "为什么失败？",
        [],
        [],
        resume=False,
        budget=budget,
    )
    service.events.fail.assert_awaited_once_with("run", "EXECUTION_TIMEOUT", interrupted=True)
    assert service.events.emit.call_args.args[1] == "run.failed"


async def test_t08_cli_ignores_unrelated_failed_jobs(monkeypatch):
    import test_ingestion_recovery as fixture

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "review_cli", root / "scripts/import_official_corpus.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class DB(fixture.MemoryDatabase):
        def __init__(self, *_):
            super().__init__()
            self.jobs["other"] = dict(
                id="other",
                batch_key="other",
                source_version_id="other",
                status="failed",
                remote_state="failed",
                lightrag_track_id=None,
            )

        async def close(self):
            pass

    class Remote(FakeLightRAG):
        def __init__(self, *_):
            super().__init__()

        async def close(self):
            pass

        async def verify_compatibility(self):
            pass

        async def document_status_counts(self):
            return {}

    class Registry(fixture.FakeRegistry):
        def __init__(self, *_):
            pass

    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    replacements = {
        "Database": DB,
        "LightRAGClient": Remote,
        "SourceRegistry": Registry,
        "load_manifest": lambda _: [],
        "select_records": lambda *_: [dict(document_id="d1", source_path="a.md")],
        "upgrade_database": AsyncMock(),
        "default_registry": lambda: fixture.FakeNormalizers(),
        "AlignmentService": fixture.FakeAlignment,
        "_pair_alignment": lambda *_: {},
        "_verified_content": lambda *_: "body",
        "_source_descriptor": lambda *_: _source(docs),
        "_wait_for_tracks": AsyncMock(),
    }
    for name, value in replacements.items():
        monkeypatch.setattr(module, name, value)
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
    assert result["complete"] is True and result["unfinished_jobs"] == 0
    module._wait_for_tracks.assert_awaited_once()


def test_t09_pod_name_is_not_a_deployment_target():
    actions = _oom_fallback(
        "OOMKilled", [("E1", _candidate(_pod("worker-abc", limit="256Mi")))], []
    )
    text = "\n".join(item.text for item in actions)
    assert "rollout undo deployment/worker-abc" not in text
    assert "ownerReferences" in text


@pytest.mark.parametrize(
    "value", ["1e999999999M", "1e999999999", "9E99", "99999999999999999999999Gi", "nope"]
)
def test_t10_invalid_quantities_return_unknown(value):
    assert parse_kubernetes_quantity(value) is None


@pytest.mark.parametrize(
    "value,expected", [("512M", 512000000), ("1000m", 1), ("500m", 1), ("1e3", 1000)]
)
def test_t10_normal_quantities_and_positive_fraction_rounding(value, expected):
    parsed = parse_kubernetes_quantity(value)
    assert parsed and parsed.bytes == expected
