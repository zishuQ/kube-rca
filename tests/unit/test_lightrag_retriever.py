from __future__ import annotations

from cloud_diag.clients.lightrag import LightRAGQueryDataResponse
from cloud_diag.retrieval.lightrag import LightRAGRetriever
from cloud_diag.retrieval.models import QueryVariant


class _Client:
    def __init__(self) -> None:
        self.modes: list[str] = []

    async def query_data(
        self, _query: str, mode: str, **_kwargs: object
    ) -> LightRAGQueryDataResponse:
        self.modes.append(mode)
        return LightRAGQueryDataResponse()


async def test_vector_only_retrieval_uses_naive_without_keyword_llm() -> None:
    client = _Client()
    retriever = LightRAGRetriever(client, object(), vector_only=True)  # type: ignore[arg-type]
    variant = QueryVariant(id="q", query="CrashLoopBackOff", language="en", kind="original")

    await retriever.search(variant, "mix")

    assert client.modes == ["naive"]


async def test_kg_retrieval_keeps_requested_mode_when_enabled() -> None:
    client = _Client()
    retriever = LightRAGRetriever(client, object(), vector_only=False)  # type: ignore[arg-type]
    variant = QueryVariant(id="q", query="CrashLoopBackOff", language="en", kind="original")

    await retriever.search(variant, "mix")

    assert client.modes == ["mix"]
