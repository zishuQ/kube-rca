import type { DiagnosisResult, RetrievalEvent } from "../api/types";

interface Props {
  result: DiagnosisResult;
}

const actionLabels: Record<string, string> = {
  SEARCH_BM25: "关键词资料检索",
  SEARCH_LIGHTRAG_MIX: "语义与关系资料检索",
  SEARCH_LIGHTRAG_LOCAL: "故障实体关联检索",
  SEARCH_LIGHTRAG_GLOBAL: "影响范围与处置检索",
  SEARCH_LIGHTRAG_HYBRID: "局部与全局关系检索",
  SEARCH_LIGHTRAG_NAIVE: "语义相似资料检索",
  SEARCH_LIGHTRAG_HYDE: "缺口语义扩展检索",
  FOLLOW_ALIGNED_SECTION: "多语言资料补充",
  DIVERSITY_FILTER: "资料去重与来源平衡",
  FILTER_SOURCE_SCOPE: "资料范围筛选",
};

const reasonLabels: Record<string, string> = {
  LEXICAL_MATCH: "问题包含明确的错误码、配置字段或 Kubernetes 术语",
  NATIVE_GRAPH_VECTOR: "实体关系和语义相似度指向了相关故障机制",
  HYPOTHETICAL_MECHANISM_EXPANSION: "假设机制仅用于扩展语义检索，不作为证据或引用",
  HYDE_UNAVAILABLE: "假设机制扩展未生成，已继续使用原始查询检索",
  CROSS_LANGUAGE_ALIGNMENT: "需要对照中文或英文对应段落",
  DUPLICATES_REMOVED: "多个结果指向同一 section，已删除重复项",
  DIVERSITY_PRESERVED: "结果已经具备足够的 section、来源和内容差异",
  RERANK_OK: "Ollama reranker 已成功完成排序",
  RERANK_RRF_FALLBACK: "reranker 不可用，保留 RRF 排序并继续诊断",
  INTENTS_COMPLETE: "所需诊断意图均已获得证据",
  INTENTS_MISSING: "仍有诊断意图缺少证据，将按缺口补检索",
  LOW_RETRIEVAL_DIVERSITY: "证据过于集中，不能只凭同一段文档结束诊断",
  ENOUGH_EVIDENCE: "关键现象、原因、处置和来源均已有可引用证据",
  MAX_RETRIEVAL_TOKENS: "已达到检索上下文预算，继续扩大范围会挤压答案证据",
  LOOP_DETECTED: "发现重复检索路径，停止重复请求并保留当前证据",
};

const intentLabels: Record<string, string> = {
  CAUSE: "候选原因",
  DIAGNOSE: "诊断排查",
  REMEDIATE: "修复处置",
  VERIFY: "验证回归",
  root_cause: "根因",
  troubleshooting: "排查",
  remediation: "修复",
  verification: "验证/回滚",
};

function actionLabel(action: string): string {
  return actionLabels[action] ?? "补充检索证据";
}

function eventReason(event: RetrievalEvent): string {
  return event.explanation ?? reasonLabels[event.reason_code ?? ""] ?? "根据当前证据决定下一步检索";
}

function stopLabel(reason: string): string {
  return reasonLabels[reason] ?? (reason ? "达到当前检索预算或停止条件" : "检索完成");
}

export function RetrievalTrace({ result }: Props) {
  const planner = result.planner_trace;
  const finalCandidates = new Set(result.retrieved_section_ids).size;
  const citedDocuments = new Set(result.answer.citations.map((citation) => citation.section_id)).size;
  return (
    <div className="trace">
      <div className="trace-summary">
        <strong>{result.route.depth === "deep" ? "Deep Agentic 诊断" : "Fast 双路诊断"}</strong>
        <span>最终候选 {finalCandidates} 个文档段落</span>
        <span>实际引用 {citedDocuments} 个文档</span>
        <span>{result.evidence_coverage.complete ? "意图与召回类型完整" : `缺少：${[...result.evidence_coverage.missing_intents, ...result.evidence_coverage.missing_retrievers].join("、") || "待评估"}`}</span>
        {planner && (
          <>
            <span>停止判断：{stopLabel(planner.stopped_reason)}</span>
            <span>补充检索 {Math.max(0, (planner.agent_calls ?? 0))} 次</span>
          </>
        )}
      </div>

      <table>
        <thead><tr><th>检索目的</th><th>系统依据</th><th>保留结果</th><th>耗时</th></tr></thead>
        <tbody>
          {result.retrieval_trace.map((event, index) => (
            <tr key={`${event.action}-${index}`}>
              <td>
                <span>{actionLabel(event.action)}</span>
                {event.query && event.query !== "final evidence set" && (
                  <small className="trace-query">查询：{event.query}</small>
                )}
                <small className="trace-technical">技术路径：{event.action}</small>
              </td>
              <td>{eventReason(event)}</td>
              <td>{event.result_count}</td>
              <td>{event.elapsed_ms} ms</td>
            </tr>
          ))}
        </tbody>
      </table>

      {result.model_trace.length > 0 && (
        <details>
          <summary>模型调用状态（不含思维链）</summary>
          <ul>{result.model_trace.map((item, index) => (
            <li key={`${item.role}-${item.provider}-${index}`}>
              <b>{item.role}</b> {item.provider} / {item.model} · {item.status} · {item.latency_ms} ms
              {item.fallback ? " · fallback" : ""}{item.error_code ? ` · ${item.error_code}` : ""}
            </li>
          ))}</ul>
        </details>
      )}
      <details>
        <summary>查询视角（中英文与术语扩展）</summary>
        <ul>{result.variants.map((item) => (
          <li key={item.id}><b>{item.language}</b> {item.query}
            {item.intent ? <small> · {intentLabels[item.intent] ?? item.intent}</small> : null}
            {item.lexical_query && item.lexical_query !== item.query ? <small className="trace-query">词法：{item.lexical_query}</small> : null}
            {item.semantic_query && item.semantic_query !== item.query ? <small className="trace-query">语义：{item.semantic_query}</small> : null}
            {item.high_level_keywords?.length ? <small> · 机制：{item.high_level_keywords.join("、")}</small> : null}
            {item.low_level_keywords?.length ? <small> · 术语：{item.low_level_keywords.join("、")}</small> : null}
          </li>
        ))}</ul>
      </details>
    </div>
  );
}
