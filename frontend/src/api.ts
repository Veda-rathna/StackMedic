import type {
  BenchmarkSummary,
  DemoScenario,
  DiagnosisResponse,
  HealthInfo,
  IncidentListItem,
  IncidentTelemetryResponse,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => requestJson<HealthInfo>('/api/health'),
  listIncidents: () => requestJson<IncidentListItem[]>('/api/incidents'),
  getLatestDiagnosis: (incidentId: string) =>
    requestJson<DiagnosisResponse>(`/api/incidents/${encodeURIComponent(incidentId)}/diagnosis/latest`),
  getIncidentTelemetry: (incidentId: string) =>
    requestJson<IncidentTelemetryResponse>(`/api/incidents/${encodeURIComponent(incidentId)}/telemetry`),
  rerunDiagnosis: (incidentId: string) =>
    requestJson<DiagnosisResponse>(`/api/incidents/${encodeURIComponent(incidentId)}/diagnose`, {
      method: 'POST',
    }),
  exportPostmortemMd: async (incidentId: string): Promise<string> => {
    const res = await fetch(`/api/incidents/${encodeURIComponent(incidentId)}/export.md`);
    if (!res.ok) {
      throw new Error(`Export failed (${res.status})`);
    }
    return res.text();
  },
  deleteIncident: (incidentId: string) =>
    requestJson<{ deleted: string }>(`/api/incidents/${encodeURIComponent(incidentId)}`, {
      method: 'DELETE',
    }),
  createIncident: (payload: unknown) =>
    requestJson<{ id: string; diagnosis: DiagnosisResponse }>('/api/incidents?auto_diagnose=true', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listScenarios: () => requestJson<DemoScenario[]>('/api/demo/scenarios'),
  simulateScenario: (scenarioKey: string) =>
    requestJson<{ incident_id: string; scenario_key: string; diagnosis: DiagnosisResponse }>(
      `/api/demo/simulate/${encodeURIComponent(scenarioKey)}`,
      { method: 'POST' },
    ),
  getBenchmarks: () => requestJson<BenchmarkSummary>('/api/benchmarks/summary'),
};
