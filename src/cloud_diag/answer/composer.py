from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any, Literal, Protocol

from pydantic import ValidationError

from cloud_diag.answer.citation_validator import CitationValidator, ClaimDraft
from cloud_diag.answer.models import DiagnosticAnswer
from cloud_diag.answer.oom import compare_heap_and_limit, extract_container_facts
from cloud_diag.ingest.incident_selection import incident_evidence_warnings
from cloud_diag.planner.budget import estimate_tokens
from cloud_diag.retrieval.models import Candidate

logger = logging.getLogger(__name__)


class JSONGenerator(Protocol):
    async def generate_json(self, system: str, user: str) -> dict[str, object]: ...


def _parse_llm_claims(raw: object) -> tuple[list[ClaimDraft], bool]:
    """Keep valid model claims when one oversized or malformed item is present."""

    if not isinstance(raw, Mapping):
        raise ValueError("answer payload is not an object")
    raw_claims = raw.get("claims")
    if not isinstance(raw_claims, list):
        raise ValueError("answer payload has no claims list")

    drafts: list[ClaimDraft] = []
    repaired = False
    for item in raw_claims:
        if not isinstance(item, Mapping):
            repaired = True
            continue
        normalized, item_repaired = _normalize_claim(item)
        repaired = repaired or item_repaired
        if normalized is None:
            continue
        try:
            drafts.append(ClaimDraft.model_validate(normalized))
        except ValidationError:
            repaired = True

    if not drafts:
        raise ValueError("answer payload has no valid claims")
    return drafts, repaired


def _normalize_claim(item: Mapping[str, Any]) -> tuple[dict[str, object] | None, bool]:
    """Apply loss-only repairs before validating an individual model claim."""

    repaired = False
    category = item.get("category")
    if category not in {"observation", "root_cause", "action", "risk"}:
        return None, True

    text = item.get("text")
    if not isinstance(text, str) or not text.strip():
        return None, True
    text = text.strip()
    if len(text) > 2000:
        text = _truncate_claim_text(text, 2000)
        repaired = True

    status = item.get("status", "inference")
    if status not in {"supported", "inference", "speculation"}:
        status = "inference"
        repaired = True

    major = item.get("major", True)
    if not isinstance(major, bool):
        if isinstance(major, str) and major.strip().lower() in {"true", "false"}:
            major = major.strip().lower() == "true"
        else:
            major = bool(major)
        repaired = True

    confidence = item.get("confidence", 0.5)
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        confidence = 0.5
        repaired = True
    if not 0 <= confidence <= 1:
        confidence = max(0.0, min(1.0, confidence))
        repaired = True

    raw_ids = item.get("evidence_ids", [])
    if isinstance(raw_ids, str):
        raw_ids = [raw_ids]
        repaired = True
    if not isinstance(raw_ids, list):
        raw_ids = []
        repaired = True
    evidence_ids = [value.strip() for value in raw_ids if isinstance(value, str) and value.strip()]
    if len(evidence_ids) != len(raw_ids):
        repaired = True
    if len(evidence_ids) > 8:
        evidence_ids = evidence_ids[:8]
        repaired = True

    return {
        "category": category,
        "text": text,
        "status": status,
        "major": major,
        "confidence": confidence,
        "evidence_ids": evidence_ids,
    }, repaired


def _truncate_claim_text(text: str, limit: int) -> str:
    """Prefer a natural sentence boundary; never generate new wording."""

    boundary = max(text.rfind(marker, limit // 2, limit) for marker in "。！？.!?\n")
    return text[: boundary + 1 if boundary >= limit // 2 else limit].rstrip()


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
        drafts, generation_degraded, generation_repaired = await self._draft(question, evidence)
        validated = await self.validator.validate(run_id, drafts, evidence)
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
        incident_warnings = incident_evidence_warnings(candidates)
        warnings = [*validated.warnings, *incident_warnings]
        if generation_degraded:
            warnings.append("GENERATION_DEGRADED")
        elif generation_repaired:
            warnings.append("GENERATION_REPAIRED")
        if degraded:
            warnings.append("RETRIEVAL_DEGRADED")
        return DiagnosticAnswer(
            summary=summary,
            claims=validated.claims,
            citations=validated.citations,
            warnings=list(dict.fromkeys(warnings)),
            degraded=degraded or bool(incident_warnings),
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
        validated = await self.validator.validate(run_id, drafts, evidence)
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
        incident_warnings = incident_evidence_warnings(candidates)
        return DiagnosticAnswer(
            summary=summary,
            claims=validated.claims,
            citations=validated.citations,
            warnings=list(
                dict.fromkeys([*validated.warnings, "GENERATION_DEGRADED", *incident_warnings])
            ),
            degraded=degraded or bool(incident_warnings),
        )

    async def _draft(
        self, question: str, evidence: dict[str, Candidate]
    ) -> tuple[list[ClaimDraft], bool, bool]:
        fallback = self._extractive_fallback(question, evidence)
        if self.llm and evidence:
            payload, repaired = await self._llm_draft(question, evidence)
            if payload:
                # Do not pad a successful model answer with the deterministic
                # fallback. That produced a repetitive, template-like answer
                # even when the retrieved evidence called for a different flow.
                return payload, False, repaired
        return fallback, True, False

    async def _llm_draft(
        self, question: str, evidence: dict[str, Candidate]
    ) -> tuple[list[ClaimDraft], bool]:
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
            "evidence_ids。category 只能是 observation/root_cause/action/risk。先准确描述已观察到的"
            "事实，再给出有条件的根因判断；只提出与当前证据相关的行动，不要为了凑结构输出固定的"
            "止血、回滚或验证话术。action 应说明执行目的、预期观察结果和下一步分支；需要命令时给出"
            "完整可复制的 kubectl 命令。没有足够证据时明确说出缺什么以及如何补采，而不是猜测。"
            "按证据需要输出足以让值班工程师完成排查的 claims，不凑固定条数、不省略必要步骤；"
            "每条只表达一个判断或步骤，把检查命令、预期结果和分支写完整，"
            "JSON 之外不要输出任何文字。"
        )
        user = f"问题：{question}\n\n证据：\n" + "\n---\n".join(blocks)
        try:
            raw = await self.llm.generate_json(system, user)
            return _parse_llm_claims(raw)
        except (Exception, ValidationError) as error:
            # Never persist the model's raw response: it can contain incident
            # material. The exception class is enough to distinguish a model
            # transport failure from a schema mismatch in operational logs.
            logger.warning("answer generation rejected: %s", type(error).__name__)
            return [], False

    @staticmethod
    def _extractive_fallback(question: str, evidence: dict[str, Candidate]) -> list[ClaimDraft]:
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
                    text=f"已收录资料指出：{_meaningful_excerpt(candidate.text)}",
                    status="supported",
                    major=True,
                    confidence=0.75,
                    evidence_ids=[evidence_id],
                )
            )
        if document_items:
            drafts.extend(
                _generic_diagnostic_fallback(
                    combined,
                    [evidence_id for evidence_id, _ in document_items[:4]],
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


def _generic_diagnostic_fallback(combined: str, evidence_ids: list[str]) -> list[ClaimDraft]:
    signal = _diagnostic_signal(combined)
    cause, immediate, verification, risk = _scenario_guidance(signal)
    if "验证" not in verification:
        verification += " 这一步用于验证变更是否生效。"
    if "回滚" not in verification:
        verification += " 若指标恶化则回滚该项变更。"
    primary = evidence_ids[:1]
    secondary = evidence_ids[1:2] or primary
    tertiary = evidence_ids[2:3] or secondary
    return [
        ClaimDraft(
            category="root_cause",
            text=cause,
            status="inference",
            confidence=0.68,
            evidence_ids=primary,
        ),
        ClaimDraft(
            category="action",
            text=immediate,
            status="inference",
            confidence=0.66,
            evidence_ids=secondary,
        ),
        ClaimDraft(
            category="action",
            text=verification,
            status="inference",
            confidence=0.64,
            evidence_ids=tertiary,
        ),
        ClaimDraft(
            category="risk",
            text=risk,
            status="inference",
            confidence=0.58,
            evidence_ids=evidence_ids[-1:] or primary,
        ),
    ]


def _diagnostic_signal(text: str) -> str:
    patterns = (
        ("ImagePullBackOff", r"ImagePullBackOff|ErrImagePull|Failed to pull image"),
        ("FailedScheduling", r"FailedScheduling|unschedulable|0/\d+ nodes are available"),
        ("CrashLoopBackOff", r"CrashLoopBackOff|Back-off restarting failed container"),
        ("ProbeFailure", r"ReadinessProbe|LivenessProbe|readiness probe|liveness probe"),
    )
    return next(
        (name for name, pattern in patterns if re.search(pattern, text, re.I)),
        "PodFailure",
    )


def _scenario_guidance(signal: str) -> tuple[str, str, str, str]:
    if signal == "ImagePullBackOff":
        return (
            "直接故障机制是 kubelet 无法拉取容器镜像并进入 ImagePullBackOff；应以 Event 中的 "
            "not found、unauthorized、超时或证书错误区分镜像引用、仓库认证和网络原因。",
            "先执行 kubectl describe pod <pod> -n <namespace> 和 kubectl get pod <pod> "
            "-o jsonpath='{.spec.containers[*].image}'，核对镜像仓库、标签、imagePullPolicy 与 "
            "imagePullSecrets；按 Event 的明确错误修正镜像引用或 Secret，避免同时改多项。",
            "完成修正后执行 kubectl get pod <pod> -n <namespace> -w，确认拉取成功且 Pod "
            "持续 Ready；若新镜像仍拉取失败或错误率上升，立即恢复原镜像 digest、原 Secret "
            "引用或执行 kubectl rollout undo deployment/<name>。",
            "直接改用 latest、放宽仓库认证或替换 Secret 可能引入不可复现镜像和凭据泄露；"
            "变更前应保存 Deployment 与 Secret 引用，且不得在诊断输出中暴露凭据。",
        )
    if signal == "FailedScheduling":
        return (
            "直接故障机制是调度器找不到同时满足资源 requests、污点容忍和亲和性约束的节点，"
            "Pod 因 FailedScheduling 保持 Pending；具体阻断条件以最新 Event 为准。",
            "先执行 kubectl describe pod <pod> -n <namespace>、kubectl get events "
            "--sort-by=.lastTimestamp、kubectl top nodes 和 kubectl describe nodes，逐项核对 "
            "requests、nodeSelector/affinity、taints 与 tolerations，只修改 Event 指向的约束。",
            "完成约束调整后观察 kubectl get pod <pod> -n <namespace> -w，确认 Pod 被调度且持续 "
            "Ready，并检查节点剩余容量；若导致资源争抢、错误节点落点或驱逐增加，恢复原 requests、"
            "affinity/tolerations 或回滚 Deployment。",
            "盲目降低 requests 或添加宽泛 toleration 可能造成过度承诺、错误节点落点和后续驱逐；"
            "扩容或放宽约束前应验证容量与隔离边界。",
        )
    if signal == "CrashLoopBackOff":
        return (
            "直接故障机制是容器持续退出后 kubelet 对重启进行退避；应结合 Last State、退出码、"
            "kubectl logs --previous 与探针 Event 区分应用启动失败、配置错误和 "
            "LivenessProbe 杀死。",
            "先执行 kubectl describe pod <pod> -n <namespace>、kubectl logs <pod> "
            "-n <namespace> --previous 和 kubectl get pod <pod> -o yaml，核对退出码、启动参数、"
            "ConfigMap/Secret 挂载以及 LivenessProbe/StartupProbe 的失败记录。",
            "修正单一根因后观察 restartCount、Ready 状态和应用错误率至少一个完整"
            "探针周期；若重启继续增长或服务指标恶化，恢复原配置或执行 kubectl rollout undo "
            "deployment/<name>。",
            "仅延长探针延迟可能掩盖真实启动失败，仅反复重启会丢失现场；变更前应保存 Pod YAML、"
            "previous logs 和 Events，并设置明确回滚阈值。",
        )
    if signal == "ProbeFailure":
        return (
            "探针失败表明 kubelet 从配置的 HTTP、TCP、gRPC 或 exec 检查未得到成功结果；"
            "ReadinessProbe 失败只移出流量，LivenessProbe 失败可能触发容器重启。",
            "先执行 kubectl describe pod <pod> -n <namespace> 并查看探针 Event，核对 path、port、"
            "scheme、timeoutSeconds、failureThreshold 与容器实际监听地址；从 Pod 网络环境验证同一"
            "端点，确认是配置错误、依赖未就绪还是应用超时。",
            "部署修正后连续观察 Ready、restartCount、端点延迟与错误率多个探针周期；"
            "若流量恢复失败或重启增加，恢复原探针配置并执行 kubectl rollout undo "
            "deployment/<name>。",
            "放宽 timeout 或 failureThreshold 会延迟真实故障发现，过严配置则造成流量抖动或重启；"
            "应根据启动时间和端点延迟分布设定阈值。",
        )
    return (
        "当前只能确认 Pod 故障信号，尚需结合 Last State、Events 和日志确定唯一根因。",
        "先保存 Pod YAML、Events 和 previous logs，再根据明确错误逐项核对配置、依赖和资源。",
        "一次只实施一个变更，观察 Ready、restartCount、错误率和延迟；指标恶化时恢复原配置或"
        "回滚工作负载，并记录是哪项变更导致回归。",
        "在直接证据不足时同时修改多项会破坏归因并扩大故障范围。",
    )


def _oom_fallback(
    question: str,
    incident_items: list[tuple[str, Candidate]],
    document_items: list[tuple[str, Candidate]],
) -> list[ClaimDraft]:
    facts = extract_container_facts(incident_items, question)
    relation = compare_heap_and_limit(facts.heap, facts.limit)
    memory_doc = _find_evidence(
        document_items,
        r"memory limit|内存限制|超过.*限制|OOMKilled|resource-starved|terminated",
    )
    inspection_doc = _find_distinct_evidence(
        document_items,
        r"describe pod|debug.*pod|container.*state|previous.*logs|kubectl logs",
        memory_doc,
    )
    rollout_doc = _find_distinct_evidence(
        document_items,
        r"rollout (?:status|undo)|StatefulSet|DaemonSet|Deployment|verify|readiness|ready",
        memory_doc,
        inspection_doc,
    )
    node_status = _find_evidence(incident_items, r"MemoryPressure\s*[:=]\s*False")
    observation_ids = list(dict.fromkeys(facts.source_ids))
    document_ids = _evidence_ids(memory_doc, inspection_doc, rollout_doc)
    kind = facts.workload_kind
    resource = kind.casefold() if kind else "workload"
    namespace = facts.namespace
    scope = f" -n {namespace}" if namespace else ""
    workload_arg = facts.workload_name or f"<{resource}>"
    if kind in {"Deployment", "StatefulSet", "DaemonSet"} and facts.workload_name:
        recovery = (
            f"先保留现场并核实最近变更；确认需要回滚时，执行 "
            f"kubectl{scope} rollout undo {resource}/{workload_arg} 回滚该 {kind}。"
        )
    else:
        recovery = (
            "先保留现场并检查 Pod 的 metadata.ownerReferences，核实实际控制器及最近变更。"
            "当前没有可验证的控制器回滚目标，不能将 Pod 名称当作 Deployment 名称。"
        )

    observations: list[str] = []
    if facts.reason == "OOMKilled":
        observations.append("同一容器最近一次终止 reason=OOMKilled")
    elif facts.reason:
        observations.append(f"同一容器最近一次终止 reason={facts.reason}")
    if facts.exit_code is not None:
        observations.append(f"exitCode={facts.exit_code}")
    if facts.restart_count is not None:
        if facts.restart_count >= 2:
            observations.append(f"restartCount={facts.restart_count}，已反复重启")
        else:
            observations.append(f"restartCount={facts.restart_count}，不能据此断言反复重启")
    if node_status:
        observations.append("节点报告 MemoryPressure=False，应优先核验容器级 memory limit")
    if relation.status == "greater" and facts.heap and facts.limit:
        observations.append(
            f"JVM {facts.heap.raw} 数值大于容器 memory limit {facts.limit.raw}，属于配置风险"
        )
    elif relation.status == "equal" and facts.heap and facts.limit:
        observations.append(
            f"JVM {facts.heap.raw} 与容器 memory limit {facts.limit.raw} "
            "数值相等，不能报成为超过限制"
        )
    elif relation.status == "less" and facts.heap and facts.limit:
        observations.append(
            f"JVM {facts.heap.raw} 低于容器 memory limit {facts.limit.raw}，"
            "不能用堆配置超过限制解释本次事故"
        )
    elif facts.heap is None or facts.limit is None:
        missing = []
        if facts.heap is None:
            missing.append("可解析的 JVM -Xmx")
        if facts.limit is None:
            missing.append("可解析的容器 memory limit")
        observations.append("缺少" + "、".join(missing) + "，不能比较堆与 limit")
    if facts.container is None and len({item[1].title for item in incident_items}) > 1:
        observations.append("材料无法可靠关联到同一 Pod UID/容器，已停止跨容器拼接")
    observation = "；".join(observations) or "输入材料包含内存相关信号，但尚不足以形成确定事实"

    missing_bits: list[str] = []
    if facts.reason != "OOMKilled":
        missing_bits.append("reason=OOMKilled")
    if facts.heap is None or facts.limit is None:
        missing_bits.append("同一容器的可解析 heap/limit")
    if relation.status != "greater":
        missing_bits.append("可证明此次被 limit 卡住的 working set")

    if facts.reason == "OOMKilled" and relation.status == "greater":
        cause = (
            f"已观察到 OOMKilled。{facts.heap.raw if facts.heap else ''} 高于 "
            f"{facts.limit.raw if facts.limit else ''} 只能直接证明配置风险，"
            "不能单独作为本次根因；堆外内存、页缓存和瞬时峰值仍需验证。"
        )
        cause_status: Literal["inference", "speculation"] = "inference"
        confidence = 0.7
    elif facts.reason == "OOMKilled":
        cause = (
            "已确认本次终止原因为 OOMKilled。堆外内存、cgroup limit 与节点压力仍待验证，"
            "不能把文档中的 OOM 词语或 heap/limit 字符串比较当作根因。"
        )
        cause_status = "inference"
        confidence = 0.72
    elif facts.exit_code == 137:
        cause = (
            f"已知 exitCode=137 且 reason={facts.reason or '未给出'}；137 不能单独断言 OOMKilled。"
            "需要补充 terminated.reason、cgroup 内存事件和同一容器的 limit。"
        )
        cause_status = "speculation"
        confidence = 0.4
    else:
        cause = (
            "现有材料不足以判断本次是否发生 OOMKilled。缺少："
            + ("、".join(missing_bits) or "同一容器的终止原因、退出码和内存配置")
            + "。"
        )
        cause_status = "speculation"
        confidence = 0.3

    return [
        ClaimDraft(
            category="observation",
            text=observation,
            status="supported" if facts.reason or facts.exit_code is not None else "inference",
            confidence=0.9 if facts.reason == "OOMKilled" else 0.7,
            evidence_ids=observation_ids or document_ids,
        ),
        ClaimDraft(
            category="root_cause",
            text=cause,
            status=cause_status,
            confidence=confidence,
            evidence_ids=observation_ids + document_ids[:1],
        ),
        ClaimDraft(
            category="action",
            text=(
                recovery + "下一步验证容器 working set 是否触及 memory limit，"
                "以及堆外内存/页缓存是否被计入；不要只根据 Xmx 与 limit 的字符串比较下结论。"
            ),
            status="inference" if document_ids else "speculation",
            confidence=0.7,
            evidence_ids=_evidence_ids(memory_doc, inspection_doc),
        ),
        ClaimDraft(
            category="action",
            text=(
                f"完成单项变更后观察：执行 kubectl{scope} describe pod 和 "
                f"kubectl{scope} get pod -w，"
                "核对实际 reason、exitCode 与 restartCount；若指标恶化则回滚该项变更。"
            ),
            status="inference" if document_ids else "speculation",
            confidence=0.68,
            evidence_ids=_evidence_ids(inspection_doc, rollout_doc, memory_doc),
        ),
        ClaimDraft(
            category="risk",
            text=(
                "仅提高 memory limit 可能把问题转移为节点内存压力；仅下调 -Xmx 也可能增加 GC 压力。"
                "在缺少同一容器数值证据时，不要把配置风险写成已证实根因。"
            ),
            status="inference" if document_ids else "speculation",
            confidence=0.6,
            evidence_ids=_evidence_ids(rollout_doc, memory_doc),
        ),
    ]


def _find_evidence(
    items: list[tuple[str, Candidate]], pattern: str
) -> tuple[str, Candidate] | None:
    regex = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    return next((item for item in items if regex.search(item[1].text)), None)


def _find_distinct_evidence(
    items: list[tuple[str, Candidate]],
    pattern: str,
    *used: tuple[str, Candidate] | None,
) -> tuple[str, Candidate] | None:
    """Prefer a matching section from a different canonical document."""

    regex = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    used_sections = {item[1].section_id for item in used if item is not None}
    used_urls = {item[1].citation_url for item in used if item is not None}
    matching = [item for item in items if regex.search(item[1].text)]
    passes = ((matching, True), (matching, False), (items, True), (items, False))
    for candidates, avoid_urls in passes:
        for item in candidates:
            if item[1].section_id in used_sections:
                continue
            if avoid_urls and item[1].citation_url in used_urls:
                continue
            return item
    return None


def _evidence_ids(*items: tuple[str, Candidate] | None) -> list[str]:
    return list(dict.fromkeys(item[0] for item in items if item is not None))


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
