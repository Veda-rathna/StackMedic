"""Collect Docker Compose logs & health signals and submit them to StackMedic backend API."""

from __future__ import annotations

import argparse
import re
import subprocess
from datetime import datetime, timedelta, timezone

import httpx

SERVICES = ["web", "api", "redis", "db"]
TOPOLOGY = {
    "nodes": SERVICES,
    "edges": [
        {"source": "web", "target": "api", "relation": "http_calls"},
        {"source": "api", "target": "redis", "relation": "cache_lookup"},
        {"source": "api", "target": "db", "relation": "sql_queries"},
    ],
}


def collect_logs(service: str, since: str) -> list[dict[str, str]]:
    cmd = ["docker", "logs", "--timestamps", "--since", since, f"demo-{service}"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    lines = (proc.stdout + "\n" + proc.stderr).splitlines()
    records = []
    for line in lines:
        if not line.strip():
            continue
        parts = line.split(" ", 1)
        if len(parts) != 2:
            continue
        ts, msg = parts
        level = "ERROR" if re.search(r"error|fatal|502|timeout|refused", msg, re.I) else "INFO"
        records.append({"timestamp": ts[:19] + "Z", "service": service, "level": level, "message": msg[:300]})
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--since", default="5m")
    parser.add_argument("--title", default="Live Docker Compose Incident")
    parser.add_argument("--drop-service", action="append", default=[])
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=3)
    logs = []
    for svc in SERVICES:
        if svc in args.drop_service:
            continue
        logs.extend(collect_logs(svc, args.since))

    payload = {
        "incident_id": f"docker-{int(now.timestamp())}",
        "title": args.title,
        "source": "docker_demo",
        "start_time": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end_time": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "topology": TOPOLOGY,
        "logs": logs,
        "metrics": [],
        "events": [],
    }
    resp = httpx.post(f"{args.api_url}/api/incidents", json=payload, timeout=30.0)
    resp.raise_for_status()
    data = resp.json()
    diag = data.get("diagnosis", {})
    print(f"Submitted incident {data['id']} -> status={diag.get('status')} confidence={diag.get('calibrated_confidence')}")


if __name__ == "__main__":
    main()
