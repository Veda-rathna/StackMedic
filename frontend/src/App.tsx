import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { AbstentionAlert } from './components/AbstentionAlert';
import { BenchmarksView } from './components/BenchmarksView';
import { CausalGraphView } from './components/CausalGraphView';
import { HeaderNav, type ActiveTab } from './components/HeaderNav';
import { IncidentSidebar } from './components/IncidentSidebar';
import { RankingsAndShap } from './components/RankingsAndShap';
import { SimulatorAndUploadView } from './components/SimulatorAndUploadView';
import { TimelineAndEvidence } from './components/TimelineAndEvidence';
import { VerdictBanner } from './components/VerdictBanner';
import type {
  BenchmarkSummary,
  DemoScenario,
  DiagnosisResponse,
  HealthInfo,
  IncidentListItem,
} from './types';

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('workbench');
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [incidents, setIncidents] = useState<IncidentListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [diagnosis, setDiagnosis] = useState<DiagnosisResponse | null>(null);
  const [selectedService, setSelectedService] = useState<string | null>(null);
  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [benchmarks, setBenchmarks] = useState<BenchmarkSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [rerunning, setRerunning] = useState(false);

  const loadIncidentDiagnosis = useCallback(async (id: string) => {
    setError(null);
    try {
      const diag = await api.getLatestDiagnosis(id);
      setDiagnosis(diag);
      setSelectedService(diag.ranked_candidates[0]?.service ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load diagnosis.');
    }
  }, []);

  const refreshInbox = useCallback(async (selectId?: string) => {
    const [h, list] = await Promise.all([api.health(), api.listIncidents()]);
    setHealth(h);
    setIncidents(list);
    const target = selectId ?? (list.length > 0 ? list[0].id : null);
    if (target) {
      setSelectedId(target);
      await loadIncidentDiagnosis(target);
    }
  }, [loadIncidentDiagnosis]);

  useEffect(() => {
    const bootstrap = async () => {
      setLoading(true);
      try {
        const [scens, bench] = await Promise.all([
          api.listScenarios(),
          api.getBenchmarks().catch(() => null),
        ]);
        setScenarios(scens);
        setBenchmarks(bench);
        await refreshInbox();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to connect to StackMedic API.');
      } finally {
        setLoading(false);
      }
    };
    void bootstrap();
  }, [refreshInbox]);

  const handleSelectIncident = async (id: string) => {
    setSelectedId(id);
    await loadIncidentDiagnosis(id);
  };

  const handleRerun = async () => {
    if (!selectedId) return;
    setRerunning(true);
    setError(null);
    try {
      const diag = await api.rerunDiagnosis(selectedId);
      setDiagnosis(diag);
      setSelectedService(diag.ranked_candidates[0]?.service ?? null);
      const list = await api.listIncidents();
      setIncidents(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Re-run failed.');
    } finally {
      setRerunning(false);
    }
  };

  const handleSimulate = async (key: string) => {
    setError(null);
    const res = await api.simulateScenario(key);
    await refreshInbox(res.incident_id);
    setActiveTab('workbench');
  };

  const handleUpload = async (payload: unknown) => {
    setError(null);
    const res = await api.createIncident(payload);
    await refreshInbox(res.id);
    setActiveTab('workbench');
  };

  return (
    <div className="app-shell">
      <HeaderNav activeTab={activeTab} onSelectTab={setActiveTab} health={health} />

      <main className="main-content">
        {error && <div className="error-banner">{error}</div>}

        {activeTab === 'workbench' && (
          <div className="workbench-grid">
            <IncidentSidebar
              incidents={incidents}
              selectedId={selectedId}
              onSelect={(id) => void handleSelectIncident(id)}
            />

            <div className="detail-stack">
              {loading && !diagnosis ? (
                <div className="panel">
                  <div className="empty-state">Loading StackMedic diagnosis engine…</div>
                </div>
              ) : diagnosis ? (
                <>
                  <VerdictBanner
                    diagnosis={diagnosis}
                    isRerunning={rerunning}
                    onRerun={() => void handleRerun()}
                  />

                  {diagnosis.status === 'INSUFFICIENT_EVIDENCE' && (
                    <AbstentionAlert
                      reasons={diagnosis.abstention_reasons}
                      prompts={diagnosis.missing_evidence_prompts}
                    />
                  )}

                  <div className="split-graph-side">
                    <CausalGraphView
                      diagnosis={diagnosis}
                      selectedService={selectedService}
                      onSelectService={setSelectedService}
                    />
                    <RankingsAndShap
                      candidates={diagnosis.ranked_candidates}
                      selectedService={selectedService}
                      onSelectService={setSelectedService}
                      isAbstained={diagnosis.status === 'INSUFFICIENT_EVIDENCE'}
                    />
                  </div>

                  <TimelineAndEvidence
                    diagnosis={diagnosis}
                    selectedService={selectedService}
                    onClearServiceFilter={() => setSelectedService(diagnosis.ranked_candidates[0]?.service ?? null)}
                  />
                </>
              ) : (
                <div className="panel">
                  <div className="empty-state">
                    Select an incident or launch a fault scenario from the Simulator tab.
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === 'simulator' && (
          <SimulatorAndUploadView
            scenarios={scenarios}
            onSimulate={handleSimulate}
            onUploadJson={handleUpload}
          />
        )}

        {activeTab === 'benchmarks' && <BenchmarksView data={benchmarks} />}
      </main>
    </div>
  );
}
