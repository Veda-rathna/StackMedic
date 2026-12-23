"""Stage 3: LightGBM Learning-to-Rank model wrapper with persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd

from backend.engine.features import FEATURE_COLUMNS
from backend.engine.log_miner import DrainLogAnalyzer
from backend.engine.uncertainty import AbstentionThresholds, ConfidenceCalibrator, softmax_scores


class StackMedicRanker:
    """Supervised LightGBM LambdaRank root-cause ranker."""

    def __init__(
        self,
        model_version: str = "stackmedic-lgbm-v1.0",
        random_state: int = 42,
    ) -> None:
        self.model_version = model_version
        self.random_state = random_state
        self.feature_columns: list[str] = list(FEATURE_COLUMNS)
        self.model: lgb.LGBMRanker | None = None
        self.softmax_temperature: float = 1.0
        self.calibrator = ConfidenceCalibrator()
        self.thresholds = AbstentionThresholds()
        self.log_analyzer = DrainLogAnalyzer(random_state=random_state)

    def fit(self, train_df: pd.DataFrame, feature_columns: list[str] | None = None) -> "StackMedicRanker":
        if feature_columns is not None:
            self.feature_columns = list(feature_columns)

        ordered = train_df.sort_values(["incident_id", "service"]).reset_index(drop=True)
        groups = ordered.groupby("incident_id", sort=True).size().to_list()

        X = ordered[self.feature_columns].astype(float)
        y = ordered["label"].astype(int)

        ranker = lgb.LGBMRanker(
            objective="lambdarank",
            metric="ndcg",
            n_estimators=120,
            num_leaves=15,
            max_depth=5,
            learning_rate=0.05,
            min_child_samples=5,
            subsample=0.9,
            colsample_bytree=0.9,
            reg_alpha=0.2,
            reg_lambda=1.0,
            random_state=self.random_state,
            verbosity=-1,
        )
        ranker.fit(X, y, group=groups)
        self.model = ranker
        return self

    def predict_scores(self, df: pd.DataFrame) -> np.ndarray:
        if self.model is None:
            raise RuntimeError("StackMedicRanker model has not been trained or loaded.")
        X = df[self.feature_columns].astype(float)
        return np.asarray(self.model.predict(X), dtype=float)

    def predict_probs(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        raw = self.predict_scores(df)
        probs = softmax_scores(raw, temperature=self.softmax_temperature)
        return raw, probs

    def save(self, path: str | Path) -> Path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "model_version": self.model_version,
            "feature_columns": self.feature_columns,
            "model": self.model,
            "softmax_temperature": self.softmax_temperature,
            "calibrator": self.calibrator,
            "thresholds": self.thresholds,
            "log_analyzer": self.log_analyzer,
        }
        joblib.dump(payload, out_path)
        return out_path

    @classmethod
    def load(cls, path: str | Path) -> "StackMedicRanker":
        payload = joblib.load(Path(path))
        obj = cls(model_version=payload["model_version"])
        obj.feature_columns = list(payload["feature_columns"])
        obj.model = payload["model"]
        obj.softmax_temperature = float(payload.get("softmax_temperature", 1.0))
        obj.calibrator = payload["calibrator"]
        obj.thresholds = payload["thresholds"]
        obj.log_analyzer = payload["log_analyzer"]
        return obj
