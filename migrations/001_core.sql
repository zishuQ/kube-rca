CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    canonical_url TEXT NOT NULL,
    repository_url TEXT NOT NULL,
    product TEXT NOT NULL,
    source_tier TEXT NOT NULL CHECK (source_tier IN ('official', 'curated', 'incident')),
    license_id TEXT NOT NULL,
    license_url TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(canonical_url, product)
);

CREATE TABLE IF NOT EXISTS source_versions (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    language TEXT NOT NULL,
    product_version TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(source_id, language, product_version, commit_sha, content_sha256)
);

CREATE TABLE IF NOT EXISTS sections (
    id TEXT PRIMARY KEY,
    source_version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
    anchor TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    file_source TEXT NOT NULL UNIQUE,
    alignment_group_id TEXT,
    alignment_section_id TEXT,
    alignment_confidence REAL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_version_id, anchor, content_sha256)
);

CREATE INDEX IF NOT EXISTS idx_sections_source_version ON sections(source_version_id);
CREATE INDEX IF NOT EXISTS idx_sections_file_source ON sections(file_source);
CREATE INDEX IF NOT EXISTS idx_sections_alignment ON sections(alignment_section_id);

CREATE TABLE IF NOT EXISTS ingestion_jobs (
    id TEXT PRIMARY KEY,
    source_version_id TEXT REFERENCES source_versions(id),
    lightrag_track_id TEXT,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS query_runs (
    id TEXT PRIMARY KEY,
    query_text TEXT NOT NULL,
    query_language TEXT NOT NULL,
    route TEXT NOT NULL,
    status TEXT NOT NULL,
    config_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    elapsed_ms INTEGER,
    error TEXT
);

CREATE TABLE IF NOT EXISTS retrieval_hits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
    section_id TEXT,
    retriever TEXT NOT NULL,
    query_variant TEXT NOT NULL,
    rank INTEGER NOT NULL,
    raw_score REAL,
    fused_score REAL,
    rerank_score REAL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_retrieval_hits_run ON retrieval_hits(run_id);

CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
    category TEXT NOT NULL CHECK (category IN ('observation', 'root_cause', 'action', 'risk')),
    text TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('supported', 'inference', 'speculation')),
    major INTEGER NOT NULL DEFAULT 1,
    confidence REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS citations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
    claim_id TEXT REFERENCES claims(id) ON DELETE CASCADE,
    evidence_id TEXT NOT NULL,
    section_id TEXT,
    evidence_kind TEXT NOT NULL CHECK (evidence_kind IN ('official_doc', 'curated_doc', 'incident_input')),
    title TEXT NOT NULL,
    source_url TEXT NOT NULL,
    source_anchor TEXT,
    language TEXT NOT NULL,
    product_version TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    license_id TEXT,
    quote TEXT NOT NULL,
    quote_start INTEGER,
    quote_end INTEGER,
    content_sha256 TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS evidence_nodes (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
    node_type TEXT NOT NULL,
    label TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS evidence_edges (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES query_runs(id) ON DELETE CASCADE,
    source_node_id TEXT NOT NULL REFERENCES evidence_nodes(id) ON DELETE CASCADE,
    target_node_id TEXT NOT NULL REFERENCES evidence_nodes(id) ON DELETE CASCADE,
    edge_type TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    variants_json TEXT NOT NULL,
    salt TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS experiment_assignments (
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    subject_id TEXT NOT NULL,
    variant TEXT NOT NULL,
    assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(experiment_id, subject_id)
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id TEXT PRIMARY KEY,
    dataset_hash TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
