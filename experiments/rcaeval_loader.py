"""Loader converting real RCAEval RE1/RE2 incident folders into canonical StackMedic IncidentBundles.

Supports standard RCAEval layouts:
    <root>/<case_dir>/
        data.csv or metrics.csv   (columns: time, <service>_<metric>)
        logs.csv or logs.jsonl    (optional)
        inject_time.txt           (optional unix epoch seconds)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from backend.engine.preprocess import format_iso_utc
from backend.engine.schemas import (
    EventRecord,
    IncidentBundle,
    LogRecord,
    MetricRecord,
    ServiceTopology,
    TopologyEdge,
)

# Standard dependency graphs (source -> target means `source` depends on `target`)
ONLINE_BOUTIQUE_TOPOLOGY = ServiceTopology(
    nodes=[
        "frontend",
        "cartservice",
        "productcatalogservice",
        "currencyservice",
        "paymentservice",
        "shippingservice",
        "emailservice",
        "checkoutservice",
        "recommendationservice",
        "adservice",
        "redis-cart",
    ],
    edges=[
        TopologyEdge(source="frontend", target="adservice", relation="grpc"),
        TopologyEdge(source="frontend", target="cartservice", relation="grpc"),
        TopologyEdge(source="frontend", target="checkoutservice", relation="grpc"),
        TopologyEdge(source="frontend", target="currencyservice", relation="grpc"),
        TopologyEdge(source="frontend", target="productcatalogservice", relation="grpc"),
        TopologyEdge(source="frontend", target="recommendationservice", relation="grpc"),
        TopologyEdge(source="frontend", target="shippingservice", relation="grpc"),
        TopologyEdge(source="cartservice", target="redis-cart", relation="redis"),
        TopologyEdge(source="checkoutservice", target="cartservice", relation="grpc"),
        TopologyEdge(source="checkoutservice", target="currencyservice", relation="grpc"),
        TopologyEdge(source="checkoutservice", target="emailservice", relation="grpc"),
        TopologyEdge(source="checkoutservice", target="paymentservice", relation="grpc"),
        TopologyEdge(source="checkoutservice", target="productcatalogservice", relation="grpc"),
        TopologyEdge(source="checkoutservice", target="shippingservice", relation="grpc"),
        TopologyEdge(source="recommendationservice", target="productcatalogservice", relation="grpc"),
    ],
)

SELF_HOSTED_TOPOLOGY = ServiceTopology(
    nodes=["web", "api", "worker", "redis", "db"],
    edges=[
        TopologyEdge(source="web", target="api", relation="http_calls"),
        TopologyEdge(source="api", target="redis", relation="cache_lookup"),
        TopologyEdge(source="api", target="db", relation="sql_queries"),
        TopologyEdge(source="worker", target="redis", relation="queue_pop"),
        TopologyEdge(source="worker", target="db", relation="sql_queries"),
    ],
)

KNOWN_TOPOLOGIES: dict[str, ServiceTopology] = {
    "online_boutique": ONLINE_BOUTIQUE_TOPOLOGY,
    "self_hosted": SELF_HOSTED_TOPOLOGY,
}

_METRIC_NAME_MAP = {
    "cpu": "cpu_pct",
    "mem": "mem_pct",
    "latency": "latency_ms",
    "error": "error_rate",
    "disk": "disk_io_pct",
    "socket": "conn_pool_pct",
}


def load_rcaeval_directory(
    rcaeval_dir: str | Path,
    topology_name: str = "online_boutique",
    max_incidents: int | None = None,
) -> list[IncidentBundle]:
    """Scan an RCAEval RE1/RE2 dataset directory and normalize into IncidentBundles."""
    root = Path(rcaeval_dir)
    if not root.exists():
        raise FileNotFoundError(f"RCAEval directory not found: {root}")

    topology = KNOWN_TOPOLOGIES.get(topology_name, ONLINE_BOUTIQUE_TOPOLOGY)
    known_services = set(topology.nodes)
    bundles: list[IncidentBundle] = []

    metric_files = sorted(list(root.rglob("data.csv")) + list(root.rglob("metrics.csv")))
    for m_file in metric_files:
        if max_incidents is not None and len(bundles) >= max_incidents:
            break
        case_dir = m_file.parent
        # RCAEval convention: parent folder often named `<service>_<fault>`
        parent_name = case_dir.parent.name
        root_guess: str | None = None
        fault_guess: str | None = None
        if "_" in parent_name:
            parts = parent_name.rsplit("_", 1)
            if parts[0] in known_services:
                root_guess, fault_guess = parts[0], parts[1]

        df = pd.read_csv(m_file)
        if "time" not in df.columns or len(df) < 10:
            continue
        df = df.sort_values("time").reset_index(drop=True)
        t_vals = df["time"].astype(float).to_numpy()
        t0, t1 = float(t_vals[0]), float(t_vals[-1])

        metrics: list[MetricRecord] = []
        for col in df.columns:
            if col == "time":
                continue
            svc_match = next((s for s in sorted(known_services, key=len, reverse=True) if col.startswith(s + "_")), None)
            if svc_match is None:
                continue
            raw_metric = col[len(svc_match) + 1 :].lower()
            norm_metric = next((v for k, v in _METRIC_NAME_MAP.items() if k in raw_metric), raw_metric)
            for t_sec, val in zip(t_vals, df[col].to_numpy()):
                if pd.notna(val):
                    metrics.append(
                        MetricRecord(
                            timestamp=format_iso_utc(float(t_sec)),
                            service=svc_match,
                            metric_name=norm_metric,
                            value=float(val),
                        )
                    )

        logs: list[LogRecord] = []
        log_csv = case_dir / "logs.csv"
        log_jsonl = case_dir / "logs.jsonl"
        if log_csv.exists():
            ldf = pd.read_csv(log_csv)
            for _, row in ldf.head(5000).iterrows():
                ts_raw = row.get("timestamp") or row.get("time") or t0
                ts = format_iso_utc(float(ts_raw)) if isinstance(ts_raw, (int, float)) else str(ts_raw)
                svc = str(row.get("service") or row.get("container_name") or "")
                if svc in known_services:
                    msg = str(row.get("message") or row.get("log") or "")
                    lv = "ERROR" if re.search(r"error|fail|exception|timeout|refused", msg, re.I) else "INFO"
                    logs.append(LogRecord(timestamp=ts, service=svc, level=lv, message=msg))
        elif log_jsonl.exists():
            for line in log_jsonl.read_text(encoding="utf-8").splitlines()[:5000]:
                if not line.strip():
                    continue
                obj = json.loads(line)
                svc = str(obj.get("service", ""))
                if svc in known_services:
                    logs.append(
                        LogRecord(
                            timestamp=str(obj.get("timestamp", format_iso_utc(t0))),
                            service=svc,
                            level=str(obj.get("level", "INFO")),
                            message=str(obj.get("message", "")),
                        )
                    )

        events: list[EventRecord] = []
        inj_file = case_dir / "inject_time.txt"
        if inj_file.exists():
            try:
                inj_ts = float(inj_file.read_text().strip())
                events.append(
                    EventRecord(
                        timestamp=format_iso_utc(inj_ts),
                        service=root_guess or topology.nodes[0],
                        event_type="config_change",
                        details="RCAEval fault injection timestamp marker",
                    )
                )
            except ValueError:
                pass

        inc_id = f"rcaeval-{parent_name}-{case_dir.name}"
        bundles.append(
            IncidentBundle(
                incident_id=inc_id,
                title=f"RCAEval {parent_name} ({case_dir.name})",
                source="rcaeval",
                start_time=format_iso_utc(t0),
                end_time=format_iso_utc(t1),
                topology=topology,
                logs=logs,
                metrics=metrics,
                events=events,
                root_cause_service=root_guess,
                fault_type=fault_guess,
            )
        )

    return bundles
