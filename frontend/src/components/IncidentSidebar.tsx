import { useMemo, useState } from 'react';
import type { IncidentListItem } from '../types';

interface IncidentSidebarProps {
  incidents: IncidentListItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export function IncidentSidebar({ incidents, selectedId, onSelect }: IncidentSidebarProps) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<'ALL' | 'DIAGNOSED' | 'INSUFFICIENT_EVIDENCE'>('ALL');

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
    <aside className="panel sidebar-panel" aria-label="Incident inbox">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Incidents</h2>
          <p className="panel-caption">{incidents.length} stored runs</p>
        </div>
      </div>

      <div className="sidebar-controls">
        <input
          id="incident-search"
          type="text"
          className="search-input"
          placeholder="Search title, service, fault…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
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
          <div className="empty-state" style={{ padding: '20px 10px' }}>
            No matching incidents.
          </div>
        ) : (
          filtered.map((item) => {
            const isSelected = item.id === selectedId;
            const isAbstained = item.latest_status === 'INSUFFICIENT_EVIDENCE';
            const conf =
              item.calibrated_confidence != null ? `${Math.round(item.calibrated_confidence * 100)}%` : '—';
            const comp =
              item.evidence_completeness != null ? `${Math.round(item.evidence_completeness * 100)}%` : '—';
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
                  <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                    {item.service_count} svc
                  </span>
                </div>
                <div className="incident-item-title">{item.title}</div>
                <div className="incident-item-meta">
                  <span>{isAbstained ? `E:${comp}` : `lead:${item.top_service ?? '—'}`}</span>
                  <span>conf:{conf}</span>
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
