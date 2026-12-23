"""Canonical telemetry input and diagnosis output schemas for StackMedic.

Edge convention enforced across the entire codebase:
    `source -> target` means "`source` depends on `target`".
    Therefore failures propagate in the reverse direction: `target -> source`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TopologyEdge(BaseModel):
    source: str
    target: str
    relation: str = "calls"


class ServiceTopology(BaseModel):
    nodes: list[str]
    edges: list[TopologyEdge]


class LogRecord(BaseModel):
    timestamp: str
    service: str
    level: str = "INFO"
    message: str
    template_id: str | None = None
    is_anomalous: bool = False


class MetricRecord(BaseModel):
    timestamp: str
    service: str
    metric_name: str
    value: float


class EventRecord(BaseModel):
    timestamp: str
    service: str
    event_type: str
    details: str = ""


class IncidentBundle(BaseModel):
    incident_id: str
    title: str
    source: str = "upload"
    start_time: str
    end_time: str
    topology: ServiceTopology
    logs: list[LogRecord] = Field(default_factory=list)
    metrics: list[MetricRecord] = Field(default_factory=list)
    events: list[EventRecord] = Field(default_factory=list)
    root_cause_service: str | None = None
    fault_type: str | None = None


class EvidenceItem(BaseModel):
    service: str
    timestamp: str
    rel_sec: float
    evidence_type: Literal["log_anomaly", "metric_spike", "health_fail", "deploy"]
    severity: float
    template_id: str | None = None
    metric_name: str | None = None
    snippet: str


class CausalEdgeWeight(BaseModel):
    """Propagation edge: `source` (dependency) -> `target` (dependent caller)."""

    source: str
    target: str
    relation: str = "calls"
    weight: float
    tlcc_score: float
    granger_score: float
    granger_pvalue: float | None = None
    order_score: float
    on_critical_path: bool = False


class CausalNodeSummary(BaseModel):
    service: str
    earliest_onset_sec: float | None = None
    anomaly_intensity: float = 0.0
    ppr_score: float = 0.0
    has_logs: bool = False
    has_metrics: bool = False
    metric_coverage: float = 0.0
    telemetry_completeness: float = 0.0
    is_blind_spot: bool = False


class CausalPathNode(BaseModel):
    service: str
    onset_sec: float | None = None
    timestamp: str | None = None
    role: Literal["root_cause", "propagator", "symptom"]
    summary: str
    template_id: str | None = None
    severity: float = 0.0


class ShapContribution(BaseModel):
    feature: str
    label: str
    value: float
    shap_value: float
    direction: Literal["positive", "negative", "neutral"]


class MissingEvidencePrompt(BaseModel):
    severity: Literal["high", "medium", "low"]
    service: str
    reason: str
    suggested_command: str


class CandidateRanking(BaseModel):
    service: str
    rank: int
    raw_score: float
    posterior_prob: float
    calibrated_prob: float
    earliest_onset_sec: float | None = None
    blast_radius_ratio: float = 0.0
    shap_values: list[ShapContribution] = Field(default_factory=list)
    features_snapshot: dict[str, float] = Field(default_factory=dict)


class DiagnosisOutput(BaseModel):
    incident_id: str
    model_version: str
    status: Literal["DIAGNOSED", "INSUFFICIENT_EVIDENCE"]
    evidence_completeness: float
    calibrated_confidence: float
    top1_top2_margin: float
    abstention_reasons: list[str] = Field(default_factory=list)
    missing_evidence_prompts: list[MissingEvidencePrompt] = Field(default_factory=list)
    summary_text: str
    ranked_candidates: list[CandidateRanking] = Field(default_factory=list)
    causal_nodes: list[CausalNodeSummary] = Field(default_factory=list)
    causal_edges: list[CausalEdgeWeight] = Field(default_factory=list)
    causal_path: list[CausalPathNode] = Field(default_factory=list)
    evidence_timeline: list[EvidenceItem] = Field(default_factory=list)
    duration_sec: float
    runtime_ms: int
    thresholds: dict[str, float] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
