import { useMemo, useRef, useState } from 'react';
import type { DemoScenario } from '../types';

interface SimulatorAndUploadViewProps {
  scenarios: DemoScenario[];
  onSimulate: (scenarioKey: string) => Promise<void>;
  onUploadJson: (payload: unknown) => Promise<void>;
}

const PRESET_BUNDLES: Record<string, { label: string; payload: Record<string, unknown> }> = {
  db_cascade: {
    label: '3-Tier DB Exhaustion',
    payload: {
      incident_id: 'custom-db-exhaustion-001',
      title: 'Custom Uploaded — PostgreSQL Pool Exhaustion Cascade',
      source: 'upload',
      fault_type: 'db_connection_exhaustion',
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
        { timestamp: '2026-12-20T10:00:43Z', service: 'db', level: 'FATAL', message: 'PostgreSQL connection pool exhausted: waiting=42 req=90112' },
        { timestamp: '2026-12-20T10:00:46Z', service: 'api', level: 'ERROR', message: 'Upstream RPC timeout calling db: deadline exceeded after 1500ms' },
        { timestamp: '2026-12-20T10:00:49Z', service: 'api', level: 'ERROR', message: 'Upstream RPC timeout calling db: deadline exceeded after 1800ms' },
        { timestamp: '2026-12-20T10:00:52Z', service: 'web', level: 'ERROR', message: 'HTTP 502 Bad Gateway returned to client — dependency api connection refused' },
        { timestamp: '2026-12-20T10:00:55Z', service: 'web', level: 'ERROR', message: 'HTTP 502 Bad Gateway returned to client — dependency api timeout' },
      ],
      metrics: [
        { timestamp: '2026-12-20T10:00:04Z', service: 'db', metric_name: 'latency_ms', value: 18 },
        { timestamp: '2026-12-20T10:00:14Z', service: 'db', metric_name: 'latency_ms', value: 20 },
        { timestamp: '2026-12-20T10:00:24Z', service: 'db', metric_name: 'latency_ms', value: 19 },
        { timestamp: '2026-12-20T10:00:40Z', service: 'db', metric_name: 'latency_ms', value: 640 },
        { timestamp: '2026-12-20T10:00:55Z', service: 'db', metric_name: 'latency_ms', value: 780 },
        { timestamp: '2026-12-20T10:01:10Z', service: 'db', metric_name: 'latency_ms', value: 720 },
        { timestamp: '2026-12-20T10:00:04Z', service: 'api', metric_name: 'latency_ms', value: 24 },
        { timestamp: '2026-12-20T10:00:24Z', service: 'api', metric_name: 'latency_ms', value: 26 },
        { timestamp: '2026-12-20T10:00:48Z', service: 'api', metric_name: 'latency_ms', value: 520 },
        { timestamp: '2026-12-20T10:01:05Z', service: 'api', metric_name: 'latency_ms', value: 610 },
        { timestamp: '2026-12-20T10:00:04Z', service: 'web', metric_name: 'latency_ms', value: 30 },
        { timestamp: '2026-12-20T10:00:24Z', service: 'web', metric_name: 'latency_ms', value: 31 },
        { timestamp: '2026-12-20T10:00:54Z', service: 'web', metric_name: 'latency_ms', value: 490 },
        { timestamp: '2026-12-20T10:01:10Z', service: 'web', metric_name: 'latency_ms', value: 515 },
      ],
      events: [
        { timestamp: '2026-12-20T10:00:41Z', service: 'db', event_type: 'health_fail', details: 'Readiness probe failed on db' },
      ],
    },
  },
  blind_spot: {
    label: 'Missing DB Collector',
    payload: {
      incident_id: 'custom-blind-spot-001',
      title: 'Custom Uploaded — Silent DB Collector Blind Spot',
      source: 'upload',
      fault_type: 'db_connection_exhaustion',
      start_time: '2026-12-20T11:00:00Z',
      end_time: '2026-12-20T11:02:00Z',
      topology: {
        nodes: ['web', 'api', 'db'],
        edges: [
          { source: 'web', target: 'api', relation: 'http_calls' },
          { source: 'api', target: 'db', relation: 'sql_queries' },
        ],
      },
      logs: [
        { timestamp: '2026-12-20T11:00:10Z', service: 'api', level: 'INFO', message: 'GET /healthz HTTP/1.1 200 ok latency=15ms' },
        { timestamp: '2026-12-20T11:00:42Z', service: 'api', level: 'ERROR', message: 'Upstream RPC timeout calling db: connection refused' },
        { timestamp: '2026-12-20T11:00:46Z', service: 'api', level: 'ERROR', message: 'Upstream RPC timeout calling db: connection refused' },
        { timestamp: '2026-12-20T11:00:50Z', service: 'web', level: 'ERROR', message: 'HTTP 502 Bad Gateway returned to client' },
        { timestamp: '2026-12-20T11:00:54Z', service: 'web', level: 'ERROR', message: 'HTTP 502 Bad Gateway returned to client' },
      ],
      metrics: [
        { timestamp: '2026-12-20T11:00:05Z', service: 'api', metric_name: 'error_rate', value: 0.2 },
        { timestamp: '2026-12-20T11:00:25Z', service: 'api', metric_name: 'error_rate', value: 0.3 },
        { timestamp: '2026-12-20T11:00:45Z', service: 'api', metric_name: 'error_rate', value: 42.0 },
        { timestamp: '2026-12-20T11:00:05Z', service: 'web', metric_name: 'error_rate', value: 0.1 },
        { timestamp: '2026-12-20T11:00:52Z', service: 'web', metric_name: 'error_rate', value: 38.0 },
      ],
      events: [],
    },
  },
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
  const [dragOver, setDragOver] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const validation = useMemo(() => {
    if (!jsonText.trim()) return null;
    try {
      const obj = JSON.parse(jsonText) as Record<string, unknown>;
      const nodes = (obj.topology as { nodes?: unknown[] } | undefined)?.nodes ?? [];
      const logs = Array.isArray(obj.logs) ? obj.logs : [];
      const metrics = Array.isArray(obj.metrics) ? obj.metrics : [];
      if (!obj.incident_id || !Array.isArray(nodes) || nodes.length === 0) {
        return { valid: false, label: 'Missing incident_id or topology.nodes[]' };
      }
      return {
        valid: true,
        label: `Valid bundle · ${nodes.length} services · ${logs.length} logs · ${metrics.length} metrics`,
      };
    } catch {
      return { valid: false, label: 'Invalid JSON syntax' };
    }
  }, [jsonText]);

  const handleRun = async (key: string) => {
    setRunningKey(key);
    try {
      await onSimulate(key);
    } finally {
      setRunningKey(null);
    }
  };

  const handleFileRead = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      setJsonText(String(reader.result ?? ''));
      setUploadError(null);
    };
    reader.readAsText(file);
  };

  const handleUpload = async () => {
    setUploadError(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      setUploadError('Invalid JSON payload. Check syntax or pick one of the preset templates.');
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
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Chaos Fault Injection Lab</h2>
            <p className="panel-caption">
              Synthesizes fresh multi-modal telemetry with realistic propagation lags, persists it to storage, and executes the 5-stage AI engine live
            </p>
          </div>
          <span className="meta-chip">{scenarios.length} reproducible scenarios</span>
        </div>

        <div className="panel-body">
          <div className="scenario-grid">
            {scenarios.map((s) => (
              <div key={s.key} className="scenario-card">
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
                    <span className={`status-badge ${s.expects_abstention ? 'abstained' : 'diagnosed'}`}>
                      {s.expects_abstention ? 'Tests Safe Abstention' : 'Root-Cause Cascade'}
                    </span>
                    <code className="svc-token">fault: {s.root_service}</code>
                  </div>
                  <h3 className="scenario-title">{s.title}</h3>
                  <p className="scenario-desc">{s.description}</p>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                  <span className="mono" style={{ fontSize: '0.71rem', color: 'var(--text-muted)' }}>
                    {s.fault_type.replaceAll('_', ' ')}
                  </span>
                  <button
                    id={`btn-sim-${s.key}`}
                    type="button"
                    className={`btn ${s.expects_abstention ? 'btn-amber' : 'btn-teal'}`}
                    disabled={runningKey !== null}
                    onClick={() => void handleRun(s.key)}
                  >
                    {runningKey === s.key ? 'Running Pipeline…' : 'Launch & Diagnose'}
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
            <h2 className="panel-title">Ingest Custom Telemetry Bundle (JSON)</h2>
            <p className="panel-caption">
              Drop a canonical <code className="svc-token">IncidentBundle</code> JSON file or paste logs, metrics, events, and service dependencies directly
            </p>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {Object.entries(PRESET_BUNDLES).map(([k, p]) => (
              <button
                key={k}
                type="button"
                className="btn"
                onClick={() => {
                  const unique = {
                    ...p.payload,
                    incident_id: `${k}-${Date.now().toString().slice(-5)}`,
                  };
                  setJsonText(JSON.stringify(unique, null, 2));
                  setUploadError(null);
                }}
              >
                Preset: {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div
            className={`dropzone ${dragOver ? 'dragover' : ''}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              const file = e.dataTransfer.files[0];
              if (file) handleFileRead(file);
            }}
            onClick={() => fileRef.current?.click()}
          >
            <div>
              <strong style={{ fontSize: '0.84rem' }}>Drop a `.json` IncidentBundle file here or browse</strong>
              <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 2 }}>
                Produced by <code className="svc-token">demo_app/collect_incident.py</code> or <code className="svc-token">experiments/rcaeval_loader.py</code>
              </p>
            </div>
            <input
              ref={fileRef}
              id="file-upload-input"
              type="file"
              accept=".json,application/json"
              style={{ display: 'none' }}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) handleFileRead(file);
              }}
            />
            <span className="btn">Browse JSON…</span>
          </div>

          {uploadError && <div className="error-banner" style={{ marginBottom: 0 }}>{uploadError}</div>}

          <textarea
            id="custom-incident-json"
            className="json-textarea"
            placeholder="Paste IncidentBundle JSON here, drop a file above, or click a Preset button…"
            value={jsonText}
            onChange={(e) => setJsonText(e.target.value)}
          />

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <div>
              {validation && (
                <span className={`status-badge ${validation.valid ? 'diagnosed' : 'crimson'}`}>
                  {validation.label}
                </span>
              )}
            </div>
            <button
              id="btn-upload-diagnose"
              type="button"
              className="btn btn-primary"
              disabled={uploading || !validation?.valid}
              onClick={() => void handleUpload()}
            >
              {uploading ? 'Ingesting & Running Engine…' : 'Ingest & Run Diagnosis'}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
