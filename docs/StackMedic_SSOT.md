# StackMedic — Single Source of Truth (SSOT)

> **Project Title:** StackMedic: Explainable AI and Uncertainty-Aware Root Cause Analysis for Small Self-Hosted Applications  
> **Program:** B.Tech — Artificial Intelligence & Data Science (Final Year Project)  
> **Document Version:** 2.0 (Upgraded AI&DS Specification)  
> **Status:** Master Reference Blueprint  
> **Source Baseline:** Upgraded from `StackMedic_Project_Review.pptx` (First Review, October 2026)

---

## 1. Executive Summary

### 1.1 One-Line Pitch
**StackMedic** is a local-first, multi-modal Root Cause Analysis (RCA) platform that extracts log-template and metric change-point anomalies, builds a time-lagged causal service graph, ranks probable root causes using Learning-to-Rank with **SHAP** explanations, and uses calibrated uncertainty estimation to **abstain** when telemetry evidence is incomplete or noisy.

### 1.2 The Problem
Small self-hosted applications (e.g., Docker Compose stacks for labs, startups, or college portals) emit heterogeneous logs, health checks, metrics, and deployment events across multiple interdependent services. When an incident occurs:
- **Symptom propagation hides the root cause:** A database outage causes downstream API timeouts and frontend `502` errors; the visible symptom appears *after* and *far from* the original failure.
- **Telemetry is noisy and incomplete:** Real-world self-hosted stacks rarely have enterprise-grade OpenTelemetry tracing. Logs are often truncated, missing, or unaligned in time.
- **Silent guessing is dangerous:** Most existing RCA tools and naive AI models always output a top-1 culprit—even when critical evidence is missing—leading operators to restart the wrong service.

### 1.3 Why This Is a Strong AI & Data Science Project
Unlike a purely rule-based dependency-graph script, the upgraded StackMedic integrates **five distinct AI/DS pillars**:
1. **Unstructured Log Mining & Time-Series Anomaly Detection** (`Drain3` + `Isolation Forest` + Change-Point Detection)
2. **Causal Discovery on Graphs** (Static topology fused with time-lagged cross-correlation / Granger causality)
3. **Supervised Learning-to-Rank (LTR)** (`LightGBM` / `XGBoost` ranker trained on `RCAEval` incidents)
4. **Uncertainty Quantification & Selective Prediction** (Probability calibration + Evidence Completeness Score + Risk–Coverage evaluation)
5. **Explainable AI (XAI)** (`SHAP` feature attributions + causal propagation path highlighting + optional grounded local LLM summary)

---

## 2. Project Objectives, Scope & Non-Goals

### 2.1 Primary Objectives
1. **Automated Multi-Modal Diagnosis:** Ingest logs, metrics, health checks, deployment events, and service dependencies to rank candidate root-cause services (`AC@1`, `AC@3`, `AC@5`, `MRR`).
2. **Causal & Temporal Grounding:** Distinguish root causes from downstream cascade symptoms using temporal onset ordering and lagged statistical dependency.
3. **Principled Abstention:** Quantify diagnostic confidence and explicitly output `INSUFFICIENT_EVIDENCE`—along with targeted prompts specifying which missing logs or metrics to collect—when evidence is inadequate.
4. **Human-Readable Explanations:** Provide both quantitative attributions (`SHAP`) and qualitative evidence (cited timestamps, log templates, metric spikes, and the causal propagation chain).
5. **Reproducible Validation:** Benchmark quantitatively on a documented `RCAEval` subset (including synthetic missing-data and noise stress tests) and demonstrate live on a controlled Docker Compose stack.

### 2.2 In-Scope (What We Will Build)
- A local-first **Python + FastAPI** backend with an embedded diagnosis engine.
- A **React** web dashboard for uploading incidents, inspecting timelines/causal graphs, viewing SHAP explanations, and reviewing abstention warnings.
- A **PostgreSQL** database storing incident metadata, normalized evidence references, predictions, and evaluation runs.
- An offline **experimentation & benchmarking suite** (Jupyter/Python scripts) running on a curated `RCAEval` subset.
- A **controlled Docker Compose demo app** with scripted fault-injection scenarios.

### 2.3 Out-of-Scope / Non-Goals (Scope Guardrails)
- **No autonomous remediation:** StackMedic *never* automatically restarts containers, edits configs, or executes shell commands on target systems. It only recommends safe next checks.
- **No enterprise distributed tracing requirement:** We do not depend on Jaeger/Tempo or heavy eBPF agents; the system must work with logs, basic metrics, health probes, and topology configs.
- **No cloud SaaS / multi-tenant auth:** It is a single-user, local-first prototype.
- **No training a foundation model from scratch:** If an optional LLM summarizer is added, it uses a pre-trained small local model (e.g., via Ollama) strictly for post-hoc phrasing.

---

## 3. System Architecture

```mermaid
flowchart TD
    subgraph Inputs["Input Sources (Offline Dataset or Live Demo)"]
        L["Logs (raw text / JSONL)"]
        M["Metrics (CSV / time-series)"]
        H["Health & Deploy Events"]
        T["Service Topology (YAML/JSON)"]
    end

    subgraph App["StackMedic Platform (Local-First)"]
        UI["React Dashboard"]
        API["FastAPI Backend"]
        DB[("PostgreSQL (Metadata, Evidence, Results)")]
        FS[("Local File Store (Raw Telemetry)")]
    end

    subgraph Engine["5-Stage AI/ML Diagnosis Engine"]
        S1["1. Signal & Anomaly Extraction (Drain3 + Change-Point)"]
        S2["2. Dynamic Causal Graph (NetworkX + Lagged Causality)"]
        S3["3. Root-Cause Ranker (LightGBM/XGBoost LTR)"]
        S4["4. Uncertainty & Abstention Gate (Calibration + Coverage)"]
        S5["5. XAI Layer (SHAP + Causal Path + Optional LLM)"]
    end

    Inputs --> UI
    UI <--> API
    API <--> DB
    API <--> FS
    API --> S1
    S1 --> S2
    S2 --> S3
    S3 --> S4
    S4 -->|"Sufficient Evidence"| S5
    S4 -->|"Insufficient Evidence"| API
    S5 --> API
```

### Architectural Principles
- **Keep raw telemetry out of Postgres:** Large raw log and metric files stay on local disk (referenced by URI/path in PostgreSQL) to keep queries fast and backups lightweight.
- **Offline–Online Parity:** The exact same Python diagnosis pipeline module is called by the FastAPI backend *and* by the offline `RCAEval` benchmark scripts. No duplicated logic.
- **Deterministic & Reproducible:** Fixed random seeds, versioned model artifacts (`.pkl` / `.json`), and saved preprocessing configurations for every run.

---

## 4. Input Data Schema & Benchmark Strategy

### 4.1 Canonical Normalized Telemetry Schemas
Every input source (whether `RCAEval` or the Docker Compose demo) is converted into five standardized schemas before entering the diagnosis engine.

#### A. `services` (Static Dependency Topology)
```json
{
  "nodes": ["web", "api", "worker", "redis", "db"],
  "edges": [
    {"source": "web", "target": "api", "relation": "http_calls"},
    {"source": "api", "target": "db", "relation": "sql_queries"},
    {"source": "api", "target": "redis", "relation": "cache_lookup"},
    {"source": "worker", "target": "db", "relation": "sql_queries"}
  ]
}
```
*Note on edge direction:* Define and enforce one convention across the entire codebase: **`source -> target` means "`source` depends on `target`"** (so failures propagate in the reverse direction: **`target -> source`**).

#### B. `logs` (Normalized Log Records)
| Column | Type | Description |
| :--- | :--- | :--- |
| `timestamp` | `ISO-8601 UTC` | Event timestamp |
| `service` | `string` | Emitting service name |
| `level` | `enum` | `DEBUG`, `INFO`, `WARN`, `ERROR`, `FATAL` |
| `message` | `string` | Raw log message |
| `template_id` | `string` | Assigned by `Drain3` during Stage 1 |
| `is_anomalous` | `bool` | Flagged by Stage 1 anomaly detector |

#### C. `metrics` (Time-Series Metrics)
| Column | Type | Description |
| :--- | :--- | :--- |
| `timestamp` | `ISO-8601 UTC` | Sampling timestamp (aligned to uniform grid, e.g., 1s or 5s) |
| `service` | `string` | Service name |
| `metric_name` | `string` | e.g., `cpu_pct`, `mem_pct`, `latency_ms`, `error_rate` |
| `value` | `float` | Observed numeric value |

#### D. `events` (Health Checks & Deployments)
| Column | Type | Description |
| :--- | :--- | :--- |
| `timestamp` | `ISO-8601 UTC` | Event timestamp |
| `service` | `string` | Target service |
| `event_type` | `enum` | `health_fail`, `health_ok`, `deploy`, `restart`, `oom_kill` |
| `details` | `string` | Optional metadata / image tag / exit code |

#### E. `incident_metadata` (For Evaluation)
| Column | Type | Description |
| :--- | :--- | :--- |
| `incident_id` | `string` | Unique identifier |
| `start_time` / `end_time` | `ISO-8601 UTC` | Incident window bounds |
| `root_cause_service` | `string` | Ground-truth culprit (evaluation only) |
| `fault_type` | `string` | e.g., `cpu`, `mem`, `delay`, `loss`, `disk`, `socket` |

### 4.2 Benchmark Dataset: `RCAEval` Subset
- **Why `RCAEval`?** It is a well-known, peer-reviewed public benchmark for microservice Root Cause Analysis containing realistic fault-injected incidents with synchronized logs, metrics, and ground-truth labels.
- **Recommended Subset:** Start with one clean benchmark suite inside `RCAEval` (e.g., **RE1** or **RE2** — Online Boutique or Train Ticket subset with metrics + logs) so data loading is manageable within a single semester.
- **Data Split Rule (Critical for Avoiding Leakage):**
  - Split **by `incident_id`**, never by individual log lines or timestamps.
  - Recommended split: **60% Train / 20% Validation / 20% Test**, stratified by `fault_type` and `root_cause_service` where possible.
  - **Calibration** (Platt scaling / Isotonic regression) and **abstention threshold tuning** must be fit on the **Validation** set and evaluated *once* on the held-out **Test** set.

---

## 5. The 5-Stage AI/ML Diagnosis Engine

### Stage 1: Multi-Modal Signal & Anomaly Extraction
**Goal:** Convert raw, noisy logs and continuous metrics into clean, timestamped anomaly signals per service.

1. **Log Template Mining (`Drain3`):**
   - Stream/batch raw log messages through `Drain3` to mask dynamic tokens (IPs, IDs, latencies, UUIDs) and cluster messages into stable templates (e.g., `Connection refused to <*>:<*>`).
   - *Fit Drain3 template clusters strictly on baseline/training data* (or handle unseen templates gracefully by flagging them as `is_new_template = 1`, which is itself a strong anomaly feature!).
2. **Log Anomaly Scoring:**
   - Within sliding time windows (e.g., 10s), compute per-service feature vectors: template frequency delta, error/fatal ratio, new-template count, and TF-IDF cosine distance from the normal baseline window.
   - Apply **Isolation Forest** (trained on normal/pre-incident windows) or a robust **Z-score / Modified Z-score** threshold to emit anomalous log burst scores $a^{\text{log}}_{i}(t)$.
3. **Metric Change-Point Detection:**
   - Resample metrics to a uniform interval and handle small gaps via short-horizon linear interpolation (marking imputed points with a `missing_mask` so Stage 4 knows what was actually missing!).
   - Run **PELT (`ruptures`)** or rolling **EWMA / Z-score** change-point detection per `(service, metric_name)` to extract:
     - Exact anomaly **onset timestamp** $t^{\text{onset}}_{i,m}$
     - Peak standardized deviation (severity) $s_{i,m}$
4. **Output:** A unified **Incident Event Timeline** plus a per-service anomaly summary table.

### Stage 2: Dynamic Causal Dependency Graph
**Goal:** Combine *what can affect what* (static architecture) with *what actually affected what during this incident* (temporal causality).

1. **Static Base Graph ($G_{\text{static}}$):** Loaded via `NetworkX` from the topology file. Reversed so edges point along failure propagation: `callee -> caller`.
2. **Temporal Edge Weighting:** For every directed edge $(u \to v)$ in $G_{\text{static}}$ (where failure can propagate from dependency $u$ to dependent $v$):
   - Compute **Time-Lagged Cross-Correlation (TLCC)** between anomaly signal series $x_u(t)$ and $x_v(t + \tau)$ for lags $\tau \in [0, \tau_{\max}]$ (e.g., 0–30 seconds).
   - Optionally compute **Granger Causality** p-value ($p_{u \to v}$) using `statsmodels.tsa.stattools.grangercausalitytests` when the series has sufficient samples ($N \ge 30$).
   - Define the causal edge weight:
     \[w(u \to v) = \alpha \cdot \mathbb{I}[\text{edge} \in G_{\text{static}}] + \beta \cdot \max_{\tau \ge 0} |\rho_{u,v}(\tau)| + \gamma \cdot (1 - p_{u \to v})\]
     *(Constraints: $\alpha + \beta + \gamma = 1$; fallback cleanly to static + temporal-order heuristics when a service lacks enough metric samples for Granger testing.)*
3. **Graph Propagation Score:**
   - Run **Personalized PageRank (PPR)** or a **Random Walk with Restart (RWR)** on the **reversed propagation graph** (from anomalous symptom nodes *backwards* toward upstream dependencies) to compute a structural root-cause prior for every service.

### Stage 3: Learning-to-Rank Root Cause Model
**Goal:** Predict a ranked list of candidate services for each incident using a supervised ML model trained on engineered node-level features.

#### Candidate Service Feature Matrix (per `(incident_id, service)`)
| Feature Name | Category | Intuition |
| :--- | :--- | :--- |
| `temporal_lead_sec` | Temporal | Earliest anomaly onset of this service relative to the median onset of all anomalous services (earlier = more likely root cause). |
| `is_earliest_anomaly` | Temporal | Binary flag: `1` if service had the earliest detected anomaly. |
| `metric_severity_max` | Anomaly | Maximum absolute Z-score across all metrics for this service. |
| `metric_severity_mean` | Anomaly | Mean deviation across anomalous metrics. |
| `log_anomaly_score` | Anomaly | Peak `Isolation Forest` / rare-template burst score. |
| `log_error_rate_spike` | Anomaly | Ratio of error/fatal logs during incident vs baseline. |
| `new_template_count` | Anomaly | Count of previously unseen `Drain3` templates. |
| `ppr_score` | Graph | Personalized PageRank score from symptom nodes upstream. |
| `causal_out_weight_sum` | Causal | Sum of outgoing causal edge weights to *anomalous* dependents. |
| `causal_in_weight_sum` | Causal | Sum of incoming causal edge weights from *anomalous* dependencies (high = likely victim/symptom!). |
| `blast_radius_ratio` | Graph | Fraction of downstream dependents that also show anomalies. |
| `deploy_proximity_sec` | Context | Seconds since the last deployment/restart of this service (sentinel value + mask if none). |
| `service_telemetry_completeness` | Quality | Fraction of expected signal types (logs/metrics/health) actually present for this service. |

#### Model Choice
- **Primary Model:** `LightGBM` (`LGBMRanker` with `lambdarank` objective, grouped by `incident_id`) or `XGBoost` (`XGBRanker` with `rank:pairwise` / `rank:ndcg`).
- **Why GBDT Ranker over Deep Learning?** Works exceptionally well on tabular multi-modal features with limited incident counts (hundreds, not millions), trains in seconds on CPU, handles missing values natively, and integrates cleanly with exact **TreeSHAP** explanations.
- **Alternative/Comparison:** Logistic Regression or Random Forest classifier predicting `is_root_cause` with per-incident softmax normalization.

### Stage 4: Uncertainty Quantification & Selective Abstention
**Goal:** Know *when not to guess*.

Most student projects fail to distinguish between *"Model says Service A is #1 because it is truly certain"* vs *"Model says Service A is #1 because Service A was the only one with logs."* StackMedic solves this via a **two-gate abstention mechanism**:

1. **Gate 1 — Evidence Completeness Score ($E \in [0, 1]$):**
   - Measures the fraction of required telemetry present during the incident window:
     \[E = w_L \cdot c_{\text{logs}} + w_M \cdot c_{\text{metrics}} + w_H \cdot c_{\text{health}} + w_T \cdot c_{\text{topology}}\]
   - Example: If the suspected service and >50% of its immediate neighbors have **zero** logs and **zero** metrics during the incident window, $E$ drops sharply.
2. **Gate 2 — Calibrated Prediction Confidence ($C \in [0, 1]$):**
   - Convert ranker scores for each incident into probabilities via softmax, then calibrate the top-1 probability using **Platt Scaling** or **Isotonic Regression** fitted on the **Validation** set.
   - Also compute the **Top-1 to Top-2 Margin** ($\Delta = p_{(1)} - p_{(2)}$): if two services are nearly tied, diagnostic ambiguity is high.
3. **Final Decision Rule:**
   ```text
   IF (E < tau_evidence) OR (C_calibrated < tau_conf) OR (margin < tau_margin):
       STATUS = "INSUFFICIENT_EVIDENCE"
       OUTPUT = Top tentative hypotheses (clearly labeled low-confidence)
                + Actionable Missing-Evidence Checklist
   ELSE:
       STATUS = "DIAGNOSED"
       OUTPUT = Ranked Root Causes + Evidence Citations + SHAP + Causal Path
   ```
   *(All thresholds $\tau_{\text{evidence}}, \tau_{\text{conf}}, \tau_{\text{margin}}$ are tuned on the Validation set using the Risk–Coverage curve to hit a target precision, e.g., ≥85% accuracy on answered incidents.)*

4. **Actionable Missing-Evidence Prompts:**
   Instead of a vague error, StackMedic outputs specific guidance, e.g.:
   - *"No logs received for `db` between `14:02:10` and `14:03:00`."*
   - *"Missing `latency_ms` metric on edge `api -> db`; cannot distinguish network delay from DB lock."*
   - *"Check: `docker logs db --since 5m` and verify database health probe."*

### Stage 5: Explainable AI (XAI) Layer
**Goal:** Give the user verifiable *proof*, not a black-box label.

1. **SHAP Feature Attributions (`shap.TreeExplainer`):**
   - For the top-ranked service (and runner-up), compute per-feature SHAP values showing *why* it ranked #1 (e.g., `+0.42 temporal_lead_sec`, `+0.31 causal_out_weight_sum`, `+0.18 metric_severity_max`, `-0.24 causal_in_weight_sum`).
   - Display as a clean horizontal contribution chart in the React UI.
2. **Causal Propagation Path:**
   - Extract the highest-weight directed path in the dynamic causal graph from the top root cause to the primary visible symptom (e.g., `db [OOM/Stop @ 14:02:01] → api [DBConnError @ 14:02:04] → web [HTTP 502 @ 14:02:05]`).
   - Every node on the path links directly to **cited evidence records** (exact timestamp, `Drain3` template ID, raw log excerpt, metric spike value).
3. **Optional Bonus — Grounded Local LLM Summary:**
   - If time permits, pass a **strict JSON payload** (containing *only* the ranked cause, SHAP top-3 factors, causal path, and cited log snippets) to a small local LLM (e.g., `Qwen-2.5-3B` or `Llama-3.2-3B` via Ollama) to generate a 3-sentence plain-English post-mortem summary.
   - **Guardrail:** The LLM is never allowed to read raw unindexed logs or propose a service not present in the ML ranker's JSON output.

---

## 6. Evaluation Protocol & Experiment Plan

### 6.1 Baselines to Compare Against
| ID | Model / Baseline | Purpose |
| :--- | :--- | :--- |
| **B0** | Earliest Anomaly Heuristic | Tests whether simple "first error wins" is enough. |
| **B1** | Static Topology PPR (no temporal/causal) | Tests the value of dependency structure alone. |
| **B2** | Anomaly-Only Classifier (no graph/causal) | Tests whether metrics/logs alone suffice. |
| **B3** | StackMedic without Abstention | Measures raw ranking accuracy without safety gate. |
| **SM** | **StackMedic Full (Hybrid + XAI + Abstention)** | **Proposed system.** |

### 6.2 Quantitative Metrics
- **Ranking Accuracy:**
  - `AC@1`, `AC@3`, `AC@5` (Percentage of incidents where ground-truth root cause appears in top-$k$ predictions).
  - `MRR` (Mean Reciprocal Rank): $\frac{1}{N} \sum_{i=1}^{N} \frac{1}{\text{rank}_i}$.
- **Uncertainty & Calibration:**
  - `ECE` (Expected Calibration Error) — measures how well predicted confidence matches actual accuracy.
  - **Risk–Coverage Curve & AURC** (Area Under the Risk–Coverage Curve) — proves accuracy rises as coverage drops when abstaining on uncertain incidents.
  - **Selective Accuracy @ 80% / 90% Coverage.**
  - **Abstention F1** (on degraded incidents where evidence is deliberately removed).
- **Operational:**
  - Median diagnosis runtime per incident (target: **< 2–3 seconds** on CPU).

### 6.3 Required Experiments
1. **Main Benchmark Comparison:** `B0`, `B1`, `B2`, `B3`, and `SM` on the held-out `RCAEval` test split.
2. **Ablation Study:** Systematically remove one component at a time and record the drop in `AC@1` and `MRR`:
   - Remove `Drain3` log features (metrics only)
   - Remove metric change-point features (logs only)
   - Remove dynamic causal weights (static graph only)
   - Remove `temporal_lead_sec` feature
3. **Missing Data & Noise Degradation Stress Test (Headline Experiment):**
   - **Drop Telemetry:** Randomly delete **10%, 30%, and 50%** of log lines or drop entire services' telemetry.
   - **Timestamp Jitter:** Add Gaussian noise ($\sigma = 2\text{s}, 5\text{s}, 10\text{s}$) to timestamps to simulate unsynchronized clocks.
   - **Noise Log Injection:** Inject random benign/error distractor logs.
   - *Expected outcome to plot:* Ranking accuracy of baselines collapses, while **StackMedic** degrades gracefully and increases its abstention rate instead of outputting wrong guesses.

---

## 7. Software Architecture & Tech Stack

### 7.1 Technology Stack
| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Frontend** | React + Vite + Tailwind (or clean CSS) + Recharts / React Flow | Incident upload, interactive causal graph, SHAP bar chart, timeline viewer, abstention alerts |
| **Backend API** | Python 3.11+ / FastAPI / Pydantic | Input validation, orchestration, REST API, model inference |
| **Log Mining** | `drain3` | Unstructured log template extraction |
| **Time-Series** | `pandas`, `numpy`, `ruptures`, `scipy` | Resampling, PELT change-point detection, Z-score, cross-correlation |
| **Causal & Graph** | `networkx`, `statsmodels` | Dependency modeling, Personalized PageRank, Granger causality |
| **ML & Ranking** | `lightgbm` (or `xgboost`), `scikit-learn` | Learning-to-Rank, Isolation Forest, Platt/Isotonic calibration |
| **Explainability** | `shap` | TreeSHAP local attributions |
| **Optional LLM** | Ollama (`Qwen-2.5-3B` / `Llama-3.2-3B`) | Grounded post-mortem summary (optional bonus) |
| **Database** | PostgreSQL (`SQLAlchemy` + `Alembic`) | Persist incidents, evidence pointers, diagnoses, SHAP JSON, eval runs |
| **Demo & Packaging** | Docker + Docker Compose | Controlled 4-service target app + fault-injection scripts |

### 7.2 Recommended Repository Structure
```text
stackmedic/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry point
│   │   ├── config.py            # Paths, thresholds, DB URI
│   │   ├── api/                 # Route handlers (incidents, diagnosis, eval)
│   │   ├── db/                  # SQLAlchemy models & Alembic migrations
│   │   └── schemas/             # Pydantic request/response models
│   ├── engine/                  # Shared AI/ML pipeline (used by API & experiments)
│   │   ├── preprocess.py        # Normalization & alignment
│   │   ├── log_miner.py         # Drain3 + Isolation Forest
│   │   ├── metric_detector.py   # ruptures / EWMA change points
│   │   ├── causal_graph.py      # NetworkX + TLCC + Granger + PPR
│   │   ├── features.py          # Candidate service feature matrix
│   │   ├── ranker.py            # LightGBM / XGBoost LTR wrapper
│   │   ├── uncertainty.py       # Calibration + Evidence Completeness + Abstention
│   │   └── explain.py           # SHAP + Causal Path + Optional LLM summarizer
│   └── tests/                   # Unit & integration tests
├── frontend/
│   └── src/
│       ├── pages/               # Upload, Incident List, Diagnosis Detail, Benchmarks
│       └── components/          # CausalGraph, Timeline, ShapChart, EvidenceDrawer
├── experiments/
│   ├── prepare_rcaeval.py       # Download & normalize RCAEval subset
│   ├── train_ranker.py          # Train + calibrate + save artifacts
│   ├── run_baselines.py         # B0, B1, B2, B3, SM comparison
│   ├── run_degradation.py       # 10/30/50% drop, jitter & noise stress test
│   └── notebooks/               # Plots for Risk-Coverage, Ablation, SHAP
├── demo_app/
│   ├── docker-compose.yml       # web, api, redis, db + collector
│   └── faults/                  # Fault-injection scripts (db_stop, delay, cpu_stress, drop_logs)
├── data/                        # Git-ignored raw datasets & trained model artifacts
└── docs/
    └── StackMedic_SSOT.md       # This document
```

### 7.3 PostgreSQL Database Schema

```mermaid
erDiagram
    INCIDENTS ||--o{ EVIDENCE_RECORDS : contains
    INCIDENTS ||--o{ DIAGNOSIS_RUNS : analyzed_by
    DIAGNOSIS_RUNS ||--o{ CANDIDATE_SCORES : ranks

    INCIDENTS {
        uuid id PK
        string title
        string source "rcaeval | docker_demo | upload"
        timestamp start_time
        timestamp end_time
        string topology_path
        string raw_data_dir
        string ground_truth_service "nullable"
        string fault_type "nullable"
        timestamp created_at
    }

    DIAGNOSIS_RUNS {
        uuid id PK
        uuid incident_id FK
        string model_version
        string status "DIAGNOSED | INSUFFICIENT_EVIDENCE"
        float evidence_completeness
        float calibrated_confidence
        float top1_top2_margin
        jsonb missing_evidence_prompts
        jsonb causal_path
        text llm_summary "nullable"
        int runtime_ms
        timestamp created_at
    }

    CANDIDATE_SCORES {
        uuid id PK
        uuid run_id FK
        string service_name
        int rank
        float raw_score
        float calibrated_prob
        jsonb shap_values
        jsonb features_snapshot
    }

    EVIDENCE_RECORDS {
        uuid id PK
        uuid incident_id FK
        string service_name
        timestamp event_time
        string evidence_type "log_anomaly | metric_spike | health_fail | deploy"
        float severity
        string template_id "nullable"
        text snippet
    }
```

### 7.4 FastAPI REST Endpoints Contract
| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health check & loaded model version. |
| `POST` | `/api/incidents` | Upload logs, metrics, events, and topology (multipart or local path). |
| `GET` | `/api/incidents` | List all ingested incidents with latest diagnosis status. |
| `GET` | `/api/incidents/{id}` | Fetch incident metadata, timeline, and normalized topology. |
| `POST` | `/api/incidents/{id}/diagnose` | Trigger the 5-stage AI/ML diagnosis engine and persist results. |
| `GET` | `/api/incidents/{id}/diagnosis/latest` | Retrieve status, ranked candidates, SHAP JSON, causal path, cited evidence, and abstention prompts. |
| `GET` | `/api/benchmarks/summary` | Serve saved `RCAEval` baseline, ablation, and Risk–Coverage JSON metrics for the dashboard. |

### 7.5 React Dashboard Views
1. **Incident Inbox / Upload:** Create a new incident from uploaded files or one-click load a sample `RCAEval` / Docker Demo incident.
2. **Diagnosis Workbench (Core Screen):**
   - **Status Banner:** Clearly green (`DIAGNOSED — 87% Confidence`) or amber (`INSUFFICIENT EVIDENCE — Abstained`).
   - **Interactive Causal Graph:** Nodes colored by anomaly severity; highlighted directed propagation path from root cause → visible symptom.
   - **Ranked Causes Panel:** Top-$k$ services with calibrated probabilities and expandable **SHAP Waterfall/Bar Chart**.
   - **Synchronized Evidence Timeline:** Log bursts, metric spikes, and deployment markers on one time axis. Clicking a node or bar opens the **Cited Evidence Drawer**.
   - **Abstention Card:** Displays exact missing telemetry and safe manual verification commands.
3. **Evaluation & Research Tab:** Displays plots generated from the `RCAEval` experiments (Baselines bar chart, Ablation table, Risk–Coverage curve, and Degradation stress test).

---

## 8. Docker Compose Live Demo & Fault Injection Playbook

### 8.1 Target Demo Stack
A lightweight, self-contained 4-service application:
- **`web`** (Nginx / static frontend) → depends on `api`
- **`api`** (FastAPI / Flask JSON service) → depends on `db` and `redis`
- **`redis`** (cache)
- **`db`** (PostgreSQL)

### 8.2 Scripted Fault Scenarios for Final Viva
| Scenario | Injection Command / Action | Expected StackMedic Output |
| :--- | :--- | :--- |
| **1. DB Crash (Cascade)** | `docker compose stop db` while load generator runs | `DIAGNOSED`: **`db`** ranked #1 (`db → api → web`), citing connection-refused log templates + temporal lead. |
| **2. Network Latency** | `tc qdisc add dev eth0 root netem delay 500ms` on `api→db` (or simulated delay flag) | `DIAGNOSED`: **`api`/`db` link** latency change-point detected before `web` timeouts. |
| **3. Resource Exhaustion** | CPU/memory stress (`stress-ng`) inside `worker` or `api` container | `DIAGNOSED`: **`api`** ranked #1 with `metric_severity_max` as top SHAP contributor. |
| **4. Missing Logs (Abstention Demo)** | Stop/drop logs for `db` during a failure before feeding into StackMedic | **`INSUFFICIENT_EVIDENCE`**: Abstains cleanly, shows low `evidence_completeness`, requests `db` logs/health check. |

---

## 9. Development Roadmap & Milestones

| Phase | Timeline | Key Deliverables | Exit Criteria |
| :--- | :--- | :--- | :--- |
| **Phase 1: Data & Baselines** | Weeks 1–3 | Download `RCAEval` subset; write normalization scripts; implement `B0` and `B1` baselines. | Reproducible train/val/test split; `B0`/`B1` AC@1 & MRR logged. |
| **Phase 2: Signal & Causal Core** | Weeks 4–6 | Implement `Drain3`, `Isolation Forest`, `ruptures` change-point detection, `TLCC`/Granger causal graph. | Clean anomaly timelines & weighted graphs generated for all test incidents. |
| **Phase 3: ML Ranker & Abstention** | Weeks 7–9 | Build feature matrix, train `LightGBM` ranker, add Platt/Isotonic calibration, Evidence Completeness gate, and `SHAP`. | Beats `B0`/`B1`/`B2`; Risk–Coverage curve plotted on validation/test sets. |
| **Phase 4: Experiments & Stress Tests** | Weeks 10–11 | Run ablation study and 10%/30%/50% missing-data, jitter, and noise stress tests. | All tables & plots finalized for report and Review 2/Final. |
| **Phase 5: Web App Integration** | Weeks 12–14 | Connect FastAPI + PostgreSQL + React Dashboard (upload, graph, SHAP, timeline, abstention). | End-to-end diagnosis runs in browser in < 3s. |
| **Phase 6: Docker Demo & Final Report** | Weeks 15–16 | Run 4 scripted fault scenarios; record backup demo video; write thesis & viva slides. | Live demo rehearsed; backup video ready; report submitted. |

---

## 10. Suggested Team Roles (Flexible for 2–4 Members)

- **Role A — Data & Signal Pipeline Lead:** `RCAEval` preprocessing, canonical schemas, `Drain3` log mining, `ruptures` metric change-point detection.
- **Role B — ML, Causal & XAI Lead:** Dynamic causal graph (`NetworkX`/Granger), feature engineering, `LightGBM` LTR model, calibration, abstention gate, `SHAP`, ablation & degradation experiments.
- **Role C — Backend & Demo Infrastructure Lead:** FastAPI, PostgreSQL/Alembic schema, Docker Compose demo app, fault-injection scripts.
- **Role D — Frontend & Visualization Lead:** React dashboard, interactive causal graph, synchronized timeline, SHAP charts, abstention UI, documentation/slides.

*(For a 2-person team: Person 1 takes A+B; Person 2 takes C+D.)*

---

## 11. Risks, Limitations & Mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **`RCAEval` dataset size/format friction** | Delays Phase 1 | Commit to *one* clean subset (e.g., RE1/RE2) first. Validate schema on 10 incidents before scaling. |
| **Small number of training incidents (overfitting)** | Weak LTR generalization | Use shallow trees, strong regularization, grouped/stratified CV, and simple GBDT instead of deep GNNs. |
| **Clock skew across services** | Wrong `temporal_lead_sec` | Explicitly test with injected timestamp jitter ($\pm 2\text{–}10\text{s}$); ensure causal & graph features still anchor ranking. |
| **Granger causality needs long time-series** | Errors on short windows | Automatically fall back to `TLCC` + static edge + temporal-order prior when sample count $N < 30$. |
| **Live Docker demo failure during viva** | Presentation stress | Keep pre-captured incident bundles from the real Docker stack *plus* a short screen-recorded backup video. |
| **Optional LLM hallucinating causes** | Violates explainability goal | Keep LLM strictly optional; feed it *only* structured ML output JSON and prohibit inventing new service names. |

---

## 12. Viva & Review Q&A Cheat Sheet

**Q1: Where is the AI/ML contribution? Why isn't this just a script?**
> It combines unsupervised log mining (`Drain3` + `Isolation Forest`), time-series change-point detection (`ruptures`), statistical causal inference (time-lagged cross-correlation / Granger causality), supervised Learning-to-Rank (`LightGBM`), calibrated uncertainty estimation with selective abstention, and `SHAP` explainability.

**Q2: How do you handle the problem of incomplete or missing logs?**
> We compute an explicit **Evidence Completeness Score** alongside a **calibrated top-1 confidence** and **top-1/top-2 margin**. When evidence falls below validation-tuned thresholds, StackMedic outputs `INSUFFICIENT_EVIDENCE` with specific missing-telemetry prompts instead of hallucinating a wrong culprit.

**Q3: Why did you choose LightGBM/XGBoost over a Deep Learning model like a GNN?**
> Real-world incident datasets like `RCAEval` subsets contain hundreds—not millions—of labeled incidents. Gradient Boosted Trees resist overfitting on small tabular feature sets, run fast locally without GPUs, handle missing values natively, and produce exact `TreeSHAP` attributions.

**Q4: How do you ensure there is no data leakage in your evaluation?**
> We split strictly by `incident_id` (not by log row or timestamp), fit `Drain3`/scalers/calibrators only on training/validation splits, tune abstention thresholds on the validation set, and report final metrics once on the held-out test set.

**Q5: How do you prove that "Insufficient Evidence" actually helps?**
> Using a **Risk–Coverage Curve**: as StackMedic abstains on the lowest-confidence/lowest-evidence incidents, accuracy on the remaining diagnosed incidents rises monotonically. We also measure **Abstention F1** under synthetic 10%/30%/50% telemetry dropout.

---

## 13. Glossary of Key Terms

- **AC@k (Top-$k$ Accuracy):** Fraction of incidents where the true root cause appears among the top-$k$ predicted services.
- **Abstention / Selective Prediction:** A model's ability to decline making a high-risk prediction when uncertainty or missing evidence is too high.
- **Change-Point Detection (PELT):** Statistical algorithm that detects abrupt shifts in the mean/variance of a time-series metric.
- **Drain3:** Online log parsing algorithm that converts raw unstructured logs into structured event templates.
- **ECE (Expected Calibration Error):** Measures the gap between a model's stated confidence probabilities and its actual empirical accuracy.
- **Granger Causality:** Statistical test evaluating whether past values of time-series $X$ improve predictions of future values of time-series $Y$.
- **LTR (Learning-to-Rank):** Supervised ML formulation trained to optimize the ordering of candidate items per query/incident.
- **MRR (Mean Reciprocal Rank):** Average of $1 / \text{rank}$ of the ground-truth root cause across all test incidents.
- **PPR (Personalized PageRank):** Graph random-walk algorithm measuring node importance biased toward a set of seed (symptom) nodes.
- **Risk–Coverage Curve:** Plot showing error rate (risk) vs. fraction of incidents answered (coverage) as the abstention threshold varies.
- **SHAP (SHapley Additive exPlanations):** Game-theoretic method attributing each feature's exact contribution to a model's prediction.
