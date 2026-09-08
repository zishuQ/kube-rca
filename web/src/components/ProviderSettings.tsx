import { useEffect, useRef, useState } from "react";
import { CheckCircle2, KeyRound, LoaderCircle, ServerCog, X, XCircle } from "lucide-react";

import { listProviders, normalizeModelOverrides, testProvider } from "../api/client";
import type { ModelOverrides, ModelRole, ProviderCatalog, ProviderProbeResult } from "../api/types";

interface Props {
  open: boolean;
  onClose: () => void;
  selectedModels: ModelOverrides;
  onSelectedModelsChange: (value: ModelOverrides) => void;
}

const selectableRoles: ModelRole[] = ["answer", "rewrite", "hyde", "planner", "grader"];

const roleLabels: Record<ModelRole, string> = {
  answer: "答案生成",
  rewrite: "检索改写",
  hyde: "假设机制检索",
  planner: "分步规划",
  grader: "证据评估",
  summary: "摘要生成"
};

export function ProviderSettings({ open, onClose, selectedModels, onSelectedModelsChange }: Props) {
  const [catalog, setCatalog] = useState<ProviderCatalog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [testing, setTesting] = useState<string | null>(null);
  const [probes, setProbes] = useState<Record<string, ProviderProbeResult>>({});
  const closeButton = useRef<HTMLButtonElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    void loadCatalog();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButton.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onCloseRef.current();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      previouslyFocused?.focus();
    };
  }, [open]);

  async function loadCatalog() {
    setLoading(true);
    setError(null);
    try {
      const nextCatalog = await listProviders();
      setCatalog(nextCatalog);
      onSelectedModelsChange(normalizeModelOverrides(nextCatalog, selectedModels));
    } catch (value) {
      setCatalog(null);
      setError(value instanceof Error ? value.message : "读取模型配置失败");
    } finally {
      setLoading(false);
    }
  }

  if (!open) return null;

  async function probe(providerId: string) {
    setTesting(providerId);
    setError(null);
    try {
      const result = await testProvider(providerId);
      setProbes((current) => ({ ...current, [providerId]: result }));
    } catch (value) {
      setError(value instanceof Error ? value.message : "Provider 测试失败");
    } finally {
      setTesting(null);
    }
  }

  return (
    <div className="settings-modal" role="dialog" aria-modal="true" aria-labelledby="provider-settings-title">
      <button className="settings-modal__scrim" type="button" aria-label="关闭设置" onClick={onClose} />
      <section className="settings-panel">
        <header className="settings-panel__header">
          <div>
            <h2 id="provider-settings-title">模型与连接</h2>
          </div>
          <button ref={closeButton} className="icon-button" type="button" onClick={onClose} title="关闭">
            <X size={19} aria-hidden="true" />
          </button>
        </header>

        {loading && <div className="settings-loading"><LoaderCircle className="spin" size={20} />正在读取配置…</div>}
        {error && <div className="error-banner" role="alert"><XCircle size={17} />{error}</div>}

        {catalog && (
          <div className="provider-settings-body">
            <section>
              <div className="settings-section-title"><ServerCog size={16} /><span>连接</span></div>
              <div className="provider-grid">
                {catalog.providers.map((provider) => {
                  const result = probes[provider.id];
                  return (
                    <article className="provider-card" key={provider.id}>
                      <div className="provider-card__title">
                        <div><strong>{provider.id}</strong><span>{provider.adapter === "openai_responses" ? "Responses API" : "OpenAI-compatible"}</span></div>
                        <i className={provider.configured ? "is-ready" : "is-missing"}>{provider.configured ? "已配置" : "缺少密钥"}</i>
                      </div>
                      <code>{provider.base_url}</code>
                      <div className="provider-card__meta">
                        <span><KeyRound size={13} />{provider.has_api_key ? "密钥已注入" : "未注入密钥"}</span>
                        <span>{provider.timeout_seconds === null ? "不限时" : `${provider.timeout_seconds}s`} · 重试 {provider.max_retries}</span>
                      </div>
                      <div className="provider-card__actions">
                        <button type="button" disabled={!provider.configured || testing === provider.id} onClick={() => void probe(provider.id)}>
                          {testing === provider.id ? <LoaderCircle className="spin" size={14} /> : <ServerCog size={14} />}测试连接
                        </button>
                        {result && <span className={result.status === "ok" ? "probe-ok" : "probe-error"}>{result.status === "ok" ? <CheckCircle2 size={14} /> : <XCircle size={14} />}{result.status === "ok" ? `${result.latency_ms} ms` : result.error_code}</span>}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>

            <section>
              <div className="settings-section-title"><span>角色路由</span></div>
              <div className="role-routing">
                {selectableRoles.map((role) => {
                  const availableTargets = (catalog.roles[role] ?? []).filter((target) => target.configured);
                  return <div className="role-row" key={role}>
                    <strong>{roleLabels[role]}</strong>
                    <div>
                      <select
                        aria-label={`${roleLabels[role]}模型`}
                        value={selectedModels[role] ? `${selectedModels[role]?.provider}:${selectedModels[role]?.model}` : ""}
                        onChange={(event) => {
                          const [provider, ...modelParts] = event.target.value.split(":");
                          const model = modelParts.join(":");
                          onSelectedModelsChange({
                            ...selectedModels,
                            [role]: provider && model ? { provider, model } : undefined
                          });
                        }}
                        disabled={availableTargets.length === 0}
                      >
                        {availableTargets.map((target) => (
                          <option key={`${target.provider}:${target.model}`} value={`${target.provider}:${target.model}`}>
                            {target.provider} / {target.model}
                          </option>
                        ))}
                      </select>
                      {availableTargets.length === 0 && <span className="is-disabled">证据模式</span>}
                    </div>
                  </div>
                })}
              </div>
            </section>
          </div>
        )}
      </section>
    </div>
  );
}
