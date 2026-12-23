import { useState } from 'react';
import type { DemoScenario } from '../types';

interface SimulatorAndUploadViewProps {
  scenarios: DemoScenario[];
  onSimulate: (scenarioKey: string) => Promise<void>;
  onUploadJson: (payload: unknown) => Promise<void>;
}

const SAMPLE_TEMPLATE = {
  incident_id: 'custom-api-timeout-001',
  title: 'Custom Uploaded API→DB Latency Spike',
  source: 'upload',
  start_time: '2026-12-20T10:00:00Z',
  end_time: '2026-12-20T10:02:00Z',
  topology: {
    nodes: ['web', 'api', 'db'],
    edges: [
      { source: 'web', target: 'api', relation: 'http_calls' },
      { source: 'api', target: 'db', relation: 'sql_queries' },
    ],
  },
  logs: [
    { timestamp: '2026-12-20T10:00:05Z', service: 'db', level: 'INFO', message: 'Connection pool heartbeat active=6 idle=14' },
    { timestamp: '2026-12-20T10:00:08Z', service: 'api', level: 'INFO', message: 'GET /healthz HTTP/1.1 200 ok latency=14ms' },
    { timestamp: '2026-12-20T10:00:10Z', service: 'web', level: 'INFO', message: 'GET /healthz HTTP/1.1 200 ok latency=22ms' },
    { timestamp: '2026-12-20T10:00:40Z', service: 'db', level: 'FATAL', message: 'PostgreSQL connection pool exhausted: active=100 max=100' },
    { timestamp: '2026-12-20T10:00:46Z', service: 'api', level: 'ERROR', message: 'Upstream RPC timeout calling db: deadline exceeded after 1500ms' },
    { timestamp: '2026-12-20T10:00:52Z', service: 'web', level: 'ERROR', message: 'HTTP 502 Bad Gateway returned to client — dependency api connection refused' },
  ],
  metrics: [
    { timestamp: '2026-12-20T10:00:05Z', service: 'db', metric_name: 'latency_ms', value: 18 },
    { timestamp: '2026-12-20T10:00:15Z', service: 'db', metric_name: 'latency_ms', value: 20 },
    { timestamp: '2026-12-20T10:00:25Z', service: 'db', metric_name: 'latency_ms', value: 19 },
    { timestamp: '2026-12-20T10:00:40Z', service: 'db', metric_name: 'latency_ms', value: 640 },
    { timestamp: '2026-12-20T10:00:55Z', service: 'db', metric_name: 'latency_ms', value: 780 },
    { timestamp: '2026-12-20T10:00:05Z', service: 'api', metric_name: 'latency_ms', value: 24 },
    { timestamp: '2026-12-20T10:00:25Z', service: 'api', metric_name: 'latency_ms', value: 26 },
    { timestamp: '2026-12-20T10:00:48Z', service: 'api', metric_name: 'latency_ms', value: 520 },
    { timestamp: '2026-12-20T10:00:05Z', service: 'web', metric_name: 'latency_ms', value: 30 },
    { timestamp: '2026-12-20T10:00:54Z', service: 'web', metric_name: 'latency_ms', value: 490 },
  ],
  events: [
    { timestamp: '2026-12-20T10:00:41Z', service: 'db', event_type: 'health_fail', details: 'Readiness probe failed on db' },
  ],
};

export function SimulatorAndUploadView({
  scenarios,
  onSimulate,
  onUploadJson,
}: SimulatorAndUploadViewProps) {
  const [runningKey, setRunningKey] = useState<string | null>(null);
  const [jsonText, setJsonText] = useState<string>('');
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const handleRun = async (key: string) => {
    setRunningKey(key);
    try {
      await onSimulate(key);
    } finally {
      setRunningKey(null);
    }
  };

  const handleUpload = async () => {
    setUploadError(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      setUploadError('Invalid JSON payload. Check syntax or click "Load Sample Template".');
      return;
    }
    setUploading(true);
    try {
      await onUploadJson(parsed);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Live Viva Fault Scenarios</h2>
            <p className="panel-caption">
              Generates fresh randomized multi-modal telemetry, persists it to the database, and runs the 5-stage AI engine live
            </p>
          </div>
          <span className="meta-chip">4 scripted scenarios</span>
        </div>

        <div className="panel-body">
          <div className="scenario-grid">
            {scenarios.map((s) => (
              <div key={s.key} className="scenario-card">
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
                    <span className={`status-badge ${s.expects_abstention ? 'abstained' : 'diagnosed'}`}>
                      {s.expects_abstention ? 'Tests Abstention Gate' : 'Tests Root Cause Ranking'}
                    </span>
                    <span className="meta-chip">root: {s.root_service}</span>
                  </div>
                  <h3 className="scenario-title">{s.title}</h3>
                  <p className="scenario-desc">{s.description}</p>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>
                    {s.fault_type}
                  </span>
                  <button
                    id={`btn-sim-${s.key}`}
                    type="button"
                    className={`btn ${s.expects_abstention ? 'btn-amber' : 'btn-teal'}`}
                    disabled={runningKey !== null}
                    onClick={() => void handleRun(s.key)}
                  >
                    {runningKey === s.key ? 'Running AI Engine…' : 'Simulate & Diagnose'}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Upload Custom IncidentBundle (JSON)</h2>
            <p className="panel-caption">
              Submit canonical normalized logs, metrics, events, and dependency topology directly to POST /api/incidents
            </p>
          </div>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setJsonText(JSON.stringify(SAMPLE_TEMPLATE, null, 2));
              setUploadError(null);
            }}
          >
            Load Sample Template
          </button>
        </div>

        <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {uploadError && <div className="error-banner">{uploadError}</div>}
          <textarea
            id="custom-incident-json"
            className="json-textarea"
            placeholder="Paste IncidentBundle JSON here or click 'Load Sample Template'..."
            value={jsonText}
            onChange={(e) => setJsonText(e.target.value)}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button
              id="btn-upload-diagnose"
              type="button"
              className="btn btn-primary"
              disabled={uploading || !jsonText.trim()}
              onClick={() => void handleUpload()}
            >
              {uploading ? 'Submitting…' : 'Ingest & Diagnose Incident'}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
