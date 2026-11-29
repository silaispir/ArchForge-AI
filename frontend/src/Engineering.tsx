import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Activity, ArrowDownToLine, Cloud, FileText, FlaskConical, Gauge, GitCompareArrows, Layers3, Plus, ShieldCheck, Sparkles } from 'lucide-react';
import { api } from './api';
import { diagramSvg, download, markdownReport, slug } from './exports';
import { DEFAULT_RUN_CONFIG, graphFingerprint, NODE_CATALOG, type Alternative, type Analysis, type Architecture, type DesignBrief, type ProjectRef, type RunConfig, type RunResult, type Template } from './model';

const money = (value: number) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(value);
const decimal = (value: number | null | undefined, suffix = '') => value == null ? '—' : value.toLocaleString('en', { maximumFractionDigits: 2 }) + suffix;
const estimate = (value: number | null | undefined) => value == null ? '—' : decimal(value * 100, '%');

function Empty({ text }: { text: string }) {
  return <section className="surface empty-results"><span className="empty-symbol"><FlaskConical size={22}/></span><h2>Awaiting input</h2><p>{text}</p></section>;
}

export function Architect({ create }: { create: (architecture: Architecture, workload?: Template['workload']) => Promise<void> }) {
  const [brief, setBrief] = useState<DesignBrief>({
    name: '', requirements: '', expected_rps: 100, read_share: 0.75, availability_target: 0.99,
    monthly_budget: 500, consistency: 'standard', protected_ingress: true,
  });
  const plan = useMutation({ mutationFn: api.propose });
  const [applying, setApplying] = useState(false);
  const proposal = plan.data;
  function submit(event: FormEvent) { event.preventDefault(); plan.mutate({ ...brief, name: brief.name.trim(), requirements: brief.requirements.trim() }); }
  return <div className="engineering-split">
    <form className="surface workload" onSubmit={submit}>
      <div className="panel-heading"><div><h2>Project brief</h2><p>Local planner using a library of architecture patterns.</p></div><Sparkles size={17}/></div>
      <fieldset disabled={plan.isPending}>
        <label>Project name<input value={brief.name} maxLength={100} required onChange={event => setBrief({ ...brief, name: event.target.value })} placeholder="e.g. Checkout Service"/></label>
        <label>Requirements<textarea value={brief.requirements} minLength={12} maxLength={4000} rows={5} required
          onChange={event => setBrief({ ...brief, requirements: event.target.value })} placeholder="Describe what the system does and the services it needs."/></label>
        <div className="form-pair">
          <label>Peak req/s<input type="number" required min="1" max="5000" step="any" value={brief.expected_rps}
            onChange={event => setBrief({ ...brief, expected_rps: event.target.valueAsNumber || 0 })}/></label>
          <label>Read share (%)<input type="number" required min="0" max="100" step="any" value={Math.round(brief.read_share * 10000) / 100}
            onChange={event => setBrief({ ...brief, read_share: (event.target.valueAsNumber || 0) / 100 })}/></label>
        </div>
        <div className="form-pair">
          <label>Availability (%)<input type="number" required min="50" max="99.999" step="any" value={Math.round(brief.availability_target * 100000) / 1000}
            onChange={event => setBrief({ ...brief, availability_target: (event.target.valueAsNumber || 0) / 100 })}/></label>
          <label>Budget (USD/mo)<input type="number" required min="0" max="1000000" step="any" value={brief.monthly_budget}
            onChange={event => setBrief({ ...brief, monthly_budget: event.target.valueAsNumber || 0 })}/></label>
        </div>
        <label>Consistency<select value={brief.consistency} onChange={event => setBrief({ ...brief, consistency: event.target.value as DesignBrief['consistency'] })}>
          <option value="standard">Standard</option><option value="strong">Strong</option><option value="eventual">Eventual</option>
        </select></label>
        <label className="check-line"><input type="checkbox" checked={brief.protected_ingress}
          onChange={event => setBrief({ ...brief, protected_ingress: event.target.checked })}/> Require protected ingress</label>
        <button className="button primary" type="submit" disabled={brief.name.trim().length === 0 || brief.requirements.trim().length < 12}>
          <Sparkles size={15}/>{plan.isPending ? 'Building proposal…' : 'Propose architecture'}
        </button>
      </fieldset>
      {plan.isError && <p className="error-text" role="alert">{plan.error.message}</p>}
    </form>
    {proposal ? <section className="surface engineering-card">
      <div className="panel-heading"><div><h2>{proposal.architecture.name}</h2><p>Rules-based proposal · {proposal.template}</p></div>
        <button className="button primary" type="button" disabled={applying}
          onClick={() => { setApplying(true); void create(proposal.architecture, proposal.workload).finally(() => setApplying(false)); }}><Plus size={15}/> Create project</button></div>
      <div className="plan-components">{proposal.architecture.nodes.map(node => <span key={node.id} title={NODE_CATALOG[node.type].name}>
        {node.label} <small>{node.config.replicas}×</small></span>)}</div>
      {proposal.matched_terms.length > 0 && <p className="form-note">Matched requirements terms: {proposal.matched_terms.join(', ')}.</p>}
      <div className="blocks">
        <div><h3>Design decisions</h3><ul>{proposal.decisions.map(text => <li key={text}>{text}</li>)}</ul></div>
        <div><h3>Alternative</h3><p>{proposal.alternative}</p></div>
        <div><h3>Assumptions</h3><ul>{proposal.assumptions.map(text => <li key={text}>{text}</li>)}</ul></div>
        <div><h3>Risks to validate</h3><ul>{proposal.risks.map(text => <li key={text}>{text}</li>)}</ul></div>
      </div>
    </section> : <Empty text="Describe a project and generate an editable starting architecture with sizing assumptions and trade-offs."/>}
  </div>;
}

function ComparisonTable({ rows }: { rows: Alternative[] }) {
  return <div className="table-scroll"><table><thead><tr><th>Architecture</th><th>Successful req/s</th><th>P95 latency</th><th>Availability</th><th>Modelled hourly cost</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}><th scope="row">{row.label}{row.pareto && <small className="pareto">Pareto</small>}</th>
      <td>{decimal(row.metrics.throughput_rps)}</td><td>{decimal(row.metrics.p95_latency_ms, ' ms')}</td>
      <td>{estimate(row.metrics.availability)}</td><td>{money(row.metrics.hourly_cost)}</td></tr>)}</tbody>
  </table></div>;
}

export function Experiments({ graph, projectId, projects, config, create, compare }: {
  graph: Architecture; projectId: string; projects: ProjectRef[]; config: RunConfig;
  create: (architecture: Architecture, workload?: Template['workload']) => Promise<void>; compare: boolean;
}) {
  const alternatives = projects.filter(item => item.id !== projectId);
  const [selected, setSelected] = useState('');
  const [duration, setDuration] = useState(Math.min(config.duration_s, 30));
  const [rate, setRate] = useState(config.arrival_rps);
  const [seed, setSeed] = useState(config.seed);
  const [applying, setApplying] = useState(false);
  const [submitted, setSubmitted] = useState('');
  const experiment = useMutation({
    mutationFn: async (input: RunConfig) => compare
      ? api.compare(graph, (await api.project(selected || alternatives[0]?.id)).architecture, input)
      : api.optimize(graph, input),
  });
  const result = experiment.data;
  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(graphFingerprint(graph));
    experiment.mutate({ ...DEFAULT_RUN_CONFIG, arrival_rps: rate, duration_s: duration, seed });
  }
  return <div className="engineering-split">
    <form className="surface workload" onSubmit={submit}>
      <div className="panel-heading"><div><h2>{compare ? 'Equivalent workload' : 'Capacity sweep'}</h2><p>Each run uses the same Poisson workload and seed.</p></div>
        {compare ? <GitCompareArrows size={17}/> : <Gauge size={17}/>}</div>
      <fieldset disabled={experiment.isPending}>
        <label>Baseline<input readOnly value={graph.name}/></label>
        {compare && <label>Challenger<select value={selected || alternatives[0]?.id || ''} onChange={event => setSelected(event.target.value)}>
          {alternatives.length === 0 && <option value="">Create a second project</option>}
          {alternatives.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select></label>}
        <div className="form-pair">
          <label>Traffic (req/s)<input type="number" min="1" max="5000" step="any" required value={rate}
            onChange={event => setRate(event.target.valueAsNumber || 0)}/></label>
          <label>Duration (s)<input type="number" min="0.1" max="120" step="any" required value={duration}
            onChange={event => setDuration(event.target.valueAsNumber || 0)}/></label>
        </div>
        <label>Seed<input type="number" min="0" max="2147483647" step="1" required value={seed} onChange={event => setSeed(event.target.valueAsNumber || 0)}/></label>
        <button type="submit" className="button primary" disabled={!graph.nodes.length || (compare && alternatives.length === 0)}>
          <FlaskConical size={15}/>{experiment.isPending ? 'Simulating alternatives…' : compare ? 'Compare architectures' : 'Find alternatives'}</button>
      </fieldset>
      {experiment.isError && <p className="error-text" role="alert">{experiment.error.message}</p>}
      <p className="form-note">Results describe the loaded model and configured cost assumptions.</p>
    </form>
    {result ? <section className="surface engineering-card">
      <div className="panel-heading"><div><h2>Experiment results</h2><p>Seed {result.seed} · {result.baseline.metrics.requests.toLocaleString()} baseline arrivals</p></div><Activity size={17}/></div>
      {submitted !== graphFingerprint(graph) && <p className="form-note">The architecture changed after this experiment.</p>}
      <ComparisonTable rows={[result.baseline, ...result.candidates]}/>
      {!result.candidates.length && <p className="form-note">This run found no capacity change supported by the measured component pressure.</p>}
      {!compare && <div className="candidate-list">{result.candidates.map(candidate => <div key={candidate.id} className="candidate">
        <div className="panel-heading"><div><h2>{candidate.label}</h2><p>{candidate.evidence.join(' ')}</p></div>
          <button type="button" className="button secondary" disabled={applying} onClick={() => {
            setApplying(true);
            const copy = { ...candidate.architecture, name: (graph.name.slice(0, 82) + ' · optimized') };
            void create(copy).finally(() => setApplying(false));
          }}><Plus size={14}/> Save alternative</button>
        </div>
      </div>)}</div>}
      <details className="experiment-assumptions"><summary>Experiment assumptions</summary><ul>{result.assumptions.map(item => <li key={item}>{item}</li>)}</ul></details>
    </section> : <Empty text={experiment.isPending ? 'The engine is evaluating the configured scenarios.' : 'Run a seeded experiment to compare throughput, latency, availability, and configured costs.'}/>}
  </div>;
}

export function Security({ analysis, error }: { analysis?: Analysis; error?: string }) {
  if (error) return <p role="alert" className="error-text">{error}</p>;
  if (!analysis) return <Empty text="Waiting for topology analysis." />;
  return <section className="surface engineering-card">
    <div className="panel-heading"><div><h2>Configuration findings</h2><p>Authentication, exposure, rate limits, redundancy, and transport settings.</p></div><ShieldCheck size={17}/></div>
    {analysis.security.length ? <div className="candidate-list">{analysis.security.map((finding, index) => <div className="candidate finding-wide" key={finding.code + index}>
      <span className={'finding-severity ' + finding.severity}>{finding.severity}</span><div><strong>{finding.code.replaceAll('_', ' ')}</strong><p>{finding.detail}</p></div>
    </div>)}</div> : <p className="form-note">These configuration checks returned no findings.</p>}
    <p className="form-note">Review the exposure, TLS, and authentication flags in Architecture Studio to keep this analysis accurate.</p>
  </section>;
}

export function Costs({ graph }: { graph: Architecture }) {
  const [hours, setHours] = useState(730);
  const [storage, setStorage] = useState(0);
  const [transfer, setTransfer] = useState(0);
  const rows = graph.nodes.filter(node => node.type !== 'client').map(node => ({ node, subtotal: node.config.cost_per_hour * node.config.replicas * hours }));
  const compute = rows.reduce((total, row) => total + row.subtotal, 0);
  return <div className="engineering-split">
    <div className="surface workload">
      <div className="panel-heading"><div><h2>Monthly assumptions</h2><p>Enter additional fixed costs in USD.</p></div><Cloud size={17}/></div>
      <fieldset>
        <label>Operating hours<input type="number" min="0" max="744" value={hours} onChange={event => setHours(Math.max(0, Math.min(744, event.target.valueAsNumber || 0)))}/></label>
        <label>Storage (USD)<input type="number" min="0" step="0.01" value={storage} onChange={event => setStorage(Math.max(0, event.target.valueAsNumber || 0))}/></label>
        <label>Network and other (USD)<input type="number" min="0" step="0.01" value={transfer} onChange={event => setTransfer(Math.max(0, event.target.valueAsNumber || 0))}/></label>
      </fieldset>
      <p className="form-note">Component estimates use the replica count × your configured hourly rate × operating hours. Edit those inputs in Studio.</p>
    </div>
    <section className="surface engineering-card">
      <div className="panel-heading"><div><h2>Estimated monthly total</h2><p>Configured fixed rates in USD</p></div><span className="cost-total">{money(compute + storage + transfer)}</span></div>
      <div className="table-scroll"><table><thead><tr><th>Component</th><th>Replicas</th><th>Rate per replica</th><th>Monthly</th></tr></thead>
        <tbody>{rows.map(({ node, subtotal }) => <tr key={node.id}><th scope="row">{node.label}</th><td>{node.config.replicas}</td>
          <td>{money(node.config.cost_per_hour)}/h</td><td>{money(subtotal)}</td></tr>)}
        <tr><th scope="row">Additional costs</th><td>—</td><td>—</td><td>{money(storage + transfer)}</td></tr></tbody>
      </table></div>
    </section>
  </div>;
}

export function Docs({ graph, analysis, result }: { graph: Architecture; analysis?: Analysis; result?: RunResult }) {
  if (!analysis) return <Empty text="Waiting for topology analysis before building the report."/>;
  const markdown = markdownReport(graph, analysis, result);
  function html() {
    const escaped = markdown.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
    const name = graph.name.replace(/[&<>]/g, '');
    download('<!doctype html><html lang="en"><meta charset="utf-8"><title>' + name +
      '</title><style>body{font:16px/1.5 system-ui;max-width:960px;margin:2rem auto;padding:0 1rem}pre{white-space:pre-wrap;overflow-wrap:anywhere}svg{max-width:100%;height:auto}</style>' +
      '<main><h1>' + name + '</h1>' + diagramSvg(graph) + '<h2>Architecture report</h2><pre>' + escaped +
      '</pre></main></html>', slug(graph.name) + '.html', 'text/html');
  }
  return <section className="surface engineering-card">
    <div className="panel-heading"><div><h2>{graph.name}</h2><p>Architecture graph, dependency checks, configuration findings, and cost assumptions.</p></div><FileText size={17}/></div>
    <div className="button-row doc-downloads">
      <button className="button primary" type="button" onClick={() => download(markdown, slug(graph.name) + '.md', 'text/markdown')}><ArrowDownToLine size={15}/> Markdown</button>
      <button className="button secondary" type="button" onClick={html}><ArrowDownToLine size={15}/> Printable HTML</button>
    </div>
    <pre className="report-preview">{markdown}</pre>
  </section>;
}

export function Overview({ graph, analysis, totalProjects }: { graph: Architecture; analysis?: Analysis; totalProjects: number }) {
  return <div className="results-stack">
    <div className="metric-grid">{[
      { label: 'Components', value: graph.nodes.length, icon: Layers3, text: 'Components in active architecture' },
      { label: 'Connections', value: graph.edges.length, icon: GitCompareArrows, text: 'Configured dependencies' },
      { label: 'Findings', value: analysis ? analysis.findings.length + analysis.security.length : '—', icon: ShieldCheck, text: 'Graph and configuration checks' },
      { label: 'Saved projects', value: totalProjects, icon: FileText, text: 'Architectures in this workspace' },
    ].map(({ label, value, icon: Icon, text }) => <div className="metric-card" key={label}>
      <div className="metric-label"><span className="metric-icon purple"><Icon size={14}/></span>{label}</div><strong>{value}</strong><span className="metric-detail">{text}</span>
    </div>)}</div>
    <section className="surface engineering-card">
      <div className="panel-heading"><div><h2>Topology analysis</h2><p>Longest configured dependency chain from ingress.</p></div><Activity size={17}/></div>
      {analysis?.critical_path.length ? <>
        <div className="plan-components">{analysis.critical_path.map(id => <span key={id}>{graph.nodes.find(node => node.id === id)?.label ?? id}</span>)}</div>
        <p className="form-note">Configured path latency: {decimal(analysis.critical_path_latency_ms, ' ms')}.</p>
      </> : <p className="form-note">No acyclic ingress-to-service path available for analysis.</p>}
      {analysis?.findings.length ? <div className="candidate-list">{analysis.findings.map((finding, index) => <div className="candidate finding-wide" key={finding.code + index}>
        <span className={'finding-severity ' + finding.severity}>{finding.severity}</span><span>{finding.detail}</span>
      </div>)}</div> : null}
    </section>
  </div>;
}
