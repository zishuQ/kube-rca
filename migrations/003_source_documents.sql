CREATE TABLE IF NOT EXISTS source_documents (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL UNIQUE,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    source_path TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    original_path TEXT NOT NULL DEFAULT '',
    normalized_path TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_source_documents_version
    ON source_documents(source_version_id);
CREATE INDEX IF NOT EXISTS idx_source_documents_path
    ON source_documents(source_path);
