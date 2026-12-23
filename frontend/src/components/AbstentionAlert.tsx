import { useState } from 'react';
import type { MissingEvidencePrompt } from '../types';

interface AbstentionAlertProps {
  reasons: string[];
  prompts: MissingEvidencePrompt[];
}

export function AbstentionAlert({ reasons, prompts }: AbstentionAlertProps) {
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const handleCopy = (cmd: string, idx: number) => {
    void navigator.clipboard?.writeText(cmd);
    setCopiedIdx(idx);
    window.setTimeout(() => setCopiedIdx(null), 1500);
  };

  return (
    <section className="abstention-panel" role="alert" aria-label="SRE diagnostic abstention runbook">
      <div className="abstention-head">
        <div>
          <h3 className="abstention-title">SRE Diagnostic Runbook — Autonomous Verdict Withheld</h3>
          <p style={{ fontSize: '0.79rem', color: '#92400e', marginTop: 2 }}>
            StackMedic detected missing or ambiguous upstream telemetry and refused to blame a downstream symptom. Run the read-only checks below before acting.
          </p>
        </div>
        <span className="status-badge abstained">Read-Only Checks</span>
      </div>

      {reasons.length > 0 && (
        <ul className="abstention-reasons">
          {reasons.map((r, i) => (
            <li key={i}>{r.replaceAll('`', '')}</li>
          ))}
        </ul>
      )}

      {prompts.length > 0 && (
        <div className="prompt-list">
          {prompts.map((p, idx) => (
            <div key={`${p.service}-${idx}`} className="prompt-row">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span className={`status-badge ${p.severity === 'high' ? 'crimson' : 'abstained'}`}>
                  {p.severity}
                </span>
                <code className="svc-token">{p.service}</code>
                <span style={{ fontSize: '0.79rem', color: 'var(--text-secondary)' }}>
                  {p.reason.replaceAll('`', '')}
                </span>
              </div>
              <div className="prompt-cmd-line">
                <code>{p.suggested_command}</code>
                <button
                  type="button"
                  className="copy-mini"
                  onClick={() => handleCopy(p.suggested_command, idx)}
                >
                  {copiedIdx === idx ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
