import type { IncidentTelemetryResponse, ServiceMetricSeries } from '../types';

interface ServiceTelemetryPanelProps {
  services: string[];
  selectedService: string | null;
  onSelectService: (service: string) => void;
  telemetry: IncidentTelemetryResponse | null;
  blindSpots: Set<string>;
}

const METRIC_META: Record<string, { label: string; unit: string; color: string; fill: string }> = {
  latency_ms: { label: 'Latency', unit: 'ms', color: '#1d4ed8', fill: 'rgba(29, 78, 216, 0.10)' },
  error_rate: { label: 'Error Rate', unit: '%', color: '#be123c', fill: 'rgba(190, 18, 60, 0.10)' },
  cpu_pct: { label: 'CPU Utilization', unit: '%', color: '#0f766e', fill: 'rgba(15, 118, 110, 0.10)' },
  mem_pct: { label: 'Memory Usage', unit: '%', color: '#b45309', fill: 'rgba(180, 83, 9, 0.10)' },
};

function MetricSparkChart({
  name,
  series,
  timeGrid,
  baselineEndSec,
}: {
  name: string;
  series: ServiceMetricSeries;
  timeGrid: number[];
  baselineEndSec: number;
}) {
  const meta = METRIC_META[name] ?? { label: name, unit: '', color: '#334155', fill: 'rgba(51,65,85,0.08)' };
  const w = 260;
  const h = 112;
  const padL = 34;
  const padR = 10;
  const padT = 12;
  const padB = 22;
  const pw = w - padL - padR;
  const ph = h - padT - padB;

  const maxT = Math.max(1, timeGrid[timeGrid.length - 1] ?? 180);
  const rawMax = Math.max(...series.values, series.baseline * 1.25, 1);
  const rawMin = Math.max(0, Math.min(...series.values, series.baseline * 0.7) * 0.85);
  const span = Math.max(1, rawMax - rawMin);

  const toX = (t: number) => padL + (t / maxT) * pw;
  const toY = (v: number) => padT + (1 - (v - rawMin) / span) * ph;

  const pts = series.values.map((v, i) => `${toX(timeGrid[i] ?? 0).toFixed(1)},${toY(v).toFixed(1)}`);
  const lineD = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p}`).join(' ');
  const areaD = `${lineD} L ${toX(timeGrid[timeGrid.length - 1] ?? maxT).toFixed(1)} ${(padT + ph).toFixed(1)} L ${padL} ${(padT + ph).toFixed(1)} Z`;

  const baseEndX = toX(Math.min(baselineEndSec, maxT));
  const baseLineY = toY(series.baseline);
  const onsetX = series.onset_sec != null ? toX(series.onset_sec) : null;
  const isAnomalous = series.onset_sec != null;

  return (
    <div className="metric-chart-card">
      <div className="metric-chart-head">
        <span className="metric-chart-name">{meta.label}</span>
        <span className="metric-chart-stat" style={isAnomalous ? { color: meta.color, fontWeight: 700 } : undefined}>
          peak {series.peak.toFixed(1)}{meta.unit}
          {isAnomalous ? ` · +${Math.round(series.onset_sec!)}s` : ''}
        </span>
      </div>

      <svg viewBox={`0 0 ${w} ${h}`} width="100%" style={{ display: 'block' }}>
        {/* Shaded baseline training slice */}
        <rect x={padL} y={padT} width={Math.max(0, baseEndX - padL)} height={ph} fill="#e2e8f0" fillOpacity="0.45" />

        {/* Horizontal bounds */}
        <line x1={padL} y1={padT} x2={w - padR} y2={padT} stroke="#e2e8f0" strokeWidth="0.8" />
        <line x1={padL} y1={padT + ph} x2={w - padR} y2={padT + ph} stroke="#cbd5e1" strokeWidth="0.9" />

        {/* Baseline median dashed line */}
        <line
          x1={padL}
          y1={baseLineY}
          x2={w - padR}
          y2={baseLineY}
          stroke="#64748b"
          strokeWidth="0.9"
          strokeDasharray="3 3"
        />

        {/* Area and curve */}
        <path d={areaD} fill={meta.fill} />
        <path d={lineD} fill="none" stroke={meta.color} strokeWidth="1.9" strokeLinejoin="round" />

        {/* PELT onset marker */}
        {onsetX != null && (
          <g>
            <line x1={onsetX} y1={padT} x2={onsetX} y2={padT + ph} stroke="#be123c" strokeWidth="1.3" strokeDasharray="3 2" />
            <circle cx={onsetX} cy={padT + 4} r="3" fill="#be123c" />
          </g>
        )}

        {/* Y axis labels */}
        <text x={padL - 4} y={padT + 4} textAnchor="end" fontSize="8.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
          {rawMax >= 100 ? Math.round(rawMax) : rawMax.toFixed(0)}
        </text>
        <text x={padL - 4} y={padT + ph} textAnchor="end" fontSize="8.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
          {rawMin >= 100 ? Math.round(rawMin) : rawMin.toFixed(0)}
        </text>

        {/* X axis ticks */}
        <text x={padL} y={h - 6} fontSize="8.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">0s</text>
        <text x={(padL + w - padR) / 2} y={h - 6} textAnchor="middle" fontSize="8.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
          {Math.round(maxT / 2)}s
        </text>
        <text x={w - padR} y={h - 6} textAnchor="end" fontSize="8.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
          {Math.round(maxT)}s
        </text>
      </svg>

      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.67rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)', marginTop: 3 }}>
        <span>base {series.baseline.toFixed(1)}{meta.unit}</span>
        <span>{isAnomalous ? `PELT z=${series.peak_z.toFixed(1)}` : 'stable'}</span>
      </div>
    </div>
  );
}

export function ServiceTelemetryPanel({
  services,
  selectedService,
  onSelectService,
  telemetry,
  blindSpots,
}: ServiceTelemetryPanelProps) {
  const activeSvc = selectedService ?? services[0] ?? null;
  const svcData = activeSvc && telemetry ? telemetry.services[activeSvc] : null;
  const metricEntries = svcData ? Object.entries(svcData.metrics) : [];
  const orderedNames = ['latency_ms', 'error_rate', 'cpu_pct', 'mem_pct'];
  metricEntries.sort((a, b) => {
    const ia = orderedNames.indexOf(a[0]);
    const ib = orderedNames.indexOf(b[0]);
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  });

  return (
    <section className="panel" aria-label="Service telemetry metrics inspector">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">
            Service Telemetry Inspector — <code className="svc-token">{activeSvc ?? '—'}</code>
          </h3>
          <p className="panel-caption">
            Shaded region = normal baseline window · dashed red vertical line = detected PELT change-point onset
          </p>
        </div>
        <div className="svc-switcher" role="tablist" aria-label="Select service telemetry">
          {services.map((svc) => (
            <button
              key={svc}
              type="button"
              role="tab"
              aria-selected={svc === activeSvc}
              className={`svc-pill ${svc === activeSvc ? 'active' : ''} ${blindSpots.has(svc) ? 'blind' : ''}`}
              onClick={() => onSelectService(svc)}
            >
              {svc}
            </button>
          ))}
        </div>
      </div>

      <div className="panel-body">
        {!telemetry || !svcData ? (
          <div className="empty-state" style={{ padding: 20 }}>Loading telemetry streams…</div>
        ) : !svcData.has_metrics && !svcData.has_logs ? (
          <div className="blind-spot-box">
            <strong style={{ fontSize: '0.88rem' }}>No Telemetry Stream Received — Collector Blind Spot</strong>
            <p style={{ fontSize: '0.79rem', marginTop: 4 }}>
              Zero logs and zero metric samples arrived for <code className="svc-token">{activeSvc}</code> during this incident window.
              StackMedic uses this blind-spot signal to gate abstention instead of falsely blaming downstream callers.
            </p>
          </div>
        ) : metricEntries.length === 0 ? (
          <div className="empty-state" style={{ padding: 20 }}>
            No numeric metrics reported for <code className="svc-token">{activeSvc}</code> ({svcData.log_count} log lines ingested).
          </div>
        ) : (
          <div className="telemetry-grid">
            {metricEntries.slice(0, 4).map(([name, series]) => (
              <MetricSparkChart
                key={`${activeSvc}-${name}`}
                name={name}
                series={series}
                timeGrid={telemetry.time_grid}
                baselineEndSec={telemetry.baseline_end_sec}
              />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
