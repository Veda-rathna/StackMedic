import { useMemo, useState } from 'react';
import type { IncidentListItem } from '../types';

interface IncidentSidebarProps {
  incidents: IncidentListItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const SOURCE_LABELS: Record<string, string> = {
  docker_demo: 'Docker Stack',
  rcaeval: 'Online Boutique',
  upload: 'Custom Bundle',
};

const FAULT_LABELS: Record<string, string> = {
  db_connection_exhaustion: 'DB Pool Exhaustion',
  cache_failure: 'Cache Failover',
  cpu_saturation: 'CPU Throttling',
  network_latency: 'Network Latency',
  bad_deployment: 'Deploy Regression',
  memory_leak_oom: 'OOM / Memory Leak',
};

export function IncidentSidebar({ incidents, selectedId, onSelect }: IncidentSidebarProps) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<'ALL' | 'DIAGNOSED' | 'INSUFFICIENT_EVIDENCE'>('ALL');

  const diagnosedCount = useMemo(
    () => incidents.filter((i) => i.latest_status === 'DIAGNOSED').length,
    [incidents],
  );
  const abstainedCount = useMemo(
    () => incidents.filter((i) => i.latest_status === 'INSUFFICIENT_EVIDENCE').length,
    [incidents],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return incidents.filter((item) => {
      if (filter !== 'ALL' && item.latest_status !== filter) return false;
      if (!q) return true;
      return (
        item.title.toLowerCase().includes(q) ||
        item.source.toLowerCase().includes(q) ||
        (item.top_service ?? '').toLowerCase().includes(q) ||
        (item.fault_type ?? '').toLowerCase().includes(q)
      );
    });
  }, [incidents, query, filter]);

  return (
    <aside className="panel sidebar-panel" aria-label="Incident queue">
      <div className="queue-stats">
        <div className="queue-stat">
          <div className="queue-stat-num">{incidents.length}</div>
          <div className="queue-stat-label">Total</div>
        </div>
        <div className="queue-stat">
          <div className="queue-stat-num" style={{ color: 'var(--accent-teal)' }}>{diagnosedCount}</div>
          <div className="queue-stat-label">Diagnosed</div>
        </div>
        <div className="queue-stat">
          <div className="queue-stat-num" style={{ color: 'var(--accent-amber)' }}>{abstainedCount}</div>
          <div className="queue-stat-label">Abstained</div>
        </div>
      </div>

      <div className="sidebar-controls">
        <div className="search-wrap">
          <input
            id="incident-search"
            type="text"
            className="search-input"
            placeholder="Filter incidents, service, fault…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query && (
            <button
              type="button"
              className="search-clear"
              aria-label="Clear search"
              onClick={() => setQuery('')}
            >
              ×
            </button>
          )}
        </div>
        <div className="filter-row">
          {(['ALL', 'DIAGNOSED', 'INSUFFICIENT_EVIDENCE'] as const).map((key) => (
            <button
              key={key}
              type="button"
              className={`filter-btn ${filter === key ? 'active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {key === 'ALL' ? 'All' : key === 'DIAGNOSED' ? 'Diagnosed' : 'Abstained'}
            </button>
          ))}
        </div>
      </div>

      <div className="incident-list">
        {filtered.length === 0 ? (
          <div className="empty-state" style={{ padding: '24px 10px', fontSize: '0.8rem' }}>
            No incidents match your filter.
          </div>
        ) : (
          filtered.map((item) => {
            const isSelected = item.id === selectedId;
            const isAbstained = item.latest_status === 'INSUFFICIENT_EVIDENCE';
            const conf =
              item.calibrated_confidence != null ? `${Math.round(item.calibrated_confidence * 100)}%` : '—';
            const comp =
              item.evidence_completeness != null ? `${Math.round(item.evidence_completeness * 100)}%` : '—';
            const srcLabel = SOURCE_LABELS[item.source] ?? item.source;
            const faultLabel = item.fault_type ? FAULT_LABELS[item.fault_type] ?? item.fault_type.replaceAll('_', ' ') : null;

            return (
              <button
                key={item.id}
                id={`inc-${item.id}`}
                type="button"
                className={`incident-item ${isSelected ? 'selected' : ''} ${isAbstained ? 'abstained' : ''}`}
                onClick={() => onSelect(item.id)}
              >
                <div className="incident-item-top">
                  <span className={`status-badge ${isAbstained ? 'abstained' : 'diagnosed'}`}>
                    {isAbstained ? 'Abstained' : 'Diagnosed'}
                  </span>
                  <span className="mono" style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                    {item.service_count} svc
                  </span>
                </div>
                <div className="incident-item-title">{item.title}</div>
                <div className="incident-item-tags">
                  <span>{srcLabel}</span>
                  {faultLabel && (
                    <>
                      <span>·</span>
                      <span>{faultLabel}</span>
                    </>
                  )}
                </div>
                <div className="incident-item-foot">
                  <span>
                    {isAbstained ? `Blind spot · E:${comp}` : `Root: ${item.top_service ?? '—'}`}
                  </span>
                  <span style={{ fontWeight: 700 }}>{conf}</span>
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
