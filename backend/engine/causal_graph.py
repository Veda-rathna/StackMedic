"""Stage 2: Dynamic causal dependency graph, TLCC, Granger causality, and upstream-absorbing PPR."""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import networkx as nx
import numpy as np
from statsmodels.tsa.stattools import grangercausalitytests

from backend.engine.log_miner import LogServiceSummary
from backend.engine.metric_detector import MetricServiceSummary
from backend.engine.preprocess import PreparedIncident, format_iso_utc
from backend.engine.schemas import CausalEdgeWeight, CausalNodeSummary, CausalPathNode, EvidenceItem


@dataclass
class CausalGraphResult:
    static_graph: nx.DiGraph  # source -> target means source depends on target
    prop_graph: nx.DiGraph  # source -> target means failure propagates dependency -> caller
    nodes: dict[str, CausalNodeSummary]
    edges: list[CausalEdgeWeight]
    anomaly_series: dict[str, np.ndarray]
    event_evidence: list[EvidenceItem]
    health_onset_sec: dict[str, float | None]
    deploy_proximity_score: dict[str, float]


def _align_log_buckets_to_grid(
    bucket_scores: np.ndarray,
    bucket_sec: float,
    time_grid: np.ndarray,
) -> np.ndarray:
    out = np.zeros(len(time_grid), dtype=float)
    n_b = len(bucket_scores)
    if n_b == 0:
        return out
    for i, t in enumerate(time_grid):
        b = int(np.clip(t // bucket_sec, 0, n_b - 1))
        out[i] = float(bucket_scores[b])
    return out


def _compute_tlcc(x_u: np.ndarray, x_v: np.ndarray, max_lag: int) -> float:
    """Maximum non-negative correlation corr(x_u(t), x_v(t + lag)) for lag in [0, max_lag]."""
    if len(x_u) < 8 or float(np.std(x_u)) < 1e-6 or float(np.std(x_v)) < 1e-6:
        return 0.0
    best = 0.0
    for lag in range(0, min(max_lag, len(x_u) // 3) + 1):
        a = x_u if lag == 0 else x_u[:-lag]
        b = x_v if lag == 0 else x_v[lag:]
        if len(a) < 5 or float(np.std(a)) < 1e-6 or float(np.std(b)) < 1e-6:
            continue
        corr = float(np.corrcoef(a, b)[0, 1])
        if np.isfinite(corr) and corr > best:
            best = corr
    return float(np.clip(best, 0.0, 1.0))


def _compute_granger(x_u: np.ndarray, x_v: np.ndarray) -> tuple[float | None, float]:
    """Test whether dependency `x_u` Granger-causes dependent `x_v`.

    NOTE: statsmodels expects columns ordered as [effect/target, cause], i.e. [x_v, x_u].
    Returns (min_p_value_or_None, granger_score_0_to_1).
    """
    n = len(x_u)
    if n < 25:
        return None, 0.0
    if float(np.std(x_u)) < 1e-5 or float(np.std(x_v)) < 1e-5:
        return None, 0.0
    corr0 = float(np.corrcoef(x_u, x_v)[0, 1])
    if not np.isfinite(corr0) or abs(corr0) > 0.9995:
        return None, 0.0
    maxlag = max(1, min(3, n // 10))
    # Tiny jitter avoids singular matrices on flat step plateaus
    rng = np.random.default_rng(42)
    xu_j = x_u + rng.normal(0.0, 1e-4, size=n)
    xv_j = x_v + rng.normal(0.0, 1e-4, size=n)
    data = np.column_stack([xv_j, xu_j])
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = grangercausalitytests(data, maxlag=maxlag, verbose=False)
        pvals = [float(res[lag][0]["ssr_ftest"][1]) for lag in range(1, maxlag + 1)]
        pvals = [p for p in pvals if np.isfinite(p)]
        if not pvals:
            return None, 0.0
        min_p = min(pvals)
        return min_p, float(np.clip(1.0 - min_p, 0.0, 1.0))
    except Exception:
        return None, 0.0


def build_dynamic_causal_graph(
    prepared: PreparedIncident,
    log_summaries: dict[str, LogServiceSummary],
    metric_summaries: dict[str, MetricServiceSummary],
    use_dynamic_weights: bool = True,
    bucket_sec: float = 10.0,
) -> CausalGraphResult:
    """Build static + propagation graphs, edge causality weights, and upstream-absorbing PPR."""
    g_static = nx.DiGraph()
    g_prop = nx.DiGraph()
    for s in prepared.services:
        g_static.add_node(s)
        g_prop.add_node(s)

    seen_edges: set[tuple[str, str]] = set()
    for edge in prepared.incident.topology.edges:
        if edge.source in g_static and edge.target in g_static and edge.source != edge.target:
            if (edge.source, edge.target) in seen_edges:
                continue
            seen_edges.add((edge.source, edge.target))
            g_static.add_edge(edge.source, edge.target, relation=edge.relation)
            # Reversed edge: failure flows from dependency (target) -> caller (source)
            g_prop.add_edge(edge.target, edge.source, relation=edge.relation)

    # Extract health_fail onset and deploy/restart/oom proximity from events
    health_onset_sec: dict[str, float | None] = {s: None for s in prepared.services}
    deploy_proximity: dict[str, float] = {s: 0.0 for s in prepared.services}
    event_evidence: list[EvidenceItem] = []

    for s in prepared.services:
        h_times: list[float] = []
        d_times: list[float] = []
        for te in prepared.events_by_service[s]:
            et = te.record.event_type.lower()
            if et in {"health_fail", "oom_kill", "crash"} and te.rel_sec >= prepared.baseline_end_sec - 5.0:
                h_times.append(max(0.0, te.rel_sec))
                event_evidence.append(
                    EvidenceItem(
                        service=s,
                        timestamp=te.record.timestamp,
                        rel_sec=round(te.rel_sec, 2),
                        evidence_type="health_fail",
                        severity=4.0 if et in {"oom_kill", "crash"} else 3.2,
                        snippet=f"[{et.upper()}] {te.record.details or 'Service health check failed'}",
                    )
                )
            elif et in {"deploy", "restart", "config_change"}:
                d_times.append(te.rel_sec)
                event_evidence.append(
                    EvidenceItem(
                        service=s,
                        timestamp=te.record.timestamp,
                        rel_sec=round(te.rel_sec, 2),
                        evidence_type="deploy",
                        severity=2.0,
                        snippet=f"[{et.upper()}] {te.record.details or 'Recent deployment/restart recorded'}",
                    )
                )
        if h_times:
            health_onset_sec[s] = round(min(h_times), 2)
        if d_times:
            # Prefer deployment/restart closest to and before the failure window
            ref_t = prepared.baseline_end_sec + 15.0
            delta_sec = min(abs(ref_t - dt) for dt in d_times)
            deploy_proximity[s] = round(float(1.0 / (1.0 + delta_sec / 120.0)), 4)

    # Build combined per-service anomaly intensity series and unified onset
    anomaly_series: dict[str, np.ndarray] = {}
    earliest_onset: dict[str, float | None] = {}
    anomaly_intensity: dict[str, float] = {}

    for s in prepared.services:
        l_sum = log_summaries[s]
        m_sum = metric_summaries[s]
        log_grid = _align_log_buckets_to_grid(l_sum.bucket_scores, bucket_sec, prepared.time_grid)
        # Scale metric z-scores and log burst intensities onto comparable axis
        series = np.maximum(0.0, m_sum.z_series_max) + 0.9 * np.maximum(0.0, log_grid)
        anomaly_series[s] = series

        candidates: list[float] = []
        if m_sum.metric_onset_sec is not None:
            candidates.append(m_sum.metric_onset_sec)
        if l_sum.log_onset_sec is not None:
            candidates.append(l_sum.log_onset_sec)
        if health_onset_sec[s] is not None:
            candidates.append(health_onset_sec[s])

        earliest_onset[s] = round(min(candidates), 2) if candidates else None
        raw_int = (
            0.55 * min(m_sum.metric_severity_max, 15.0) / 5.0
            + 0.45 * min(l_sum.log_anomaly_score, 8.0) / 2.5
            + (0.6 if health_onset_sec[s] is not None else 0.0)
        )
        # Suppress isolated tiny noise when no onset was detected
        anomaly_intensity[s] = round(float(raw_int if earliest_onset[s] is not None else raw_int * 0.15), 4)

    # Compute dynamic causal edge weights along propagation graph (u = dep, v = caller)
    max_lag_steps = max(2, int(round(30.0 / prepared.dt_sec)))
    edge_weights: list[CausalEdgeWeight] = []

    for u, v, data in g_prop.edges(data=True):
        rel = str(data.get("relation", "calls"))
        xu = anomaly_series[u]
        xv = anomaly_series[v]
        ou = earliest_onset[u]
        ov = earliest_onset[v]

        if not use_dynamic_weights:
            w = 0.65 if (ou is not None and ov is not None) else 0.35
            g_prop[u][v]["weight"] = w
            edge_weights.append(
                CausalEdgeWeight(
                    source=u,
                    target=v,
                    relation=rel,
                    weight=round(w, 4),
                    tlcc_score=0.0,
                    granger_score=0.0,
                    granger_pvalue=None,
                    order_score=0.0,
                )
            )
            continue

        tlcc = _compute_tlcc(xu, xv, max_lag=max_lag_steps)
        g_pval, g_score = _compute_granger(xu, xv)

        if ou is not None and ov is not None:
            if ou <= ov + 2.0:
                order = 1.0
            elif ou <= ov + 5.0:
                order = 0.55
            else:
                order = 0.12
            both_active = 1.0
        elif ou is not None or ov is not None:
            order = 0.20
            both_active = 0.55
        else:
            order = 0.0
            both_active = 0.25

        if g_pval is None:
            # Redistribute Granger weight to TLCC and temporal ordering when sample count is short
            raw_w = 0.18 + 0.50 * tlcc + 0.32 * order
        else:
            raw_w = 0.15 + 0.35 * tlcc + 0.25 * g_score + 0.25 * order

        w = float(np.clip(raw_w * both_active, 0.05, 1.0))
        g_prop[u][v]["weight"] = w

        edge_weights.append(
            CausalEdgeWeight(
                source=u,
                target=v,
                relation=rel,
                weight=round(w, 4),
                tlcc_score=round(tlcc, 4),
                granger_score=round(g_score, 4),
                granger_pvalue=round(g_pval, 5) if g_pval is not None else None,
                order_score=round(order, 4),
            )
        )

    # Upstream-absorbing Personalized PageRank on G_walk (caller -> dependency)
    g_walk = nx.DiGraph()
    for s in prepared.services:
        g_walk.add_node(s)

    for u, v, data in g_prop.edges(data=True):
        # u is dependency, v is caller; reverse to walk upstream from symptom v -> cause u
        ew = float(data.get("weight", 0.1))
        walk_w = ew * (0.20 + anomaly_intensity[u])
        if g_walk.has_edge(v, u):
            g_walk[v][u]["weight"] += walk_w
        else:
            g_walk.add_edge(v, u, weight=max(0.01, walk_w))

    # Sink absorption rule: anomalous nodes with no strongly anomalous earlier upstream dep absorb walk mass
    for s in prepared.services:
        upstream_deps = list(g_static.successors(s))
        active_earlier_up = [
            d
            for d in upstream_deps
            if earliest_onset[d] is not None
            and (earliest_onset[s] is None or earliest_onset[d] <= earliest_onset[s] + 2.0)
        ]
        if len(upstream_deps) == 0 or (earliest_onset[s] is not None and not active_earlier_up):
            self_w = 0.65 + 1.2 * anomaly_intensity[s]
            g_walk.add_edge(s, s, weight=max(0.1, self_w))
        elif earliest_onset[s] is not None:
            # Small self-retention so true intermediate root causes aren't fully drained
            g_walk.add_edge(s, s, weight=0.12 + 0.25 * anomaly_intensity[s])

    pers_sum = sum(anomaly_intensity.values())
    if pers_sum > 1e-6:
        personalization = {s: anomaly_intensity[s] / pers_sum for s in prepared.services}
    else:
        n_s = max(1, len(prepared.services))
        personalization = {s: 1.0 / n_s for s in prepared.services}

    try:
        ppr = nx.pagerank(g_walk, alpha=0.85, personalization=personalization, weight="weight")
    except Exception:
        ppr = personalization

    # Build node summaries (blind-spot detection happens in uncertainty.py as well)
    nodes: dict[str, CausalNodeSummary] = {}
    for s in prepared.services:
        avail = prepared.availability[s]
        nodes[s] = CausalNodeSummary(
            service=s,
            earliest_onset_sec=earliest_onset[s],
            anomaly_intensity=anomaly_intensity[s],
            ppr_score=round(float(ppr.get(s, 0.0)), 4),
            has_logs=avail.has_logs,
            has_metrics=avail.has_metrics,
            metric_coverage=round(avail.metric_coverage, 4),
            telemetry_completeness=round(avail.completeness, 4),
            is_blind_spot=(not avail.has_logs and avail.metric_coverage < 0.15),
        )

    return CausalGraphResult(
        static_graph=g_static,
        prop_graph=g_prop,
        nodes=nodes,
        edges=edge_weights,
        anomaly_series=anomaly_series,
        event_evidence=event_evidence,
        health_onset_sec=health_onset_sec,
        deploy_proximity_score=deploy_proximity,
    )


def extract_causal_path(
    root_service: str,
    causal_result: CausalGraphResult,
    prepared: PreparedIncident,
    evidence_timeline: list[EvidenceItem],
) -> tuple[list[CausalPathNode], set[tuple[str, str]]]:
    """Trace highest-weighted anomalous propagation chain from root_service to visible symptom."""
    g_prop = causal_result.prop_graph
    if root_service not in g_prop:
        return [], set()

    best_path: list[str] = [root_service]
    best_score: float = 0.0

    def dfs(curr: str, path: list[str], score: float, depth: int) -> None:
        nonlocal best_path, best_score
        if len(path) > 1 and score > best_score:
            best_score = score
            best_path = list(path)
        if depth >= 6:
            return
        for nxt in g_prop.successors(curr):
            if nxt in path:
                continue
            node = causal_result.nodes[nxt]
            ew = float(g_prop[curr][nxt].get("weight", 0.0))
            if node.earliest_onset_sec is not None or ew >= 0.45:
                step_gain = ew + 0.35 * min(node.anomaly_intensity, 3.0)
                path.append(nxt)
                dfs(nxt, path, score + step_gain, depth + 1)
                path.pop()

    dfs(root_service, [root_service], 0.0, 0)

    ev_by_service: dict[str, list[EvidenceItem]] = {}
    for ev in evidence_timeline:
        ev_by_service.setdefault(ev.service, []).append(ev)

    path_nodes: list[CausalPathNode] = []
    for idx, svc in enumerate(best_path):
        node = causal_result.nodes[svc]
        if idx == 0:
            role = "root_cause"
        elif idx == len(best_path) - 1:
            role = "symptom"
        else:
            role = "propagator"
        evs = sorted(ev_by_service.get(svc, []), key=lambda e: (-e.severity, e.rel_sec))
        top_ev = evs[0] if evs else None
        ts = format_iso_utc(prepared.t0_epoch + node.earliest_onset_sec) if node.earliest_onset_sec is not None else None
        summary = top_ev.snippet if top_ev else f"Anomalous propagation signal detected on {svc}"
        path_nodes.append(
            CausalPathNode(
                service=svc,
                onset_sec=node.earliest_onset_sec,
                timestamp=ts,
                role=role,
                summary=summary,
                template_id=top_ev.template_id if top_ev else None,
                severity=round(top_ev.severity if top_ev else node.anomaly_intensity, 2),
            )
        )

    critical_edges = {(best_path[i], best_path[i + 1]) for i in range(len(best_path) - 1)}
    return path_nodes, critical_edges
