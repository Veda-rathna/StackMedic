"""Backend service helpers for persisting IncidentBundles and running StackMedic diagnoses."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.config import MODEL_PATH, SAMPLES_DIR, UPLOADS_DIR
from backend.app.db.models import (
    CandidateScoreORM,
    DiagnosisRunORM,
    EvidenceRecordORM,
    IncidentORM,
)
from backend.engine.pipeline import StackMedicEngine
from backend.engine.schemas import DiagnosisOutput, IncidentBundle

_ENGINE_CACHE: StackMedicEngine | None = None


def get_engine() -> StackMedicEngine:
    global _ENGINE_CACHE
    if _ENGINE_CACHE is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Trained model artifact missing at {MODEL_PATH}. Run `python -m experiments.train_and_evaluate`."
            )
        _ENGINE_CACHE = StackMedicEngine.from_artifact(MODEL_PATH)
    return _ENGINE_CACHE


def reset_engine_cache() -> None:
    global _ENGINE_CACHE
    _ENGINE_CACHE = None


def save_incident_bundle(db: Session, bundle: IncidentBundle, raw_file: Path | None = None) -> IncidentORM:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    if raw_file is None:
        raw_file = UPLOADS_DIR / f"{bundle.incident_id}.json"
        raw_file.write_text(bundle.model_dump_json(), encoding="utf-8")

    existing = db.get(IncidentORM, bundle.incident_id)
    if existing is not None:
        return existing

    inc_orm = IncidentORM(
        id=bundle.incident_id,
        title=bundle.title,
        source=bundle.source,
        start_time=bundle.start_time,
        end_time=bundle.end_time,
        topology_path=str(raw_file),
        raw_data_dir=str(raw_file.parent),
        ground_truth_service=bundle.root_cause_service,
        fault_type=bundle.fault_type,
        topology_json=bundle.topology.model_dump(),
    )
    db.add(inc_orm)
    db.commit()
    db.refresh(inc_orm)
    return inc_orm


def load_incident_bundle(inc_orm: IncidentORM) -> IncidentBundle:
    path = Path(inc_orm.topology_path)
    if not path.exists():
        raise FileNotFoundError(f"Raw incident bundle missing on disk: {path}")
    return IncidentBundle.model_validate_json(path.read_text(encoding="utf-8"))


def run_and_persist_diagnosis(db: Session, inc_orm: IncidentORM) -> dict[str, Any]:
    bundle = load_incident_bundle(inc_orm)
    engine = get_engine()
    output: DiagnosisOutput = engine.diagnose(bundle)

    # Replace evidence records for this incident with freshly extracted citations
    db.execute(delete(EvidenceRecordORM).where(EvidenceRecordORM.incident_id == inc_orm.id))
    for ev in output.evidence_timeline:
        db.add(
            EvidenceRecordORM(
                incident_id=inc_orm.id,
                service_name=ev.service,
                event_time=ev.timestamp,
                rel_sec=ev.rel_sec,
                evidence_type=ev.evidence_type,
                severity=ev.severity,
                template_id=ev.template_id,
                metric_name=ev.metric_name,
                snippet=ev.snippet,
            )
        )

    run_orm = DiagnosisRunORM(
        incident_id=inc_orm.id,
        model_version=output.model_version,
        status=output.status,
        evidence_completeness=output.evidence_completeness,
        calibrated_confidence=output.calibrated_confidence,
        top1_top2_margin=output.top1_top2_margin,
        abstention_reasons=output.abstention_reasons,
        missing_evidence_prompts=[p.model_dump() for p in output.missing_evidence_prompts],
        causal_path=[n.model_dump() for n in output.causal_path],
        causal_nodes=[n.model_dump() for n in output.causal_nodes],
        causal_edges=[e.model_dump() for e in output.causal_edges],
        thresholds=output.thresholds,
        llm_summary=output.summary_text,
        duration_sec=output.duration_sec,
        runtime_ms=output.runtime_ms,
    )
    db.add(run_orm)
    db.flush()

    for cand in output.ranked_candidates:
        db.add(
            CandidateScoreORM(
                run_id=run_orm.id,
                service_name=cand.service,
                rank=cand.rank,
                raw_score=cand.raw_score,
                posterior_prob=cand.posterior_prob,
                calibrated_prob=cand.calibrated_prob,
                earliest_onset_sec=cand.earliest_onset_sec,
                blast_radius_ratio=cand.blast_radius_ratio,
                shap_values=[s.model_dump() for s in cand.shap_values],
                features_snapshot=cand.features_snapshot,
            )
        )

    db.commit()
    db.refresh(run_orm)
    return serialize_diagnosis_run(inc_orm, run_orm, db)


def serialize_diagnosis_run(inc_orm: IncidentORM, run_orm: DiagnosisRunORM, db: Session) -> dict[str, Any]:
    candidates = db.scalars(
        select(CandidateScoreORM).where(CandidateScoreORM.run_id == run_orm.id).order_by(CandidateScoreORM.rank.asc())
    ).all()
    evidences = db.scalars(
        select(EvidenceRecordORM)
        .where(EvidenceRecordORM.incident_id == inc_orm.id)
        .order_by(EvidenceRecordORM.rel_sec.asc(), EvidenceRecordORM.severity.desc())
    ).all()
    return {
        "run_id": run_orm.id,
        "incident_id": inc_orm.id,
        "title": inc_orm.title,
        "source": inc_orm.source,
        "fault_type": inc_orm.fault_type,
        "ground_truth_service": inc_orm.ground_truth_service,
        "start_time": inc_orm.start_time,
        "end_time": inc_orm.end_time,
        "topology": inc_orm.topology_json,
        "model_version": run_orm.model_version,
        "status": run_orm.status,
        "evidence_completeness": run_orm.evidence_completeness,
        "calibrated_confidence": run_orm.calibrated_confidence,
        "top1_top2_margin": run_orm.top1_top2_margin,
        "abstention_reasons": run_orm.abstention_reasons,
        "missing_evidence_prompts": run_orm.missing_evidence_prompts,
        "summary_text": run_orm.llm_summary,
        "causal_nodes": run_orm.causal_nodes,
        "causal_edges": run_orm.causal_edges,
        "causal_path": run_orm.causal_path,
        "thresholds": run_orm.thresholds,
        "duration_sec": run_orm.duration_sec,
        "runtime_ms": run_orm.runtime_ms,
        "created_at": run_orm.created_at.isoformat(),
        "ranked_candidates": [
            {
                "service": c.service_name,
                "rank": c.rank,
                "raw_score": c.raw_score,
                "posterior_prob": c.posterior_prob,
                "calibrated_prob": c.calibrated_prob,
                "earliest_onset_sec": c.earliest_onset_sec,
                "blast_radius_ratio": c.blast_radius_ratio,
                "shap_values": c.shap_values,
                "features_snapshot": c.features_snapshot,
            }
            for c in candidates
        ],
        "evidence_timeline": [
            {
                "service": e.service_name,
                "timestamp": e.event_time,
                "rel_sec": e.rel_sec,
                "evidence_type": e.evidence_type,
                "severity": e.severity,
                "template_id": e.template_id,
                "metric_name": e.metric_name,
                "snippet": e.snippet,
            }
            for e in evidences
        ],
    }


def seed_sample_incidents(db: Session) -> int:
    """Seed the 6 curated sample incident bundles and run actual StackMedic diagnoses."""
    existing_count = len(db.scalars(select(IncidentORM.id)).all())
    if existing_count > 0:
        return 0
    if not SAMPLES_DIR.exists() or not MODEL_PATH.exists():
        return 0

    seeded = 0
    for sample_file in sorted(SAMPLES_DIR.glob("*.json")):
        bundle = IncidentBundle.model_validate_json(sample_file.read_text(encoding="utf-8"))
        inc_orm = save_incident_bundle(db, bundle, raw_file=sample_file)
        run_and_persist_diagnosis(db, inc_orm)
        seeded += 1
    return seeded
