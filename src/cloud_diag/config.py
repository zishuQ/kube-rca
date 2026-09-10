from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from cloud_diag.bootstrap import load_env


class LightRAGSettings(BaseModel):
    base_url: str = "http://lightrag:9621"
    api_key: SecretStr | None = None
    timeout_seconds: float | None = Field(default=10.0, gt=0, le=120)
    workspace: str = "cloud-native"
    default_mode: Literal["local", "global", "hybrid", "naive", "mix"] = "mix"
    candidate_limit: int = Field(default=30, ge=1, le=100)
    require_cloud_native_extension: bool = True
    kg_extractor: str = "spacy_rules"
    description_reducer: str = "deterministic"
    generation_enabled: bool = False


ProviderAdapter = Literal["openai_responses", "openai_compatible"]
ModelRole = Literal["answer", "rewrite", "hyde", "planner", "grader", "summary"]
ReasoningEffort = Literal["none", "low", "medium", "high", "xhigh", "max"]


class ProviderSettings(BaseModel):
    adapter: ProviderAdapter = "openai_compatible"
    base_url: str
    api_key: SecretStr | None = None
    api_key_env: str | None = None
    requires_api_key: bool = True
    supports_json_mode: bool = True
    extra_headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float | None = Field(default=30.0, gt=0, le=180)
    max_retries: int = Field(default=1, ge=0, le=2)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Provider base_url must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Provider base_url cannot contain credentials, query, or fragment")
        return value.rstrip("/")

    @field_validator("api_key_env")
    @classmethod
    def validate_api_key_env(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Z_][A-Z0-9_]*", value):
            raise ValueError("api_key_env must be an uppercase environment variable name")
        return value

    def resolved_api_key(self) -> str | None:
        if self.api_key is not None:
            return self.api_key.get_secret_value()
        if self.api_key_env:
            return os.environ.get(self.api_key_env) or None
        return None

    @property
    def configured(self) -> bool:
        return not self.requires_api_key or self.resolved_api_key() is not None


class ModelTarget(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)
    # None deliberately leaves response length to the configured model service.
    # Diagnosis answers must not be truncated by an application-side cap.
    max_output_tokens: int | None = Field(default=None, ge=128, le=32_768)
    temperature: float | None = Field(default=None, ge=0, le=2)
    reasoning_effort: ReasoningEffort | None = None


class ModelRoleSettings(BaseModel):
    # Keep enough targets for a user-selectable primary model plus bounded
    # fallbacks. The gateway still executes at most one target at a time.
    targets: list[ModelTarget] = Field(default_factory=list, max_length=8)


class ModelGatewaySettings(BaseModel):
    providers: dict[str, ProviderSettings] = Field(default_factory=dict)
    roles: dict[ModelRole, ModelRoleSettings] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_provider_references(self) -> Self:
        for provider_id in self.providers:
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", provider_id):
                raise ValueError(
                    "Provider ids must start with a lowercase letter and contain only "
                    "lowercase letters, digits, underscores, or hyphens"
                )
        missing = {
            target.provider
            for role in self.roles.values()
            for target in role.targets
            if target.provider not in self.providers
        }
        if missing:
            raise ValueError(f"Model targets reference unknown providers: {sorted(missing)}")
        return self

    @property
    def enabled(self) -> bool:
        return any(role.targets for role in self.roles.values())

    def safe_catalog(self) -> dict[str, object]:
        return {
            role_name: [
                {
                    "provider": target.provider,
                    "model": target.model,
                    "priority": priority,
                }
                for priority, target in enumerate(role.targets, start=1)
            ]
            for role_name, role in self.roles.items()
        }


class RerankerSettings(BaseModel):
    base_url: str | None = None
    api_key: SecretStr | None = None
    adapter: Literal["ollama", "compat"] = "ollama"
    model: str = "hans-tech/bge-reranker-v2-m3"
    timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    top_n: int = Field(default=12, ge=1, le=50)

    @property
    def enabled(self) -> bool:
        return bool(self.base_url)


class PlannerSettings(BaseModel):
    fast_max_steps: int = Field(default=1, ge=1, le=2)
    fast_max_rewrite_calls: int = Field(default=1, ge=0, le=2)
    fast_timeout_ms: int | None = Field(default=3000, ge=500, le=10000)
    fast_retrieval_tokens: int = Field(default=6000, ge=1000, le=16000)
    deep_max_steps: int = Field(default=4, ge=2, le=6)
    deep_max_rewrite_calls: int = Field(default=3, ge=1, le=4)
    deep_timeout_ms: int | None = Field(default=30000, ge=2000, le=30000)
    deep_retrieval_tokens: int = Field(default=12000, ge=2000, le=24000)
    deep_agent_calls: int = Field(default=3, ge=0, le=4)
    generation_input_tokens: int = Field(default=24000, ge=2000, le=32000)
    fast_mqe_variants: int = Field(default=3, ge=3, le=3)
    deep_mqe_variants: int = Field(default=4, ge=4, le=4)
    max_variants_per_rewrite: int = Field(default=3, ge=2, le=4)


class AgenticRAGSettings(BaseModel):
    graph_version: str = Field(default="deep-v4", pattern=r"^[a-z0-9-]{1,32}$")
    max_retrieval_rounds: int = Field(default=3, ge=1, le=6)
    max_control_calls: int = Field(default=3, ge=0, le=8)
    max_answer_repairs: int = Field(default=1, ge=0, le=2)
    max_parallel_branches: int = Field(default=9, ge=1, le=12)
    recursion_limit: int = Field(default=32, ge=8, le=100)
    sufficient_coverage: float = Field(default=0.8, ge=0, le=1)
    insufficient_coverage: float = Field(default=0.5, ge=0, le=1)
    minimum_relevance: float = Field(default=0.35, ge=0, le=1)
    completed_checkpoint_ttl_hours: int = Field(default=24, ge=1, le=720)
    interrupted_checkpoint_ttl_hours: int = Field(default=168, ge=1, le=2160)
    event_retention_hours: int = Field(default=168, ge=1, le=2160)
    stream_poll_ms: int = Field(default=150, ge=50, le=2000)
    stream_heartbeat_seconds: int = Field(default=15, ge=5, le=60)


class RetrievalSettings(BaseModel):
    bm25_limit: int = Field(default=30, ge=1, le=100)
    fused_limit: int = Field(default=40, ge=5, le=100)
    fast_evidence_limit: int = Field(default=6, ge=1, le=30)
    deep_evidence_limit: int = Field(default=8, ge=1, le=30)
    rrf_k: int = Field(default=60, ge=1, le=200)
    bm25_weight: float = Field(default=1.0, gt=0, le=5)
    lightrag_weight: float = Field(default=1.2, gt=0, le=5)
    hyde_weight: float = Field(default=0.6, gt=0, le=5)
    hyde_timeout_ms: int = Field(default=3000, ge=100, le=10000)
    hyde_max_chars: int = Field(default=1800, ge=200, le=4000)
    alignment_weight: float = Field(default=0.4, ge=0, le=2)


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_name: str = "Cloud Native LightRAG Diagnoser"
    environment: str = "development"
    database_url: str = (
        "postgresql+psycopg://cloud_diag_app:cloud_diag_dev_password@postgres:5432/cloud_diag"
    )
    checkpoint_database_url: str = (
        "postgresql://cloud_diag_app:cloud_diag_dev_password@postgres:5432/cloud_diag"
        "?options=-csearch_path%3Dagentic"
    )
    terminology_path: Path = Path("configs/terminology.yaml")
    api_key: SecretStr | None = None
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]
    redact_incident_inputs: bool = True
    persist_incident_inputs: bool = False
    lightrag: LightRAGSettings = LightRAGSettings()
    model_gateway: ModelGatewaySettings = ModelGatewaySettings()
    reranker: RerankerSettings = RerankerSettings()
    planner: PlannerSettings = PlannerSettings()
    agentic_rag: AgenticRAGSettings = AgenticRAGSettings()
    retrieval: RetrievalSettings = RetrievalSettings()

    @field_validator("cors_origins")
    @classmethod
    def reject_wildcard_cors(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("Wildcard CORS is not allowed")
        return value

    @field_validator("database_url", "checkpoint_database_url")
    @classmethod
    def validate_postgres_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"postgresql", "postgresql+psycopg"} or not parsed.netloc:
            raise ValueError("Database URLs must use PostgreSQL")
        return value

    @classmethod
    def load(cls, config_path: Path | None = None) -> AppSettings:
        load_env()
        data: dict[str, Any] = {}
        path = config_path or (
            Path(os.environ["CLOUD_DIAG_CONFIG"])
            if os.environ.get("CLOUD_DIAG_CONFIG")
            else None
        )
        if path:
            with path.open("r", encoding="utf-8") as stream:
                loaded = yaml.safe_load(stream) or {}
            if not isinstance(loaded, dict):
                raise ValueError("Configuration root must be an object")
            data = loaded

        overrides: dict[str, Any] = {}
        env_map = {
            "CLOUD_DIAG_DATABASE_URL": ("database_url",),
            "CLOUD_DIAG_CHECKPOINT_DATABASE_URL": ("checkpoint_database_url",),
            "CLOUD_DIAG_API_KEY": ("api_key",),
            "LIGHTRAG_BASE_URL": ("lightrag", "base_url"),
            "LIGHTRAG_API_KEY": ("lightrag", "api_key"),
            "LIGHTRAG_REQUIRE_EXTENSION": ("lightrag", "require_cloud_native_extension"),
            "LIGHTRAG_KG_EXTRACTOR": ("lightrag", "kg_extractor"),
            "LIGHTRAG_DESCRIPTION_REDUCER": ("lightrag", "description_reducer"),
            "LIGHTRAG_GENERATION_ENABLED": ("lightrag", "generation_enabled"),
            "OPENAI_BASE_URL": ("model_gateway", "providers", "relay", "base_url"),
            "DEEPSEEK_BASE_URL": (
                "model_gateway",
                "providers",
                "deepseek",
                "base_url",
            ),
            "RERANK_BASE_URL": ("reranker", "base_url"),
            "RERANK_API_KEY": ("reranker", "api_key"),
            "RERANK_ADAPTER": ("reranker", "adapter"),
            "RERANK_MODEL": ("reranker", "model"),
        }
        for env_name, key_path in env_map.items():
            if env_name not in os.environ:
                continue
            cursor = overrides
            for key in key_path[:-1]:
                cursor = cursor.setdefault(key, {})
            cursor[key_path[-1]] = os.environ[env_name]
        return cls.model_validate(_deep_merge(data, overrides))


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
