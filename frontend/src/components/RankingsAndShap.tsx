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
      <div className="panel-header" style={{ flexWrap: 'nowrap' }}>
        <div style={{ minWidth: 0 }}>
          <h3 className="panel-title">
            {isAbstained ? 'Tentative Hypotheses & TreeSHAP' : 'Ranked Root Causes & TreeSHAP'}
          </h3>
          <p className="panel-caption">
            Click a row to inspect local LightGBM feature attributions
          </p>
        </div>
        {active && <code className="svc-token">{active.service}</code>}
      </div>

      <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 15 }}>
        <div style={{ overflowX: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Service</th>
                <th>Prob</th>
                <th>Onset</th>
                <th>Blast</th>
              </tr>
            </thead>
            <tbody>
              {candidates.slice(0, 7).map((cand) => {
                const isSel = active?.service === cand.service;
                const probPct = cand.calibrated_prob * 100;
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
                    <td className="mono" style={{ fontWeight: 700, fontSize: '0.79rem' }}>
                      {cand.service}
                    </td>
                    <td>
                      <div className="prob-cell">
                        <div className="mini-bar">
                          <div
                            className="mini-bar-fill"
                            style={{
                              width: `${Math.max(2, probPct)}%`,
                              background: cand.rank === 1 && !isAbstained ? 'var(--accent-crimson)' : 'var(--accent-teal)',
                            }}
                          />
                        </div>
                        <span className="mono" style={{ fontWeight: 600, fontSize: '0.76rem' }}>
                          {probPct.toFixed(1)}%
                        </span>
                      </div>
                    </td>
                    <td className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                      {cand.earliest_onset_sec != null ? `+${Math.round(cand.earliest_onset_sec)}s` : '—'}
                    </td>
                    <td className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                      {Math.round(cand.blast_radius_ratio * 100)}%
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {active && (
          <div style={{ paddingTop: 12, borderTop: '1px solid var(--border-hairline)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 9, gap: 8, flexWrap: 'wrap' }}>
              <h4 style={{ fontSize: '0.8rem', fontWeight: 700 }}>
                TreeSHAP Drivers — <code className="svc-token">{active.service}</code>
              </h4>
              <span style={{ fontSize: '0.69rem', color: 'var(--text-muted)' }}>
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
