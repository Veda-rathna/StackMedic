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
}

function layoutPropagationGraph(nodes: string[], causalEdges: { source: string; target: string }[]): {
  positions: Record<string, PositionedNode>;
  width: number;
  height: number;
} {
  const preds: Record<string, string[]> = {};
  nodes.forEach((n) => {
    preds[n] = [];
  });
  causalEdges.forEach((e) => {
    if (preds[e.target] && preds[e.source]) {
      preds[e.target].push(e.source);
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
  const colStep = maxLayer >= 3 ? 215 : 245;
  const rowStep = maxRows >= 6 ? 60 : 78;
  const padX = 96;
  const padY = 44;
  const width = Math.max(620, padX * 2 + maxLayer * colStep);
  const height = Math.max(190, padY * 2 + (maxRows - 1) * rowStep);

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
      };
    });
  }

  return { positions, width, height };
}

function ServiceGlyph({ name, color }: { name: string; color: string }) {
  const lower = name.toLowerCase();
  if (lower.includes('db') || lower.includes('postgres') || lower.includes('sql')) {
    return (
      <g transform="translate(-58, -7)" stroke={color} fill="none" strokeWidth="1.4">
        <ellipse cx="6" cy="2.5" rx="5.2" ry="2.2" />
        <path d="M0.8 2.5v8.5c0 1.2 2.3 2.2 5.2 2.2s5.2-1 5.2-2.2V2.5" />
        <path d="M0.8 6.8c0 1.2 2.3 2.2 5.2 2.2s5.2-1 5.2-2.2" />
      </g>
    );
  }
  if (lower.includes('redis') || lower.includes('cache')) {
    return (
      <g transform="translate(-58, -7)" stroke={color} fill="none" strokeWidth="1.5" strokeLinejoin="round">
        <polygon points="7,0.5 1.5,8 5.8,8 4.8,13.5 10.5,6 6.2,6" />
      </g>
    );
  }
  if (lower.includes('web') || lower.includes('frontend')) {
    return (
      <g transform="translate(-58, -7)" stroke={color} fill="none" strokeWidth="1.4">
        <circle cx="6" cy="7" r="5.5" />
        <path d="M0.8 7h10.4M6 1.5c1.8 1.6 1.8 9.4 0 11M6 1.5c-1.8 1.6-1.8 9.4 0 11" />
      </g>
    );
  }
  return (
    <g transform="translate(-58, -7)" stroke={color} fill="none" strokeWidth="1.4">
      <rect x="1" y="2" width="10" height="4.2" rx="1" />
      <rect x="1" y="8" width="10" height="4.2" rx="1" />
    </g>
  );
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
  const rootOnset = diagnosis.causal_path[0]?.onset_sec ?? null;

  const truncate = (name: string) => (name.length > 14 ? `${name.slice(0, 13)}…` : name);

  return (
    <section className="panel" aria-label="Dynamic causal propagation graph">
      <div className="panel-header" style={{ flexWrap: 'nowrap' }}>
        <div style={{ minWidth: 0 }}>
          <h3 className="panel-title">Dynamic Causal Propagation Graph</h3>
          <p className="panel-caption">
            Dependency → caller (TLCC + Granger weights) · click a node to inspect
          </p>
        </div>
        <span className="meta-chip">{diagnosis.causal_edges.length} edges</span>
      </div>

      <div className="panel-body">
        <div className="graph-canvas">
          <svg viewBox={`0 0 ${width} ${height}`} width="100%" style={{ display: 'block', maxHeight: 360 }}>
            <defs>
              <marker id="arrow-muted" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
              </marker>
              <marker id="arrow-critical" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#be123c" />
              </marker>
            </defs>

            {diagnosis.causal_edges.map((edge) => {
              const p1 = positions[edge.source];
              const p2 = positions[edge.target];
              if (!p1 || !p2) return null;
              const nodeHalf = 74;
              const sx = p1.x + nodeHalf;
              const sy = p1.y;
              const tx = p2.x - nodeHalf;
              const ty = p2.y;
              const midX = (sx + tx) / 2;
              const dPath =
                tx >= sx
                  ? `M ${sx} ${sy} C ${midX} ${sy}, ${midX} ${ty}, ${tx} ${ty}`
                  : `M ${p1.x} ${p1.y - 22} Q ${(p1.x + p2.x) / 2} ${Math.min(p1.y, p2.y) - 44} ${p2.x} ${p2.y - 22}`;
              const labelX = sx + (tx - sx) * 0.28;
              const labelY = sy + (ty - sy) * 0.28 - 9;
              const isCrit = edge.on_critical_path && !isAbstained;
              const strokeW = isCrit ? 3.0 : 1.0 + edge.weight * 2.0;

              return (
                <g key={`${edge.source}->${edge.target}`}>
                  <path
                    d={dPath}
                    fill="none"
                    stroke={isCrit ? '#be123c' : '#94a3b8'}
                    strokeWidth={strokeW}
                    strokeOpacity={isCrit ? 0.94 : 0.4 + edge.weight * 0.45}
                    strokeDasharray={isCrit ? undefined : edge.weight < 0.2 ? '4 4' : undefined}
                    markerEnd={isCrit ? 'url(#arrow-critical)' : 'url(#arrow-muted)'}
                  />
                  {edge.weight >= 0.35 && (
                    <g transform={`translate(${labelX}, ${labelY})`}>
                      <rect x="-17" y="-8" width="34" height="15" rx="4" fill="#ffffff" stroke={isCrit ? '#f4a4b4' : '#dbe3ec'} />
                      <text
                        x="0"
                        y="3"
                        textAnchor="middle"
                        fontSize="9"
                        fontFamily="IBM Plex Mono, monospace"
                        fontWeight="700"
                        fill={isCrit ? '#be123c' : '#475569'}
                      >
                        {edge.weight.toFixed(2)}
                      </text>
                    </g>
                  )}
                </g>
              );
            })}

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
              let subColor = '#64748b';
              if (isBlind) {
                fill = '#fef3c7';
                stroke = '#d97706';
                subColor = '#b45309';
              } else if (isRoot && !isAbstained) {
                fill = '#ffe4e6';
                stroke = '#be123c';
                subColor = '#be123c';
              } else if (onPath && isAnom) {
                fill = '#ffedd5';
                stroke = '#c2410c';
                subColor = '#c2410c';
              } else if (isAnom) {
                fill = '#eff6ff';
                stroke = '#2563eb';
                subColor = '#1d4ed8';
              }

              return (
                <g
                  key={svc}
                  transform={`translate(${pos.x}, ${pos.y})`}
                  style={{ cursor: 'pointer' }}
                  onClick={() => onSelectService(svc)}
                >
                  {isSelected && (
                    <rect
                      x="-78"
                      y="-26"
                      width="156"
                      height="52"
                      rx="11"
                      fill="none"
                      stroke="#0f172a"
                      strokeWidth="1.8"
                      strokeDasharray="3 2"
                    />
                  )}
                  <rect
                    x="-74"
                    y="-22"
                    width="148"
                    height="44"
                    rx="8"
                    fill={fill}
                    stroke={isSelected ? '#0f172a' : stroke}
                    strokeWidth={isSelected ? 2.2 : isRoot ? 2.0 : 1.3}
                    strokeDasharray={isBlind ? '4 3' : undefined}
                  />
                  <ServiceGlyph name={svc} color={subColor} />
                  <text
                    x="8"
                    y="-3"
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight="700"
                    fontFamily="IBM Plex Mono, monospace"
                    fill="#0f172a"
                  >
                    {truncate(svc)}
                  </text>
                  <text
                    x="8"
                    y="12"
                    textAnchor="middle"
                    fontSize="9"
                    fontFamily="IBM Plex Mono, monospace"
                    fill={subColor}
                  >
                    {isBlind
                      ? 'NO TELEMETRY'
                      : info.earliest_onset_sec != null
                        ? `+${Math.round(info.earliest_onset_sec)}s · ppr ${info.ppr_score.toFixed(2)}`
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
            Root cause suspect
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
            Healthy bystander
          </span>
        </div>

        {diagnosis.causal_path.length > 0 && (
          <div className="hop-chain" aria-label="Propagation hop chain">
            <span style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', marginRight: 2 }}>
              Cascade Chain:
            </span>
            {diagnosis.causal_path.map((hop, idx) => {
              const delta =
                idx > 0 && rootOnset != null && hop.onset_sec != null
                  ? Math.round(hop.onset_sec - rootOnset)
                  : null;
              return (
                <span key={`${hop.service}-${idx}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <button
                    type="button"
                    className={`hop-pill ${hop.role}`}
                    onClick={() => onSelectService(hop.service)}
                  >
                    <span>{hop.service}</span>
                    {hop.onset_sec != null && (
                      <span style={{ opacity: 0.85, fontWeight: 500 }}>
                        +{Math.round(hop.onset_sec)}s
                        {delta != null && delta > 0 ? ` (+${delta}s lag)` : ''}
                      </span>
                    )}
                  </button>
                  {idx < diagnosis.causal_path.length - 1 && (
                    <span style={{ color: 'var(--text-muted)', fontWeight: 700 }}>→</span>
                  )}
                </span>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
