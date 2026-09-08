from __future__ import annotations

import asyncio
from typing import Protocol

from pydantic import BaseModel, Field

from cloud_diag.ingest.redaction import redact_secrets
from cloud_diag.retrieval.models import QueryVariant
from cloud_diag.retrieval.terminology import TerminologyGuard


class JSONGenerator(Protocol):
    async def generate_json(self, system: str, user: str) -> dict[str, object]: ...


class _HyDEResponse(BaseModel):
    hypothesis: str = Field(min_length=40, max_length=4000)


class HyDEGenerator:
    """Creates an ephemeral mechanism hypothesis used only as a vector query."""

    def __init__(
        self,
        guard: TerminologyGuard,
        llm: JSONGenerator | None = None,
        *,
        timeout_ms: int = 3000,
        max_chars: int = 1800,
    ) -> None:
        self.guard = guard
        self.llm = llm
        self.timeout_seconds = timeout_ms / 1000
        self.max_chars = max_chars

    async def generate(self, variant: QueryVariant) -> str | None:
        if self.llm is None:
            return None
        query = redact_secrets(variant.query)
        protected = self.guard.extract(query)
        system = (
            "Return JSON only. Write a short hypothetical Kubernetes failure mechanism "
            "for semantic retrieval, not an answer. Do not invent commands, citations, "
            "facts, credentials, or secrets. "
            "Keep every protected technical term exactly unchanged."
        )
        user = (
            f"Redacted retrieval question: {query[:4000]}\n"
            f"Protected terms: {protected}\n"
            'Return {"hypothesis":"40-1800 character hypothetical mechanism text"}.'
        )
        try:
            async with asyncio.timeout(self.timeout_seconds):
                payload = await self.llm.generate_json(system, user)
            hypothesis = _HyDEResponse.model_validate(payload).hypothesis.strip()
        except Exception:
            return None
        if not self.guard.assert_preserved(query, hypothesis):
            return None
        return hypothesis[: self.max_chars]
