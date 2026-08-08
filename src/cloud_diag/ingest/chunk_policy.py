from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from cloud_diag.ingest.normalizers.base import DocumentKind


class ChunkingConfig(BaseModel):
    strategy: Literal[
        "fixed_token", "recursive_character", "semantic_vector", "paragraph_semantic"
    ]
    params: dict[str, Any] = Field(default_factory=dict)

    def as_api_payload(self) -> dict[str, Any]:
        return {"strategy": self.strategy, "params": self.params}


class ChunkPolicy:
    def choose(self, kind: DocumentKind) -> ChunkingConfig:
        if kind == "logs":
            return ChunkingConfig(
                strategy="fixed_token",
                params={"chunk_token_size": 600, "chunk_overlap_token_size": 80},
            )
        if kind in {
            "kubernetes_yaml",
            "helm",
            "dockerfile",
            "docker_compose",
            "events",
        }:
            return ChunkingConfig(
                strategy="recursive_character",
                params={"chunk_token_size": 900, "chunk_overlap_token_size": 100},
            )
        if kind == "markdown":
            return ChunkingConfig(
                strategy="recursive_character",
                params={"chunk_token_size": 900, "chunk_overlap_token_size": 100},
            )
        return ChunkingConfig(
            strategy="recursive_character",
            params={"chunk_token_size": 900, "chunk_overlap_token_size": 100},
        )
