import type { HealthInfo } from '../types';

export type ActiveTab = 'workbench' | 'simulator' | 'benchmarks';

interface HeaderNavProps {
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
  health: HealthInfo | null;
  incidentCount: number;
}

export function HeaderNav({ activeTab, onSelectTab, health, incidentCount }: HeaderNavProps) {
  return (
    <header className="app-topbar">
      <div className="topbar-inner">
        <div className="topbar-left">
          <div className="brand-group">
            <div className="brand-mark" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="5" cy="18" r="2.4" />
                <circle cx="12" cy="12" r="2.4" />
                <circle cx="19" cy="6" r="2.4" />
                <path d="M7 16.3l3.2-2.6M13.8 10.3l3.4-2.7" />
              </svg>
            </div>
            <div>
              <h1 className="brand-title">StackMedic</h1>
              <p className="brand-sub">Incident Intelligence</p>
            </div>
          </div>

          <nav className="nav-tabs" aria-label="Primary workspace navigation">
            <button
              id="tab-workbench"
              type="button"
              className={`nav-tab ${activeTab === 'workbench' ? 'active' : ''}`}
              onClick={() => onSelectTab('workbench')}
            >
              Incidents
              <span className="nav-count">{incidentCount}</span>
            </button>
            <button
              id="tab-simulator"
              type="button"
              className={`nav-tab ${activeTab === 'simulator' ? 'active' : ''}`}
              onClick={() => onSelectTab('simulator')}
            >
              Ingest &amp; Chaos Lab
            </button>
            <button
              id="tab-benchmarks"
              type="button"
              className={`nav-tab ${activeTab === 'benchmarks' ? 'active' : ''}`}
              onClick={() => onSelectTab('benchmarks')}
            >
              Model &amp; Benchmarks
            </button>
          </nav>
        </div>

        <div className="topbar-right">
          <span className="engine-pill" title="Active ranking engine and storage dialect">
            <span className="status-dot" aria-hidden="true" />
            {health ? `${health.model_version} · ${health.database_dialect.toUpperCase()}` : 'Connecting…'}
          </span>
          <button
            type="button"
            className="topbar-action"
            onClick={() => onSelectTab('simulator')}
          >
            + Ingest
          </button>
          <a
            href="https://github.com/Veda-rathna/StackMedic"
            target="_blank"
            rel="noreferrer"
            className="topbar-link"
            aria-label="StackMedic GitHub repository"
            title="View on GitHub"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
            </svg>
          </a>
        </div>
      </div>
    </header>
  );
}
