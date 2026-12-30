export type Severity = "OK" | "WARN" | "CRITICAL";

export interface PipelineSummary {
  id: number;
  name: string;
  description: string;
  owner: string;
  downstream_assets: string[];
  created_at: string | null;
  latest_status: Severity;
  latest_row_count: number;
  latest_run_label: string | null;
  unresolved_incidents: number;
  total_runs: number;
  avg_latency_ms: number;
  active_baseline_version: number | null;
}

export interface SchemaDiff {
  missing_columns?: string[];
  added_columns?: string[];
  dtype_mismatches?: { column: string; expected: string; actual: string }[];
  has_break?: boolean;
}

export interface RunSummary {
  id: number;
  pipeline_id: number;
  run_label: string;
  timestamp: string | null;
  row_count: number;
  status: Severity;
  latency_ms: number;
  max_psi: number;
  schema_diff: SchemaDiff;
  incident_count: number;
}

export interface HistogramData {
  labels: string[];
  values: number[];
}

export interface FeatureMetric {
  id: number;
  column_name: string;
  feature_type: "numeric" | "categorical";
  null_rate: number;
  psi_score: number | null;
  ks_pvalue: number | null;
  js_divergence: number | null;
  current_hist: HistogramData;
  baseline_hist: HistogramData;
  severity: Severity;
}

export interface Incident {
  id: number;
  pipeline_id?: number;
  run_id?: number;
  run_label?: string | null;
  severity: Severity;
  failure_type: "SCHEMA_BREAK" | "NULL_SPIKE" | "FEATURE_DRIFT" | "VOLUME_ANOMALY" | string;
  summary: string;
  affected_assets: string[];
  resolved: boolean;
  created_at: string | null;
}

export interface RunDetail {
  id: number;
  pipeline_id: number;
  run_label: string;
  timestamp: string | null;
  row_count: number;
  status: Severity;
  latency_ms: number;
  schema_diff: SchemaDiff;
  metrics: FeatureMetric[];
  incidents: Incident[];
}
