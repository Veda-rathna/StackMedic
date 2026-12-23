"""Stage 3 feature matrix builder (13 interpretable multi-modal & causal features)."""

from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd

from backend.engine.causal_graph import CausalGraphResult
from backend.engine.log_miner import LogServiceSummary
from backend.engine.metric_detector import MetricServiceSummary
from backend.engine.preprocess import PreparedIncident

FEATURE_COLUMNS: list[str] = [
    "temporal_lead_sec",
    "is_earliest_anomaly",
    "metric_severity_max",
    "metric_severity_mean",
    "log_anomaly_score",
    "log_error_rate_spike",
    "new_template_count",
    "ppr_score",
    "causal_out_weight_sum",
    "causal_in_weight_sum",
    "blast_radius_ratio",
    "deploy_proximity_score",
    "service_telemetry_completeness",
]

FEATURE_LABELS: dict[str, str] = {
    "temporal_lead_sec": "Temporal Lead (s)",
    "is_earliest_anomaly": "Earliest Anomaly Flag",
    "metric_severity_max": "Peak Metric Z-Score",
    "metric_severity_mean": "Mean Metric Z-Score",
    "log_anomaly_score": "Drain3 Log Anomaly",
    "log_error_rate_spike": "Error Log Rate Spike",
    "new_template_count": "Unseen Log Templates",
    "ppr_score": "Upstream PPR Score",
    "causal_out_weight_sum": "Causal Out-Weight",
    "causal_in_weight_sum": "Causal In-Weight (Victim)",
    "blast_radius_ratio": "Downstream Blast Radius",
    "deploy_proximity_score": "Deploy / Restart Proximity",
    "service_telemetry_completeness": "Telemetry Completeness",
}


def build_feature_dataframe(
    prepared: PreparedIncident,
    log_summaries: dict[str, LogServiceSummary],
    metric_summaries: dict[str, MetricServiceSummary],
    causal_result: CausalGraphResult,
) -> pd.DataFrame:
    """Build candidate-service feature matrix for one incident."""
    onsets = [
        causal_result.nodes[s].earliest_onset_sec
        for s in prepared.services
        if causal_result.nodes[s].earliest_onset_sec is not None
    ]
    median_onset = float(np.median(onsets)) if onsets else None
    min_onset = float(min(onsets)) if onsets else None
    g_prop = causal_result.prop_graph

    rows: list[dict[str, float | str | int]] = []
    for s in prepared.services:
        node = causal_result.nodes[s]
        ls = log_summaries[s]
        ms = metric_summaries[s]
        onset = node.earliest_onset_sec

        if onset is not None and median_onset is not None:
            temporal_lead = float(np.clip(median_onset - onset, -60.0, 60.0))
            is_earliest = 1.0 if (min_onset is not None and onset <= min_onset + 1.0) else 0.0
        else:
            temporal_lead = -25.0
            is_earliest = 0.0

        # Outgoing causal weights to anomalous downstream dependents (high -> root cause)
        out_w_sum = 0.0
        for dep in g_prop.successors(s):
            if causal_result.nodes[dep].earliest_onset_sec is not None:
                out_w_sum += float(g_prop[s][dep].get("weight", 0.0))

        # Incoming causal weights from anomalous upstream dependencies (high -> symptom/victim)
        in_w_sum = 0.0
        for up in g_prop.predecessors(s):
            if causal_result.nodes[up].earliest_onset_sec is not None:
                in_w_sum += float(g_prop[up][s].get("weight", 0.0))

        downstream_nodes = nx.descendants(g_prop, s) if s in g_prop else set()
        if downstream_nodes:
            anom_down = sum(1 for d in downstream_nodes if causal_result.nodes[d].earliest_onset_sec is not None)
            blast_radius = float(anom_down / len(downstream_nodes))
        else:
            blast_radius = 0.0

        row: dict[str, float | str | int] = {
            "incident_id": prepared.incident.incident_id,
            "service": s,
            "label": 1 if (prepared.incident.root_cause_service == s) else 0,
            "temporal_lead_sec": round(temporal_lead, 4),
            "is_earliest_anomaly": is_earliest,
            "metric_severity_max": float(ms.metric_severity_max),
            "metric_severity_mean": float(ms.metric_severity_mean),
            "log_anomaly_score": float(ls.log_anomaly_score),
            "log_error_rate_spike": float(ls.log_error_rate_spike),
            "new_template_count": float(ls.new_template_count),
            "ppr_score": float(node.ppr_score),
            "causal_out_weight_sum": round(out_w_sum, 4),
            "causal_in_weight_sum": round(in_w_sum, 4),
            "blast_radius_ratio": round(blast_radius, 4),
            "deploy_proximity_score": float(causal_result.deploy_proximity_score.get(s, 0.0)),
            "service_telemetry_completeness": float(node.telemetry_completeness),
        }
        rows.append(row)

    return pd.DataFrame(rows)
