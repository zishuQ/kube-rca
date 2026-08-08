import { CheckCircle2, LoaderCircle, Search, ShieldCheck } from "lucide-react";

import type { AgentEvent } from "../api/types";

interface Props {
  event: AgentEvent | null;
}

const nodeLabels: Record<string, string> = {
  prepare: "准备诊断",
  initial_rewrite: "生成检索查询",
  merge_retrieval: "汇总检索证据",
  assess_evidence: "评估证据完整度",
  plan_followup: "规划补充检索",
  validate_citations: "校验主要结论",
  idempotent_persist: "保存诊断结果"
};

export function AgentProgress({ event }: Props) {
  const complete = event?.status === "completed";
  return (
    <section className="agent-progress" aria-live="polite">
      <span className="agent-progress__icon">
        {complete ? <CheckCircle2 size={17} /> : <LoaderCircle className="spin" size={17} />}
      </span>
      <div>
        <strong>{nodeLabels[event?.node ?? ""] ?? "正在运行深度诊断"}</strong>
        <span>
          {event?.retrieval_round ? `第 ${event.retrieval_round} 轮` : "准备中"}
          {typeof event?.candidate_count === "number" ? ` · ${event.candidate_count} 条证据` : ""}
          {typeof event?.score === "number" ? ` · 评分 ${event.score.toFixed(2)}` : ""}
        </span>
      </div>
      {event?.node === "assess_evidence" ? <ShieldCheck size={17} /> : <Search size={17} />}
    </section>
  );
}
