import type { Core, ElementDefinition } from "cytoscape";
import { useEffect, useRef } from "react";

import type { EvidenceEdge, EvidenceNode } from "../api/types";

interface Props {
  nodes: EvidenceNode[];
  edges: EvidenceEdge[];
}

const colors: Record<EvidenceNode["node_type"], string> = {
  query: "#43d39e",
  plan: "#e6b35a",
  symptom: "#f4a261",
  claim: "#36a3ff",
  evidence: "#8b7cf6",
  source: "#71827a",
  entity: "#d66fe2"
};

export function EvidenceGraph({ nodes, edges }: Props) {
  const element = useRef<HTMLDivElement>(null);
  const instance = useRef<Core | null>(null);

  useEffect(() => {
    if (!nodes.length || !element.current) return;
    let cancelled = false;
    const elements: ElementDefinition[] = [
      ...nodes.map((node) => ({
        data: { id: node.id, label: node.label, nodeType: node.node_type, ...node.data }
      })),
      ...edges.map((edge) => ({
        data: { id: edge.id, source: edge.source, target: edge.target, label: edge.edge_type }
      }))
    ];
    async function mountGraph() {
      const { default: cytoscape } = await import("cytoscape");
      if (cancelled || !element.current) return;
      instance.current?.destroy();
      instance.current = cytoscape({
        container: element.current,
        elements,
        style: [
        {
          selector: "node",
          style: {
            "background-color": (item) => colors[item.data("nodeType") as EvidenceNode["node_type"]],
            label: "data(label)",
            color: "#dce7e2",
            "font-size": 10,
            "text-wrap": "ellipsis",
            "text-max-width": "120px",
            "text-valign": "bottom",
            "text-margin-y": 8,
            width: 28,
            height: 28
          }
        },
        {
          selector: "edge",
          style: {
            width: 1.4,
            "line-color": "#65736d",
            "target-arrow-color": "#65736d",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": 8,
            color: "#a9b5b0"
          }
        }
        ],
        layout: { name: "cose", animate: false, fit: true, padding: 24 }
      });
    }
    void mountGraph();
    return () => {
      cancelled = true;
      instance.current?.destroy();
      instance.current = null;
    };
  }, [nodes, edges]);

  if (!nodes.length) {
    return <p className="empty-state">当前结果没有可展示的证据关系。</p>;
  }

  return <div className="evidence-graph" ref={element} role="img" aria-label="证据关系图" />;
}
