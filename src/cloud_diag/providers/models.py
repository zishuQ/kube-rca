from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from cloud_diag.config import ModelRole, ProviderAdapter


class TokenUsage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class ModelCallTrace(BaseModel):
    role: ModelRole
    provider: str
    adapter: ProviderAdapter
    model: str
    status: Literal["success", "error"]
    attempt: int = Field(ge=1)
    fallback: bool
    latency_ms: int = Field(ge=0)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    error_code: str | None = None


class ProviderSummary(BaseModel):
    id: str
    adapter: ProviderAdapter
    base_url: str
    configured: bool
    has_api_key: bool
    requires_api_key: bool
    timeout_seconds: float | None
    max_retries: int


class RoleTargetSummary(BaseModel):
    provider: str
    model: str
    priority: int = Field(ge=1)
    configured: bool


class ProviderCatalog(BaseModel):
    providers: list[ProviderSummary]
    roles: dict[ModelRole, list[RoleTargetSummary]]
    legacy_mode: bool = False


class ProviderProbeResult(BaseModel):
    provider: str
    status: Literal["ok", "error"]
    latency_ms: int = Field(ge=0)
    selected_models: list[str]
    visible_models: list[str] = Field(default_factory=list)
    error_code: str | None = None


@dataclass(frozen=True)
class AdapterResult:
    payload: dict[str, Any]
    usage: TokenUsage


class ProviderError(RuntimeError):
    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
