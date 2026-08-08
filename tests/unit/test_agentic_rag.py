from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from cloud_diag.planner.events import AgentEventStore
from cloud_diag.planner.grader import EvidenceGrader
from cloud_diag.retrieval.models import Candidate


def _candidate(section_id: str, text: str, source_url: str) -> Candidate:
    return Candidate(
        id=f"hit-{section_id}",
        section_id=section_id,
        text=text,
        title="Pod lifecycle",
        file_source=f"{section_id}.md",
        language="en",
        source_url=source_url,
        source_anchor="restart-policy",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
    )


async def test_deterministic_grader_stops_when_independent_evidence_covers_facets() -> None:
    candidates = [
        _candidate(
            "sec-1",
            "CrashLoopBackOff Pod failures require inspecting previous container logs.",
            "https://kubernetes.io/docs/pods",
        ),
        _candidate(
            "sec-2",
            "A Pod in CrashLoopBackOff repeatedly fails during container startup.",
            "https://kubernetes.io/docs/debug",
        ),
    ]
    grade = await EvidenceGrader(None).assess(
        "Pod CrashLoopBackOff", candidates, allow_llm=False
    )
    assert grade.verdict == "sufficient"
    assert grade.llm_used is False
    assert grade.coverage == 1


def test_agent_events_drop_unapproved_payload_and_replay_in_order(database) -> None:
    store = AgentEventStore(database)
    store.create("run-safe", "a" * 64, "deep-v1")
    first = store.emit(
        "run-safe",
        "retrieval.completed",
        {
            "node": "retrieve",
            "candidate_count": 3,
            "candidate_text": "CANARY_SECRET",
            "reason_codes": ["BASELINE"],
        },
    )
    second = store.emit(
        "run-safe", "evidence.graded", {"node": "grade", "score": 0.8}
    )

    assert [item.sequence for item in store.list_after("run-safe", 0)] == [
        first.sequence,
        second.sequence,
    ]
    serialized = json.dumps(
        [item.model_dump() for item in store.list_after("run-safe", 0)]
    )
    assert "CANARY_SECRET" not in serialized


def test_checkpoint_cleanup_is_marked_only_after_successful_deletion(database) -> None:
    store = AgentEventStore(database)
    old = (datetime.now(UTC) - timedelta(hours=48)).isoformat()
    store.create("run-complete", "a" * 64, "deep-v1")
    store.complete("run-complete", {"run_id": "run-complete"})
    store.create("run-failed", "b" * 64, "deep-v1")
    store.fail("run-failed", "TEST_FAILURE")
    database.execute(
        "UPDATE agent_runs SET updated_at=? WHERE run_id IN (?, ?)",
        (old, "run-complete", "run-failed"),
    )

    pending = store.cleanup(completed_hours=24, interrupted_hours=24, event_hours=24)

    assert set(pending) == {"run-complete", "run-failed"}
    assert set(store.cleanup(24, 24, 24)) == {"run-complete", "run-failed"}
    store.mark_checkpoint_deleted("run-complete")
    store.mark_checkpoint_deleted("run-failed")
    complete = database.fetch_one(
        "SELECT status, result_json, checkpoint_deleted_at FROM agent_runs WHERE run_id=?",
        ("run-complete",),
    )
    failed = database.fetch_one(
        "SELECT status, result_json, checkpoint_deleted_at FROM agent_runs WHERE run_id=?",
        ("run-failed",),
    )
    assert complete is not None
    assert complete["status"] == "completed"
    assert complete["result_json"] is not None
    assert complete["checkpoint_deleted_at"] is not None
    assert failed is not None
    assert failed["status"] == "expired"
    assert failed["result_json"] is None
    assert failed["checkpoint_deleted_at"] is not None
    assert store.cleanup(24, 24, 24) == []
