"""PostgreSQL persistence for source provenance and normalized sections."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from cloud_diag.db.connection import Database
from cloud_diag.db.models import SECTION_SELECT, SectionRecord
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.provenance.models import NormalizedSection, PersistedSource, SourceDescriptor


class SourceRegistry:
    """Persist source provenance and make section lookups available to retrieval."""

    def __init__(self, database: Database, tokenize: Callable[[str], str]) -> None:
        self.database = database
        self.tokenize = tokenize

    async def persist(
        self,
        source: SourceDescriptor,
        sections: Sequence[NormalizedSection],
        *,
        replace: bool = False,
    ) -> PersistedSource:
        source_id, version_id = self._source_ids(source)
        section_ids: list[str] = []
        file_sources: list[str] = []
        records: list[dict[str, object]] = []

        for section in sections:
            section_id = stable_id(
                "sec", version_id, section.anchor, section.content_sha256, length=40
            )
            file_source = f"src_{source_id[4:16]}__sec_{section_id[4:20]}.md"
            section_ids.append(section_id)
            file_sources.append(file_source)
            records.append(
                {
                    "id": section_id,
                    "source_version_id": version_id,
                    "anchor": section.anchor,
                    "title": section.title,
                    "content": section.content,
                    "search_text": self.tokenize(f"{section.title}\n{section.content}"),
                    "content_sha256": section.content_sha256,
                    "file_source": file_source,
                    "alignment_group_id": section.alignment_group_id,
                    "alignment_section_id": section.alignment_section_id,
                    "alignment_confidence": section.alignment_confidence,
                    "metadata_json": _json_dump(section.metadata),
                }
            )

        async with self.database.transaction() as connection:
            await self._upsert_source_header(connection, source, source_id, version_id)
            await self._upsert_source_document(connection, source, version_id)
            if replace:
                # The BM25 index is maintained by PostgreSQL, so deleting the
                # source rows is sufficient and cannot leave a search shadow table.
                await self.database.execute(
                    "DELETE FROM sections WHERE source_version_id = :source_version_id",
                    {"source_version_id": version_id},
                    connection=connection,
                )
            await self.database.execute_many(
                """
                INSERT INTO sections(
                    id, source_version_id, anchor, title, content, search_text,
                    content_sha256, file_source, alignment_group_id,
                    alignment_section_id, alignment_confidence, metadata_json
                ) VALUES (
                    :id, :source_version_id, :anchor, :title, :content, :search_text,
                    :content_sha256, :file_source, :alignment_group_id,
                    :alignment_section_id, :alignment_confidence,
                    CAST(:metadata_json AS jsonb)
                )
                ON CONFLICT (id) DO NOTHING
                """,
                records,
                connection=connection,
            )

        return PersistedSource(
            source_id=source_id,
            source_version_id=version_id,
            section_ids=section_ids,
            file_sources=file_sources,
        )

    async def register_document(self, source: SourceDescriptor) -> str | None:
        """Register a manifest document even when its content is deduplicated."""

        source_id, version_id = self._source_ids(source)
        async with self.database.transaction() as connection:
            await self._upsert_source_header(connection, source, source_id, version_id)
            return await self._upsert_source_document(connection, source, version_id)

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

    async def _upsert_source_header(
        self,
        connection: AsyncConnection,
        source: SourceDescriptor,
        source_id: str,
        version_id: str,
    ) -> None:
        await self.database.execute(
            """
            INSERT INTO sources(
                id, canonical_url, repository_url, product, source_tier,
                license_id, license_url
            ) VALUES (
                :id, :canonical_url, :repository_url, :product, :source_tier,
                :license_id, :license_url
            )
            ON CONFLICT (id) DO UPDATE SET
                repository_url = EXCLUDED.repository_url,
                source_tier = EXCLUDED.source_tier,
                license_id = EXCLUDED.license_id,
                license_url = EXCLUDED.license_url
            """,
            {
                "id": source_id,
                "canonical_url": source.canonical_url,
                "repository_url": source.repository_url,
                "product": source.product,
                "source_tier": source.source_tier,
                "license_id": source.license_id,
                "license_url": source.license_url,
            },
            connection=connection,
        )
        await self.database.execute(
            """
            INSERT INTO source_versions(
                id, source_id, language, product_version, commit_sha,
                content_sha256, fetched_at, metadata_json
            ) VALUES (
                :id, :source_id, :language, :product_version, :commit_sha,
                :content_sha256, :fetched_at, CAST(:metadata_json AS jsonb)
            )
            ON CONFLICT (id) DO UPDATE SET
                fetched_at = EXCLUDED.fetched_at,
                metadata_json = EXCLUDED.metadata_json
            """,
            {
                "id": version_id,
                "source_id": source_id,
                "language": source.language,
                "product_version": source.product_version,
                "commit_sha": source.commit_sha,
                "content_sha256": source.content_sha256,
                "fetched_at": source.fetched_at,
                "metadata_json": _json_dump(source.metadata),
            },
            connection=connection,
        )

    async def _upsert_source_document(
        self,
        connection: AsyncConnection,
        source: SourceDescriptor,
        version_id: str,
    ) -> str | None:
        metadata = source.metadata
        document_id = str(metadata.get("document_id") or "").strip()
        if not document_id:
            return None
        alias_id = stable_id("doc", document_id, length=40)
        await self.database.execute(
            """
            INSERT INTO source_documents(
                id, document_id, source_version_id, source_path, source_url,
                original_path, normalized_path, metadata_json, updated_at
            ) VALUES (
                :id, :document_id, :source_version_id, :source_path, :source_url,
                :original_path, :normalized_path, CAST(:metadata_json AS jsonb), now()
            )
            ON CONFLICT (document_id) DO UPDATE SET
                source_version_id = EXCLUDED.source_version_id,
                source_path = EXCLUDED.source_path,
                source_url = EXCLUDED.source_url,
                original_path = EXCLUDED.original_path,
                normalized_path = EXCLUDED.normalized_path,
                metadata_json = EXCLUDED.metadata_json,
                updated_at = now()
            """,
            {
                "id": alias_id,
                "document_id": document_id,
                "source_version_id": version_id,
                "source_path": str(metadata.get("source_path") or ""),
                "source_url": str(metadata.get("source_url") or ""),
                "original_path": str(metadata.get("original_path") or ""),
                "normalized_path": str(metadata.get("normalized_path") or ""),
                "metadata_json": _json_dump(metadata),
            },
            connection=connection,
        )
        return alias_id

    async def get_source_documents(self, source_version_id: str) -> list[dict[str, Any]]:
        rows = await self.database.fetch_all(
            """
            SELECT id, document_id, source_version_id, source_path, source_url,
                   original_path, normalized_path, metadata_json
            FROM source_documents
            WHERE source_version_id = :source_version_id
            ORDER BY document_id
            """,
            {"source_version_id": source_version_id},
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
                "metadata": _json_object(row["metadata_json"]),
            }
            for row in rows
        ]

    async def get_section(self, section_id: str) -> SectionRecord | None:
        row = await self.database.fetch_one(
            f"{SECTION_SELECT} WHERE sec.id = :section_id",
            {"section_id": section_id},
        )
        return SectionRecord.from_row(dict(row)) if row else None

    async def get_by_file_source(self, file_source: str) -> SectionRecord | None:
        row = await self.database.fetch_one(
            f"{SECTION_SELECT} WHERE sec.file_source = :file_source",
            {"file_source": file_source},
        )
        return SectionRecord.from_row(dict(row)) if row else None

    async def get_aligned(self, section_id: str, limit: int = 4) -> list[SectionRecord]:
        section = await self.get_section(section_id)
        if not section or not section.alignment_section_id:
            return []
        rows = await self.database.fetch_all(
            f"{SECTION_SELECT} "
            "WHERE sec.alignment_section_id = :alignment_section_id "
            "AND sec.id <> :section_id "
            "AND src.product = :product "
            "ORDER BY sec.alignment_confidence DESC NULLS LAST "
            "LIMIT :limit",
            {
                "alignment_section_id": section.alignment_section_id,
                "section_id": section_id,
                "product": "kubernetes",
                "limit": limit,
            },
        )
        return [SectionRecord.from_row(dict(row)) for row in rows]


def _json_dump(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _json_object(value: object) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        decoded = json.loads(value or "{}")
        return decoded if isinstance(decoded, dict) else {}
    return {}
