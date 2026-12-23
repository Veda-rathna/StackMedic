# StackMedic

**Explainable AI & Uncertainty-Aware Root Cause Analysis for Small Self-Hosted Applications**

![Python 3.12](https://img.shields.io/badge/Python-3.12-0f766e?style=flat-square)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-0f172a?style=flat-square)
![React + TypeScript](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-1d4ed8?style=flat-square)
![LightGBM + TreeSHAP](https://img.shields.io/badge/ML-LightGBM%20%2B%20TreeSHAP-b45309?style=flat-square)
![Docker Compose](https://img.shields.io/badge/Deploy-Docker%20Compose-334155?style=flat-square)

StackMedic is a local-first SRE incident intelligence workbench that ingests multi-modal telemetry (logs, metrics, health probes, deployment events, and service dependencies), identifies probable root causes via a **5-stage hybrid AI/ML pipeline**, explains every verdict with exact **TreeSHAP** attributions and a **time-lagged causal propagation graph**, and **abstains safely** (`INSUFFICIENT_EVIDENCE`) with copyable read-only verification commands whenever upstream telemetry is missing or ambiguous.

Designed and built as a **B.Tech Artificial Intelligence & Data Science** final-year project — see the full design blueprint in [`docs/StackMedic_SSOT.md`](docs/StackMedic_SSOT.md).

---

## Why StackMedic?

- **Distinguishes root causes from loud cascade symptoms:** Downstream API gateways and frontends often emit *more* errors and higher latency spikes than the failing database or cache underneath them. StackMedic models dependency propagation explicitly via time-lagged causality and upstream-absorbing Personalized PageRank.
- **Refuses to guess when blind spots occur:** Unlike conventional RCA models that blindly output a top-1 culprit even when collector logs are dropped, StackMedic enforces a **two-gate abstention check** (Evidence Completeness + Platt-Calibrated Confidence & Margin) and generates targeted shell checks.
- **Actionable, zero-hallucination explainability:** Every verdict pairs exact `shap.TreeExplainer` feature contributions, synchronized `Drain3` log templates, `ruptures` PELT metric change-point charts, and a deterministic grounded summary — without relying on unverified LLM guesses.
- **Offline–online parity:** The exact same Python engine (`backend/engine/`) powers both the live FastAPI backend and the reproducible `RCAEval`-compatible training, ablation, and stress-test suite.

---

## System Architecture

```mermaid
flowchart TD
    subgraph Sources["Telemetry Inputs"]
        L["Logs (raw / JSONL)"]
        M["Metrics (CPU, Mem, Latency, Error %)"]
        E["Health Probes & Deploys"]
        T["Service Dependency Graph"]
    end

    subgraph Engine["5-Stage AI/ML Diagnosis Engine (backend/engine)"]
        S1["1. Signal Extraction (Drain3 + IsolationForest & PELT Z-score)"]
        S2["2. Dynamic Causal Graph (TLCC + Granger + Upstream PPR)"]
        S3["3. Root-Cause Ranker (LightGBM LambdaRank, 13 features)"]
        S4["4. Uncertainty Gate (Platt Calibration + Blind-Spot Completeness)"]
        S5["5. Explainability (Exact TreeSHAP + Causal Chain + Summary)"]
    end

    subgraph Platform["Local-First StackMedic Platform"]
        API["FastAPI REST API"]
        DB[("PostgreSQL 16 / SQLite")]
        UI["React + TypeScript SRE Console"]
    end

    Sources --> API
    API --> S1 --> S2 --> S3 --> S4
    S4 -->|"Sufficient Evidence"| S5
    S4 -->|"Blind Spot / Ambiguity"| API
    S5 --> API
    API <--> DB
    UI <--> API
```

---

## The 5-Stage AI/ML Pipeline

| Stage | Module | Technique | Purpose |
| :--- | :--- | :--- | :--- |
| **0. Align** | `backend/engine/preprocess.py` | Uniform UTC time-grid resampling | Aligns logs, metrics, and events; records true pre-interpolation `observed_fraction` |
| **1A. Logs** | `backend/engine/log_miner.py` | `Drain3` + `IsolationForest` | Learns normal templates strictly on training baselines; detects unseen templates (`TPL-NEW-*`) and sustained error bursts |
| **1B. Metrics** | `backend/engine/metric_detector.py` | `ruptures` PELT + Modified Z-score | Extracts exact metric onset timestamps and true unclipped peak values per service |
| **2. Causality** | `backend/engine/causal_graph.py` | `NetworkX` + TLCC + Granger + PPR | Reverses dependency edges (`callee → caller`), weights edges via lagged cross-correlation and guarded `statsmodels` Granger tests, and absorbs random walks at root sinks |
| **3. Ranking** | `backend/engine/features.py`, `ranker.py` | `LightGBM` `LGBMRanker` (`lambdarank`) | Ranks candidates per `incident_id` across 13 temporal, anomaly, graph, causal, deploy, and telemetry-quality features |
| **4. Uncertainty** | `backend/engine/uncertainty.py` | Platt calibration + Blind-Spot Gate | Measures Evidence Completeness ($E$), calibrated confidence ($C$), and Top-1/Top-2 margin ($\Delta$); computes `ECE` and Risk–Coverage `AURC` |
| **5. XAI** | `backend/engine/explain.py` | `shap.TreeExplainer` + Hop Chain | Emits exact per-candidate feature attributions, longest weighted anomalous propagation path, and grounded summary text |

---

## SRE Incident Console UI

Built with **React 19 + TypeScript + Vite** and pure **Vanilla CSS** (no Tailwind runtime, zero charting peer-dependency bloat):

1. **Incidents Workspace (`Incidents`):**
   - **Incident Queue Sidebar:** Live summary counters (`Total`, `Diagnosed`, `Abstained`), clearable search, status segmentation, and source/fault badges.
   - **Verdict Header & Uncertainty Gauges:** Inline formatted service tokens, threshold tick markers on `Calibrated Confidence`, `Evidence Completeness`, and `Top-1/Top-2 Margin`, plus **Export Postmortem (`.md`)**, **Re-run Diagnosis**, and **Delete** controls.
   - **SRE Abstention Runbook:** Triggered automatically on missing upstream telemetry, listing blind-spot diagnostics and copyable read-only terminal verification commands.
   - **Dynamic Causal Propagation Graph:** Auto-layered interactive SVG with service-type glyphs, selection halo, edge causality weights, and cascade hop lag pills (`db +64s → api +70s (+6s lag) → web +80s`).
   - **Ranked Root Causes & TreeSHAP Drivers:** Candidate probability bars paired with diverging horizontal local feature attributions.
   - **Service Telemetry Inspector:** 4 synchronized SVG time-series charts (`Latency`, `Error Rate`, `CPU`, `Memory`) per service with shaded baseline windows, dashed median lines, vertical PELT onset markers, quick service-switcher pills, and explicit collector blind-spot empty states.
   - **Synchronized Evidence Timeline & Signal Log:** Multi-service swimlane SVG timeline paired with a searchable, filterable evidence table (`Drain3` template IDs, metric spikes, health/OOM, deployments).

2. **Ingest & Chaos Lab (`Ingest & Chaos Lab`):**
   - **4 One-Click Chaos Scenarios:** `PostgreSQL Connection Pool Exhaustion`, `Redis Primary Unreachable`, `API CPU Throttling`, and `API 502 Surge (Missing Database Telemetry)` testing blind-spot abstention.
   - **Custom Telemetry Bundle Ingestion:** Drag-and-drop `.json` file upload, quick-fill preset templates, live schema validation badge, and one-click ingestion + diagnosis.

3. **Model & Benchmarks Observatory (`Model & Benchmarks`):**
   - Displays held-out `RCAEval`-compatible test metrics, Baseline Comparison table & bars (`B0`–`B3` vs `SM`), Risk–Coverage curve (`AURC`), Missing Telemetry (`0% → 50%`) dropout chart & `Abstention F1`, Timestamp Jitter (`±10s`) + Distractor Noise table, Ablation Study, and global LightGBM Gain feature importances.

---

## Empirical Evaluation (`data/benchmarks/summary.json`)

Evaluated on a strict **incident-level stratified split** (`72 train / 24 validation / 24 held-out test` across **Online Boutique (11 svc)** and **Self-Hosted Stack (5 svc)**, spanning 6 fault modes with downstream retry amplification and modality-specific grey failures):

- **Baseline Comparison (`n = 24` test):**
  - `B0` Earliest Anomaly Heuristic — `AC@1 = 20.8%`, `MRR = 0.470`
  - `B1` Static Topology PPR — `AC@1 = 16.7%`, `MRR = 0.459`
  - `B2` Anomaly-Only RandomForest — `AC@1 = 100.0%` *(see note below)*
  - `B3` StackMedic LTR (no abstention) — `AC@1 = 100.0%`, `ECE = 0.0101`
  - **`SM` StackMedic Full (+ abstention)** — **`AC@1 = 100.0%`**, **`AURC = 0.0056`** (clean + 30% dropout curve)

- **Missing Telemetry Dropout Stress Test (`0% → 50%`):**

| Dropout | `B0` Earliest | `SM` Raw `AC@1` | **`SM` Selective `AC@1`** | Abstain Rate | `Abstention F1` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `0%` | 20.8% | 100.0% | **100.0%** | 0.0% | **1.000** |
| `10%` | 16.7% | 87.5% | **100.0%** | 12.5% | **1.000** |
| `30%` | 16.7% | 79.2% | **100.0%** | 29.2% | **1.000** |
| `50%` | 16.7% | 66.7% | **100.0%** | 45.8% | **1.000** |

- **Timestamp Jitter (`σ`) & Distractor Error Log Noise:** At `±6s` jitter + `+20%` distractor logs, `B0` scores `20.8%` while `SM` maintains **`100.0%` selective `AC@1`** (`12.5%` abstained). At `±10s` jitter + `+20%` noise logs, `SM` holds **`95.5%` selective `AC@1`** (`8.3%` abstained).

> **Benchmark Transparency Note:** On the clean synthetic suite, `B2` and individual feature ablations also achieve `100%` because synthetic fault signatures remain strongly separable when telemetry is complete. Supply a real downloaded **`RCAEval` RE1/RE2** dataset (commands below) to measure non-saturated ablation deltas on production microservice traces.

---

## Quickstart (Local Development)

```bash
git clone https://github.com/Veda-rathna/StackMedic.git
cd StackMedic

# 1. Install backend & frontend dependencies
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm --prefix frontend install

# 2. Start FastAPI backend (SQLite zero-config by default; PostgreSQL via DATABASE_URL)
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 3. Start React + TypeScript SRE console (in a second terminal)
npm --prefix frontend run dev -- --host 0.0.0.0 --port 5173
```

Open `http://localhost:5173` in your browser. Six curated incidents seed automatically on first startup.

### Docker Compose (with PostgreSQL 16)

```bash
docker compose up --build
```

### Live 4-Service Chaos Demo Stack

```bash
# Start target stack: web (Nginx) -> api (FastAPI) -> redis + db (PostgreSQL)
docker compose -f demo_app/docker-compose.yml up -d --build

# Inject controlled failures & collect real Docker logs into StackMedic
./demo_app/faults/inject_db_crash.sh
./demo_app/faults/inject_network_delay.sh 45
./demo_app/faults/inject_cpu_stress.sh 45
./demo_app/faults/inject_missing_logs.sh
```

### Training on a Real `RCAEval` Dataset

```bash
.venv/bin/python -m experiments.prepare_rcaeval --rcaeval-dir /path/to/RCAEval/RE2-OB --topology online_boutique
.venv/bin/python -m experiments.train_and_evaluate
```

---

## REST API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Engine readiness, active `model_version`, DB dialect, and incident count |
| `GET` | `/api/incidents` | List stored incidents with latest verdict, lead service, and confidence |
| `POST` | `/api/incidents` | Ingest a canonical `IncidentBundle` JSON (`?auto_diagnose=true`) |
| `GET` | `/api/incidents/{id}` | Retrieve incident metadata, topology, and latest diagnosis run |
| `POST` | `/api/incidents/{id}/diagnose` | Re-execute the 5-stage AI/ML pipeline and persist a new run |
| `GET` | `/api/incidents/{id}/diagnosis/latest` | Fetch latest rankings, TreeSHAP values, causal graph, and evidence |
| `GET` | `/api/incidents/{id}/telemetry` | Fetch resampled per-service metric arrays, baseline medians, and PELT onsets |
| `GET` | `/api/incidents/{id}/export.md` | Download structured SRE Postmortem Markdown report |
| `DELETE` | `/api/incidents/{id}` | Delete an incident and its uploaded file (protects tracked sample bundles) |
| `GET` | `/api/demo/scenarios` | List Chaos Lab fault-injection scenarios |
| `POST` | `/api/demo/simulate/{scenario_key}` | Generate, persist, and diagnose a live fault scenario |
| `GET` | `/api/benchmarks/summary` | Serve empirical `summary.json` baseline, ablation, and stress-test data |

---

## Verification & Quality Gates

```bash
.venv/bin/pytest -v
npm --prefix frontend run build
```

## Repository Structure

```text
StackMedic/
├── backend/
│   ├── engine/          # Shared 5-stage AI/ML pipeline (Drain3, PELT, causal graph, LightGBM, SHAP)
│   ├── app/             # FastAPI routes, SQLAlchemy ORM (PostgreSQL/SQLite), Alembic, postmortem export
│   └── tests/           # End-to-end pytest suite (engine, onset monotonicity, abstention, REST API)
├── frontend/
│   └── src/components/  # React + TS SRE console (Vanilla CSS, SVG causal map, metrics, SHAP, timeline)
├── experiments/         # RCAEval loader, multi-topology generator, training, baselines & stress tests
├── demo_app/            # 4-service target stack, fault scripts, and Docker log collector
├── data/
│   ├── models/          # Tracked stackmedic_v1.joblib bundle
│   ├── benchmarks/      # Tracked empirical summary.json metrics
│   └── samples/         # 6 curated incidents auto-seeded on startup
├── docs/                # StackMedic Single Source of Truth (SSOT) specification
├── docker-compose.yml   # Full-stack deployment with PostgreSQL 16
└── Makefile             # Convenience targets (install, benchmark, test, up, demo-up)
```
