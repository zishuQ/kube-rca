from __future__ import annotations

from typing import Any

import httpx

from cloud_diag.config import RerankerSettings
from cloud_diag.retrieval.models import Candidate


class RerankerClient:
    def __init__(
        self, settings: RerankerSettings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        headers = {"Content-Type": "application/json"}
        if settings.api_key:
            headers["Authorization"] = f"Bearer {settings.api_key.get_secret_value()}"
        self._client = httpx.AsyncClient(
            base_url=(settings.base_url or "http://disabled").rstrip("/"),
            headers=headers,
            timeout=settings.timeout_seconds,
            transport=transport,
            trust_env=False,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def rerank(self, query: str, candidates: list[Candidate]) -> list[Candidate]:
        reranked, _ = await self.rerank_with_status(query, candidates)
        return reranked

    async def rerank_with_status(
        self, query: str, candidates: list[Candidate]
    ) -> tuple[list[Candidate], str]:
        if not self.settings.enabled or not candidates:
            return candidates[: self.settings.top_n], "skipped"
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "query": query,
            "documents": [item.text for item in candidates],
            "top_n": min(self.settings.top_n, len(candidates)),
        }
        if self.settings.adapter == "compat":
            payload["return_documents"] = False
        try:
            response = await self._client.post(
                "/api/rerank" if self.settings.adapter == "ollama" else "/rerank",
                json=payload,
            )
        except httpx.HTTPError:
            return candidates[: self.settings.top_n], "fallback"
        if not response.is_success:
            return candidates[: self.settings.top_n], "fallback"
        try:
            response_payload: Any = response.json()
        except ValueError:
            return candidates[: self.settings.top_n], "fallback"
        if isinstance(response_payload, dict):
            results = response_payload.get("results", response_payload.get("data", []))
        else:
            results = []
        if not isinstance(results, list):
            results = []
        reranked: list[Candidate] = []
        for rank, result in enumerate(results, start=1):
            if not isinstance(result, dict):
                continue
            index = result.get("index")
            score = result.get("relevance_score", result.get("score"))
            if isinstance(index, str) and index.isdigit():
                index = int(index)
            if not isinstance(index, int) or not 0 <= index < len(candidates):
                continue
            reranked.append(
                candidates[index].model_copy(
                    update={
                        "rank": rank,
                        "rerank_score": float(score) if isinstance(score, float | int) else None,
                    }
                )
            )
        return (
            (reranked, "ok") if reranked else (candidates[: self.settings.top_n], "fallback")
        )

    async def probe(self) -> bool:
        if not self.settings.enabled:
            return False
        sample = Candidate(
            id="rerank-probe", section_id="rerank-probe", text="Kubernetes probe document.",
            title="probe", file_source="probe", language="en", source_url="https://example.invalid",
            source_anchor="", source_tier="official", product="kubernetes", product_version="",
            commit_sha="", content_sha256="", retriever="probe", query_variant_id="probe", rank=1,
        )
        _, status = await self.rerank_with_status("Kubernetes probe", [sample])
        return status == "ok"
