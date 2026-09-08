from __future__ import annotations

from cloud_diag.config import RetrievalSettings
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.hyde import HyDEGenerator
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle
from cloud_diag.retrieval.terminology import TerminologyGuard


def _candidate(variant: QueryVariant) -> Candidate:
    return Candidate(
        id="hyde-hit",
        section_id="section-hyde",
        text="Official Kubernetes evidence.",
        title="Kubernetes evidence",
        file_source="evidence.md",
        language="en",
        source_url="https://kubernetes.io/docs/evidence",
        source_anchor="evidence",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever="lightrag_hyde",
        query_variant_id=variant.id,
        rank=1,
    )


class _HyDELLM:
    def __init__(self) -> None:
        self.user = ""

    async def generate_json(self, _system: str, user: str) -> dict[str, object]:
        self.user = user
        return {
            "hypothesis": (
                "CrashLoopBackOff can follow repeated startup failure and restart backoff."
            )
        }


class _LightRAG:
    def __init__(self) -> None:
        self.calls: list[tuple[QueryVariant, str]] = []

    async def search_hyde(
        self,
        variant: QueryVariant,
        hypothesis: str,
        _mode: str,
        _limit: int,
        scope: object | None = None,
    ) -> RetrievalBundle:
        self.calls.append((variant, hypothesis))
        return RetrievalBundle(candidates=[_candidate(variant)])


async def test_hyde_only_uses_one_vector_search_and_keeps_text_out_of_trace() -> None:
    llm = _HyDELLM()
    hyde = HyDEGenerator(TerminologyGuard(["CrashLoopBackOff"], {}), llm)
    lightrag = _LightRAG()
    engine = RetrievalEngine(
        object(),
        lightrag,
        object(),
        object(),
        RetrievalSettings(),
        hyde,  # type: ignore[arg-type]
    )
    variant = QueryVariant(
        id="qv",
        query="token=secret CrashLoopBackOff",
        language="en",
        kind="root_cause",
    )

    bundle = await engine.search_lightrag_hyde(variant)

    assert len(lightrag.calls) == 1
    assert "secret" not in llm.user
    assert bundle.candidates[0].retriever == "lightrag_hyde"
    assert bundle.entities == [] and bundle.relationships == []
    assert bundle.trace[0].action == "SEARCH_LIGHTRAG_HYDE"
    assert bundle.trace[0].query == ""
    assert "startup failure" not in bundle.model_dump_json()


async def test_hyde_failure_records_skipped_without_vector_search() -> None:
    class _Broken:
        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            raise RuntimeError("unavailable")

    lightrag = _LightRAG()
    engine = RetrievalEngine(
        object(),
        lightrag,
        object(),
        object(),
        RetrievalSettings(),
        HyDEGenerator(TerminologyGuard(["CrashLoopBackOff"], {}), _Broken()),
    )  # type: ignore[arg-type]
    variant = QueryVariant(id="qv", query="CrashLoopBackOff", language="en", kind="root_cause")

    bundle = await engine.search_lightrag_hyde(variant)

    assert lightrag.calls == []
    assert bundle.trace[0].status == "skipped"
    assert bundle.trace[0].reason_code == "HYDE_UNAVAILABLE"
