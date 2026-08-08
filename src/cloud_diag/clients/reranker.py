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
        if not self.settings.enabled or not candidates:
            return candidates[: self.settings.top_n]
        response = await self._client.post(
            "/rerank",
            json={
                "model": self.settings.model,
                "query": query,
                "documents": [item.text for item in candidates],
                "top_n": min(self.settings.top_n, len(candidates)),
                "return_documents": False,
            },
        )
        if not response.is_success:
            return candidates[: self.settings.top_n]
        payload: Any = response.json()
        results = payload.get("results", []) if isinstance(payload, dict) else []
        reranked: list[Candidate] = []
        for rank, result in enumerate(results, start=1):
            if not isinstance(result, dict):
                continue
            index = result.get("index")
            score = result.get("relevance_score")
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
        return reranked or candidates[: self.settings.top_n]
