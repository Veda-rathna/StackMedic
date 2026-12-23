import type { CandidateRanking } from '../types';

interface RankingsAndShapProps {
  candidates: CandidateRanking[];
  selectedService: string | null;
  onSelectService: (service: string) => void;
  isAbstained: boolean;
}

export function RankingsAndShap({
  candidates,
  selectedService,
  onSelectService,
  isAbstained,
}: RankingsAndShapProps) {
  const active =
    candidates.find((c) => c.service === selectedService) ?? candidates[0] ?? null;

  const shapTop = (active?.shap_values ?? []).slice(0, 9);
  const maxAbs = Math.max(0.15, ...shapTop.map((s) => Math.abs(s.shap_value)));

  return (
    <section className="panel" aria-label="Ranked root causes and TreeSHAP attributions">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">
            {isAbstained ? 'Tentative Hypotheses & TreeSHAP' : 'Ranked Root Causes & TreeSHAP'}
          </h3>
          <p className="panel-caption">
            Click any service row to inspect its exact feature attributions
          </p>
        </div>
        {active && <span className="meta-chip">Inspecting: {active.service}</span>}
      </div>

      <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ overflowX: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Service</th>
                <th>Cal. Prob</th>
                <th>Onset</th>
                <th>Blast</th>
              </tr>
            </thead>
            <tbody>
              {candidates.slice(0, 7).map((cand) => {
                const isSel = active?.service === cand.service;
                return (
                  <tr
                    key={cand.service}
                    className={`clickable ${isSel ? 'selected-row' : ''}`}
                    onClick={() => onSelectService(cand.service)}
                  >
                    <td>
                      <span className={`rank-num ${cand.rank === 1 && !isAbstained ? 'top1' : ''}`}>
                        {cand.rank}
                      </span>
                    </td>
                    <td className="mono" style={{ fontWeight: 700, fontSize: '0.8rem' }}>
                      {cand.service}
                    </td>
                    <td className="mono" style={{ fontWeight: 600 }}>
                      {(cand.calibrated_prob * 100).toFixed(1)}%
                    </td>
                    <td className="mono" style={{ fontSize: '0.76rem', color: 'var(--text-secondary)' }}>
                      {cand.earliest_onset_sec != null ? `+${Math.round(cand.earliest_onset_sec)}s` : '—'}
                    </td>
                    <td className="mono" style={{ fontSize: '0.76rem', color: 'var(--text-secondary)' }}>
                      {Math.round(cand.blast_radius_ratio * 100)}%
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {active && (
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 10 }}>
              <h4 style={{ fontSize: '0.82rem', fontWeight: 700 }}>
                TreeSHAP Feature Contributions — <span className="mono">{active.service}</span>
              </h4>
              <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>
                <span style={{ color: 'var(--accent-crimson)', fontWeight: 700 }}>+ root cause</span> ·{' '}
                <span style={{ color: 'var(--accent-teal)', fontWeight: 700 }}>− downstream / clean</span>
              </span>
            </div>

            <div className="shap-list">
              {shapTop.map((s) => {
                const widthPct = Math.min(48, (Math.abs(s.shap_value) / maxAbs) * 48);
                const isPos = s.shap_value >= 0;
                return (
                  <div key={s.feature} className="shap-row">
                    <div className="shap-meta">
                      <span className="shap-label">{s.label}</span>
                      <span className="shap-raw-val">val={s.value.toFixed(2)}</span>
                    </div>
                    <div className="shap-track" title={`${s.feature}: SHAP ${s.shap_value.toFixed(4)}`}>
                      <div className="shap-zero" />
                      <div
                        className={`shap-bar ${isPos ? 'pos' : 'neg'}`}
                        style={{ width: `${Math.max(1.5, widthPct)}%` }}
                      />
                    </div>
                    <div
                      className="shap-num"
                      style={{ color: isPos ? 'var(--accent-crimson)' : 'var(--accent-teal)' }}
                    >
                      {isPos ? '+' : ''}
                      {s.shap_value.toFixed(2)}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
