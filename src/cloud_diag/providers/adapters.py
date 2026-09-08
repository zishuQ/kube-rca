from __future__ import annotations

import json
from typing import Any

import httpx

from cloud_diag.config import ModelTarget, ProviderSettings
from cloud_diag.providers.models import AdapterResult, ProviderError, TokenUsage


class ProviderAdapterClient:
    """HTTP adapter that exposes JSON generation without provider SDK lock-in."""

    def __init__(
        self,
        settings: ProviderSettings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        headers = {"Content-Type": "application/json"}
        headers.update(settings.extra_headers)
        api_key = settings.resolved_api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._client = httpx.AsyncClient(
            base_url=f"{settings.base_url.rstrip('/')}/",
            headers=headers,
            timeout=settings.timeout_seconds,
            transport=transport,
            trust_env=False,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def generate_json(
        self,
        target: ModelTarget,
        system: str,
        user: str,
        *,
        timeout: float | None = None,
    ) -> AdapterResult:
        if not self.settings.configured:
            raise ProviderError("MISSING_API_KEY", retryable=False)
        if self.settings.adapter == "openai_responses":
            return await self._responses(target, system, user, timeout=timeout)
        return await self._chat_completions(target, system, user, timeout=timeout)

    async def probe_models(self) -> tuple[list[str], int]:
        if not self.settings.configured:
            raise ProviderError("MISSING_API_KEY", retryable=False)
        import time

        started = time.monotonic()
        response = await self._request("GET", "models")
        elapsed_ms = int((time.monotonic() - started) * 1000)
        payload = self._response_json(response)
        data = payload.get("data", [])
        visible = [
            str(item["id"])
            for item in data
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]
        return visible, elapsed_ms

    async def _responses(
        self,
        target: ModelTarget,
        system: str,
        user: str,
        *,
        timeout: float | None = None,
    ) -> AdapterResult:
        body: dict[str, Any] = {
            "model": target.model,
            "instructions": system,
            "input": user,
            "store": False,
        }
        if target.max_output_tokens is not None:
            body["max_output_tokens"] = target.max_output_tokens
        if target.temperature is not None:
            body["temperature"] = target.temperature
        if target.reasoning_effort is not None:
            body["reasoning"] = {"effort": target.reasoning_effort}
        response = await self._request("POST", "responses", json=body, timeout=timeout)
        payload = self._response_json(response)
        text = _responses_output_text(payload)
        return AdapterResult(payload=_parse_json_object(text), usage=_responses_usage(payload))

    async def _chat_completions(
        self,
        target: ModelTarget,
        system: str,
        user: str,
        *,
        timeout: float | None = None,
    ) -> AdapterResult:
        body: dict[str, Any] = {
            "model": target.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if target.max_output_tokens is not None:
            body["max_tokens"] = target.max_output_tokens
        if target.temperature is not None:
            body["temperature"] = target.temperature
        if target.reasoning_effort is not None:
            body["reasoning_effort"] = target.reasoning_effort
        if self.settings.supports_json_mode:
            body["response_format"] = {"type": "json_object"}
        response = await self._request("POST", "chat/completions", json=body, timeout=timeout)
        payload = self._response_json(response)
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("INVALID_RESPONSE", retryable=False) from exc
        if not isinstance(content, str):
            raise ProviderError("INVALID_RESPONSE", retryable=False)
        return AdapterResult(payload=_parse_json_object(content), usage=_chat_usage(payload))

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, path, json=json, timeout=timeout)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise ProviderError("NETWORK_ERROR", retryable=True) from exc
        if not response.is_success:
            status = response.status_code
            retryable = status in {408, 409, 425, 429} or status >= 500
            raise ProviderError(f"HTTP_{status}", retryable=retryable)
        return response

    @staticmethod
    def _response_json(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise ProviderError("INVALID_RESPONSE", retryable=False) from exc
        if not isinstance(payload, dict):
            raise ProviderError("INVALID_RESPONSE", retryable=False)
        return payload


def _parse_json_object(value: str) -> dict[str, Any]:
    text = value.strip()
    if text.startswith("```") and text.endswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]).strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as original_error:
        decoder = json.JSONDecoder()
        payload = None
        for index, character in enumerate(text):
            if character != "{":
                continue
            try:
                candidate, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                payload = candidate
                break
        if payload is None:
            raise ProviderError("INVALID_JSON", retryable=False) from original_error
    if not isinstance(payload, dict):
        raise ProviderError("INVALID_JSON", retryable=False)
    return payload


def _responses_output_text(payload: dict[str, Any]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str):
        return direct
    output = payload.get("output", [])
    if not isinstance(output, list):
        raise ProviderError("INVALID_RESPONSE", retryable=False)
    texts: list[str] = []
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        content = item.get("content", [])
        if not isinstance(content, list):
            continue
        for part in content:
            if (
                isinstance(part, dict)
                and part.get("type") == "output_text"
                and isinstance(part.get("text"), str)
            ):
                texts.append(part["text"])
    if not texts:
        raise ProviderError("INVALID_RESPONSE", retryable=False)
    return "\n".join(texts)


def _chat_usage(payload: dict[str, Any]) -> TokenUsage:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return TokenUsage()
    return TokenUsage(
        input_tokens=_nonnegative_int(usage.get("prompt_tokens")),
        output_tokens=_nonnegative_int(usage.get("completion_tokens")),
        total_tokens=_nonnegative_int(usage.get("total_tokens")),
    )


def _responses_usage(payload: dict[str, Any]) -> TokenUsage:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return TokenUsage()
    return TokenUsage(
        input_tokens=_nonnegative_int(usage.get("input_tokens")),
        output_tokens=_nonnegative_int(usage.get("output_tokens")),
        total_tokens=_nonnegative_int(usage.get("total_tokens")),
    )


def _nonnegative_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
