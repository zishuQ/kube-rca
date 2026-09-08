from __future__ import annotations

import asyncio
import time

from cloud_diag.planner.actions import PlanAction, PlannerTrace, RetrievalAction
from cloud_diag.planner.agent import PlannerAgent
from cloud_diag.planner.budget import BudgetExceeded, PlannerBudget, optional_timeout
from cloud_diag.planner.policy import PlannerPolicy
from cloud_diag.retrieval.engine import RetrievalEngine
from cloud_diag.retrieval.models import Candidate, QueryVariant, RetrievalBundle, RetrievalEvent
from cloud_diag.retrieval.rewrite import QueryRewriter


class BoundedPlanner:
    def __init__(self, policy: PlannerPolicy, agent: PlannerAgent | None = None) -> None:
        self.policy = policy
        self.agent = agent

    async def run(
        self,
        query: str,
        variants: list[QueryVariant],
        engine: RetrievalEngine,
        budget: PlannerBudget,
        rewriter: QueryRewriter | None = None,
    ) -> tuple[RetrievalBundle, PlannerTrace]:
        bundles: list[RetrievalBundle] = []
        completed: set[RetrievalAction] = set()
        signatures: set[str] = set()
        steps: list[PlanAction] = []
        stopped_reason = "STOP_ACTION"
        limit_reached = False

        while True:
            action = self.policy.next_action(variants, bundles, completed)
            if self.agent is not None:
                try:
                    budget.consume_agent()
                    async with optional_timeout(budget.remaining_seconds):
                        proposed = await self.agent.choose(
                            query, variants, bundles, completed
                        )
                except BudgetExceeded:
                    proposed = None
                except TimeoutError:
                    proposed = None
                except Exception:
                    # The model sees bounded previews only. A malformed or failed
                    # decision falls back to the deterministic policy below.
                    proposed = None
                if isinstance(proposed, PlanAction):
                    action = proposed
            # Never let a planner with no observations answer from an empty
            # corpus. It may choose the order of retrieval, but at least one
            # retrieval action must run before STOP is accepted.
            if not bundles and action.action == RetrievalAction.STOP:
                action = self.policy.next_action(variants, bundles, completed)
            if action.action == RetrievalAction.STOP:
                stopped_reason = action.reason_code
                break
            if action.signature in signatures:
                stopped_reason = "LOOP_DETECTED"
                limit_reached = True
                break
            try:
                budget.consume_step()
            except BudgetExceeded as exc:
                stopped_reason = str(exc)
                limit_reached = True
                break
            signatures.add(action.signature)
            steps.append(action)
            if action.action == RetrievalAction.EXPAND_BILINGUAL:
                try:
                    budget.consume_rewrite()
                except BudgetExceeded as exc:
                    stopped_reason = str(exc)
                    limit_reached = True
                    break
                if rewriter:
                    graph_terms = [
                        str(entity.get("entity_name"))
                        for bundle in bundles
                        for entity in bundle.entities
                        if entity.get("entity_name")
                    ][:8]
                    expansion_query = f"{query} {' '.join(graph_terms)}".strip()
                    try:
                        async with optional_timeout(budget.remaining_seconds):
                            expanded = await rewriter.rewrite(
                                expansion_query, max_variants=3
                            )
                    except TimeoutError:
                        stopped_reason = "MAX_ELAPSED"
                        limit_reached = True
                        break
                    known = {variant.query.casefold() for variant in variants}
                    for variant in expanded:
                        key = variant.query.casefold()
                        if key not in known:
                            variants.append(variant)
                            known.add(key)
                completed.add(action.action)
                continue
            try:
                async with optional_timeout(budget.remaining_seconds):
                    new_bundles = await self._execute(action, variants, bundles, engine)
            except TimeoutError:
                stopped_reason = "MAX_ELAPSED"
                limit_reached = True
                break
            for bundle in new_bundles:
                try:
                    # The policy only sees bounded previews. Full candidates stay available to RRF,
                    # but are never injected wholesale into a planner prompt.
                    for candidate in bundle.candidates[:3]:
                        budget.add_context(candidate.text)
                except BudgetExceeded as exc:
                    stopped_reason = str(exc)
                    limit_reached = True
                    break
                bundles.append(bundle)
            completed.add(action.action)
            if limit_reached:
                break

        try:
            async with optional_timeout(budget.remaining_seconds):
                final = await engine.finalize(
                    query, bundles, degraded=limit_reached
                )
        except TimeoutError:
            deduplicated: dict[str, Candidate] = {}
            for bundle in bundles:
                for candidate in bundle.candidates:
                    deduplicated.setdefault(candidate.section_id, candidate)
            final = RetrievalBundle(
                candidates=list(deduplicated.values())[:12],
                trace=[event for bundle in bundles for event in bundle.trace],
                entities=[entity for bundle in bundles for entity in bundle.entities],
                relationships=[
                    relation for bundle in bundles for relation in bundle.relationships
                ],
                degraded=True,
            )
            stopped_reason = "MAX_ELAPSED"
            limit_reached = True
        return final, PlannerTrace(
            steps=steps,
            stopped_reason=stopped_reason,
            elapsed_ms=budget.elapsed_ms,
            retrieval_tokens=budget.retrieval_tokens,
            agent_calls=budget.agent_calls,
            limit_reached=limit_reached,
        )

    async def _execute(
        self,
        action: PlanAction,
        variants: list[QueryVariant],
        existing: list[RetrievalBundle],
        engine: RetrievalEngine,
    ) -> list[RetrievalBundle]:
        selected = [variant for variant in variants if variant.id in action.variant_ids]
        if action.action == RetrievalAction.FOLLOW_ALIGNED_SECTION:
            candidates = [candidate for bundle in existing for candidate in bundle.candidates]
            started = time.monotonic()
            result = await engine.aligned_candidates(candidates)
            result.trace.append(
                RetrievalEvent(
                    action=action.action,
                    query="alignment lookup",
                    variant_id=selected[0].id if selected else "none",
                    result_count=len(result.candidates),
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                    reason_code=action.reason_code,
                )
            )
            return [result]
        if action.action == RetrievalAction.SEARCH_BM25:
            calls = [engine.search_bm25(variant) for variant in selected]
        elif action.action == RetrievalAction.SEARCH_LIGHTRAG_MIX:
            calls = [engine.search_lightrag(variant, "mix") for variant in selected]
        elif action.action == RetrievalAction.SEARCH_LIGHTRAG_NAIVE:
            calls = [engine.search_lightrag(variant, "naive") for variant in selected]
        elif action.action == RetrievalAction.SEARCH_LIGHTRAG_LOCAL:
            calls = [engine.search_lightrag(variant, "local") for variant in selected]
        elif action.action == RetrievalAction.SEARCH_LIGHTRAG_GLOBAL:
            calls = [engine.search_lightrag(variant, "global") for variant in selected]
        elif action.action == RetrievalAction.SEARCH_LIGHTRAG_HYBRID:
            calls = [engine.search_lightrag(variant, "hybrid") for variant in selected]
        elif action.action == RetrievalAction.SEARCH_LIGHTRAG_HYDE:
            # HyDE is intentionally one bounded semantic expansion, never a
            # fan-out over every MQE variant.
            calls = [engine.search_lightrag_hyde(variant) for variant in selected[:1]]
        else:
            return []
        results = await asyncio.gather(*calls, return_exceptions=True)
        bundles: list[RetrievalBundle] = []
        for outcome in results:
            if isinstance(outcome, BaseException):
                continue
            for event in outcome.trace:
                event.reason_code = action.reason_code
            bundles.append(outcome)
        return bundles
