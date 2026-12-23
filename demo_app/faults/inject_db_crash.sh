#!/usr/bin/env bash
set -euo pipefail
echo "[StackMedic Demo] Stopping database container (cascade failure)..."
docker compose -f "$(dirname "$0")/../docker-compose.yml" stop db
echo "Run demo_app/collect_incident.py after ~30s of load, then restore with: docker compose -f demo_app/docker-compose.yml start db"
