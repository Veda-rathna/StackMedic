import type { BenchmarkSummary } from '../types';

interface BenchmarksViewProps {
  data: BenchmarkSummary | null;
}

export function BenchmarksView({ data }: BenchmarksViewProps) {
  if (!data) {
    return (
      <div className="panel">
        <div className="empty-state">Loading empirical RCAEval benchmark metrics…</div>
      </div>
    );
  }

  const sm = data.baselines.find((b) => b.id === 'SM') ?? data.baselines[data.baselines.length - 1];
  const b3 = data.baselines.find((b) => b.id === 'B3') ?? sm;

  const rcW = 560;
  const rcH = 264;
  const padL = 48;
  const padR = 38;
  const padT = 18;
  const padB = 50;
  const plotW = rcW - padL - padR;
  const plotH = rcH - padT - padB;

  const rcPoints = data.risk_coverage_curve.map((pt) => {
    const x = padL + pt.coverage * plotW;
    const y = padT + (1 - pt.accuracy) * plotH;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const degW = 560;
  const degH = 264;
  const toDegX = (pct: number) => padL + (pct / 50) * plotW;
  const toDegY = (val: number) => padT + (1 - val) * plotH;
  const linePath = (vals: number[]) =>
    data.degradation_dropout
      .map((d, i) => `${i === 0 ? 'M' : 'L'} ${toDegX(d.drop_pct).toFixed(1)} ${toDegY(vals[i]).toFixed(1)}`)
      .join(' ');

  return (
    <div>
      <div className="bench-banner">
        <div>
          <h2 style={{ fontSize: '1.08rem', fontWeight: 800, letterSpacing: '-0.02em' }}>
            Model Validation &amp; Robustness Observatory
          </h2>
          <p className="panel-caption" style={{ marginTop: 3 }}>
            {data.dataset.name} · Strict incident-level split ({data.dataset.train_count} train / {data.dataset.val_count} val / {data.dataset.test_count} test) · {data.dataset.fault_types.length} fault classes
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <span className="meta-chip">{data.model_version}</span>
          <span className="meta-chip">
            Gates: E≥{Math.round((data.thresholds.tau_evidence ?? 0.58) * 100)}% · C≥{Math.round((data.thresholds.tau_conf ?? 0.48) * 100)}% · Δ≥{Math.round((data.thresholds.tau_margin ?? 0.12) * 100)}%
          </span>
        </div>
      </div>

      <div className="kpi-strip">
        <div className="kpi-card">
          <div className="kpi-label">Test AC@1 (Full)</div>
          <div className="kpi-value">{(b3.ac1 * 100).toFixed(1)}%</div>
          <div className="kpi-sub">100% coverage · n={data.dataset.test_count}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Selective AC@1</div>
          <div className="kpi-value" style={{ color: 'var(--accent-teal)' }}>
            {(sm.selective_ac1 * 100).toFixed(1)}%
          </div>
          <div className="kpi-sub">{Math.round(sm.coverage * 100)}% answered coverage</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Mean Recip. Rank</div>
          <div className="kpi-value">{sm.mrr.toFixed(3)}</div>
          <div className="kpi-sub">AC@3: {(sm.ac3 * 100).toFixed(1)}%</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">ECE (Calibration)</div>
          <div className="kpi-value">{(sm.ece ?? 0).toFixed(3)}</div>
          <div className="kpi-sub">Lower is better</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Risk–Cov AURC</div>
          <div className="kpi-value">{data.risk_coverage_aurc.toFixed(3)}</div>
          <div className="kpi-sub">Clean + 30% dropout test</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Median Latency</div>
          <div className="kpi-value">{data.median_runtime_ms}ms</div>
          <div className="kpi-sub">Per incident (CPU + SHAP)</div>
        </div>
      </div>

      <div className="split-2" style={{ marginBottom: 16 }}>
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3 className="panel-title">Baseline Comparison (Held-Out Test Split)</h3>
              <p className="panel-caption">
                Heuristics &amp; topology priors vs. anomaly classifier &amp; StackMedic LTR
              </p>
            </div>
          </div>
          <div className="panel-body">
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Method</th>
                  <th>AC@1</th>
                  <th>AC@3</th>
                  <th>MRR</th>
                  <th>Sel. AC@1</th>
                </tr>
              </thead>
              <tbody>
                {data.baselines.map((row) => (
                  <tr key={row.id} style={row.id === 'SM' ? { background: 'var(--accent-teal-bg)' } : undefined}>
                    <td className="mono" style={{ fontWeight: 700 }}>{row.id}</td>
                    <td style={{ fontWeight: row.id === 'SM' ? 700 : 500 }}>{row.name}</td>
                    <td className="mono">{(row.ac1 * 100).toFixed(1)}%</td>
                    <td className="mono">{(row.ac3 * 100).toFixed(1)}%</td>
                    <td className="mono">{row.mrr.toFixed(3)}</td>
                    <td className="mono" style={{ fontWeight: 700, color: row.id === 'SM' ? 'var(--accent-teal)' : undefined }}>
                      {(row.selective_ac1 * 100).toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div style={{ marginTop: 14, display: 'flex', flexDirection: 'column', gap: 7 }}>
              {data.baselines.map((row) => (
                <div key={`bar-${row.id}`} style={{ display: 'grid', gridTemplateColumns: '32px 1fr 44px', gap: 8, alignItems: 'center', fontSize: '0.73rem' }}>
                  <span className="mono" style={{ fontWeight: 700 }}>{row.id}</span>
                  <div className="meter-track" style={{ height: 9 }}>
                    <div
                      className="meter-fill"
                      style={{
                        width: `${row.selective_ac1 * 100}%`,
                        background: row.id === 'SM' ? 'var(--accent-teal)' : row.id === 'B3' ? 'var(--accent-blue)' : '#64748b',
                      }}
                    />
                  </div>
                  <span className="mono" style={{ textAlign: 'right' }}>{(row.selective_ac1 * 100).toFixed(0)}%</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <h3 className="panel-title">Risk–Coverage Curve (Selective Prediction)</h3>
              <p className="panel-caption">
                Accuracy rises cleanly as low-evidence incidents are abstained
              </p>
            </div>
            <span className="meta-chip">AURC {data.risk_coverage_aurc.toFixed(3)}</span>
          </div>
          <div className="panel-body">
            <div className="graph-canvas">
              <svg viewBox={`0 0 ${rcW} ${rcH}`} width="100%" style={{ display: 'block' }}>
                {[0, 0.25, 0.5, 0.75, 1].map((v) => (
                  <g key={`gy-${v}`}>
                    <line x1={padL} y1={padT + (1 - v) * plotH} x2={rcW - padR} y2={padT + (1 - v) * plotH} stroke="#e2e8f0" strokeDasharray="3 3" />
                    <text x={padL - 8} y={padT + (1 - v) * plotH + 4} textAnchor="end" fontSize="9.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
                      {Math.round(v * 100)}%
                    </text>
                  </g>
                ))}
                {[0.2, 0.4, 0.6, 0.8, 1.0].map((v) => (
                  <text key={`gx-${v}`} x={padL + v * plotW} y={rcH - 28} textAnchor="middle" fontSize="9.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
                    {Math.round(v * 100)}%
                  </text>
                ))}
                <text x={padL + plotW / 2} y={rcH - 8} textAnchor="middle" fontSize="10" fill="#475569">
                  Coverage (% Incidents Answered)
                </text>
                <polyline
                  points={rcPoints.join(' ')}
                  fill="none"
                  stroke="#0f766e"
                  strokeWidth="2.8"
                  strokeLinejoin="round"
                />
                {data.risk_coverage_curve.filter((_, i) => i % 4 === 0 || i === data.risk_coverage_curve.length - 1).map((pt, i) => (
                  <circle key={i} cx={padL + pt.coverage * plotW} cy={padT + (1 - pt.accuracy) * plotH} r="3.4" fill="#0f766e" />
                ))}
              </svg>
            </div>
            <p className="panel-caption" style={{ marginTop: 9 }}>
              Computed across held-out clean test incidents plus 30% missing-telemetry &amp; clock-jitter stressed copies (n={data.risk_coverage_curve.length}).
            </p>
          </div>
        </section>
      </div>

      <div className="split-2">
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3 className="panel-title">Missing Telemetry Stress Test (0% → 50%)</h3>
              <p className="panel-caption">
                Selective accuracy preserved while abstention rises automatically on blinded collectors
              </p>
            </div>
          </div>
          <div className="panel-body">
            <div className="graph-canvas">
              <svg viewBox={`0 0 ${degW} ${degH}`} width="100%" style={{ display: 'block' }}>
                {[0, 0.25, 0.5, 0.75, 1].map((v) => (
                  <g key={`dy-${v}`}>
                    <line x1={padL} y1={toDegY(v)} x2={degW - padR} y2={toDegY(v)} stroke="#e2e8f0" strokeDasharray="3 3" />
                    <text x={padL - 8} y={toDegY(v) + 4} textAnchor="end" fontSize="9.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
                      {Math.round(v * 100)}%
                    </text>
                  </g>
                ))}
                {data.degradation_dropout.map((d) => (
                  <text key={d.drop_pct} x={toDegX(d.drop_pct)} y={degH - 22} textAnchor="middle" fontSize="9.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
                    {d.drop_pct}% drop
                  </text>
                ))}
                <path d={linePath(data.degradation_dropout.map((d) => d.selective_ac1))} fill="none" stroke="#0f766e" strokeWidth="2.8" />
                <path d={linePath(data.degradation_dropout.map((d) => d.raw_sm_ac1))} fill="none" stroke="#1d4ed8" strokeWidth="2" strokeDasharray="5 3" />
                <path d={linePath(data.degradation_dropout.map((d) => d.b0_ac1))} fill="none" stroke="#be123c" strokeWidth="2" />
                <path d={linePath(data.degradation_dropout.map((d) => d.abstain_rate))} fill="none" stroke="#b45309" strokeWidth="2" strokeDasharray="3 3" />
              </svg>
            </div>
            <div className="graph-legend">
              <span className="legend-item"><span className="legend-swatch" style={{ background: '#0f766e' }} />SM Selective AC@1</span>
              <span className="legend-item"><span className="legend-swatch" style={{ background: '#1d4ed8' }} />SM Raw AC@1</span>
              <span className="legend-item"><span className="legend-swatch" style={{ background: '#be123c' }} />B0 Earliest Heuristic</span>
              <span className="legend-item"><span className="legend-swatch" style={{ background: '#b45309' }} />SM Abstention Rate</span>
            </div>

            <table className="data-table" style={{ marginTop: 12 }}>
              <thead>
                <tr>
                  <th>Dropout</th>
                  <th>B0 AC@1</th>
                  <th>SM Raw</th>
                  <th>SM Sel. AC@1</th>
                  <th>Abstain %</th>
                  <th>Abstain F1</th>
                </tr>
              </thead>
              <tbody>
                {data.degradation_dropout.map((d) => (
                  <tr key={`dt-${d.drop_pct}`}>
                    <td className="mono">{d.drop_pct}%</td>
                    <td className="mono">{(d.b0_ac1 * 100).toFixed(1)}%</td>
                    <td className="mono">{(d.raw_sm_ac1 * 100).toFixed(1)}%</td>
                    <td className="mono" style={{ fontWeight: 700, color: 'var(--accent-teal)' }}>{(d.selective_ac1 * 100).toFixed(1)}%</td>
                    <td className="mono">{(d.abstain_rate * 100).toFixed(1)}%</td>
                    <td className="mono">{d.abstention_f1.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <h3 className="panel-title">Clock Jitter, Ablations &amp; Feature Gain</h3>
              <p className="panel-caption">
                NTP drift + distractor log injection robustness and LightGBM global gain
              </p>
            </div>
          </div>
          <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div>
              <h4 style={{ fontSize: '0.78rem', fontWeight: 700, marginBottom: 6 }}>
                Timestamp Jitter &amp; Distractor Error Logs
              </h4>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Jitter (σ)</th>
                    <th>Noise Logs</th>
                    <th>B0 AC@1</th>
                    <th>SM Sel. AC@1</th>
                    <th>Abstain %</th>
                  </tr>
                </thead>
                <tbody>
                  {data.degradation_jitter.map((j) => (
                    <tr key={`jt-${j.jitter_sec}`}>
                      <td className="mono">±{j.jitter_sec}s</td>
                      <td className="mono">+{j.noise_logs_pct}%</td>
                      <td className="mono">{(j.b0_ac1 * 100).toFixed(1)}%</td>
                      <td className="mono" style={{ fontWeight: 700, color: 'var(--accent-teal)' }}>{(j.selective_ac1 * 100).toFixed(1)}%</td>
                      <td className="mono">{(j.abstain_rate * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div>
              <h4 style={{ fontSize: '0.78rem', fontWeight: 700, marginBottom: 6 }}>
                Component Ablation Study (Clean Test Split)
              </h4>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Variant</th>
                    <th>AC@1</th>
                    <th>AC@3</th>
                    <th>MRR</th>
                  </tr>
                </thead>
                <tbody>
                  {data.ablations.map((a, idx) => (
                    <tr key={a.variant} style={idx === 0 ? { background: 'var(--bg-subtle)' } : undefined}>
                      <td style={{ fontWeight: idx === 0 ? 700 : 500 }}>{a.variant}</td>
                      <td className="mono">{(a.ac1 * 100).toFixed(1)}%</td>
                      <td className="mono">{(a.ac3 * 100).toFixed(1)}%</td>
                      <td className="mono">{a.mrr.toFixed(3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div>
              <h4 style={{ fontSize: '0.78rem', fontWeight: 700, marginBottom: 8 }}>
                Top LightGBM Gain Feature Importances
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {data.feature_importance.slice(0, 7).map((fi) => (
                  <div key={fi.feature} style={{ display: 'grid', gridTemplateColumns: '185px 1fr 44px', gap: 8, alignItems: 'center', fontSize: '0.72rem' }}>
                    <span className="mono" style={{ color: 'var(--text-secondary)' }}>{fi.feature}</span>
                    <div className="meter-track" style={{ height: 7 }}>
                      <div
                        className="meter-fill"
                        style={{
                          width: `${Math.min(100, fi.importance * 155)}%`,
                          background: '#0f172a',
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: 'right' }}>{(fi.importance * 100).toFixed(1)}%</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
