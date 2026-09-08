from __future__ import annotations

from types import SimpleNamespace

import pytest

from cloud_diag.answer.citation_validator import CitationValidator
from cloud_diag.answer.composer import AnswerComposer
from cloud_diag.retrieval.models import Candidate


class _Registry:
    def __init__(self, candidate: Candidate) -> None:
        self.candidate = candidate

    async def get_section(self, section_id: str) -> SimpleNamespace | None:
        if section_id != self.candidate.section_id:
            return None
        return SimpleNamespace(
            content=self.candidate.text,
            content_sha256=self.candidate.content_sha256,
        )


class _Generator:
    async def generate_json(self, _system: str, _user: str) -> dict[str, object]:
        return {
            "claims": [
                {
                    "category": "root_cause",
                    "text": "容器超过 memory limit 后会被终止。",
                    "status": "inference",
                    "major": "true",
                    "confidence": "0.84",
                    "evidence_ids": ["E1"] * 9,
                },
                {
                    "category": "action",
                    "text": "先检查容器 memory limit，再基于实际工作集调整配置。",
                    "status": "inference",
                    "confidence": 0.74,
                    "evidence_ids": ["E1"],
                },
                {"category": "unknown", "text": "This item must be ignored."},
                {
                    "category": "risk",
                    "text": "风险说明。" * 700,
                    "status": "inference",
                    "confidence": 1.2,
                    "evidence_ids": "E1",
                },
            ]
        }


def _candidate(text: str) -> Candidate:
    return Candidate(
        id="hit-regression",
        section_id="sec-regression",
        chunk_id="chunk-regression",
        reference_id="1",
        text=text,
        title="Official Kubernetes troubleshooting evidence",
        file_source="src_regression__sec_regression.md",
        language="en",
        source_url="https://kubernetes.io/docs/tasks/debug/",
        source_anchor="diagnosis",
        source_tier="official",
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256="b" * 64,
        retriever="lightrag_mix",
        query_variant_id="qv-regression",
        rank=1,
        metadata={"license_id": "CC-BY-4.0"},
    )


@pytest.mark.parametrize(
    ("question", "evidence"),
    [
        (
            "Pod OOMKilled 后如何修复？",
            "OOMKilled occurs when a container exceeds its memory limit.",
        ),
        (
            "Pod CrashLoopBackOff，如何区分应用退出和探针失败？",
            "CrashLoopBackOff follows repeated container failures and restart backoff.",
        ),
        (
            "ReadinessProbe 一直失败怎么处理？",
            "A failed readiness probe removes the Pod from matching Service endpoints.",
        ),
        (
            "ImagePullBackOff 怎么定位？",
            "ImagePullBackOff means the kubelet could not pull the container image.",
        ),
        (
            "Pod Pending 且出现 FailedScheduling 怎么处理？",
            "FailedScheduling can report insufficient resources or scheduling constraints.",
        ),
    ],
)
async def test_regression_scenarios_have_complete_cited_operational_shape(
    question: str, evidence: str
) -> None:
    candidate = _candidate(evidence)
    composer = AnswerComposer(
        CitationValidator(_Registry(candidate)),  # type: ignore[arg-type]
        None,
        generation_token_limit=4000,
    )

    answer = await composer.compose("run-regression", question, [candidate])

    categories = [claim.category for claim in answer.claims]
    assert "root_cause" in categories
    assert categories.count("action") >= 2
    assert "risk" in categories
    operational = "\n".join(
        claim.text for claim in answer.claims if claim.category == "action"
    )
    assert "kubectl" in operational
    assert "验证" in operational
    assert "回滚" in operational
    assert answer.citations
    assert all(citation.verified for citation in answer.citations)
    assert all(
        claim.citation_ids
        for claim in answer.claims
        if claim.category in {"root_cause", "action", "risk"}
    )


async def test_model_answer_keeps_valid_claims_when_one_item_needs_repair() -> None:
    candidate = _candidate("A container exceeding its memory limit can be terminated.")
    composer = AnswerComposer(
        CitationValidator(_Registry(candidate)),  # type: ignore[arg-type]
        _Generator(),
        generation_token_limit=4000,
    )

    answer = await composer.compose("run-repair", "为什么容器被终止？", [candidate])

    assert "GENERATION_DEGRADED" not in answer.warnings
    assert "GENERATION_REPAIRED" in answer.warnings
    assert len(answer.claims) == 3
    assert all(claim.citation_ids for claim in answer.claims)
    assert max(len(claim.text) for claim in answer.claims) <= 2000
