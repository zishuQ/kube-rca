from __future__ import annotations

from types import SimpleNamespace

from cloud_diag.answer.citation_validator import CitationValidator, ClaimDraft
from cloud_diag.answer.evidence_graph import EvidenceGraphBuilder
from cloud_diag.answer.models import DiagnosticAnswer
from cloud_diag.answer.support import locate_quote
from cloud_diag.retrieval.models import Candidate


class _Registry:
    def __init__(self, sections: dict[str, SimpleNamespace]) -> None:
        self.sections = sections

    async def get_section(self, section_id: str) -> SimpleNamespace | None:
        return self.sections.get(section_id)


def _candidate(
    text: str,
    section_id: str = "sec-1",
    *,
    source_tier: str = "official",
    sha: str = "b" * 64,
) -> Candidate:
    return Candidate(
        id=f"hit-{section_id}",
        section_id=section_id,
        text=text,
        title="Kubernetes docs",
        file_source=f"{section_id}.md",
        language="zh-CN",
        source_url="https://kubernetes.io/docs/example",
        source_anchor="a",
        source_tier=source_tier,  # type: ignore[arg-type]
        product="kubernetes",
        product_version="1.31",
        commit_sha="a" * 40,
        content_sha256=sha,
        retriever="bm25",
        query_variant_id="qv",
        rank=1,
        metadata={"license_id": "CC-BY-4.0"},
    )


async def test_a05_missing_quote_is_not_replaced_or_verified() -> None:
    section = SimpleNamespace(
        content="This section explains memory limits and OOMKilled behaviour in detail.",
        content_sha256="b" * 64,
    )
    candidate = _candidate("COMPLETELY_ABSENT_SENTENCE_ABOUT_FIREWALLS")
    validator = CitationValidator(_Registry({candidate.section_id: section}))
    result = await validator.validate(
        "run-a05",
        [
            ClaimDraft(
                category="root_cause",
                text="本次 DNS 故障是防火墙导致",
                status="supported",
                evidence_ids=["E1"],
            )
        ],
        {"E1": candidate},
    )
    assert result.claims[0].status != "supported"
    assert not result.citations or result.citations[0].verified is False
    assert all("防火墙" not in (citation.quote or "") for citation in result.citations)
    assert any("UNVERIFIED_CITATION" in item for item in result.warnings)
    assert "This section explains" not in (result.citations[0].quote if result.citations else "")


async def test_a06_exact_quotes_including_unicode_and_newlines() -> None:
    body = "第一行：内存限制。\nSecond line uses café and 中文。\n" + ("chunk " * 80)
    section = SimpleNamespace(content=body, content_sha256="b" * 64)
    quote = "Second line uses café and 中文。"
    located = locate_quote(quote, body)
    assert located is not None
    recovered, start = located
    assert body[start : start + len(recovered)] == recovered
    assert "café" in recovered
    validator = CitationValidator(_Registry({"sec-1": section}))
    ok = await validator.validate(
        "run-a06",
        [ClaimDraft(category="observation", text=quote, evidence_ids=["E1"])],
        {"E1": _candidate(quote)},
    )
    assert ok.citations[0].verified is True
    assert ok.citations[0].quote_located is True
    missing = await validator.validate(
        "run-a06-missing",
        [ClaimDraft(category="observation", text=quote, evidence_ids=["E1"])],
        {"E1": _candidate(quote, section_id="missing")},
    )
    assert missing.citations == []
    wrong_hash = await validator.validate(
        "run-a06-hash",
        [ClaimDraft(category="observation", text=quote, evidence_ids=["E1"])],
        {"E1": _candidate(quote, sha="d" * 64)},
    )
    assert wrong_hash.citations == [] or wrong_hash.citations[0].verified is False


async def test_a07_unrelated_memory_quote_does_not_support_dns_claim() -> None:
    quote = "If a container exceeds its memory limit, it may be OOMKilled."
    section = SimpleNamespace(content=quote, content_sha256="b" * 64)
    candidate = _candidate(quote)
    validator = CitationValidator(_Registry({candidate.section_id: section}))
    result = await validator.validate(
        "run-a07",
        [
            ClaimDraft(
                category="root_cause",
                text="本次 DNS 故障是防火墙导致",
                status="supported",
                evidence_ids=["E1"],
            )
        ],
        {"E1": candidate},
    )
    claim = result.claims[0]
    assert claim.status != "supported"
    answer = DiagnosticAnswer(summary=claim.text, claims=result.claims, citations=result.citations)
    graph = EvidenceGraphBuilder().build("run-a07", "dns", answer, [candidate])
    assert not any(edge.edge_type == "SUPPORTS" for edge in graph.edges)


async def test_a08_inference_without_docs_is_degraded_observation_can_stay() -> None:
    incident = _candidate(
        "CrashLoopBackOff seen in the incident log", "inc-1", source_tier="incident"
    )
    quote = "CrashLoopBackOff means the container is repeatedly crashing."
    doc = _candidate(quote, "sec-doc")
    section = SimpleNamespace(content=quote, content_sha256="b" * 64)
    validator = CitationValidator(_Registry({doc.section_id: section}))
    result = await validator.validate(
        "run-a08",
        [
            ClaimDraft(
                category="root_cause",
                text="根因是防火墙拦截了 DNS",
                status="inference",
                evidence_ids=["E1"],
            ),
            ClaimDraft(
                category="observation",
                text=quote,
                status="supported",
                evidence_ids=["E2"],
            ),
        ],
        {"E1": incident, "E2": doc},
    )
    by_category = {claim.category: claim for claim in result.claims}
    assert by_category["root_cause"].status == "speculation"
    assert any("DOCUMENT_EVIDENCE_REQUIRED" in item for item in result.warnings)
    assert by_category["observation"].status == "supported"
    assert result.citations
    assert any(item.verified for item in result.citations)
