"""Backend configuration via environment variables."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"

DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{(DATA_DIR / 'stackmedic.db').as_posix()}",
)
MODEL_PATH: Path = Path(os.getenv("STACKMEDIC_MODEL_PATH", str(DATA_DIR / "models" / "stackmedic_v1.joblib")))
BENCHMARK_SUMMARY_PATH: Path = Path(
    os.getenv("STACKMEDIC_BENCHMARK_PATH", str(DATA_DIR / "benchmarks" / "summary.json"))
)
SAMPLES_DIR: Path = DATA_DIR / "samples"
UPLOADS_DIR: Path = DATA_DIR / "uploads"
