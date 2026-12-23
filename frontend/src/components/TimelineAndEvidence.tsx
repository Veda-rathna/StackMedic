import { useMemo, useState } from 'react';
import type { DiagnosisResponse } from '../types';

interface TimelineAndEvidenceProps {
  diagnosis: DiagnosisResponse;
  selectedService: string | null;
  onClearServiceFilter: () => void;
}

const TYPE_COLORS: Record<string, string> = {
  log_anomaly: '#be123c',
  metric_spike: '#1d4ed8',
  health_fail: '#b45309',
  deploy: '#0f766e',
};

const TYPE_LABELS: Record<string, string> = {
  log_anomaly: 'LOG BURST',
  metric_spike: 'METRIC SPIKE',
  health_fail: 'HEALTH / OOM',
  deploy: 'DEPLOY',
};

export function TimelineAndEvidence({
  diagnosis,
  selectedService,
  onClearServiceFilter,
}: TimelineAndEvidenceProps) {
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [filterBySelected, setFilterBySelected] = useState<boolean>(false);

  const duration = Math.max(60, diagnosis.duration_sec);
  const servicesWithEvents = useMemo(() => {
    const active = Array.from(new Set(diagnosis.evidence_timeline.map((e) => e.service)));
    return active.length > 0 ? active : diagnosis.topology.nodes.slice(0, 6);
  }, [diagnosis]);

  const filteredEvidence = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return diagnosis.evidence_timeline.filter((ev) => {
      if (typeFilter !== 'all' && ev.evidence_type !== typeFilter) return false;
      if (filterBySelected && selectedService && ev.service !== selectedService) return false;
      if (q) {
        return (
          ev.snippet.toLowerCase().includes(q) ||
          ev.service.toLowerCase().includes(q) ||
          (ev.template_id ?? '').toLowerCase().includes(q) ||
          (ev.metric_name ?? '').toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [diagnosis.evidence_timeline, typeFilter, searchQuery, filterBySelected, selectedService]);

  const laneHeight = 27;
  const svgW = 960;
  const padL = 158;
  const padR = 24;
  const padT = 24;
  const svgH = padT + servicesWithEvents.length * laneHeight + 18;
  const plotW = svgW - padL - padR;

  const toX = (sec: number) => padL + Math.min(1, Math.max(0, sec / duration)) * plotW;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * duration));

  return (
    <section className="panel" aria-label="Synchronized evidence timeline and cited records">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">Synchronized Evidence Timeline &amp; Signal Log</h3>
          <p className="panel-caption">
            {filteredEvidence.length} of {diagnosis.evidence_timeline.length} cited Drain3 templates, PELT metric spikes, and lifecycle events
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            type="text"
            className="search-input"
            style={{ width: 185, padding: '4px 9px', fontSize: '0.74rem' }}
            placeholder="Search logs or template…"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <select
            aria-label="Filter evidence type"
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="search-input"
            style={{ width: 'auto', padding: '4px 8px', fontSize: '0.74rem' }}
          >
            <option value="all">All signal types</option>
            <option value="log_anomaly">Drain3 log anomalies</option>
            <option value="metric_spike">PELT metric spikes</option>
            <option value="health_fail">Health / OOM events</option>
            <option value="deploy">Deployments</option>
          </select>
          {selectedService && (
            <button
              type="button"
              className="btn"
              style={{ padding: '4px 9px', fontSize: '0.73rem' }}
              onClick={() => {
                if (filterBySelected) {
                  setFilterBySelected(false);
                  onClearServiceFilter();
                } else {
                  setFilterBySelected(true);
                }
              }}
            >
              {filterBySelected ? `Only: ${selectedService} ×` : `Filter: ${selectedService}`}
            </button>
          )}
        </div>
      </div>

      <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div className="graph-canvas" style={{ padding: '4px' }}>
          <svg viewBox={`0 0 ${svgW} ${svgH}`} width="100%" style={{ display: 'block' }}>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={toX(t)} y1={padT - 6} x2={toX(t)} y2={svgH - 14} stroke="#e2e8f0" strokeDasharray="3 3" />
                <text x={toX(t)} y={padT - 10} textAnchor="middle" fontSize="9.5" fontFamily="IBM Plex Mono, monospace" fill="#64748b">
                  +{t}s
                </text>
              </g>
            ))}

            {servicesWithEvents.map((svc, idx) => {
              const y = padT + idx * laneHeight + laneHeight / 2;
              const isSel = svc === selectedService;
              return (
                <g key={svc}>
                  <rect
                    x="0"
                    y={y - laneHeight / 2}
                    width={svgW}
                    height={laneHeight}
                    fill={isSel ? '#e6f6f4' : idx % 2 === 0 ? '#ffffff' : '#f8fafc'}
                  />
                  <text
                    x={padL - 10}
                    y={y + 4}
                    textAnchor="end"
                    fontSize="10"
                    fontWeight={isSel ? '700' : '500'}
                    fontFamily="IBM Plex Mono, monospace"
                    fill="#0f172a"
                  >
                    {svc.length > 18 ? `${svc.slice(0, 17)}…` : svc}
                  </text>
                  <line x1={padL} y1={y} x2={svgW - padR} y2={y} stroke="#e2e8f0" />
                </g>
              );
            })}

            {filteredEvidence.map((ev, i) => {
              const laneIdx = servicesWithEvents.indexOf(ev.service);
              if (laneIdx === -1) return null;
              const y = padT + laneIdx * laneHeight + laneHeight / 2;
              const x = toX(ev.rel_sec);
              const color = TYPE_COLORS[ev.evidence_type] ?? '#475569';
              return (
                <g key={`${ev.service}-${ev.rel_sec}-${i}`}>
                  <title>{`+${ev.rel_sec}s [${ev.service}] ${ev.snippet}`}</title>
                  {ev.evidence_type === 'metric_spike' ? (
                    <rect x={x - 3.8} y={y - 5.5} width="7.6" height="11" rx="2" fill={color} fillOpacity="0.9" />
                  ) : ev.evidence_type === 'health_fail' || ev.evidence_type === 'deploy' ? (
                    <polygon points={`${x},${y - 6.5} ${x + 5.8},${y} ${x},${y + 6.5} ${x - 5.8},${y}`} fill={color} />
                  ) : (
                    <circle cx={x} cy={y} r="4.4" fill={color} fillOpacity="0.9" />
                  )}
                </g>
              );
            })}
          </svg>
        </div>

        <div className="graph-legend" style={{ marginTop: -4 }}>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: TYPE_COLORS.log_anomaly, borderRadius: '999px' }} />
            Drain3 log anomaly
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: TYPE_COLORS.metric_spike }} />
            PELT metric spike
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: TYPE_COLORS.health_fail, transform: 'rotate(45deg)' }} />
            Health fail / OOM
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: TYPE_COLORS.deploy, transform: 'rotate(45deg)' }} />
            Deploy / restart
          </span>
        </div>

        <div style={{ overflowX: 'auto', maxHeight: 310, overflowY: 'auto', border: '1px solid var(--border-hairline)', borderRadius: 8 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Service</th>
                <th>Signal</th>
                <th>Template / Metric</th>
                <th>Score</th>
                <th>Evidence Snippet</th>
              </tr>
            </thead>
            <tbody>
              {filteredEvidence.slice(0, 50).map((ev, idx) => (
                <tr key={`${ev.timestamp}-${ev.service}-${idx}`}>
                  <td className="mono" style={{ whiteSpace: 'nowrap', fontSize: '0.74rem' }}>
                    +{ev.rel_sec.toFixed(0)}s
                  </td>
                  <td className="mono" style={{ fontWeight: 700, fontSize: '0.75rem' }}>
                    {ev.service}
                  </td>
                  <td>
                    <span className="status-badge neutral" style={{ color: TYPE_COLORS[ev.evidence_type], fontSize: '0.63rem' }}>
                      {TYPE_LABELS[ev.evidence_type] ?? ev.evidence_type}
                    </span>
                  </td>
                  <td className="mono" style={{ fontSize: '0.71rem', color: 'var(--text-secondary)' }}>
                    {ev.template_id ?? ev.metric_name ?? 'lifecycle'}
                  </td>
                  <td className="mono" style={{ fontSize: '0.74rem', fontWeight: 600 }}>
                    {ev.severity.toFixed(1)}
                  </td>
                  <td className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                    {ev.snippet}
                  </td>
                </tr>
              ))}
              {filteredEvidence.length === 0 && (
                <tr>
                  <td colSpan={6} className="empty-state" style={{ padding: 20 }}>
                    No cited signals match your current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
