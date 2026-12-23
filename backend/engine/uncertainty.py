"""Stage 4: Uncertainty quantification, probability calibration, two-gate abstention, and Risk-Coverage math."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.linear_model import LogisticRegression

from backend.engine.causal_graph import CausalGraphResult
from backend.engine.preprocess import PreparedIncident
from backend.engine.schemas import MissingEvidencePrompt


@dataclass
class AbstentionThresholds:
    tau_evidence: float = 0.56
    tau_conf: float = 0.45
    tau_margin: float = 0.10

    def as_dict(self) -> dict[str, float]:
        return {
            "tau_evidence": round(self.tau_evidence, 4),
            "tau_conf": round(self.tau_conf, 4),
            "tau_margin": round(self.tau_margin, 4),
        }


def softmax_scores(raw_scores: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    if len(raw_scores) == 0:
        return raw_scores
    scaled = (raw_scores - np.max(raw_scores)) / max(0.05, temperature)
    exps = np.exp(np.clip(scaled, -30.0, 30.0))
    total = float(np.sum(exps))
    if total <= 0.0:
        return np.full(len(raw_scores), 1.0 / len(raw_scores))
    return exps / total


def extract_confidence_features(posterior_probs: np.ndarray, raw_scores: np.ndarray) -> np.ndarray:
    """Features [max_prob, top1_top2_margin, normalized_entropy] for Platt calibration."""
    if len(posterior_probs) == 0:
        return np.array([0.0, 0.0, 1.0], dtype=float)
    order = np.argsort(-posterior_probs)
    p1 = float(posterior_probs[order[0]])
    p2 = float(posterior_probs[order[1]]) if len(order) > 1 else 0.0
    margin = max(0.0, p1 - p2)
    clipped = np.clip(posterior_probs, 1e-8, 1.0)
    entropy = float(-np.sum(clipped * np.log(clipped)))
    max_ent = float(np.log(max(2, len(posterior_probs))))
    norm_ent = entropy / max_ent
    raw_gap = float(raw_scores[order[0]] - raw_scores[order[1]]) if len(order) > 1 else 1.0
    return np.array([p1, margin, norm_ent, raw_gap], dtype=float)


class ConfidenceCalibrator:
    """Platt-scaling logistic calibrator fitted strictly on the validation set."""

    def __init__(self) -> None:
        self.model: LogisticRegression | None = None
        self.is_fitted: bool = False
        self.base_accuracy: float = 0.75

    def fit(self, X_conf: np.ndarray, y_correct_top1: np.ndarray) -> "ConfidenceCalibrator":
        y = np.asarray(y_correct_top1, dtype=int)
        self.base_accuracy = float(np.mean(y)) if len(y) > 0 else 0.75
        if len(y) >= 8 and len(np.unique(y)) == 2:
            clf = LogisticRegression(random_state=42)
            clf.fit(X_conf, y)
            self.model = clf
            self.is_fitted = True
        else:
            self.model = None
            self.is_fitted = False
        return self

    def predict_proba_top1(self, x_conf: np.ndarray) -> float:
        p1 = float(x_conf[0])
        margin = float(x_conf[1])
        if self.is_fitted and self.model is not None:
            cal_p = float(self.model.predict_proba(x_conf.reshape(1, -1))[0, 1])
            # Blend slightly with raw posterior margin to prevent over-flat curves on small val sets
            blended = 0.65 * cal_p + 0.35 * min(1.0, p1 + 0.15 * margin)
            return float(np.clip(blended, 0.02, 0.99))
        return float(np.clip(0.85 * p1 + 0.15 * min(1.0, margin * 2.0), 0.02, 0.99))


def compute_evidence_completeness(
    prepared: PreparedIncident,
    causal_result: CausalGraphResult,
    top_service: str,
) -> tuple[float, list[str], list[MissingEvidencePrompt]]:
    """Compute incident-level Evidence Completeness Score E in [0, 1] and identify blind spots."""
    g_static = causal_result.static_graph
    anomalous = [s for s, n in causal_result.nodes.items() if n.earliest_onset_sec is not None]

    # Define active neighborhood: anomalous services + their immediate upstream dependencies + top suspect
    neighborhood: set[str] = {top_service}
    for s in anomalous:
        neighborhood.add(s)
        if s in g_static:
            for up in g_static.successors(s):
                neighborhood.add(up)
    if top_service in g_static:
        for up in g_static.successors(top_service):
            neighborhood.add(up)

    if not neighborhood:
        neighborhood = set(prepared.services)

    completeness_vals = [causal_result.nodes[s].telemetry_completeness for s in neighborhood]
    base_e = float(np.mean(completeness_vals)) if completeness_vals else 0.0

    # Weighted check across global logs/metrics presence
    global_logs_frac = float(np.mean([1.0 if prepared.availability[s].has_logs else 0.0 for s in neighborhood]))
    global_metrics_frac = float(np.mean([prepared.availability[s].metric_coverage for s in neighborhood]))
    e_score = 0.50 * base_e + 0.25 * global_logs_frac + 0.25 * global_metrics_frac

    prompts: list[MissingEvidencePrompt] = []
    reasons: list[str] = []
    blind_spots: list[str] = []

    for s in sorted(neighborhood):
        avail = prepared.availability[s]
        is_upstream_of_anom = any(
            (a in g_static and g_static.has_edge(a, s)) for a in anomalous
        )
        if not avail.has_logs and avail.metric_coverage < 0.15:
            blind_spots.append(s)
            sev = "high" if (is_upstream_of_anom or s == top_service) else "medium"
            prompts.append(
                MissingEvidencePrompt(
                    severity=sev,  # type: ignore[arg-type]
                    service=s,
                    reason=(
                        f"No logs and <15% metric coverage received for `{s}`"
                        + (" (direct upstream dependency of failing services)." if is_upstream_of_anom else ".")
                    ),
                    suggested_command=f"docker compose logs {s} --since 10m && docker inspect {s} --format '{{{{.State.Health.Status}}}}'",
                )
            )
        elif not avail.has_logs:
            prompts.append(
                MissingEvidencePrompt(
                    severity="medium",
                    service=s,
                    reason=f"Logs are missing for `{s}` during the incident window ({prepared.incident.start_time} to {prepared.incident.end_time}).",
                    suggested_command=f"docker compose logs {s} --since 10m",
                )
            )
        elif avail.metric_coverage < 0.35:
            prompts.append(
                MissingEvidencePrompt(
                    severity="low" if not is_upstream_of_anom else "medium",
                    service=s,
                    reason=f"Partial metric dropout on `{s}` ({avail.metric_coverage * 100:.0f}% coverage); onset timing may be imprecise.",
                    suggested_command=f"docker stats --no-stream {s}",
                )
            )

    # Critical blind-spot penalty: silent upstream dependency directly behind an active symptom cascade
    upstream_blind_spots = [
        s
        for s in blind_spots
        if any((a in g_static and g_static.has_edge(a, s)) for a in anomalous)
    ]
    if upstream_blind_spots:
        e_score *= 0.45
        reasons.append(
            f"Silent upstream dependency blind spot: {', '.join(f'`{s}`' for s in upstream_blind_spots)} emitted no logs or metrics."
        )
    elif top_service in blind_spots:
        e_score *= 0.55
        reasons.append(f"Top suspect `{top_service}` has no corroborating logs or metrics.")

    if not anomalous:
        e_score *= 0.40
        reasons.append("No statistically significant log or metric anomaly exceeded detection thresholds.")
        prompts.append(
            MissingEvidencePrompt(
                severity="high",
                service="cluster",
                reason="No anomalies crossed change-point or Drain3 error thresholds across the incident window.",
                suggested_command="docker compose ps && docker compose logs --tail=100",
            )
        )

    e_score = float(np.clip(e_score, 0.0, 1.0))
    return round(e_score, 4), reasons, prompts


def evaluate_abstention_gate(
    evidence_completeness: float,
    calibrated_confidence: float,
    top1_top2_margin: float,
    existing_reasons: list[str],
    thresholds: AbstentionThresholds,
) -> tuple[str, list[str]]:
    reasons = list(existing_reasons)
    if evidence_completeness < thresholds.tau_evidence:
        reasons.append(
            f"Evidence completeness ({evidence_completeness:.2f}) fell below required threshold ({thresholds.tau_evidence:.2f})."
        )
    if calibrated_confidence < thresholds.tau_conf:
        reasons.append(
            f"Calibrated top-1 confidence ({calibrated_confidence:.2f}) is below threshold ({thresholds.tau_conf:.2f})."
        )
    if top1_top2_margin < thresholds.tau_margin:
        reasons.append(
            f"Top-1 vs top-2 ambiguity margin ({top1_top2_margin:.2f}) is too narrow (< {thresholds.tau_margin:.2f})."
        )

    status = "INSUFFICIENT_EVIDENCE" if reasons else "DIAGNOSED"
    return status, reasons


def compute_ece(y_true_top1: np.ndarray, confidences: np.ndarray, n_bins: int = 8) -> float:
    """Expected Calibration Error (lower is better)."""
    y = np.asarray(y_true_top1, dtype=float)
    c = np.asarray(confidences, dtype=float)
    if len(y) == 0:
        return 0.0
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        if i == n_bins - 1:
            mask = (c >= lo) & (c <= hi)
        else:
            mask = (c >= lo) & (c < hi)
        if np.any(mask):
            bin_acc = float(np.mean(y[mask]))
            bin_conf = float(np.mean(c[mask]))
            ece += (float(np.sum(mask)) / len(y)) * abs(bin_acc - bin_conf)
    return round(float(ece), 4)


def compute_risk_coverage(
    y_true_top1: np.ndarray,
    trust_scores: np.ndarray,
) -> tuple[list[dict[str, float]], float]:
    """Compute Risk-Coverage curve sorted by descending trust score and AURC."""
    y = np.asarray(y_true_top1, dtype=float)
    s = np.asarray(trust_scores, dtype=float)
    n = len(y)
    if n == 0:
        return [], 0.0
    order = np.argsort(-s)
    y_sorted = y[order]
    s_sorted = s[order]

    points: list[dict[str, float]] = []
    risks: list[float] = []
    coverages: list[float] = []
    cum_correct = 0.0
    for k in range(1, n + 1):
        cum_correct += float(y_sorted[k - 1])
        cov = k / n
        acc = cum_correct / k
        risk = 1.0 - acc
        risks.append(risk)
        coverages.append(cov)
        points.append(
            {
                "coverage": round(cov, 4),
                "accuracy": round(acc, 4),
                "risk": round(risk, 4),
                "threshold": round(float(s_sorted[k - 1]), 4),
            }
        )

    aurc = float(np.trapezoid(risks, coverages)) if hasattr(np, "trapezoid") else float(np.trapz(risks, coverages))
    return points, round(max(0.0, aurc), 4)
