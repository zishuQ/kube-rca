from __future__ import annotations

import json
from typing import Any

import httpx

from cloud_diag.config import LLMSettings


class LLMError(RuntimeError):
    pass


class OpenAICompatibleLLMClient:
    def __init__(self, settings: LLMSettings, transport: httpx.AsyncBaseTransport | None = None):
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

    async def generate_json(self, system: str, user: str) -> dict[str, Any]:
        if not self.settings.enabled:
            raise LLMError("LLM is not configured")
        response = await self._client.post(
            "/chat/completions",
            json={
                "model": self.settings.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0,
                "max_tokens": self.settings.max_output_tokens,
                "response_format": {"type": "json_object"},
            },
        )
        if not response.is_success:
            raise LLMError(f"LLM request failed with HTTP {response.status_code}")
        payload = response.json()
        try:
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMError("LLM returned an invalid JSON response") from exc
        if not isinstance(parsed, dict):
            raise LLMError("LLM JSON response must be an object")
        return parsed
