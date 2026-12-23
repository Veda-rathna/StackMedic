#!/usr/bin/env bash
set -euo pipefail
DURATION="${1:-45}"
echo "[StackMedic Demo] Injecting 500ms egress delay on demo-api for ${DURATION}s (requires NET_ADMIN capability)..."
docker exec --privileged demo-api tc qdisc add dev eth0 root netem delay 500ms 50ms || {
  echo "Note: install iproute2 inside demo-api or simulate via POST /api/demo/simulate/network_latency"
  exit 1
}
sleep "${DURATION}"
docker exec --privileged demo-api tc qdisc del dev eth0 root netem || true
echo "[StackMedic Demo] Network delay removed."
