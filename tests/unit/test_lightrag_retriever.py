from __future__ import annotations

import pytest

from cloud_diag.clients.lightrag import LightRAGError, LightRAGQueryDataResponse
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


async def test_native_retrieval_uses_requested_mode_and_keywords() -> None:
    client = _Client()
    retriever = LightRAGRetriever(client, object())  # type: ignore[arg-type]
    variant = QueryVariant(id="q", query="CrashLoopBackOff", language="en", kind="original")

    await retriever.search(variant, "mix")

    assert client.modes == ["mix"]


async def test_graph_mode_failure_is_not_retried_as_naive() -> None:
    class FailingClient(_Client):
        async def query_data(
            self, _query: str, mode: str, **_kwargs: object
        ) -> LightRAGQueryDataResponse:
            self.modes.append(mode)
            raise LightRAGError("graph backend unavailable", status_code=503)

    client = FailingClient()
    retriever = LightRAGRetriever(client, object())  # type: ignore[arg-type]
    variant = QueryVariant(id="q", query="CrashLoopBackOff", language="en", kind="original")

    with pytest.raises(LightRAGError, match="graph backend unavailable"):
        await retriever.search(variant, "local")

    assert client.modes == ["local"]
