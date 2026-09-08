import { Check, CheckCircle2, Clipboard, Crosshair, ListChecks, SearchCheck, ShieldAlert } from "lucide-react";
import { useState } from "react";

import type { Claim, Citation, DiagnosisResult } from "../api/types";

function displayTitle(citation: Citation): string {
  const value = citation.title.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
  return value && !/^table\b|^style\b|^width\b/i.test(value) ? value : "资料证据";
}

function statusLabel(claim: Claim): string {
  if (claim.status === "supported") return "证据支持";
  if (claim.status === "inference") return "有依据推断";
  return "待核实";
}

function commandsFrom(text: string): string[] {
  // Capture the shell-shaped part only. Explanatory Chinese text after the
  // command is deliberately excluded from the copyable block.
  return [...text.matchAll(/kubectl\s+[^。；，,\n！!：:（(]+/g)]
    .map((match) => match[0].trim().split(/\s+/u))
    .map((tokens) => {
      const accepted: string[] = [];
      for (const token of tokens) {
        if (/[\u3400-\u9fff]/u.test(token)) break;
        accepted.push(token);
      }
      return accepted.join(" ").replace(/[\s\u3000]+$/g, "").replace(/[）)】\]]+$/g, "").trim();
    })
    .filter(Boolean)
    .filter((command, index, all) => all.indexOf(command) === index);
}

async function copyCommand(command: string): Promise<void> {
  if (navigator.clipboard) await navigator.clipboard.writeText(command);
}

interface Props {
  result: DiagnosisResult;
}

const sections = [
  { category: "root_cause", label: "诊断判断", icon: Crosshair },
  { category: "action", label: "执行步骤", icon: ListChecks },
  { category: "observation", label: "已确认信号", icon: SearchCheck },
  { category: "risk", label: "边界与风险", icon: ShieldAlert }
] as const;

export function DiagnosisView({ result }: Props) {
  const [copied, setCopied] = useState<string | null>(null);
  const citations = new Map<string, Citation>(result.answer.citations.map((item) => [item.id, item]));
  const claims = result.answer.claims;
  const citedSections = new Set(result.answer.citations.map((citation) => citation.section_id)).size;
  const citedClaimCount = claims.filter((claim) => claim.citation_ids.length > 0).length;
  const confidence = claims.length
    ? Math.round((claims.reduce((sum, claim) => sum + claim.confidence, 0) / claims.length) * 100)
    : 0;
  const missing = result.evidence_coverage.missing_intents;

  const handleCopy = async (command: string) => {
    await copyCommand(command);
    setCopied(command);
    window.setTimeout(() => setCopied((value) => value === command ? null : value), 1600);
  };

  return (
    <section className="result-card">
      <header className="result-header">
        <div className="result-title">
          <span className="eyebrow">诊断结果</span>
          <h2>{result.answer.summary}</h2>
        </div>
        <div className="run-meta">
          <span>{result.route.depth === "deep" ? "深度检索" : "快速检索"}</span>
          <span>{result.elapsed_ms} ms</span>
        </div>
      </header>

      <div className="answer-overview">
        <div><strong>{citedClaimCount}</strong><span>条结论有资料支撑</span></div>
        <div><strong>{citedSections}</strong><span>个独立文档</span></div>
        <div><strong>{confidence}%</strong><span>综合判断强度</span></div>
        <div className={missing.length ? "is-warning" : "is-good"}>
          {missing.length ? <strong>{missing.length}</strong> : <CheckCircle2 size={18} aria-hidden="true" />}
          <span>{missing.length ? "个检索意图待补证" : "检索覆盖完整"}</span>
        </div>
      </div>

      {missing.length > 0 && (
        <div className="coverage-note">
          <span>还缺少</span>{missing.join("、")}<span>证据；下面的待核实项优先补采这些信息。</span>
        </div>
      )}

      <div className="diagnosis-sections">
        {sections.map(({ category, label, icon: Icon }) => {
          const sectionClaims = claims.filter((claim) => claim.category === category);
          if (!sectionClaims.length) return null;
          return (
            <section className={`diagnosis-section diagnosis-section--${category}`} key={category}>
              <h3><Icon size={17} aria-hidden="true" /><span>{label}</span><small>{sectionClaims.length}</small></h3>
              <div className="claims">
                {sectionClaims.map((claim, index) => {
                  const commands = commandsFrom(claim.text);
                  return (
                    <article className={`claim claim--${claim.status}`} key={claim.id}>
                      <div className="claim__heading">
                        <span>{category === "action" ? `步骤 ${index + 1}` : statusLabel(claim)}</span>
                        <span>{Math.round(claim.confidence * 100)}%</span>
                      </div>
                      <p>{claim.text}</p>
                      {commands.length > 0 && (
                        <div className="command-list">
                          {commands.map((command) => (
                            <div className="command-block" key={command}>
                              <code>{command}</code>
                              <button type="button" title="复制命令" onClick={() => void handleCopy(command)}>
                                {copied === command ? <Check size={15} aria-hidden="true" /> : <Clipboard size={15} aria-hidden="true" />}
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="claim__citations">
                        {claim.citation_ids.map((id) => {
                          const citation = citations.get(id);
                          return citation ? <a href={`#${id}`} key={id}>证据：{displayTitle(citation)}</a> : null;
                        })}
                      </div>
                    </article>
                  );
                })}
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
