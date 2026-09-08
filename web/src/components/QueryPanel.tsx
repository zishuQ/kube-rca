import { FormEvent, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ChevronDown,
  Layers3,
  LoaderCircle,
  SlidersHorizontal
} from "lucide-react";

import type { DiagnosisInput, ModelOverrides } from "../api/types";

type Depth = "auto" | "fast" | "deep";

interface Props {
  compact?: boolean;
  loading: boolean;
  question: string;
  onQuestionChange: (value: string) => void;
  onSubmit: (input: DiagnosisInput) => void;
  onOpenModelSettings: () => void;
  modelOverrides: ModelOverrides;
}

const depthOptions: Array<{ value: Depth; label: string; description: string }> = [
  { value: "auto", label: "自动路由", description: "根据问题复杂度选择检索深度" },
  { value: "fast", label: "快速检索", description: "BM25、向量与图检索一次融合" },
  { value: "deep", label: "深度检索", description: "循环评估并补充证据" }
];

export function QueryPanel({ compact = false, loading, question, onQuestionChange, onSubmit, onOpenModelSettings, modelOverrides }: Props) {
  const [depth, setDepth] = useState<Depth>("auto");
  const [depthOpen, setDepthOpen] = useState(false);
  const questionElement = useRef<HTMLTextAreaElement>(null);
  const submitQuestion = useRef<() => void>(() => undefined);

  const selectedDepth = depthOptions.find((item) => item.value === depth) ?? depthOptions[0];

  submitQuestion.current = () => {
    if (loading || question.trim().length < 2) return;
    onSubmit({
      question: question.trim(),
      raw_input: question.trim(),
      artifacts: { logs: [], yaml: [], events: [] },
      ...(depth === "auto" ? {} : { force_depth: depth }),
      ...(Object.keys(modelOverrides).length ? { model_overrides: modelOverrides } : {})
    });
  };

  useEffect(() => {
    const element = questionElement.current;
    if (!element) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      submitQuestion.current();
    };
    element.addEventListener("keydown", handleKeyDown);
    return () => element.removeEventListener("keydown", handleKeyDown);
  }, []);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    submitQuestion.current();
  }

  return (
    <form className={`composer${compact ? " composer--compact" : ""}`} onSubmit={submit}>
      <label className="sr-only" htmlFor={compact ? "follow-up-question" : "diagnosis-question"}>
        故障诊断问题
      </label>
      <textarea
        ref={questionElement}
        id={compact ? "follow-up-question" : "diagnosis-question"}
        className="composer__question"
        required
        rows={compact ? 2 : 4}
        value={question}
        onChange={(event) => onQuestionChange(event.target.value)}
        placeholder={compact ? "继续追问，或直接粘贴新的日志、YAML、Events…" : "直接描述问题，或整段粘贴日志、YAML、kubectl describe 输出…"}
      />

      <footer className="composer__footer">
        <div className="composer__tools">
          <div className="depth-control">
            <button
              className={`tool-button${depthOpen ? " is-active" : ""}`}
              type="button"
              onClick={() => setDepthOpen((value) => !value)}
              aria-haspopup="menu"
              aria-expanded={depthOpen}
            >
              <Layers3 size={17} aria-hidden="true" />
              <span>{selectedDepth.label}</span>
              <ChevronDown size={14} aria-hidden="true" />
            </button>
            {depthOpen && (
              <div className="depth-menu" role="menu">
                {depthOptions.map((option) => (
                  <button
                    className={depth === option.value ? "is-selected" : ""}
                    type="button"
                    role="menuitemradio"
                    aria-checked={depth === option.value}
                    key={option.value}
                    onClick={() => {
                      setDepth(option.value);
                      setDepthOpen(false);
                    }}
                  >
                    <span className="depth-menu__dot" aria-hidden="true" />
                    <span><strong>{option.label}</strong><small>{option.description}</small></span>
                  </button>
                ))}
              </div>
            )}
          </div>

        </div>

        <div className="composer__submit">
          <button className="model-button" type="button" onClick={onOpenModelSettings} title="模型设置">
            <SlidersHorizontal size={15} aria-hidden="true" />
            <span>{modelOverrides.answer?.model ?? "证据模式"}</span>
          </button>
          <button className="send-button" type="submit" disabled={loading || question.trim().length < 2} title="开始诊断">
            {loading ? <LoaderCircle className="spin" size={19} aria-hidden="true" /> : <ArrowUp size={19} aria-hidden="true" />}
            <span className="sr-only">{loading ? "正在诊断" : "开始诊断"}</span>
          </button>
        </div>
      </footer>
    </form>
  );
}
