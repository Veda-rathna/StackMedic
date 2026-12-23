import type { ReactNode } from 'react';
import type { DiagnosisResponse } from '../types';

interface VerdictBannerProps {
  diagnosis: DiagnosisResponse;
  isRerunning: boolean;
  canDelete: boolean;
  onRerun: () => void;
  onExportMd: () => void;
  onDelete: () => void;
}

const SOURCE_DISPLAY: Record<string, string> = {
  docker_demo: 'Docker Stack',
  rcaeval: 'RCAEval Suite',
  upload: 'Custom Upload',
};

function renderFormattedSummary(text: string): ReactNode[] {
  const normalized = text.replaceAll(' -> ', ' → ');
  const parts = normalized.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={idx} className="svc-token">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function VerdictBanner({
  diagnosis,
  isRerunning,
  canDelete,
  onRerun,
  onExportMd,
  onDelete,
}: VerdictBannerProps) {
  const isAbstained = diagnosis.status === 'INSUFFICIENT_EVIDENCE';
  const confPct = Math.round(diagnosis.calibrated_confidence * 100);
  const compPct = Math.round(diagnosis.evidence_completeness * 100);
  const marginPct = Math.round(diagnosis.top1_top2_margin * 100);

  const tauConfPct = Math.round((diagnosis.thresholds.tau_conf ?? 0.48) * 100);
  const tauEvPct = Math.round((diagnosis.thresholds.tau_evidence ?? 0.58) * 100);
  const tauMarginPct = Math.round((diagnosis.thresholds.tau_margin ?? 0.12) * 100);

  const topSvc = diagnosis.ranked_candidates[0]?.service ?? '—';

  return (
    <section className="verdict-panel" aria-label="Diagnostic verdict summary">
      <div className="verdict-top-row">
        <div style={{ minWidth: 0, flex: '1 1 480px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
            <span className={`status-badge ${isAbstained ? 'abstained' : 'diagnosed'}`}>
              {isAbstained ? 'Verdict Withheld — Insufficient Evidence' : 'Root Cause Diagnosed'}
            </span>
            <span className="status-badge neutral">
              {SOURCE_DISPLAY[diagnosis.source] ?? diagnosis.source}
            </span>
            {diagnosis.fault_type && (
              <span className="status-badge neutral">{diagnosis.fault_type.replaceAll('_', ' ')}</span>
            )}
            <span className="meta-chip">
              {isAbstained ? 'Unverified lead' : 'Primary suspect'}: <strong>{topSvc}</strong>
            </span>
          </div>
          <h2 className="verdict-heading">{diagnosis.title}</h2>
          <p className="verdict-summary" style={{ marginTop: 7 }}>
            {renderFormattedSummary(diagnosis.summary_text)}
          </p>
        </div>

        <div className="action-bar">
          <button
            id="btn-export-md"
            type="button"
            className="btn"
            onClick={onExportMd}
          >
            Export Postmortem (.md)
          </button>
          <button
            id="btn-rerun-diagnosis"
            type="button"
            className="btn btn-primary"
            disabled={isRerunning}
            onClick={onRerun}
          >
            {isRerunning ? 'Re-running…' : 'Re-run Diagnosis'}
          </button>
          {canDelete && (
            <button
              id="btn-delete-incident"
              type="button"
              className="btn btn-danger-ghost"
              title="Delete this incident"
              onClick={onDelete}
            >
              Delete
            </button>
          )}
        </div>
      </div>

      <div className="gauge-grid">
        <div className="gauge-card">
          <div className="gauge-label">
            <span>Calibrated Confidence</span>
            <span className="gauge-val">{confPct}%</span>
          </div>
          <div className="meter-track">
            <div
              className="meter-fill"
              style={{
                width: `${confPct}%`,
                background: confPct >= tauConfPct ? 'var(--accent-teal)' : 'var(--accent-amber)',
              }}
            />
            <span className="threshold-tick" style={{ left: `${tauConfPct}%` }} title={`Threshold: ${tauConfPct}%`} />
          </div>
          <div className="gauge-foot">gate threshold ≥ {tauConfPct}%</div>
        </div>

        <div className="gauge-card">
          <div className="gauge-label">
            <span>Evidence Completeness</span>
            <span className="gauge-val">{compPct}%</span>
          </div>
          <div className="meter-track">
            <div
              className="meter-fill"
              style={{
                width: `${compPct}%`,
                background: compPct >= tauEvPct ? 'var(--accent-teal)' : 'var(--accent-crimson)',
              }}
            />
            <span className="threshold-tick" style={{ left: `${tauEvPct}%` }} title={`Threshold: ${tauEvPct}%`} />
          </div>
          <div className="gauge-foot">gate threshold ≥ {tauEvPct}%</div>
        </div>

        <div className="gauge-card">
          <div className="gauge-label">
            <span>Top-1 / Top-2 Margin</span>
            <span className="gauge-val">{marginPct}%</span>
          </div>
          <div className="meter-track">
            <div
              className="meter-fill"
              style={{
                width: `${Math.min(100, marginPct)}%`,
                background: marginPct >= tauMarginPct ? 'var(--accent-blue)' : 'var(--accent-amber)',
              }}
            />
            <span className="threshold-tick" style={{ left: `${tauMarginPct}%` }} title={`Threshold: ${tauMarginPct}%`} />
          </div>
          <div className="gauge-foot">ambiguity floor ≥ {tauMarginPct}%</div>
        </div>

        <div className="gauge-card">
          <div className="gauge-label">
            <span>Inference Latency</span>
            <span className="gauge-val">{diagnosis.runtime_ms} ms</span>
          </div>
          <div style={{ fontSize: '0.73rem', color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)', marginTop: 4 }}>
            window {diagnosis.duration_sec}s · {diagnosis.topology.nodes.length} services
          </div>
          <div className="gauge-foot">{diagnosis.evidence_timeline.length} cited signals extracted</div>
        </div>
      </div>
    </section>
  );
}
