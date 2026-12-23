"""REST API routes implementing the StackMedic SSOT contract."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import BENCHMARK_SUMMARY_PATH, DATABASE_URL
from backend.app.db.models import CandidateScoreORM, DiagnosisRunORM, IncidentORM
from backend.app.db.session import get_db
from backend.app.service import (
    build_postmortem_markdown,
    delete_incident_by_id,
    get_engine,
    get_incident_telemetry,
    run_and_persist_diagnosis,
    save_incident_bundle,
    serialize_diagnosis_run,
)
from backend.engine.schemas import IncidentBundle
from experiments.prepare_rcaeval import DEMO_SCENARIOS, generate_demo_scenario

router = APIRouter(prefix="/api", tags=["stackmedic"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    inc_count = len(db.scalars(select(IncidentORM.id)).all())
    try:
        model_ver = get_engine().ranker.model_version
    except FileNotFoundError:
        model_ver = "untrained"
    db_dialect = "postgresql" if DATABASE_URL.startswith("postgres") else "sqlite"
    return {
        "status": "ok",
        "model_version": model_ver,
        "database_dialect": db_dialect,
        "incident_count": inc_count,
    }


@router.get("/incidents")
def list_incidents(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    incidents = db.scalars(select(IncidentORM).order_by(IncidentORM.created_at.desc())).all()
    items: list[dict[str, Any]] = []
    for inc in incidents:
        latest_run = db.scalars(
            select(DiagnosisRunORM)
            .where(DiagnosisRunORM.incident_id == inc.id)
            .order_by(DiagnosisRunORM.created_at.desc())
            .limit(1)
        ).first()
        top_svc = None
        if latest_run is not None:
            top_cand = db.scalars(
                select(CandidateScoreORM)
                .where(CandidateScoreORM.run_id == latest_run.id, CandidateScoreORM.rank == 1)
                .limit(1)
            ).first()
            top_svc = top_cand.service_name if top_cand else None

        items.append(
            {
                "id": inc.id,
                "title": inc.title,
                "source": inc.source,
                "fault_type": inc.fault_type,
                "ground_truth_service": inc.ground_truth_service,
                "service_count": len(inc.topology_json.get("nodes", [])),
                "start_time": inc.start_time,
                "end_time": inc.end_time,
                "created_at": inc.created_at.isoformat(),
                "latest_status": latest_run.status if latest_run else "PENDING",
                "top_service": top_svc,
                "calibrated_confidence": latest_run.calibrated_confidence if latest_run else None,
                "evidence_completeness": latest_run.evidence_completeness if latest_run else None,
                "runtime_ms": latest_run.runtime_ms if latest_run else None,
            }
        )
    return items


@router.post("/incidents")
def create_incident(
    bundle: IncidentBundle,
    auto_diagnose: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not bundle.topology.nodes:
        raise HTTPException(status_code=422, detail="Incident topology must contain at least one service node.")
    inc_orm = save_incident_bundle(db, bundle)
    result: dict[str, Any] = {
        "id": inc_orm.id,
        "title": inc_orm.title,
        "source": inc_orm.source,
    }
    if auto_diagnose:
        result["diagnosis"] = run_and_persist_diagnosis(db, inc_orm)
    return result


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = db.get(IncidentORM, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
    latest_run = db.scalars(
        select(DiagnosisRunORM)
        .where(DiagnosisRunORM.incident_id == inc.id)
        .order_by(DiagnosisRunORM.created_at.desc())
        .limit(1)
    ).first()
    return {
        "id": inc.id,
        "title": inc.title,
        "source": inc.source,
        "start_time": inc.start_time,
        "end_time": inc.end_time,
        "fault_type": inc.fault_type,
        "ground_truth_service": inc.ground_truth_service,
        "topology": inc.topology_json,
        "created_at": inc.created_at.isoformat(),
        "latest_diagnosis": serialize_diagnosis_run(inc, latest_run, db) if latest_run else None,
    }


@router.post("/incidents/{incident_id}/diagnose")
def diagnose_incident(incident_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = db.get(IncidentORM, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
    try:
        return run_and_persist_diagnosis(db, inc)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/incidents/{incident_id}/diagnosis/latest")
def get_latest_diagnosis(incident_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = db.get(IncidentORM, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
    latest_run = db.scalars(
        select(DiagnosisRunORM)
        .where(DiagnosisRunORM.incident_id == inc.id)
        .order_by(DiagnosisRunORM.created_at.desc())
        .limit(1)
    ).first()
    if latest_run is None:
        raise HTTPException(status_code=404, detail="No diagnosis run exists yet for this incident.")
    return serialize_diagnosis_run(inc, latest_run, db)


@router.get("/incidents/{incident_id}/telemetry")
def get_telemetry(incident_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    inc = db.get(IncidentORM, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
    try:
        return get_incident_telemetry(inc)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/incidents/{incident_id}/export.md")
def export_postmortem_md(incident_id: str, db: Session = Depends(get_db)) -> PlainTextResponse:
    inc = db.get(IncidentORM, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
    latest_run = db.scalars(
        select(DiagnosisRunORM)
        .where(DiagnosisRunORM.incident_id == inc.id)
        .order_by(DiagnosisRunORM.created_at.desc())
        .limit(1)
    ).first()
    if latest_run is None:
        raise HTTPException(status_code=404, detail="No diagnosis run exists yet for this incident.")
    diag = serialize_diagnosis_run(inc, latest_run, db)
    md = build_postmortem_markdown(diag)
    return PlainTextResponse(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{incident_id}-postmortem.md"'},
    )


@router.delete("/incidents/{incident_id}")
def delete_incident(incident_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    deleted = delete_incident_by_id(db, incident_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
    return {"deleted": incident_id}


@router.get("/demo/scenarios")
def list_demo_scenarios() -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "title": cfg["title"],
            "description": cfg["description"],
            "root_service": cfg["root_service"],
            "fault_type": cfg["fault_type"],
            "expects_abstention": cfg["drop_root_telemetry"],
        }
        for key, cfg in DEMO_SCENARIOS.items()
    ]


@router.post("/demo/simulate/{scenario_key}")
def simulate_scenario(scenario_key: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        bundle = generate_demo_scenario(scenario_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    inc_orm = save_incident_bundle(db, bundle)
    diagnosis = run_and_persist_diagnosis(db, inc_orm)
    return {
        "incident_id": inc_orm.id,
        "scenario_key": scenario_key,
        "diagnosis": diagnosis,
    }


@router.get("/benchmarks/summary")
def get_benchmark_summary() -> dict[str, Any]:
    if not BENCHMARK_SUMMARY_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail="Benchmark summary not generated yet. Run `python -m experiments.train_and_evaluate`.",
        )
    return json.loads(BENCHMARK_SUMMARY_PATH.read_text(encoding="utf-8"))
