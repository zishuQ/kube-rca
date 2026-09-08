"""PostgreSQL baseline with pg_search BM25.

Revision ID: 0001_postgresql_baseline
Revises:
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001_postgresql_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_search")
    op.execute("CREATE SCHEMA IF NOT EXISTS agentic")
    op.execute(
        """
        CREATE TABLE sources (
            id text PRIMARY KEY,
            canonical_url text NOT NULL,
            repository_url text NOT NULL,
            product text NOT NULL,
            source_tier text NOT NULL CHECK (source_tier IN ('official', 'curated', 'incident')),
            license_id text NOT NULL,
            license_url text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (canonical_url, product)
        );
        CREATE TABLE source_versions (
            id text PRIMARY KEY,
            source_id text NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            language text NOT NULL,
            product_version text NOT NULL,
            commit_sha text NOT NULL,
            content_sha256 text NOT NULL,
            fetched_at timestamptz NOT NULL,
            metadata_json jsonb NOT NULL DEFAULT '{}'::jsonb,
            UNIQUE (source_id, language, product_version, commit_sha, content_sha256)
        );
        CREATE TABLE sections (
            id text PRIMARY KEY,
            source_version_id text NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
            anchor text NOT NULL,
            title text NOT NULL,
            content text NOT NULL,
            search_text text NOT NULL,
            content_sha256 text NOT NULL,
            file_source text NOT NULL UNIQUE,
            alignment_group_id text,
            alignment_section_id text,
            alignment_confidence double precision,
            metadata_json jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (source_version_id, anchor, content_sha256)
        );
        CREATE INDEX idx_sections_source_version ON sections(source_version_id);
        CREATE INDEX idx_sections_alignment ON sections(alignment_section_id);
        CREATE INDEX sections_bm25_idx ON sections
            USING bm25 (id, title, search_text) WITH (key_field = 'id');

        CREATE TABLE source_documents (
            id text PRIMARY KEY,
            document_id text NOT NULL UNIQUE,
            source_version_id text NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
            source_path text NOT NULL,
            source_url text NOT NULL DEFAULT '',
            original_path text NOT NULL DEFAULT '',
            normalized_path text NOT NULL DEFAULT '',
            metadata_json jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_source_documents_version ON source_documents(source_version_id);
        CREATE INDEX idx_source_documents_path ON source_documents(source_path);

        CREATE TABLE ingestion_jobs (
            id text PRIMARY KEY,
            source_version_id text REFERENCES source_versions(id) ON DELETE SET NULL,
            lightrag_track_id text,
            status text NOT NULL,
            error text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_ingestion_jobs_source ON ingestion_jobs(source_version_id);

        CREATE TABLE query_runs (
            id text PRIMARY KEY,
            query_text text NOT NULL,
            query_language text NOT NULL,
            route text NOT NULL,
            status text NOT NULL,
            config_json jsonb NOT NULL,
            started_at timestamptz NOT NULL,
            finished_at timestamptz,
            elapsed_ms integer,
            error text
        );
        CREATE TABLE retrieval_hits (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            run_id text NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
            section_id text REFERENCES sections(id) ON DELETE SET NULL,
            retriever text NOT NULL,
            query_variant text NOT NULL,
            rank integer NOT NULL,
            raw_score double precision,
            fused_score double precision,
            rerank_score double precision,
            metadata_json jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        CREATE INDEX idx_retrieval_hits_run ON retrieval_hits(run_id);

        CREATE TABLE claims (
            id text PRIMARY KEY,
            run_id text NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
            category text NOT NULL CHECK (
                category IN ('observation', 'root_cause', 'action', 'risk')
            ),
            text text NOT NULL,
            status text NOT NULL CHECK (status IN ('supported', 'inference', 'speculation')),
            major boolean NOT NULL DEFAULT true,
            confidence double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1)
        );
        CREATE TABLE citations (
            id text PRIMARY KEY,
            run_id text NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
            claim_id text REFERENCES claims(id) ON DELETE CASCADE,
            evidence_id text NOT NULL,
            section_id text,
            evidence_kind text NOT NULL CHECK (
                evidence_kind IN ('official_doc', 'curated_doc', 'incident_input')
            ),
            title text NOT NULL,
            source_url text NOT NULL,
            source_anchor text,
            language text NOT NULL,
            product_version text NOT NULL,
            commit_sha text NOT NULL,
            license_id text,
            quote text NOT NULL,
            quote_start integer,
            quote_end integer,
            content_sha256 text NOT NULL,
            verified boolean NOT NULL DEFAULT false
        );
        CREATE TABLE evidence_nodes (
            id text PRIMARY KEY,
            run_id text NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
            node_type text NOT NULL,
            label text NOT NULL,
            data_json jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        CREATE TABLE evidence_edges (
            id text PRIMARY KEY,
            run_id text NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
            source_node_id text NOT NULL REFERENCES evidence_nodes(id) ON DELETE CASCADE,
            target_node_id text NOT NULL REFERENCES evidence_nodes(id) ON DELETE CASCADE,
            edge_type text NOT NULL,
            data_json jsonb NOT NULL DEFAULT '{}'::jsonb
        );

        CREATE TABLE experiments (
            id text PRIMARY KEY,
            name text NOT NULL,
            variants_json jsonb NOT NULL,
            salt text NOT NULL,
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE experiment_assignments (
            experiment_id text NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
            subject_id text NOT NULL,
            variant text NOT NULL,
            assigned_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (experiment_id, subject_id)
        );
        CREATE TABLE evaluation_runs (
            id text PRIMARY KEY,
            dataset_hash text NOT NULL,
            config_hash text NOT NULL,
            metrics_json jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE agent_runs (
            run_id text PRIMARY KEY,
            input_hash text NOT NULL,
            graph_version text NOT NULL,
            status text NOT NULL CHECK (status IN (
                'created', 'running', 'interrupted', 'completed', 'failed', 'expired'
            )),
            last_event_sequence integer NOT NULL DEFAULT 0,
            lease_owner text,
            lease_expires_at timestamptz,
            result_json jsonb,
            error_code text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            completed_at timestamptz,
            checkpoint_deleted_at timestamptz
        );
        CREATE INDEX idx_agent_runs_status_updated ON agent_runs(status, updated_at);
        CREATE TABLE agent_events (
            run_id text NOT NULL REFERENCES agent_runs(run_id) ON DELETE CASCADE,
            sequence integer NOT NULL,
            event_type text NOT NULL,
            payload_json jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (run_id, sequence)
        );
        CREATE INDEX idx_agent_events_created ON agent_events(created_at);
        """
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS agentic CASCADE")
    for table in (
        "agent_events",
        "agent_runs",
        "evaluation_runs",
        "experiment_assignments",
        "experiments",
        "evidence_edges",
        "evidence_nodes",
        "citations",
        "claims",
        "retrieval_hits",
        "query_runs",
        "ingestion_jobs",
        "source_documents",
        "sections",
        "source_versions",
        "sources",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
