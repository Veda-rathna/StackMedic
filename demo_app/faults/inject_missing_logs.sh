#!/usr/bin/env bash
set -euo pipefail
echo "[StackMedic Demo] Collecting incident while omitting db logs/metrics to demonstrate abstention gate..."
python3 "$(dirname "$0")/../collect_incident.py" --drop-service db --title "Missing DB Telemetry (Live Abstention Demo)"
