import { useI18n } from './i18n';
import { useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, ArrowDownToLine, Gauge, Layers3, Pause, Play, Radio, Square, Timer, TriangleAlert } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from './api';
import { graphFingerprint, type Architecture, type FailureKind, type FailureWindow, type RunConfig, type RunResult } from './model';
import type { SimulationController } from './run';
import { download, slug } from './exports';

function useRunFormat() {
  const { t, formatLocale } = useI18n();
  const number = new Intl.NumberFormat(formatLocale, { maximumFractionDigits: 1 }).format;
  const percentage = new Intl.NumberFormat(formatLocale, { style: 'percent', maximumFractionDigits: 1 }).format;
  const unit = (value: number | null | undefined, suffix: string) => value == null ? '—' : number(value) + ' ' + t(suffix);
  const percent = (value: number | null | undefined) => value == null ? '—' : percentage(value);
  return { t, formatLocale, number, unit, percent };
}

export function SimulationMetrics({ result }: { result: RunResult }) {
  const { t, number, unit, percent } = useRunFormat();
  const summary = result.summary;
  const cards = [
    { label: t("Throughput"), icon: Gauge, value: unit(summary.throughput_rps, 'req/s'), detail: t("Successful requests per simulated second"), color: 'teal' },
    { label: t("P95 latency"), icon: Timer, value: summary.completed ? unit(summary.p95_latency_ms, 'ms') : '—', detail: t("95th percentile of completed requests"), color: 'purple' },
    { label: t("Error rate"), icon: TriangleAlert, value: summary.completed ? percent(summary.error_rate) : '—',
      detail: t('{failed} failed · {inFlight} still in flight', { failed: number(summary.failed), inFlight: number(summary.in_flight) }), color: 'amber' },
    { label: t("Requests"), icon: Layers3, value: number(summary.requests),
      detail: t('{completed} completed · {dropped} dropped', { completed: number(summary.completed), dropped: number(summary.dropped) }), color: 'blue' },
  ];
  return <div className="metric-grid">{cards.map(({ label, icon: Icon, value, detail, color }) =>
    <div className="metric-card" key={label}>
      <div className="metric-label"><span className={'metric-icon ' + color}><Icon size={15}/></span>{label}</div>
      <strong>{value}</strong><span className="metric-detail" title={detail}>{detail}</span>
    </div>
  )}</div>;
}

function RunChart({ result, failure }: { result: RunResult; failure?: FailureWindow }) {
  const { t, number, unit } = useRunFormat();
  const [view, setView] = useState<'traffic' | 'latency' | 'queue'>('traffic');
  const key = { traffic: 'throughput_rps', latency: 'p95_latency_ms', queue: 'mean_queue_length' }[view];
  const label = t({ traffic: 'Throughput', latency: 'P95 latency', queue: 'Mean queue' }[view]);
  const suffix = { traffic: 'req/s', latency: 'ms', queue: '' }[view];
  return <section className="surface chart-card">
    <div className="panel-heading"><div><h2>{t("Run timeline")}</h2><p>{t("Each point summarizes one sampling interval.")}</p></div>
      <div className="segmented" aria-label={t("Timeline metric")}>
        {(['traffic', 'latency', 'queue'] as const).map(tab => <button type="button" key={tab}
          aria-pressed={view === tab} onClick={() => setView(tab)}>{tab === 'traffic' ? t("Traffic") : tab === 'latency' ? t("Latency") : t("Queue")}</button>)}
      </div>
    </div>
    <div className="chart-plot">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={result.samples} margin={{ top: 14, right: 14, bottom: 0, left: 0 }}>
          <defs><linearGradient id="result-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#8B7CF6" stopOpacity={0.3}/><stop offset="100%" stopColor="#8B7CF6" stopOpacity={0.01}/></linearGradient></defs>
          <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 6"/>
          <XAxis type="number" domain={[0, 'dataMax']} dataKey="time_s" stroke="var(--axis)" tickLine={false} tickFormatter={value => unit(value, 's')} minTickGap={22}/>
          <YAxis stroke="var(--axis)" axisLine={false} tickLine={false} width={48} tickFormatter={value => number(value)}/>
          {failure && <ReferenceArea x1={failure.start_s} x2={failure.start_s + failure.duration_s}
            fill="var(--danger)" fillOpacity={0.15} ifOverflow="hidden"/>}
          <Tooltip labelFormatter={value => 't = ' + (typeof value === 'number' ? unit(value, 's') : value)}
            formatter={(value, name) => [typeof value === 'number' ? suffix ? unit(value, suffix) : number(value) : value, name]}
            contentStyle={{ background: 'var(--surface-raised)', border: '1px solid var(--border)', borderRadius: 8 }} />
          <Area type="monotone" dataKey={key} name={label} fill="url(#result-area)" stroke="#9588FF" strokeWidth={2}
            isAnimationActive={false} dot={result.samples.length === 1}/>
        </AreaChart>
      </ResponsiveContainer>
    </div>
  </section>;
}

export function NodeMetrics({ result, architecture }: { result: RunResult; architecture: Architecture }) {
  const { t, number, unit, percent } = useRunFormat();
  const labels = new Map(architecture.nodes.map(node => [node.id, node.label]));
  const rows = [...result.nodes].sort((a, b) => b.utilization - a.utilization || b.max_queue_length - a.max_queue_length);
  return <section className="surface table-card">
    <div className="panel-heading"><div><h2>{t("Component performance")}</h2><p>{t("Ranked by average resource utilization.")}</p></div><Activity size={17}/></div>
    <div className="table-scroll"><table><thead><tr><th>{t("Component")}</th><th>{t("Utilization")}</th><th>{t("Peak queue")}</th><th>{t("Mean wait")}</th><th>{t("Visits")}</th><th>{t("Failures")}</th></tr></thead>
      <tbody>{rows.map(node => <tr key={node.id}><th scope="row">{labels.get(node.id) ?? node.id}</th>
        <td><span className="bar-cell"><span aria-hidden="true" className="mini-meter"><i style={{ width: (node.utilization * 100) + '%' }}/></span>{percent(node.utilization)}</span></td>
        <td>{node.max_queue_length}</td><td>{unit(node.avg_wait_ms, 'ms')}</td><td>{number(node.visits)}</td><td>{number(node.failed)}</td>
      </tr>)}</tbody>
    </table></div>
  </section>;
}

export function SimulationPanel({ architecture, projectId, run, config, setConfig, chaos = false, readOnly = false }: {
  architecture: Architecture;
  projectId: string;
  run: SimulationController;
  config: RunConfig;
  setConfig: (config: RunConfig) => void;
  chaos?: boolean;
  readOnly?: boolean;
}) {
  const { t, formatLocale, number, unit, percent } = useRunFormat();
  const [profile, setProfile] = useState('0, 100\n5, 250\n12, 75');
  const [profileError, setProfileError] = useState<string | null>(null);
  const [failureNode, setFailureNode] = useState('');
  const [failureKind, setFailureKind] = useState<FailureKind>('outage');
  const [failureStart, setFailureStart] = useState(5);
  const [failureDuration, setFailureDuration] = useState(4);
  const [severity, setSeverity] = useState(1);
  const history = useQuery({
    queryKey: ['simulationHistory', projectId, run.state?.job.status === 'completed' ? run.state.job.id : null],
    queryFn: () => api.runs(projectId),
  });
  const capabilities = useQuery({ queryKey: ['runtime-health'], queryFn: api.health, staleTime: Infinity });
  const records = history.data?.filter(record => Boolean(record.config.failures.length) === chaos) ?? [];
  const candidates = architecture.nodes.filter(node => node.type !== 'client');
  const currentJob = run.state && Boolean(run.state.config.failures.length) === chaos ? run.state : null;
  const result = currentJob?.job.result;
  const summary = result?.summary;
  const stale = currentJob && graphFingerprint(currentJob.architecture) !== graphFingerprint(architecture);
  const setNumber = (key: keyof RunConfig, value: number) => setConfig({ ...config, [key]: value });
  const validFailureNode = candidates.some(node => node.id === failureNode) ? failureNode : candidates[0]?.id;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (readOnly) return;
    let rates: RunConfig['custom_rates'] = [];
    if (config.arrival_pattern === 'custom') {
      const lines = profile.trim().split(/\r?\n/).map(line => line.split(',').map(value => value.trim()));
      if (lines.some(line => line.length !== 2 || line.some(value => !value || !Number.isFinite(Number(value))))) {
        setProfileError(t("Enter one time in seconds and one request rate per line, separated by a comma."));
        return;
      }
      rates = lines.map(([time, rate]) => ({ time_s: Number(time), rps: Number(rate) }));
    }
    setProfileError(null);
    void run.start(architecture, { ...config, custom_rates: rates, failures: chaos && validFailureNode
      ? [{ node_id: validFailureNode, start_s: failureStart, duration_s: failureDuration, kind: failureKind, severity }]
      : [] });
  };
  return <div className="runs-layout">
    <form className="surface workload" onSubmit={submit}>
      <div className="panel-heading"><div><h2>{chaos ? t("Failure injection") : t("Workload configuration")}</h2><p>{t("Set repeatable inputs for this experiment.")}</p></div><Radio size={17}/></div>
      <fieldset disabled={readOnly || run.running || run.starting}>
        <label>{t("Arrival pattern")}<select value={config.arrival_pattern} onChange={event => setConfig({ ...config, arrival_pattern: event.target.value as RunConfig['arrival_pattern'] })}>
          <option value="poisson">{t("Poisson arrivals")}</option><option value="burst">{t("Periodic burst")}</option><option value="custom">{t("Custom rate profile")}</option>
        </select></label>
        <label>{t("Traffic rate")}<span className="input-unit"><input type="number" required min="0" max="10000" step="any" value={config.arrival_rps}
          onChange={event => setNumber('arrival_rps', event.target.valueAsNumber || 0)}/><span>{t('req/s')}</span></span></label>
        <div className="form-pair">
          <label>{t("Duration")}<span className="input-unit"><input type="number" required min="0.1" max="86400" step="any" value={config.duration_s}
            onChange={event => setNumber('duration_s', event.target.valueAsNumber || 0)}/><span>{t('s')}</span></span></label>
          <label>{t("Seed")}<input type="number" required min="0" max="2147483647" step="1" value={config.seed}
            onChange={event => setNumber('seed', event.target.valueAsNumber || 0)}/></label>
        </div>
        {config.arrival_pattern === 'burst' && <div className="form-pair">
          <label>{t("Burst multiplier")}<input type="number" required min="1" max="50" step="any" value={config.burst_multiplier}
            onChange={event => setNumber('burst_multiplier', event.target.valueAsNumber || 0)}/></label>
          <label>{t("Period (s)")}<input type="number" required min="0.5" max="86400" step="any" value={config.burst_period_s}
            onChange={event => setNumber('burst_period_s', event.target.valueAsNumber || 0)}/></label>
        </div>}
        {config.arrival_pattern === 'custom' && <label>{t("Time (s), rate (req/s)")}<textarea rows={4} value={profile} onChange={event => setProfile(event.target.value)}/></label>}
        {chaos && <>
          <label>{t("Target component")}<select value={validFailureNode ?? ''} onChange={event => setFailureNode(event.target.value)}>
            {candidates.length === 0 && <option value="">{t("Add a component in Studio")}</option>}
            {candidates.map(node => <option value={node.id} key={node.id}>{node.label}</option>)}
          </select></label>
          <label>{t("Failure type")}<select value={failureKind} onChange={event => setFailureKind(event.target.value as FailureKind)}>
            <option value="outage">{t("Component outage")}</option><option value="latency_spike">{t("Latency spike")}</option>
            <option value="packet_loss">{t("Packet loss")}</option><option value="capacity_loss">{t("Capacity loss")}</option>
          </select></label>
          <div className="form-pair">
            <label>{t("Start (s)")}<input type="number" min="0" step="any" required value={failureStart} onChange={event => setFailureStart(event.target.valueAsNumber || 0)}/></label>
            <label>{t("Length (s)")}<input type="number" min="0.1" step="any" required value={failureDuration} onChange={event => setFailureDuration(event.target.valueAsNumber || 0)}/></label>
          </div>
          {failureKind !== 'outage' && <label>{t("Severity (0–1)")}<input type="number" required min="0" max="1" step="0.01" value={severity} onChange={event => setSeverity(event.target.valueAsNumber || 0)}/></label>}
        </>}
        <details className="input-details"><summary>{t("Sampling options")}</summary>
          <label>{t("Sample interval (s)")}<input type="number" required min="0.01" max="86400" step="any" value={config.sample_interval_s}
            onChange={event => setNumber('sample_interval_s', event.target.valueAsNumber || 0)}/></label>
        </details>
        <button className="button primary full" disabled={architecture.nodes.length === 0 || (chaos && !validFailureNode)} type="submit">
          <Play size={15}/>{run.starting ? t("Starting…") : chaos ? t("Run experiment") : t("Run simulation")}
        </button>
      </fieldset>
      {profileError && <p role="alert" className="error-text">{profileError}</p>}
      {run.error && <p role="alert" className="error-text">{t(run.error)}</p>}
      {capabilities.data?.simulation_mode === 'request' && <p className="form-note">{t('Hosted simulations return the complete result after execution and save it to project history.')}</p>}
      <p className="form-note">{readOnly ? t('Read-only access') : run.running && !currentJob ? t("Another experiment is running for this project.") :
        chaos ? t("Failures run inside the local model. Recovery begins when the failure window ends.") : t("Runs use the graph snapshot and random seed present at launch.")}</p>
      {records.length > 0 && <label className="history-select">{t("Saved runs")}<select value={records.some(record => record.id === currentJob?.job.id) ? currentJob!.job.id : ''}
        disabled={run.running || run.starting} onChange={event => { if (event.target.value) void run.restore(event.target.value); }}>
        <option value="">{t("Select a saved run")}</option>{records.map(record => <option value={record.id} key={record.id}>
          {new Date(record.created_at).toLocaleString(formatLocale)} {t('· seed {seed}', { seed: record.config.seed })}
        </option>)}
      </select></label>}
    </form>
    <div className="results-stack">
      {currentJob && <div className="surface runner" aria-live="polite">
        <div className="runner-line"><div><span className={'status-dot ' + currentJob.job.status}/><strong>{t(currentJob.job.status)}</strong>
          <span className="runner-time">{t('{elapsed} / {duration} s simulated', { elapsed: number(currentJob.job.elapsed_s), duration: number(currentJob.config.duration_s) })}</span></div>
          <div className="button-row">
            {run.running && <><button type="button" className="icon-button" title={currentJob.job.status === 'paused' ? t("Resume") : t("Pause")}
              aria-label={currentJob.job.status === 'paused' ? t("Resume simulation") : t("Pause simulation")}
              onClick={() => void run.control(currentJob.job.status === 'paused' ? 'resume' : 'pause')}>{currentJob.job.status === 'paused' ? <Play size={15}/> : <Pause size={15}/>}</button>
              <button className="icon-button" type="button" aria-label={t("Cancel simulation")} title={t("Cancel simulation")} onClick={() => void run.control('cancel')}><Square size={14}/></button></>}
            {result && currentJob.job.status === 'completed' && <button className="button subtle" type="button"
              onClick={() => download(JSON.stringify({ architecture: currentJob.architecture, config: currentJob.config, result }, null, 2), slug(architecture.name) + '-run.json', 'application/json')}><ArrowDownToLine size={14}/>{' '}{t("Results")}</button>}
          </div>
        </div>
        <progress max={1} value={currentJob.job.progress} aria-label={t("Simulated time completed")}/>
        {stale && <p className="form-note">{t("The graph has changed. Results use the snapshot at launch.")}</p>}
        {currentJob.job.error && <p role="alert" className="error-text">{t(currentJob.job.error)}</p>}
      </div>}
      {result && summary && (result.samples.length > 0 || currentJob?.job.status === 'completed') ? <>
        <SimulationMetrics result={result}/>
        <RunChart result={result} failure={currentJob?.config.failures[0]}/>
        {chaos && currentJob?.config.failures.map(failure => <section className="surface failure-window" key={failure.node_id}>
          <div className="panel-heading"><div><h2>{t("Failure window")}</h2><p>{currentJob.architecture.nodes.find(node => node.id === failure.node_id)?.label} · {t(failure.kind).replaceAll('_', ' ')}</p></div></div>
          <div className="window-track"><i style={{ left: (100 * failure.start_s / currentJob.config.duration_s) + '%',
            width: (100 * Math.min(failure.duration_s, currentJob.config.duration_s - failure.start_s) / currentJob.config.duration_s) + '%' }}/></div>
          <div className="window-legend"><span>{unit(0, 's')}</span><span>{t('{start}–{end} s injected', {
            start: number(failure.start_s), end: number(Math.min(failure.start_s + failure.duration_s, currentJob.config.duration_s)),
          })}</span><span>{unit(currentJob.config.duration_s, 's')}</span></div>
          <FailureImpact failure={failure} result={result}/>
        </section>)}
        <section className="surface latency-strip"><div><span>{t("Average")}</span><strong>{summary.completed ? unit(summary.avg_latency_ms, 'ms') : '—'}</strong></div>
          <div><span>{t("P50 latency")}</span><strong>{summary.completed ? unit(summary.p50_latency_ms, 'ms') : '—'}</strong></div>
          <div><span>{t("P99 latency")}</span><strong>{summary.completed ? unit(summary.p99_latency_ms, 'ms') : '—'}</strong></div>
          <div title={summary.availability_ci95 && summary.completed ? t('95% Wilson interval {interval}', { interval: summary.availability_ci95.map(percent).join('–') }) : undefined}>
            <span>{t("Availability")}</span><strong>{summary.completed ? percent(summary.availability) : '—'}</strong></div></section>
        {currentJob && <NodeMetrics result={result} architecture={currentJob.architecture}/>}
      </> : <section className="surface empty-results">
        <span className="empty-symbol"><Activity size={25}/></span>
        <h2>{currentJob && run.running ? t("Collecting samples") : t("No results yet")}</h2>
        <p>{currentJob && run.running ? t("Metrics appear as the discrete-event model advances.") :
          t("Run the configured workload to see throughput, latency percentiles, and component saturation.")}</p>
      </section>}
    </div>
  </div>;
}

function FailureImpact({ failure, result }: { failure: FailureWindow; result: RunResult }) {
  const { t, unit } = useRunFormat();
  const end = failure.start_s + failure.duration_s;
  const windows = result.samples.map((sample, index) => ({ ...sample, start: index ? result.samples[index - 1].time_s : 0 }));
  const before = windows.filter(sample => sample.time_s <= failure.start_s);
  const during = windows.filter(sample => sample.start >= failure.start_s && sample.time_s <= end);
  const after = windows.filter(sample => sample.start >= end);
  function weighted(samples: typeof windows) {
    const duration = samples.reduce((sum, sample) => sum + sample.time_s - sample.start, 0);
    return duration > 0 ? samples.reduce((sum, sample) => sum + (sample.time_s - sample.start) * sample.throughput_rps, 0) / duration : null;
  }
  const baseline = weighted(before);
  const kept = weighted(during);
  const recovery = baseline && after.find((sample, index) => sample.throughput_rps >= baseline * 0.9 &&
    (after[index + 1]?.throughput_rps ?? -1) >= baseline * 0.9);
  return <><div className="failure-impact">
    <div><span>{t("Before failure")}</span><strong>{unit(baseline, 'req/s')}</strong></div>
    <div><span>{t("During failure")}</span><strong>{unit(kept, 'req/s')}</strong></div>
    <div><span>{t("After failure")}</span><strong>{unit(weighted(after), 'req/s')}</strong></div>
    <div><span>{t("Recovery time")}</span><strong>{recovery ? unit(recovery.time_s - end, 's') : '—'}</strong></div>
  </div><p className="form-note">{t("Only complete intervals count. Recovery requires two consecutive intervals at 90% or more of pre-failure throughput.")}</p></>;
}
