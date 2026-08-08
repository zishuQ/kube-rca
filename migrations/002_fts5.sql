CREATE VIRTUAL TABLE IF NOT EXISTS sections_fts USING fts5(
    section_id UNINDEXED,
    title,
    search_text,
    tokenize = 'unicode61 remove_diacritics 2'
);

