export type PersonaId = "intern" | "sales" | "hr" | "cfo";
export type RetrievalMode = "hardened_rls_rrf" | "unsafe_postfilter";
export type SourceFormat = "md" | "txt" | "json";

export interface PersonaInfo {
  id: PersonaId;
  label: string;
  short_label: string;
  title: string;
  tenant_id: string;
  department: string;
  clearance_level: number;
  allowed_tiers: string[];
  description: string;
}

export interface ChunkHit {
  id: string;
  document_id: string;
  tenant_id: string;
  doc_code: string;
  doc_title: string;
  section_title: string;
  category: string;
  clearance_required: number;
  allowed_departments: string[];
  content: string;
  vec_rank: number | null;
  cosine_similarity: number;
  fts_rank: number | null;
  ts_rank: number;
  rrf_score: number;
  chunk_label?: string;
  rrf_formula?: string;
}

export interface DroppedCandidate {
  chunk_id: string;
  doc_code: string;
  chunk_label?: string;
  category: string;
  clearance_required: number;
  allowed_departments: string[];
  vec_rank: number;
  cosine_similarity: number;
  reason: string;
  redacted_preview: string;
}

export interface RlsSqlTrace {
  engine: string;
  mode: RetrievalMode;
  set_local_statements: string[];
  rls_predicate: string;
  cte_summary: string;
  authorized_pool_count: number;
  total_tenant_chunks: number;
  blocked_pool_count: number;
}

export interface ModeComparisonSummary {
  hardened_returned_count: number;
  hardened_authorized_pool: number;
  postfilter_survived_count: number;
  postfilter_dropped_count: number;
  postfilter_starved: boolean;
  starvation_delta: number;
  top_hardened_codes: string[];
  top_postfilter_codes: string[];
}

export interface QueryPayload {
  query: string;
  persona_id: PersonaId;
  mode: RetrievalMode;
  top_k: number;
  rrf_k: number;
  w_vec: number;
  w_fts: number;
  use_ai: boolean;
  include_comparison: boolean;
}

export interface QueryResponse {
  query: string;
  persona: PersonaInfo;
  mode: RetrievalMode;
  top_k: number;
  rrf_k: number;
  w_vec: number;
  w_fts: number;
  embedding_model_id: string;
  answer: string;
  synthesis_mode:
    | "gemini"
    | "deterministic_fallback"
    | "deterministic_rate_limited"
    | "deterministic_starved"
    | "deterministic_empty";
  citations: ChunkHit[];
  dropped_candidates: DroppedCandidate[];
  blocked_count: number;
  blocked_metric_kind?: "pool_excluded" | "topk_dropped";
  starved: boolean;
  invariant_ok: boolean;
  rls_trace: RlsSqlTrace;
  comparison: ModeComparisonSummary | null;
  latency_ms: number;
  storage_backend: string;
}

export interface DocumentRecord {
  id: string;
  tenant_id: string;
  workspace_id: string | null;
  doc_code: string;
  title: string;
  category: string;
  department: string;
  clearance_required: number;
  allowed_departments: string[];
  source_format: SourceFormat;
  embedding_model_id: string;
  chunk_count: number;
  is_seeded: boolean;
  authorized_for_persona: boolean;
  created_at: string;
}

export interface SecurityAssertion {
  id: string;
  title: string;
  category: string;
  persona_id: string;
  passed: boolean;
  expected: string;
  actual: string;
  latency_ms: number;
}

export interface SecuritySuiteResponse {
  storage_backend: string;
  executed_at: string;
  total_assertions: number;
  passed_count: number;
  failed_count: number;
  zero_leaks_verified: boolean;
  total_latency_ms: number;
  assertions: SecurityAssertion[];
}

export interface AuditLogEntry {
  id: number;
  workspace_id: string;
  tenant_id: string;
  persona_id: string;
  clearance_level: number;
  department: string;
  retrieval_mode: string;
  query_preview: string;
  returned_count: number;
  blocked_count: number;
  blocked_metric_kind?: "pool_excluded" | "topk_dropped";
  starved: boolean;
  invariant_ok: boolean;
  event_type: string;
  latency_ms: number;
  details: Record<string, unknown>;
  created_at: string;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  storage_backend: string;
  embedding_model_id: string;
  embedding_dim: number;
  ai_enabled: boolean;
  webhook_configured: boolean;
  rls_fail_closed_rows: number;
}
