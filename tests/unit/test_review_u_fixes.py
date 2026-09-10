from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import TypedDict
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from test_ingestion_recovery import FakeLightRAG, _service, _source
from test_rereview_regressions import _candidate, _diagnosis_service
from test_review_fixes import _Events, _pod

from cloud_diag.answer.composer import _oom_fallback
from cloud_diag.answer.oom import extract_container_facts
from cloud_diag.api import routes_ingest
from cloud_diag.diagnosis import DiagnosisRequest, DiagnosisSnapshot, IncidentArtifacts
from cloud_diag.ingest.incident_classifier import IncidentClassifier
from cloud_diag.ingest.normalizers import DocumentInput
from cloud_diag.ingest.redaction import redact_secrets
from cloud_diag.planner.agentic_graph import DeepAgenticGraph


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("fence,closing", [("```", "```"), ("~~~", "~~~~"), ("```", "")])
async def test_u01_fenced_secret_redaction_across_newlines(newline, fence, closing):
    text = newline.join(
        [
            "请检查：",
            f"  {fence}yaml",
            "kind: Secret",
            "stringData:",
            "  connection: TEST_WINDOWS_PRIVATE",
            "metadata:",
            "  name: keep-me",
            closing,
        ]
    )
    safe = redact_secrets(text)
    assert "TEST_WINDOWS_PRIVATE" not in safe
    assert "keep-me" in safe
    assert redact_secrets(safe) == safe
    service, database, engine = _diagnosis_service()
    result = await service.diagnose(DiagnosisRequest(question=text, force_depth="fast"))
    assert "TEST_WINDOWS_PRIVATE" not in str(database.payloads)
    assert "TEST_WINDOWS_PRIVATE" not in str(engine.queries)
    assert "TEST_WINDOWS_PRIVATE" not in result.model_dump_json()


@pytest.mark.parametrize("entry", ["raw_input", "logs", "yaml"])
async def test_u01_all_material_entries_are_redacted_before_classification(entry):
    text = (
        "请检查：\r\n```yaml\r\nkind: Secret\r\nstringData:\r\n"
        "  connection: TEST_PRIVATE\r\n```\r\n"
    )
    llm = SimpleNamespace(generate_json=AsyncMock(return_value={}))
    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(llm))
    kwargs = (
        {"raw_input": text}
        if entry == "raw_input"
        else {"artifacts": IncidentArtifacts(**{entry: [text]})}
    )
    prepared = await service._prepare_request(DiagnosisRequest(question="请诊断", **kwargs))
    assert "TEST_PRIVATE" not in prepared.model_dump_json()
    assert "TEST_PRIVATE" not in str(llm.generate_json.call_args_list)


def _stream_service():
    service, _, _ = _diagnosis_service()
    service.settings.agentic_rag = SimpleNamespace(graph_version="test-v4", recursion_limit=20)
    service.start = AsyncMock()
    service.events = _Events()
    service._background_deep = AsyncMock()
    return service


@pytest.mark.parametrize("length", [22_006, 2_000_000])
@pytest.mark.parametrize("timeout", [False, True])
async def test_u02_long_raw_roundtrips_and_resumes_without_reclassification(length, timeout):
    service = _stream_service()
    if timeout:
        service.incident_classifier = IncidentClassifier(
            SimpleNamespace(generate_json=AsyncMock(side_effect=TimeoutError))
        )
    raw = "ERROR " + "x" * (length - 6)
    request = DiagnosisRequest(question="为什么失败？", raw_input=raw)
    run_id = await service.start_stream(request)
    await asyncio.gather(*service._background_tasks.values())
    record = service.events.records[run_id]
    snapshot = DiagnosisSnapshot.model_validate(record.request_snapshot)
    assert snapshot.question == request.question
    assert raw in snapshot.artifacts.logs
    record.status = "interrupted"
    service.incident_classifier.classify = AsyncMock(side_effect=AssertionError("reclassified"))
    await service.resume_stream(run_id, request)
    await asyncio.gather(*service._background_tasks.values())
    resumed = service._background_deep.call_args.args[0]
    assert resumed.model_dump(mode="json") == record.request_snapshot


async def test_u02_redaction_expansion_is_valid_internal_snapshot():
    # The public request is valid, but replacing short tokens grows the string.
    question = "\n".join("password=x" for _ in range(1600))
    request = DiagnosisRequest(question=question)
    service, _, _ = _diagnosis_service()
    prepared = await service._prepare_request(request)
    assert len(prepared.question) > 20_000
    snapshot = DiagnosisSnapshot.model_validate(prepared.model_dump(mode="json"))
    assert snapshot.question == prepared.question
    with pytest.raises(ValidationError):
        DiagnosisRequest(question="x" * 20_001)
    with pytest.raises(ValidationError):
        IncidentArtifacts(yaml=["kind: Pod"] * 11)


async def test_u02_classified_question_material_is_not_lost():
    raw = "没有错误但请求卡住了\nERROR context"
    llm = SimpleNamespace(
        generate_json=AsyncMock(
            return_value={
                "question": "没有错误但请求卡住了",
                "logs": ["ERROR context"],
            }
        )
    )
    service, _, _ = _diagnosis_service(classifier=IncidentClassifier(llm))
    prepared = await service._prepare_request(DiagnosisRequest(question="请诊断", raw_input=raw))
    assert prepared.question == "请诊断"
    assert "没有错误但请求卡住了" in prepared.artifacts.logs


class _State(TypedDict):
    run_id: str
    result: dict


def _adapter(builder):
    adapter = object.__new__(DeepAgenticGraph)
    adapter.settings = SimpleNamespace(graph_version="test-v4", recursion_limit=20)
    adapter.graph = builder.compile(checkpointer=InMemorySaver())
    return adapter


async def test_u03_resume_without_checkpoint_starts_and_completed_resume_does_not_replay():
    called = []
    builder = StateGraph(_State)

    def finish(state):
        called.append(state["run_id"])
        return {"result": {"ok": True}}

    builder.add_node("finish", finish)
    builder.add_edge(START, "finish")
    builder.add_edge("finish", END)
    adapter = _adapter(builder)
    first = await adapter.run({"run_id": "no-checkpoint"}, {}, resume=True)
    second = await adapter.run({"run_id": "no-checkpoint"}, {}, resume=True)
    assert first["result"] == second["result"] == {"ok": True}
    assert called == ["no-checkpoint"]


async def test_u03_resume_with_checkpoint_does_not_replay_completed_node():
    called = []
    builder = StateGraph(_State)

    def before(state):
        called.append("before")
        return {"result": {"stage": "before"}}

    def after(state):
        called.append("after")
        if called.count("after") == 1:
            raise TimeoutError("interrupted after checkpoint")
        return {"result": {"stage": "after"}}

    builder.add_node("before", before)
    builder.add_node("after", after)
    builder.add_edge(START, "before")
    builder.add_edge("before", "after")
    builder.add_edge("after", END)
    adapter = _adapter(builder)
    with pytest.raises(TimeoutError):
        await adapter.run({"run_id": "interrupted"}, {})
    result = await adapter.run({"run_id": "interrupted"}, {}, resume=True)
    assert result["result"] == {"stage": "after"}
    assert called == ["before", "after", "after"]


async def test_u03_entry_timeout_then_service_resume_completes():
    service = _stream_service()
    # Produce a valid result without involving a real model or PostgreSQL.
    fast, _, _ = _diagnosis_service()
    expected = await fast.diagnose(DiagnosisRequest(question="为什么失败？", force_depth="fast"))

    class Events(_Events):
        emitted = []

        async def fail(self, run_id, code, *, interrupted=False):
            record = self.records[run_id]
            record.status = "interrupted" if interrupted else "failed"
            record.error_code = code

        async def emit(self, run_id, kind, payload):
            self.emitted.append((kind, payload))

        async def complete(self, run_id, result):
            self.records[run_id].status = "completed"

    service.events = Events()
    builder = StateGraph(_State)
    builder.add_node(
        "finish",
        lambda state: {
            "result": {
                **expected.model_dump(mode="json"),
                "run_id": state["run_id"],
            }
        },
    )
    builder.add_edge(START, "finish")
    builder.add_edge("finish", END)
    service.deep_graph = _adapter(builder)
    background = type(service)._background_deep.__get__(service)

    async def delayed(*args, **kwargs):
        kwargs["budget"].started -= 60
        await background(*args, **kwargs)

    service._background_deep = delayed
    request = DiagnosisRequest(question="为什么失败？")
    run_id = await service.start_stream(request)
    await asyncio.gather(*service._background_tasks.values())
    assert service.events.emitted[-1][1]["recoverable"] is True
    assert service.events.records[run_id].status == "interrupted"
    service._background_deep = background
    await service.resume_stream(run_id, request)
    await asyncio.gather(*service._background_tasks.values())
    assert service.events.records[run_id].status == "completed"


@pytest.mark.parametrize(
    "current,previous,reason,exit_code",
    [
        (
            {"terminated": {"reason": "OOMKilled", "exitCode": 137}},
            {"reason": "Completed", "exitCode": 0},
            "OOMKilled",
            137,
        ),
        (
            {"terminated": {"reason": "Completed", "exitCode": 0}},
            {"reason": "OOMKilled", "exitCode": 137},
            "Completed",
            0,
        ),
        ({"running": {}}, {"reason": "OOMKilled", "exitCode": 137}, "OOMKilled", 137),
        ({"waiting": {}}, {"reason": "OOMKilled", "exitCode": 137}, "OOMKilled", 137),
        (
            {"terminated": {"reason": "OOMKilled"}},
            {"reason": "Completed", "exitCode": 0},
            "OOMKilled",
            None,
        ),
        ({"terminated": {"exitCode": 137}}, {"reason": "Completed", "exitCode": 0}, None, 137),
    ],
)
def test_u04_termination_fields_come_from_one_record(current, previous, reason, exit_code):
    pod = yaml.safe_load(_pod(heap="-Xmx2g", limit="256Mi"))
    pod["status"] = {
        "containerStatuses": [
            {
                "name": "app",
                "state": current,
                "lastState": {"terminated": previous},
            }
        ]
    }
    items = [("E1", _candidate(yaml.safe_dump(pod)))]
    facts = extract_container_facts(items, "")
    assert (facts.reason, facts.exit_code) == (reason, exit_code)
    if reason == "OOMKilled":
        observation = _oom_fallback("OOMKilled", items, [])[0].text
        assert "reason=Completed" not in observation


async def test_u05_new_raw_keeps_own_document_and_reaches_answer_with_omission_warning():
    old = [_pod(name=f"old-{i}") for i in range(9)]
    old.append("\n---\n".join(_pod(name=f"batch-{i}") for i in range(20)))
    raw = _pod(name="new-raw-critical", limit="512Mi")
    service, _, _ = _diagnosis_service()
    request = DiagnosisRequest(
        question="请检查配置",
        raw_input=raw,
        artifacts=IncidentArtifacts(yaml=old),
        force_depth="fast",
    )
    prepared = await service._prepare_request(request)
    assert len(prepared.artifacts.yaml) == 11
    assert yaml.safe_load(prepared.artifacts.yaml[0]) == yaml.safe_load(raw)
    candidates, _, _ = service._incident_evidence("run", prepared.artifacts)
    assert any("new-raw-critical" in item.text for item in candidates)
    coverage = candidates[0].metadata["incident_selection"]
    assert coverage["total_sections"] == 30
    assert coverage["selected_sections"] == 20
    assert coverage["omitted_sections"] == sum(coverage["omitted_by_source"].values()) == 10
    result = await service.diagnose(request)
    assert result.answer.degraded
    assert any(
        warning.startswith("INCIDENT_EVIDENCE_TRUNCATED") for warning in result.answer.warnings
    )
    extractive = await service.composer.compose_extractive("run", "请检查配置", candidates)
    assert any(warning.startswith("INCIDENT_EVIDENCE_TRUNCATED") for warning in extractive.warnings)


def test_u05_fault_section_after_twenty_and_mixed_kinds_are_covered():
    service, _, _ = _diagnosis_service()
    pod = yaml.safe_load(_pod(name="last-fault"))
    pod["status"] = {
        "containerStatuses": [
            {
                "name": "app",
                "state": {"terminated": {"reason": "OOMKilled", "exitCode": 137}},
            }
        ]
    }
    documents = [_pod(name=f"ordinary-{i}") for i in range(21)] + [yaml.safe_dump(pod)]
    event = "kind: Event\nreason: FailedScheduling\ninvolvedObject:\n  name: critical-event\n"
    for ordered in [documents, list(reversed(documents))]:
        candidates, _, clues = service._incident_evidence(
            "run",
            IncidentArtifacts(
                logs=[f"log {i}" for i in range(10)],
                yaml=["\n---\n".join(ordered)],
                events=[event],
            ),
        )
        assert {"logs", "kubernetes_yaml", "events"} <= {c.metadata["kind"] for c in candidates}
        assert any("last-fault" in c.text for c in candidates)
        assert "OOMKilled" in clues


async def test_u05_maximum_yaml_blocks_are_not_merged_past_document_limit():
    service, _, _ = _diagnosis_service()
    old = [_pod(name=f"old-{i}") for i in range(9)]
    old.append("\n---\n".join(_pod(name=f"batch-{i}") for i in range(200)))
    prepared = await service._prepare_request(
        DiagnosisRequest(question="请检查", raw_input=_pod(), artifacts=IncidentArtifacts(yaml=old))
    )
    candidates, _, _ = service._incident_evidence("run", prepared.artifacts)
    assert candidates[0].metadata["incident_selection"]["total_sections"] == 210


@pytest.mark.parametrize(
    "error", [httpx.ReadError, httpx.ReadTimeout, httpx.RemoteProtocolError, ValueError]
)
async def test_u06_ambiguous_reprocess_never_reposts_even_if_old_track_exists(error):
    class Remote(FakeLightRAG):
        async def reprocess_failed(self):
            self.reprocess_calls += 1
            raise error("accepted, then response lost")

    remote = Remote()
    service = _service(remote)
    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    await service.ingest(_source(docs), docs)
    row = next(iter(service.database.jobs.values()))
    row.update(status="partial_failed", remote_state="partial_failed")
    await service.ingest(_source(docs), docs)
    assert row["remote_state"] == "unknown"
    for _ in range(3):
        await service.ingest(_source(docs), docs)
    assert row["remote_state"] == "unknown"
    assert row["lightrag_track_id"]
    assert remote.reprocess_calls == 1


async def test_u06_definite_connect_failure_can_retry():
    class Remote(FakeLightRAG):
        async def reprocess_failed(self):
            self.reprocess_calls += 1
            if self.reprocess_calls == 1:
                raise httpx.ConnectError("not connected")

    remote = Remote()
    service = _service(remote)
    docs = [DocumentInput(path="a.md", kind="markdown", content="body")]
    await service.ingest(_source(docs), docs)
    row = next(iter(service.database.jobs.values()))
    row.update(status="failed", remote_state="failed")
    await service.ingest(_source(docs), docs)
    assert row["remote_state"] == "failed"
    await service.ingest(_source(docs), docs)
    assert row["remote_state"] == "submitted"
    assert remote.reprocess_calls == 2


@pytest.mark.parametrize(
    "remote_state,expected",
    [
        ("failed", "unknown"),
        ("processing", "unknown"),
        ("processed", "completed"),
    ],
)
async def test_u06_polling_old_track_preserves_uncertainty(monkeypatch, remote_state, expected):
    row = dict(id="job", lightrag_track_id="track", status="unknown", remote_state="unknown")

    class Database:
        @asynccontextmanager
        async def transaction(self):
            yield self

        async def fetch_one(self, query, params, *, connection=None):
            if "UPDATE" in query:
                assert connection is self  # Writes must use a committing transaction.
                row.update(status=params["status"], remote_state=params["status"])
            return dict(row)

    container = SimpleNamespace(
        database=Database(),
        lightrag=SimpleNamespace(
            track_status=AsyncMock(
                return_value={"total_count": 1, "status_summary": {remote_state: 1}}
            )
        ),
    )
    monkeypatch.setattr(routes_ingest, "get_container", lambda _: container)
    result = await routes_ingest.ingestion_status("job", None)
    assert result.local_status == result.aggregate_status == expected
    assert row["remote_state"] == expected
