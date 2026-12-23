"""ORM models matching the SSOT PostgreSQL schema (portable JSONB/JSON)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.session import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class IncidentORM(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(48), default="upload", nullable=False)
    start_time: Mapped[str] = mapped_column(String(48), nullable=False)
    end_time: Mapped[str] = mapped_column(String(48), nullable=False)
    topology_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    raw_data_dir: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    ground_truth_service: Mapped[str | None] = mapped_column(String(128), nullable=True)
    fault_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    topology_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    diagnosis_runs: Mapped[list["DiagnosisRunORM"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan", order_by="desc(DiagnosisRunORM.created_at)"
    )
    evidence_records: Mapped[list["EvidenceRecordORM"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )


class DiagnosisRunORM(Base):
    __tablename__ = "diagnosis_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    incident_id: Mapped[str] = mapped_column(String(64), ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_completeness: Mapped[float] = mapped_column(Float, nullable=False)
    calibrated_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    top1_top2_margin: Mapped[float] = mapped_column(Float, nullable=False)
    abstention_reasons: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    missing_evidence_prompts: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    causal_path: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    causal_nodes: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    causal_edges: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    thresholds: Mapped[dict[str, float]] = mapped_column(JSONType, default=dict, nullable=False)
    llm_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_sec: Mapped[float] = mapped_column(Float, default=180.0, nullable=False)
    runtime_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    incident: Mapped[IncidentORM] = relationship(back_populates="diagnosis_runs")
    candidate_scores: Mapped[list["CandidateScoreORM"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="asc(CandidateScoreORM.rank)"
    )


class CandidateScoreORM(Base):
    __tablename__ = "candidate_scores"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(String(64), ForeignKey("diagnosis_runs.id", ondelete="CASCADE"), index=True)
    service_name: Mapped[str] = mapped_column(String(128), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_score: Mapped[float] = mapped_column(Float, nullable=False)
    posterior_prob: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    calibrated_prob: Mapped[float] = mapped_column(Float, nullable=False)
    earliest_onset_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    blast_radius_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    shap_values: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    features_snapshot: Mapped[dict[str, float]] = mapped_column(JSONType, default=dict, nullable=False)

    run: Mapped[DiagnosisRunORM] = relationship(back_populates="candidate_scores")


class EvidenceRecordORM(Base):
    __tablename__ = "evidence_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    incident_id: Mapped[str] = mapped_column(String(64), ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    service_name: Mapped[str] = mapped_column(String(128), nullable=False)
    event_time: Mapped[str] = mapped_column(String(48), nullable=False)
    rel_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[float] = mapped_column(Float, nullable=False)
    template_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metric_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    snippet: Mapped[str] = mapped_column(Text, nullable=False)

    incident: Mapped[IncidentORM] = relationship(back_populates="evidence_records")
