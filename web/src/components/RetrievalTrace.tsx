import type { DiagnosisResult } from "../api/types";

interface Props {
  result: DiagnosisResult;
}

export function RetrievalTrace({ result }: Props) {
  return (
    <div className="trace">
      <div className="trace-summary">
        <span>路由：{result.route.reason_codes.join(", ")}</span>
        {result.planner_trace && (
          <>
            <span>停止：{result.planner_trace.stopped_reason}</span>
            <span>上下文：{result.planner_trace.retrieval_tokens} tokens</span>
            <span>规划调用：{result.planner_trace.agent_calls ?? 0}</span>
          </>
        )}
      </div>
      <table>
        <thead><tr><th>动作</th><th>原因</th><th>结果</th><th>耗时</th></tr></thead>
        <tbody>
          {result.retrieval_trace.map((event, index) => (
            <tr key={`${event.action}-${index}`}>
              <td>{event.action}</td>
              <td>{event.reason_code ?? "—"}</td>
              <td>{event.result_count}</td>
              <td>{event.elapsed_ms} ms</td>
            </tr>
          ))}
        </tbody>
      </table>
      {result.model_trace.length > 0 && (
        <details>
          <summary>模型调用轨迹（不含思维链）</summary>
          <ul>{result.model_trace.map((item, index) => (
            <li key={`${item.role}-${item.provider}-${index}`}>
              <b>{item.role}</b> {item.provider} / {item.model} · {item.status} · {item.latency_ms} ms
              {item.fallback ? " · fallback" : ""}{item.error_code ? ` · ${item.error_code}` : ""}
            </li>
          ))}</ul>
        </details>
      )}
      <details>
        <summary>中英文查询变体</summary>
        <ul>{result.variants.map((item) => <li key={item.id}><b>{item.language}</b> {item.query}</li>)}</ul>
      </details>
    </div>
  );
}
