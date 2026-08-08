from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

from cloud_diag.db.connection import Database
from cloud_diag.db.models import SECTION_SELECT, SectionRecord
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.models import NormalizedSection, PersistedSource, SourceDescriptor
from cloud_diag.retrieval.entity_index import EntityIndex


class SourceRegistry:
    def __init__(
        self,
        database: Database,
        tokenize: Callable[[str], str],
        entity_index: EntityIndex | None = None,
    ) -> None:
        self.database = database
        self.tokenize = tokenize
        self.entity_index = entity_index

    def persist(
        self,
        source: SourceDescriptor,
        sections: Sequence[NormalizedSection],
        *,
        replace: bool = False,
    ) -> PersistedSource:
        source_id, version_id = self._source_ids(source)
        section_ids: list[str] = []
        file_sources: list[str] = []
        with self.database.transaction() as connection:
            self._upsert_source_header(connection, source, source_id, version_id)
            self._upsert_source_document(connection, source, version_id)
            if replace:
                # FTS5 has no foreign-key cascade. Remove its rows before the
                # source sections so a refresh cannot leave stale searchable
                # content behind. The source/version and manifest aliases are
                # intentionally retained for provenance.
                connection.execute(
                    """
                    DELETE FROM sections_fts
                    WHERE section_id IN (
                        SELECT id FROM sections WHERE source_version_id = ?
                    )
                    """,
                    (version_id,),
                )
                connection.execute(
                    "DELETE FROM sections WHERE source_version_id = ?", (version_id,)
                )
            for section in sections:
                section_id = stable_id(
                    "sec", version_id, section.anchor, section.content_sha256, length=40
                )
                file_source = f"src_{source_id[4:16]}__sec_{section_id[4:20]}.md"
                connection.execute(
                    """
                    INSERT OR IGNORE INTO sections(
                        id, source_version_id, anchor, title, content,
                        content_sha256, file_source, alignment_group_id,
                        alignment_section_id, alignment_confidence, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        section_id,
                        version_id,
                        section.anchor,
                        section.title,
                        section.content,
                        section.content_sha256,
                        file_source,
                        section.alignment_group_id,
                        section.alignment_section_id,
                        section.alignment_confidence,
                        json.dumps(section.metadata, ensure_ascii=False, sort_keys=True),
                    ),
                )
                connection.execute("DELETE FROM sections_fts WHERE section_id = ?", (section_id,))
                connection.execute(
                    "INSERT INTO sections_fts(section_id, title, search_text) VALUES (?, ?, ?)",
                    (
                        section_id,
                        self.tokenize(section.title),
                        self.tokenize(f"{section.title}\n{section.content}"),
                    ),
                )
                section_ids.append(section_id)
                file_sources.append(file_source)
        if self.entity_index is not None:
            for section, section_id in zip(sections, section_ids, strict=True):
                self.entity_index.index_section(
                    section_id,
                    section.content_sha256,
                    section.title,
                    section.content,
                    section.metadata,
                )
        return PersistedSource(
            source_id=source_id,
            source_version_id=version_id,
            section_ids=section_ids,
            file_sources=file_sources,
        )

    def register_document(self, source: SourceDescriptor) -> str | None:
        """Register a manifest document even when its content is deduplicated.

        A source version is content-addressed, so identical files can share
        one LightRAG document. The manifest-level identity is still retained
        in ``source_documents`` for provenance and citation resolution.
        """

        source_id, version_id = self._source_ids(source)
        with self.database.transaction() as connection:
            self._upsert_source_header(connection, source, source_id, version_id)
            return self._upsert_source_document(connection, source, version_id)

    @staticmethod
    def _source_ids(source: SourceDescriptor) -> tuple[str, str]:
        source_id = stable_id("src", source.product, source.canonical_url)
        version_id = stable_id(
            "ver",
            source_id,
            source.language,
            source.product_version,
            source.commit_sha,
            source.content_sha256,
        )
        return source_id, version_id

    @staticmethod
    def _upsert_source_header(
        connection: Any, source: SourceDescriptor, source_id: str, version_id: str
    ) -> None:
        connection.execute(
            """
            INSERT INTO sources(
                id, canonical_url, repository_url, product, source_tier,
                license_id, license_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                repository_url=excluded.repository_url,
                source_tier=excluded.source_tier,
                license_id=excluded.license_id,
                license_url=excluded.license_url
            """,
            (
                source_id,
                source.canonical_url,
                source.repository_url,
                source.product,
                source.source_tier,
                source.license_id,
                source.license_url,
            ),
        )
        connection.execute(
            """
            INSERT INTO source_versions(
                id, source_id, language, product_version, commit_sha,
                content_sha256, fetched_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                fetched_at=excluded.fetched_at,
                metadata_json=excluded.metadata_json
            """,
            (
                version_id,
                source_id,
                source.language,
                source.product_version,
                source.commit_sha,
                source.content_sha256,
                source.fetched_at.isoformat(),
                json.dumps(source.metadata, ensure_ascii=False, sort_keys=True),
            ),
        )

    @staticmethod
    def _upsert_source_document(
        connection: Any, source: SourceDescriptor, version_id: str
    ) -> str | None:
        metadata = source.metadata
        document_id = str(metadata.get("document_id") or "").strip()
        if not document_id:
            return None
        alias_id = stable_id("doc", document_id, length=40)
        connection.execute(
            """
            INSERT INTO source_documents(
                id, document_id, source_version_id, source_path, source_url,
                original_path, normalized_path, metadata_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(document_id) DO UPDATE SET
                source_version_id=excluded.source_version_id,
                source_path=excluded.source_path,
                source_url=excluded.source_url,
                original_path=excluded.original_path,
                normalized_path=excluded.normalized_path,
                metadata_json=excluded.metadata_json,
                updated_at=CURRENT_TIMESTAMP
            """,
            (
                alias_id,
                document_id,
                version_id,
                str(metadata.get("source_path") or ""),
                str(metadata.get("source_url") or ""),
                str(metadata.get("original_path") or ""),
                str(metadata.get("normalized_path") or ""),
                json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            ),
        )
        return alias_id

    def get_source_documents(self, source_version_id: str) -> list[dict[str, Any]]:
        rows = self.database.fetch_all(
            """
            SELECT id, document_id, source_version_id, source_path, source_url,
                   original_path, normalized_path, metadata_json
            FROM source_documents
            WHERE source_version_id = ?
            ORDER BY document_id
            """,
            (source_version_id,),
        )
        return [
            {
                **{
                    key: row[key]
                    for key in (
                        "id",
                        "document_id",
                        "source_version_id",
                        "source_path",
                        "source_url",
                        "original_path",
                        "normalized_path",
                    )
                },
                "metadata": json.loads(str(row["metadata_json"] or "{}")),
            }
            for row in rows
        ]

    def get_section(self, section_id: str) -> SectionRecord | None:
        row = self.database.fetch_one(f"{SECTION_SELECT} WHERE sec.id = ?", (section_id,))
        return SectionRecord.from_row(row) if row else None

    def get_by_file_source(self, file_source: str) -> SectionRecord | None:
        row = self.database.fetch_one(
            f"{SECTION_SELECT} WHERE sec.file_source = ?", (file_source,)
        )
        return SectionRecord.from_row(row) if row else None

    def get_aligned(self, section_id: str, limit: int = 4) -> list[SectionRecord]:
        section = self.get_section(section_id)
        if not section or not section.alignment_section_id:
            return []
        rows = self.database.fetch_all(
            f"{SECTION_SELECT} "
            "WHERE sec.alignment_section_id = ? AND sec.id <> ? "
            "AND src.product = 'kubernetes' "
            "ORDER BY sec.alignment_confidence DESC LIMIT ?",
            (section.alignment_section_id, section_id, limit),
        )
        return [SectionRecord.from_row(row) for row in rows]
