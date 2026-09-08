from __future__ import annotations

import json

import httpx

from cloud_diag.clients.lightrag import LightRAGClient
from cloud_diag.config import LightRAGSettings


async def test_lightrag_native_data_contract_never_calls_generation_route() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/cloud-native/v1/capabilities":
            assert request.headers["X-API-Key"] == "secret"
            return httpx.Response(
                200,
                json={
                    "extension": "cloud-native-lightrag",
                    "extension_version": "0.2.0",
                    "lightrag_version": "1.5.5",
                    "lightrag_commit": "22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc",
                    "workspace": "cloud-native",
                    "source_build": True,
                    "core_indexing_overridden": False,
                    "core_retrieval_overridden": False,
                    "kg_extractor": "spacy_rules",
                    "description_reducer": "deterministic",
                    "generation_enabled": False,
                    "storage_backends": {
                        "kv": "PGKVStorage",
                        "doc_status": "PGDocStatusStorage",
                        "vector": "QdrantVectorDBStorage",
                        "graph": "Neo4JStorage",
                    },
                    "graph_ready": True,
                    "entity_count": 4,
                    "relationship_count": 3,
                    "retrieval_modes": ["local", "global", "hybrid", "naive", "mix"],
                    "chunk_strategies": ["recursive_character"],
                    "contracts": {
                        "insert_texts": "/documents/texts",
                        "track_status": "/documents/track_status/{track_id}",
                        "query_data": "/query/data",
                    },
                },
            )
        payload = json.loads(request.content)
        if request.url.path == "/documents/texts":
            assert payload["file_sources"] == ["src__sec.md"]
            return httpx.Response(200, json={"track_id": "track-1", "status": "queued"})
        if request.url.path == "/query/data":
            assert payload["mode"] == "mix"
            assert payload["enable_rerank"] is False
            assert payload["hl_keywords"]
            assert payload["ll_keywords"]
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "entities": [{"entity_name": "Pod", "entity_type": "resource_kind"}],
                        "relationships": [
                            {
                                "src_id": "OOMKilled",
                                "tgt_id": "Pod",
                                "relation_type": "AFFECTS",
                                "source_id": "chunk-1",
                                "file_path": "src__sec.md",
                            }
                        ],
                        "chunks": [
                            {
                                "content": "CrashLoopBackOff evidence",
                                "file_path": "src__sec.md",
                                "chunk_id": "chunk-1",
                                "reference_id": "1",
                            }
                        ],
                    },
                },
            )
        raise AssertionError(f"unexpected LightRAG route: {request.url.path}")

    client = LightRAGClient(
        LightRAGSettings(base_url="http://lightrag.test", api_key="secret"),
        httpx.MockTransport(handler),
    )
    inserted = await client.insert_texts(
        ["text"], ["src__sec.md"], {"strategy": "recursive_character"}
    )
    queried = await client.query_data("CrashLoopBackOff", "mix")
    capabilities = await client.verify_compatibility()
    await client.close()

    assert inserted.track_id == "track-1"
    assert queried.data.chunks[0].reference_id == "1"
    assert queried.data.relationships[0].relation_type == "AFFECTS"
    assert capabilities is not None
    assert capabilities.graph_ready is True
    assert all(path != "/" + "query" for path in seen)


async def test_lightrag_client_recovers_tracks_by_file_source() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/documents/paginated"
        return httpx.Response(
            200,
            json={
                "documents": [
                    {"file_path": "section-a.md", "track_id": "track-1"},
                    {"file_path": "section-b.md", "track_id": "track-1"},
                ],
                "pagination": {"has_next": False},
            },
        )

    client = LightRAGClient(
        LightRAGSettings(base_url="http://lightrag.test"), httpx.MockTransport(handler)
    )
    found = await client.find_document_tracks(["section-a.md", "section-b.md"])
    await client.close()
    assert found == {"section-a.md": "track-1", "section-b.md": "track-1"}
