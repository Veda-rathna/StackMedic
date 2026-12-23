#!/usr/bin/env bash
set -euo pipefail
DURATION="${1:-45}"
echo "[StackMedic Demo] Saturating CPU inside demo-api for ${DURATION}s..."
docker exec demo-api python3 -c "
import multiprocessing, time
end = time.time() + ${DURATION}
def burn():
    while time.time() < end:
        _ = sum(i * i for i in range(10000))
procs = [multiprocessing.Process(target=burn) for _ in range(2)]
[p.start() for p in procs]
[p.join() for p in procs]
"
echo "[StackMedic Demo] CPU stress finished."
