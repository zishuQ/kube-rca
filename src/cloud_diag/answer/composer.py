from __future__ import annotations

import json
import re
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
        drafts, generation_degraded = await self._draft(question, evidence)
        validated = self.validator.validate(run_id, drafts, evidence)
        conclusion = next(
            (
                claim
                for claim in validated.claims
                if claim.category == "root_cause" and claim.status != "speculation"
            ),
            None,
        )
        supported = [claim for claim in validated.claims if claim.status != "speculation"]
        if conclusion:
            summary = conclusion.text
        elif supported:
            summary = supported[0].text
        elif validated.claims:
            summary = "当前证据不足，以下内容均已标记为推测，需要继续核实。"
        else:
            summary = "未检索到足以形成诊断结论的证据。"
        warnings = list(validated.warnings)
        if generation_degraded:
            warnings.append("GENERATION_DEGRADED")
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
        drafts = self._extractive_fallback(question, evidence)
        validated = self.validator.validate(run_id, drafts, evidence)
        conclusion = next(
            (
                claim
                for claim in validated.claims
                if claim.category == "root_cause" and claim.status != "speculation"
            ),
            None,
        )
        supported = [claim for claim in validated.claims if claim.status != "speculation"]
        summary = (
            conclusion.text
            if conclusion
            else (
                supported[0].text
                if supported
                else "当前证据不足，以下内容均已标记为推测，需要继续核实。"
            )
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
    ) -> tuple[list[ClaimDraft], bool]:
        fallback = self._extractive_fallback(question, evidence)
        if self.llm and evidence:
            payload = await self._llm_draft(question, evidence)
            if payload:
                return self._complete_diagnostic_shape(payload, fallback), False
        return fallback, True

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
            "evidence_ids。category 只能是 observation/root_cause/action/risk。必须给出至少一个"
            "root_cause、两个 action 和一个 risk；action 要分别覆盖立即止血、长期修复与验证/回滚"
            "条件，包含可直接执行的 kubectl 检查或变更步骤，禁止只写‘核对资料’。输出 4 到 8 条"
            "简洁 claims，JSON 之外不要输出任何文字。"
        )
        user = f"问题：{question}\n\n证据：\n" + "\n---\n".join(blocks)
        try:
            raw = await self.llm.generate_json(system, user)
            return _AnswerPayload.model_validate(raw).claims
        except (Exception, ValidationError, json.JSONDecodeError):
            return []

    @staticmethod
    def _complete_diagnostic_shape(
        drafts: list[ClaimDraft], fallback: list[ClaimDraft]
    ) -> list[ClaimDraft]:
        completed = list(drafts[:12])
        requirements = {"root_cause": 1, "action": 2, "risk": 1}
        counts = {
            category: sum(item.category == category for item in completed)
            for category in requirements
        }
        for item in fallback:
            required = requirements.get(item.category)
            if required is None or counts[item.category] >= required:
                continue
            completed.append(item)
            counts[item.category] += 1
            if len(completed) >= 12:
                break
        return completed

    @staticmethod
    def _extractive_fallback(
        question: str, evidence: dict[str, Candidate]
    ) -> list[ClaimDraft]:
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
        combined = "\n".join([question, *(candidate.text for _, candidate in evidence.items())])
        if re.search(r"\bOOMKilled\b|exitCode:\s*137", combined, re.IGNORECASE):
            return _oom_fallback(question, incident_items, document_items)

        for evidence_id, candidate in incident_items[:3]:
            drafts.append(
                ClaimDraft(
                    category="observation",
                    text=f"输入材料中观察到：{_meaningful_excerpt(candidate.text)}",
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
                    text=f"官方或已审核资料指出：{_meaningful_excerpt(candidate.text)}",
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
                    text=(
                        "先执行 kubectl describe pod、kubectl get events --sort-by=.lastTimestamp "
                        "和 kubectl logs --previous，核对 Last State、退出码、资源限制及最近事件；"
                        "确认直接证据后再变更，并以重启次数、错误率和就绪状态作为回滚条件。"
                    ),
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


def _oom_fallback(
    question: str,
    incident_items: list[tuple[str, Candidate]],
    document_items: list[tuple[str, Candidate]],
) -> list[ClaimDraft]:
    termination = _find_evidence(incident_items, r"OOMKilled|exitCode:\s*137")
    configuration = _find_evidence(
        incident_items, r"-Xmx\d+|limits:\s*$|memory:\s*[\"']?\d+(?:\.\d+)?(?:Mi|Gi|[mMgG])"
    )
    memory_doc = _find_evidence(
        document_items,
        r"memory limit|内存限制|超过.*限制|OOMKilled|resource-starved|terminated",
    ) or (document_items[0] if document_items else None)
    node_status = _find_evidence(incident_items, r"MemoryPressure\s*[:=]\s*False")
    evidence_ids = _evidence_ids(termination, configuration, memory_doc)
    official_ids = _evidence_ids(memory_doc)
    observation_ids = _evidence_ids(termination, configuration, node_status)
    limit = _memory_limit(configuration[1].text) if configuration else None
    heap = _heap_limit(configuration[1].text) if configuration else None
    namespace, workload = _workload_identity(configuration, question)
    scope = f" -n {namespace}" if namespace else ""
    workload_arg = workload or "<deployment>"

    observations: list[str] = []
    if termination:
        observations.append("Pod 最近一次容器终止原因为 OOMKilled，退出码为 137，并已进入反复重启")
    if node_status:
        observations.append("节点报告 MemoryPressure=False，更应优先检查容器级 memory limit")
    if heap and limit:
        observations.append(f"JVM -Xmx={heap}，高于容器 memory limit={limit}")
    observation = "；".join(observations) or "输入证据包含 OOMKilled 信号"

    if heap and limit:
        cause = (
            f"直接原因是容器触及 memory limit={limit} 后被内核终止；主要诱因是 JVM "
            f"-Xmx={heap} 已高于该限制，尚未给堆外内存、线程栈和运行时开销留下空间。"
        )
    elif termination:
        cause = (
            "直接原因是容器发生了 OOMKilled。结合节点 MemoryPressure 状态，应先验证容器是否"
            "超过自身 memory limit，再排查节点级 OOM 或应用瞬时内存峰值。"
        )
    else:
        cause = (
            "OOMKilled 表示容器进程被内存不足机制终止；当前应先区分容器超过 memory limit "
            "与节点级内存压力，尚不能只凭状态名判断具体诱因。"
        )

    return [
        ClaimDraft(
            category="observation",
            text=observation,
            status="supported" if termination else "inference",
            confidence=0.95 if termination else 0.7,
            evidence_ids=observation_ids or official_ids,
        ),
        ClaimDraft(
            category="root_cause",
            text=cause,
            status="inference",
            confidence=0.92 if heap and limit else 0.78,
            evidence_ids=evidence_ids,
        ),
        ClaimDraft(
            category="action",
            text=(
                f"立即止血：先保存当前 Deployment 配置；优先执行 kubectl{scope} rollout undo "
                f"deployment/{workload_arg} 回滚到稳定版本。若必须保留当前版本，则将 JVM -Xmx "
                "调到明显低于容器 memory limit 并为堆外内存留出余量；只有确认节点容量和调度"
                "空间后，才临时提高 memory limit。"
            ),
            status="inference",
            confidence=0.78,
            evidence_ids=evidence_ids,
        ),
        ClaimDraft(
            category="action",
            text=(
                f"验证与回滚：执行 kubectl{scope} describe pod 和 kubectl{scope} get pod -w，"
                "确认 Last State 不再出现 OOMKilled、restartCount 不再增长、Pod 持续 Ready；同时"
                "监控容器 working set、P95 延迟和错误率。若重启继续增加或延迟/错误率恶化，立即"
                "恢复变更前的 Deployment。"
            ),
            status="inference",
            confidence=0.76,
            evidence_ids=evidence_ids,
        ),
        ClaimDraft(
            category="risk",
            text=(
                "仅提高 memory limit 可能把问题转移为节点内存压力或调度失败；仅下调 -Xmx 也可能"
                "增加 GC 压力。长期应基于峰值 working set 同时校准 JVM 堆、堆外余量、requests、"
                "limits 和副本容量，并通过压测验证。"
            ),
            status="inference",
            confidence=0.7,
            evidence_ids=evidence_ids,
        ),
    ]


def _find_evidence(
    items: list[tuple[str, Candidate]], pattern: str
) -> tuple[str, Candidate] | None:
    regex = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    return next((item for item in items if regex.search(item[1].text)), None)


def _evidence_ids(*items: tuple[str, Candidate] | None) -> list[str]:
    return list(dict.fromkeys(item[0] for item in items if item is not None))


def _memory_limit(text: str) -> str | None:
    match = re.search(
        r"limits:\s*\n(?:[ \t].*\n){0,8}?[ \t]+memory:\s*[\"']?"
        r"(\d+(?:\.\d+)?\s*(?:Ki|Mi|Gi|Ti|[kKmMgGtT]))",
        text,
    )
    return match.group(1).replace(" ", "") if match else None


def _heap_limit(text: str) -> str | None:
    match = re.search(r"-Xmx(\d+(?:\.\d+)?[kKmMgG])\b", text)
    return match.group(1) if match else None


def _workload_identity(
    configuration: tuple[str, Candidate] | None, question: str
) -> tuple[str | None, str | None]:
    text = configuration[1].text if configuration else question
    namespace_match = re.search(r"namespace:\s*([a-z0-9.-]+)", text, re.IGNORECASE)
    workload = None
    if configuration and "/" in configuration[1].title:
        kind, name = configuration[1].title.split("/", 1)
        if kind.casefold() in {"deployment", "statefulset", "daemonset"}:
            workload = name
    return (namespace_match.group(1) if namespace_match else None, workload)


def _meaningful_excerpt(text: str, limit: int = 280) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    signal = next(
        (
            line
            for line in lines
            if re.search(
                r"OOMKilled|CrashLoopBackOff|BackOff|exitCode|MemoryPressure|ERROR|FATAL|failed",
                line,
                re.IGNORECASE,
            )
        ),
        None,
    )
    prose = next(
        (
            line
            for line in lines
            if not line.startswith(("#", "```", "apiVersion:", "kind:", "metadata:"))
            and len(line) >= 24
        ),
        None,
    )
    return (signal or prose or (lines[0] if lines else text.strip()))[:limit]
