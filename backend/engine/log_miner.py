"""Stage 1A: Log template mining (Drain3) and anomaly scoring (Isolation Forest)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import numpy as np
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig
from sklearn.ensemble import IsolationForest

from backend.engine.preprocess import PreparedIncident, prepare_incident
from backend.engine.schemas import EvidenceItem, IncidentBundle

_MASK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<UUID>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"), "<IP>"),
    (re.compile(r"\b0x[0-9a-f]+\b", re.I), "<HEX>"),
    (re.compile(r"\b\d+(?:\.\d+)?(?:ms|s|MB|KB|GB|%)\b"), "<QTY>"),
    (re.compile(r"\b\d+(?:\.\d+)?\b"), "<NUM>"),
]


def _normalize_mask(message: str) -> str:
    masked = message
    for pattern, token in _MASK_PATTERNS:
        masked = pattern.sub(token, masked)
    return re.sub(r"\s+", " ", masked).strip()


def _create_template_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_sim_th = 0.45
    cfg.drain_depth = 4
    cfg.drain_max_children = 100
    cfg.masking_instructions = [
        MaskingInstruction(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", "UUID"),
        MaskingInstruction(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b", "IP"),
        MaskingInstruction(r"\b\d+(?:\.\d+)?(?:ms|s|MB|KB|GB|%)\b", "QTY"),
        MaskingInstruction(r"\b\d+(?:\.\d+)?\b", "NUM"),
    ]
    return TemplateMiner(config=cfg)


def _is_error_level(level: str) -> bool:
    return level.strip().upper() in {"ERROR", "FATAL", "CRITICAL"}


def _is_warn_or_error(level: str) -> bool:
    return level.strip().upper() in {"WARN", "WARNING", "ERROR", "FATAL", "CRITICAL"}


@dataclass
class LogServiceSummary:
    service: str
    log_anomaly_score: float = 0.0
    log_error_rate_spike: float = 0.0
    new_template_count: int = 0
    log_onset_sec: float | None = None
    bucket_scores: np.ndarray = field(default_factory=lambda: np.zeros(1, dtype=float))
    evidence_items: list[EvidenceItem] = field(default_factory=list)


class DrainLogAnalyzer:
    """Fits Drain3 templates & IsolationForest strictly on normal baseline windows."""

    def __init__(self, bucket_sec: float = 10.0, random_state: int = 42) -> None:
        self.bucket_sec = bucket_sec
        self.random_state = random_state
        self.miner: TemplateMiner | None = None
        self.iso_forest: IsolationForest | None = None
        self.is_fitted: bool = False
        self.template_counts: dict[int, int] = {}
        self.total_baseline_logs: int = 0

    def _template_match_or_learn(self, message: str, learn: bool) -> tuple[str, bool]:
        if self.miner is None:
            self.miner = _create_template_miner()
        if learn:
            result = self.miner.add_log_message(message)
            cid = int(result["cluster_id"])
            self.template_counts[cid] = self.template_counts.get(cid, 0) + 1
            self.total_baseline_logs += 1
            return f"TPL-{cid:04d}", False

        matched = self.miner.match(message)
        if matched is not None:
            cid = int(matched.cluster_id)
            return f"TPL-{cid:04d}", False
        masked = _normalize_mask(message)
        digest = hashlib.sha1(masked.encode("utf-8")).hexdigest()[:6].upper()
        return f"TPL-NEW-{digest}", True

    def _bucket_features(
        self,
        entries: list[tuple[float, str, str, bool]],
        n_buckets: int,
    ) -> np.ndarray:
        """Compute [log_count, err_warn_ratio, error_ratio, new_tpl_ratio, unique_tpl] per 10s bucket."""
        feats = np.zeros((n_buckets, 5), dtype=float)
        if not entries:
            return feats
        by_b: dict[int, list[tuple[str, str, bool]]] = {}
        for rel_sec, level, tpl_id, is_new in entries:
            b = int(np.clip(rel_sec // self.bucket_sec, 0, n_buckets - 1))
            by_b.setdefault(b, []).append((level, tpl_id, is_new))
        for b, rows in by_b.items():
            cnt = float(len(rows))
            ew = sum(1 for lv, _, _ in rows if _is_warn_or_error(lv)) / cnt
            err = sum(1 for lv, _, _ in rows if _is_error_level(lv)) / cnt
            new_r = sum(1 for _, _, is_n in rows if is_n) / cnt
            uniq = float(len({tpl for _, tpl, _ in rows}))
            feats[b] = [cnt, ew, err, new_r, uniq]
        return feats

    def fit(self, incidents: list[IncidentBundle]) -> "DrainLogAnalyzer":
        self.miner = _create_template_miner()
        self.template_counts = {}
        self.total_baseline_logs = 0

        baseline_vectors: list[np.ndarray] = []
        for inc in incidents:
            prep = prepare_incident(inc)
            n_buckets = max(1, int(np.ceil(prep.duration_sec / self.bucket_sec)))
            n_base_buckets = max(1, int(np.ceil(prep.baseline_end_sec / self.bucket_sec)))
            for s in prep.services:
                parsed: list[tuple[float, str, str, bool]] = []
                for tl in prep.logs_by_service[s]:
                    if tl.rel_sec <= prep.baseline_end_sec:
                        tpl_id, is_new = self._template_match_or_learn(tl.record.message, learn=True)
                        parsed.append((tl.rel_sec, tl.record.level, tpl_id, is_new))
                b_feats = self._bucket_features(parsed, n_buckets)
                for b_idx in range(min(n_base_buckets, n_buckets)):
                    baseline_vectors.append(b_feats[b_idx])

        if len(baseline_vectors) >= 10:
            X_base = np.vstack(baseline_vectors)
            self.iso_forest = IsolationForest(
                n_estimators=100,
                contamination=0.06,
                random_state=self.random_state,
            )
            self.iso_forest.fit(X_base)
        else:
            self.iso_forest = None

        self.is_fitted = True
        return self

    def analyze(self, prepared: PreparedIncident) -> dict[str, LogServiceSummary]:
        n_buckets = max(1, int(np.ceil(prepared.duration_sec / self.bucket_sec)))
        n_base_buckets = max(1, min(n_buckets - 1, int(np.ceil(prepared.baseline_end_sec / self.bucket_sec))))

        local_miner: TemplateMiner | None = None
        if not self.is_fitted or self.miner is None:
            local_miner = _create_template_miner()

        summaries: dict[str, LogServiceSummary] = {}

        for s in prepared.services:
            s_logs = prepared.logs_by_service[s]
            if not s_logs:
                summaries[s] = LogServiceSummary(
                    service=s,
                    bucket_scores=np.zeros(n_buckets, dtype=float),
                )
                continue

            parsed_entries: list[tuple[float, str, str, bool]] = []
            enriched: list[tuple[float, str, str, bool, str, str]] = []  # rel, lv, tpl, is_new, ts, msg

            if local_miner is not None:
                # Standalone fallback: fit baseline logs into local miner
                for tl in s_logs:
                    if tl.rel_sec <= prepared.baseline_end_sec:
                        res = local_miner.add_log_message(tl.record.message)
                        tpl_id = f"TPL-{int(res['cluster_id']):04d}"
                        is_new = False
                    else:
                        matched = local_miner.match(tl.record.message)
                        if matched is not None:
                            tpl_id = f"TPL-{int(matched.cluster_id):04d}"
                            is_new = False
                        else:
                            masked = _normalize_mask(tl.record.message)
                            digest = hashlib.sha1(masked.encode("utf-8")).hexdigest()[:6].upper()
                            tpl_id = f"TPL-NEW-{digest}"
                            is_new = True
                    parsed_entries.append((tl.rel_sec, tl.record.level, tpl_id, is_new))
                    enriched.append((tl.rel_sec, tl.record.level, tpl_id, is_new, tl.record.timestamp, tl.record.message))
            else:
                for tl in s_logs:
                    tpl_id, is_new = self._template_match_or_learn(tl.record.message, learn=False)
                    parsed_entries.append((tl.rel_sec, tl.record.level, tpl_id, is_new))
                    enriched.append((tl.rel_sec, tl.record.level, tpl_id, is_new, tl.record.timestamp, tl.record.message))

            b_feats = self._bucket_features(parsed_entries, n_buckets)

            # Isolation Forest raw anomaly score (higher = more anomalous)
            if self.iso_forest is not None:
                iso_raw = -self.iso_forest.decision_function(b_feats)
                iso_scores = np.maximum(0.0, iso_raw + 0.05) * 4.0
            else:
                iso_scores = np.zeros(n_buckets, dtype=float)

            # Combine with interpretable error & new-template burst intensity
            base_err_rate = float(np.mean(b_feats[:n_base_buckets, 2]))
            base_cnt = max(1.0, float(np.mean(b_feats[:n_base_buckets, 0])))
            burst_ratio = np.maximum(0.0, (b_feats[:, 0] - base_cnt) / base_cnt)
            err_intensity = b_feats[:, 2] * 3.0 + b_feats[:, 3] * 2.5 + np.minimum(burst_ratio, 3.0) * 0.45
            bucket_scores = np.maximum(0.0, err_intensity + 0.5 * iso_scores)

            inc_err_rate = float(np.mean(b_feats[n_base_buckets:, 2])) if n_buckets > n_base_buckets else base_err_rate
            error_rate_spike = max(0.0, inc_err_rate - base_err_rate)

            new_tpl_anomalous = {
                tpl_id
                for rel, lv, tpl_id, is_new, _, _ in enriched
                if rel >= prepared.baseline_end_sec and (is_new or _is_error_level(lv)) and is_new
            }

            # Suppress tiny background noise: require either strong error/new-template log or anomalous bucket
            peak_bucket = float(np.max(bucket_scores[n_base_buckets:])) if n_buckets > n_base_buckets else 0.0
            log_anomaly_score = peak_bucket if (peak_bucket >= 0.65 or len(new_tpl_anomalous) > 0) else 0.0

            # Earliest anomalous log onset (strictly in post-baseline window)
            onset_sec: float | None = None
            post_error_count = sum(
                1 for rel, lv, _, _, _, _ in enriched if rel >= prepared.baseline_end_sec and _is_error_level(lv)
            )
            anomalous_logs: list[tuple[float, str, str, bool, str, str, float]] = []
            for rel, lv, tpl_id, is_new, ts, msg in enriched:
                if rel < prepared.baseline_end_sec:
                    continue
                b_idx = int(np.clip(rel // self.bucket_sec, 0, n_buckets - 1))
                b_score = float(bucket_scores[b_idx])
                lv_upper = lv.strip().upper()
                is_fatal = lv_upper in {"FATAL", "CRITICAL"}
                is_err = _is_error_level(lv)
                is_warn = _is_warn_or_error(lv) and not is_err
                if is_err and (is_fatal or post_error_count >= 2 or b_score >= 1.15):
                    sev = (2.5 if is_err else 1.2) + (1.8 if is_new else 0.0)
                    anomalous_logs.append((rel, lv, tpl_id, is_new, ts, msg, sev))
                elif is_warn and is_new and b_score >= 1.45:
                    anomalous_logs.append((rel, lv, tpl_id, is_new, ts, msg, 1.4))

            if anomalous_logs:
                # Prefer earliest ERROR/FATAL log onset over warnings
                error_logs = [row for row in anomalous_logs if _is_error_level(row[1])]
                if error_logs:
                    onset_sec = min(row[0] for row in error_logs)
                else:
                    onset_sec = min(row[0] for row in anomalous_logs)
            elif log_anomaly_score >= 1.25:
                idx_after = int(np.argmax(bucket_scores[n_base_buckets:])) + n_base_buckets
                onset_sec = float(idx_after * self.bucket_sec)

            # Deduplicate cited evidence by template_id, keeping earliest + highest severity
            cited: list[EvidenceItem] = []
            seen_tpl: set[str] = set()
            for rel, lv, tpl_id, is_new, ts, msg, sev in sorted(anomalous_logs, key=lambda r: (-r[6], r[0])):
                if tpl_id in seen_tpl and len(cited) >= 4:
                    continue
                seen_tpl.add(tpl_id)
                tag = "[NEW] " if is_new else ""
                cited.append(
                    EvidenceItem(
                        service=s,
                        timestamp=ts,
                        rel_sec=round(rel, 2),
                        evidence_type="log_anomaly",
                        severity=round(sev, 2),
                        template_id=tpl_id,
                        snippet=f"[{lv.upper()}] {tag}{msg[:180]}",
                    )
                )
                if len(cited) >= 5:
                    break

            summaries[s] = LogServiceSummary(
                service=s,
                log_anomaly_score=round(float(log_anomaly_score), 4),
                log_error_rate_spike=round(float(error_rate_spike), 4),
                new_template_count=len(new_tpl_anomalous),
                log_onset_sec=round(float(onset_sec), 2) if onset_sec is not None else None,
                bucket_scores=bucket_scores,
                evidence_items=cited,
            )

        return summaries
