import type { HealthInfo } from '../types';

export type ActiveTab = 'workbench' | 'simulator' | 'benchmarks';

interface HeaderNavProps {
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
  health: HealthInfo | null;
}

export function HeaderNav({ activeTab, onSelectTab, health }: HeaderNavProps) {
  return (
    <header className="masthead">
      <div className="masthead-inner">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="5" cy="18" r="2.5" />
              <circle cx="12" cy="12" r="2.5" />
              <circle cx="19" cy="6" r="2.5" />
              <path d="M7 16.3l3.2-2.6M13.8 10.3l3.4-2.7" />
            </svg>
          </div>
          <div>
            <h1 className="brand-title">StackMedic</h1>
            <p className="brand-sub">Explainable AI &amp; Uncertainty-Aware Root Cause Analysis</p>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary sections">
          <button
            id="tab-workbench"
            type="button"
            className={`nav-tab ${activeTab === 'workbench' ? 'active' : ''}`}
            onClick={() => onSelectTab('workbench')}
          >
            Diagnosis Workbench
          </button>
          <button
            id="tab-simulator"
            type="button"
            className={`nav-tab ${activeTab === 'simulator' ? 'active' : ''}`}
            onClick={() => onSelectTab('simulator')}
          >
            Fault Simulator &amp; Upload
          </button>
          <button
            id="tab-benchmarks"
            type="button"
            className={`nav-tab ${activeTab === 'benchmarks' ? 'active' : ''}`}
            onClick={() => onSelectTab('benchmarks')}
          >
            RCAEval Benchmarks
          </button>
        </nav>

        <div className="meta-strip">
          {health ? (
            <>
              <span className="meta-chip" title="Loaded LightGBM Ranker artifact">
                {health.model_version}
              </span>
              <span className="meta-chip" title="Database backend">
                {health.database_dialect.toUpperCase()} · {health.incident_count} incidents
              </span>
            </>
          ) : (
            <span className="meta-chip">Connecting…</span>
          )}
        </div>
      </div>
    </header>
  );
}
