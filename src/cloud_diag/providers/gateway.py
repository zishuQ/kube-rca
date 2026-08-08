from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

from cloud_diag.config import (
    LLMSettings,
    ModelGatewaySettings,
    ModelRole,
    ModelRoleSettings,
    ModelTarget,
    ProviderSettings,
)
from cloud_diag.providers.adapters import ProviderAdapterClient
from cloud_diag.providers.models import (
    ModelCallTrace,
    ProviderCatalog,
    ProviderError,
    ProviderProbeResult,
    ProviderSummary,
    RoleTargetSummary,
)
from cloud_diag.providers.tracing import record_model_call


class ModelGatewayError(RuntimeError):
    pass


_MODEL_OVERRIDES: ContextVar[dict[ModelRole, tuple[str, str]] | None] = ContextVar(
    "cloud_diag_model_overrides", default=None
)


class RoleJSONGenerator:
    def __init__(self, gateway: ModelGateway, role: ModelRole) -> None:
        self.gateway = gateway
        self.role = role

    async def generate_json(self, system: str, user: str) -> dict[str, object]:
        result = await self.gateway.generate_json(self.role, system, user)
        return dict(result)


class ModelGateway:
    def __init__(
        self,
        settings: ModelGatewaySettings,
        legacy: LLMSettings | None = None,
        transports: dict[str, httpx.AsyncBaseTransport] | None = None,
    ) -> None:
        self.legacy_mode = False
        if not settings.enabled and legacy is not None and legacy.enabled:
            settings = _legacy_settings(legacy)
            self.legacy_mode = True
        self.settings = settings
        transports = transports or {}
        self._clients = {
            provider_id: ProviderAdapterClient(provider, transports.get(provider_id))
            for provider_id, provider in settings.providers.items()
        }

    def for_role(self, role: ModelRole) -> RoleJSONGenerator | None:
        return RoleJSONGenerator(self, role) if self.role_configured(role) else None

    def role_configured(self, role: ModelRole) -> bool:
        config = self.settings.roles.get(role)
        if config is None:
            return False
        return any(
            self.settings.providers[target.provider].configured for target in config.targets
        )

    def validate_overrides(self, overrides: dict[ModelRole, tuple[str, str]]) -> None:
        for role, (provider_id, model) in overrides.items():
            role_settings = self.settings.roles.get(role)
            provider = self.settings.providers.get(provider_id)
            if role_settings is None or provider is None:
                raise ModelGatewayError(f"Model override is not configured for role {role}")
            if not provider.configured:
                raise ModelGatewayError(f"Provider {provider_id} is not configured")
            if not any(
                target.provider == provider_id and target.model == model
                for target in role_settings.targets
            ):
                raise ModelGatewayError(
                    f"Model {provider_id}/{model} is not allowlisted for role {role}"
                )

    @contextmanager
    def use_overrides(self, overrides: dict[ModelRole, tuple[str, str]]) -> Iterator[None]:
        self.validate_overrides(overrides)
        token = _MODEL_OVERRIDES.set(dict(overrides))
        try:
            yield
        finally:
            _MODEL_OVERRIDES.reset(token)

    def _targets_for_role(self, role: ModelRole) -> list[ModelTarget]:
        role_settings = self.settings.roles.get(role)
        if role_settings is None:
            return []
        targets = list(role_settings.targets)
        override = (_MODEL_OVERRIDES.get() or {}).get(role)
        if override is None:
            return targets
        provider_id, model = override
        selected = next(
            (
                target
                for target in targets
                if target.provider == provider_id and target.model == model
            ),
            None,
        )
        if selected is None:
            return targets
        return [selected, *(target for target in targets if target is not selected)]

    async def close(self) -> None:
        await asyncio.gather(*(client.close() for client in self._clients.values()))

    async def generate_json(
        self, role: ModelRole, system: str, user: str
    ) -> dict[str, Any]:
        targets = self._targets_for_role(role)
        if not targets:
            raise ModelGatewayError(f"No model target configured for role {role}")
        last_code = "NO_CONFIGURED_PROVIDER"
        for target_index, target in enumerate(targets):
            provider = self.settings.providers[target.provider]
            client = self._clients[target.provider]
            for retry_index in range(provider.max_retries + 1):
                attempt = retry_index + 1
                started = time.monotonic()
                try:
                    result = await client.generate_json(target, system, user)
                except ProviderError as exc:
                    last_code = exc.code
                    record_model_call(
                        ModelCallTrace(
                            role=role,
                            provider=target.provider,
                            adapter=provider.adapter,
                            model=target.model,
                            status="error",
                            attempt=attempt,
                            fallback=target_index > 0,
                            latency_ms=int((time.monotonic() - started) * 1000),
                            error_code=exc.code,
                        )
                    )
                    if exc.retryable and retry_index < provider.max_retries:
                        await asyncio.sleep(0)
                        continue
                    break
                record_model_call(
                    ModelCallTrace(
                        role=role,
                        provider=target.provider,
                        adapter=provider.adapter,
                        model=target.model,
                        status="success",
                        attempt=attempt,
                        fallback=target_index > 0,
                        latency_ms=int((time.monotonic() - started) * 1000),
                        usage=result.usage,
                    )
                )
                return result.payload
        raise ModelGatewayError(f"All targets failed for role {role}: {last_code}")

    def catalog(self) -> ProviderCatalog:
        providers = [
            ProviderSummary(
                id=provider_id,
                adapter=settings.adapter,
                base_url=settings.base_url,
                configured=settings.configured,
                has_api_key=settings.resolved_api_key() is not None,
                requires_api_key=settings.requires_api_key,
                timeout_seconds=settings.timeout_seconds,
                max_retries=settings.max_retries,
            )
            for provider_id, settings in sorted(self.settings.providers.items())
        ]
        roles: dict[ModelRole, list[RoleTargetSummary]] = {}
        for role_name, role in self.settings.roles.items():
            roles[role_name] = [
                RoleTargetSummary(
                    provider=target.provider,
                    model=target.model,
                    priority=index,
                    configured=self.settings.providers[target.provider].configured,
                )
                for index, target in enumerate(role.targets, start=1)
            ]
        return ProviderCatalog(providers=providers, roles=roles, legacy_mode=self.legacy_mode)

    async def probe(self, provider_id: str) -> ProviderProbeResult:
        provider = self.settings.providers.get(provider_id)
        client = self._clients.get(provider_id)
        if provider is None or client is None:
            raise KeyError(provider_id)
        selected = sorted(
            {
                target.model
                for role in self.settings.roles.values()
                for target in role.targets
                if target.provider == provider_id
            }
        )
        started = time.monotonic()
        try:
            visible, elapsed_ms = await client.probe_models()
        except ProviderError as exc:
            return ProviderProbeResult(
                provider=provider_id,
                status="error",
                latency_ms=int((time.monotonic() - started) * 1000),
                selected_models=selected,
                error_code=exc.code,
            )
        visible_selected = [model for model in selected if model in set(visible)]
        return ProviderProbeResult(
            provider=provider_id,
            status="ok",
            latency_ms=elapsed_ms,
            selected_models=selected,
            visible_models=visible_selected,
        )


def _legacy_settings(legacy: LLMSettings) -> ModelGatewaySettings:
    assert legacy.base_url is not None
    provider = ProviderSettings(
        adapter="openai_compatible",
        base_url=legacy.base_url,
        api_key=legacy.api_key,
        requires_api_key=False,
        timeout_seconds=legacy.timeout_seconds,
        max_retries=0,
    )
    target = ModelTarget(
        model=legacy.model,
        provider="legacy",
        max_output_tokens=legacy.max_output_tokens,
    )
    return ModelGatewaySettings(
        providers={"legacy": provider},
        roles={
            "answer": ModelRoleSettings(targets=[target]),
            "rewrite": ModelRoleSettings(targets=[target]),
        },
    )
