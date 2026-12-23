import type { DiagnosisResponse } from '../types';

interface VerdictBannerProps {
  diagnosis: DiagnosisResponse;
  isRerunning: boolean;
  onRerun: () => void;
}

export function VerdictBanner({ diagnosis, isRerunning, onRerun }: VerdictBannerProps) {
  const isAbstained = diagnosis.status === 'INSUFFICIENT_EVIDENCE';
  const confPct = Math.round(diagnosis.calibrated_confidence * 100);
  const compPct = Math.round(diagnosis.evidence_completeness * 100);
  const marginPct = Math.round(diagnosis.top1_top2_margin * 100);
  const topSvc = diagnosis.ranked_candidates[0]?.service ?? '—';

  return (
    <section className="verdict-banner" aria-label="Diagnostic verdict summary">
      <div>
        <div className="verdict-title-row">
          <span className={`status-badge ${isAbstained ? 'abstained' : 'diagnosed'}`}>
            {isAbstained ? 'Insufficient Evidence — Abstained' : 'Diagnosed'}
          </span>
          <span className="status-badge neutral">{diagnosis.source}</span>
          {diagnosis.fault_type && (
            <span className="status-badge neutral">{diagnosis.fault_type.replaceAll('_', ' ')}</span>
          )}
        </div>
        <h2 className="verdict-heading">{diagnosis.title}</h2>
        <p className="verdict-summary" style={{ marginTop: 6 }}>
          {diagnosis.summary_text}
        </p>
        <div className="verdict-tags">
          <span className="meta-chip">
            {isAbstained ? 'Unverified lead' : 'Root cause #1'}: <strong>{topSvc}</strong>
          </span>
          <span className="meta-chip">Runtime: {diagnosis.runtime_ms} ms</span>
          <span className="meta-chip">Window: {diagnosis.duration_sec}s</span>
          <button
            id="btn-rerun-diagnosis"
            type="button"
            className="btn"
            disabled={isRerunning}
            onClick={onRerun}
          >
            {isRerunning ? 'Re-running…' : 'Re-run Engine'}
          </button>
        </div>
      </div>

      <div className="metrics-cluster">
        <div className="meter-block">
          <div className="meter-label">
            <span>Calibrated Confidence</span>
            <span className="meter-val">{confPct}%</span>
          </div>
          <div className="meter-track">
            <div
              className="meter-fill"
              style={{
                width: `${confPct}%`,
                background: confPct >= (diagnosis.thresholds.tau_conf ?? 0.48) * 100 ? 'var(--accent-teal)' : 'var(--accent-amber)',
              }}
            />
          </div>
        </div>

        <div className="meter-block">
          <div className="meter-label">
            <span>Evidence Completeness</span>
            <span className="meter-val">{compPct}%</span>
          </div>
          <div className="meter-track">
            <div
              className="meter-fill"
              style={{
                width: `${compPct}%`,
                background: compPct >= (diagnosis.thresholds.tau_evidence ?? 0.58) * 100 ? 'var(--accent-teal)' : 'var(--accent-crimson)',
              }}
            />
          </div>
        </div>

        <div className="meter-block">
          <div className="meter-label">
            <span>Top-1 / Top-2 Margin</span>
            <span className="meter-val">{marginPct}%</span>
          </div>
          <div className="meter-track">
            <div
              className="meter-fill"
              style={{
                width: `${Math.min(100, marginPct * 1.4)}%`,
                background: marginPct >= (diagnosis.thresholds.tau_margin ?? 0.12) * 100 ? 'var(--accent-blue)' : 'var(--accent-amber)',
              }}
            />
          </div>
        </div>

        <div className="meter-block">
          <div className="meter-label">
            <span>Abstention Gate</span>
            <span className="meter-val">E≥{Math.round((diagnosis.thresholds.tau_evidence ?? 0.58) * 100)}%</span>
          </div>
          <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
            C≥{Math.round((diagnosis.thresholds.tau_conf ?? 0.48) * 100)}% · Δ≥{Math.round((diagnosis.thresholds.tau_margin ?? 0.12) * 100)}%
          </div>
        </div>
      </div>
    </section>
  );
}
