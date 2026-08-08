from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from cloud_diag.config import AgenticRAGSettings, AppSettings, LightRAGSettings
from cloud_diag.main import create_app
from cloud_diag.retrieval.models import QueryVariant, RetrievalBundle


class EmptyLightRAGRetriever:
    async def search(
        self, _variant: QueryVariant, _mode: str, _limit: int
    ) -> RetrievalBundle:
        return RetrievalBundle(candidates=[])


def test_agentic_sse_replay_result_and_resume_input_binding(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[2]
    settings = AppSettings(
        database_path=tmp_path / "agentic-api.sqlite3",
        terminology_path=project_root / "configs" / "terminology.yaml",
        api_key="test-key",
        lightrag=LightRAGSettings(vector_only_ingestion=True),
        agentic_rag=AgenticRAGSettings(
            checkpoint_path=tmp_path / "agentic-checkpoints.sqlite3",
            stream_poll_ms=50,
        ),
    )
    app = create_app(settings)
    payload = {
        "question": "Why is this Pod in CrashLoopBackOff?",
        "artifacts": {"logs": ["token=CANARY_SECRET\nERROR startup failed"]},
        "force_depth": "deep",
    }
    headers = {"X-API-Key": "test-key"}

    with TestClient(app) as client:
        app.state.container.retrieval.lightrag = EmptyLightRAGRetriever()
        with client.stream(
            "POST", "/api/v1/diagnoses/stream", json=payload, headers=headers
        ) as response:
            assert response.status_code == 200
            run_id = response.headers["X-Agent-Run-ID"]
            body = "".join(response.iter_text())

        events = [
            json.loads(line.removeprefix("data: "))
            for line in body.splitlines()
            if line.startswith("data: ")
        ]
        assert events[-1]["status"] == "completed"
        assert "CANARY_SECRET" not in body

        replay = client.get(
            f"/api/v1/diagnosis-runs/{run_id}/events",
            headers={**headers, "Last-Event-ID": str(events[-1]["sequence"] - 1)},
        )
        replay_events = [
            json.loads(line.removeprefix("data: "))
            for line in replay.text.splitlines()
            if line.startswith("data: ")
        ]
        assert [event["sequence"] for event in replay_events] == [
            events[-1]["sequence"]
        ]

        result = client.get(
            f"/api/v1/diagnosis-runs/{run_id}/result", headers=headers
        )
        assert result.status_code == 200
        assert result.json()["run_id"] == run_id

        changed = json.loads(json.dumps(payload))
        changed["artifacts"]["logs"][0] += "\nchanged tail"
        resume = client.post(
            f"/api/v1/diagnosis-runs/{run_id}/resume",
            json=changed,
            headers=headers,
        )
        assert resume.status_code == 409
        assert resume.json()["detail"] == "INPUT_HASH_MISMATCH"
