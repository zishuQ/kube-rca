import type {
  DiagnosisInput,
  DiagnosisHistoryItem,
  DiagnosisResult,
  AgentEvent,
  ModelOverrides,
  ProviderCatalog,
  ProviderProbeResult
} from "./types";

const MODEL_OVERRIDES_STORAGE = "cloud-diag-model-overrides";

const selectableRoles = ["answer", "rewrite", "hyde", "planner", "grader"] as const;
const ACTIVE_RUN_STORAGE = "cloud-diag-active-run";

export function readModelOverrides(): ModelOverrides {
  if (typeof window === "undefined") return {};
  const raw = window.localStorage.getItem(MODEL_OVERRIDES_STORAGE);
  if (!raw) return {};
  try {
    const value = JSON.parse(raw) as unknown;
    return value && typeof value === "object" ? value as ModelOverrides : {};
  } catch {
    return {};
  }
}

export function saveModelOverrides(value: ModelOverrides): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(MODEL_OVERRIDES_STORAGE, JSON.stringify(value));
}

export function normalizeModelOverrides(catalog: ProviderCatalog, value: ModelOverrides): ModelOverrides {
  const normalized: ModelOverrides = {};
  for (const role of selectableRoles) {
    const available = (catalog.roles[role] ?? []).filter((target) => target.configured);
    const selected = value[role];
    const valid = selected && available.some(
      (target) => target.provider === selected.provider && target.model === selected.model
    );
    const target = valid ? selected : available[0];
    if (target) normalized[role] = { provider: target.provider, model: target.model };
  }
  return normalized;
}

export async function diagnose(input: DiagnosisInput, signal?: AbortSignal): Promise<DiagnosisResult> {
  const response = await fetch("/api/v1/diagnoses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(payload.detail ?? `请求失败：HTTP ${response.status}`);
  }
  return (await response.json()) as DiagnosisResult;
}

export async function listDiagnoses(limit = 40): Promise<DiagnosisHistoryItem[]> {
  const response = await fetch(`/api/v1/diagnoses?limit=${encodeURIComponent(String(limit))}`);
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(payload.detail ?? `读取诊断历史失败：HTTP ${response.status}`);
  }
  return (await response.json()) as DiagnosisHistoryItem[];
}

export async function loadDiagnosis(runId: string): Promise<DiagnosisResult> {
  const response = await fetch(`/api/v1/diagnoses/${encodeURIComponent(runId)}`);
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(payload.detail ?? `读取诊断记录失败：HTTP ${response.status}`);
  }
  const payload = (await response.json()) as { result?: DiagnosisResult | null };
  if (!payload.result) throw new Error("该诊断记录没有可恢复的结果");
  return payload.result;
}

export async function diagnoseStream(
  input: DiagnosisInput,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal
): Promise<DiagnosisResult> {
  const response = await fetch("/api/v1/diagnoses/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal
  });
  await requireSuccess(response);
  const runId = response.headers.get("X-Agent-Run-ID");
  if (!runId) throw new Error("流式诊断未返回 Run ID");
  let lastEventId = 0;
  const trackEvent = (event: AgentEvent) => {
    lastEventId = Math.max(lastEventId, event.sequence);
    window.sessionStorage.setItem(
      ACTIVE_RUN_STORAGE,
      JSON.stringify({ run_id: runId, last_event_id: lastEventId })
    );
    onEvent(event);
  };
  trackEvent({ version: 1, run_id: runId, sequence: 0, timestamp: new Date().toISOString() });
  try {
    lastEventId = await consumeSSE(response, trackEvent, signal);
  } catch (value) {
    if (value instanceof DOMException && value.name === "AbortError") throw value;
    const replay = await fetch(
      `/api/v1/diagnosis-runs/${encodeURIComponent(runId)}/events`,
      { headers: { "Last-Event-ID": String(lastEventId) }, signal }
    );
    await requireSuccess(replay);
    lastEventId = await consumeSSE(replay, trackEvent, signal, lastEventId);
  }

  let result = await readStreamResult(runId, signal);
  if (!result) {
    const resume = await fetch(`/api/v1/diagnosis-runs/${encodeURIComponent(runId)}/resume`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Last-Event-ID": String(lastEventId)
      },
      body: JSON.stringify(input),
      signal
    });
    await requireSuccess(resume);
    lastEventId = await consumeSSE(resume, trackEvent, signal, lastEventId);
    result = await readStreamResult(runId, signal);
  }
  if (!result) throw new Error("诊断运行已结束，但结果尚不可用");
  window.sessionStorage.removeItem(ACTIVE_RUN_STORAGE);
  return result;
}

async function consumeSSE(
  response: Response,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
  initialSequence = 0
): Promise<number> {
  if (!response.body) throw new Error("浏览器不支持流式响应");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let sequence = initialSequence;
  while (true) {
    if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const blocks = buffer.replaceAll("\r\n", "\n").split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      if (!block || block.startsWith(":")) continue;
      const lines = block.split("\n");
      const id = lines.find((line) => line.startsWith("id:"))?.slice(3).trim();
      const data = lines.find((line) => line.startsWith("data:"))?.slice(5).trim();
      if (id && Number.isFinite(Number(id))) sequence = Number(id);
      if (!data) continue;
      const event = JSON.parse(data) as AgentEvent;
      sequence = Math.max(sequence, event.sequence);
      onEvent(event);
    }
    if (done) return sequence;
  }
}

async function readStreamResult(
  runId: string,
  signal?: AbortSignal
): Promise<DiagnosisResult | null> {
  const response = await fetch(
    `/api/v1/diagnosis-runs/${encodeURIComponent(runId)}/result`,
    { signal }
  );
  if (response.status === 404) return null;
  await requireSuccess(response);
  return (await response.json()) as DiagnosisResult;
}

async function requireSuccess(response: Response): Promise<void> {
  if (response.ok) return;
  const payload = (await response.json().catch(() => ({}))) as { detail?: string };
  throw new Error(payload.detail ?? `请求失败：HTTP ${response.status}`);
}

export async function listProviders(): Promise<ProviderCatalog> {
  const response = await fetch("/api/v1/providers");
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(payload.detail ?? `读取 Provider 失败：HTTP ${response.status}`);
  }
  return (await response.json()) as ProviderCatalog;
}

export async function testProvider(providerId: string): Promise<ProviderProbeResult> {
  const response = await fetch(`/api/v1/providers/${encodeURIComponent(providerId)}/test`, {
    method: "POST"
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(payload.detail ?? `Provider 测试失败：HTTP ${response.status}`);
  }
  return (await response.json()) as ProviderProbeResult;
}
