import { Crosshair, ListChecks, SearchCheck, ShieldAlert } from "lucide-react";

import type { Claim, Citation, DiagnosisResult } from "../api/types";

function statusLabel(claim: Claim): string {
  if (claim.status === "supported") return "证据支持";
  if (claim.status === "inference") return "有依据推断";
  return "推测";
}

interface Props {
  result: DiagnosisResult;
}

const sections = [
  { category: "root_cause", label: "根因判断", icon: Crosshair },
  { category: "action", label: "处理方案", icon: ListChecks },
  { category: "observation", label: "现象依据", icon: SearchCheck },
  { category: "risk", label: "风险与验证", icon: ShieldAlert }
] as const;

export function DiagnosisView({ result }: Props) {
  const citations = new Map<string, Citation>(result.answer.citations.map((item) => [item.id, item]));
  return (
    <section className="result-card">
      <header className="result-header">
        <div>
          <span className="eyebrow">诊断结果</span>
          <h2>{result.answer.summary}</h2>
        </div>
        <div className="run-meta">
          <span>{result.route.depth === "deep" ? "深度检索" : "快速检索"}</span>
          <span>{result.elapsed_ms} ms</span>
        </div>
      </header>

      <div className="diagnosis-sections">
        {sections.map(({ category, label, icon: Icon }) => {
          const claims = result.answer.claims.filter((claim) => claim.category === category);
          if (!claims.length) return null;
          return (
            <section className={`diagnosis-section diagnosis-section--${category}`} key={category}>
              <h3><Icon size={16} aria-hidden="true" /><span>{label}</span><small>{claims.length}</small></h3>
              <div className="claims">
                {claims.map((claim) => (
                  <article className={`claim claim--${claim.status}`} key={claim.id}>
                    <div className="claim__heading">
                      <span>{statusLabel(claim)}</span>
                      <span>{Math.round(claim.confidence * 100)}%</span>
                    </div>
                    <p>{claim.text}</p>
                    <div className="claim__citations">
                      {claim.citation_ids.map((id) => {
                        const citation = citations.get(id);
                        return citation ? (
                          <a href={`#${id}`} key={id}>证据：{citation.title}</a>
                        ) : null;
                      })}
                    </div>
                  </article>
                ))}
              </div>
            </section>
          );
        })}
      </div>
      {result.answer.warnings.length > 0 && (
        <details className="warnings">
          <summary>校验与降级信息</summary>
          <ul>{result.answer.warnings.map((item) => <li key={item}>{item}</li>)}</ul>
        </details>
      )}
    </section>
  );
}
