// Mirrors backend/api/schemas.py and core/analysis_result.py.

export interface AnalysisResult<T> {
  value: T;
  method: string;
  n_cases: number;
  period: [string, string] | null;
  filters: Record<string, unknown>;
  assumptions: string[];
  warnings: string[];
  evidence_case_ids: string[];
}

export interface Organization {
  id: string;
  name: string;
}

export interface Template {
  id: string;
  domain: string;
  process_name: string;
  description: string;
}

export interface FieldMapping {
  case_id: string;
  activity: string;
  timestamp: string;
  event_end_time?: string | null;
  resource_id?: string | null;
  source_record_id?: string | null;
}

export interface ActivityInfo {
  name: string;
  label: string | null;
  aliases: string[];
}

export interface Process {
  id: string;
  name: string;
  description: string | null;
  domain: string | null;
  config_version: number;
  created_at: string;
  field_mapping: FieldMapping | null;
  case_attributes: string[];
  activities: ActivityInfo[];
  event_count: number | null;
  case_count: number | null;
}

export interface DataQualityIssue {
  code: string;
  level: "error" | "warning" | "info";
  description: string;
  count: number;
  examples: string[];
}

export interface DataQualitySummary {
  total_rows: number;
  imported_rows: number;
  rejected_rows: number;
  total_cases: number;
  complete_cases: number;
  source_timezone: string;
  issues: DataQualityIssue[];
  metrics: Record<string, number>;
  unmapped_activities: Record<string, number>;
  already_imported_rows?: number;
  stored_rows?: number;
}

export interface ImportJob {
  id: string;
  process_id: string;
  source_filename: string | null;
  status: "pending" | "completed" | "failed";
  data_quality_summary: DataQualitySummary | null;
  error_message: string | null;
  rows_total: number | null;
  rows_imported: number | null;
  created_at: string;
  finished_at: string | null;
}

export interface DfgNode {
  activity: string;
  frequency: number;
  case_count: number;
  median_duration_hours: number | null;
  start_count: number;
  end_count: number;
}

export interface DfgEdge {
  source: string;
  target: string;
  frequency: number;
  case_count: number;
  mean_wait_hours: number | null;
  median_wait_hours: number | null;
  p90_wait_hours: number | null;
}

export interface Dfg {
  nodes: DfgNode[];
  edges: DfgEdge[];
  total_activities: number;
  total_edges: number;
}

export interface Variant {
  rank: number;
  activities: string[];
  n_cases: number;
  case_share: number;
  mean_duration_hours: number | null;
  median_duration_hours: number | null;
  example_case_ids: string[];
}

export interface Variants {
  total_variants: number;
  variants: Variant[];
  cases_covered_by_shown: number;
}
