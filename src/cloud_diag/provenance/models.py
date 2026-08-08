from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from cloud_diag.provenance.hashing import sha256_text

_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class SourceDescriptor(BaseModel):
    canonical_url: str
    repository_url: str
    product: Literal["kubernetes", "helm", "docker", "other"]
    source_tier: Literal["official", "curated", "incident"] = "official"
    language: Literal["zh-CN", "en", "mixed"]
    product_version: str = Field(min_length=1, max_length=80)
    commit_sha: str = Field(min_length=1, max_length=80)
    license_id: str = Field(min_length=1, max_length=80)
    license_url: str
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("canonical_url", "repository_url", "license_url")
    @classmethod
    def require_url(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("A complete HTTP(S) URL is required")
        return value

    @model_validator(mode="after")
    def require_reproducible_official_source(self) -> SourceDescriptor:
        if self.source_tier == "official" and not _COMMIT_RE.fullmatch(self.commit_sha):
            raise ValueError("Official sources require a full 40-character Git commit SHA")
        if self.source_tier == "official" and any(
            not value.startswith("https://")
            for value in (self.canonical_url, self.repository_url, self.license_url)
        ):
            raise ValueError("Official source, repository and license URLs must use HTTPS")
        return self


class NormalizedSection(BaseModel):
    anchor: str = Field(min_length=1, max_length=400)
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)
    alignment_group_id: str | None = None
    alignment_section_id: str | None = None
    alignment_confidence: float | None = Field(default=None, ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def content_sha256(self) -> str:
        return sha256_text(self.content)


class PersistedSource(BaseModel):
    source_id: str
    source_version_id: str
    section_ids: list[str]
    file_sources: list[str]
