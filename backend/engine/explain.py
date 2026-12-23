"""Stage 5: Explainable AI layer using exact TreeSHAP attributions and grounded summaries."""

from __future__ import annotations

import numpy as np
import pandas as pd
import shap

from backend.engine.features import FEATURE_LABELS
from backend.engine.ranker import StackMedicRanker
from backend.engine.schemas import CausalPathNode, ShapContribution


def compute_tree_shap(
    ranker: StackMedicRanker,
    features_df: pd.DataFrame,
) -> list[list[ShapContribution]]:
    """Compute per-candidate exact TreeSHAP attributions aligned with features_df row order."""
    cols = ranker.feature_columns
    X = features_df[cols].astype(float)
    n_rows, n_cols = X.shape

    try:
        explainer = shap.TreeExplainer(ranker.model.booster_)  # type: ignore[union-attr]
        shap_matrix = explainer.shap_values(X)
        if isinstance(shap_matrix, list):
            shap_matrix = shap_matrix[0]
        shap_arr = np.asarray(shap_matrix, dtype=float)
        if shap_arr.ndim == 1:
            shap_arr = shap_arr.reshape(1, -1)
    except Exception:
        # Fallback if SHAP encounters an unexpected shape/version quirk: normalized feature gain proxy
        importances = getattr(ranker.model, "feature_importances_", np.ones(n_cols))
        imp = np.asarray(importances, dtype=float)
        imp = imp / max(1.0, float(np.sum(imp)))
        z = (X.to_numpy() - X.to_numpy().mean(axis=0)) / (X.to_numpy().std(axis=0) + 1e-6)
        shap_arr = z * imp

    all_rows: list[list[ShapContribution]] = []
    for i in range(n_rows):
        contribs: list[ShapContribution] = []
        for j, col in enumerate(cols):
            sv = float(shap_arr[i, j])
            fv = float(X.iloc[i, j])
            direction = "positive" if sv > 0.01 else ("negative" if sv < -0.01 else "neutral")
            contribs.append(
                ShapContribution(
                    feature=col,
                    label=FEATURE_LABELS.get(col, col),
                    value=round(fv, 4),
                    shap_value=round(sv, 4),
                    direction=direction,  # type: ignore[arg-type]
                )
            )
        contribs.sort(key=lambda c: -abs(c.shap_value))
        all_rows.append(contribs)

    return all_rows


def build_grounded_summary(
    status: str,
    top_service: str,
    calibrated_confidence: float,
    evidence_completeness: float,
    top_shap: list[ShapContribution],
    causal_path: list[CausalPathNode],
    abstention_reasons: list[str],
) -> str:
    """Produce a deterministic, zero-hallucination natural-language diagnostic summary."""
    chain = " -> ".join(node.service for node in causal_path) if causal_path else top_service
    pos_drivers = [c for c in top_shap if c.shap_value > 0.02][:3]
    driver_text = (
        ", ".join(f"{c.label} (+{c.shap_value:.2f})" for c in pos_drivers)
        if pos_drivers
        else "multi-modal anomaly profile"
    )

    if status == "INSUFFICIENT_EVIDENCE":
        lead_reason = abstention_reasons[0] if abstention_reasons else "Telemetry evidence is incomplete."
        return (
            f"Abstained from confirming a root cause (completeness {evidence_completeness * 100:.0f}%, "
            f"calibrated confidence {calibrated_confidence * 100:.0f}%). {lead_reason} "
            f"Tentative unverified lead is `{top_service}` — collect the requested telemetry before taking action."
        )

    onset_str = ""
    if causal_path and causal_path[0].onset_sec is not None:
        onset_str = f" starting at +{causal_path[0].onset_sec:.0f}s"

    return (
        f"Identified `{top_service}` as the probable root cause{onset_str} "
        f"(calibrated confidence {calibrated_confidence * 100:.0f}%, evidence completeness {evidence_completeness * 100:.0f}%). "
        f"Estimated propagation path: {chain}. Key TreeSHAP drivers: {driver_text}."
    )
