from __future__ import annotations

import pytest
from pydantic import ValidationError

from cloud_diag.diagnosis import DiagnosisRequest
from cloud_diag.retrieval.models import Candidate
from cloud_diag.retrieval.query_budget import INTERNAL_QUERY_LIMIT, bound_internal_query
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.rrf import reciprocal_rank_fusion
from cloud_diag.retrieval.scope import RetrievalScope, filter_candidates
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard


class BadTranslationLLM:
    async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
        return {
            "variants": [
                {"query": "容器崩溃循环如何处理", "language": "zh-CN"},
                {"query": "container failure documentation", "language": "en"},
            ]
        }


def candidate(section: str, retriever: str, variant: str, rank: int) -> Candidate:
    return Candidate(
        id=f"{section}-{retriever}-{variant}",
        section_id=section,
        text=f"content {section}",
        title=section,
        file_source=f"{section}.md",
        language="en",
        source_url="https://example.com/doc",
        source_anchor=section,
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever=retriever,
        query_variant_id=variant,
        rank=rank,
    )


async def test_chinese_rewrite_always_has_chinese_and_english() -> None:
    guard = TerminologyGuard(
        ["CrashLoopBackOff", "ReadinessProbe"],
        {"就绪探针": ["ReadinessProbe", "readiness probe"]},
    )
    rewriter = QueryRewriter(guard, MixedTokenizer())
    variants = await rewriter.rewrite("CrashLoopBackOff 是否由就绪探针失败导致？")
    assert {item.language for item in variants}.issuperset({"zh-CN", "en"})
    assert all("CrashLoopBackOff" in item.query for item in variants)
    assert "ReadinessProbe" in next(item.query for item in variants if item.language == "en")


async def test_llm_variant_that_translates_protected_term_is_rejected() -> None:
    guard = TerminologyGuard(["CrashLoopBackOff"], {})
    rewriter = QueryRewriter(guard, MixedTokenizer(), BadTranslationLLM())
    variants = await rewriter.rewrite("CrashLoopBackOff 怎么处理？")
    assert {item.language for item in variants}.issuperset({"zh-CN", "en"})
    assert all("CrashLoopBackOff" in item.query for item in variants)


async def test_intent_mqe_has_stable_fast_and_deep_coverage() -> None:
    guard = TerminologyGuard(["CrashLoopBackOff", "ReadinessProbe"], {})
    rewriter = QueryRewriter(guard, MixedTokenizer())

    fast = await rewriter.rewrite("CrashLoopBackOff 与 ReadinessProbe", max_variants=3)
    deep = await rewriter.rewrite("CrashLoopBackOff 与 ReadinessProbe", max_variants=4)

    assert [item.intent for item in fast] == [
        "CAUSE",
        "DIAGNOSE",
        "REMEDIATE",
    ]
    assert [item.intent for item in deep] == [
        "CAUSE",
        "DIAGNOSE",
        "REMEDIATE",
        "VERIFY",
    ]
    assert len({item.query for item in deep}) == 4
    assert all("CrashLoopBackOff" in item.query and "ReadinessProbe" in item.query for item in deep)


async def test_a23_a24_internal_query_budget_and_public_limit() -> None:
    guard = TerminologyGuard(["CrashLoopBackOff", "OOMKilled"], {})
    rewriter = QueryRewriter(guard, MixedTokenizer())
    for length in (3999, 4000, 4001, 20000):
        question = ("why CrashLoopBackOff " + "x" * length)[:length]
        if "CrashLoopBackOff" not in question:
            question = question[:-16] + "CrashLoopBackOff"
        variants = rewriter.fallback(question)
        assert all(len(item.query) <= INTERNAL_QUERY_LIMIT for item in variants)
        assert all("CrashLoopBackOff" in item.query for item in variants)
    long_query = bound_internal_query("q" * 3900 + " OOMKilled v1.31", extra="incident clue extra")
    assert len(long_query) <= INTERNAL_QUERY_LIMIT
    assert "OOMKilled" in long_query
    assert "1.31" in long_query
    with pytest.raises(ValidationError):
        DiagnosisRequest(question="y" * 20001)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()

    @app.post("/api/v1/diagnoses")
    def _diagnose(payload: DiagnosisRequest) -> dict[str, str]:
        return {"status": "ok"}

    client = TestClient(app)
    rejected = client.post("/api/v1/diagnoses", json={"question": "z" * 20001})
    assert rejected.status_code == 422
    accepted = client.post("/api/v1/diagnoses", json={"question": "CrashLoopBackOff " + "a" * 100})
    assert accepted.status_code == 200


async def test_a20_a21_a22_scope_applied_before_limit() -> None:
    ranked = [
        candidate("v130", "bm25", "qv", 1),
        candidate("v131", "bm25", "qv", 2),
    ]
    ranked[0] = ranked[0].model_copy(update={"product_version": "1.30", "section_id": "s-130"})
    ranked[1] = ranked[1].model_copy(update={"product_version": "1.31", "section_id": "s-131"})
    scope = RetrievalScope(product_versions=["1.31"])
    filtered = filter_candidates(ranked, scope)
    assert [item.section_id for item in filtered] == ["s-131"]
    limited = filtered[:1]
    assert limited[0].product_version == "1.31"
    empty_scope = RetrievalScope(product_versions=["1.99"])
    assert filter_candidates(ranked, empty_scope) == []
    unrestricted = filter_candidates(ranked, RetrievalScope())
    assert len(unrestricted) == 2


def test_rrf_favors_cross_retriever_evidence() -> None:
    fused = reciprocal_rank_fusion(
        [
            candidate("shared", "bm25", "zh", 2),
            candidate("shared", "lightrag_mix", "en", 3),
            candidate("only-bm25", "bm25", "zh", 1),
        ],
        k=60,
        weights={"bm25": 1, "lightrag_mix": 1.2},
    )
    assert fused[0].section_id == "shared"
    assert set(fused[0].metadata["rrf_sources"]) == {"bm25:zh", "lightrag_mix:en"}


def test_rrf_deduplicates_sections_without_consuming_a_rank() -> None:
    fused = reciprocal_rank_fusion(
        [
            candidate("doc-a", "bm25", "zh", 1),
            candidate("doc-a", "bm25", "zh", 2),
            candidate("doc-b", "bm25", "zh", 3),
        ],
        k=60,
    )

    assert [item.section_id for item in fused] == ["doc-a", "doc-b"]
    assert fused[1].metadata["rrf_sources"] == {"bm25:zh": 2}
    assert fused[1].fused_score == 1 / 62


def test_rrf_ignores_missing_raw_scores() -> None:
    fused = reciprocal_rank_fusion(
        [candidate("without-score", "bm25", "zh", 1)],
    )

    assert [item.section_id for item in fused] == ["without-score"]
    assert fused[0].raw_score is None
    assert fused[0].fused_score == 1 / 61


def test_rrf_empty_results_return_empty() -> None:
    assert reciprocal_rank_fusion([]) == []


def test_rrf_ties_keep_first_seen_order() -> None:
    fused = reciprocal_rank_fusion(
        [
            candidate("doc-a", "bm25", "zh", 1),
            candidate("doc-b", "bm25", "zh", 2),
            candidate("doc-b", "lightrag_mix", "en", 1),
            candidate("doc-a", "lightrag_mix", "en", 2),
        ],
        k=60,
    )

    assert [item.section_id for item in fused] == ["doc-a", "doc-b"]
    assert [item.rank for item in fused] == [1, 2]
