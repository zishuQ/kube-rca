from __future__ import annotations

from cloud_diag.planner.actions import RetrievalAction
from cloud_diag.planner.agent import PlannerAgent
from cloud_diag.planner.budget import PlannerBudget
from cloud_diag.planner.executor import BoundedPlanner
from cloud_diag.planner.policy import PlannerPolicy
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle
from cloud_diag.retrieval.rewrite import QueryRewriter
from cloud_diag.retrieval.terminology import MixedTokenizer, TerminologyGuard


def candidate(retriever: str, rank: int = 1) -> Candidate:
    return Candidate(
        id=f"hit-{retriever}-{rank}",
        section_id=f"sec-{retriever}-{rank}",
        text="short evidence",
        title="title",
        file_source="source.md",
        language="en",
        source_url="https://example.com",
        source_anchor="a",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever=retriever,
        query_variant_id="qv",
        rank=rank,
    )


class FakeEngine:
    async def search_bm25(
        self, _variant: QueryVariant, scope: object | None = None
    ) -> RetrievalBundle:
        return RetrievalBundle(candidates=[candidate("bm25")])

    async def search_lightrag(
        self, _variant: QueryVariant, mode: str, scope: object | None = None
    ) -> RetrievalBundle:
        return RetrievalBundle(
            candidates=[candidate(f"lightrag_{mode}")],
            entities=[{"entity_name": "Pod"}] if mode == "mix" else [],
        )

    async def aligned_candidates(self, _candidates: list[Candidate]) -> RetrievalBundle:
        return RetrievalBundle(candidates=[candidate("alignment")])

    async def finalize(
        self,
        _query: str,
        bundles: list[RetrievalBundle],
        *,
        degraded: bool = False,
        limit: int | None = None,
        **_: object,
    ) -> RetrievalBundle:
        return RetrievalBundle(
            candidates=[item for bundle in bundles for item in bundle.candidates],
            degraded=degraded,
        )


async def test_planner_uses_only_allowlisted_actions_and_hard_step_limit() -> None:
    planner = BoundedPlanner(PlannerPolicy())
    variant = QueryVariant(id="qv", query="CrashLoopBackOff", language="en", kind="original")
    result, trace = await planner.run(
        variant.query,
        [variant],
        FakeEngine(),  # type: ignore[arg-type]
        PlannerBudget(
            max_steps=2,
            max_rewrite_calls=1,
            max_elapsed_ms=2000,
            max_retrieval_tokens=1000,
        ),
    )
    assert len(trace.steps) == 2
    assert trace.limit_reached is True
    assert {item.action for item in trace.steps}.issubset(set(RetrievalAction))
    assert all("SHELL" not in item.action for item in trace.steps)
    assert result.degraded is True


async def test_planner_can_disable_wall_clock_budget() -> None:
    budget = PlannerBudget(
        max_steps=1,
        max_rewrite_calls=1,
        max_elapsed_ms=None,
        max_retrieval_tokens=1000,
    )
    variant = QueryVariant(id="qv", query="OOMKilled", language="en", kind="original")

    result, trace = await BoundedPlanner(PlannerPolicy()).run(
        variant.query,
        [variant],
        FakeEngine(),  # type: ignore[arg-type]
        budget,
    )

    assert budget.remaining_seconds is None
    assert trace.stopped_reason == "MAX_STEPS"
    assert result.candidates


async def test_deep_planner_consumes_at_most_one_additional_rewrite() -> None:
    budget = PlannerBudget(
        max_steps=4,
        max_rewrite_calls=1,
        max_elapsed_ms=2000,
        max_retrieval_tokens=1000,
    )
    rewriter = QueryRewriter(TerminologyGuard(["CrashLoopBackOff"], {}), MixedTokenizer())
    variant = QueryVariant(id="qv", query="CrashLoopBackOff", language="en", kind="original")
    _, trace = await BoundedPlanner(PlannerPolicy()).run(
        variant.query,
        [variant],
        FakeEngine(),  # type: ignore[arg-type]
        budget,
        rewriter,
    )
    assert RetrievalAction.EXPAND_BILINGUAL in {item.action for item in trace.steps}
    assert budget.rewrite_calls == 1
    assert len(trace.steps) <= 4


async def test_agent_decision_is_allowlisted_and_bounded() -> None:
    class Generator:
        calls = 0

        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            self.calls += 1
            return {
                "action": "SEARCH_BM25" if self.calls == 1 else "STOP",
                "variant_ids": ["qv"],
                "reason_code": "AGENT_LOW_RECALL",
            }

    generator = Generator()
    planner = BoundedPlanner(PlannerPolicy(), PlannerAgent(generator))
    variant = QueryVariant(id="qv", query="CrashLoopBackOff", language="en", kind="original")
    _, trace = await planner.run(
        variant.query,
        [variant],
        FakeEngine(),  # type: ignore[arg-type]
        PlannerBudget(
            max_steps=4,
            max_rewrite_calls=1,
            max_elapsed_ms=2000,
            max_retrieval_tokens=1000,
            max_agent_calls=2,
        ),
    )

    assert generator.calls == 2
    assert trace.agent_calls == 2
    assert [step.action for step in trace.steps] == [RetrievalAction.SEARCH_BM25]


async def test_agent_cannot_stop_before_first_retrieval() -> None:
    class Generator:
        async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
            return {"action": "STOP", "reason_code": "ENOUGH_EVIDENCE"}

    planner = BoundedPlanner(PlannerPolicy(), PlannerAgent(Generator()))
    variant = QueryVariant(id="qv", query="Pod", language="en", kind="original")
    _, trace = await planner.run(
        variant.query,
        [variant],
        FakeEngine(),  # type: ignore[arg-type]
        PlannerBudget(
            max_steps=1,
            max_rewrite_calls=1,
            max_elapsed_ms=2000,
            max_retrieval_tokens=1000,
            max_agent_calls=1,
        ),
    )

    assert trace.steps
