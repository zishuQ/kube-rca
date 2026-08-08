-- Summaries are an optional, independently rebuildable sidecar. They never
-- replace section text, provenance, FTS rows, or LightRAG chunk embeddings.
CREATE TABLE IF NOT EXISTS section_summaries (
    id TEXT PRIMARY KEY,
    section_id TEXT NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('success', 'failed')),
    summary_json TEXT NOT NULL DEFAULT '{}',
    error_code TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(section_id, provider, model)
);

CREATE INDEX IF NOT EXISTS idx_section_summaries_section
    ON section_summaries(section_id);
