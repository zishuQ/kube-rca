from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SectionRecord:
    id: str
    source_version_id: str
    source_id: str
    canonical_url: str
    repository_url: str
    product: str
    source_tier: str
    license_id: str
    license_url: str
    language: str
    product_version: str
    commit_sha: str
    anchor: str
    title: str
    content: str
    content_sha256: str
    file_source: str
    alignment_group_id: str | None
    alignment_section_id: str | None
    alignment_confidence: float | None
    metadata: dict[str, Any]

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> SectionRecord:
        raw_metadata = row.get("metadata_json") or {}
        metadata = (
            raw_metadata
            if isinstance(raw_metadata, dict)
            else json.loads(str(raw_metadata or "{}"))
        )
        return cls(
            id=str(row["id"]),
            source_version_id=str(row["source_version_id"]),
            source_id=str(row["source_id"]),
            canonical_url=str(row["canonical_url"]),
            repository_url=str(row["repository_url"]),
            product=str(row["product"]),
            source_tier=str(row["source_tier"]),
            license_id=str(row["license_id"]),
            license_url=str(row["license_url"]),
            language=str(row["language"]),
            product_version=str(row["product_version"]),
            commit_sha=str(row["commit_sha"]),
            anchor=str(row["anchor"]),
            title=str(row["title"]),
            content=str(row["content"]),
            content_sha256=str(row["content_sha256"]),
            file_source=str(row["file_source"]),
            alignment_group_id=row["alignment_group_id"],
            alignment_section_id=row["alignment_section_id"],
            alignment_confidence=row["alignment_confidence"],
            metadata=metadata,
        )


SECTION_SELECT = """
SELECT sec.*, sv.source_id, sv.language, sv.product_version, sv.commit_sha,
       src.canonical_url, src.repository_url, src.product, src.source_tier,
       src.license_id, src.license_url
FROM sections sec
JOIN source_versions sv ON sv.id = sec.source_version_id
JOIN sources src ON src.id = sv.source_id
"""
