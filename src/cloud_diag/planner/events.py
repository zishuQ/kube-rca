from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from cloud_diag.db.connection import Database

RunStatus = Literal["created", "running", "interrupted", "completed", "failed", "expired"]


class AgentEvent(BaseModel):
    run_id: str
    sequence: int
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class AgentRun(BaseModel):
    run_id: str
    input_hash: str
    graph_version: str
    status: RunStatus
    last_event_sequence: int
    result_json: str | None = None
    error_code: str | None = None


class AgentEventStore:
    """Durable run metadata and sanitized progress events.

    The checkpoint database owns graph state. This store intentionally keeps
    only replayable UI events and the already-public final response.
    """

    _ALLOWED_PAYLOAD_KEYS = {
        "action",
        "candidate_count",
        "coverage",
        "degraded",
        "diagnosis_id",
        "elapsed_ms",
        "error_code",
        "graph_version",
        "node",
        "reason_codes",
        "recoverable",
        "retrieval_round",
        "score",
        "status",
        "verdict",
    }

    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, run_id: str, input_hash: str, graph_version: str) -> None:
        now = datetime.now(UTC).isoformat()
        self.database.execute(
            """
            INSERT INTO agent_runs(
                run_id, input_hash, graph_version, status, created_at, updated_at
            ) VALUES (?, ?, ?, 'created', ?, ?)
            ON CONFLICT(run_id) DO NOTHING
            """,
            (run_id, input_hash, graph_version, now, now),
        )

    def get(self, run_id: str) -> AgentRun | None:
        row = self.database.fetch_one(
            "SELECT run_id, input_hash, graph_version, status, last_event_sequence, "
            "result_json, error_code FROM agent_runs WHERE run_id = ?",
            (run_id,),
        )
        return AgentRun.model_validate(dict(row)) if row else None

    def acquire(self, run_id: str, owner: str, lease_seconds: int = 45) -> bool:
        now = datetime.now(UTC)
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE agent_runs
                SET status='running', lease_owner=?, lease_expires_at=?, updated_at=?
                WHERE run_id=? AND status NOT IN ('completed', 'expired')
                  AND (
                    lease_owner IS NULL OR lease_owner=? OR lease_expires_at IS NULL
                    OR lease_expires_at <= ?
                  )
                """,
                (owner, expires, now.isoformat(), run_id, owner, now.isoformat()),
            )
            return cursor.rowcount == 1

    def heartbeat(self, run_id: str, owner: str, lease_seconds: int = 45) -> None:
        now = datetime.now(UTC)
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        self.database.execute(
            """
            UPDATE agent_runs SET lease_expires_at=?, updated_at=?
            WHERE run_id=? AND lease_owner=? AND status='running'
            """,
            (expires, now.isoformat(), run_id, owner),
        )

    def emit(self, run_id: str, event_type: str, payload: dict[str, Any]) -> AgentEvent:
        safe_payload = {
            key: value
            for key, value in payload.items()
            if key in self._ALLOWED_PAYLOAD_KEYS and _safe_event_value(value)
        }
        now = datetime.now(UTC).isoformat()
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT last_event_sequence FROM agent_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            sequence = int(row["last_event_sequence"]) + 1
            connection.execute(
                "INSERT INTO agent_events(run_id, sequence, event_type, payload_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    run_id,
                    sequence,
                    event_type,
                    json.dumps(safe_payload, ensure_ascii=True, sort_keys=True),
                    now,
                ),
            )
            connection.execute(
                "UPDATE agent_runs SET last_event_sequence=?, updated_at=? WHERE run_id=?",
                (sequence, now, run_id),
            )
        return AgentEvent(
            run_id=run_id,
            sequence=sequence,
            event_type=event_type,
            payload=safe_payload,
            created_at=now,
        )

    def list_after(self, run_id: str, sequence: int) -> list[AgentEvent]:
        rows = self.database.fetch_all(
            """
            SELECT run_id, sequence, event_type, payload_json, created_at
            FROM agent_events WHERE run_id=? AND sequence>? ORDER BY sequence
            """,
            (run_id, sequence),
        )
        return [
            AgentEvent(
                run_id=str(row["run_id"]),
                sequence=int(row["sequence"]),
                event_type=str(row["event_type"]),
                payload=json.loads(str(row["payload_json"])),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    def complete(self, run_id: str, result: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        self.database.execute(
            """
            UPDATE agent_runs
            SET status='completed', result_json=?, completed_at=?, updated_at=?,
                lease_owner=NULL, lease_expires_at=NULL, error_code=NULL
            WHERE run_id=?
            """,
            (json.dumps(result, ensure_ascii=False, sort_keys=True), now, now, run_id),
        )

    def complete_with_event(self, run_id: str, result: dict[str, Any], elapsed_ms: int) -> None:
        now = datetime.now(UTC).isoformat()
        payload = {
            "node": "idempotent_persist",
            "diagnosis_id": run_id,
            "status": "completed",
            "elapsed_ms": elapsed_ms,
        }
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT last_event_sequence FROM agent_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError(run_id)
            sequence = int(row["last_event_sequence"]) + 1
            connection.execute(
                "INSERT INTO agent_events(run_id, sequence, event_type, payload_json, created_at) "
                "VALUES (?, ?, 'run.completed', ?, ?)",
                (run_id, sequence, json.dumps(payload, ensure_ascii=True, sort_keys=True), now),
            )
            connection.execute(
                """
                UPDATE agent_runs
                SET status='completed', result_json=?, completed_at=?, updated_at=?,
                    last_event_sequence=?, lease_owner=NULL, lease_expires_at=NULL,
                    error_code=NULL
                WHERE run_id=?
                """,
                (
                    json.dumps(result, ensure_ascii=False, sort_keys=True),
                    now,
                    now,
                    sequence,
                    run_id,
                ),
            )

    def fail(self, run_id: str, error_code: str, *, interrupted: bool = False) -> None:
        status = "interrupted" if interrupted else "failed"
        self.database.execute(
            """
            UPDATE agent_runs
            SET status=?, error_code=?, updated_at=?, lease_owner=NULL, lease_expires_at=NULL
            WHERE run_id=? AND status != 'completed'
            """,
            (status, error_code[:80], datetime.now(UTC).isoformat(), run_id),
        )

    def result(self, run_id: str) -> dict[str, Any] | None:
        row = self.database.fetch_one(
            "SELECT result_json FROM agent_runs WHERE run_id=? AND status='completed'",
            (run_id,),
        )
        if row is None or not row["result_json"]:
            return None
        payload = json.loads(str(row["result_json"]))
        return payload if isinstance(payload, dict) else None

    def cleanup(self, completed_hours: int, interrupted_hours: int, event_hours: int) -> list[str]:
        """Return checkpoints eligible for deletion and prune expired UI events.

        Callers must mark each checkpoint only after the checkpointer confirms
        deletion. This keeps a failed cleanup eligible for retry on next start.
        """
        now = datetime.now(UTC)
        completed_before = (now - timedelta(hours=completed_hours)).isoformat()
        interrupted_before = (now - timedelta(hours=interrupted_hours)).isoformat()
        event_before = (now - timedelta(hours=event_hours)).isoformat()
        rows = self.database.fetch_all(
            """
            SELECT run_id, status FROM agent_runs
            WHERE (status='completed' AND checkpoint_deleted_at IS NULL AND updated_at < ?)
               OR (status IN ('failed', 'interrupted') AND updated_at < ?)
            """,
            (completed_before, interrupted_before),
        )
        self.database.execute(
            "DELETE FROM agent_events WHERE created_at < ?", (event_before,)
        )
        return [str(row["run_id"]) for row in rows]

    def mark_checkpoint_deleted(self, run_id: str) -> None:
        now = datetime.now(UTC).isoformat()
        with self.database.transaction() as connection:
            connection.execute(
                """
                UPDATE agent_runs
                SET checkpoint_deleted_at=?
                WHERE run_id=? AND status='completed'
                """,
                (now, run_id),
            )
            connection.execute(
                """
                UPDATE agent_runs
                SET status='expired', result_json=NULL, checkpoint_deleted_at=?,
                    lease_owner=NULL, lease_expires_at=NULL, updated_at=?
                WHERE run_id=? AND status IN ('failed', 'interrupted')
                """,
                (now, now, run_id),
            )

    def interrupt_running(self) -> None:
        """SQLite checkpointing is local, so running rows are stale after restart."""
        self.database.execute(
            """
            UPDATE agent_runs
            SET status='interrupted', error_code='PROCESS_RESTART', updated_at=?,
                lease_owner=NULL, lease_expires_at=NULL
            WHERE status='running'
            """,
            (datetime.now(UTC).isoformat(),),
        )


def _safe_event_value(value: Any) -> bool:
    if value is None or isinstance(value, str | int | float | bool):
        return True
    return isinstance(value, list) and all(
        item is None or isinstance(item, str | int | float | bool) for item in value
    )
