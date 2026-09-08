from __future__ import annotations

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.answer.oom import compare_heap_and_limit, parse_jvm_xmx, parse_kubernetes_quantity
from cloud_diag.retrieval.models import Candidate


class _Registry:
    async def get_section(self, _section_id: str) -> None:
        return None


def _incident(text: str, *, title: str = "Pod/app", section_id: str = "inc-1") -> Candidate:
    return Candidate(
        id=f"hit-{section_id}",
        section_id=section_id,
        text=text,
        title=title,
        file_source=f"{section_id}.yaml",
        language="en",
        source_url=f"incident://{section_id}",
        source_anchor="body",
        source_tier="incident",
        product="incident",
        product_version="current-input",
        commit_sha="incident-input",
        content_sha256="a" * 64,
        retriever="incident",
        query_variant_id="incident",
        rank=1,
    )


def _doc(text: str, section_id: str = "doc-1") -> Candidate:
    return Candidate(
        id=f"hit-{section_id}",
        section_id=section_id,
        text=text,
        title="Kubernetes memory",
        file_source=f"{section_id}.md",
        language="en",
        source_url="https://kubernetes.io/docs/memory",
        source_anchor="oom",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="b" * 40,
        content_sha256="c" * 64,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
        metadata={"license_id": "CC-BY-4.0"},
    )


async def _compose(
    candidates: list[Candidate], question: str = "Why was the Pod OOMKilled?"
) -> str:
    composer = AnswerComposer(CitationValidator(_Registry()), None, 4000)
    answer = await composer.compose("run-oom", question, candidates)
    return answer.summary + "\n" + "\n".join(claim.text for claim in answer.claims)


async def test_a01_xmx_below_limit_does_not_claim_heap_exceeds_limit() -> None:
    text = (
        "kind: Deployment\n"
        "metadata:\n  name: api\n  namespace: prod\n"
        "reason: OOMKilled\nexitCode: 137\nrestartCount: 3\n"
        "name: app\n"
        "JAVA_OPTS: -Xmx256m\n"
        "limits:\n  memory: 1Gi\n"
    )
    joined = await _compose([_incident(text)])
    assert "OOMKilled" in joined
    assert "高于" not in joined
    assert "超过" not in joined or "配置风险" in joined
    assert "1Gi" in joined or "待验证" in joined or "堆外" in joined


async def test_a02_numeric_heap_limit_relations() -> None:
    equal = compare_heap_and_limit(parse_jvm_xmx("-Xmx256m"), parse_kubernetes_quantity("256Mi"))
    greater = compare_heap_and_limit(parse_jvm_xmx("-Xmx1g"), parse_kubernetes_quantity("256Mi"))
    mixed = compare_heap_and_limit(parse_jvm_xmx("-Xmx256m"), parse_kubernetes_quantity("1Gi"))
    missing = compare_heap_and_limit(None, parse_kubernetes_quantity("not-a-size"))
    assert equal.status == "equal"
    assert greater.status == "greater"
    assert mixed.status == "less"
    assert missing.status == "unknown"
    joined_equal = await _compose(
        [
            _incident(
                "reason: OOMKilled\n-Xmx256m\nlimits:\n  memory: 256Mi\nname: app\n"
            )
        ]
    )
    assert "高于" not in joined_equal
    joined_greater = await _compose(
        [_incident("reason: OOMKilled\n-Xmx1g\nlimits:\n  memory: 256Mi\nname: app\n")]
    )
    assert "配置风险" in joined_greater
    joined_invalid = await _compose([_incident("reason: OOMKilled\n-Xmx??\nmemory: nope")])
    assert "缺少" in joined_invalid or "不能比较" in joined_invalid


async def test_a03_error_exit_137_is_not_oomkilled_or_crashloop() -> None:
    joined = await _compose(
        [_incident("reason: Error\nexitCode: 137\nrestartCount: 0\nname: app\n")]
    )
    assert "reason=Error" in joined
    assert "exitCode=137" in joined
    assert "已反复重启" not in joined
    assert "不能据此断言反复重启" in joined
    assert "断言 OOMKilled" in joined or "不能单独断言 OOMKilled" in joined


async def test_a04_does_not_join_containers_or_use_doc_oom_or_wrong_kind() -> None:
    app = _incident(
        "name: app\nJAVA_OPTS: -Xmx256m\n",
        title="StatefulSet/db",
        section_id="inc-app",
    )
    sidecar = _incident(
        "name: sidecar\nlimits:\n  memory: 64Mi\n",
        title="StatefulSet/db",
        section_id="inc-sidecar",
    )
    doc = _doc("A node may OOMKilled a Pod when the memory limit is exceeded.")
    joined = await _compose([app, sidecar, doc], question="Pod 内存问题")
    assert "高于" not in joined
    kinded = await _compose(
        [
            _incident(
                "kind: StatefulSet\nmetadata:\n  name: db\n  namespace: ns\n"
                "reason: OOMKilled\nname: app\n-Xmx256m\nlimits:\n  memory: 1Gi\n",
                title="StatefulSet/db",
            )
        ]
    )
    assert "statefulset/" in kinded.casefold()
    assert "deployment/" not in kinded.casefold()
    doc_only = await _compose([doc], question="请解释文档里的 OOMKilled")
    assert "同一容器最近一次终止 reason=OOMKilled" not in doc_only
    assert "已确认本次终止原因为 OOMKilled" not in doc_only
