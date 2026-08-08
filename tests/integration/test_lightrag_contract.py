from __future__ import annotations

import json

import httpx

from cloud_diag.clients.lightrag import LightRAGClient
from cloud_diag.config import LightRAGSettings


async def test_lightrag_rest_contract_for_insert_and_query_data() -> None:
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
                    "retrieval_modes": ["local", "global", "hybrid", "naive", "mix"],
                    "chunk_strategies": [
                        "token_size",
                        "recursive_character",
                        "semantic_vector",
                        "paragraph_semantic",
                    ],
                    "contracts": {
                        "insert_texts": "/documents/texts",
                        "track_status": "/documents/track_status/{track_id}",
                        "query_data": "/query/data",
                        "query": "/query",
                    },
                },
            )
        payload = json.loads(request.content)
        if request.url.path == "/documents/texts":
            assert payload["chunking"]["strategy"] == "recursive_character"
            assert payload["chunking"]["params"]["chunk_token_size"] == 900
            assert payload["file_sources"] == ["src__sec.md"]
            return httpx.Response(200, json={"track_id": "track-1", "status": "queued"})
        if request.url.path == "/query/data":
            assert payload["mode"] == "mix"
            assert payload["enable_rerank"] is False
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "message": "Query processed successfully",
                    "data": {
                        "entities": [{"entity_name": "Pod", "entity_type": "RESOURCE"}],
                        "relationships": [],
                        "chunks": [
                            {
                                "content": "CrashLoopBackOff evidence",
                                "file_path": "src__sec.md",
                                "chunk_id": "chunk-1",
                                "reference_id": "1",
                            }
                        ],
                        "references": [
                            {"reference_id": "1", "file_path": "src__sec.md", "content": ["x"]}
                        ],
                    },
                    "metadata": {"query_mode": "mix"},
                },
            )
        if request.url.path == "/query":
            assert payload["enable_rerank"] is True
            assert payload["include_references"] is True
            return httpx.Response(
                200,
                json={
                    "response": "Use the cited evidence.",
                    "references": [
                        {
                            "reference_id": "1",
                            "file_path": "src__sec.md",
                            "content": ["CrashLoopBackOff evidence"],
                        }
                    ],
                    "response_time": 0.5,
                },
            )
        raise AssertionError(request.url.path)

    client = LightRAGClient(
        LightRAGSettings(base_url="http://lightrag.test", api_key="secret"),
        httpx.MockTransport(handler),
    )
    inserted = await client.insert_texts(
        ["text"],
        ["src__sec.md"],
        {"strategy": "recursive_character", "params": {"chunk_token_size": 900}},
    )
    queried = await client.query_data("CrashLoopBackOff", "mix")
    generated = await client.query("CrashLoopBackOff", "mix", enable_rerank=True)
    capabilities = await client.verify_compatibility()
    await client.close()
    assert inserted.track_id == "track-1"
    assert queried.data.chunks[0].reference_id == "1"
    assert queried.data.entities[0].entity_name == "Pod"
    assert generated.references[0].content == ["CrashLoopBackOff evidence"]
    assert capabilities is not None
    assert capabilities.source_build is True
    assert seen == [
        "/documents/texts",
        "/query/data",
        "/query",
        "/cloud-native/v1/capabilities",
    ]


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
