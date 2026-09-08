import type { Core, EdgeSingular, ElementDefinition, NodeSingular } from "cytoscape";
import { Focus, Network, Route, Search, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import type { EvidenceEdge, EvidenceNode, RetrievalEvent } from "../api/types";

interface Props {
  nodes: EvidenceNode[];
  edges: EvidenceEdge[];
  retrievalTrace?: RetrievalEvent[];
}

type GraphView = "conclusion" | "retrieval" | "entities";

interface RenderedNodeLabel {
  id: string;
  label: string;
  left: number;
  top: number;
  width: number;
  height: number;
}

interface RenderedEdgeLabel {
  id: string;
  label: string;
  left: number;
  top: number;
}

const colors: Record<EvidenceNode["node_type"], string> = {
  query: "#2fbf8f",
  plan: "#d59b3d",
  symptom: "#e87d50",
  claim: "#278dde",
  evidence: "#7767d8",
  source: "#60736a",
  entity: "#c05bc9"
};

const views = [
  { id: "conclusion", label: "答案摘要图", icon: Search },
  { id: "retrieval", label: "检索过程", icon: Route },
  { id: "entities", label: "实体关系", icon: Network }
] as const;

const entityEdges = new Set([
  "RESOURCE_IS_KIND",
  "RESOURCE_IN_NAMESPACE",
  "HAS_CONFIGURATION",
  "EMITS_SIGNAL",
  "AFFECTS",
  "REQUIRES",
  "RESOLVED_BY"
]);

function defaultGraphView(edges: EvidenceEdge[]): GraphView {
  return edges.some((edge) => entityEdges.has(edge.edge_type)) ? "entities" : "conclusion";
}

export function EvidenceGraph({ nodes, edges, retrievalTrace = [] }: Props) {
  const element = useRef<HTMLDivElement>(null);
  const instance = useRef<Core | null>(null);
  const [view, setView] = useState<GraphView>(() => defaultGraphView(edges));
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [nodeLabels, setNodeLabels] = useState<RenderedNodeLabel[]>([]);
  const [edgeLabels, setEdgeLabels] = useState<RenderedEdgeLabel[]>([]);

  const graphData = useMemo(
    () => withActualRetrievalEvents(nodes, edges, retrievalTrace),
    [nodes, edges, retrievalTrace]
  );
  const graph = useMemo(
    () => filterGraph(graphData.nodes, graphData.edges, view),
    [graphData, view]
  );
  const selectedNode = graph.nodes.find((node) => node.id === selectedId) ?? null;

  useEffect(() => {
    setSelectedId(null);
  }, [view]);

  useEffect(() => {
    setView(defaultGraphView(graphData.edges));
  }, [graphData.edges]);

  useEffect(() => {
    if (!graph.nodes.length || !element.current) return;
    let cancelled = false;
    let overlayFrame: number | null = null;
    const compact = element.current.clientWidth < 540;
    const positions = layeredPositions(graph.nodes, graph.edges, view, compact);
    const elements: ElementDefinition[] = [
      ...graph.nodes.map((node) => ({
        data: {
          id: node.id,
          label: graphLabel(node),
          fullLabel: node.label,
          nodeType: node.node_type,
          ...node.data
        },
        position: positions.get(node.id)
      })),
      ...graph.edges.map((edge) => ({
        data: {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          label: edge.edge_type
        }
      }))
    ];

    async function mountGraph() {
      const { default: cytoscape } = await import("cytoscape");
      if (cancelled || !element.current) return;
      instance.current?.destroy();
      // Positions are intentionally deterministic: relationship meaning is
      // easier to scan in grouped columns than in a force-directed cluster.
      const layout = { name: "preset", fit: true, padding: compact ? 24 : 36 };
      const next = cytoscape({
        container: element.current,
        elements,
        minZoom: 0.35,
        maxZoom: 2.5,
        wheelSensitivity: 0.18,
        style: [
          {
            selector: "node",
            style: {
              "background-color": (item) => colors[item.data("nodeType") as EvidenceNode["node_type"]],
              "border-color": "#dce7e2",
              "border-opacity": 0.16,
              "border-width": 1,
              label: "",
              color: "#e8f0ed",
              "font-size": 11,
              "font-weight": 600,
              "text-wrap": "wrap",
              "text-max-width": "184px",
              "text-valign": "center",
              "text-halign": "center",
              width: (item: NodeSingular) => ["claim", "plan"].includes(item.data("nodeType")) ? 210 : compact ? 150 : 174,
              height: (item: NodeSingular) => ["claim", "plan"].includes(item.data("nodeType")) ? 72 : 58,
              shape: "roundrectangle"
            }
          },
          {
            selector: "node:selected",
            style: {
              "border-color": "#ffffff",
              "border-opacity": 0.8,
              "border-width": 2
            }
          },
          {
            selector: "edge",
            style: {
              width: 1.5,
              "line-color": "#61716a",
              "target-arrow-color": "#61716a",
              "target-arrow-shape": "triangle",
              "arrow-scale": 0.8,
              "curve-style": "bezier",
              label: "",
              "font-size": 9,
              color: "#95a39d",
              "text-background-color": "#101714",
              "text-background-opacity": 0.82,
              "text-background-padding": "2px"
            }
          }
        ],
        layout
      });
      next.on("tap", "node", (event) => setSelectedId(event.target.id()));
      next.on("tap", (event) => {
        if (event.target === next) setSelectedId(null);
      });
      const syncOverlays = () => {
        overlayFrame = null;
        if (cancelled) return;
        setNodeLabels(next.nodes().map((node) => {
          const position = node.renderedPosition();
          const box = node.renderedBoundingBox({ includeLabels: false, includeOverlays: false });
          return {
            id: node.id(),
            label: String(node.data("label")),
            left: position.x,
            top: position.y,
            width: box.w,
            height: box.h
          };
        }));
        setEdgeLabels(view === "entities" ? [] : next.edges().map((edge: EdgeSingular) => {
          const source = edge.source().renderedPosition();
          const target = edge.target().renderedPosition();
          return {
            id: edge.id(),
            label: edgeLabel(String(edge.data("label"))),
            left: (source.x + target.x) / 2,
            top: (source.y + target.y) / 2
          };
        }));
      };
      const scheduleOverlaySync = () => {
        if (overlayFrame !== null) return;
        overlayFrame = window.requestAnimationFrame(syncOverlays);
      };
      next.on("pan zoom resize position", scheduleOverlaySync);
      scheduleOverlaySync();
      instance.current = next;
    }

    void mountGraph();
    return () => {
      cancelled = true;
      if (overlayFrame !== null) window.cancelAnimationFrame(overlayFrame);
      setNodeLabels([]);
      setEdgeLabels([]);
      instance.current?.destroy();
      instance.current = null;
    };
  }, [graph, view]);

  if (!nodes.length) {
    return <p className="empty-state">当前结果没有可展示的证据关系。</p>;
  }

  return (
    <div className="graph-workbench">
      <header className="graph-toolbar">
        <div className="graph-view-switch" role="tablist" aria-label="证据图视图">
          {views.map(({ id, label, icon: Icon }) => (
            <button
              className={view === id ? "active" : ""}
              type="button"
              role="tab"
              aria-selected={view === id}
              key={id}
              onClick={() => setView(id)}
            >
              <Icon size={14} aria-hidden="true" />{label}
            </button>
          ))}
        </div>
        <span className="graph-count">{graph.nodes.length} 节点 · {graph.edges.length} 关系</span>
      </header>

      <div className={`graph-content${selectedNode ? " has-detail" : ""}`}>
        <div className="graph-stage">
          <div className={`evidence-graph evidence-graph--${view}`} ref={element} role="img" aria-label="证据关系图" />
          <div className="graph-label-layer" aria-hidden="true">
            {edgeLabels.map((edge) => (
              <span
                className="graph-edge-label"
                key={edge.id}
                style={{ left: edge.left, top: edge.top }}
              >{edge.label}</span>
            ))}
            {nodeLabels.map((node) => (
              <span
                className={`graph-node-label${selectedId === node.id ? " is-selected" : ""}`}
                key={node.id}
                style={{
                  left: node.left,
                  top: node.top,
                  width: node.width,
                  height: node.height
                }}
              ><span>{node.label}</span></span>
            ))}
          </div>
          <div className="graph-controls" aria-label="图形缩放工具">
            <button type="button" title="放大" onClick={() => instance.current?.zoom(instance.current.zoom() * 1.2)}><ZoomIn size={16} /></button>
            <button type="button" title="缩小" onClick={() => instance.current?.zoom(instance.current.zoom() / 1.2)}><ZoomOut size={16} /></button>
            <button type="button" title="适配画布" onClick={() => instance.current?.fit(undefined, 36)}><Focus size={16} /></button>
          </div>
          {view === "entities" && graph.edges.length > 0 && (
            <div className="entity-relation-list" aria-label="实体关系明细">
              <div className="entity-relation-list__heading">关系明细 <span>点击节点可查看资料</span></div>
              {graph.edges.slice(0, 14).map((edge) => {
                const source = graph.nodes.find((node) => node.id === edge.source);
                const target = graph.nodes.find((node) => node.id === edge.target);
                if (!source || !target) return null;
                return (
                  <button type="button" className="entity-relation" key={edge.id} onClick={() => setSelectedId(target.id)}>
                    <strong>{source.label}</strong><span>{edgeLabel(edge.edge_type)}</span><strong>{target.label}</strong>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {selectedNode && (
          <aside className="graph-detail" aria-live="polite">
            <span>{nodeTypeLabel(selectedNode.node_type)}</span>
            <h3>{selectedNode.label}</h3>
            {typeof selectedNode.data.quote === "string" && <p>{selectedNode.data.quote}</p>}
            {typeof selectedNode.data.url === "string" && (
              <a href={selectedNode.data.url} target="_blank" rel="noreferrer">打开来源</a>
            )}
            <dl>
              {Object.entries(selectedNode.data).filter(([key, value]) => (
                !["quote", "url"].includes(key) && ["string", "number", "boolean"].includes(typeof value)
              )).slice(0, 6).map(([key, value]) => (
                <div key={key}><dt>{key}</dt><dd>{String(value)}</dd></div>
              ))}
            </dl>
          </aside>
        )}
      </div>
    </div>
  );
}

function filterGraph(nodes: EvidenceNode[], edges: EvidenceEdge[], view: GraphView) {
  if (view === "conclusion") return conclusionGraph(nodes, edges);
  if (view === "retrieval") return retrievalGraph(nodes, edges);
  return entityGraph(nodes, edges);
}

const retrieverByAction: Record<string, string> = {
  SEARCH_BM25: "bm25",
  SEARCH_LIGHTRAG_MIX: "lightrag_mix",
  SEARCH_LIGHTRAG_LOCAL: "lightrag_local",
  SEARCH_LIGHTRAG_GLOBAL: "lightrag_global",
  SEARCH_LIGHTRAG_HYBRID: "lightrag_hybrid",
  SEARCH_LIGHTRAG_NAIVE: "lightrag_naive",
  SEARCH_LIGHTRAG_HYDE: "lightrag_hyde",
  FOLLOW_ALIGNED_SECTION: "alignment"
};

const retrievalLabels: Record<string, string> = {
  SEARCH_BM25: "关键词资料检索",
  SEARCH_LIGHTRAG_MIX: "语义与关系资料检索",
  SEARCH_LIGHTRAG_LOCAL: "故障实体关联检索",
  SEARCH_LIGHTRAG_GLOBAL: "影响范围与处置检索",
  SEARCH_LIGHTRAG_HYBRID: "局部与全局关系检索",
  SEARCH_LIGHTRAG_NAIVE: "语义相似资料检索",
  SEARCH_LIGHTRAG_HYDE: "缺口语义扩展检索",
  FOLLOW_ALIGNED_SECTION: "多语言资料补充"
};

function withActualRetrievalEvents(
  nodes: EvidenceNode[], edges: EvidenceEdge[], trace: RetrievalEvent[]
) {
  const query = nodes.find((node) => node.node_type === "query");
  const retainedNodes = nodes.filter((node) => node.node_type !== "plan");
  const retainedEdges = edges.filter((edge) => !["PLANS", "FOLLOWS", "RETURNS"].includes(edge.edge_type));
  if (!query || trace.length === 0) return { nodes: retainedNodes, edges: retainedEdges };

  const evidenceNodes = retainedNodes.filter((node) => ["evidence", "symptom"].includes(node.node_type));
  const generatedNodes: EvidenceNode[] = [];
  const generatedEdges: EvidenceEdge[] = [];
  trace.forEach((event, index) => {
    const retriever = retrieverByAction[event.action];
    if (!retriever || event.status !== "ok") return;
    const id = `actual-retrieval-${index}`;
    generatedNodes.push({
      id,
      node_type: "plan",
      label: retrievalNodeLabel(event),
      data: {
        action: event.action,
        query: event.query,
        variant_id: event.variant_id,
        result_count: event.result_count,
        elapsed_ms: event.elapsed_ms,
        reason_code: event.reason_code
      }
    });
    generatedEdges.push({ id: `${id}-executed`, source: query.id, target: id, edge_type: "PLANS", data: {} });
    evidenceNodes
      .filter((node) => (
        node.data.retriever === retriever
        && (!node.data.query_variant_id || node.data.query_variant_id === event.variant_id)
      ))
      .forEach((node) => generatedEdges.push({
        id: `${id}-returned-${node.id}`, source: id, target: node.id, edge_type: "RETURNS", data: {}
      }));
  });
  return { nodes: [...retainedNodes, ...generatedNodes], edges: [...retainedEdges, ...generatedEdges] };
}

function retrievalNodeLabel(event: RetrievalEvent): string {
  const query = event.query.replace(/\s+/g, " ").trim();
  if (!query) return `${retrievalLabels[event.action]}（命中 ${event.result_count}）`;
  return `${retrievalLabels[event.action]}：${query.slice(0, 42)}（命中 ${event.result_count}）`;
}

function conclusionGraph(nodes: EvidenceNode[], edges: EvidenceEdge[]) {
  const query = nodes.find((node) => node.node_type === "query");
  const claims = nodes.filter((node) => node.node_type === "claim");
  const rootCause = claims.find((node) => node.data.category === "root_cause");
  if (!rootCause) return connectedSubgraph(nodes, edges, new Set(["ABOUT", "SUPPORTS", "OBSERVED_IN"]));

  const outcomes = claims.filter((node) => ["action", "risk"].includes(String(node.data.category)));
  const evidenceIds = new Set(
    edges
      .filter((edge) => (
        edge.target === rootCause.id && ["SUPPORTS", "OBSERVED_IN"].includes(edge.edge_type)
      ))
      .map((edge) => edge.source)
  );
  const evidence = nodes.filter((node) => evidenceIds.has(node.id));
  const visibleNodes = [query, ...evidence, rootCause, ...outcomes].filter(
    (node): node is EvidenceNode => Boolean(node)
  );
  const visibleIds = new Set(visibleNodes.map((node) => node.id));
  const supportEdges = edges.filter((edge) => (
    edge.target === rootCause.id && evidenceIds.has(edge.source)
  ));
  const queryEdge = query
    ? edges.find((edge) => edge.source === query.id && edge.target === rootCause.id)
    : undefined;
  const outcomeEdges = outcomes.map((node) => presentationEdge(rootCause.id, node.id, "LEADS_TO"));
  return {
    nodes: visibleNodes,
    edges: [...(queryEdge ? [queryEdge] : []), ...supportEdges, ...outcomeEdges].filter(
      (edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target)
    )
  };
}

function retrievalGraph(nodes: EvidenceNode[], edges: EvidenceEdge[]) {
  const query = nodes.find((node) => node.node_type === "query");
  const plans = nodes
    .filter((node) => node.node_type === "plan");
  const returnedIds = new Set(
    edges.filter((edge) => edge.edge_type === "RETURNS").map((edge) => edge.target)
  );
  const returned = nodes.filter((node) => returnedIds.has(node.id));
  const visibleNodes = [query, ...plans, ...returned].filter(
    (node): node is EvidenceNode => Boolean(node)
  );
  const ids = new Set(visibleNodes.map((node) => node.id));
  // These edges originate in the backend's completed retrieval events. The
  // UI never turns independent calls into a fictional sequential workflow.
  const actualEdges = edges.filter((edge) => (
    ["PLANS", "RETURNS"].includes(edge.edge_type)
    && ids.has(edge.source)
    && ids.has(edge.target)
  ));
  return { nodes: visibleNodes, edges: actualEdges };
}

function entityGraph(nodes: EvidenceNode[], edges: EvidenceEdge[]) {
  const nativeEdges = edges.filter((edge) => entityEdges.has(edge.edge_type));
  if (!nativeEdges.length) return { nodes: [], edges: [] };
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const degree = new Map<string, number>();
  nativeEdges.forEach((edge) => {
    degree.set(edge.source, (degree.get(edge.source) ?? 0) + 1);
    degree.set(edge.target, (degree.get(edge.target) ?? 0) + 1);
  });
  const ids = new Set(
    nodes.filter((node) => node.node_type === "entity")
      .sort((left, right) => (degree.get(right.id) ?? 0) - (degree.get(left.id) ?? 0))
      .slice(0, 14).map((node) => node.id)
  );
  const selectedEdges = nativeEdges.filter((edge) => ids.has(edge.source) && ids.has(edge.target));
  const provenanceEdges = edges.filter((edge) => (
    edge.edge_type === "ABOUT"
    && ids.has(edge.target)
    && ["evidence", "symptom"].includes(nodeById.get(edge.source)?.node_type ?? "")
  ));
  provenanceEdges.forEach((edge) => ids.add(edge.source));
  return {
    nodes: nodes.filter((node) => ids.has(node.id)),
    edges: [...selectedEdges, ...provenanceEdges]
  };
}

function connectedSubgraph(nodes: EvidenceNode[], edges: EvidenceEdge[], edgeTypes: Set<string>) {
  const nodeTypes = new Set(["query", "claim", "symptom", "evidence"]);
  const visibleNodes = nodes.filter((node) => nodeTypes.has(node.node_type));
  const ids = new Set(visibleNodes.map((node) => node.id));
  const visibleEdges = edges.filter((edge) => (
    edgeTypes.has(edge.edge_type) && ids.has(edge.source) && ids.has(edge.target)
  ));
  const connected = new Set(visibleEdges.flatMap((edge) => [edge.source, edge.target]));
  return {
    nodes: visibleNodes.filter((node) => node.node_type === "query" || connected.has(node.id)),
    edges: visibleEdges
  };
}

function presentationEdge(source: string, target: string, edgeType: string): EvidenceEdge {
  return {
    id: `presentation-${edgeType}-${source}-${target}`,
    source,
    target,
    edge_type: edgeType,
    data: { presentation: true }
  };
}

function layeredPositions(
  nodes: EvidenceNode[],
  edges: EvidenceEdge[],
  view: GraphView,
  compact: boolean
): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  if (view === "entities") {
    positionEntityGroups(nodes, edges, positions, compact);
    return positions;
  }
  if (view === "retrieval") {
    positionRetrieval(nodes, positions, compact);
    return positions;
  }
  positionConclusion(nodes, positions, compact);
  return positions;
}

function positionConclusion(
  nodes: EvidenceNode[],
  positions: Map<string, { x: number; y: number }>,
  compact: boolean
) {
  const query = nodes.find((node) => node.node_type === "query");
  const evidence = nodes.filter((node) => ["symptom", "evidence"].includes(node.node_type));
  const root = nodes.find((node) => node.node_type === "claim" && node.data.category === "root_cause");
  const outcomes = nodes.filter((node) => (
    node.node_type === "claim" && ["action", "risk"].includes(String(node.data.category))
  ));
  if (compact) {
    if (query) positions.set(query.id, { x: 170, y: 65 });
    evidence.forEach((node, index) => {
      const finalOddItem = evidence.length % 2 === 1 && index === evidence.length - 1;
      positions.set(node.id, {
        x: finalOddItem ? 170 : index % 2 === 0 ? 95 : 245,
        y: 175 + Math.floor(index / 2) * 104
      });
    });
    const evidenceRows = Math.ceil(evidence.length / 2);
    const rootY = 195 + evidenceRows * 104;
    if (root) positions.set(root.id, { x: 170, y: rootY });
    outcomes.forEach((node, index) => {
      positions.set(node.id, { x: 170, y: rootY + 128 + index * 112 });
    });
    return;
  }
  if (query) positions.set(query.id, { x: 430, y: 60 });
  distribute(evidence, positions, 120, 170, 520);
  if (root) positions.set(root.id, { x: 430, y: 345 });
  distribute(outcomes, positions, 740, 220, 490);
}

function positionEntityGroups(
  nodes: EvidenceNode[],
  edges: EvidenceEdge[],
  positions: Map<string, { x: number; y: number }>,
  compact: boolean
) {
  const entities = nodes.filter((node) => node.node_type === "entity");
  const columns = compact ? 2 : 3;
  const xPositions = compact ? [100, 240] : [170, 400, 630];
  entities.forEach((node, index) => {
    positions.set(node.id, {
      x: xPositions[index % columns],
      y: 70 + Math.floor(index / columns) * 86
    });
  });
  nodes.filter((node) => ["symptom", "evidence"].includes(node.node_type)).forEach((node, index) => {
    positions.set(node.id, {
      x: compact ? 170 : 400,
      y: 70 + Math.ceil(entities.length / columns) * 86 + 90 + index * 78
    });
  });
}

function positionRetrieval(
  nodes: EvidenceNode[],
  positions: Map<string, { x: number; y: number }>,
  compact: boolean
) {
  const query = nodes.find((node) => node.node_type === "query");
  const plans = nodes.filter((node) => node.node_type === "plan");
  const returned = nodes.filter((node) => ["symptom", "evidence"].includes(node.node_type));
  if (compact) {
    if (query) positions.set(query.id, { x: 170, y: 60 });
    plans.forEach((node, index) => positions.set(node.id, { x: 170, y: 160 + index * 82 }));
    const resultY = 160 + plans.length * 82 + 20;
    returned.forEach((node, index) => positions.set(node.id, { x: 170, y: resultY + index * 82 }));
    return;
  }
  if (query) positions.set(query.id, { x: 400, y: 55 });
  plans.forEach((node, index) => {
    const row = Math.floor(index / 2);
    const fromLeft = row % 2 === 0;
    const first = index % 2 === 0;
    positions.set(node.id, {
      x: first === fromLeft ? 245 : 555,
      y: 155 + row * 96
    });
  });
  const resultY = 155 + Math.ceil(plans.length / 2) * 96;
  distribute(returned, positions, 400, resultY, resultY + Math.max(1, returned.length - 1) * 90);
}

function distribute(
  nodes: EvidenceNode[],
  positions: Map<string, { x: number; y: number }>,
  x: number,
  startY: number,
  endY: number
) {
  nodes.forEach((node, index) => {
    const ratio = nodes.length <= 1 ? 0.5 : index / (nodes.length - 1);
    positions.set(node.id, { x, y: startY + (endY - startY) * ratio });
  });
}

function graphLabel(node: EvidenceNode): string {
  if (node.node_type === "query") return "诊断问题";
  if (node.node_type === "plan") return node.label;
  if (node.node_type === "entity") {
    return node.label.length > 18 ? `${node.label.slice(0, 17)}…` : node.label;
  }
  const prefix = node.node_type === "claim"
    ? {
        observation: "现象",
        root_cause: "根因",
        action: "操作",
        risk: "风险"
      }[String(node.data.category)]
    : node.node_type === "symptom" ? "现场" : node.node_type === "evidence" ? "文档" : "";
  const value = prefix ? `${prefix}：${node.label}` : node.label;
  return value.length > 46 ? `${value.slice(0, 45)}…` : value;
}

function edgeLabel(value: string): string {
  return {
    ABOUT: "对应",
    SUPPORTS: "支持",
    OBSERVED_IN: "观测",
    LEADS_TO: "导出",
    STARTS: "开始",
    FOLLOWS: "下一步",
    RETURNS: "得到"
  }[value] ?? value;
}

function nodeTypeLabel(type: EvidenceNode["node_type"]): string {
  return {
    query: "诊断问题",
    plan: "检索步骤",
    symptom: "现场证据",
    claim: "诊断结论",
    evidence: "文档证据",
    source: "来源",
    entity: "实体"
  }[type];
}
