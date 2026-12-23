"""Minimal FastAPI target service emitting structured logs for StackMedic demo."""

from __future__ import annotations

import logging
import os
import socket
import time

from fastapi import FastAPI, HTTPException

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s api %(message)s",
)
logger = logging.getLogger("demo-api")

DB_HOST = os.getenv("DB_HOST", "db")
REDIS_HOST = os.getenv("REDIS_HOST", "redis")

app = FastAPI(title="StackMedic Demo Target API")


def _tcp_probe(host: str, port: int, timeout: float = 1.5) -> float:
    t0 = time.perf_counter()
    with socket.create_connection((host, port), timeout=timeout):
        return (time.perf_counter() - t0) * 1000.0


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/orders")
def list_orders() -> dict[str, object]:
    t0 = time.perf_counter()
    try:
        redis_ms = _tcp_probe(REDIS_HOST, 6379, timeout=1.0)
    except OSError as exc:
        logger.error("Upstream RPC timeout calling redis: %s", exc)
        raise HTTPException(status_code=502, detail="redis unreachable") from exc

    try:
        db_ms = _tcp_probe(DB_HOST, 5432, timeout=1.5)
    except OSError as exc:
        logger.error("Upstream RPC timeout calling db: %s", exc)
        raise HTTPException(status_code=502, detail="db unreachable") from exc

    total_ms = (time.perf_counter() - t0) * 1000.0
    logger.info("Processed request status=200 db=%.1fms redis=%.1fms total=%.1fms", db_ms, redis_ms, total_ms)
    return {"orders": [{"id": 101, "status": "shipped"}], "latency_ms": round(total_ms, 2)}
