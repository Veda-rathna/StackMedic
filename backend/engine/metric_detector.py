"""Stage 1B: Metric change-point detection using ruptures (PELT) and robust Z-scores."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import ruptures as rpt

from backend.engine.preprocess import PreparedIncident, format_iso_utc
from backend.engine.schemas import EvidenceItem

_UPWARD_METRICS = {
    "cpu_pct",
    "mem_pct",
    "latency_ms",
    "error_rate",
    "disk_io_pct",
    "conn_pool_pct",
    "queue_depth",
    "restarts",
}


@dataclass
class MetricServiceSummary:
    service: str
    metric_severity_max: float = 0.0
    metric_severity_mean: float = 0.0
    metric_onset_sec: float | None = None
    anomalous_metric_count: int = 0
    z_series_max: np.ndarray = field(default_factory=lambda: np.zeros(1, dtype=float))
    evidence_items: list[EvidenceItem] = field(default_factory=list)


def _robust_z_score(values: np.ndarray, baseline_end_idx: int, upward_only: bool) -> tuple[np.ndarray, np.ndarray, float]:
    base = values[:baseline_end_idx]
    med = float(np.median(base))
    mad = float(np.median(np.abs(base - med)))
    std = float(np.std(base))
    scale = max(1.4826 * mad, std, 0.02 * abs(med) + 0.05)
    if upward_only:
        raw_z = np.maximum(0.0, values - med) / scale
    else:
        raw_z = np.abs(values - med) / scale
    # Cap extreme z-scores so a flat zero baseline doesn't explode scale across features
    return np.clip(raw_z, 0.0, 25.0), raw_z, med


def _detect_onset_pelt(z: np.ndarray, time_grid: np.ndarray, baseline_end_idx: int) -> tuple[float | None, float]:
    """Combine PELT change-points with robust threshold crossing to find anomaly onset."""
    post_z = z[baseline_end_idx:]
    if len(post_z) == 0:
        return None, 0.0
    peak_z = float(np.max(post_z))
    if peak_z < 3.2:
        return None, 0.0

    # Find sustained threshold crossing in post-baseline window
    crossing_idx: int | None = None
    for i in range(baseline_end_idx, len(z)):
        if z[i] >= 3.2:
            if (i + 1 < len(z) and z[i + 1] >= 2.6) or z[i] >= 4.2:
                crossing_idx = i
                break

    if crossing_idx is None:
        return None, 0.0

    # Refine with ruptures PELT change-point when signal variance warrants it
    onset_idx = crossing_idx
    if len(z) >= 12 and float(np.std(z)) > 0.25:
        try:
            algo = rpt.Pelt(model="l2", min_size=3, jump=1).fit(z.reshape(-1, 1))
            bkps = algo.predict(pen=max(4.0, 0.8 * np.log(len(z)) * float(np.var(z[:baseline_end_idx]) + 0.5)))
            interior = [b for b in bkps if baseline_end_idx <= b < len(z)]
            for b in interior:
                seg_after = z[b : min(len(z), b + 5)]
                seg_before = z[max(0, b - 4) : b]
                if len(seg_after) > 0 and float(np.mean(seg_after)) > float(np.mean(seg_before)) + 1.5:
                    # Pick the earlier of sustained crossing or confirmed PELT jump if close
                    if abs(b - crossing_idx) <= 4:
                        onset_idx = min(b, crossing_idx)
                    break
        except Exception:
            onset_idx = crossing_idx

    return float(time_grid[onset_idx]), peak_z


def detect_metric_anomalies(prepared: PreparedIncident) -> dict[str, MetricServiceSummary]:
    """Run PELT + robust Z-score change-point detection for all services and metrics."""
    n_steps = len(prepared.time_grid)
    summaries: dict[str, MetricServiceSummary] = {}

    for s in prepared.services:
        metric_map = prepared.metrics_by_service.get(s, {})
        if not metric_map:
            summaries[s] = MetricServiceSummary(
                service=s,
                z_series_max=np.zeros(n_steps, dtype=float),
            )
            continue

        z_matrix: list[np.ndarray] = []
        anom_peaks: list[float] = []
        onsets: list[float] = []
        evidence: list[EvidenceItem] = []

        for m_name, values in sorted(metric_map.items()):
            upward = m_name.lower() in _UPWARD_METRICS
            z, raw_z, base_med = _robust_z_score(values, prepared.baseline_end_idx, upward_only=upward)
            z_matrix.append(z)

            onset_sec, peak_z = _detect_onset_pelt(z, prepared.time_grid, prepared.baseline_end_idx)
            if onset_sec is not None and peak_z >= 3.2:
                anom_peaks.append(peak_z)
                onsets.append(onset_sec)
                peak_idx = int(np.argmax(raw_z[prepared.baseline_end_idx :])) + prepared.baseline_end_idx
                peak_val = float(values[peak_idx])
                evidence.append(
                    EvidenceItem(
                        service=s,
                        timestamp=format_iso_utc(prepared.t0_epoch + onset_sec),
                        rel_sec=round(onset_sec, 2),
                        evidence_type="metric_spike",
                        severity=round(peak_z, 2),
                        metric_name=m_name,
                        snippet=f"{m_name} shifted from baseline {base_med:.2f} to peak {peak_val:.2f} (z={peak_z:.1f}) starting at +{onset_sec:.0f}s",
                    )
                )

        z_max = np.max(np.vstack(z_matrix), axis=0) if z_matrix else np.zeros(n_steps, dtype=float)
        evidence.sort(key=lambda e: -e.severity)

        summaries[s] = MetricServiceSummary(
            service=s,
            metric_severity_max=round(float(max(anom_peaks)) if anom_peaks else 0.0, 4),
            metric_severity_mean=round(float(np.mean(anom_peaks)) if anom_peaks else 0.0, 4),
            metric_onset_sec=round(float(min(onsets)), 2) if onsets else None,
            anomalous_metric_count=len(anom_peaks),
            z_series_max=z_max,
            evidence_items=evidence[:5],
        )

    return summaries
