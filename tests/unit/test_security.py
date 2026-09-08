from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.config import PlannerSettings
from cloud_diag.diagnosis import DiagnosisRequest, DiagnosisService, IncidentArtifacts
from cloud_diag.ingest.normalizers import default_registry
from cloud_diag.ingest.redaction import REDACTION_POLICY_VERSION, redact_secrets
from cloud_diag.planner.actions import RetrievalAction
from cloud_diag.retrieval.models import QueryVariant, RetrievalBundle
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.router import DepthRouter
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard


def test_incident_secret_redaction() -> None:
    value = "Authorization: Bearer abc.def.ghi\npassword: super-secret\n"
    redacted = redact_secrets(value)
    assert "abc.def.ghi" not in redacted
    assert "super-secret" not in redacted
    assert redacted.count("[REDACTED]") == 2


def test_planner_action_dsl_contains_no_external_tool_action() -> None:
    actions = {item.value for item in RetrievalAction}
    assert not any(token in action for action in actions for token in ("SHELL", "MCP", "HTTP"))


def test_a10_structured_json_yaml_secret_and_kubeconfig_are_redacted() -> None:
    json_text = (
        '{"password": "REVIEW_SENTINEL_JSON", '
        '"token": "REVIEW_SENTINEL_TOKEN", "name": "api"}'
    )
    yaml_text = (
        "spec:\n  containers:\n  - env:\n    - name: DB_PASSWORD\n"
        "      value: REVIEW_SENTINEL_YAML\n    - name: LOG_LEVEL\n      value: info\n"
    )
    secret = (
        "kind: Secret\nstringData:\n  password: REVIEW_SENTINEL_STRINGDATA\n"
        "data:\n  token: REVIEW_SENTINEL_DATA\n"
    )
    kubeconfig = (
        "users:\n- name: admin\n  user:\n    token: REVIEW_SENTINEL_KUBE\n"
        "    client-key-data: REVIEW_SENTINEL_KEY\n"
    )
    log = "CrashLoopBackOff exitCode=1 password=REVIEW_SENTINEL_LOG"
    for raw, sentinel in (
        (json_text, "REVIEW_SENTINEL_JSON"),
        (yaml_text, "REVIEW_SENTINEL_YAML"),
        (secret, "REVIEW_SENTINEL_STRINGDATA"),
        (kubeconfig, "REVIEW_SENTINEL_KUBE"),
        (log, "REVIEW_SENTINEL_LOG"),
    ):
        redacted = redact_secrets(raw)
        assert sentinel not in redacted
        assert "REVIEW_SENTINEL_TOKEN" not in redacted
        assert "REVIEW_SENTINEL_DATA" not in redacted
        assert "REVIEW_SENTINEL_KEY" not in redacted
    yaml_redacted = redact_secrets(yaml_text)
    assert "LOG_LEVEL" in yaml_redacted
    assert "info" in yaml_redacted
    log_redacted = redact_secrets(log)
    assert "CrashLoopBackOff" in log_redacted
    assert "exitCode=1" in log_redacted


def test_a09_and_a11_request_redaction_and_resume_hash() -> None:
    service = object.__new__(DiagnosisService)
    service.settings = SimpleNamespace(redact_incident_inputs=True)
    request = DiagnosisRequest(
        question="Pod issue password=REVIEW_SENTINEL_QUESTION",
        artifacts=IncidentArtifacts(
            logs=["password=REVIEW_SENTINEL_LOG CrashLoopBackOff"],
            yaml=["kind: Pod\nmetadata:\n  name: api\n"],
        ),
    )
    redacted = service._redact_request(request)
    assert "REVIEW_SENTINEL_QUESTION" not in redacted.question
    assert all("REVIEW_SENTINEL_LOG" not in item for item in redacted.artifacts.logs)
    assert "CrashLoopBackOff" in redacted.artifacts.logs[0]
    first_hash = service._input_hash(redacted)
    same_secret_changed = service._redact_request(
        request.model_copy(update={"question": "Pod issue password=OTHER_SECRET"})
    )
    assert service._input_hash(same_secret_changed) == first_hash
    changed = redacted.model_copy(
        update={"artifacts": IncidentArtifacts(logs=["CrashLoopBackOff extra diagnostic line"])}
    )
    assert service._input_hash(changed) != first_hash
    assert REDACTION_POLICY_VERSION.startswith("redaction-policy-")


class _CaptureDB:
    def __init__(self) -> None:
        self.payloads: list[Any] = []

    async def execute(self, query: str, params: dict[str, Any] | None = None, **_: Any) -> None:
        self.payloads.append((query, params))

    async def execute_many(self, query: str, params: Any, **_: Any) -> None:
        self.payloads.append((query, params))

    async def fetch_all(self, *_: Any, **__: Any) -> list[Any]:
        return []

    async def fetch_one(self, *_: Any, **__: Any) -> None:
        return None

    @asynccontextmanager
    async def transaction(self) -> Any:
        yield None


class _CaptureEngine:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def fast_search(
        self, query: str, variants: list[QueryVariant], scope: object = None
    ) -> RetrievalBundle:
        self.queries.append(query)
        self.queries.extend(item.query for item in variants)
        return RetrievalBundle(candidates=[])


async def test_a09_fast_path_does_not_persist_or_retrieve_sentinel() -> None:
    sentinel = "REVIEW_SENTINEL_QUESTION"
    database = _CaptureDB()
    engine = _CaptureEngine()
    rewriter = QueryRewriter(TerminologyGuard(["CrashLoopBackOff"], {}), MixedTokenizer())
    service = DiagnosisService(
        database,  # type: ignore[arg-type]
        SimpleNamespace(
            redact_incident_inputs=True,
            planner=PlannerSettings(fast_timeout_ms=None),
            retrieval=SimpleNamespace(model_dump=lambda: {}),
            reranker=SimpleNamespace(model="none"),
            model_gateway=SimpleNamespace(safe_catalog=lambda: {}),
        ),  # type: ignore[arg-type]
        default_registry(),
        rewriter,
        DepthRouter(),
        engine,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        AnswerComposer(CitationValidator(object()), None, 4000),  # type: ignore[arg-type]
        EvidenceGraphBuilder(),
    )
    result = await service.diagnose(
        DiagnosisRequest(
            question=f"Pod CrashLoopBackOff password={sentinel}",
            artifacts=IncidentArtifacts(logs=[f"password={sentinel} CrashLoopBackOff"]),
            force_depth="fast",
        )
    )
    dumped = str(database.payloads) + str(engine.queries) + result.model_dump_json()
    assert sentinel not in dumped
    assert "CrashLoopBackOff" in result.answer.summary or result.answer.claims

