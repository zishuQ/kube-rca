from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class RetrievalAction(StrEnum):
    SEARCH_BM25 = "SEARCH_BM25"
    SEARCH_LIGHTRAG_MIX = "SEARCH_LIGHTRAG_MIX"
    SEARCH_LIGHTRAG_NAIVE = "SEARCH_LIGHTRAG_NAIVE"
    SEARCH_LIGHTRAG_LOCAL = "SEARCH_LIGHTRAG_LOCAL"
    SEARCH_LIGHTRAG_GLOBAL = "SEARCH_LIGHTRAG_GLOBAL"
    SEARCH_LIGHTRAG_HYBRID = "SEARCH_LIGHTRAG_HYBRID"
    SEARCH_LIGHTRAG_HYDE = "SEARCH_LIGHTRAG_HYDE"
    EXPAND_BILINGUAL = "EXPAND_BILINGUAL"
    FOLLOW_ALIGNED_SECTION = "FOLLOW_ALIGNED_SECTION"
    STOP = "STOP"


class PlanAction(BaseModel):
    action: RetrievalAction
    variant_ids: list[str] = Field(default_factory=list, max_length=4)
    reason_code: str = Field(pattern=r"^[A-Z0-9_]{1,64}$")

    @property
    def signature(self) -> str:
        return f"{self.action}:{','.join(sorted(self.variant_ids))}"


class PlannerTrace(BaseModel):
    steps: list[PlanAction] = Field(default_factory=list)
    stopped_reason: str
    elapsed_ms: int
    retrieval_tokens: int
    agent_calls: int = 0
    limit_reached: bool = False
