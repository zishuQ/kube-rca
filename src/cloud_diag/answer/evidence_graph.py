from __future__ import annotations

from typing import Literal, cast

from cloud_diag.answer.models import DiagnosticAnswer, EvidenceEdge, EvidenceGraph, EvidenceNode
from cloud_diag.planner.actions import PlannerTrace, RetrievalAction
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.retrieval.models import Candidate, RetrievalEvent

KGRelationType = Literal[
    "RESOURCE_IS_KIND",
    "RESOURCE_IN_NAMESPACE",
    "HAS_CONFIGURATION",
    "EMITS_SIGNAL",
    "AFFECTS",
    "REQUIRES",
    "RESOLVED_BY",
]

_KG_RELATION_TYPES: frozenset[KGRelationType] = frozenset({
    "RESOURCE_IS_KIND",
    "RESOURCE_IN_NAMESPACE",
    "HAS_CONFIGURATION",
    "EMITS_SIGNAL",
    "AFFECTS",
    "REQUIRES",
    "RESOLVED_BY",
})


class EvidenceGraphBuilder:
    """Build an answer graph from citations and native LightRAG graph results.

    The graph deliberately does not run a second extractor or query an
    application-side knowledge graph. Every KG node/edge retains the native
    chunk and file provenance returned by LightRAG.
    """

    def build(
        self,
        run_id: str,
        question: str,
        answer: DiagnosticAnswer,
        candidates: list[Candidate],
        entities: list[dict[str, object]] | None = None,
        relationships: list[dict[str, object]] | None = None,
        planner_trace: PlannerTrace | None = None,
        retrieval_trace: list[RetrievalEvent] | None = None,
    ) -> EvidenceGraph:
        query_id = f"query_{run_id}"
        nodes = [EvidenceNode(id=query_id, node_type="query", label=question[:160])]
        edges: list[EvidenceEdge] = []
        candidate_by_section = {candidate.section_id: candidate for candidate in candidates}
        evidence_by_file = {
            candidate.file_source: stable_id("evidence", run_id, candidate.section_id, length=32)
            for candidate in candidates
        }
        evidence_nodes: set[str] = set()
        source_nodes: set[str] = set()
        entity_nodes: dict[str, str] = {}
        retrieval_nodes: list[tuple[str, RetrievalEvent]] = []

        # The process view is a record of calls that actually completed. Do not
        # render the planner's allowable actions as if they were executed.
        for event in retrieval_trace or []:
            if event.status != "ok" or event.action not in _RETRIEVAL_ACTIONS:
                continue
            plan_id = stable_id(
                "retrieval", run_id, event.action, event.variant_id, event.query, length=28
            )
            retrieval_nodes.append((plan_id, event))
            nodes.append(
                EvidenceNode(
                    id=plan_id,
                    node_type="plan",
                    label=_retrieval_label(event),
                    data={
                        "action": event.action,
                        "query": event.query,
                        "variant_id": event.variant_id,
                        "result_count": event.result_count,
                        "elapsed_ms": event.elapsed_ms,
                        "reason_code": event.reason_code,
                    },
                )
            )
            edges.append(
                EvidenceEdge(
                    id=stable_id("edge", query_id, plan_id, "EXECUTED", length=20),
                    source=query_id,
                    target=plan_id,
                    edge_type="PLANS",
                )
            )

        for claim in answer.claims:
            nodes.append(
                EvidenceNode(
                    id=claim.id,
                    node_type="claim",
                    label=claim.text[:180],
                    data={
                        "status": claim.status,
                        "category": claim.category,
                        "confidence": claim.confidence,
                    },
                )
            )
            edges.append(
                EvidenceEdge(
                    id=stable_id("edge", query_id, claim.id, "ABOUT", length=20),
                    source=query_id,
                    target=claim.id,
                    edge_type="ABOUT",
                )
            )
            for citation_id in claim.citation_ids:
                citation = next((item for item in answer.citations if item.id == citation_id), None)
                if citation is None:
                    continue
                evidence_id = stable_id("evidence", run_id, citation.section_id, length=32)
                source_id = stable_id(
                    "source", run_id, citation.source_url.split("#", 1)[0], length=32
                )
                candidate = candidate_by_section.get(citation.section_id)
                if evidence_id not in evidence_nodes:
                    evidence_nodes.add(evidence_id)
                    nodes.append(
                        EvidenceNode(
                            id=evidence_id,
                            node_type=(
                                "symptom"
                                if citation.evidence_kind == "incident_input"
                                else "evidence"
                            ),
                            label=citation.title,
                            data={
                                "quote": citation.quote,
                                "language": citation.language,
                                "retriever": candidate.retriever if candidate else None,
                                "query_variant_id": (
                                    candidate.query_variant_id if candidate else None
                                ),
                                "chunk_id": candidate.chunk_id if candidate else None,
                                "file_source": candidate.file_source if candidate else None,
                            },
                        )
                    )
                if source_id not in source_nodes:
                    source_nodes.add(source_id)
                    nodes.append(
                        EvidenceNode(
                            id=source_id,
                            node_type="source",
                            label=citation.source_url,
                            data={
                                "url": citation.source_url,
                                "version": citation.product_version,
                                "commit_sha": citation.commit_sha,
                            },
                        )
                    )
                support_edges: list[EvidenceEdge] = [
                    EvidenceEdge(
                        id=stable_id("edge", evidence_id, source_id, "DERIVED_FROM", length=20),
                        source=evidence_id,
                        target=source_id,
                        edge_type="DERIVED_FROM",
                    )
                ]
                if citation.evidence_kind == "incident_input":
                    support_edges.append(
                        EvidenceEdge(
                            id=stable_id("edge", evidence_id, claim.id, "OBSERVED_IN", length=20),
                            source=evidence_id,
                            target=claim.id,
                            edge_type="OBSERVED_IN",
                        )
                    )
                elif (
                    claim.status == "supported"
                    and citation.verified
                    and citation.support_status == "supported"
                ):
                    support_edges.append(
                        EvidenceEdge(
                            id=stable_id("edge", evidence_id, claim.id, "SUPPORTS", length=20),
                            source=evidence_id,
                            target=claim.id,
                            edge_type="SUPPORTS",
                        )
                    )
                elif citation.support_status == "unsupported":
                    support_edges.append(
                        EvidenceEdge(
                            id=stable_id("edge", evidence_id, claim.id, "CONTRADICTS", length=20),
                            source=evidence_id,
                            target=claim.id,
                            edge_type="CONTRADICTS",
                        )
                    )
                edges.extend(support_edges)

        for entity in entities or []:
            name = str(entity.get("entity_name") or entity.get("name") or "").strip()
            if not name:
                continue
            entity_type = str(entity.get("entity_type") or "concept")
            native_key = str(entity.get("entity_id") or f"{entity_type}:{name.casefold()}")
            entity_id = entity_nodes.setdefault(
                native_key, stable_id("entity", run_id, native_key, length=24)
            )
            nodes.append(
                EvidenceNode(
                    id=entity_id,
                    node_type="entity",
                    label=name,
                    data={
                        "entity_type": entity_type,
                        "description": entity.get("description"),
                        "chunk_ids": _provenance_values(entity, "source_id", "chunk_id"),
                        "file_sources": _provenance_values(entity, "file_path", "file_source"),
                    },
                )
            )
            edges.append(
                EvidenceEdge(
                    id=stable_id("edge", query_id, entity_id, "ABOUT", length=20),
                    source=query_id,
                    target=entity_id,
                    edge_type="ABOUT",
                )
            )
            for file_source in _provenance_values(entity, "file_path", "file_source"):
                native_evidence_id = evidence_by_file.get(file_source)
                if native_evidence_id is not None and native_evidence_id in evidence_nodes:
                    edges.append(
                        EvidenceEdge(
                            id=stable_id("edge", native_evidence_id, entity_id, "ABOUT", length=20),
                            source=native_evidence_id,
                            target=entity_id,
                            edge_type="ABOUT",
                        )
                    )

        for relation in relationships or []:
            relation_types = _native_relation_types(relation)
            if not relation_types:
                continue
            source_name = str(relation.get("src_id") or relation.get("source") or "").strip()
            target_name = str(relation.get("tgt_id") or relation.get("target") or "").strip()
            if not source_name or not target_name:
                continue
            source_entity_id = _find_entity_id(entity_nodes, run_id, source_name)
            target_entity_id = _find_entity_id(entity_nodes, run_id, target_name)
            if source_entity_id is None or target_entity_id is None:
                continue
            for relation_type in relation_types:
                edges.append(
                    EvidenceEdge(
                        id=stable_id(
                            "edge", source_entity_id, target_entity_id, relation_type, length=20
                        ),
                        source=source_entity_id,
                        target=target_entity_id,
                        edge_type=relation_type,
                        data={
                            "description": relation.get("description"),
                            "weight": relation.get("weight"),
                            "chunk_ids": _provenance_values(
                                relation, "source_id", "chunk_id"
                            ),
                            "file_sources": _provenance_values(
                                relation, "file_path", "file_source"
                            ),
                        },
                    )
                )

        for plan_id, event in retrieval_nodes:
            retriever = _RETRIEVERS_BY_ACTION.get(event.action)
            if retriever is None:
                continue
            for citation in answer.citations:
                candidate = candidate_by_section.get(citation.section_id)
                evidence_id = stable_id("evidence", run_id, citation.section_id, length=32)
                if (
                    candidate is not None
                    and candidate.retriever == retriever
                    and candidate.query_variant_id == event.variant_id
                    and evidence_id in evidence_nodes
                ):
                    edges.append(
                        EvidenceEdge(
                            id=stable_id("edge", plan_id, evidence_id, "RETURNS", length=20),
                            source=plan_id,
                            target=evidence_id,
                            edge_type="RETURNS",
                        )
                    )

        for candidate in candidates:
            aligned_from = candidate.metadata.get("aligned_from")
            if not isinstance(aligned_from, str):
                continue
            current = stable_id("evidence", run_id, candidate.section_id, length=32)
            original = stable_id("evidence", run_id, aligned_from, length=32)
            if current in evidence_nodes and original in evidence_nodes:
                edges.append(
                    EvidenceEdge(
                        id=stable_id("edge", current, original, "ALIGNED_WITH", length=20),
                        source=current,
                        target=original,
                        edge_type="ALIGNED_WITH",
                        data={"method": "section_alignment"},
                    )
                )

        return EvidenceGraph(
            nodes=list({node.id: node for node in nodes}.values()),
            edges=list({edge.id: edge for edge in edges}.values()),
        )


_RETRIEVERS_BY_ACTION = {
    RetrievalAction.SEARCH_BM25.value: "bm25",
    RetrievalAction.SEARCH_LIGHTRAG_MIX.value: "lightrag_mix",
    RetrievalAction.SEARCH_LIGHTRAG_LOCAL.value: "lightrag_local",
    RetrievalAction.SEARCH_LIGHTRAG_GLOBAL.value: "lightrag_global",
    RetrievalAction.SEARCH_LIGHTRAG_HYBRID.value: "lightrag_hybrid",
    RetrievalAction.SEARCH_LIGHTRAG_NAIVE.value: "lightrag_naive",
    RetrievalAction.SEARCH_LIGHTRAG_HYDE.value: "lightrag_hyde",
    RetrievalAction.FOLLOW_ALIGNED_SECTION.value: "alignment",
}
_RETRIEVAL_ACTIONS = frozenset(_RETRIEVERS_BY_ACTION)


def _plan_label(action: str) -> str:
    return {
        RetrievalAction.SEARCH_BM25.value: "关键词资料检索",
        RetrievalAction.SEARCH_LIGHTRAG_MIX.value: "语义与关系资料检索",
        RetrievalAction.SEARCH_LIGHTRAG_LOCAL.value: "故障实体关联检索",
        RetrievalAction.SEARCH_LIGHTRAG_GLOBAL.value: "影响范围与处置检索",
        RetrievalAction.SEARCH_LIGHTRAG_HYBRID.value: "局部与全局关系检索",
        RetrievalAction.SEARCH_LIGHTRAG_NAIVE.value: "语义相似资料检索",
        RetrievalAction.SEARCH_LIGHTRAG_HYDE.value: "缺口语义扩展检索",
        RetrievalAction.FOLLOW_ALIGNED_SECTION.value: "多语言资料补充",
    }.get(action, "补充诊断证据")


def _retrieval_label(event: RetrievalEvent) -> str:
    query = " ".join(event.query.split())
    if query:
        return f"{_plan_label(event.action)}：{query[:42]}（命中 {event.result_count}）"
    return f"{_plan_label(event.action)}（命中 {event.result_count}）"


def _provenance_values(payload: dict[str, object], *keys: str) -> list[str]:
    values: list[str] = []
    for key in keys:
        raw = payload.get(key)
        if isinstance(raw, str):
            values.extend(
                part
                for part in raw.split("<SEP>")
                if part and not _is_provenance_placeholder(part)
            )
        elif isinstance(raw, list):
            values.extend(
                str(item)
                for item in raw
                if item and not _is_provenance_placeholder(str(item))
            )
    return list(dict.fromkeys(values))


def _native_relation_types(payload: dict[str, object]) -> list[KGRelationType]:
    raw = str(payload.get("relation_type") or payload.get("keywords") or "")
    values = {
        part.strip().upper()
        for group in raw.split("<SEP>")
        for part in group.split(",")
        if part.strip().upper() in _KG_RELATION_TYPES
    }
    return [cast(KGRelationType, value) for value in sorted(values)]


def _is_provenance_placeholder(value: str) -> bool:
    return value.startswith("...") and value.endswith(("(KEEP Old)", "(FIFO)"))


def _find_entity_id(entity_nodes: dict[str, str], run_id: str, name: str) -> str | None:
    suffix = f":{name.casefold()}"
    for key, entity_id in entity_nodes.items():
        if key.casefold() == name.casefold() or key.casefold().endswith(suffix):
            return entity_id
    return None
