from __future__ import annotations

from cloud_diag.ingest.incident_classifier import IncidentClassifier


class ClassifierLLM:
    async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
        return {
            "question": "payment-api crashes after a readiness probe change",
            "logs": ["2026-08-12 ERROR startup failed"],
            "yaml": ["apiVersion: v1\nkind: Pod\nmetadata:\n  name: payment-api"],
            "events": ["Warning Unhealthy Readiness probe failed"],
        }


class InventingLLM:
    async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
        return {"question": "made up diagnosis", "logs": ["made up log"]}


async def test_classifier_preserves_exact_original_blocks() -> None:
    raw = """payment-api crashes after a readiness probe change
2026-08-12 ERROR startup failed
apiVersion: v1
kind: Pod
metadata:
  name: payment-api
Warning Unhealthy Readiness probe failed"""
    result = await IncidentClassifier(ClassifierLLM()).classify(raw)

    assert result.question == "payment-api crashes after a readiness probe change"
    assert result.logs == ["2026-08-12 ERROR startup failed"]
    assert result.yaml == ["apiVersion: v1\nkind: Pod\nmetadata:\n  name: payment-api"]
    assert result.events == ["Warning Unhealthy Readiness probe failed"]


async def test_classifier_falls_back_without_accepting_invented_content() -> None:
    raw = "payment-api CrashLoopBackOff\n2026-08-12 ERROR startup failed"
    result = await IncidentClassifier(InventingLLM()).classify(raw)

    assert result.question == raw
    assert result.logs == [raw]
