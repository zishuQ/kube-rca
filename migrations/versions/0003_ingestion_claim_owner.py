"""Add ingestion claim owner for atomic job leasing.

Revision ID: 0003_ingestion_claim_owner
Revises: 0002_ingestion_traceability
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003_ingestion_claim_owner"
down_revision: str | None = "0002_ingestion_traceability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE ingestion_jobs
            ADD COLUMN IF NOT EXISTS claim_owner text;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE ingestion_jobs DROP COLUMN IF EXISTS claim_owner;")
