from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from sqlite3 import Connection
from typing import Any

from cloud_diag.db.connection import Database
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.retrieval.metadata import EntityExtraction, EntityMention, HybridEntityExtractor


@dataclass(frozen=True, slots=True)
class EntityIndexResult:
    indexed: bool
    entity_count: int
    relation_count: int


class EntityIndex:
    """Persistent, rebuildable entity and high-confidence relation sidecar."""

    def __init__(self, database: Database, extractor: HybridEntityExtractor) -> None:
        self.database = database
        self.extractor = extractor

    def index_section(
        self,
        section_id: str,
        content_sha256: str,
        title: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        *,
        force: bool = False,
    ) -> EntityIndexResult:
        state = self.database.fetch_one(
            """
            SELECT content_sha256, extractor_version, status, entity_count, relation_count
            FROM section_entity_index WHERE section_id = ?
            """,
            (section_id,),
        )
        if (
            not force
            and state is not None
            and state["status"] == "success"
            and state["content_sha256"] == content_sha256
            and state["extractor_version"] == self.extractor.version
        ):
            return EntityIndexResult(
                indexed=False,
                entity_count=int(state["entity_count"]),
                relation_count=int(state["relation_count"]),
            )

        try:
            extraction = self.extractor.extract(content, title, metadata)
            with self.database.transaction() as connection:
                self._replace_section(
                    connection,
                    section_id,
                    content_sha256,
                    extraction,
                )
        except Exception as exc:
            self._record_failure(section_id, content_sha256, type(exc).__name__)
            raise
        return EntityIndexResult(
            indexed=True,
            entity_count=len(extraction.entities),
            relation_count=len(extraction.relations),
        )

    def _replace_section(
        self,
        connection: Connection,
        section_id: str,
        content_sha256: str,
        extraction: EntityExtraction,
    ) -> None:
        connection.execute("DELETE FROM knowledge_relations WHERE section_id = ?", (section_id,))
        connection.execute("DELETE FROM entity_mentions WHERE section_id = ?", (section_id,))
        entity_ids: dict[tuple[str, str], str] = {}
        for mention in extraction.entities:
            entity_id = self._upsert_entity(connection, mention)
            entity_ids[(mention.canonical_name.casefold(), mention.entity_type)] = entity_id
            mention_id = stable_id(
                "mention",
                section_id,
                entity_id,
                mention.surface_text,
                mention.extractor,
                length=40,
            )
            connection.execute(
                """
                INSERT INTO entity_mentions(
                    id, section_id, entity_id, surface_text, extractor,
                    confidence, start_char, end_char
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mention_id,
                    section_id,
                    entity_id,
                    mention.surface_text,
                    mention.extractor,
                    mention.confidence,
                    mention.start_char,
                    mention.end_char,
                ),
            )

        for relation in extraction.relations:
            source_id = entity_ids.get((relation.source_name.casefold(), relation.source_type))
            target_id = entity_ids.get((relation.target_name.casefold(), relation.target_type))
            if source_id is None or target_id is None or source_id == target_id:
                continue
            relation_id = stable_id(
                "relation",
                section_id,
                source_id,
                relation.relation_type,
                target_id,
                length=40,
            )
            connection.execute(
                """
                INSERT INTO knowledge_relations(
                    id, section_id, source_entity_id, target_entity_id,
                    relation_type, extractor, confidence, evidence_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    relation_id,
                    section_id,
                    source_id,
                    target_id,
                    relation.relation_type,
                    relation.extractor,
                    relation.confidence,
                    relation.evidence_text,
                ),
            )
        connection.execute(
            """
            INSERT INTO section_entity_index(
                section_id, content_sha256, extractor_version, status,
                entity_count, relation_count, error_code, updated_at
            ) VALUES (?, ?, ?, 'success', ?, ?, NULL, CURRENT_TIMESTAMP)
            ON CONFLICT(section_id) DO UPDATE SET
                content_sha256=excluded.content_sha256,
                extractor_version=excluded.extractor_version,
                status='success',
                entity_count=excluded.entity_count,
                relation_count=excluded.relation_count,
                error_code=NULL,
                updated_at=CURRENT_TIMESTAMP
            """,
            (
                section_id,
                content_sha256,
                self.extractor.version,
                len(extraction.entities),
                len(extraction.relations),
            ),
        )

    @staticmethod
    def _upsert_entity(connection: Connection, mention: EntityMention) -> str:
        normalized_name = mention.canonical_name.casefold().strip()
        entity_id = stable_id("entity", mention.entity_type, normalized_name, length=40)
        connection.execute(
            """
            INSERT INTO knowledge_entities(
                id, canonical_name, normalized_name, entity_type, updated_at
            ) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(normalized_name, entity_type) DO UPDATE SET
                canonical_name=excluded.canonical_name,
                updated_at=CURRENT_TIMESTAMP
            """,
            (entity_id, mention.canonical_name, normalized_name, mention.entity_type),
        )
        connection.execute(
            """
            INSERT INTO entity_aliases(entity_id, alias, normalized_alias, extractor)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(entity_id, normalized_alias) DO UPDATE SET
                alias=excluded.alias,
                extractor=excluded.extractor
            """,
            (
                entity_id,
                mention.surface_text,
                mention.surface_text.casefold().strip(),
                mention.extractor,
            ),
        )
        return entity_id

    def _record_failure(
        self, section_id: str, content_sha256: str, error_code: str
    ) -> None:
        self.database.execute(
            """
            INSERT INTO section_entity_index(
                section_id, content_sha256, extractor_version, status,
                entity_count, relation_count, error_code, updated_at
            ) VALUES (?, ?, ?, 'failed', 0, 0, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(section_id) DO UPDATE SET
                content_sha256=excluded.content_sha256,
                extractor_version=excluded.extractor_version,
                status='failed',
                entity_count=0,
                relation_count=0,
                error_code=excluded.error_code,
                updated_at=CURRENT_TIMESTAMP
            """,
            (section_id, content_sha256, self.extractor.version, error_code),
        )

    def section_graph(self, section_ids: Sequence[str]) -> dict[str, list[dict[str, object]]]:
        unique_ids = list(dict.fromkeys(section_ids))
        if not unique_ids:
            return {"entities": [], "relationships": []}
        placeholders = ",".join("?" for _ in unique_ids)
        entity_rows = self.database.fetch_all(
            f"""
            SELECT em.section_id, ent.id AS entity_id, ent.canonical_name,
                   ent.entity_type, em.surface_text, em.extractor, em.confidence
            FROM entity_mentions AS em
            JOIN knowledge_entities AS ent ON ent.id = em.entity_id
            WHERE em.section_id IN ({placeholders})
            ORDER BY em.section_id, em.confidence DESC, ent.canonical_name
            """,
            unique_ids,
        )
        relation_rows = self.database.fetch_all(
            f"""
            SELECT rel.id, rel.section_id, rel.relation_type, rel.extractor,
                   rel.confidence, rel.evidence_text,
                   source.id AS source_entity_id,
                   source.canonical_name AS source_name,
                   source.entity_type AS source_type,
                   target.id AS target_entity_id,
                   target.canonical_name AS target_name,
                   target.entity_type AS target_type
            FROM knowledge_relations AS rel
            JOIN knowledge_entities AS source ON source.id = rel.source_entity_id
            JOIN knowledge_entities AS target ON target.id = rel.target_entity_id
            WHERE rel.section_id IN ({placeholders})
            ORDER BY rel.section_id, rel.confidence DESC, rel.relation_type
            """,
            unique_ids,
        )
        entities: dict[str, dict[str, object]] = {}
        for row in entity_rows:
            entity_id = str(row["entity_id"])
            item = entities.setdefault(
                entity_id,
                {
                    "entity_id": entity_id,
                    "entity_name": str(row["canonical_name"]),
                    "entity_type": str(row["entity_type"]),
                    "source": str(row["extractor"]),
                    "confidence": float(row["confidence"]),
                    "section_ids": [],
                },
            )
            section_list = item["section_ids"]
            if isinstance(section_list, list) and row["section_id"] not in section_list:
                section_list.append(str(row["section_id"]))
        return {
            "entities": list(entities.values()),
            "relationships": [dict(row) for row in relation_rows],
        }

    def related_sections(
        self, section_ids: Sequence[str], limit: int = 12
    ) -> list[dict[str, object]]:
        """Return bounded graph neighbors through high-signal shared entities."""
        unique_ids = list(dict.fromkeys(section_ids))[:20]
        if not unique_ids or limit <= 0:
            return []
        placeholders = ",".join("?" for _ in unique_ids)
        rows = self.database.fetch_all(
            f"""
            WITH seeds AS (
                SELECT DISTINCT em.entity_id
                FROM entity_mentions AS em
                JOIN knowledge_entities AS ent ON ent.id = em.entity_id
                WHERE em.section_id IN ({placeholders})
                  AND ent.entity_type IN (
                      'diagnostic_signal', 'resource_name', 'component'
                  )
            ),
            frequencies AS (
                SELECT em.entity_id, COUNT(DISTINCT em.section_id) AS frequency
                FROM entity_mentions AS em
                JOIN seeds ON seeds.entity_id = em.entity_id
                GROUP BY em.entity_id
            )
            SELECT em.section_id, ent.id AS entity_id,
                   ent.canonical_name AS matched_entity, ent.entity_type,
                   MAX(em.confidence) AS confidence,
                   CASE ent.entity_type
                       WHEN 'diagnostic_signal' THEN 4
                       WHEN 'resource_name' THEN 3
                       WHEN 'component' THEN 2
                       ELSE 1
                   END AS type_weight,
                   MIN(freq.frequency) AS frequency
            FROM entity_mentions AS em
            JOIN seeds ON seeds.entity_id = em.entity_id
            JOIN frequencies AS freq ON freq.entity_id = em.entity_id
            JOIN knowledge_entities AS ent ON ent.id = em.entity_id
            WHERE em.section_id NOT IN ({placeholders})
              AND freq.frequency <= 200
            GROUP BY em.section_id, ent.id, ent.canonical_name, ent.entity_type
            ORDER BY type_weight DESC, confidence DESC, frequency ASC, em.section_id
            LIMIT ?
            """,
            [*unique_ids, *unique_ids, limit],
        )
        return [dict(row) for row in rows]

    def progress(self) -> dict[str, int]:
        row = self.database.fetch_one(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN idx.status = 'success'
                                 AND idx.extractor_version = ?
                                 AND idx.content_sha256 = sec.content_sha256
                            THEN 1 ELSE 0 END) AS success,
                   SUM(CASE WHEN idx.status = 'failed'
                            THEN 1 ELSE 0 END) AS failed
            FROM sections AS sec
            LEFT JOIN section_entity_index AS idx ON idx.section_id = sec.id
            """,
            (self.extractor.version,),
        )
        return {
            "total": int(row["total"] or 0) if row else 0,
            "success": int(row["success"] or 0) if row else 0,
            "failed": int(row["failed"] or 0) if row else 0,
        }

    @staticmethod
    def decode_metadata(value: object) -> dict[str, Any]:
        try:
            payload = json.loads(str(value or "{}"))
        except (TypeError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}
