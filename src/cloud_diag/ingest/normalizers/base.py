from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel, Field

from cloud_diag.provenance.models import NormalizedSection

DocumentKind = Literal[
    "markdown",
    "kubernetes_yaml",
    "helm",
    "dockerfile",
    "docker_compose",
    "events",
    "logs",
    "text",
]


class DocumentInput(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    kind: DocumentKind
    content: str = Field(min_length=1, max_length=2_000_000)


class NormalizationContext(BaseModel):
    product: str
    language: str
    product_version: str
    document_path: str


class BaseNormalizer(ABC):
    kinds: frozenset[DocumentKind]

    @abstractmethod
    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        raise NotImplementedError


class PlainTextNormalizer(BaseNormalizer):
    kinds = frozenset({"text"})

    def normalize(
        self, document: DocumentInput, context: NormalizationContext
    ) -> list[NormalizedSection]:
        title = document.path.rsplit("/", 1)[-1]
        return [
            NormalizedSection(
                anchor="document",
                title=title,
                content=document.content.strip(),
                metadata={
                    "kind": document.kind,
                    "path": document.path,
                    "normalization_version": "v1",
                },
            )
        ]


class NormalizerRegistry:
    def __init__(self, normalizers: list[BaseNormalizer]) -> None:
        self._normalizers = normalizers

    def for_kind(self, kind: DocumentKind) -> BaseNormalizer:
        for normalizer in self._normalizers:
            if kind in normalizer.kinds:
                return normalizer
        raise ValueError(f"No normalizer registered for document kind: {kind}")
