import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from './api';
import { AbstentionAlert } from './components/AbstentionAlert';
import { BenchmarksView } from './components/BenchmarksView';
import { CausalGraphView } from './components/CausalGraphView';
import { HeaderNav, type ActiveTab } from './components/HeaderNav';
import { IncidentSidebar } from './components/IncidentSidebar';
import { RankingsAndShap } from './components/RankingsAndShap';
import { ServiceTelemetryPanel } from './components/ServiceTelemetryPanel';
import { SimulatorAndUploadView } from './components/SimulatorAndUploadView';
import { TimelineAndEvidence } from './components/TimelineAndEvidence';
import { VerdictBanner } from './components/VerdictBanner';
import type {
  BenchmarkSummary,
  DemoScenario,
  DiagnosisResponse,
  HealthInfo,
  IncidentListItem,
  IncidentTelemetryResponse,
} from './types';

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('workbench');
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [incidents, setIncidents] = useState<IncidentListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [diagnosis, setDiagnosis] = useState<DiagnosisResponse | null>(null);
  const [telemetry, setTelemetry] = useState<IncidentTelemetryResponse | null>(null);
  const [selectedService, setSelectedService] = useState<string | null>(null);
  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [benchmarks, setBenchmarks] = useState<BenchmarkSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [rerunning, setRerunning] = useState(false);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2600);
  }, []);

  const loadIncidentDetails = useCallback(async (id: string) => {
    setError(null);
    try {
      const [diag, telem] = await Promise.all([
        api.getLatestDiagnosis(id),
        api.getIncidentTelemetry(id).catch(() => null),
      ]);
      setDiagnosis(diag);
      setTelemetry(telem);
      setSelectedService(diag.ranked_candidates[0]?.service ?? diag.topology.nodes[0] ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load incident details.');
    }
  }, []);

  const refreshInbox = useCallback(async (selectId?: string) => {
    const [h, list] = await Promise.all([api.health(), api.listIncidents()]);
    setHealth(h);
    setIncidents(list);
    const preferred =
      selectId ??
      (list.some((i) => i.id === 'sample-db-crash')
        ? 'sample-db-crash'
        : list.length > 0
          ? list[0].id
          : null);
    if (preferred) {
      setSelectedId(preferred);
      await loadIncidentDetails(preferred);
    } else {
      setSelectedId(null);
      setDiagnosis(null);
      setTelemetry(null);
    }
  }, [loadIncidentDetails]);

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

  const blindSpots = useMemo(() => {
    const set = new Set<string>();
    (diagnosis?.causal_nodes ?? []).forEach((n) => {
      if (n.is_blind_spot) set.add(n.service);
    });
    return set;
  }, [diagnosis]);

  const handleSelectIncident = async (id: string) => {
    setSelectedId(id);
    await loadIncidentDetails(id);
  };

  const handleRerun = async () => {
    if (!selectedId) return;
    setRerunning(true);
    setError(null);
    try {
      const [diag, telem] = await Promise.all([
        api.rerunDiagnosis(selectedId),
        api.getIncidentTelemetry(selectedId).catch(() => null),
      ]);
      setDiagnosis(diag);
      setTelemetry(telem);
      setSelectedService(diag.ranked_candidates[0]?.service ?? null);
      const list = await api.listIncidents();
      setIncidents(list);
      showToast(`Re-ran diagnosis in ${diag.runtime_ms} ms`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Re-run failed.');
    } finally {
      setRerunning(false);
    }
  };

  const handleExportMd = async () => {
    if (!selectedId) return;
    try {
      const md = await api.exportPostmortemMd(selectedId);
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${selectedId}-postmortem.md`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      showToast(`Exported ${selectedId}-postmortem.md`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Postmortem export failed.');
    }
  };

  const handleDelete = async () => {
    if (!selectedId) return;
    try {
      const deletedId = selectedId;
      await api.deleteIncident(deletedId);
      await refreshInbox();
      showToast(`Deleted incident ${deletedId}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  const handleSimulate = async (key: string) => {
    setError(null);
    const res = await api.simulateScenario(key);
    await refreshInbox(res.incident_id);
    setActiveTab('workbench');
    showToast(`Executed scenario "${key}" (${res.diagnosis.runtime_ms} ms)`);
  };

  const handleUpload = async (payload: unknown) => {
    setError(null);
    const res = await api.createIncident(payload);
    await refreshInbox(res.id);
    setActiveTab('workbench');
    showToast(`Ingested & diagnosed ${res.id}`);
  };

  const canDeleteSelected = Boolean(
    selectedId &&
      incidents.length > 1 &&
      !selectedId.startsWith('sample-'),
  );

  return (
    <div className="app-shell">
      <HeaderNav
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        health={health}
        incidentCount={incidents.length}
      />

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
                  <div className="empty-state">Loading StackMedic incident workbench…</div>
                </div>
              ) : diagnosis ? (
                <>
                  <VerdictBanner
                    diagnosis={diagnosis}
                    isRerunning={rerunning}
                    canDelete={canDeleteSelected}
                    onRerun={() => void handleRerun()}
                    onExportMd={() => void handleExportMd()}
                    onDelete={() => void handleDelete()}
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

                  <ServiceTelemetryPanel
                    services={diagnosis.topology.nodes}
                    selectedService={selectedService}
                    onSelectService={setSelectedService}
                    telemetry={telemetry}
                    blindSpots={blindSpots}
                  />

                  <TimelineAndEvidence
                    diagnosis={diagnosis}
                    selectedService={selectedService}
                    onClearServiceFilter={() => setSelectedService(diagnosis.ranked_candidates[0]?.service ?? null)}
                  />
                </>
              ) : (
                <div className="panel">
                  <div className="empty-state">
                    Select an incident from the queue or ingest telemetry in the Ingest &amp; Chaos Lab.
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

      {toast && (
        <div className="toast-banner" role="status" aria-live="polite">
          <span className="status-dot" aria-hidden="true" />
          <span>{toast}</span>
        </div>
      )}
    </div>
  );
}
