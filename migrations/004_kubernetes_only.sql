-- The active product scope is Kubernetes bilingual documentation. Remove
-- legacy Helm/Docker rows from an existing application database; raw corpus
-- files remain untouched for provenance and can be re-imported explicitly.
DELETE FROM ingestion_jobs
WHERE source_version_id IN (
    SELECT sv.id
    FROM source_versions sv
    JOIN sources src ON src.id = sv.source_id
    WHERE src.product IN ('helm', 'docker')
);

DELETE FROM sections_fts
WHERE section_id IN (
    SELECT sec.id
    FROM sections sec
    JOIN source_versions sv ON sv.id = sec.source_version_id
    JOIN sources src ON src.id = sv.source_id
    WHERE src.product IN ('helm', 'docker')
);

DELETE FROM sections
WHERE source_version_id IN (
    SELECT sv.id
    FROM source_versions sv
    JOIN sources src ON src.id = sv.source_id
    WHERE src.product IN ('helm', 'docker')
);

DELETE FROM source_documents
WHERE source_version_id IN (
    SELECT sv.id
    FROM source_versions sv
    JOIN sources src ON src.id = sv.source_id
    WHERE src.product IN ('helm', 'docker')
);

DELETE FROM source_versions
WHERE source_id IN (
    SELECT id FROM sources WHERE product IN ('helm', 'docker')
);

DELETE FROM sources WHERE product IN ('helm', 'docker');
