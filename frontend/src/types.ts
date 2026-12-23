export interface TopologyEdge {
  source: string;
  target: string;
  relation: string;
}

export interface ServiceTopology {
  nodes: string[];
  edges: TopologyEdge[];
}

export interface HealthInfo {
  status: string;
  model_version: string;
  database_dialect: string;
  incident_count: number;
}

export interface IncidentListItem {
  id: string;
  title: string;
  source: string;
  fault_type: string | null;
  ground_truth_service: string | null;
  service_count: number;
  start_time: string;
  end_time: string;
  created_at: string;
  latest_status: 'DIAGNOSED' | 'INSUFFICIENT_EVIDENCE' | 'PENDING';
  top_service: string | null;
  calibrated_confidence: number | null;
  evidence_completeness: number | null;
  runtime_ms: number | null;
}

export interface ShapContribution {
  feature: string;
  label: string;
  value: number;
  shap_value: number;
  direction: 'positive' | 'negative' | 'neutral';
}

export interface CandidateRanking {
  service: string;
  rank: number;
  raw_score: number;
  posterior_prob: number;
  calibrated_prob: number;
  earliest_onset_sec: number | null;
  blast_radius_ratio: number;
  shap_values: ShapContribution[];
  features_snapshot: Record<string, number>;
}

export interface CausalNodeSummary {
  service: string;
  earliest_onset_sec: number | null;
  anomaly_intensity: number;
  ppr_score: number;
  has_logs: boolean;
  has_metrics: boolean;
  metric_coverage: number;
  telemetry_completeness: number;
  is_blind_spot: boolean;
}

export interface CausalEdgeWeight {
  source: string;
  target: string;
  relation: string;
  weight: number;
  tlcc_score: number;
  granger_score: number;
  granger_pvalue: number | null;
  order_score: number;
  on_critical_path: boolean;
}

export interface CausalPathNode {
  service: string;
  onset_sec: number | null;
  timestamp: string | null;
  role: 'root_cause' | 'propagator' | 'symptom';
  summary: string;
  template_id: string | null;
  severity: number;
}

export interface EvidenceItem {
  service: string;
  timestamp: string;
  rel_sec: number;
  evidence_type: 'log_anomaly' | 'metric_spike' | 'health_fail' | 'deploy';
  severity: number;
  template_id: string | null;
  metric_name: string | null;
  snippet: string;
}

export interface MissingEvidencePrompt {
  severity: 'high' | 'medium' | 'low';
  service: string;
  reason: string;
  suggested_command: string;
}

export interface DiagnosisResponse {
  run_id: string;
  incident_id: string;
  title: string;
  source: string;
  fault_type: string | null;
  ground_truth_service: string | null;
  start_time: string;
  end_time: string;
  topology: ServiceTopology;
  model_version: string;
  status: 'DIAGNOSED' | 'INSUFFICIENT_EVIDENCE';
  evidence_completeness: number;
  calibrated_confidence: number;
  top1_top2_margin: number;
  abstention_reasons: string[];
  missing_evidence_prompts: MissingEvidencePrompt[];
  summary_text: string;
  causal_nodes: CausalNodeSummary[];
  causal_edges: CausalEdgeWeight[];
  causal_path: CausalPathNode[];
  thresholds: Record<string, number>;
  duration_sec: number;
  runtime_ms: number;
  created_at: string;
  ranked_candidates: CandidateRanking[];
  evidence_timeline: EvidenceItem[];
}

export interface DemoScenario {
  key: string;
  title: string;
  description: string;
  root_service: string;
  fault_type: string;
  expects_abstention: boolean;
}

export interface BenchmarkSummary {
  generated_at: string;
  model_version: string;
  dataset: {
    name: string;
    total_incidents: number;
    train_count: number;
    val_count: number;
    test_count: number;
    topologies: string[];
    fault_types: string[];
  };
  thresholds: Record<string, number>;
  median_runtime_ms: number;
  baselines: Array<{
    id: string;
    name: string;
    ac1: number;
    ac3: number;
    ac5: number;
    mrr: number;
    ece?: number;
    aurc?: number;
    coverage: number;
    selective_ac1: number;
    abstain_rate?: number;
  }>;
  ablations: Array<{
    variant: string;
    removed_features: string[];
    ac1: number;
    ac3: number;
    mrr: number;
  }>;
  degradation_dropout: Array<{
    drop_pct: number;
    b0_ac1: number;
    raw_sm_ac1: number;
    selective_ac1: number;
    abstain_rate: number;
    abstention_f1: number;
  }>;
  degradation_jitter: Array<{
    jitter_sec: number;
    noise_logs_pct: number;
    b0_ac1: number;
    raw_sm_ac1: number;
    selective_ac1: number;
    abstain_rate: number;
  }>;
  risk_coverage_curve: Array<{
    coverage: number;
    accuracy: number;
    risk: number;
    threshold: number;
  }>;
  risk_coverage_aurc: number;
  feature_importance: Array<{
    feature: string;
    importance: number;
  }>;
}

export interface ServiceMetricSeries {
  values: number[];
  baseline: number;
  peak: number;
  peak_z: number;
  onset_sec: number | null;
}

export interface ServiceTelemetryPayload {
  log_count: number;
  error_log_count: number;
  has_logs: boolean;
  has_metrics: boolean;
  metric_coverage: number;
  metrics: Record<string, ServiceMetricSeries>;
}

export interface IncidentTelemetryResponse {
  incident_id: string;
  duration_sec: number;
  baseline_end_sec: number;
  time_grid: number[];
  services: Record<string, ServiceTelemetryPayload>;
}
