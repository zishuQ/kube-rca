"""Persist ingestion leases and immutable, sanitized diagnosis inputs."""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_recovery_snapshots"
down_revision: str | None = "0003_ingestion_claim_owner"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE ingestion_jobs ADD COLUMN IF NOT EXISTS lease_expires_at timestamptz")
    op.execute("ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS request_snapshot jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE agent_runs DROP COLUMN IF EXISTS request_snapshot")
    op.execute("ALTER TABLE ingestion_jobs DROP COLUMN IF EXISTS lease_expires_at")
