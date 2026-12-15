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

// Phase 3 analytics (backend/core/analytics, anomaly_detection, conformance).

export type KpiStatus = "on_target" | "warning" | "off_target" | null;

export interface KpiSegment {
  segment: string;
  value: number | null;
  n_cases: number;
  status: KpiStatus;
}

export interface KpiTrendPoint {
  period_start: string;
  value: number | null;
  n_cases: number;
}

export interface Kpi {
  kpi_id: string;
  name: string;
  type: string;
  value: number | null;
  unit: string | null;
  target: number | null;
  warning_threshold: number | null;
  direction: "higher_is_better" | "lower_is_better" | null;
  status: KpiStatus;
  n_observations: number;
  group_by?: string;
  segments?: KpiSegment[];
  trend?: KpiTrendPoint[];
  trend_unit?: "day" | "week";
}

export interface BottleneckTransition {
  rank: number;
  source: string;
  target: string;
  frequency: number;
  case_count: number;
  median_wait_hours: number | null;
  mean_wait_hours: number | null;
  p90_wait_hours: number | null;
  total_wait_hours: number | null;
  is_bottleneck: boolean;
  evidence_case_ids: string[];
  segments?: { segment: string; case_count: number; median_wait_hours: number | null; ratio_to_overall: number | null }[];
}

export interface SegmentHotspot {
  source: string;
  target: string;
  attribute: string;
  segment: string;
  case_count: number;
  median_wait_hours: number | null;
  others_median_wait_hours: number | null;
  ratio: number | null;
  excess_wait_hours_total: number | null;
  evidence_case_ids: string[];
}

export interface Bottlenecks {
  transitions: BottleneckTransition[];
  segment_hotspots: SegmentHotspot[];
  waiting_before_activity: {
    activity: string;
    frequency: number;
    case_count: number;
    median_wait_hours: number | null;
    total_wait_hours: number | null;
  }[];
  threshold_hours: number | null;
  overall_median_wait_hours: number | null;
}

export type Severity = "high" | "medium" | "low";

export interface Anomaly {
  case_id: string;
  type: "long_cycle_time" | "repeated_activity";
  severity: Severity;
  value: number | null;
  threshold: number | null;
  activity?: string;
  reason: string;
}

export interface Anomalies {
  anomalies: Anomaly[];
  affected_cases: number;
  affected_case_ids: string[];
  by_type: Record<string, number>;
  statistics: {
    cycle_time_iqr?: {
      q1_hours: number;
      q3_hours: number;
      median_hours: number;
      upper_fence_hours: number;
      extreme_fence_hours: number;
      k: number;
    };
    loops?: Record<string, { normal_max: number; cases: number }>;
  };
}

export interface RuleResult {
  rule_id: string;
  name: string;
  type: string;
  severity: Severity;
  checked: boolean;
  violations: number;
  violation_rate: number | null;
  case_ids: string[];
  examples: { case_id: string; reason: string }[];
}

export interface Conformance {
  rules: RuleResult[];
  cases_violating_rules: number;
  reference_model: {
    happy_path: string[];
    conforming_cases: number;
    conformance_rate: number | null;
    deviations_by_type: Record<string, number>;
    top_deviations: { type: string; activity: string; cases: number }[];
    examples_case_ids: string[];
  } | null;
}

export interface CaseDetail {
  case_id: string;
  attributes: Record<string, unknown>;
  events: { activity: string; timestamp: string; event_end_time: string | null; resource: string | null }[];
}

export type AgentStatus = "success" | "abstained" | "refused" | "error";

export interface ToolTraceEntry {
  tool: string;
  args: Record<string, unknown>;
  duration_ms: number;
  method?: string;
  n_cases?: number;
  warnings?: string[];
  error?: string;
}

export interface AgentAnswer {
  run_id: string;
  status: AgentStatus;
  answer: string;
  language: string;
  tool_trace: ToolTraceEntry[];
  results: { tool: string; args: Record<string, unknown>; result: AnalysisResult<unknown> }[];
  notes: string[];
  model: string | null;
}

export interface LlmSettings {
  provider: string;
  configured: boolean;
  source: "organization" | "server" | "none";
  key_hint: string | null;
  model: string;
  updated_at: string | null;
}

/* Phase 5: what-if simulation */
export type ChangeType = "capacity" | "service_time" | "waiting_time" | "arrival_rate";

export interface ScenarioChange {
  type: ChangeType;
  activity?: string | null;
  segment?: Record<string, string>;
  capacity_delta?: number | null;
  factor?: number | null;
}

export interface ScenarioIn {
  name: string;
  changes: ScenarioChange[];
}

export interface Ci {
  mean: number | null;
  ci95_low: number | null;
  ci95_high: number | null;
}

export interface Diff {
  diff: number | null;
  diff_ci95_low?: number | null;
  diff_ci95_high?: number | null;
  pct_change?: number | null;
  significant?: boolean;
}

export interface SimPool {
  activity: string;
  partition: string;
  capacity: number;
  utilization: Ci;
  mean_queue_hours: Ci;
}

export interface SimScenarioResult {
  name: string;
  changes: string[];
  metrics: Record<string, Ci>;
  vs_baseline?: Record<string, Diff>;
  resource_pools: SimPool[];
  wait_before_activity: { activity: string; mean_wait_hours: Ci }[];
}

export interface SimComparison {
  replications: number;
  seed: number;
  simulated_cases_per_replication: number;
  is_estimate: true;
  baseline_validation: {
    actual_median_cycle_hours: number;
    simulated_median_cycle_hours: number | null;
    error_pct: number | null;
    tolerance_pct: number;
    within_tolerance: boolean;
  };
  kpis: { id: string; name: string; unit: string | null }[];
  scenarios: SimScenarioResult[];
}

export interface SimSensitivity {
  metric: string;
  delta_pct: number;
  baseline: Ci;
  replications: number;
  parameters: {
    parameter: string;
    swing: number | null;
    swing_pct_of_baseline: number | null;
    [key: string]: unknown;
  }[];
}

export interface SimModel {
  n_cases: number;
  activities: string[];
  resource_pools: { activity: string; partition_by: string | null; partition: string; capacity: number }[];
  segments: Record<string, string[]>;
  default_replications: number;
  warnings: string[];
}

export interface SavedSimulation {
  scenario_id: string;
  result_id: string;
  name: string;
  changes: ScenarioChange[];
  created_at: string;
  result: AnalysisResult<SimComparison>;
}
