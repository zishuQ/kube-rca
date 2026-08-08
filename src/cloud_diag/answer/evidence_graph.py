from __future__ import annotations

from typing import Literal

from cloud_diag.answer.models import (
    DiagnosticAnswer,
    EvidenceEdge,
    EvidenceGraph,
    EvidenceNode,
)
from cloud_diag.planner.actions import PlannerTrace, RetrievalAction
from cloud_diag.provenance.hashing import stable_id
from cloud_diag.retrieval.entity_index import EntityIndex
from cloud_diag.retrieval.metadata import extract_kubernetes_entities
from cloud_diag.retrieval.models import Candidate


class EvidenceGraphBuilder:
    def __init__(self, entity_index: EntityIndex | None = None) -> None:
        self.entity_index = entity_index

    def build(
        self,
        run_id: str,
        question: str,
        answer: DiagnosticAnswer,
        candidates: list[Candidate],
        entities: list[dict[str, object]] | None = None,
        planner_trace: PlannerTrace | None = None,
    ) -> EvidenceGraph:
        query_id = f"query_{run_id}"
        nodes = [EvidenceNode(id=query_id, node_type="query", label=question[:160])]
        edges: list[EvidenceEdge] = []
        candidate_by_section = {candidate.section_id: candidate for candidate in candidates}
        source_nodes: set[str] = set()
        evidence_nodes: set[str] = set()
        plan_nodes: list[tuple[str, RetrievalAction]] = []
        entity_node_ids: dict[str, str] = {}

        for index, step in enumerate(planner_trace.steps if planner_trace else [], start=1):
            plan_id = stable_id("plan", run_id, str(index), step.signature, length=28)
            plan_nodes.append((plan_id, step.action))
            nodes.append(
                EvidenceNode(
                    id=plan_id,
                    node_type="plan",
                    label=f"{index}. {step.action.value}",
                    data={
                        "reason_code": step.reason_code,
                        "variant_ids": step.variant_ids,
                    },
                )
            )
            edges.append(
                EvidenceEdge(
                    id=stable_id("edge", query_id, plan_id, "PLANS", length=20),
                    source=query_id,
                    target=plan_id,
                    edge_type="PLANS",
                )
            )
            if len(plan_nodes) > 1:
                previous_id = plan_nodes[-2][0]
                edges.append(
                    EvidenceEdge(
                        id=stable_id("edge", previous_id, plan_id, "FOLLOWS", length=20),
                        source=previous_id,
                        target=plan_id,
                        edge_type="FOLLOWS",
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
                if not citation:
                    continue
                # Node IDs are database-wide primary keys, so scope every node to
                # its diagnosis run even when two runs cite the same section.
                evidence_node_id = stable_id(
                    "evidence", run_id, citation.section_id, length=32
                )
                source_node_id = stable_id(
                    "source",
                    run_id,
                    citation.source_url.split("#", 1)[0],
                    length=32,
                )
                if evidence_node_id not in evidence_nodes:
                    evidence_nodes.add(evidence_node_id)
                    candidate = candidate_by_section.get(citation.section_id)
                    node_type: Literal["symptom", "evidence"] = (
                        "symptom" if citation.evidence_kind == "incident_input" else "evidence"
                    )
                    indexed_graph = (
                        self.entity_index.section_graph([citation.section_id])
                        if self.entity_index is not None
                        else {"entities": [], "relationships": []}
                    )
                    candidate_entities: list[dict[str, object]] = indexed_graph["entities"]
                    if not candidate_entities:
                        candidate_entities = [
                            dict(item)
                            for item in extract_kubernetes_entities(
                                candidate.text if candidate else citation.quote,
                                citation.title,
                            )
                        ]
                    for rule_entity in candidate_entities:
                        entity_key = str(
                            rule_entity.get("entity_id")
                            or f"{citation.section_id}:{rule_entity.get('entity_name')}"
                        )
                        entity_id = entity_node_ids.setdefault(
                            entity_key,
                            stable_id("entity", run_id, entity_key, length=24),
                        )
                        if entity_id not in {node.id for node in nodes}:
                            nodes.append(
                                EvidenceNode(
                                    id=entity_id,
                                    node_type="entity",
                                    label=str(rule_entity.get("entity_name") or ""),
                                    data={
                                        "entity_type": rule_entity.get("entity_type"),
                                        "source": rule_entity.get("source")
                                        or rule_entity.get("extractor"),
                                        "confidence": rule_entity.get("confidence"),
                                    },
                                )
                            )
                        edges.append(
                            EvidenceEdge(
                                id=stable_id(
                                    "edge", evidence_node_id, entity_id, "ABOUT", length=20
                                ),
                                source=evidence_node_id,
                                target=entity_id,
                                edge_type="ABOUT",
                            )
                        )
                    for relation in indexed_graph["relationships"]:
                        source_key = str(relation.get("source_entity_id") or "")
                        target_key = str(relation.get("target_entity_id") or "")
                        source_id = entity_node_ids.get(source_key)
                        target_id = entity_node_ids.get(target_key)
                        if not source_id or not target_id:
                            continue
                        relation_type = str(relation.get("relation_type") or "ABOUT")
                        allowed_relation_types = {
                            "RESOURCE_IS_KIND",
                            "RESOURCE_IN_NAMESPACE",
                            "RESOURCE_HAS_CONFIGURATION",
                            "ERROR_AFFECTS_RESOURCE",
                            "COMMAND_OPERATES_ON_KIND",
                        }
                        if relation_type not in allowed_relation_types:
                            continue
                        edges.append(
                            EvidenceEdge(
                                id=stable_id(
                                    "edge",
                                    source_id,
                                    target_id,
                                    relation_type,
                                    length=20,
                                ),
                                source=source_id,
                                target=target_id,
                                edge_type=relation_type,  # type: ignore[arg-type]
                                data={
                                    "extractor": relation.get("extractor"),
                                    "confidence": relation.get("confidence"),
                                    "evidence_text": relation.get("evidence_text", ""),
                                },
                            )
                        )
                    nodes.append(
                        EvidenceNode(
                            id=evidence_node_id,
                            node_type=node_type,
                            label=citation.title,
                            data={
                                "quote": citation.quote,
                                "language": citation.language,
                                "retriever": candidate.retriever if candidate else None,
                            },
                        )
                    )
                if source_node_id not in source_nodes:
                    source_nodes.add(source_node_id)
                    nodes.append(
                        EvidenceNode(
                            id=source_node_id,
                            node_type="source",
                            label=citation.source_url,
                            data={
                                "url": citation.source_url,
                                "version": citation.product_version,
                                "commit_sha": citation.commit_sha,
                            },
                        )
                    )
                edge_type = (
                    "OBSERVED_IN" if citation.evidence_kind == "incident_input" else "SUPPORTS"
                )
                edges.append(
                    EvidenceEdge(
                        id=stable_id("edge", evidence_node_id, claim.id, edge_type, length=20),
                        source=evidence_node_id,
                        target=claim.id,
                        edge_type=edge_type,  # type: ignore[arg-type]
                    )
                )
                edges.append(
                    EvidenceEdge(
                        id=stable_id(
                            "edge", evidence_node_id, source_node_id, "DERIVED_FROM", length=20
                        ),
                        source=evidence_node_id,
                        target=source_node_id,
                        edge_type="DERIVED_FROM",
                    )
                )

        action_retrievers = {
            RetrievalAction.SEARCH_BM25: "bm25",
            RetrievalAction.SEARCH_LIGHTRAG_MIX: "lightrag_mix",
            RetrievalAction.SEARCH_LIGHTRAG_NAIVE: "lightrag_naive",
            RetrievalAction.SEARCH_LIGHTRAG_LOCAL: "lightrag_local",
            RetrievalAction.FOLLOW_ALIGNED_SECTION: "alignment",
        }
        for plan_id, action in plan_nodes:
            retriever = action_retrievers.get(action)
            if retriever is None:
                continue
            for citation in answer.citations:
                candidate = candidate_by_section.get(citation.section_id)
                if candidate is None or candidate.retriever != retriever:
                    continue
                evidence_id = stable_id("evidence", run_id, citation.section_id, length=32)
                if evidence_id in evidence_nodes:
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
            aligned_node = stable_id("evidence", run_id, candidate.section_id, length=32)
            original_node = stable_id("evidence", run_id, aligned_from, length=32)
            if aligned_node not in evidence_nodes or original_node not in evidence_nodes:
                continue
            edges.append(
                EvidenceEdge(
                    id=stable_id(
                        "edge", aligned_node, original_node, "ALIGNED_WITH", length=20
                    ),
                    source=aligned_node,
                    target=original_node,
                    edge_type="ALIGNED_WITH",
                    data={"method": "section_alignment"},
                )
            )

        for graph_entity in (entities or [])[:12]:
            name = str(graph_entity.get("entity_name") or "").strip()
            if not name:
                continue
            entity_id = stable_id("entity", run_id, name, length=20)
            nodes.append(
                EvidenceNode(
                    id=entity_id,
                    node_type="entity",
                    label=name,
                    data={"entity_type": graph_entity.get("entity_type")},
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
        unique_nodes = list({node.id: node for node in nodes}.values())
        unique_edges = list({edge.id: edge for edge in edges}.values())
        return EvidenceGraph(nodes=unique_nodes, edges=unique_edges)
