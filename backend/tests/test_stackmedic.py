"""Automated test suite for StackMedic 5-stage engine, abstention gate, uncertainty math, and FastAPI."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.service import get_engine
from backend.engine.uncertainty import compute_ece, compute_risk_coverage
from experiments.prepare_rcaeval import generate_incident
from experiments.rcaeval_loader import SELF_HOSTED_TOPOLOGY


def test_engine_diagnoses_db_cascade_with_shap_and_path() -> None:
    inc = generate_incident(
        incident_id="test-db-cascade",
        title="Test DB Cascade",
        topology=SELF_HOSTED_TOPOLOGY,
        root_service="db",
        fault_type="db_connection_exhaustion",
        seed=777,
    )
    engine = get_engine()
    out = engine.diagnose(inc)

    assert out.status == "DIAGNOSED"
    assert out.ranked_candidates, "Expected non-empty ranked candidates"
    assert out.ranked_candidates[0].service == "db"
    assert len(out.ranked_candidates[0].shap_values) == len(engine.ranker.feature_columns)
    assert out.causal_path and out.causal_path[0].service == "db"
    if len(out.causal_path) >= 2:
        onsets = [h.onset_sec for h in out.causal_path if h.onset_sec is not None]
        assert len(onsets) >= 2
        assert all(onsets[i] <= onsets[i + 1] + 2.0 for i in range(len(onsets) - 1)), f"Non-monotonic onsets: {onsets}"
    assert out.evidence_completeness >= 0.58
    assert out.runtime_ms < 5000


def test_abstention_gate_triggers_on_missing_root_telemetry() -> None:
    inc = generate_incident(
        incident_id="test-blind-db",
        title="Test Missing DB Telemetry",
        topology=SELF_HOSTED_TOPOLOGY,
        root_service="db",
        fault_type="db_connection_exhaustion",
        seed=778,
        drop_root_telemetry=True,
    )
    engine = get_engine()
    out = engine.diagnose(inc)

    assert out.status == "INSUFFICIENT_EVIDENCE"
    assert out.evidence_completeness < 0.58
    assert any(p.service == "db" for p in out.missing_evidence_prompts)
    assert len(out.abstention_reasons) >= 1


def test_uncertainty_metrics_math() -> None:
    y_true = np.array([1, 1, 1, 0, 1, 0, 0, 1])
    confs = np.array([0.95, 0.90, 0.85, 0.40, 0.80, 0.30, 0.25, 0.70])
    ece = compute_ece(y_true, confs, n_bins=4)
    assert 0.0 <= ece <= 1.0

    curve, aurc = compute_risk_coverage(y_true, confs)
    assert len(curve) == len(y_true)
    assert curve[-1]["coverage"] == pytest.approx(1.0)
    assert 0.0 <= aurc <= 1.0
    # Monotonically ordered top-confidence picks should yield very low initial risk
    assert curve[0]["risk"] == 0.0


def test_fastapi_endpoints_end_to_end() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        h_json = health.json()
        assert h_json["status"] == "ok"
        assert h_json["incident_count"] >= 6

        incidents = client.get("/api/incidents")
        assert incidents.status_code == 200
        items = incidents.json()
        assert len(items) >= 6

        first_id = items[0]["id"]
        diag = client.get(f"/api/incidents/{first_id}/diagnosis/latest")
        assert diag.status_code == 200
        d_json = diag.json()
        assert "ranked_candidates" in d_json
        assert "causal_edges" in d_json

        telem = client.get(f"/api/incidents/{first_id}/telemetry")
        assert telem.status_code == 200
        t_json = telem.json()
        assert len(t_json["time_grid"]) >= 10
        assert "services" in t_json and len(t_json["services"]) >= 1

        export_md = client.get(f"/api/incidents/{first_id}/export.md")
        assert export_md.status_code == 200
        assert "# Incident Postmortem:" in export_md.text
        assert "Calibrated Confidence" in export_md.text

        rerun = client.post(f"/api/incidents/{first_id}/diagnose")
        assert rerun.status_code == 200

        sim = client.post("/api/demo/simulate/missing_logs_abstention")
        assert sim.status_code == 200
        s_json = sim.json()
        assert s_json["diagnosis"]["status"] == "INSUFFICIENT_EVIDENCE"

        sim_id = s_json["incident_id"]
        deleted = client.delete(f"/api/incidents/{sim_id}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] == sim_id
        missing = client.get(f"/api/incidents/{sim_id}")
        assert missing.status_code == 404

        bench = client.get("/api/benchmarks/summary")
        assert bench.status_code == 200
        b_json = bench.json()
        assert len(b_json["baselines"]) == 5
        assert len(b_json["ablations"]) >= 4
        assert len(b_json["degradation_dropout"]) == 4
