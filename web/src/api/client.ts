import type {
  DiagnosisInput,
  DiagnosisResult,
  ModelOverrides,
  ProviderCatalog,
  ProviderProbeResult
} from "./types";

const MODEL_OVERRIDES_STORAGE = "cloud-diag-model-overrides";

const selectableRoles = ["answer", "rewrite", "planner"] as const;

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
