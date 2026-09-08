export type ClaimStatus = "supported" | "inference" | "speculation";
export type ModelRole = "answer" | "rewrite" | "hyde" | "planner" | "grader" | "summary";

export interface ModelOverride {
  provider: string;
  model: string;
}

export type ModelOverrides = Partial<Record<ModelRole, ModelOverride>>;

export interface Citation {
  id: string;
  evidence_id: string;
  claim_id: string;
  section_id: string;
  evidence_kind: "official_doc" | "curated_doc" | "incident_input";
  title: string;
  source_url: string;
  source_anchor?: string | null;
  language: string;
  product_version: string;
  commit_sha: string;
  license_id?: string | null;
  quote: string;
  quote_start?: number | null;
  quote_end?: number | null;
  hash_verified?: boolean;
  quote_located?: boolean;
  support_status?: "supported" | "unsupported" | "unknown";
  verified: boolean;
}

export interface Claim {
  id: string;
  category: "observation" | "root_cause" | "action" | "risk";
  text: string;
  status: ClaimStatus;
  major: boolean;
  confidence: number;
  citation_ids: string[];
  support_reason?: string | null;
}

export interface EvidenceNode {
  id: string;
  node_type: "query" | "plan" | "symptom" | "claim" | "evidence" | "source" | "entity";
  label: string;
  data: Record<string, unknown>;
}

export interface EvidenceEdge {
  id: string;
  source: string;
  target: string;
  edge_type: string;
  data: Record<string, unknown>;
}

export interface RetrievalEvent {
  action: string;
  query: string;
  variant_id: string;
  result_count: number;
  elapsed_ms: number;
  status: "ok" | "error" | "skipped";
  reason_code?: string;
  error_code?: string;
  explanation?: string;
}

export interface DiagnosisHistoryItem {
  id: string;
  query: string;
  route: "fast" | "deep" | string;
  status: string;
  started_at: string;
  finished_at?: string | null;
  elapsed_ms?: number | null;
}

export interface ModelCallTrace {
  role: ModelRole;
  provider: string;
  adapter: "openai_responses" | "openai_compatible";
  model: string;
  status: "success" | "error";
  attempt: number;
  fallback: boolean;
  latency_ms: number;
  usage: {
    input_tokens?: number | null;
    output_tokens?: number | null;
    total_tokens?: number | null;
  };
  error_code?: string | null;
}

export interface ProviderCatalog {
  providers: Array<{
    id: string;
    adapter: "openai_responses" | "openai_compatible";
    base_url: string;
    configured: boolean;
    has_api_key: boolean;
    requires_api_key: boolean;
    timeout_seconds: number | null;
    max_retries: number;
  }>;
  roles: Partial<Record<ModelRole, Array<{
    provider: string;
    model: string;
    priority: number;
    configured: boolean;
  }>>>;
}

export interface ProviderProbeResult {
  provider: string;
  status: "ok" | "error";
  latency_ms: number;
  selected_models: string[];
  visible_models: string[];
  error_code?: string | null;
}

export interface DiagnosisResult {
  run_id: string;
  route: { depth: "fast" | "deep"; reason_codes: string[] };
  variants: Array<{
    id: string;
    query: string;
    lexical_query?: string;
    semantic_query?: string;
    language: string;
    kind: string;
    intent?: string;
    high_level_keywords?: string[];
    low_level_keywords?: string[];
  }>;
  answer: {
    summary: string;
    claims: Claim[];
    citations: Citation[];
    warnings: string[];
    degraded: boolean;
  };
  evidence_graph: { nodes: EvidenceNode[]; edges: EvidenceEdge[] };
  retrieved_section_ids: string[];
  evidence_coverage: {
    required_intents: string[];
    covered_intents: string[];
    missing_intents: string[];
    required_retrievers: string[];
    covered_retrievers: string[];
    missing_retrievers: string[];
    complete: boolean;
  };
  retrieval_trace: RetrievalEvent[];
  planner_trace?: {
    steps: Array<{ action: string; reason_code: string }>;
    stopped_reason: string;
    elapsed_ms: number;
    retrieval_tokens: number;
    agent_calls?: number;
    limit_reached: boolean;
  } | null;
  model_trace: ModelCallTrace[];
  elapsed_ms: number;
}

export interface DiagnosisInput {
  question: string;
  raw_input?: string;
  artifacts: { logs: string[]; yaml: string[]; events: string[] };
  force_depth?: "fast" | "deep";
  products?: Array<"kubernetes">;
  product_versions?: string[];
  model_overrides?: ModelOverrides;
}

export interface AgentEvent {
  version: number;
  run_id: string;
  sequence: number;
  timestamp: string;
  node?: string;
  action?: string;
  status?: string;
  retrieval_round?: number;
  candidate_count?: number;
  coverage?: number;
  score?: number;
  verdict?: string;
  reason_codes?: string[];
  diagnosis_id?: string;
}
