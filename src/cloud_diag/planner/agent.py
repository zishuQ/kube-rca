from __future__ import annotations

import json
import re
from typing import Any

from cloud_diag.planner.actions import PlanAction, RetrievalAction
from cloud_diag.retrieval.models import QueryVariant, RetrievalBundle

AGENT_SYSTEM = """你是 Kubernetes 故障诊断的检索规划器。
只返回一个 JSON 对象，不要输出解释或思维过程。
允许的 action：SEARCH_BM25、SEARCH_LIGHTRAG_MIX、SEARCH_LIGHTRAG_NAIVE、
SEARCH_LIGHTRAG_LOCAL、EXPAND_BILINGUAL、FOLLOW_ALIGNED_SECTION、STOP。
也可以选择 FOLLOW_ENTITY_RELATIONS 沿高置信 Kubernetes 实体关系补充证据。
只能选择允许的 action，reason_code 使用大写英文和下划线，长度不超过 64。
如果证据已经足够，返回 STOP。每次只选择一个 action，最多使用给定的 variant_ids。
"""
_REASON = re.compile(r"^[A-Z0-9_]{1,64}$")


class PlannerAgent:
    """Converts a bounded model response into one allowlisted retrieval action."""

    def __init__(self, generator: Any) -> None:
        self.generator = generator

    async def choose(
        self,
        query: str,
        variants: list[QueryVariant],
        bundles: list[RetrievalBundle],
        completed: set[RetrievalAction],
    ) -> PlanAction | None:
        payload = await self.generator.generate_json(
            AGENT_SYSTEM,
            self._prompt(query, variants, bundles, completed),
        )
        return self._parse(payload, variants, completed)

    @staticmethod
    def _prompt(
        query: str,
        variants: list[QueryVariant],
        bundles: list[RetrievalBundle],
        completed: set[RetrievalAction],
    ) -> str:
        observations: list[dict[str, object]] = []
        for bundle in bundles[-3:]:
            observations.append(
                {
                    "results": len(bundle.candidates),
                    "entities": [
                        str(item.get("entity_name"))
                        for item in bundle.entities[:6]
                        if item.get("entity_name")
                    ],
                    "previews": [
                        {"title": item.title, "text": item.text[:320]}
                        for item in bundle.candidates[:3]
                    ],
                }
            )
        return json.dumps(
            {
                "question": query[:4000],
                "variants": [
                    {"id": item.id, "language": item.language, "query": item.query[:500]}
                    for item in variants[:4]
                ],
                "completed_actions": sorted(action.value for action in completed),
                "observations": observations,
                "response_schema": {
                    "action": "one allowed action",
                    "variant_ids": ["optional variant ids"],
                    "reason_code": "UPPER_SNAKE_CASE",
                },
            },
            ensure_ascii=False,
        )

    @staticmethod
    def _parse(
        payload: dict[str, object],
        variants: list[QueryVariant],
        completed: set[RetrievalAction],
    ) -> PlanAction | None:
        try:
            action = RetrievalAction(str(payload.get("action", "")))
        except ValueError:
            return None
        if action != RetrievalAction.STOP and action in completed:
            return None
        variant_ids_raw = payload.get("variant_ids", [])
        variant_ids = (
            [str(item) for item in variant_ids_raw]
            if isinstance(variant_ids_raw, list)
            else []
        )
        known_ids = {item.id for item in variants}
        variant_ids = [item for item in variant_ids if item in known_ids][:4]
        if action != RetrievalAction.STOP and not variant_ids:
            variant_ids = [item.id for item in variants[:4]]
        reason_code = str(payload.get("reason_code", "AGENT_DECISION")).upper()
        if not _REASON.fullmatch(reason_code):
            reason_code = "AGENT_DECISION"
        return PlanAction(action=action, variant_ids=variant_ids, reason_code=reason_code)
