from __future__ import annotations

from cloud_diag.retrieval.models import Candidate
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.rrf import reciprocal_rank_fusion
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
