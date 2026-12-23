"""Telemetry normalization, timestamp alignment, and availability tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from backend.engine.schemas import EventRecord, IncidentBundle, LogRecord, MetricRecord


def parse_iso_utc(ts: str) -> float:
    """Parse an ISO-8601 timestamp string to UTC epoch seconds."""
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def format_iso_utc(epoch_sec: float) -> str:
    """Format UTC epoch seconds to ISO-8601 UTC string."""
    return datetime.fromtimestamp(epoch_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class TimedLog:
    record: LogRecord
    rel_sec: float


@dataclass
class TimedEvent:
    record: EventRecord
    rel_sec: float


@dataclass
class ServiceTelemetryAvailability:
    service: str
    has_logs: bool = False
    log_count: int = 0
    log_bucket_coverage: float = 0.0
    has_metrics: bool = False
    present_metric_names: list[str] = field(default_factory=list)
    metric_coverage: float = 0.0
    has_events: bool = False
    event_count: int = 0
    topology_connected: bool = True

    @property
    def completeness(self) -> float:
        return float(
            np.clip(
                0.45 * (1.0 if self.has_logs else 0.0) * (0.4 + 0.6 * self.log_bucket_coverage)
                + 0.45 * self.metric_coverage
                + 0.10 * (1.0 if self.topology_connected else 0.0),
                0.0,
                1.0,
            )
        )


@dataclass
class PreparedIncident:
    incident: IncidentBundle
    services: list[str]
    t0_epoch: float
    duration_sec: float
    dt_sec: float
    time_grid: np.ndarray
    baseline_end_idx: int
    baseline_end_sec: float
    logs_by_service: dict[str, list[TimedLog]]
    events_by_service: dict[str, list[TimedEvent]]
    metrics_by_service: dict[str, dict[str, np.ndarray]]
    metric_observed_fraction: dict[str, dict[str, float]]
    availability: dict[str, ServiceTelemetryAvailability]


def _infer_dt(metrics: list[MetricRecord], t0: float, duration: float) -> float:
    if len(metrics) < 4:
        return 2.0
    deltas: list[float] = []
    by_key: dict[tuple[str, str], list[float]] = {}
    for m in metrics:
        key = (m.service, m.metric_name)
        by_key.setdefault(key, []).append(parse_iso_utc(m.timestamp) - t0)
    for ts_list in by_key.values():
        if len(ts_list) < 2:
            continue
        arr = np.sort(np.unique(np.array(ts_list, dtype=float)))
        diffs = np.diff(arr)
        pos = diffs[diffs > 0.1]
        if len(pos) > 0:
            deltas.append(float(np.median(pos)))
    if not deltas:
        return 2.0
    dt = float(np.median(deltas))
    if duration > 0 and duration / dt > 240:
        dt = duration / 240.0
    return float(np.clip(dt, 1.0, 15.0))


def prepare_incident(incident: IncidentBundle) -> PreparedIncident:
    """Align logs, metrics, and events onto a uniform relative time grid."""
    t0 = parse_iso_utc(incident.start_time)
    t1 = parse_iso_utc(incident.end_time)
    duration = max(30.0, t1 - t0)

    # Deduplicate topology nodes preserving order
    services = list(dict.fromkeys(incident.topology.nodes))
    connected_nodes: set[str] = set()
    for edge in incident.topology.edges:
        connected_nodes.add(edge.source)
        connected_nodes.add(edge.target)

    dt = _infer_dt(incident.metrics, t0, duration)
    n_steps = max(10, int(np.floor(duration / dt)) + 1)
    time_grid = np.linspace(0.0, (n_steps - 1) * dt, n_steps)
    baseline_end_idx = max(6, min(n_steps - 3, int(round(0.25 * n_steps))))
    baseline_end_sec = float(time_grid[baseline_end_idx - 1])

    logs_by_service: dict[str, list[TimedLog]] = {s: [] for s in services}
    for log in incident.logs:
        if log.service not in logs_by_service:
            continue
        rel = parse_iso_utc(log.timestamp) - t0
        if -5.0 <= rel <= duration + 5.0:
            logs_by_service[log.service].append(TimedLog(record=log, rel_sec=max(0.0, min(duration, rel))))
    for s in services:
        logs_by_service[s].sort(key=lambda item: item.rel_sec)

    events_by_service: dict[str, list[TimedEvent]] = {s: [] for s in services}
    for ev in incident.events:
        if ev.service not in events_by_service:
            continue
        rel = parse_iso_utc(ev.timestamp) - t0
        if -3600.0 <= rel <= duration + 5.0:
            events_by_service[ev.service].append(TimedEvent(record=ev, rel_sec=rel))
    for s in services:
        events_by_service[s].sort(key=lambda item: item.rel_sec)

    # Group metrics per (service, metric_name) and resample to uniform grid
    raw_metrics: dict[str, dict[str, list[tuple[int, float]]]] = {s: {} for s in services}
    for m in incident.metrics:
        if m.service not in raw_metrics:
            continue
        rel = parse_iso_utc(m.timestamp) - t0
        if -2.0 <= rel <= duration + 2.0:
            idx = int(np.clip(round(rel / dt), 0, n_steps - 1))
            raw_metrics[m.service].setdefault(m.metric_name, []).append((idx, float(m.value)))

    metrics_by_service: dict[str, dict[str, np.ndarray]] = {s: {} for s in services}
    metric_observed_fraction: dict[str, dict[str, float]] = {s: {} for s in services}

    for s in services:
        for m_name, points in raw_metrics[s].items():
            buckets: dict[int, list[float]] = {}
            for idx, val in points:
                if np.isfinite(val):
                    buckets.setdefault(idx, []).append(val)
            series = pd.Series(np.nan, index=np.arange(n_steps), dtype=float)
            for idx, vals in buckets.items():
                series.iloc[idx] = float(np.mean(vals))
            observed_frac = float(series.notna().mean())
            if observed_frac <= 0.0:
                continue
            metric_observed_fraction[s][m_name] = observed_frac
            # Short-horizon interpolation only, then edge fill for numeric continuity
            filled = series.interpolate(method="linear", limit=2, limit_direction="both").bfill().ffill()
            if filled.notna().all():
                metrics_by_service[s][m_name] = filled.to_numpy(dtype=float)

    n_log_buckets = max(1, int(np.ceil(duration / 10.0)))
    availability: dict[str, ServiceTelemetryAvailability] = {}
    for s in services:
        s_logs = logs_by_service[s]
        seen_buckets = {min(n_log_buckets - 1, int(tl.rel_sec // 10.0)) for tl in s_logs}
        log_cov = float(len(seen_buckets) / n_log_buckets) if s_logs else 0.0

        obs_fracs = list(metric_observed_fraction[s].values())
        m_cov = float(np.mean(obs_fracs)) if obs_fracs else 0.0

        availability[s] = ServiceTelemetryAvailability(
            service=s,
            has_logs=len(s_logs) > 0,
            log_count=len(s_logs),
            log_bucket_coverage=log_cov,
            has_metrics=len(obs_fracs) > 0,
            present_metric_names=sorted(metric_observed_fraction[s].keys()),
            metric_coverage=m_cov,
            has_events=len(events_by_service[s]) > 0,
            event_count=len(events_by_service[s]),
            topology_connected=(s in connected_nodes) if connected_nodes else True,
        )

    return PreparedIncident(
        incident=incident,
        services=services,
        t0_epoch=t0,
        duration_sec=duration,
        dt_sec=dt,
        time_grid=time_grid,
        baseline_end_idx=baseline_end_idx,
        baseline_end_sec=baseline_end_sec,
        logs_by_service=logs_by_service,
        events_by_service=events_by_service,
        metrics_by_service=metrics_by_service,
        metric_observed_fraction=metric_observed_fraction,
        availability=availability,
    )
