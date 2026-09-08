"""Add ingestion batch identity and citation support fields.

Revision ID: 0002_ingestion_traceability
Revises: 0001_postgresql_baseline
Create Date: 2026-09-09

Existing source/section rows are preserved. Historical ingestion_jobs stay
nullable on the new identity columns and are not marked completed.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_ingestion_traceability"
down_revision: str | None = "0001_postgresql_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE ingestion_jobs
            ADD COLUMN IF NOT EXISTS batch_key text,
            ADD COLUMN IF NOT EXISTS chunk_policy_json jsonb,
            ADD COLUMN IF NOT EXISTS index_generation text,
            ADD COLUMN IF NOT EXISTS file_sources_json jsonb,
            ADD COLUMN IF NOT EXISTS remote_state text;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_ingestion_jobs_batch_key
            ON ingestion_jobs (batch_key)
            WHERE batch_key IS NOT NULL;
        ALTER TABLE citations
            ADD COLUMN IF NOT EXISTS hash_verified boolean NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS quote_located boolean NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS support_status text NOT NULL DEFAULT 'unknown';
        ALTER TABLE claims
            ADD COLUMN IF NOT EXISTS support_reason text;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE claims DROP COLUMN IF EXISTS support_reason;
        ALTER TABLE citations
            DROP COLUMN IF EXISTS support_status,
            DROP COLUMN IF EXISTS quote_located,
            DROP COLUMN IF EXISTS hash_verified;
        DROP INDEX IF EXISTS uq_ingestion_jobs_batch_key;
        ALTER TABLE ingestion_jobs
            DROP COLUMN IF EXISTS remote_state,
            DROP COLUMN IF EXISTS file_sources_json,
            DROP COLUMN IF EXISTS index_generation,
            DROP COLUMN IF EXISTS chunk_policy_json,
            DROP COLUMN IF EXISTS batch_key;
        """
    )
