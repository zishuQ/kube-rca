-- Low-cost, rebuildable entity sidecar. The source section remains the
-- evidence of record; no generated summaries are stored here.
CREATE TABLE IF NOT EXISTS knowledge_entities (
    id TEXT PRIMARY KEY,
    canonical_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(normalized_name, entity_type)
);

CREATE TABLE IF NOT EXISTS entity_aliases (
    entity_id TEXT NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    extractor TEXT NOT NULL,
    PRIMARY KEY(entity_id, normalized_alias)
);

CREATE TABLE IF NOT EXISTS entity_mentions (
    id TEXT PRIMARY KEY,
    section_id TEXT NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    entity_id TEXT NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
    surface_text TEXT NOT NULL,
    extractor TEXT NOT NULL,
    confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
    start_char INTEGER,
    end_char INTEGER
);

CREATE INDEX IF NOT EXISTS idx_entity_mentions_section
    ON entity_mentions(section_id);
CREATE INDEX IF NOT EXISTS idx_entity_mentions_entity
    ON entity_mentions(entity_id);

CREATE TABLE IF NOT EXISTS knowledge_relations (
    id TEXT PRIMARY KEY,
    section_id TEXT NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    source_entity_id TEXT NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
    target_entity_id TEXT NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
    relation_type TEXT NOT NULL,
    extractor TEXT NOT NULL,
    confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
    evidence_text TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_knowledge_relations_section
    ON knowledge_relations(section_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_relations_source
    ON knowledge_relations(source_entity_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_relations_target
    ON knowledge_relations(target_entity_id);

CREATE TABLE IF NOT EXISTS section_entity_index (
    section_id TEXT PRIMARY KEY REFERENCES sections(id) ON DELETE CASCADE,
    content_sha256 TEXT NOT NULL,
    extractor_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('success', 'failed')),
    entity_count INTEGER NOT NULL DEFAULT 0,
    relation_count INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_section_entity_index_status
    ON section_entity_index(status, extractor_version);
