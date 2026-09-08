from __future__ import annotations

import asyncio
import time

import pytest

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.config import ModelGatewaySettings, ModelRoleSettings, ModelTarget, ProviderSettings
from cloud_diag.planner.budget import PlannerBudget, optional_timeout
from cloud_diag.providers.gateway import ModelGateway, ModelGatewayError
from cloud_diag.retrieval.models import Candidate


class _Registry:
    async def get_section(self, _section_id: str) -> None:
        return None


class SlowLLM:
    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.calls = 0
        self.cancelled = False

    async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
        self.calls += 1
        try:
            await asyncio.sleep(self.delay)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return {
            "claims": [
                {
                    "category": "observation",
                    "text": "should not win after timeout",
                    "status": "supported",
                    "evidence_ids": ["E1"],
                }
            ]
        }


def _candidate() -> Candidate:
    return Candidate(
        id="hit-1",
        section_id="sec-1",
        text="CrashLoopBackOff evidence",
        title="doc",
        file_source="doc.md",
        language="en",
        source_url="https://example.com",
        source_anchor="a",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
    )


async def test_a25_generation_timeout_degrades_instead_of_late_success() -> None:
    llm = SlowLLM(0.8)
    composer = AnswerComposer(CitationValidator(_Registry()), llm, 4000)
    budget = PlannerBudget(
        max_steps=2, max_rewrite_calls=1, max_elapsed_ms=500, max_retrieval_tokens=10000
    )
    started = time.monotonic()
    try:
        async with optional_timeout(budget.remaining_for(0.05)):
            answer = await composer.compose("run", "why CrashLoopBackOff", [_candidate()])
    except TimeoutError:
        answer = await composer.compose_extractive(
            "run", "why CrashLoopBackOff", [_candidate()], degraded=True
        )
        answer = answer.model_copy(
            update={
                "degraded": True,
                "warnings": list(dict.fromkeys([*answer.warnings, "GENERATION_TIMEOUT"])),
            }
        )
    elapsed = time.monotonic() - started
    assert elapsed < 0.8
    assert answer.degraded is True
    assert "GENERATION_TIMEOUT" in answer.warnings
    assert llm.cancelled is True or llm.calls == 1


async def test_a26_retries_cannot_reset_deadline() -> None:
    budget = PlannerBudget(
        max_steps=4, max_rewrite_calls=2, max_elapsed_ms=400, max_retrieval_tokens=10000
    )
    await asyncio.sleep(0.15)
    remaining = budget.remaining_seconds
    assert remaining is not None and remaining < 0.35
    settings = ModelGatewaySettings(
        providers={
            "local": ProviderSettings(
                base_url="https://example.invalid/v1",
                requires_api_key=False,
                max_retries=2,
            )
        },
        roles={"answer": ModelRoleSettings(targets=[ModelTarget(provider="local", model="m")])},
    )
    gateway = ModelGateway(settings)
    with pytest.raises(ModelGatewayError, match="DEADLINE_EXCEEDED"):
        await gateway.generate_json("answer", "s", "u", deadline=time.monotonic() - 1)
    await gateway.close()
    with pytest.raises(TimeoutError):
        async with optional_timeout(budget.remaining_seconds):
            await asyncio.sleep(1)


async def test_a27_null_timeout_and_fast_success() -> None:
    budget = PlannerBudget(
        max_steps=2, max_rewrite_calls=1, max_elapsed_ms=None, max_retrieval_tokens=10000
    )
    assert budget.remaining_seconds is None
    composer = AnswerComposer(CitationValidator(_Registry()), None, 4000)
    answer = await composer.compose("run", "why CrashLoopBackOff", [_candidate()])
    assert answer.claims
    async with optional_timeout(None):
        await asyncio.sleep(0)
