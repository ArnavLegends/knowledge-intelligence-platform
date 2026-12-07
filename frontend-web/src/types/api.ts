export interface CapabilitiesResponse {
  app_name: string;
  app_version: string;
  deployment_profile: string;
  max_upload_bytes: number;
  max_workspace_bytes: number;
  local_provisioning_enabled: boolean;
  max_documents_per_workspace: number;
  max_chunks_per_workspace: number;
  supported_formats: string[];
  llm_provider: string;
  llm_model: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dimensions: number;
  workspace_auth_enforced: boolean;
}

export interface WorkspaceCredentials {
  workspaceId: string;
  workspaceToken: string;
}

export interface WorkspaceInfo { workspace_id: string; name: string }
export interface RecoveryFile extends WorkspaceInfo { token: string }
export interface HistoryEntry<T> { entry_id: string; updated_at: string; payload: T }

export interface DocumentItem {
  document_id: string;
  filename: string;
  chunk_count?: number;
  chunks_indexed?: number;
  size_bytes?: number;
  status?: string;
  created_at?: string;
  indexed_at?: string;
  media_type?: string;
}

export interface SourceItem {
  document_id: string | null;
  filename?: string | null;
  chunk_id?: string;
  score?: number;
  text?: string;
  content?: string;
  metadata?: Record<string, unknown>;
}

export interface RAGResponse {
  answer: string;
  sources: SourceItem[];
  retrieve_ms?: number;
  generate_ms?: number;
}

export type AgentMode =
  | "agentic_research"
  | "multi_doc_comparison"
  | "contradiction_analysis"
  | "evidence_brief"
  | "corpus_overview"
  | "factual_qa"
  | "document_summary";

export type ExecutionProfile = "quick" | "intelligent" | "deep_research";

export interface ResponseBlock {
  type: "heading" | "paragraph" | "metric" | "table" | "chart" | "diagram" | "warning";
  level?: number;
  text?: string;
  label?: string;
  value?: string;
  unit?: string;
  title?: string;
  columns?: string[];
  rows?: Record<string, unknown>[];
  chart_type?: "bar" | "line" | "area" | "scatter";
  data?: Record<string, unknown>[];
  x_key?: string;
  y_key?: string;
  nodes?: { id: string; label: string }[];
  edges?: { source: string; target: string; label?: string }[];
  source_ref?: string;
}

export interface TraceEvent {
  step: number;
  state: string;
  event: string;
  detail: string;
  duration_ms?: number;
  result_count?: number;
}

export interface AgentResponse {
  run_id: string;
  mode: AgentMode;
  status: "complete" | "partial" | "failed";
  report: string;
  structured_sections: Record<string, string>;
  blocks: ResponseBlock[];
  evidence: {
    evidence_id: string;
    document_id: string;
    filename: string;
    chunk_id: string;
    content: string;
    score?: number;
    metadata?: Record<string, unknown>;
  }[];
  trace: TraceEvent[];
  execution_metrics: {
    duration_ms: number;
    model_calls: number;
    retrieval_calls: number;
    tool_calls: number;
    evidence_count: number;
    total_tokens?: number;
    estimated_input_tokens?: number;
    profile: string;
  };
  stopping_reason: string;
  warnings: string[];
  selected_document_ids: string[];
  examined_document_ids: string[];
  uncovered_document_ids: string[];
}

export type NumericOp = "sum" | "mean" | "median" | "min" | "max" | "count";
export interface AnalyticsRequest {
  document_id: string;
  operation: "inspect" | "describe" | "aggregate" | "group_by" | "correlation" | "period_comparison" | "filter";
  sheet_name?: string;
  column?: string;
  group_col?: string;
  value_col?: string;
  col_b?: string;
  op?: NumericOp;
  offset?: number;
  limit?: number;
  filters?: { column: string; op: "eq" | "ne" | "gt" | "gte" | "lt" | "lte" | "contains"; value: string | number }[];
}

export interface AnalyticsResult {
  calculation_id: string;
  operation: string;
  document_id: string;
  sheet_name?: string;
  row_count: number;
  row_scope: Record<string, unknown>;
  is_complete: boolean;
  values: Record<string, unknown>;
  table_rows: Record<string, unknown>[];
  warnings: string[];
}
