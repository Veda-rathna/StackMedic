"""End-to-end 5-stage StackMedic Diagnosis Engine orchestrator."""

from __future__ import annotations

import time
from pathlib import Path

from backend.engine.causal_graph import build_dynamic_causal_graph, extract_causal_path
from backend.engine.explain import build_grounded_summary, compute_tree_shap
from backend.engine.features import FEATURE_COLUMNS, build_feature_dataframe
from backend.engine.metric_detector import detect_metric_anomalies
from backend.engine.preprocess import prepare_incident
from backend.engine.ranker import StackMedicRanker
from backend.engine.schemas import CandidateRanking, DiagnosisOutput, IncidentBundle
from backend.engine.uncertainty import (
    compute_evidence_completeness,
    evaluate_abstention_gate,
    extract_confidence_features,
)


class StackMedicEngine:
    """Shared online/offline diagnosis orchestrator calling the exact 5-stage pipeline."""

    def __init__(self, ranker: StackMedicRanker) -> None:
        self.ranker = ranker

    @classmethod
    def from_artifact(cls, model_path: str | Path) -> "StackMedicEngine":
        return cls(StackMedicRanker.load(model_path))

    def diagnose(
        self,
        incident: IncidentBundle,
        use_dynamic_weights: bool = True,
    ) -> DiagnosisOutput:
        t_start = time.perf_counter()

        # Stage 0: Normalization & time-grid alignment
        prepared = prepare_incident(incident)

        # Stage 1: Multi-modal anomaly extraction (Drain3 + IsolationForest & PELT Z-score)
        log_summaries = self.ranker.log_analyzer.analyze(prepared)
        metric_summaries = detect_metric_anomalies(prepared)

        # Stage 2: Dynamic causal dependency graph + upstream-absorbing PPR
        causal_result = build_dynamic_causal_graph(
            prepared,
            log_summaries,
            metric_summaries,
            use_dynamic_weights=use_dynamic_weights,
        )

        # Stage 3: Feature matrix + LightGBM LambdaRank scoring
        feat_df = build_feature_dataframe(prepared, log_summaries, metric_summaries, causal_result)
        raw_scores, posterior_probs = self.ranker.predict_probs(feat_df)

        # Stage 5A: TreeSHAP attributions
        shap_rows = compute_tree_shap(self.ranker, feat_df)

        # Assemble candidate rankings sorted by descending raw ranker score
        order = sorted(range(len(feat_df)), key=lambda i: -float(raw_scores[i]))
        x_conf = extract_confidence_features(posterior_probs, raw_scores)
        calibrated_top1 = self.ranker.calibrator.predict_proba_top1(x_conf)

        # Scale secondary probabilities proportionally while preserving calibrated top-1 mass
        p_sum_rest = float(sum(posterior_probs[i] for i in order[1:])) if len(order) > 1 else 0.0
        candidates: list[CandidateRanking] = []
        for rank_idx, row_idx in enumerate(order, start=1):
            svc = str(feat_df.iloc[row_idx]["service"])
            p_raw = float(posterior_probs[row_idx])
            if rank_idx == 1:
                cal_p = calibrated_top1
            elif p_sum_rest > 1e-8:
                cal_p = max(0.001, (1.0 - calibrated_top1) * (p_raw / p_sum_rest))
            else:
                cal_p = max(0.001, (1.0 - calibrated_top1) / max(1, len(order) - 1))

            snapshot = {col: round(float(feat_df.iloc[row_idx][col]), 4) for col in FEATURE_COLUMNS}
            candidates.append(
                CandidateRanking(
                    service=svc,
                    rank=rank_idx,
                    raw_score=round(float(raw_scores[row_idx]), 4),
                    posterior_prob=round(p_raw, 4),
                    calibrated_prob=round(cal_p, 4),
                    earliest_onset_sec=causal_result.nodes[svc].earliest_onset_sec,
                    blast_radius_ratio=round(float(feat_df.iloc[row_idx]["blast_radius_ratio"]), 4),
                    shap_values=shap_rows[row_idx],
                    features_snapshot=snapshot,
                )
            )

        top_service = candidates[0].service if candidates else prepared.services[0]
        top1_top2_margin = (
            round(float(posterior_probs[order[0]] - posterior_probs[order[1]]), 4)
            if len(order) > 1
            else 1.0
        )

        # Gather unified cited evidence timeline
        evidence_timeline = list(causal_result.event_evidence)
        for s in prepared.services:
            evidence_timeline.extend(log_summaries[s].evidence_items)
            evidence_timeline.extend(metric_summaries[s].evidence_items)
        evidence_timeline.sort(key=lambda e: (e.rel_sec, -e.severity))

        # Stage 4: Uncertainty & Two-Gate Abstention
        evidence_completeness, base_reasons, missing_prompts = compute_evidence_completeness(
            prepared, causal_result, top_service=top_service
        )
        status, abstention_reasons = evaluate_abstention_gate(
            evidence_completeness=evidence_completeness,
            calibrated_confidence=calibrated_top1,
            top1_top2_margin=top1_top2_margin,
            existing_reasons=base_reasons,
            thresholds=self.ranker.thresholds,
        )

        # Stage 5B: Causal Propagation Path + Grounded Summary
        causal_path, critical_edges = extract_causal_path(
            top_service, causal_result, prepared, evidence_timeline
        )
        edges_out = [
            edge.model_copy(update={"on_critical_path": (edge.source, edge.target) in critical_edges})
            for edge in causal_result.edges
        ]

        summary_text = build_grounded_summary(
            status=status,
            top_service=top_service,
            calibrated_confidence=calibrated_top1,
            evidence_completeness=evidence_completeness,
            top_shap=candidates[0].shap_values if candidates else [],
            causal_path=causal_path,
            abstention_reasons=abstention_reasons,
        )

        runtime_ms = int(round((time.perf_counter() - t_start) * 1000.0))

        return DiagnosisOutput(
            incident_id=incident.incident_id,
            model_version=self.ranker.model_version,
            status=status,  # type: ignore[arg-type]
            evidence_completeness=evidence_completeness,
            calibrated_confidence=round(calibrated_top1, 4),
            top1_top2_margin=top1_top2_margin,
            abstention_reasons=abstention_reasons,
            missing_evidence_prompts=missing_prompts,
            summary_text=summary_text,
            ranked_candidates=candidates,
            causal_nodes=list(causal_result.nodes.values()),
            causal_edges=edges_out,
            causal_path=causal_path,
            evidence_timeline=evidence_timeline[:120],
            duration_sec=round(prepared.duration_sec, 1),
            runtime_ms=runtime_ms,
            thresholds=self.ranker.thresholds.as_dict(),
            metadata={
                "source": incident.source,
                "fault_type": incident.fault_type,
                "root_cause_ground_truth": incident.root_cause_service,
                "service_count": len(prepared.services),
                "total_logs": len(incident.logs),
                "total_metrics": len(incident.metrics),
                "total_events": len(incident.events),
            },
        )
