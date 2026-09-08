import { useEffect, useRef, useState } from "react";
import {
  Activity,
  History,
  Menu,
  Moon,
  PanelLeftClose,
  Plus,
  Quote,
  Route,
  Settings2,
  Share2,
  Sun,
  X
} from "lucide-react";

import { diagnose, diagnoseStream, listDiagnoses, listProviders, loadDiagnosis, normalizeModelOverrides, readModelOverrides, saveModelOverrides } from "../api/client";
import type { AgentEvent, DiagnosisHistoryItem, DiagnosisInput, DiagnosisResult, ModelOverrides } from "../api/types";
import { AgentProgress } from "../components/AgentProgress";
import { CitationPanel } from "../components/CitationPanel";
import { DiagnosisView } from "../components/DiagnosisView";
import { EvidenceGraph } from "../components/EvidenceGraph";
import { QueryPanel } from "../components/QueryPanel";
import { RetrievalTrace } from "../components/RetrievalTrace";
import { ProviderSettings } from "../components/ProviderSettings";

type Tab = "citations" | "graph" | "trace";
type Theme = "dark" | "light";

const promptStarters = [
  "CrashLoopBackOff",
  "OOMKilled",
  "ReadinessProbe",
  "Pod 无法启动"
];

export function DiagnosePage() {
  const [result, setResult] = useState<DiagnosisResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("citations");
  const [question, setQuestion] = useState("");
  const [lastInput, setLastInput] = useState<DiagnosisInput | null>(null);
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = window.localStorage.getItem("cloud-diag-theme");
    return saved === "light" ? "light" : "dark";
  });
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [modelOverrides, setModelOverrides] = useState<ModelOverrides>(() => readModelOverrides());
  const [modelConfigurationReady, setModelConfigurationReady] = useState(false);
  const [agentEvent, setAgentEvent] = useState<AgentEvent | null>(null);
  const [history, setHistory] = useState<DiagnosisHistoryItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const activeRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("cloud-diag-theme", theme);
  }, [theme]);

  useEffect(() => {
    let cancelled = false;
    void listProviders().then((catalog) => {
      if (cancelled) return;
      setModelOverrides((current) => {
        const normalized = normalizeModelOverrides(catalog, current);
        saveModelOverrides(normalized);
        return normalized;
      });
      setModelConfigurationReady(true);
    }).catch(() => {
      if (!cancelled) {
        setModelOverrides({});
        saveModelOverrides({});
        setModelConfigurationReady(true);
      }
    });
    return () => {
      cancelled = true;
      activeRequest.current?.abort();
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setHistoryLoading(true);
    void listDiagnoses().then((items) => {
      if (!cancelled) setHistory(items);
    }).catch(() => {
      if (!cancelled) setHistory([]);
    }).finally(() => {
      if (!cancelled) setHistoryLoading(false);
    });
    return () => { cancelled = true; };
  }, []);

  async function submit(input: DiagnosisInput) {
    if (activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setLoading(true);
    setError(null);
    setLastInput(input);
    setAgentEvent(null);
    try {
      const nextResult = input.force_depth === "deep"
        ? await diagnoseStream(input, setAgentEvent, controller.signal)
        : await diagnose(input, controller.signal);
      setResult(nextResult);
      void listDiagnoses().then(setHistory).catch(() => undefined);
      setQuestion("");
      setTab(nextResult.route.depth === "deep" ? "graph" : "citations");
    } catch (value) {
      if (value instanceof DOMException && value.name === "AbortError") return;
      setError(value instanceof Error ? value.message : "诊断请求失败");
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setLoading(false);
      }
    }
  }

  async function openHistory(item: DiagnosisHistoryItem) {
    if (loading) return;
    setError(null);
    try {
      const restored = await loadDiagnosis(item.id);
      setResult(restored);
      setQuestion("");
      setLastInput({
        question: item.query,
        artifacts: { logs: [], yaml: [], events: [] },
        force_depth: restored.route.depth,
      });
      setTab(restored.route.depth === "deep" ? "graph" : "citations");
      setSidebarOpen(false);
    } catch (value) {
      setError(value instanceof Error ? value.message : "读取诊断记录失败");
    }
  }

  function newDiagnosis() {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setLoading(false);
    setResult(null);
    setError(null);
    setLastInput(null);
    setAgentEvent(null);
    setQuestion("");
    setSidebarOpen(false);
  }

  const artifactCount = lastInput?.raw_input ? 1 : 0;
  const activeModelOverrides = modelConfigurationReady ? modelOverrides : {};

  return (
    <div className="app-shell">
      <button
        className={`sidebar-scrim${sidebarOpen ? " is-visible" : ""}`}
        type="button"
        aria-label="关闭导航"
        onClick={() => setSidebarOpen(false)}
      />
      <aside className={`sidebar${sidebarOpen ? " sidebar--open" : ""}`}>
        <div className="sidebar__header">
          <a className="brand" href="#" onClick={(event) => { event.preventDefault(); newDiagnosis(); }}>
            <span className="brand-mark"><Activity size={19} aria-hidden="true" /></span>
            <span><strong>故障诊断</strong><small>Kubernetes 中英文知识库</small></span>
          </a>
          <button className="icon-button sidebar__collapse" type="button" onClick={() => setSidebarOpen(false)} title="收起导航">
            <PanelLeftClose size={18} aria-hidden="true" />
          </button>
        </div>

        <nav className="primary-nav" aria-label="主导航">
          <button className="nav-item nav-item--primary" type="button" onClick={newDiagnosis}>
            <Plus size={18} aria-hidden="true" /><span>新建诊断</span>
          </button>
        </nav>

        <section className="history-panel" aria-label="诊断历史">
          <div className="history-panel__heading"><History size={15} aria-hidden="true" /><span>诊断历史</span></div>
          {historyLoading && <div className="history-empty">正在读取…</div>}
          {!historyLoading && history.length === 0 && <div className="history-empty">暂无历史记录</div>}
          {!historyLoading && history.length > 0 && (
            <div className="history-list">
              {history.map((item) => (
                <button
                  type="button"
                  className={`history-item${result?.run_id === item.id ? " is-active" : ""}`}
                  key={item.id}
                  onClick={() => void openHistory(item)}
                  title={item.query}
                >
                  <span className="history-item__query">{item.query}</span>
                  <small>{item.route === "deep" ? "Deep" : "Fast"} · {formatHistoryDate(item.started_at)}</small>
                </button>
              ))}
            </div>
          )}
        </section>

        <div className="sidebar__scope sidebar__products">
          <span>知识范围</span>
          <div>Kubernetes 资料库</div>
        </div>

        <div className="sidebar__footer">
          <button className="nav-item" type="button" onClick={() => { setSettingsOpen(true); setSidebarOpen(false); }}>
            <Settings2 size={18} aria-hidden="true" /><span>系统设置</span>
          </button>
          <div className="server-status">LightRAG v1.5.5</div>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <button className="icon-button mobile-menu" type="button" onClick={() => setSidebarOpen(true)} title="打开导航">
            <Menu size={19} aria-hidden="true" />
          </button>
          <div className="topbar__context">
            <span>{result ? lastInput?.question : "云原生故障诊断"}</span>
          </div>
          {result && <button className="topbar__new" type="button" onClick={newDiagnosis}><Plus size={16} />新建</button>}
          <button
            className="theme-toggle"
            type="button"
            onClick={() => setTheme((value) => value === "dark" ? "light" : "dark")}
            title={theme === "dark" ? "切换到浅色模式" : "切换到深色模式"}
          >
            {theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
          </button>
        </header>

        {!result ? (
          <main className="landing">
            <div className="landing__inner">
              <div className="hero-copy">
                <h1>需要排查什么问题？</h1>
                <p>描述故障现象，或粘贴日志、YAML 和 Events</p>
              </div>

              <QueryPanel
                loading={loading}
                question={question}
                onQuestionChange={setQuestion}
                onSubmit={submit}
                onOpenModelSettings={() => setSettingsOpen(true)}
                modelOverrides={activeModelOverrides}
              />

              {loading && lastInput?.force_depth === "deep" && <AgentProgress event={agentEvent} />}

              {error && <div className="error-banner" role="alert"><X size={17} aria-hidden="true" /> {error}</div>}

              <section className="prompt-starters" aria-label="问题示例">
                <div className="starter-grid">
                  {promptStarters.map((item) => (
                    <button
                      type="button"
                      key={item}
                      onClick={() => setQuestion(`${item}，应该如何定位和修复？`)}
                    >
                      {item}
                    </button>
                  ))}
                </div>
              </section>
            </div>
          </main>
        ) : (
          <main className="conversation">
            <article className="message message--user">
              <div className="message-avatar">你</div>
              <div className="message__content">
                <span className="message__author">诊断请求</span>
                <p>{lastInput?.question}</p>
                {artifactCount > 0 && <small><FileCode2Inline /> 已自动识别粘贴内容中的日志、YAML 和 Events</small>}
              </div>
            </article>

            <article className="message message--assistant">
              <div className="message-avatar message-avatar--brand"><Activity size={17} aria-hidden="true" /></div>
              <div className="message__content">
                <span className="message__author">诊断助手</span>
                <DiagnosisView result={result} />
              </div>
            </article>

            {error && <div className="error-banner" role="alert"><X size={17} aria-hidden="true" /> {error}</div>}

            <section className="evidence-card">
              <header className="evidence-card__header">
                <div><h2>证据与检索过程</h2></div>
                <span className="evidence-count">已引用 {new Set(result.answer.citations.map((citation) => citation.section_id)).size} 个文档</span>
              </header>
              <nav className="tabs" aria-label="证据视图">
                <button className={tab === "citations" ? "active" : ""} onClick={() => setTab("citations")}><Quote size={16} aria-hidden="true" />资料引用</button>
                <button className={tab === "graph" ? "active" : ""} onClick={() => setTab("graph")}><Share2 size={16} aria-hidden="true" />证据关系图</button>
                <button className={tab === "trace" ? "active" : ""} onClick={() => setTab("trace")}><Route size={16} aria-hidden="true" />检索轨迹</button>
              </nav>
              {tab === "citations" && <CitationPanel citations={result.answer.citations} />}
              {tab === "graph" && <EvidenceGraph nodes={result.evidence_graph.nodes} edges={result.evidence_graph.edges} retrievalTrace={result.retrieval_trace} />}
              {tab === "trace" && <RetrievalTrace result={result} />}
            </section>

            <section className="follow-up">
              <span>继续诊断</span>
              <QueryPanel
                compact
                loading={loading}
                question={question}
                onQuestionChange={setQuestion}
                onSubmit={submit}
                onOpenModelSettings={() => setSettingsOpen(true)}
                modelOverrides={activeModelOverrides}
              />
            </section>
          </main>
        )}
      </div>
      <ProviderSettings
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        selectedModels={modelOverrides}
        onSelectedModelsChange={(value) => {
          setModelOverrides(value);
          saveModelOverrides(value);
        }}
      />
    </div>
  );
}

function FileCode2Inline() {
  return <span className="attachment-dot" aria-hidden="true" />;
}

function formatHistoryDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "刚刚";
  return new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(date);
}
