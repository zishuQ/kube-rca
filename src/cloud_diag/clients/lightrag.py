from __future__ import annotations

from typing import Any, Literal

import httpx
from cloud_native_kg_rules import deterministic_keywords
from pydantic import BaseModel, ConfigDict, Field

from cloud_diag.compat import LIGHTRAG_COMMIT, LIGHTRAG_EXTENSION_VERSION, LIGHTRAG_VERSION
from cloud_diag.config import LightRAGSettings


class LightRAGError(RuntimeError):
    """A non-successful response from the LightRAG REST API."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LightRAGTrackResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    track_id: str | None = None
    status: str | None = None
    message: str | None = None


class LightRAGChunk(BaseModel):
    model_config = ConfigDict(extra="allow")

    content: str = ""
    file_path: str | None = None
    chunk_id: str | None = None
    reference_id: str | None = None


class LightRAGEntity(BaseModel):
    model_config = ConfigDict(extra="allow")

    entity_name: str | None = None
    entity_type: str | None = None
    description: str | None = None
    source_id: str | None = None
    file_path: str | None = None


class LightRAGRelationship(BaseModel):
    model_config = ConfigDict(extra="allow")

    src_id: str | None = None
    tgt_id: str | None = None
    description: str | None = None
    keywords: str | None = None
    relation_type: str | None = None
    weight: float | None = None
    source_id: str | None = None
    file_path: str | None = None


class LightRAGReference(BaseModel):
    model_config = ConfigDict(extra="allow")

    reference_id: str | None = None
    file_path: str | None = None
    content: str | list[str] | None = None


class LightRAGData(BaseModel):
    model_config = ConfigDict(extra="allow")

    entities: list[LightRAGEntity] = Field(default_factory=list)
    relationships: list[LightRAGRelationship] = Field(default_factory=list)
    chunks: list[LightRAGChunk] = Field(default_factory=list)
    references: list[LightRAGReference] = Field(default_factory=list)


class LightRAGQueryDataResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: str = "success"
    message: str = ""
    data: LightRAGData = Field(default_factory=LightRAGData)
    metadata: dict[str, Any] = Field(default_factory=dict)


class LightRAGContractPaths(BaseModel):
    model_config = ConfigDict(extra="allow")

    insert_texts: str
    track_status: str
    query_data: str


class LightRAGCapabilities(BaseModel):
    model_config = ConfigDict(extra="allow")

    extension: str
    extension_version: str
    lightrag_version: str
    lightrag_commit: str
    workspace: str
    source_build: bool
    core_indexing_overridden: bool
    core_retrieval_overridden: bool
    kg_extractor: str = "spacy_rules"
    description_reducer: str = "deterministic"
    generation_enabled: bool = False
    storage_backends: dict[str, str] = Field(default_factory=dict)
    graph_ready: bool = False
    entity_count: int = Field(default=0, ge=0)
    relationship_count: int = Field(default=0, ge=0)
    retrieval_modes: list[str] | tuple[str, ...]
    chunk_strategies: list[str] | tuple[str, ...]
    contracts: LightRAGContractPaths


class LightRAGClient:
    def __init__(
        self,
        settings: LightRAGSettings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        headers = {"Accept": "application/json"}
        if settings.api_key:
            headers["X-API-Key"] = settings.api_key.get_secret_value()
        self._client = httpx.AsyncClient(
            base_url=settings.base_url.rstrip("/"),
            headers=headers,
            timeout=settings.timeout_seconds,
            transport=transport,
            trust_env=False,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def health(self) -> dict[str, Any]:
        response = await self._client.get("/health")
        self._raise(response)
        payload = response.json()
        return payload if isinstance(payload, dict) else {"status": "unknown"}

    async def probe_embedding(self) -> None:
        """Exercise the configured embedding binding and Qdrant search path."""

        response = await self.query_data(
            "Kubernetes embedding readiness probe",
            "naive",
            top_k=1,
            chunk_top_k=1,
            enable_rerank=False,
            hl_keywords=["Kubernetes"],
            ll_keywords=["readiness"],
        )
        if response.status != "success":
            raise LightRAGError(
                f"LightRAG embedding probe returned status {response.status!r}"
            )

    async def capabilities(self) -> LightRAGCapabilities:
        response = await self._client.get("/cloud-native/v1/capabilities")
        self._raise(response)
        return LightRAGCapabilities.model_validate(response.json())

    async def verify_compatibility(self) -> LightRAGCapabilities | None:
        if not self.settings.require_cloud_native_extension:
            return None
        capabilities = await self.capabilities()
        mismatches: list[str] = []
        expected = {
            "extension": "cloud-native-lightrag",
            "extension_version": LIGHTRAG_EXTENSION_VERSION,
            "lightrag_version": LIGHTRAG_VERSION,
            "lightrag_commit": LIGHTRAG_COMMIT,
        }
        for field, expected_value in expected.items():
            actual_value = getattr(capabilities, field)
            if actual_value != expected_value:
                mismatches.append(f"{field}={actual_value!r}, expected {expected_value!r}")
        if not capabilities.source_build:
            mismatches.append("LightRAG was not built from the pinned source tree")
        if capabilities.core_indexing_overridden or capabilities.core_retrieval_overridden:
            mismatches.append("LightRAG core indexing/retrieval override was reported")
        if capabilities.kg_extractor != self.settings.kg_extractor:
            mismatches.append("LightRAG KG extractor does not match spacy_rules")
        if capabilities.description_reducer != self.settings.description_reducer:
            mismatches.append("LightRAG description reducer does not match deterministic")
        if capabilities.generation_enabled or self.settings.generation_enabled:
            mismatches.append("LightRAG generation must be disabled")
        expected_storage = {
            "kv": "PGKVStorage",
            "doc_status": "PGDocStatusStorage",
            "vector": "QdrantVectorDBStorage",
            "graph": "Neo4JStorage",
        }
        for name, backend in expected_storage.items():
            if capabilities.storage_backends.get(name) != backend:
                mismatches.append(f"LightRAG storage backend mismatch for {name}")
        required_modes = {"local", "global", "hybrid", "naive", "mix"}
        if not required_modes.issubset(capabilities.retrieval_modes):
            mismatches.append("Required LightRAG retrieval modes are missing")
        required_contracts = {
            "insert_texts": "/documents/texts",
            "track_status": "/documents/track_status/{track_id}",
            "query_data": "/query/data",
        }
        for field, expected_path in required_contracts.items():
            if getattr(capabilities.contracts, field) != expected_path:
                mismatches.append(f"LightRAG REST contract mismatch for {field}")
        if mismatches:
            detail = "; ".join(mismatches)
            raise LightRAGError(f"Incompatible LightRAG secondary-development server: {detail}")
        return capabilities

    async def insert_texts(
        self, texts: list[str], file_sources: list[str], chunking: dict[str, Any]
    ) -> LightRAGTrackResponse:
        if len(texts) != len(file_sources):
            raise ValueError("texts and file_sources must have equal length")
        response = await self._client.post(
            "/documents/texts",
            json={"texts": texts, "file_sources": file_sources, "chunking": chunking},
        )
        self._raise(response)
        return LightRAGTrackResponse.model_validate(response.json())

    async def track_status(self, track_id: str) -> dict[str, Any]:
        if not track_id or "/" in track_id or ".." in track_id:
            raise ValueError("Invalid track id")
        response = await self._client.get(f"/documents/track_status/{track_id}")
        self._raise(response)
        payload = response.json()
        return payload if isinstance(payload, dict) else {"status": "unknown"}

    async def document_status_counts(self) -> dict[str, int]:
        """Return the global LightRAG document counts by processing status."""
        response = await self._client.get("/documents/status_counts")
        self._raise(response)
        payload = response.json()
        raw = payload.get("status_counts", {}) if isinstance(payload, dict) else {}
        if not isinstance(raw, dict):
            return {}
        counts: dict[str, int] = {}
        for status, count in raw.items():
            try:
                counts[str(status).lower().rsplit(".", 1)[-1]] = int(count)
            except (TypeError, ValueError):
                continue
        return counts

    async def reprocess_failed(self) -> None:
        """Resume failed or interrupted documents through LightRAG's native pipeline."""

        response = await self._client.post("/documents/reprocess_failed", json={})
        self._raise(response)

    async def find_document_tracks(self, file_sources: list[str]) -> dict[str, str]:
        """Find LightRAG track ids for a set of normalized file sources.

        This is used only after an ambiguous POST timeout or a duplicate 409.
        The paginated endpoint is intentionally not part of the normal import
        path; it lets a resumed import recover a request that the server
        accepted before its response was lost.
        """
        wanted = set(file_sources)
        found: dict[str, str] = {}
        page = 1
        while wanted - found.keys():
            response = await self._client.post(
                "/documents/paginated",
                json={
                    "page": page,
                    "page_size": 200,
                    "sort_field": "updated_at",
                    "sort_direction": "desc",
                },
            )
            self._raise(response)
            payload = response.json()
            if not isinstance(payload, dict):
                break
            documents = payload.get("documents")
            if isinstance(documents, list):
                for document in documents:
                    if not isinstance(document, dict):
                        continue
                    file_source = document.get("file_path")
                    track_id = document.get("track_id")
                    status = str(document.get("status") or "").lower()
                    if status and status.rsplit(".", 1)[-1] in {"failed", "failure"}:
                        continue
                    if file_source in wanted and track_id:
                        found[str(file_source)] = str(track_id)
            pagination = payload.get("pagination")
            if not isinstance(pagination, dict) or not pagination.get("has_next"):
                break
            page += 1
        return found

    async def query_data(
        self,
        query: str,
        mode: Literal["local", "global", "hybrid", "naive", "mix"] = "mix",
        *,
        top_k: int | None = None,
        chunk_top_k: int | None = None,
        enable_rerank: bool = False,
        hl_keywords: list[str] | None = None,
        ll_keywords: list[str] | None = None,
    ) -> LightRAGQueryDataResponse:
        fallback_keywords = deterministic_keywords(query)
        resolved_hl_keywords = hl_keywords or list(fallback_keywords.high_level)
        resolved_ll_keywords = ll_keywords or list(fallback_keywords.low_level)
        if not resolved_hl_keywords or not resolved_ll_keywords:
            raise ValueError(
                "LightRAG query_data requires deterministic high- and low-level keywords"
            )
        payload: dict[str, Any] = {
            "query": query,
            "mode": mode,
            "enable_rerank": enable_rerank,
            "include_references": True,
            "include_chunk_content": True,
            "hl_keywords": resolved_hl_keywords,
            "ll_keywords": resolved_ll_keywords,
        }
        if top_k is not None:
            payload["top_k"] = top_k
        if chunk_top_k is not None:
            payload["chunk_top_k"] = chunk_top_k
        response = await self._client.post("/query/data", json=payload)
        self._raise(response)
        return LightRAGQueryDataResponse.model_validate(response.json())

    @staticmethod
    def _raise(response: httpx.Response) -> None:
        if response.is_success:
            return
        request_id = response.headers.get("x-request-id", "unknown")
        raise LightRAGError(
            f"LightRAG request failed with HTTP {response.status_code}; request_id={request_id}",
            status_code=response.status_code,
        )
