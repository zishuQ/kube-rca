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
    result_json: dict[str, Any] | None = None
    error_code: str | None = None
    request_snapshot: dict[str, Any] | None = None


class AgentEventStore:
    """Durable replay events alongside PostgreSQL-backed LangGraph state."""

    _ALLOWED_PAYLOAD_KEYS = {
        "action",
        "candidate_count",
        "coverage",
        "diversity",
        "entity_coverage",
        "relationship_coverage",
        "source_coverage",
        "citation_coverage",
        "unique_section_count",
        "unique_source_count",
        "unique_content_count",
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

    async def create(
        self,
        run_id: str,
        input_hash: str,
        graph_version: str,
        *,
        request_snapshot: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(UTC)
        await self.database.execute(
            """
            INSERT INTO agent_runs(
                run_id, input_hash, graph_version, status, created_at, updated_at,
                request_snapshot
            ) VALUES (:run_id, :input_hash, :graph_version, 'created', :now, :now,
                      CAST(:request_snapshot AS jsonb))
            ON CONFLICT(run_id) DO NOTHING
            """,
            {
                "run_id": run_id,
                "input_hash": input_hash,
                "graph_version": graph_version,
                "now": now,
                "request_snapshot": json.dumps(request_snapshot, ensure_ascii=False)
                if request_snapshot is not None
                else None,
            },
        )

    async def get(self, run_id: str) -> AgentRun | None:
        row = await self.database.fetch_one(
            """
            SELECT run_id, input_hash, graph_version, status, last_event_sequence,
                   result_json, error_code, request_snapshot
            FROM agent_runs WHERE run_id = :run_id
            """,
            {"run_id": run_id},
        )
        return AgentRun.model_validate(dict(row)) if row else None

    async def acquire(self, run_id: str, owner: str, lease_seconds: int = 45) -> bool:
        now = datetime.now(UTC)
        expires = now + timedelta(seconds=lease_seconds)
        async with self.database.transaction() as connection:
            result = await connection.execute(
                self.database._statement(
                    """
                    UPDATE agent_runs
                    SET status='running', lease_owner=:owner,
                        lease_expires_at=:expires, updated_at=:now
                    WHERE run_id=:run_id AND status NOT IN ('completed', 'expired')
                      AND (
                        lease_owner IS NULL OR lease_owner=:owner OR lease_expires_at IS NULL
                        OR lease_expires_at <= :now
                      )
                    """,
                    (),
                ),
                {"run_id": run_id, "owner": owner, "expires": expires, "now": now},
            )
            return result.rowcount == 1

    async def heartbeat(self, run_id: str, owner: str, lease_seconds: int = 45) -> None:
        now = datetime.now(UTC)
        await self.database.execute(
            """
            UPDATE agent_runs SET lease_expires_at=:expires, updated_at=:now
            WHERE run_id=:run_id AND lease_owner=:owner AND status='running'
            """,
            {
                "run_id": run_id,
                "owner": owner,
                "expires": now + timedelta(seconds=lease_seconds),
                "now": now,
            },
        )

    async def emit(self, run_id: str, event_type: str, payload: dict[str, Any]) -> AgentEvent:
        safe_payload = {
            key: value
            for key, value in payload.items()
            if key in self._ALLOWED_PAYLOAD_KEYS and _safe_event_value(value)
        }
        now = datetime.now(UTC)
        async with self.database.transaction() as connection:
            row = await self.database.fetch_one(
                "SELECT last_event_sequence FROM agent_runs WHERE run_id = :run_id FOR UPDATE",
                {"run_id": run_id},
                connection=connection,
            )
            if row is None:
                raise KeyError(run_id)
            sequence = int(row["last_event_sequence"]) + 1
            await self.database.execute(
                """
                INSERT INTO agent_events(run_id, sequence, event_type, payload_json, created_at)
                VALUES (:run_id, :sequence, :event_type, CAST(:payload AS jsonb), :now)
                """,
                {
                    "run_id": run_id,
                    "sequence": sequence,
                    "event_type": event_type,
                    "payload": json.dumps(safe_payload, ensure_ascii=False, sort_keys=True),
                    "now": now,
                },
                connection=connection,
            )
            await self.database.execute(
                """
                UPDATE agent_runs SET last_event_sequence=:sequence, updated_at=:now
                WHERE run_id=:run_id
                """,
                {"run_id": run_id, "sequence": sequence, "now": now},
                connection=connection,
            )
        return AgentEvent(
            run_id=run_id,
            sequence=sequence,
            event_type=event_type,
            payload=safe_payload,
            created_at=now.isoformat(),
        )

    async def list_after(self, run_id: str, sequence: int) -> list[AgentEvent]:
        rows = await self.database.fetch_all(
            """
            SELECT run_id, sequence, event_type, payload_json, created_at
            FROM agent_events
            WHERE run_id=:run_id AND sequence>:sequence
            ORDER BY sequence
            """,
            {"run_id": run_id, "sequence": sequence},
        )
        return [
            AgentEvent(
                run_id=str(row["run_id"]),
                sequence=int(row["sequence"]),
                event_type=str(row["event_type"]),
                payload=dict(row["payload_json"] or {}),
                created_at=_timestamp(row["created_at"]),
            )
            for row in rows
        ]

    async def complete(self, run_id: str, result: dict[str, Any]) -> None:
        now = datetime.now(UTC)
        await self.database.execute(
            """
            UPDATE agent_runs
            SET status='completed', result_json=CAST(:result AS jsonb),
                completed_at=:now, updated_at=:now,
                lease_owner=NULL, lease_expires_at=NULL, error_code=NULL
            WHERE run_id=:run_id
            """,
            {
                "run_id": run_id,
                "result": json.dumps(result, ensure_ascii=False, sort_keys=True),
                "now": now,
            },
        )

    async def complete_with_event(
        self, run_id: str, result: dict[str, Any], elapsed_ms: int
    ) -> None:
        now = datetime.now(UTC)
        payload = {
            "node": "idempotent_persist",
            "diagnosis_id": run_id,
            "status": "completed",
            "elapsed_ms": elapsed_ms,
        }
        async with self.database.transaction() as connection:
            row = await self.database.fetch_one(
                "SELECT last_event_sequence FROM agent_runs WHERE run_id=:run_id FOR UPDATE",
                {"run_id": run_id},
                connection=connection,
            )
            if row is None:
                raise KeyError(run_id)
            sequence = int(row["last_event_sequence"]) + 1
            await self.database.execute(
                """
                INSERT INTO agent_events(run_id, sequence, event_type, payload_json, created_at)
                VALUES (:run_id, :sequence, 'run.completed', CAST(:payload AS jsonb), :now)
                """,
                {
                    "run_id": run_id,
                    "sequence": sequence,
                    "payload": json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    "now": now,
                },
                connection=connection,
            )
            await self.database.execute(
                """
                UPDATE agent_runs
                SET status='completed', result_json=CAST(:result AS jsonb),
                    completed_at=:now, updated_at=:now,
                    last_event_sequence=:sequence, lease_owner=NULL, lease_expires_at=NULL,
                    error_code=NULL
                WHERE run_id=:run_id
                """,
                {
                    "run_id": run_id,
                    "result": json.dumps(result, ensure_ascii=False, sort_keys=True),
                    "now": now,
                    "sequence": sequence,
                },
                connection=connection,
            )

    async def fail(self, run_id: str, error_code: str, *, interrupted: bool = False) -> None:
        await self.database.execute(
            """
            UPDATE agent_runs
            SET status=:status, error_code=:error_code, updated_at=:now,
                lease_owner=NULL, lease_expires_at=NULL
            WHERE run_id=:run_id AND status != 'completed'
            """,
            {
                "run_id": run_id,
                "status": "interrupted" if interrupted else "failed",
                "error_code": error_code[:80],
                "now": datetime.now(UTC),
            },
        )

    async def result(self, run_id: str) -> dict[str, Any] | None:
        row = await self.database.fetch_one(
            "SELECT result_json FROM agent_runs WHERE run_id=:run_id AND status='completed'",
            {"run_id": run_id},
        )
        if row is None or row["result_json"] is None:
            return None
        payload = row["result_json"]
        return dict(payload) if isinstance(payload, dict) else None

    async def cleanup(
        self, completed_hours: int, interrupted_hours: int, event_hours: int
    ) -> list[str]:
        now = datetime.now(UTC)
        rows = await self.database.fetch_all(
            """
            SELECT run_id FROM agent_runs
            WHERE (status='completed' AND checkpoint_deleted_at IS NULL
                   AND updated_at < :completed_before)
               OR (status IN ('failed', 'interrupted') AND updated_at < :interrupted_before)
            """,
            {
                "completed_before": now - timedelta(hours=completed_hours),
                "interrupted_before": now - timedelta(hours=interrupted_hours),
            },
        )
        await self.database.execute(
            "DELETE FROM agent_events WHERE created_at < :event_before",
            {"event_before": now - timedelta(hours=event_hours)},
        )
        return [str(row["run_id"]) for row in rows]

    async def mark_checkpoint_deleted(self, run_id: str) -> None:
        now = datetime.now(UTC)
        async with self.database.transaction() as connection:
            await self.database.execute(
                """
                UPDATE agent_runs SET checkpoint_deleted_at=:now, request_snapshot=NULL
                WHERE run_id=:run_id AND status='completed'
                """,
                {"run_id": run_id, "now": now},
                connection=connection,
            )
            await self.database.execute(
                """
                UPDATE agent_runs
                SET status='expired', result_json=NULL, request_snapshot=NULL,
                    checkpoint_deleted_at=:now,
                    lease_owner=NULL, lease_expires_at=NULL, updated_at=:now
                WHERE run_id=:run_id AND status IN ('failed', 'interrupted')
                """,
                {"run_id": run_id, "now": now},
                connection=connection,
            )

    async def interrupt_running(self) -> None:
        await self.database.execute(
            """
            UPDATE agent_runs
            SET status='interrupted', error_code='PROCESS_RESTART', updated_at=:now,
                lease_owner=NULL, lease_expires_at=NULL
            WHERE status='running'
            """,
            {"now": datetime.now(UTC)},
        )


def _timestamp(value: object) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _safe_event_value(value: Any) -> bool:
    if value is None or isinstance(value, str | int | float | bool):
        return True
    return isinstance(value, list) and all(
        item is None or isinstance(item, str | int | float | bool) for item in value
    )
