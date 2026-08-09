from __future__ import annotations

import json

import httpx
import pytest

from cloud_diag.config import (
    ModelGatewaySettings,
    ModelRoleSettings,
    ModelTarget,
    ProviderSettings,
)
from cloud_diag.providers.adapters import _parse_json_object
from cloud_diag.providers.gateway import ModelGateway, ModelGatewayError
from cloud_diag.providers.tracing import capture_model_calls


async def test_gateway_falls_back_to_responses_and_records_safe_trace() -> None:
    requests: list[tuple[str, dict[str, object]]] = []

    def failed_chat(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(503, json={"error": {"message": "upstream secret detail"}})

    def successful_responses(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append((request.url.path, body))
        return httpx.Response(
            200,
            json={
                "output": [
                    {"type": "reasoning", "summary": [{"text": "never expose this"}]},
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": '{"claims": []}'}],
                    },
                ],
                "usage": {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16},
            },
        )

    settings = ModelGatewaySettings(
        providers={
            "deepseek": ProviderSettings(
                adapter="openai_compatible",
                base_url="https://api.deepseek.com",
                requires_api_key=False,
                max_retries=0,
            ),
            "openai": ProviderSettings(
                adapter="openai_responses",
                base_url="https://api.openai.com/v1",
                requires_api_key=False,
                max_retries=0,
            ),
        },
        roles={
            "answer": ModelRoleSettings(
                targets=[
                    ModelTarget(provider="deepseek", model="deepseek-v4-flash"),
                    ModelTarget(provider="openai", model="gpt-5.6-terra"),
                ]
            )
        },
    )
    gateway = ModelGateway(
        settings,
        transports={
            "deepseek": httpx.MockTransport(failed_chat),
            "openai": httpx.MockTransport(successful_responses),
        },
    )
    with capture_model_calls() as traces:
        result = await gateway.generate_json("answer", "JSON only", "diagnose")
    await gateway.close()

    assert result == {"claims": []}
    assert [request[0] for request in requests] == ["/chat/completions", "/v1/responses"]
    assert requests[1][1]["store"] is False
    assert "tools" not in requests[1][1]
    assert [trace.status for trace in traces] == ["error", "success"]
    assert traces[1].fallback is True
    assert traces[1].usage.total_tokens == 16
    serialized = json.dumps([trace.model_dump() for trace in traces])
    assert "never expose this" not in serialized
    assert "upstream secret detail" not in serialized


async def test_provider_probe_only_returns_selected_visible_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/models"
        return httpx.Response(
            200,
            json={"data": [{"id": "deepseek-v4-flash"}, {"id": "unselected-model"}]},
        )

    settings = ModelGatewaySettings(
        providers={
            "deepseek": ProviderSettings(
                base_url="https://api.deepseek.com", requires_api_key=False
            )
        },
        roles={
            "rewrite": ModelRoleSettings(
                targets=[ModelTarget(provider="deepseek", model="deepseek-v4-flash")]
            )
        },
    )
    gateway = ModelGateway(
        settings, transports={"deepseek": httpx.MockTransport(handler)}
    )
    result = await gateway.probe("deepseek")
    await gateway.close()
    assert result.status == "ok"
    assert result.visible_models == ["deepseek-v4-flash"]


async def test_request_model_override_is_allowlisted_and_context_local() -> None:
    requested_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requested_models.append(body["model"])
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"claims": []}'}}]},
        )

    settings = ModelGatewaySettings(
        providers={
            "relay": ProviderSettings(
                base_url="https://relay.example/v1", requires_api_key=False
            )
        },
        roles={
            "answer": ModelRoleSettings(
                targets=[
                    ModelTarget(provider="relay", model="gpt-5.6-sol"),
                    ModelTarget(provider="relay", model="gpt-5.6-luna"),
                ]
            )
        },
    )
    gateway = ModelGateway(
        settings, transports={"relay": httpx.MockTransport(handler)}
    )
    override = {"answer": ("relay", "gpt-5.6-luna")}
    with gateway.use_overrides(override):
        await gateway.generate_json("answer", "JSON", "diagnose")
    await gateway.generate_json("answer", "JSON", "diagnose")
    await gateway.close()

    assert requested_models == ["gpt-5.6-luna", "gpt-5.6-sol"]
    with pytest.raises(ModelGatewayError):
        gateway.validate_overrides({"answer": ("relay", "not-allowlisted")})


async def test_ark_summary_role_uses_openai_compatible_endpoint_and_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ARK_API_KEY", "ark-test-key")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(
            "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
        )
        assert request.headers["authorization"] == "Bearer ark-test-key"
        assert request.headers["x-is-encrypted"] == "true"
        body = json.loads(request.content)
        assert body["model"] == "ep-test"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"summary":"ok"}'}}]},
        )

    settings = ModelGatewaySettings(
        providers={
            "ark": ProviderSettings(
                base_url="https://ark.cn-beijing.volces.com/api/v3",
                api_key_env="ARK_API_KEY",
                extra_headers={"x-is-encrypted": "true"},
            )
        },
        roles={
            "summary": ModelRoleSettings(
                targets=[ModelTarget(provider="ark", model="ep-test")]
            )
        },
    )
    gateway = ModelGateway(settings, transports={"ark": httpx.MockTransport(handler)})
    result = await gateway.generate_json("summary", "JSON", "summarize")
    await gateway.close()

    assert result == {"summary": "ok"}


def test_gateway_config_rejects_unknown_provider_and_credential_url() -> None:
    with pytest.raises(ValueError, match="unknown providers"):
        ModelGatewaySettings(
            roles={
                "answer": ModelRoleSettings(
                    targets=[ModelTarget(provider="missing", model="model")]
                )
            }
        )
    with pytest.raises(ValueError, match="cannot contain credentials"):
        ProviderSettings(base_url="https://user:password@example.com/v1")


def test_json_parser_recovers_object_from_reasoning_wrapper() -> None:
    payload = _parse_json_object(
        '<think>internal text</think>\n```json\n{"claims":[{"text":"ok"}]}\n```'
    )
    assert payload == {"claims": [{"text": "ok"}]}
