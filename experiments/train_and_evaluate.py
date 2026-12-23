"""Train StackMedic ranker, calibrate uncertainty, run baselines, ablations, and stress tests.

Outputs:
    data/models/stackmedic_v1.joblib
    data/benchmarks/summary.json
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split

from backend.engine.causal_graph import build_dynamic_causal_graph
from backend.engine.features import FEATURE_COLUMNS, build_feature_dataframe
from backend.engine.log_miner import DrainLogAnalyzer
from backend.engine.metric_detector import detect_metric_anomalies
from backend.engine.pipeline import StackMedicEngine
from backend.engine.preprocess import format_iso_utc, parse_iso_utc, prepare_incident
from backend.engine.ranker import StackMedicRanker
from backend.engine.schemas import IncidentBundle, LogRecord
from backend.engine.uncertainty import (
    AbstentionThresholds,
    compute_ece,
    compute_evidence_completeness,
    compute_risk_coverage,
    evaluate_abstention_gate,
    extract_confidence_features,
    softmax_scores,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
BENCH_GEN_DIR = ROOT_DIR / "data" / "rcaeval_generated"
MODEL_OUT = ROOT_DIR / "data" / "models" / "stackmedic_v1.joblib"
SUMMARY_OUT = ROOT_DIR / "data" / "benchmarks" / "summary.json"


def load_generated_incidents() -> list[IncidentBundle]:
    files = sorted(BENCH_GEN_DIR.glob("*.json"))
    if not files:
        raise FileNotFoundError(
            f"No benchmark incidents found in {BENCH_GEN_DIR}. Run `python -m experiments.prepare_rcaeval --generate-benchmark` first."
        )
    return [IncidentBundle.model_validate_json(f.read_text(encoding="utf-8")) for f in files]


def extract_features_batch(
    incidents: list[IncidentBundle],
    log_analyzer: DrainLogAnalyzer,
    use_dynamic_weights: bool = True,
) -> tuple[pd.DataFrame, dict[str, tuple[Any, Any]]]:
    frames: list[pd.DataFrame] = []
    contexts: dict[str, tuple[Any, Any]] = {}
    for inc in incidents:
        prep = prepare_incident(inc)
        l_sum = log_analyzer.analyze(prep)
        m_sum = detect_metric_anomalies(prep)
        c_res = build_dynamic_causal_graph(prep, l_sum, m_sum, use_dynamic_weights=use_dynamic_weights)
        df = build_feature_dataframe(prep, l_sum, m_sum, c_res)
        frames.append(df)
        contexts[inc.incident_id] = (prep, c_res)
    return pd.concat(frames, ignore_index=True), contexts


def _ranking_metrics(
    ranked_lists: list[tuple[str, list[str]]],
) -> dict[str, float]:
    """ranked_lists: [(ground_truth_service, [pred_1, pred_2, ...]), ...]"""
    n = len(ranked_lists)
    if n == 0:
        return {"ac1": 0.0, "ac3": 0.0, "ac5": 0.0, "mrr": 0.0}
    ac1 = ac3 = ac5 = 0
    mrr_sum = 0.0
    for gt, preds in ranked_lists:
        if gt in preds:
            rank = preds.index(gt) + 1
            if rank == 1:
                ac1 += 1
            if rank <= 3:
                ac3 += 1
            if rank <= 5:
                ac5 += 1
            mrr_sum += 1.0 / rank
    return {
        "ac1": round(ac1 / n, 4),
        "ac3": round(ac3 / n, 4),
        "ac5": round(ac5 / n, 4),
        "mrr": round(mrr_sum / n, 4),
    }


def _baseline_b0_earliest(contexts: dict[str, tuple[Any, Any]], incidents: list[IncidentBundle]) -> list[tuple[str, list[str]]]:
    """B0: Earliest raw anomaly timestamp wins."""
    out: list[tuple[str, list[str]]] = []
    for inc in incidents:
        prep, c_res = contexts[inc.incident_id]
        scored = []
        for s in prep.services:
            onset = c_res.nodes[s].earliest_onset_sec
            scored.append((s, onset if onset is not None else 1e9))
        scored.sort(key=lambda x: x[1])
        out.append((inc.root_cause_service or "", [s for s, _ in scored]))
    return out


def _baseline_b1_static_ppr(incidents: list[IncidentBundle]) -> list[tuple[str, list[str]]]:
    """B1: Static topology-only Personalized PageRank (uniform seeds, no temporal/causal weights)."""
    out: list[tuple[str, list[str]]] = []
    for inc in incidents:
        g_walk = nx.DiGraph()
        for s in inc.topology.nodes:
            g_walk.add_node(s)
        for e in inc.topology.edges:
            # Walk upstream caller -> dependency
            g_walk.add_edge(e.source, e.target, weight=1.0)
        for s in inc.topology.nodes:
            if g_walk.out_degree(s) == 0:
                g_walk.add_edge(s, s, weight=1.0)
        pr = nx.pagerank(g_walk, alpha=0.85, weight="weight")
        preds = [s for s, _ in sorted(pr.items(), key=lambda kv: -kv[1])]
        out.append((inc.root_cause_service or "", preds))
    return out


def degrade_incident(
    inc: IncidentBundle,
    drop_rate: float = 0.0,
    jitter_sec: float = 0.0,
    noise_log_ratio: float = 0.0,
    drop_root_probability: float = 0.0,
    seed: int = 42,
) -> IncidentBundle:
    """Apply synthetic missing telemetry, timestamp jitter, and distractor error logs."""
    rng = np.random.default_rng(seed)
    t0 = parse_iso_utc(inc.start_time)
    t1 = parse_iso_utc(inc.end_time)

    # Optionally simulate full service-level collector blackout on root cause
    blind_service: str | None = None
    if drop_root_probability > 0 and rng.random() < drop_root_probability and inc.root_cause_service:
        blind_service = inc.root_cause_service

    logs = []
    for log in inc.logs:
        if blind_service and log.service == blind_service:
            continue
        if drop_rate > 0 and rng.random() < drop_rate:
            continue
        ts = log.timestamp
        if jitter_sec > 0:
            shifted = np.clip(parse_iso_utc(ts) + float(rng.normal(0.0, jitter_sec)), t0, t1)
            ts = format_iso_utc(float(shifted))
        logs.append(log.model_copy(update={"timestamp": ts}))

    metrics = []
    for m in inc.metrics:
        if blind_service and m.service == blind_service:
            continue
        if drop_rate > 0 and rng.random() < drop_rate:
            continue
        ts = m.timestamp
        if jitter_sec > 0:
            shifted = np.clip(parse_iso_utc(ts) + float(rng.normal(0.0, jitter_sec)), t0, t1)
            ts = format_iso_utc(float(shifted))
        metrics.append(m.model_copy(update={"timestamp": ts}))

    if noise_log_ratio > 0:
        n_noise = max(4, int(round(len(inc.logs) * noise_log_ratio)))
        for _ in range(n_noise):
            svc = str(rng.choice(inc.topology.nodes))
            if blind_service and svc == blind_service:
                continue
            ts = format_iso_utc(float(rng.uniform(t0 + 2.0, t1 - 2.0)))
            logs.append(
                LogRecord(
                    timestamp=ts,
                    service=svc,
                    level="ERROR" if rng.random() < 0.45 else "WARN",
                    message=f"Noisy gateway probe error code={int(rng.integers(500, 505))} id={int(rng.integers(1000, 9999))}",
                )
            )

    logs.sort(key=lambda r: r.timestamp)
    metrics.sort(key=lambda r: (r.timestamp, r.service, r.metric_name))
    return inc.model_copy(
        update={
            "incident_id": f"{inc.incident_id}-deg-{int(drop_rate*100)}-{int(jitter_sec)}",
            "logs": logs,
            "metrics": metrics,
        }
    )


def _eval_ranker_df(
    ranker: StackMedicRanker,
    df: pd.DataFrame,
    incidents: list[IncidentBundle],
    contexts: dict[str, tuple[Any, Any]] | None = None,
) -> dict[str, Any]:
    ranked_lists: list[tuple[str, list[str]]] = []
    y_top1: list[int] = []
    confs: list[float] = []
    trusts: list[float] = []
    statuses: list[str] = []
    e_scores: list[float] = []
    for inc in incidents:
        sub = df[df["incident_id"] == inc.incident_id].reset_index(drop=True)
        if sub.empty:
            continue
        raw, probs = ranker.predict_probs(sub)
        order = np.argsort(-raw)
        preds = [str(sub.iloc[i]["service"]) for i in order]
        gt = inc.root_cause_service or ""
        correct = 1 if (preds and preds[0] == gt) else 0
        ranked_lists.append((gt, preds))
        y_top1.append(correct)

        xc = extract_confidence_features(probs, raw)
        cal_p = ranker.calibrator.predict_proba_top1(xc)
        margin = float(probs[order[0]] - probs[order[1]]) if len(order) > 1 else 1.0
        confs.append(cal_p)

        if contexts is not None:
            prep, c_res = contexts[inc.incident_id]
            e_score, base_r, _ = compute_evidence_completeness(prep, c_res, top_service=preds[0])
            status, _ = evaluate_abstention_gate(e_score, cal_p, margin, base_r, ranker.thresholds)
        else:
            e_score = 1.0
            status = "DIAGNOSED"
        e_scores.append(e_score)
        statuses.append(status)
        trusts.append(0.55 * cal_p + 0.45 * e_score)

    rm = _ranking_metrics(ranked_lists)
    ece = compute_ece(np.array(y_top1), np.array(confs))
    rc_curve, aurc = compute_risk_coverage(np.array(y_top1), np.array(trusts))

    answered = [y for y, st in zip(y_top1, statuses) if st == "DIAGNOSED"]
    coverage = len(answered) / max(1, len(y_top1))
    sel_acc = float(np.mean(answered)) if answered else 0.0

    return {
        **rm,
        "ece": ece,
        "aurc": aurc,
        "coverage": round(coverage, 4),
        "selective_ac1": round(sel_acc, 4),
        "abstain_rate": round(1.0 - coverage, 4),
        "mean_completeness": round(float(np.mean(e_scores)), 4) if e_scores else 0.0,
        "rc_curve": rc_curve,
    }


def _train_and_eval_ablation(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    test_incidents: list[IncidentBundle],
    drop_cols: list[str],
    name: str,
) -> dict[str, Any]:
    cols = [c for c in FEATURE_COLUMNS if c not in drop_cols]
    model = StackMedicRanker(model_version=f"ablation-{name}")
    model.fit(train_df, feature_columns=cols)
    res = _eval_ranker_df(model, test_df, test_incidents, contexts=None)
    return {
        "variant": name,
        "removed_features": drop_cols,
        "ac1": res["ac1"],
        "ac3": res["ac3"],
        "mrr": res["mrr"],
    }


def main() -> None:
    print("Loading benchmark incidents...")
    incidents = load_generated_incidents()
    labels_strat = [f"{inc.source}:{inc.fault_type}" for inc in incidents]

    # Strict incident-level 60 / 20 / 20 stratified split
    train_inc, temp_inc = train_test_split(
        incidents, test_size=0.40, random_state=42, stratify=labels_strat
    )
    temp_strat = [f"{inc.source}:{inc.fault_type}" for inc in temp_inc]
    val_inc, test_inc = train_test_split(
        temp_inc, test_size=0.50, random_state=42, stratify=temp_strat
    )
    print(f"Split: train={len(train_inc)}, val={len(val_inc)}, test={len(test_inc)}")

    # Stage 1A: Fit Drain3 + IsolationForest strictly on Train baselines
    log_analyzer = DrainLogAnalyzer(random_state=42)
    log_analyzer.fit(train_inc)

    print("Extracting multi-modal features...")
    train_df, _ = extract_features_batch(train_inc, log_analyzer, use_dynamic_weights=True)
    val_df, val_ctx = extract_features_batch(val_inc, log_analyzer, use_dynamic_weights=True)
    test_df, test_ctx = extract_features_batch(test_inc, log_analyzer, use_dynamic_weights=True)

    # Train StackMedic LightGBM LambdaRanker
    ranker = StackMedicRanker(model_version="stackmedic-lgbm-v1.0", random_state=42)
    ranker.log_analyzer = log_analyzer
    ranker.fit(train_df, feature_columns=FEATURE_COLUMNS)

    # Calibrate top-1 confidence on Validation (+ lightly noisy validation copies for negative calibration examples)
    val_deg_inc = [
        degrade_incident(inc, drop_rate=0.45, jitter_sec=6.0, noise_log_ratio=0.18, seed=900 + i)
        for i, inc in enumerate(val_inc)
    ]
    val_deg_df, _ = extract_features_batch(val_deg_inc, log_analyzer, use_dynamic_weights=True)

    X_conf_rows: list[np.ndarray] = []
    y_conf_rows: list[int] = []
    for sub_df, sub_incs in [(val_df, val_inc), (val_deg_df, val_deg_inc)]:
        for inc in sub_incs:
            sub = sub_df[sub_df["incident_id"] == inc.incident_id].reset_index(drop=True)
            if sub.empty:
                continue
            raw, probs = ranker.predict_probs(sub)
            top_svc = str(sub.iloc[int(np.argmax(raw))]["service"])
            X_conf_rows.append(extract_confidence_features(probs, raw))
            y_conf_rows.append(1 if top_svc == inc.root_cause_service else 0)

    ranker.calibrator.fit(np.vstack(X_conf_rows), np.array(y_conf_rows))
    ranker.thresholds = AbstentionThresholds(tau_evidence=0.58, tau_conf=0.48, tau_margin=0.12)

    MODEL_OUT.parent.mkdir(parents=True, exist_ok=True)
    ranker.save(MODEL_OUT)
    print(f"Saved trained model artifact -> {MODEL_OUT}")

    # --- Evaluate Baselines on held-out Test set ---
    print("Evaluating baselines B0, B1, B2, B3, SM on held-out test set...")
    b0 = _ranking_metrics(_baseline_b0_earliest(test_ctx, test_inc))
    b1 = _ranking_metrics(_baseline_b1_static_ppr(test_inc))

    # B2: Anomaly-only RandomForest (no graph, no causal weights, no temporal lead)
    b2_cols = ["metric_severity_max", "metric_severity_mean", "log_anomaly_score", "log_error_rate_spike", "new_template_count"]
    b2_clf = RandomForestClassifier(n_estimators=120, max_depth=6, random_state=42)
    b2_clf.fit(train_df[b2_cols].astype(float), train_df["label"].astype(int))
    b2_lists: list[tuple[str, list[str]]] = []
    for inc in test_inc:
        sub = test_df[test_df["incident_id"] == inc.incident_id].reset_index(drop=True)
        probs = b2_clf.predict_proba(sub[b2_cols].astype(float))[:, 1]
        preds = [str(sub.iloc[i]["service"]) for i in np.argsort(-probs)]
        b2_lists.append((inc.root_cause_service or "", preds))
    b2 = _ranking_metrics(b2_lists)

    b3 = _eval_ranker_df(ranker, test_df, test_inc, contexts=None)
    sm = _eval_ranker_df(ranker, test_df, test_inc, contexts=test_ctx)

    # Measure median end-to-end diagnosis runtime via full StackMedicEngine (including TreeSHAP)
    engine = StackMedicEngine.from_artifact(MODEL_OUT)
    runtimes: list[int] = []
    for inc in test_inc:
        t0 = time.perf_counter()
        _ = engine.diagnose(inc)
        runtimes.append(int(round((time.perf_counter() - t0) * 1000.0)))
    median_runtime_ms = int(np.median(runtimes))

    # Feature importances (global LightGBM gain)
    gain_imp = ranker.model.booster_.feature_importance(importance_type="gain")  # type: ignore[union-attr]
    total_gain = max(1e-6, float(np.sum(gain_imp)))
    feature_importance = sorted(
        [
            {"feature": col, "importance": round(float(val / total_gain), 4)}
            for col, val in zip(FEATURE_COLUMNS, gain_imp)
        ],
        key=lambda d: -d["importance"],
    )

    # --- Ablation Study ---
    print("Running ablation study...")
    static_test_df, _ = extract_features_batch(test_inc, log_analyzer, use_dynamic_weights=False)
    static_train_df, _ = extract_features_batch(train_inc, log_analyzer, use_dynamic_weights=False)
    ablation_static = _train_and_eval_ablation(
        static_train_df,
        static_test_df,
        test_inc,
        drop_cols=["causal_out_weight_sum", "causal_in_weight_sum"],
        name="w/o Dynamic Causal Graph Weights",
    )
    ablations = [
        {"variant": "StackMedic Full (13 features)", "removed_features": [], "ac1": b3["ac1"], "ac3": b3["ac3"], "mrr": b3["mrr"]},
        _train_and_eval_ablation(train_df, test_df, test_inc, ["log_anomaly_score", "log_error_rate_spike", "new_template_count"], "w/o Log Mining (Drain3)"),
        _train_and_eval_ablation(train_df, test_df, test_inc, ["metric_severity_max", "metric_severity_mean"], "w/o Metric Change-Points (PELT)"),
        ablation_static,
        _train_and_eval_ablation(train_df, test_df, test_inc, ["temporal_lead_sec", "is_earliest_anomaly"], "w/o Temporal Lead Features"),
    ]

    # --- Degradation & Noise Stress Tests ---
    print("Running missing-data, jitter, and distractor noise stress tests...")
    degradation_results: list[dict[str, Any]] = []
    for drop_pct in [0.0, 0.10, 0.30, 0.50]:
        blind_prob = 0.0 if drop_pct == 0.0 else min(0.55, drop_pct * 0.9)
        deg_incs = [
            degrade_incident(inc, drop_rate=drop_pct, drop_root_probability=blind_prob, seed=3000 + int(drop_pct * 100) + i)
            for i, inc in enumerate(test_inc)
        ]
        deg_df, deg_ctx = extract_features_batch(deg_incs, log_analyzer, use_dynamic_weights=True)
        res_sm = _eval_ranker_df(ranker, deg_df, deg_incs, contexts=deg_ctx)
        res_b0 = _ranking_metrics(_baseline_b0_earliest(deg_ctx, deg_incs))

        # Abstention F1: should abstain when root service collector was blinded
        tp = fp = fn = 0
        for inc_orig, inc_deg in zip(test_inc, deg_incs):
            prep, c_res = deg_ctx[inc_deg.incident_id]
            sub = deg_df[deg_df["incident_id"] == inc_deg.incident_id].reset_index(drop=True)
            raw, probs = ranker.predict_probs(sub)
            order = np.argsort(-raw)
            top_svc = str(sub.iloc[order[0]]["service"])
            cal_p = ranker.calibrator.predict_proba_top1(extract_confidence_features(probs, raw))
            margin = float(probs[order[0]] - probs[order[1]]) if len(order) > 1 else 1.0
            e_sc, br, _ = compute_evidence_completeness(prep, c_res, top_service=top_svc)
            status, _ = evaluate_abstention_gate(e_sc, cal_p, margin, br, ranker.thresholds)
            pred_abs = status == "INSUFFICIENT_EVIDENCE"
            should_abs = (not prep.availability[inc_orig.root_cause_service].has_logs and prep.availability[inc_orig.root_cause_service].metric_coverage < 0.15) if inc_orig.root_cause_service in prep.availability else False
            if pred_abs and should_abs:
                tp += 1
            elif pred_abs and not should_abs:
                fp += 1
            elif not pred_abs and should_abs:
                fn += 1
        prec = tp / max(1, tp + fp)
        rec = tp / max(1, tp + fn)
        abs_f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else (1.0 if drop_pct == 0.0 else 0.0)

        degradation_results.append(
            {
                "drop_pct": int(round(drop_pct * 100)),
                "b0_ac1": res_b0["ac1"],
                "raw_sm_ac1": res_sm["ac1"],
                "selective_ac1": res_sm["selective_ac1"],
                "abstain_rate": res_sm["abstain_rate"],
                "abstention_f1": round(abs_f1, 4),
            }
        )

    jitter_results: list[dict[str, Any]] = []
    for jit in [0.0, 3.0, 6.0, 10.0]:
        j_incs = [
            degrade_incident(inc, jitter_sec=jit, noise_log_ratio=(0.20 if jit >= 6.0 else 0.0), seed=5000 + int(jit) + i)
            for i, inc in enumerate(test_inc)
        ]
        j_df, j_ctx = extract_features_batch(j_incs, log_analyzer, use_dynamic_weights=True)
        res_sm = _eval_ranker_df(ranker, j_df, j_incs, contexts=j_ctx)
        res_b0 = _ranking_metrics(_baseline_b0_earliest(j_ctx, j_incs))
        jitter_results.append(
            {
                "jitter_sec": int(jit),
                "noise_logs_pct": 20 if jit >= 6.0 else 0,
                "b0_ac1": res_b0["ac1"],
                "raw_sm_ac1": res_sm["ac1"],
                "selective_ac1": res_sm["selective_ac1"],
                "abstain_rate": res_sm["abstain_rate"],
            }
        )

    # Combined Risk-Coverage curve over clean test + 30% degraded test (better granularity for plot)
    combo_incs = test_inc + [
        degrade_incident(inc, drop_rate=0.30, jitter_sec=4.0, drop_root_probability=0.35, seed=7000 + i)
        for i, inc in enumerate(test_inc)
    ]
    combo_df, combo_ctx = extract_features_batch(combo_incs, log_analyzer, use_dynamic_weights=True)
    combo_eval = _eval_ranker_df(ranker, combo_df, combo_incs, contexts=combo_ctx)

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_version": ranker.model_version,
        "dataset": {
            "name": "RCAEval-Compatible Multi-Topology Suite (Online Boutique + Self-Hosted)",
            "total_incidents": len(incidents),
            "train_count": len(train_inc),
            "val_count": len(val_inc),
            "test_count": len(test_inc),
            "topologies": ["Online Boutique (11 svc)", "Self-Hosted Stack (5 svc)"],
            "fault_types": sorted({inc.fault_type for inc in incidents if inc.fault_type}),
        },
        "thresholds": ranker.thresholds.as_dict(),
        "median_runtime_ms": median_runtime_ms,
        "baselines": [
            {"id": "B0", "name": "Earliest Anomaly Heuristic", **b0, "coverage": 1.0, "selective_ac1": b0["ac1"]},
            {"id": "B1", "name": "Static Topology PPR", **b1, "coverage": 1.0, "selective_ac1": b1["ac1"]},
            {"id": "B2", "name": "Anomaly-Only RandomForest", **b2, "coverage": 1.0, "selective_ac1": b2["ac1"]},
            {"id": "B3", "name": "StackMedic LTR (No Abstention)", "ac1": b3["ac1"], "ac3": b3["ac3"], "ac5": b3["ac5"], "mrr": b3["mrr"], "ece": b3["ece"], "coverage": 1.0, "selective_ac1": b3["ac1"]},
            {"id": "SM", "name": "StackMedic Full (+ Abstention)", "ac1": sm["ac1"], "ac3": sm["ac3"], "ac5": sm["ac5"], "mrr": sm["mrr"], "ece": sm["ece"], "aurc": combo_eval["aurc"], "coverage": sm["coverage"], "selective_ac1": sm["selective_ac1"], "abstain_rate": sm["abstain_rate"]},
        ],
        "ablations": ablations,
        "degradation_dropout": degradation_results,
        "degradation_jitter": jitter_results,
        "risk_coverage_curve": combo_eval["rc_curve"],
        "risk_coverage_aurc": combo_eval["aurc"],
        "feature_importance": feature_importance,
    }

    SUMMARY_OUT.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved empirical benchmark summary -> {SUMMARY_OUT}")
    print(json.dumps(summary["baselines"], indent=2))


if __name__ == "__main__":
    main()
