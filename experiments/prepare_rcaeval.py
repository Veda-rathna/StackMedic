"""Generate RCAEval-compatible multi-modal incident benchmarks and curated sample bundles.

Usage:
    python -m experiments.prepare_rcaeval --generate-benchmark
    python -m experiments.prepare_rcaeval --rcaeval-dir /path/to/RCAEval/RE2-OB
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np

from backend.engine.preprocess import format_iso_utc
from backend.engine.schemas import (
    EventRecord,
    IncidentBundle,
    LogRecord,
    MetricRecord,
    ServiceTopology,
)
from experiments.rcaeval_loader import (
    ONLINE_BOUTIQUE_TOPOLOGY,
    SELF_HOSTED_TOPOLOGY,
    load_rcaeval_directory,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
BENCH_GEN_DIR = ROOT_DIR / "data" / "rcaeval_generated"
SAMPLES_DIR = ROOT_DIR / "data" / "samples"

FAULT_TYPES = [
    "db_connection_exhaustion",
    "cpu_saturation",
    "memory_leak_oom",
    "network_latency",
    "cache_failure",
    "bad_deployment",
]

_BENIGN_LOGS = [
    "GET /healthz HTTP/1.1 200 ok latency={lat}ms",
    "Processed request id={req} status=200 duration={lat}ms",
    "Connection pool heartbeat active={act} idle={idle}",
    "Cache lookup key=item:{num} hit=true",
    "Background metrics flush complete count={num}",
]

_FAULT_LOGS: dict[str, tuple[str, str]] = {
    "db_connection_exhaustion": (
        "FATAL",
        "PostgreSQL connection pool exhausted: active=100 max=100 waiting={num} req={req}",
    ),
    "cpu_saturation": (
        "ERROR",
        "Worker thread starvation detected: run_queue={num} cpu_throttle_pct=96.4 req={req}",
    ),
    "memory_leak_oom": (
        "FATAL",
        "Heap allocation failure: RSS=3942MB limit=4096MB triggering OOM kill signal=9",
    ),
    "network_latency": (
        "ERROR",
        "Socket send timeout to peer interface eth0 rtt={lat}ms retransmits={num}",
    ),
    "cache_failure": (
        "FATAL",
        "Redis cluster READONLY / master unreachable after {num}ms retry={act}",
    ),
    "bad_deployment": (
        "ERROR",
        "Unhandled schema mismatch exception in release v2.14.{act}: missing column tenant_tier req={req}",
    ),
}

_DOWNSTREAM_LOGS = [
    "Upstream RPC timeout calling {dep}: deadline exceeded after {lat}ms req={req}",
    "HTTP 502 Bad Gateway returned to client — dependency {dep} connection refused",
    "Circuit breaker OPEN for upstream {dep} failure_rate=84.2% req={req}",
    "Failed to fetch response from {dep}: socket hang up after {lat}ms",
]


def _build_prop_graph(topology: ServiceTopology) -> nx.DiGraph:
    g = nx.DiGraph()
    for node in topology.nodes:
        g.add_node(node)
    for edge in topology.edges:
        # Reverse so edges trace failure propagation: dependency -> caller
        g.add_edge(edge.target, edge.source)
    return g


def generate_incident(
    incident_id: str,
    title: str,
    topology: ServiceTopology,
    root_service: str,
    fault_type: str,
    seed: int,
    source: str = "rcaeval_sim",
    drop_root_telemetry: bool = False,
    duration_sec: int = 180,
    dt_sec: int = 2,
    extra_noise_ratio: float = 0.0,
) -> IncidentBundle:
    """Synthesize a realistic multi-modal incident with propagation lags and benign noise."""
    rng = np.random.default_rng(seed)
    base_epoch = datetime(2026, 10, 15, 14, 0, 0, tzinfo=timezone.utc).timestamp() + (seed % 500) * 60
    t_grid = np.arange(0, duration_sec + dt_sec, dt_sec, dtype=float)
    inject_sec = float(rng.integers(58, 76))

    g_prop = _build_prop_graph(topology)
    # Compute shortest hop distance downstream from root_service
    hop_dist: dict[str, int] = {root_service: 0}
    try:
        lengths = nx.single_source_shortest_path_length(g_prop, root_service)
        hop_dist.update({k: int(v) for k, v in lengths.items()})
    except Exception:
        pass

    # Compute realistic onset delays per affected service
    onset_by_svc: dict[str, float] = {root_service: inject_sec}
    for svc, dist in hop_dist.items():
        if dist == 0:
            continue
        if dist <= 3:
            # Propagate with 4-10s lag per hop (realistically slightly noisy)
            lag = dist * float(rng.uniform(4.5, 8.5)) + float(rng.uniform(-0.8, 1.8))
            # Occasionally skip a secondary far branch so topology varies realistically
            if dist >= 3 and rng.random() < 0.25:
                continue
            onset_by_svc[svc] = round(min(duration_sec - 20.0, inject_sec + max(2.5, lag)), 2)

    # Metrics baseline profiles per service
    metrics: list[MetricRecord] = []
    logs: list[LogRecord] = []
    events: list[EventRecord] = []

    if fault_type == "bad_deployment":
        events.append(
            EventRecord(
                timestamp=format_iso_utc(base_epoch + max(5.0, inject_sec - float(rng.uniform(12.0, 26.0)))),
                service=root_service,
                event_type="deploy",
                details=f"Deployed image {root_service}:v2.14.{seed % 9 + 1} (rolling restart)",
            )
        )
    elif fault_type == "memory_leak_oom":
        events.append(
            EventRecord(
                timestamp=format_iso_utc(base_epoch + inject_sec + float(rng.uniform(4.0, 10.0))),
                service=root_service,
                event_type="oom_kill",
                details=f"Container {root_service} killed by cgroup OOM killer (exit 137)",
            )
        )
    elif fault_type in {"db_connection_exhaustion", "cache_failure"}:
        events.append(
            EventRecord(
                timestamp=format_iso_utc(base_epoch + inject_sec + float(rng.uniform(1.0, 4.0))),
                service=root_service,
                event_type="health_fail",
                details=f"Readiness probe failed on {root_service}: connection refused",
            )
        )

    # Modality realism flags:
    # - bad_deployment: log-dominant (root metrics stay near baseline on most benchmark incidents)
    # - cpu_saturation / network_latency: metric-dominant grey failure on 75% of rcaeval runs (root emits INFO only)
    suppress_root_metrics = (fault_type == "bad_deployment") and (source == "rcaeval") and (rng.random() < 0.75)
    suppress_root_error_logs = (
        (fault_type in {"cpu_saturation", "network_latency"})
        and (source == "rcaeval")
        and (rng.random() < 0.75)
    )

    for svc in topology.nodes:
        is_root = svc == root_service
        is_affected = svc in onset_by_svc
        svc_onset = onset_by_svc.get(svc, duration_sec + 100.0)
        dist = hop_dist.get(svc, 99)

        # Drop telemetry on root service when testing blind-spot abstention
        if drop_root_telemetry and is_root:
            continue

        cpu_base = float(rng.uniform(16.0, 32.0))
        mem_base = float(rng.uniform(35.0, 58.0))
        lat_base = float(rng.uniform(12.0, 28.0))
        err_base = float(rng.uniform(0.1, 0.5))

        # Slight random clock skew (+/- 1.2s) simulates self-hosted NTP drift
        clock_skew = float(rng.normal(0.0, 0.9))

        for t in t_grid:
            ts = format_iso_utc(base_epoch + t + clock_skew)
            active = t >= svc_onset
            ramp = min(1.0, max(0.0, (t - svc_onset) / 10.0)) if active else 0.0

            cpu = cpu_base + float(rng.normal(0.0, 2.2))
            mem = mem_base + float(rng.normal(0.0, 1.5))
            lat = lat_base + float(rng.normal(0.0, 2.8))
            err = err_base + abs(float(rng.normal(0.0, 0.15)))

            if active:
                if is_root:
                    if fault_type == "cpu_saturation":
                        cpu += ramp * float(rng.uniform(55.0, 68.0))
                        lat += ramp * float(rng.uniform(180.0, 360.0))
                        err += ramp * float(rng.uniform(8.0, 18.0))
                    elif fault_type == "memory_leak_oom":
                        mem += ramp * float(rng.uniform(32.0, 42.0))
                        cpu += ramp * float(rng.uniform(15.0, 25.0))
                        err += ramp * float(rng.uniform(12.0, 26.0))
                        lat += ramp * float(rng.uniform(160.0, 310.0))
                    elif fault_type == "network_latency":
                        lat += ramp * float(rng.uniform(340.0, 620.0))
                        err += ramp * float(rng.uniform(6.0, 14.0))
                    elif fault_type in {"db_connection_exhaustion", "cache_failure"}:
                        lat += ramp * float(rng.uniform(280.0, 580.0))
                        err += ramp * float(rng.uniform(18.0, 34.0))
                        cpu += ramp * float(rng.uniform(12.0, 24.0))
                    elif fault_type == "bad_deployment" and not suppress_root_metrics:
                        err += ramp * float(rng.uniform(22.0, 42.0))
                        lat += ramp * float(rng.uniform(90.0, 220.0))
                elif is_affected:
                    # Downstream retry amplification: direct callers often show LOUDER spikes than the root
                    decay = 0.85 ** max(0, dist - 1)
                    amp = float(rng.uniform(1.10, 1.35)) if dist == 1 else 1.0
                    lat += ramp * float(rng.uniform(260.0, 560.0)) * decay * amp
                    err += ramp * float(rng.uniform(20.0, 38.0)) * decay * amp
                    cpu += ramp * float(rng.uniform(6.0, 18.0)) * decay

            metrics.extend(
                [
                    MetricRecord(timestamp=ts, service=svc, metric_name="cpu_pct", value=round(float(np.clip(cpu, 1.0, 100.0)), 2)),
                    MetricRecord(timestamp=ts, service=svc, metric_name="mem_pct", value=round(float(np.clip(mem, 5.0, 100.0)), 2)),
                    MetricRecord(timestamp=ts, service=svc, metric_name="latency_ms", value=round(float(max(1.0, lat)), 2)),
                    MetricRecord(timestamp=ts, service=svc, metric_name="error_rate", value=round(float(np.clip(err, 0.0, 100.0)), 2)),
                ]
            )

        # Benign periodic logs across the whole window
        for t in range(0, duration_sec, 6):
            msg = _BENIGN_LOGS[int(rng.integers(0, len(_BENIGN_LOGS)))].format(
                lat=int(rng.integers(8, 34)),
                req=f"{int(rng.integers(10000, 99999))}",
                act=int(rng.integers(4, 18)),
                idle=int(rng.integers(12, 40)),
                num=int(rng.integers(100, 999)),
            )
            logs.append(
                LogRecord(
                    timestamp=format_iso_utc(base_epoch + t + float(rng.uniform(0.0, 4.0)) + clock_skew),
                    service=svc,
                    level="INFO",
                    message=msg,
                )
            )

        # Occasional benign WARN noise on non-root services (defeats simplistic B0 earliest-log heuristic!)
        if not is_root and rng.random() < 0.35:
            warn_t = float(rng.uniform(inject_sec - 14.0, inject_sec - 2.0))
            if warn_t > 46.0:
                logs.append(
                    LogRecord(
                        timestamp=format_iso_utc(base_epoch + warn_t),
                        service=svc,
                        level="WARN",
                        message=f"Transient retry jitter observed on worker pool id={int(rng.integers(10, 99))}",
                    )
                )

        # Occasional false-positive single ERROR blip on an unrelated service before root onset
        if not is_root and not is_affected and rng.random() < 0.14:
            blip_t = float(rng.uniform(max(48.0, inject_sec - 12.0), max(50.0, inject_sec - 2.0)))
            logs.append(
                LogRecord(
                    timestamp=format_iso_utc(base_epoch + blip_t),
                    service=svc,
                    level="ERROR",
                    message=f"Client canceled request early status=499 req={int(rng.integers(10000, 99999))}",
                )
            )

        # Fault-specific anomalous log burst
        if is_affected and not (is_root and suppress_root_error_logs):
            t_cursor = svc_onset + float(rng.uniform(0.2, 1.5))
            # Downstream callers emit slightly MORE raw lines to mimic cascade log storms
            step = 4.2 if is_root else 3.0
            upstream_deps = [e.target for e in topology.edges if e.source == svc and e.target in onset_by_svc]
            dep_name = upstream_deps[0] if upstream_deps else root_service
            while t_cursor < min(duration_sec - 2.0, svc_onset + 75.0):
                if is_root:
                    lv, tpl = _FAULT_LOGS[fault_type]
                    msg = tpl.format(
                        num=int(rng.integers(12, 95)),
                        req=f"{int(rng.integers(10000, 99999))}",
                        lat=int(rng.integers(480, 2100)),
                        act=int(rng.integers(1, 5)),
                    )
                else:
                    lv = "ERROR"
                    msg = _DOWNSTREAM_LOGS[int(rng.integers(0, len(_DOWNSTREAM_LOGS)))].format(
                        dep=dep_name,
                        lat=int(rng.integers(500, 3200)),
                        req=f"{int(rng.integers(10000, 99999))}",
                    )
                logs.append(
                    LogRecord(
                        timestamp=format_iso_utc(base_epoch + t_cursor + clock_skew),
                        service=svc,
                        level=lv,
                        message=msg,
                    )
                )
                t_cursor += float(rng.uniform(step * 0.7, step * 1.3))

        # Extra distractor noise logs for stress tests
        if extra_noise_ratio > 0.0:
            n_noise = int(round(12 * extra_noise_ratio))
            for _ in range(n_noise):
                logs.append(
                    LogRecord(
                        timestamp=format_iso_utc(base_epoch + float(rng.uniform(5.0, duration_sec - 5.0))),
                        service=svc,
                        level="ERROR" if rng.random() < 0.35 else "WARN",
                        message=f"Synthetic noisy probe warning code={int(rng.integers(100, 599))} req={int(rng.integers(1000, 9999))}",
                    )
                )

    logs.sort(key=lambda r: r.timestamp)
    metrics.sort(key=lambda r: (r.timestamp, r.service, r.metric_name))
    events.sort(key=lambda r: r.timestamp)

    return IncidentBundle(
        incident_id=incident_id,
        title=title,
        source=source,
        start_time=format_iso_utc(base_epoch),
        end_time=format_iso_utc(base_epoch + duration_sec),
        topology=topology,
        logs=logs,
        metrics=metrics,
        events=events,
        root_cause_service=root_service,
        fault_type=fault_type,
    )


DEMO_SCENARIOS: dict[str, dict[str, Any]] = {
    "db_crash": {
        "title": "PostgreSQL Connection Pool Exhaustion — API 502 Cascade",
        "topology": SELF_HOSTED_TOPOLOGY,
        "root_service": "db",
        "fault_type": "db_connection_exhaustion",
        "drop_root_telemetry": False,
        "description": "Primary database hits max_connections=100, propagating connection timeouts to API, Worker, and Web gateway.",
    },
    "network_latency": {
        "title": "Redis Primary Unreachable — Cache Failover Backpressure",
        "topology": SELF_HOSTED_TOPOLOGY,
        "root_service": "redis",
        "fault_type": "cache_failure",
        "drop_root_telemetry": False,
        "description": "Redis cluster stops responding, triggering elevated latency, retries, and circuit-breaker opens across API and Worker.",
    },
    "cpu_exhaustion": {
        "title": "API Service CPU Throttling & Thread Starvation",
        "topology": SELF_HOSTED_TOPOLOGY,
        "root_service": "api",
        "fault_type": "cpu_saturation",
        "drop_root_telemetry": False,
        "description": "Unbounded compute loop saturates API container CPU limits, increasing p99 response latency on the Web tier.",
    },
    "missing_logs_abstention": {
        "title": "API Gateway 502 Surge (Missing Database Telemetry)",
        "topology": SELF_HOSTED_TOPOLOGY,
        "root_service": "db",
        "fault_type": "db_connection_exhaustion",
        "drop_root_telemetry": True,
        "description": "Database fails while its log and metric exporter is offline; verifies StackMedic abstains instead of blaming API.",
    },
}


def generate_demo_scenario(scenario_key: str, seed: int | None = None) -> IncidentBundle:
    if scenario_key not in DEMO_SCENARIOS:
        raise KeyError(f"Unknown scenario '{scenario_key}'. Expected one of {list(DEMO_SCENARIOS.keys())}")
    cfg = DEMO_SCENARIOS[scenario_key]
    eff_seed = seed if seed is not None else int(datetime.now(timezone.utc).timestamp() * 1000) % 100000
    return generate_incident(
        incident_id=f"sim-{scenario_key}-{eff_seed}",
        title=cfg["title"],
        topology=cfg["topology"],
        root_service=cfg["root_service"],
        fault_type=cfg["fault_type"],
        seed=eff_seed,
        source="docker_demo",
        drop_root_telemetry=cfg["drop_root_telemetry"],
    )


def generate_benchmark_and_samples(n_incidents: int = 120, seed: int = 2026) -> None:
    BENCH_GEN_DIR.mkdir(parents=True, exist_ok=True)
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    # Remove old generated files for clean reproducibility
    for old in BENCH_GEN_DIR.glob("*.json"):
        old.unlink()
    for old in SAMPLES_DIR.glob("*.json"):
        old.unlink()

    rng = np.random.default_rng(seed)

    # Candidate roots with rich propagation behavior across both topologies
    sh_candidates = [
        ("db", "db_connection_exhaustion"),
        ("db", "memory_leak_oom"),
        ("db", "network_latency"),
        ("redis", "cache_failure"),
        ("redis", "network_latency"),
        ("api", "cpu_saturation"),
        ("api", "bad_deployment"),
        ("worker", "memory_leak_oom"),
        ("web", "bad_deployment"),
    ]
    ob_candidates = [
        ("redis-cart", "cache_failure"),
        ("redis-cart", "memory_leak_oom"),
        ("cartservice", "db_connection_exhaustion"),
        ("cartservice", "bad_deployment"),
        ("productcatalogservice", "cpu_saturation"),
        ("productcatalogservice", "network_latency"),
        ("paymentservice", "network_latency"),
        ("checkoutservice", "bad_deployment"),
        ("currencyservice", "cpu_saturation"),
        ("shippingservice", "network_latency"),
        ("adservice", "memory_leak_oom"),
    ]

    for i in range(n_incidents):
        use_ob = (i % 2 == 0)
        if use_ob:
            topo = ONLINE_BOUTIQUE_TOPOLOGY
            topo_tag = "ob"
            root_svc, fault = ob_candidates[i % len(ob_candidates)]
        else:
            topo = SELF_HOSTED_TOPOLOGY
            topo_tag = "sh"
            root_svc, fault = sh_candidates[i % len(sh_candidates)]

        inc = generate_incident(
            incident_id=f"rcaeval-{topo_tag}-{i:03d}",
            title=f"[{'Online Boutique' if use_ob else 'Self-Hosted'}] {root_svc} — {fault.replace('_', ' ')}",
            topology=topo,
            root_service=root_svc,
            fault_type=fault,
            seed=int(seed + i * 17 + rng.integers(0, 7)),
            source="rcaeval",
        )
        (BENCH_GEN_DIR / f"{inc.incident_id}.json").write_text(
            inc.model_dump_json(), encoding="utf-8"
        )

    # Save 6 curated sample bundles for instant UI seeding
    samples = [
        generate_incident(
            incident_id="sample-db-crash",
            title="PostgreSQL Connection Pool Exhaustion — Checkout API 502s",
            topology=SELF_HOSTED_TOPOLOGY,
            root_service="db",
            fault_type="db_connection_exhaustion",
            seed=101,
            source="docker_demo",
        ),
        generate_incident(
            incident_id="sample-missing-db-logs",
            title="API Gateway 502 Surge (Missing Database Telemetry)",
            topology=SELF_HOSTED_TOPOLOGY,
            root_service="db",
            fault_type="db_connection_exhaustion",
            seed=102,
            source="docker_demo",
            drop_root_telemetry=True,
        ),
        generate_incident(
            incident_id="sample-redis-cache",
            title="Redis Primary Unreachable — API & Worker Backpressure",
            topology=SELF_HOSTED_TOPOLOGY,
            root_service="redis",
            fault_type="cache_failure",
            seed=103,
            source="docker_demo",
        ),
        generate_incident(
            incident_id="sample-api-deploy",
            title="API Release v2.14.5 Schema Mismatch Regression",
            topology=SELF_HOSTED_TOPOLOGY,
            root_service="api",
            fault_type="bad_deployment",
            seed=104,
            source="docker_demo",
        ),
        generate_incident(
            incident_id="sample-ob-redis-checkout",
            title="Online Boutique — Cart Cache Network Latency Cascade",
            topology=ONLINE_BOUTIQUE_TOPOLOGY,
            root_service="redis-cart",
            fault_type="network_latency",
            seed=105,
            source="rcaeval",
        ),
        generate_incident(
            incident_id="sample-ob-catalog-cpu",
            title="Online Boutique — Product Catalog CPU Throttling",
            topology=ONLINE_BOUTIQUE_TOPOLOGY,
            root_service="productcatalogservice",
            fault_type="cpu_saturation",
            seed=106,
            source="rcaeval",
        ),
    ]
    for s_inc in samples:
        (SAMPLES_DIR / f"{s_inc.incident_id}.json").write_text(
            s_inc.model_dump_json(), encoding="utf-8"
        )

    print(f"Generated {n_incidents} benchmark incidents -> {BENCH_GEN_DIR}")
    print(f"Generated {len(samples)} sample incidents -> {SAMPLES_DIR}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare RCAEval incidents for StackMedic.")
    parser.add_argument("--generate-benchmark", action="store_true", help="Generate 120-incident RCAEval-compatible benchmark + 6 samples.")
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--rcaeval-dir", type=str, default=None, help="Path to local RCAEval RE1/RE2 folder.")
    parser.add_argument("--topology", type=str, default="online_boutique")
    args = parser.parse_args()

    if args.rcaeval_dir:
        bundles = load_rcaeval_directory(args.rcaeval_dir, topology_name=args.topology)
        BENCH_GEN_DIR.mkdir(parents=True, exist_ok=True)
        for b in bundles:
            (BENCH_GEN_DIR / f"{b.incident_id}.json").write_text(b.model_dump_json(), encoding="utf-8")
        print(f"Converted {len(bundles)} real RCAEval incidents -> {BENCH_GEN_DIR}")
        return

    if args.generate_benchmark:
        generate_benchmark_and_samples(n_incidents=args.count)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
