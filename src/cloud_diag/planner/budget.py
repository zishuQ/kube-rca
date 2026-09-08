from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field


class BudgetExceeded(RuntimeError):
    pass


@dataclass(slots=True)
class PlannerBudget:
    max_steps: int
    max_rewrite_calls: int
    max_elapsed_ms: int | None
    max_retrieval_tokens: int
    max_agent_calls: int = 0
    steps: int = 0
    rewrite_calls: int = 0
    agent_calls: int = 0
    retrieval_tokens: int = 0
    started: float = field(default_factory=time.monotonic)

    @property
    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self.started) * 1000)

    @property
    def deadline(self) -> float | None:
        if self.max_elapsed_ms is None:
            return None
        return self.started + self.max_elapsed_ms / 1000

    @property
    def remaining_seconds(self) -> float | None:
        if self.deadline is None:
            return None
        return self.deadline - time.monotonic()

    def remaining_for(self, reserve_seconds: float = 0.05) -> float | None:
        remaining = self.remaining_seconds
        if remaining is None:
            return None
        return remaining - reserve_seconds

    def consume_step(self) -> None:
        if self.steps >= self.max_steps:
            raise BudgetExceeded("MAX_STEPS")
        if self.remaining_seconds is not None and self.remaining_seconds <= 0:
            raise BudgetExceeded("MAX_ELAPSED")
        self.steps += 1

    def consume_rewrite(self) -> None:
        if self.rewrite_calls >= self.max_rewrite_calls:
            raise BudgetExceeded("MAX_REWRITES")
        self.rewrite_calls += 1

    def consume_agent(self) -> None:
        if self.agent_calls >= self.max_agent_calls:
            raise BudgetExceeded("MAX_AGENT_CALLS")
        self.agent_calls += 1

    def add_context(self, text: str) -> None:
        self.retrieval_tokens += estimate_tokens(text)
        if self.retrieval_tokens > self.max_retrieval_tokens:
            raise BudgetExceeded("MAX_RETRIEVAL_TOKENS")


def estimate_tokens(text: str) -> int:
    ascii_count = sum(1 for character in text if ord(character) < 128)
    non_ascii_count = len(text) - ascii_count
    return max(1, ascii_count // 4 + non_ascii_count)


@asynccontextmanager
async def optional_timeout(seconds: float | None) -> AsyncIterator[None]:
    if seconds is None:
        yield
        return
    if seconds <= 0:
        raise TimeoutError()
    async with asyncio.timeout(seconds):
        yield
