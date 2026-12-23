import { useMemo } from 'react';
import type { DiagnosisResponse } from '../types';

interface CausalGraphViewProps {
  diagnosis: DiagnosisResponse;
  selectedService: string | null;
  onSelectService: (service: string) => void;
}

interface PositionedNode {
  service: string;
  x: number;
  y: number;
  layer: number;
}

function layoutPropagationGraph(nodes: string[], causalEdges: { source: string; target: string }[]): {
  positions: Record<string, PositionedNode>;
  width: number;
  height: number;
} {
  // Compute longest-path depth from pure dependencies (in-degree 0 in propagation graph)
  const preds: Record<string, string[]> = {};
  const succs: Record<string, string[]> = {};
  nodes.forEach((n) => {
    preds[n] = [];
    succs[n] = [];
  });
  causalEdges.forEach((e) => {
    if (preds[e.target] && succs[e.source]) {
      preds[e.target].push(e.source);
      succs[e.source].push(e.target);
    }
  });

  const depth: Record<string, number> = {};
  const computeDepth = (n: string, visiting: Set<string>): number => {
    if (depth[n] != null) return depth[n];
    if (visiting.has(n)) return 0;
    visiting.add(n);
    const ps = preds[n] ?? [];
    const d = ps.length === 0 ? 0 : 1 + Math.max(...ps.map((p) => computeDepth(p, visiting)));
    visiting.delete(n);
    depth[n] = d;
    return d;
  };
  nodes.forEach((n) => computeDepth(n, new Set()));

  const maxLayer = Math.max(0, ...Object.values(depth));
  const layers: Record<number, string[]> = {};
  nodes.forEach((n) => {
    const l = depth[n] ?? 0;
    layers[l] = layers[l] ?? [];
    layers[l].push(n);
  });

  const maxRows = Math.max(1, ...Object.values(layers).map((arr) => arr.length));
  const colStep = maxLayer >= 3 ? 210 : 250;
  const rowStep = maxRows >= 6 ? 68 : 88;
  const padX = 105;
  const padY = 58;
  const width = Math.max(660, padX * 2 + maxLayer * colStep);
  const height = Math.max(270, padY * 2 + (maxRows - 1) * rowStep);

  const positions: Record<string, PositionedNode> = {};
  for (let l = 0; l <= maxLayer; l += 1) {
    const arr = (layers[l] ?? []).sort();
    const x = maxLayer === 0 ? width / 2 : padX + l * ((width - padX * 2) / maxLayer);
    const totalH = (arr.length - 1) * rowStep;
    const startY = (height - totalH) / 2;
    arr.forEach((svc, idx) => {
      positions[svc] = {
        service: svc,
        x,
        y: startY + idx * rowStep,
        layer: l,
      };
    });
  }

  return { positions, width, height };
}

export function CausalGraphView({ diagnosis, selectedService, onSelectService }: CausalGraphViewProps) {
  const { positions, width, height } = useMemo(
    () => layoutPropagationGraph(diagnosis.topology.nodes, diagnosis.causal_edges),
    [diagnosis.topology.nodes, diagnosis.causal_edges],
  );

  const nodeMap = useMemo(() => {
    const m: Record<string, (typeof diagnosis.causal_nodes)[number]> = {};
    diagnosis.causal_nodes.forEach((n) => {
      m[n.service] = n;
    });
    return m;
  }, [diagnosis.causal_nodes]);

  const topService = diagnosis.ranked_candidates[0]?.service ?? null;
  const isAbstained = diagnosis.status === 'INSUFFICIENT_EVIDENCE';
  const pathSet = new Set(diagnosis.causal_path.map((p) => p.service));

  const truncate = (name: string) => (name.length > 16 ? `${name.slice(0, 15)}…` : name);

  return (
    <section className="panel" aria-label="Dynamic causal propagation graph">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">Dynamic Causal Propagation Graph</h3>
          <p className="panel-caption">
            Arrows flow from dependency → caller using TLCC + Granger causality weights (click a service to inspect)
          </p>
        </div>
        <span className="meta-chip">{diagnosis.causal_edges.length} edges</span>
      </div>

      <div className="panel-body">
        <div className="graph-canvas">
          <svg viewBox={`0 0 ${width} ${height}`} width="100%" style={{ display: 'block', minHeight: 250 }}>
            <defs>
              <marker id="arrow-muted" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
              </marker>
              <marker id="arrow-critical" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#be123c" />
              </marker>
            </defs>

            {/* Causal Propagation Edges */}
            {diagnosis.causal_edges.map((edge) => {
              const p1 = positions[edge.source];
              const p2 = positions[edge.target];
              if (!p1 || !p2) return null;
              const nodeW = 70;
              const sx = p1.x + nodeW;
              const sy = p1.y;
              const tx = p2.x - nodeW;
              const ty = p2.y;
              const midX = (sx + tx) / 2;
              const dPath =
                tx >= sx
                  ? `M ${sx} ${sy} C ${midX} ${sy}, ${midX} ${ty}, ${tx} ${ty}`
                  : `M ${p1.x} ${p1.y - 22} Q ${(p1.x + p2.x) / 2} ${Math.min(p1.y, p2.y) - 48} ${p2.x} ${p2.y - 22}`;
              const labelX = sx + (tx - sx) * 0.32;
              const labelY = sy + (ty - sy) * 0.32 - 8;
              const isCrit = edge.on_critical_path && !isAbstained;
              const strokeW = isCrit ? 3.2 : 1.0 + edge.weight * 2.2;
              return (
                <g key={`${edge.source}->${edge.target}`}>
                  <path
                    d={dPath}
                    fill="none"
                    stroke={isCrit ? '#be123c' : '#94a3b8'}
                    strokeWidth={strokeW}
                    strokeOpacity={isCrit ? 0.95 : 0.45 + edge.weight * 0.4}
                    strokeDasharray={isCrit ? undefined : edge.weight < 0.2 ? '4 4' : undefined}
                    markerEnd={isCrit ? 'url(#arrow-critical)' : 'url(#arrow-muted)'}
                  />
                  {edge.weight >= 0.35 && (
                    <g transform={`translate(${labelX}, ${labelY})`}>
                      <rect x="-18" y="-9" width="36" height="16" rx="4" fill="#ffffff" fillOpacity="0.9" stroke={isCrit ? '#f4a4b4' : '#e2e8f0'} />
                      <text
                        x="0"
                        y="3"
                        textAnchor="middle"
                        fontSize="9.5"
                        fontFamily="IBM Plex Mono, monospace"
                        fontWeight="600"
                        fill={isCrit ? '#be123c' : '#475569'}
                      >
                        {edge.weight.toFixed(2)}
                      </text>
                    </g>
                  )}
                </g>
              );
            })}

            {/* Service Nodes */}
            {diagnosis.topology.nodes.map((svc) => {
              const pos = positions[svc];
              const info = nodeMap[svc];
              if (!pos || !info) return null;
              const isRoot = svc === topService;
              const isBlind = info.is_blind_spot;
              const isSelected = svc === selectedService;
              const onPath = pathSet.has(svc);
              const isAnom = info.earliest_onset_sec != null;

              let fill = '#ffffff';
              let stroke = '#94a3b8';
              let badgeColor = '#64748b';
              if (isBlind) {
                fill = '#fef3c7';
                stroke = '#d97706';
                badgeColor = '#b45309';
              } else if (isRoot && !isAbstained) {
                fill = '#ffe4e6';
                stroke = '#be123c';
                badgeColor = '#be123c';
              } else if (onPath && isAnom) {
                fill = '#ffedd5';
                stroke = '#c2410c';
                badgeColor = '#c2410c';
              } else if (isAnom) {
                fill = '#eff6ff';
                stroke = '#2563eb';
                badgeColor = '#1d4ed8';
              }

              return (
                <g
                  key={svc}
                  transform={`translate(${pos.x}, ${pos.y})`}
                  style={{ cursor: 'pointer' }}
                  onClick={() => onSelectService(svc)}
                >
                  <rect
                    x="-70"
                    y="-22"
                    width="140"
                    height="44"
                    rx="8"
                    fill={fill}
                    stroke={isSelected ? '#0f172a' : stroke}
                    strokeWidth={isSelected ? 2.5 : isRoot ? 2.2 : 1.4}
                    strokeDasharray={isBlind ? '4 3' : undefined}
                  />
                  <text
                    x="0"
                    y="-3"
                    textAnchor="middle"
                    fontSize="11.5"
                    fontWeight="700"
                    fontFamily="IBM Plex Mono, monospace"
                    fill="#0f172a"
                  >
                    {truncate(svc)}
                  </text>
                  <text
                    x="0"
                    y="12"
                    textAnchor="middle"
                    fontSize="9.5"
                    fontFamily="IBM Plex Mono, monospace"
                    fill={badgeColor}
                  >
                    {isBlind
                      ? 'NO TELEMETRY'
                      : info.earliest_onset_sec != null
                        ? `onset +${Math.round(info.earliest_onset_sec)}s · ppr ${info.ppr_score.toFixed(2)}`
                        : `healthy · ppr ${info.ppr_score.toFixed(2)}`}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="graph-legend">
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#ffe4e6', border: '1px solid #be123c' }} />
            Root cause candidate
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#ffedd5', border: '1px solid #c2410c' }} />
            Propagated symptom
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#fef3c7', border: '1px dashed #d97706' }} />
            Telemetry blind spot
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#ffffff', border: '1px solid #94a3b8' }} />
            Healthy / baseline
          </span>
        </div>

        {diagnosis.causal_path.length > 0 && (
          <div className="path-chips" aria-label="Highlighted causal propagation chain">
            <span style={{ fontSize: '0.73rem', fontWeight: 700, color: 'var(--text-muted)', marginRight: 4 }}>
              Causal Chain:
            </span>
            {diagnosis.causal_path.map((hop, idx) => (
              <span key={`${hop.service}-${idx}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <button
                  type="button"
                  className={`path-chip ${hop.role}`}
                  style={{ cursor: 'pointer' }}
                  onClick={() => onSelectService(hop.service)}
                >
                  {hop.service}
                  {hop.onset_sec != null ? ` (+${Math.round(hop.onset_sec)}s)` : ''}
                </button>
                {idx < diagnosis.causal_path.length - 1 && (
                  <span style={{ color: 'var(--text-muted)', fontWeight: 700 }}>→</span>
                )}
              </span>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
