from __future__ import annotations

import json
from typing import Protocol

from pydantic import BaseModel, Field, ValidationError

from cloud_diag.answer.citation_validator import CitationValidator, ClaimDraft
from cloud_diag.answer.models import DiagnosticAnswer
from cloud_diag.planner.budget import estimate_tokens
from cloud_diag.retrieval.models import Candidate


class JSONGenerator(Protocol):
    async def generate_json(self, system: str, user: str) -> dict[str, object]: ...


class _AnswerPayload(BaseModel):
    claims: list[ClaimDraft] = Field(min_length=1, max_length=12)


class AnswerComposer:
    def __init__(
        self,
        validator: CitationValidator,
        llm: JSONGenerator | None,
        generation_token_limit: int,
    ) -> None:
        self.validator = validator
        self.llm = llm
        self.generation_token_limit = generation_token_limit

    async def compose(
        self,
        run_id: str,
        question: str,
        candidates: list[Candidate],
        *,
        degraded: bool = False,
    ) -> DiagnosticAnswer:
        evidence = {f"E{index}": item for index, item in enumerate(candidates, start=1)}
        drafts = await self._draft(question, evidence)
        validated = self.validator.validate(run_id, drafts, evidence)
        supported = [claim for claim in validated.claims if claim.status != "speculation"]
        if supported:
            summary = supported[0].text
        elif validated.claims:
            summary = "当前证据不足，以下内容均已标记为推测，需要继续核实。"
        else:
            summary = "未检索到足以形成诊断结论的证据。"
        warnings = list(validated.warnings)
        if degraded:
            warnings.append("RETRIEVAL_DEGRADED")
        return DiagnosticAnswer(
            summary=summary,
            claims=validated.claims,
            citations=validated.citations,
            warnings=list(dict.fromkeys(warnings)),
            degraded=degraded,
        )

    async def compose_extractive(
        self,
        run_id: str,
        question: str,
        candidates: list[Candidate],
        *,
        degraded: bool = True,
    ) -> DiagnosticAnswer:
        evidence = {f"E{index}": item for index, item in enumerate(candidates, start=1)}
        drafts = self._extractive_fallback(evidence)
        validated = self.validator.validate(run_id, drafts, evidence)
        supported = [claim for claim in validated.claims if claim.status != "speculation"]
        summary = (
            supported[0].text
            if supported
            else "当前证据不足，以下内容均已标记为推测，需要继续核实。"
        )
        return DiagnosticAnswer(
            summary=summary,
            claims=validated.claims,
            citations=validated.citations,
            warnings=list(dict.fromkeys([*validated.warnings, "GENERATION_DEGRADED"])),
            degraded=degraded,
        )

    async def _draft(
        self, question: str, evidence: dict[str, Candidate]
    ) -> list[ClaimDraft]:
        if self.llm and evidence:
            payload = await self._llm_draft(question, evidence)
            if payload:
                return payload
        return self._extractive_fallback(evidence)

    async def _llm_draft(
        self, question: str, evidence: dict[str, Candidate]
    ) -> list[ClaimDraft]:
        assert self.llm is not None
        blocks: list[str] = []
        used_tokens = estimate_tokens(question)
        for evidence_id, candidate in evidence.items():
            block = (
                f"[{evidence_id}] type={candidate.source_tier} title={candidate.title}\n"
                f"version={candidate.product_version} language={candidate.language}\n"
                f"content:\n{candidate.text}\n"
            )
            block_tokens = estimate_tokens(block)
            if used_tokens + block_tokens > self.generation_token_limit:
                break
            blocks.append(block)
            used_tokens += block_tokens
        system = (
            "你是云原生故障诊断器。只能依据给出的证据生成中文结论，不得补充未出现的事实。"
            "不要输出思维链。CrashLoopBackOff、OOMKilled、ReadinessProbe 等技术词必须保持原文。"
            "每个结论只能引用方括号中的 evidence id。证据不足时 status 必须为 speculation。"
            "返回 JSON 对象，字段 claims；每项包含 category、text、status、major、confidence、"
            "evidence_ids。category 只能是 observation/root_cause/action/risk。"
        )
        user = f"问题：{question}\n\n证据：\n" + "\n---\n".join(blocks)
        try:
            raw = await self.llm.generate_json(system, user)
            return _AnswerPayload.model_validate(raw).claims
        except (Exception, ValidationError, json.JSONDecodeError):
            return []

    @staticmethod
    def _extractive_fallback(evidence: dict[str, Candidate]) -> list[ClaimDraft]:
        drafts: list[ClaimDraft] = []
        document_items = [
            (evidence_id, candidate)
            for evidence_id, candidate in evidence.items()
            if candidate.source_tier != "incident"
        ]
        incident_items = [
            (evidence_id, candidate)
            for evidence_id, candidate in evidence.items()
            if candidate.source_tier == "incident"
        ]
        for evidence_id, candidate in incident_items[:2]:
            drafts.append(
                ClaimDraft(
                    category="observation",
                    text=f"输入材料中观察到：{_first_line(candidate.text)}",
                    status="supported",
                    major=True,
                    confidence=0.9,
                    evidence_ids=[evidence_id],
                )
            )
        for evidence_id, candidate in document_items[:3]:
            drafts.append(
                ClaimDraft(
                    category="observation",
                    text=f"官方或已审核资料指出：{_first_line(candidate.text)}",
                    status="supported",
                    major=True,
                    confidence=0.75,
                    evidence_ids=[evidence_id],
                )
            )
        if document_items:
            evidence_id, _ = document_items[0]
            drafts.append(
                ClaimDraft(
                    category="action",
                    text="建议先按所引资料核对对应资源状态、配置字段和事件，再执行变更。",
                    status="inference",
                    major=True,
                    confidence=0.55,
                    evidence_ids=[evidence_id],
                )
            )
        if not drafts:
            drafts.append(
                ClaimDraft(
                    category="root_cause",
                    text="现有证据不足，无法可靠判断根因。",
                    status="speculation",
                    major=True,
                    confidence=0.1,
                    evidence_ids=[],
                )
            )
        return drafts


def _first_line(text: str, limit: int = 280) -> str:
    value = next((line.strip() for line in text.splitlines() if line.strip()), text.strip())
    return value[:limit]
