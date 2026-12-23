# StackMedic

**Explainable AI and Uncertainty-Aware Root Cause Analysis for Small Self-Hosted Applications**  
*B.Tech — Artificial Intelligence & Data Science (Final Year Project)*

StackMedic ingests logs, metrics, health checks, deployment events, and static service dependencies to rank probable root-cause services, explain every verdict with **TreeSHAP** attributions and a **time-lagged causal propagation path**, and **abstain** (`INSUFFICIENT_EVIDENCE`) with actionable verification commands whenever telemetry is incomplete or noisy.

See the complete specification blueprint in [`docs/StackMedic_SSOT.md`](docs/StackMedic_SSOT.md).

---

## Architecture: 5-Stage AI/ML Pipeline

1. **Multi-Modal Signal & Anomaly Extraction** (`backend/engine/log_miner.py`, `metric_detector.py`):
   - **Logs:** `Drain3` template mining fitted strictly on normal training baselines + `IsolationForest` burst scoring + unseen-template detection (`TPL-NEW-*`).
   - **Metrics:** `ruptures` PELT change-point detection + robust modified Z-scores on uniform resampled time grids (recording true pre-interpolation `observed_fraction`).
2. **Dynamic Causal Dependency Graph** (`backend/engine/causal_graph.py`):
   - Static dependency topology (`source -> target` means *depends on*; failure propagates `target -> source`).
   - Time-Lagged Cross-Correlation (`TLCC`) + `statsmodels` Granger causality (`ssr_ftest`, safely guarded for short series) + temporal ordering consistency.
   - **Upstream-Absorbing Personalized PageRank** so random-walk probability mass flowing upstream from symptoms absorbs at the root sink.
3. **Learning-to-Rank Root Cause Model** (`backend/engine/features.py`, `ranker.py`):
   - 13 interpretable node-level features per candidate service (`temporal_lead_sec`, `is_earliest_anomaly`, `metric_severity_max`, `log_anomaly_score`, `ppr_score`, `causal_out_weight_sum`, `causal_in_weight_sum`, `blast_radius_ratio`, `deploy_proximity_score`, `service_telemetry_completeness`, etc.).
   - `LightGBM` `LGBMRanker` (`lambdarank`, grouped by `incident_id`).
4. **Uncertainty Quantification & Two-Gate Abstention** (`backend/engine/uncertainty.py`):
   - **Gate 1 — Evidence Completeness ($E$):** detects silent upstream blind spots (missing logs + `<15%` metric coverage).
   - **Gate 2 — Calibrated Confidence ($C$) & Margin ($\Delta$):** Platt-scaling logistic calibrator fitted strictly on the validation set.
   - Outputs `INSUFFICIENT_EVIDENCE` + exact terminal verification commands instead of blindly guessing.
5. **Explainable AI (XAI) Layer** (`backend/engine/explain.py`):
   - Exact **`shap.TreeExplainer`** local attributions per candidate service.
   - Highlighted causal propagation chain (`root_cause -> propagator -> symptom`) with cited `Drain3` template IDs and metric spike timestamps.
   - Deterministic, zero-hallucination natural-language summary grounded strictly in model outputs.

---

## Quickstart (Local)

```bash
# 1. Install dependencies
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm --prefix frontend install

# 2. (Optional) Re-generate benchmark & re-train model
.venv/bin/python -m experiments.prepare_rcaeval --generate-benchmark --count 120
.venv/bin/python -m experiments.train_and_evaluate

# 3. Start FastAPI backend (SQLite zero-config by default; PostgreSQL via DATABASE_URL)
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 4. Start React + TypeScript dashboard (in another terminal)
npm --prefix frontend run dev -- --host 0.0.0.0 --port 5173
```

---

## Docker Compose Deployment (PostgreSQL)

```bash
docker compose up --build
```

## Controlled 4-Service Demo & Fault Injection

```bash
# Launch web -> api -> redis / db target stack
docker compose -f demo_app/docker-compose.yml up -d --build

# Run scripted fault scenarios for viva demos
./demo_app/faults/inject_db_crash.sh
./demo_app/faults/inject_network_delay.sh 45
./demo_app/faults/inject_cpu_stress.sh 45
./demo_app/faults/inject_missing_logs.sh
```

## Using a Real RCAEval Dataset

```bash
.venv/bin/python -m experiments.prepare_rcaeval --rcaeval-dir /path/to/RCAEval/RE2-OB --topology online_boutique
.venv/bin/python -m experiments.train_and_evaluate
```

## Verification & Quality Gates

```bash
.venv/bin/pytest -v
npm --prefix frontend run build
```

## Repository Layout

- `backend/engine/` — Shared 5-stage AI/ML pipeline (used identically by API & offline experiments)
- `backend/app/` — FastAPI routes, SQLAlchemy ORM (PostgreSQL + SQLite), Alembic config, sample seeding
- `frontend/` — React + TypeScript + Vite workbench (Vanilla CSS, interactive SVG graphs & SHAP charts)
- `experiments/` — `RCAEval` loader, multi-topology benchmark generator, training, baselines (`B0`–`B3` vs `SM`), ablations, and degradation stress tests
- `demo_app/` — 4-service target stack, fault scripts, and Docker telemetry collector
- `data/models/` — Tracked trained `stackmedic_v1.joblib` model bundle
- `data/benchmarks/` — Tracked empirical `summary.json` results
- `data/samples/` — 6 curated incident bundles seeded automatically on startup
