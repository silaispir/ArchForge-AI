import { lazy, Suspense, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity, ArrowDownToLine, ArrowRight, Blocks, ChevronDown, ChevronRight, CircleHelp, CodeXml,
  Cloud, Command, FileDown, FileText, Gauge, GitCompareArrows, GitFork, History, LayoutGrid, Layers3, Menu, Moon, PanelLeftClose,
  Play, Plus, Search, ServerCog, Settings2, ShieldCheck, Sparkles, Sun, Upload, X, Zap,
} from 'lucide-react';
import { Link, Navigate, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { domAnimation, LazyMotion, m, useReducedMotion } from 'motion/react';
import { toast } from 'sonner';
import { api } from './api';
import { diagramSvg, download, exportPng, markdownReport, slug } from './exports';
import { DEFAULT_RUN_CONFIG, graphFingerprint, type Architecture, type Project, type RunConfig, type Template } from './model';
import { useSimulation } from './run';
import { useWorkspace } from './workspace';

const Studio = lazy(() => import('./Studio'));
const SimulationPanel = lazy(() => import('./SimulationPanel').then(module => ({ default: module.SimulationPanel })));
const Architect = lazy(() => import('./Engineering').then(module => ({ default: module.Architect })));
const Experiments = lazy(() => import('./Engineering').then(module => ({ default: module.Experiments })));
const Costs = lazy(() => import('./Engineering').then(module => ({ default: module.Costs })));
const Docs = lazy(() => import('./Engineering').then(module => ({ default: module.Docs })));
const Overview = lazy(() => import('./Engineering').then(module => ({ default: module.Overview })));
const Security = lazy(() => import('./Engineering').then(module => ({ default: module.Security })));
const BuildStudio = lazy(() => import('./BuildStudio'));

const navigation = [
  { section: 'Design', links: [{ to: '/studio', label: 'Architecture Studio', icon: GitFork }, { to: '/architect', label: 'AI Architect', icon: Sparkles },
    { to: '/projects', label: 'Projects', icon: Layers3 }] },
  { section: 'Experiments', links: [{ to: '/simulation', label: 'Traffic Simulation', icon: Activity }, { to: '/chaos', label: 'Chaos Lab', icon: Zap },
    { to: '/performance', label: 'Performance Analyzer', icon: Gauge }, { to: '/compare', label: 'Architecture Comparison', icon: GitCompareArrows }] },
  { section: 'Workspace', links: [{ to: '/overview', label: 'Overview', icon: LayoutGrid }, { to: '/security', label: 'Security Center', icon: ShieldCheck },
    { to: '/cost', label: 'Cloud Cost Optimizer', icon: Cloud }, { to: '/docs', label: 'Documentation', icon: FileText }] },
  { section: 'Build', links: [{ to: '/code', label: 'Code Generation Studio', icon: CodeXml },
    { to: '/infrastructure', label: 'Infrastructure Studio', icon: ServerCog }] },
];

const pages: Record<string, { title: string; label: string; description: string }> = {
  '/studio': { title: 'Architecture Studio', label: 'Design workspace', description: 'Design service topology, configure dependencies, and validate your system before it ships.' },
  '/projects': { title: 'Projects', label: 'Workspace', description: 'Open a saved architecture or start from a reproducible system template.' },
  '/simulation': { title: 'Traffic Simulation', label: 'Simulation engine', description: 'Run seeded workloads against your architecture and inspect the resulting latency, errors, and bottlenecks.' },
  '/chaos': { title: 'Chaos Lab', label: 'Failure experiments', description: 'Inject a timed component failure and observe its impact on the simulated workload.' },
  '/architect': { title: 'AI Architect', label: 'Requirements planner', description: 'Turn a project brief into a validated graph with a workload and explicit design trade-offs.' },
  '/performance': { title: 'Performance Analyzer', label: 'Capacity experiments', description: 'Evaluate changes to pressured components with equivalent seeded workloads and quantified trade-offs.' },
  '/compare': { title: 'Architecture Comparison', label: 'Capacity experiments', description: 'Compare two saved architectures using the same arrival pattern and random seed.' },
  '/overview': { title: 'Overview', label: 'Workspace', description: 'Inspect the current topology, critical path, and configuration findings.' },
  '/security': { title: 'Security Center', label: 'Configuration review', description: 'Check graph metadata for exposure, authentication, encryption, and rate-limiting issues.' },
  '/cost': { title: 'Cloud Cost Optimizer', label: 'Cost model', description: 'Estimate monthly costs from replica rates, operating hours, and your storage and transfer assumptions.' },
  '/docs': { title: 'Documentation Center', label: 'Architecture reports', description: 'Generate reproducible documentation from your graph and matching simulation results.' },
  '/code': { title: 'Code Generation Studio', label: 'Project exports', description: 'Generate and inspect deterministic service starters and their health checks.' },
  '/infrastructure': { title: 'Infrastructure Studio', label: 'Configuration exports', description: 'Review local Compose and Kubernetes configurations for generated workloads.' },
  '/settings': { title: 'Settings', label: 'Local workspace', description: 'Set your appearance preference and inspect the local API.' },
};

function Dialog({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  useEffect(() => { ref.current?.showModal(); }, []);
  return <dialog ref={ref} aria-labelledby={headingId} className="dialog" onClose={onClose} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="dialog-inner">
      <div className="dialog-header"><h2 id={headingId}>{title}</h2><button className="icon-button" type="button" onClick={onClose} aria-label="Close dialog"><X size={18}/></button></div>
      {children}
    </div>
  </dialog>;
}

function Loading() {
  return <div className="surface loading-panel" role="status" aria-label="Loading workspace">
    <i/><i/><i/><i/><span>Loading workspace…</span>
  </div>;
}

function Welcome({ template, theme, changeTheme }: { template?: Template; theme: string; changeTheme: () => void }) {
  return <div className="welcome">
    <header className="welcome-header">
      <Link to="/" className="brand"><span className="brand-mark"><Blocks size={20}/></span><span className="brand-name">ArchForge<span>AI</span></span></Link>
      <div className="button-row"><button type="button" className="icon-button" aria-label={'Switch to ' + (theme === 'dark' ? 'light' : 'dark') + ' theme'} onClick={changeTheme}>
        {theme === 'dark' ? <Sun size={18}/> : <Moon size={18}/>}</button><Link className="button secondary" to="/studio">Open workspace</Link></div>
    </header>
    <main className="welcome-main">
      <section className="welcome-copy">
        <div className="page-kicker"><span/> Architecture engineering workspace</div>
        <h1>Test your architecture before you ship.</h1>
        <p>Draw service dependencies, simulate repeatable workloads, and compare changes using measured latency, availability, and throughput.</p>
        <div className="button-row"><Link to="/studio" className="button primary"><GitFork size={17}/> Open Architecture Studio</Link>
          <Link to="/projects" className="button secondary">Browse templates</Link></div>
      </section>
      {template && <div className="surface welcome-graph"><div className="panel-heading"><div><h2>{template.name}</h2>
        <p>{template.architecture.nodes.length} components · {template.workload.arrival_rps} req/s demo workload</p></div><GitFork size={17}/></div>
        <img src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(diagramSvg(template.architecture, false))}
          alt={'Topology diagram of the ' + template.name + ' reference architecture'}/></div>}
      <div className="welcome-path">
        {[
          { title: 'Model the topology', detail: 'Connect services and configure replica counts, queues, and timeouts.', path: '/studio', Icon: GitFork },
          { title: 'Run a seeded workload', detail: 'Inspect request latency, throughput, and the busiest components.', path: '/simulation', Icon: Activity },
          { title: 'Compare capacity changes', detail: 'Evaluate alternatives against the same traffic and cost assumptions.', path: '/performance', Icon: Gauge },
        ].map(({ title, detail, path, Icon }) => <Link className="surface welcome-step" to={path} key={path}>
          <span className="metric-icon purple"><Icon size={16}/></span><div><h2>{title}</h2><p>{detail}</p></div><ChevronRight size={15}/>
        </Link>)}
      </div>
    </main>
  </div>;
}

export default function App() {
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();
  const path = useLocation().pathname.replace(/\/$/, '') || '/welcome';
  const page = pages[path];
  const workspace = useWorkspace();
  const { project, graph, pending, saving, saveError, conflict, save } = workspace;
  const cache = useQueryClient();
  const projects = useQuery({ queryKey: ['projects'], queryFn: api.projects });
  const templates = useQuery({ queryKey: ['templates'], queryFn: api.templates, staleTime: Infinity });
  const run = useSimulation(project?.id);
  const [config, setConfig] = useState<RunConfig>(DEFAULT_RUN_CONFIG);
  const [theme, setTheme] = useState(() => localStorage.getItem('archforge-theme') === 'light' ? 'light' : 'dark');
  const [sidebar, setSidebar] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const [dialog, setDialog] = useState<'command' | 'versions' | 'new' | 'help' | null>(null);
  const [command, setCommand] = useState('');
  const [newName, setNewName] = useState('');
  const [busy, setBusy] = useState(false);
  const importRef = useRef<HTMLInputElement>(null);
  const initial = useRef(false);
  const versions = useQuery({
    queryKey: ['versions', project?.id, project?.revision],
    queryFn: () => api.versions(project!.id),
    enabled: dialog === 'versions' && !!project,
  });
  const fingerprint = useMemo(() => graph ? graphFingerprint(graph) : '', [graph]);
  const analysis = useQuery({
    queryKey: ['analysis', project?.id, project?.revision],
    queryFn: () => api.analyze(project!.architecture),
    enabled: !!project && !pending && !saving,
    staleTime: 60_000,
    gcTime: 60_000,
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('archforge-theme', theme);
  }, [theme]);
  useEffect(() => { document.title = path === '/welcome' ? 'ArchForge AI' : (page?.title ?? 'Workspace') + ' · ArchForge AI'; }, [page?.title, path]);
  useEffect(() => {
    if (!pending || saving || saveError) return;
    const timeout = window.setTimeout(() => void save(), 650);
    return () => window.clearTimeout(timeout);
  }, [pending, saving, fingerprint, saveError, save]);
  useEffect(() => {
    if (!pending && !saving) return;
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [pending, saving]);
  useEffect(() => {
    const keyboard = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommand('');
        setDialog(current => current === 'command' ? null : 'command');
      }
    };
    window.addEventListener('keydown', keyboard);
    return () => window.removeEventListener('keydown', keyboard);
  }, []);

  function adopt(next: Project, suggested?: Template['workload']) {
    useWorkspace.getState().load(next);
    localStorage.setItem('archforge-project', next.id);
    let workload = suggested;
    if (suggested) localStorage.setItem('archforge-workload-' + next.id, JSON.stringify(suggested));
    else {
      try { workload = JSON.parse(localStorage.getItem('archforge-workload-' + next.id) ?? 'null') ?? undefined; }
      catch { /* Fall back to the default workload if a prior entry is malformed. */ }
    }
    setConfig({ ...DEFAULT_RUN_CONFIG, ...workload });
  }

  useEffect(() => {
    if (initial.current || !projects.data?.length) return;
    initial.current = true;
    const cached = localStorage.getItem('archforge-project');
    const id = projects.data.find(item => item.id === cached)?.id ?? 'commerce-demo';
    setOpening(true);
    void api.project(id).then(next => {
      adopt(next);
    }).catch(error => setProjectError((error as Error).message)).finally(() => setOpening(false));
  }, [projects.data]);

  function go(to: string) { setMobile(false); setDialog(null); navigate(to); }
  async function flushSave() {
    for (let attempt = 0; attempt < 3; attempt++) {
      const current = useWorkspace.getState();
      if ((!current.pending && !current.saving) || current.conflict) return !current.conflict;
      if (!await current.save()) return false;
    }
    return !useWorkspace.getState().pending;
  }
  async function open(id: string) {
    if (opening || busy) return;
    setOpening(true);
    setProjectError(null);
    try {
      if (!await flushSave()) { toast.error('Resolve the save error before switching projects.'); return; }
      const next = await api.project(id);
      adopt(next, templates.data?.find(template => template.name === next.architecture.name)?.workload);
      go('/studio');
    } catch (failure) {
      setProjectError((failure as Error).message);
    } finally { setOpening(false); }
  }
  async function create(architecture: Architecture, suggested?: Template['workload']) {
    if (busy) return;
    setBusy(true);
    try {
      if (!await flushSave()) { toast.error('Resolve the save error before creating another project.'); return; }
      const next = await api.create(architecture);
      adopt(next, suggested);
      void cache.invalidateQueries({ queryKey: ['projects'] });
      go('/studio');
      toast.success('Project created.');
    } catch (error) { toast.error((error as Error).message); }
    finally { setBusy(false); }
  }
  async function importGraph(file?: File) {
    if (!file) return;
    try {
      if (file.size > 2 * 1024 * 1024) throw new Error('Architecture JSON must be smaller than 2 MB.');
      const verified = await api.validate(JSON.parse(await file.text()));
      await create(verified);
    } catch (error) { toast.error((error as Error).message); }
  }
  async function restore(revision: number) {
    if (!project || busy) return;
    setBusy(true);
    try {
      if (!await flushSave()) throw new Error('Resolve the save error before restoring a revision.');
      const previous = await api.version(project.id, revision);
      workspace.change(previous.architecture);
      if (!await save()) throw new Error('Could not save the restored revision.');
      toast.success('Revision ' + revision + ' restored.');
      setDialog(null);
    } catch (error) { toast.error((error as Error).message); }
    finally { setBusy(false); }
  }
  async function reloadLatest() {
    if (!project || saving || !window.confirm('Replace local edits with the latest saved revision?')) return;
    try { adopt(await api.project(project.id)); toast.success('Latest revision loaded.'); }
    catch (error) { toast.error((error as Error).message); }
  }
  async function exportGraph(format: 'json' | 'svg' | 'png' | 'markdown') {
    if (!graph) return;
    try {
      const name = slug(graph.name);
      if (format === 'json') download(JSON.stringify(graph, null, 2), name + '.json', 'application/json');
      if (format === 'svg') download(diagramSvg(graph), name + '.svg', 'image/svg+xml');
      if (format === 'png') await exportPng(graph);
      if (format === 'markdown') {
        const review = await api.analyze(graph);
        const matched = run.state?.job.status === 'completed' && graphFingerprint(run.state.architecture) === fingerprint
          ? run.state.job.result ?? undefined : undefined;
        download(markdownReport(graph, review, matched), name + '.md', 'text/markdown');
      }
      toast.success('Download prepared.');
    } catch (error) { toast.error((error as Error).message); }
  }
  function changeTheme() { setTheme(value => value === 'dark' ? 'light' : 'dark'); }
  const matchingResult = run.state?.job.status === 'completed' && graphFingerprint(run.state.architecture) === fingerprint
    ? run.state.job.result ?? undefined : undefined;
  const commandItems = [
    ...navigation.flatMap(group => group.links.map(link => ({ label: 'Open ' + link.label, icon: link.icon, action: () => go(link.to) }))),
    { label: 'New architecture project', icon: Plus, action: () => { setNewName(''); setDialog('new'); } },
    { label: 'Import architecture JSON', icon: Upload, action: () => { setDialog(null); importRef.current?.click(); } },
    ...(graph ? [{ label: 'Export architecture JSON', icon: FileDown, action: () => { setDialog(null); void exportGraph('json'); } }] : []),
    { label: 'Switch color theme', icon: theme === 'dark' ? Sun : Moon, action: () => { setDialog(null); changeTheme(); } },
  ].filter(item => item.label.toLowerCase().includes(command.trim().toLowerCase()));

  if (path === '/welcome') return <Welcome template={templates.data?.[0]} theme={theme} changeTheme={changeTheme}/>;
  if (!page) return <Navigate to="/studio" replace/>;

  return <div className={'app-shell' + (sidebar ? ' compact-shell' : '') + (mobile ? ' mobile-open' : '')}>
    <a className="skip-link" href="#main">Skip to content</a>
    {mobile && <button className="mobile-scrim" onClick={() => setMobile(false)} type="button" aria-label="Close navigation"/>}
    <aside className="sidebar" aria-label="Workspace navigation">
      <div className="brand-line">
        <NavLink to="/" className="brand" onClick={() => setMobile(false)} title="ArchForge AI home">
          <span className="brand-mark"><Blocks size={20} strokeWidth={1.8}/></span>
          <span className="brand-name">ArchForge<span>AI</span></span>
        </NavLink>
        <button className="icon-button collapse-nav" type="button" onClick={() => setSidebar(value => !value)} aria-label={sidebar ? 'Expand navigation' : 'Collapse navigation'} title={sidebar ? 'Expand navigation' : 'Collapse navigation'}><PanelLeftClose size={16}/></button>
      </div>
      <button className="workspace-switch" type="button" onClick={() => go('/projects')} title="Local workspace">
        <span className="workspace-mark"><LayoutGrid size={15}/></span>
        <span><strong>Local workspace</strong><small>{project?.name ?? 'Projects & templates'}</small></span>
        <ChevronDown size={14}/>
      </button>
      <button className="search-entry" type="button" onClick={() => { setCommand(''); setDialog('command'); }} title="Command palette">
        <Search size={15}/><span>Search commands</span><kbd>Ctrl K</kbd>
      </button>
      <nav>{navigation.map(group => <div className="nav-group" key={group.section}>
        <div className="nav-label">{group.section}</div>
        {group.links.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} title={label}
          className={({ isActive }) => 'nav-link' + ((isActive || (path === '/studio' && to === '/studio')) ? ' active' : '')}
          onClick={() => setMobile(false)}><Icon size={17}/><span>{label}</span></NavLink>)}
      </div>)}</nav>
      <div className="sidebar-bottom">
        <button className="nav-link" onClick={changeTheme} type="button" title="Toggle color theme">{theme === 'dark' ? <Sun size={17}/> : <Moon size={17}/>}<span>{theme === 'dark' ? 'Light theme' : 'Dark theme'}</span></button>
        <NavLink to="/settings" className={({ isActive }) => 'nav-link' + (isActive ? ' active' : '')} onClick={() => setMobile(false)} title="Settings"><Settings2 size={17}/><span>Settings</span></NavLink>
        <button className="nav-link" onClick={() => setDialog('help')} type="button" title="Keyboard shortcuts"><CircleHelp size={17}/><span>Keyboard shortcuts</span></button>
        <div className="local-status"><span className="status-dot"/><span>Local development</span></div>
      </div>
    </aside>
    <div className="workspace-main">
      <header className="topbar">
        <div className="breadcrumbs">
          <button className="icon-button open-nav" aria-label="Open navigation" type="button" onClick={() => setMobile(true)}><Menu size={20}/></button>
          <button type="button" onClick={() => go('/projects')}>Workspace</button><ChevronRight size={13}/><span>{path === '/projects' ? 'Projects' : project?.name ?? 'Architecture'}</span>
        </div>
        <div className="topbar-end">
          <button className="icon-button mobile-search" onClick={() => { setCommand(''); setDialog('command'); }} aria-label="Search commands" type="button"><Command size={16}/></button>
          <span className="top-status"><span className={'status-dot ' + (projects.isError ? 'failed' : projects.isSuccess ? '' : 'queued')}/>{projects.isError ? 'API unavailable' : projects.isSuccess ? 'Local engine' : 'Connecting'}</span>
          <span className="topbar-rule"/><span className="avatar" title="Local workspace">AF</span>
        </div>
      </header>
      <main id="main" className="main-content">
        <div className="page-header">
          <LazyMotion features={domAnimation}><m.div key={path} className="heading-text" initial={reduceMotion ? false : { opacity: 0.65, y: 3 }}
            animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.16 }}>
            <div className="page-kicker"><span/> {page.label}</div><h1>{page.title}</h1><p>{page.description}</p>
          </m.div></LazyMotion>
          <div className="page-actions">
            {path === '/studio' && graph && <><button className="button secondary" type="button" title="Version history" onClick={() => setDialog('versions')}><History size={16}/><span>History</span></button>
              <details className="action-menu"><summary className="button secondary"><ArrowDownToLine size={16}/><span>Export</span><ChevronDown size={13}/></summary>
                <div className="dropdown" onClick={event => event.currentTarget.closest('details')?.removeAttribute('open')}>
                  <button onClick={() => void exportGraph('json')} type="button">Architecture JSON</button><button onClick={() => void exportGraph('svg')} type="button">Diagram SVG</button>
                  <button onClick={() => void exportGraph('png')} type="button">Diagram PNG</button><button onClick={() => void exportGraph('markdown')} type="button">Report Markdown</button>
                </div>
              </details>
              <button className="button primary" type="button" onClick={() => go('/simulation')}><Play size={15}/> <span>Simulate</span></button></>}
            {path === '/projects' && <><button type="button" className="button secondary" onClick={() => importRef.current?.click()}><Upload size={15}/> Import JSON</button>
              <button type="button" className="button primary" onClick={() => { setNewName(''); setDialog('new'); }}><Plus size={16}/> New project</button></>}
          </div>
        </div>
        {(projectError || projects.isError) && <div className="notice error-notice" role="alert">
          <span>{projectError ?? (projects.error as Error)?.message}</span><button type="button" className="button secondary"
            onClick={() => { setProjectError(null); initial.current = false; if (projects.data?.length) void open(project?.id ?? 'commerce-demo'); else void projects.refetch(); }}>Retry</button>
        </div>}
        {saveError && <div className="notice error-notice" role="alert"><span>Changes could not be saved. {saveError}</span>
          <button type="button" className="button secondary" onClick={() => conflict ? void reloadLatest() : void save()}>{conflict ? 'Load latest' : 'Retry save'}</button>
        </div>}
        {path === '/projects' ? <>
          <section className="surface project-list"><div className="panel-heading"><div><h2>Saved projects</h2><p>Architectures and their version history.</p></div><Layers3 size={17}/></div>
            {projects.isPending ? <p className="section-padding">Loading projects…</p> : projects.data?.map(item => <button className="project-row" key={item.id}
              disabled={opening || busy} type="button" onClick={() => void open(item.id)}>
              <span className="workspace-mark"><GitFork size={17}/></span><span><strong>{item.id === project?.id ? graph?.name : item.name}</strong><small>Revision {item.id === project?.id ? project.revision : item.revision}</small></span><ChevronRight size={15}/>
            </button>)}
          </section>
          <section className="templates-section"><div className="panel-heading"><div><h2>Architecture templates</h2><p>Each template includes a reproducible workload.</p></div></div>
            {templates.isError && <p className="error-text">{(templates.error as Error).message}</p>}
            {templates.isPending && <Loading/>}
            <div className="template-grid">{templates.data?.map((template, index) => <button type="button" className="surface template-card" key={template.id} disabled={busy || opening}
              onClick={() => void create(template.architecture, template.workload)}>
              <span className={'metric-icon ' + ['purple', 'teal', 'blue', 'amber'][index % 4]}><Blocks size={18}/></span>
              <strong>{template.name}</strong><span>{template.description}</span>
              <small>{template.architecture.nodes.length} components · {template.workload.arrival_rps} req/s workload <ArrowRight size={14}/></small>
            </button>)}</div>
          </section>
        </> : path === '/settings' ? <section className="surface engineering-card settings">
          <div className="panel-heading"><div><h2>Appearance</h2><p>Theme is stored in this browser.</p></div>
            <div className="segmented"><button type="button" aria-pressed={theme === 'dark'} onClick={() => setTheme('dark')}>Dark</button>
              <button type="button" aria-pressed={theme === 'light'} onClick={() => setTheme('light')}>Light</button></div></div>
          <div className="panel-heading"><div><h2>API reference</h2><p>Inspect request and response schemas in the local OpenAPI explorer.</p></div>
            <a href="/api/docs" target="_blank" rel="noreferrer" className="button secondary"><FileText size={15}/> Open API docs</a></div>
        </section> : path === '/architect' ? <Suspense fallback={<Loading/>}><Architect create={create}/></Suspense> : graph && project ? <>
          {path === '/studio' && <>
            <div className="studio-context"><div><span className="context-icon"><GitFork size={14}/></span><strong>{graph.name}</strong>
              <span className="context-divider"/><span>{graph.nodes.length} components</span><span>{graph.edges.length} connections</span></div>
              <span className="save-status" aria-live="polite"><span className={'status-dot ' + (saveError ? 'failed' : saving || pending ? 'queued' : '')}/>
                {saveError ? 'Save failed' : saving ? 'Saving…' : pending ? 'Unsaved changes' : 'Revision ' + project.revision + ' saved'}</span></div>
            <Suspense fallback={<Loading/>}><Studio key={project.id} architecture={graph} onChange={workspace.change} onUndo={workspace.undo} onRedo={workspace.redo}
              canUndo={workspace.past.length > 0} canRedo={workspace.future.length > 0}/></Suspense>
            <div className="studio-summary">
              <section className="surface review-card"><div className="panel-heading"><div className="heading-with-icon"><span className="metric-icon purple"><ShieldCheck size={17}/></span>
                <div><h2>Architecture review</h2><p>Deterministic checks on the saved topology.</p></div></div></div>
                <div className="review-body">
                  {analysis.isError ? <p className="error-text">{(analysis.error as Error).message}</p> : analysis.data ?
                    analysis.data.findings.length ? analysis.data.findings.slice(0, 2).map(item => <div className="finding-inline" key={item.code + item.nodes.join()}>
                      <span className={'finding-severity ' + item.severity}>{item.severity}</span><span>{item.detail}</span></div>) :
                      <p>Graph checks returned no dependency findings.</p> : <p>{pending ? 'Checking after save…' : 'Checking topology…'}</p>}
                </div>
              </section>
              <section className="surface review-card"><div className="panel-heading"><div className="heading-with-icon"><span className="metric-icon teal"><Activity size={17}/></span>
                <div><h2>Simulation snapshot</h2><p>Results for this graph revision.</p></div></div><button className="icon-button" type="button"
                  onClick={() => go('/simulation')} aria-label="Open Traffic Simulation" title="Open Traffic Simulation"><ArrowRight size={17}/></button></div>
                <div className="review-body">{run.state?.job.status === 'completed' && run.state.job.result && !run.state.config.failures.length
                  && graphFingerprint(run.state.architecture) === fingerprint ?
                  <div className="snapshot-values"><strong>{run.state.job.result.summary.throughput_rps.toFixed(1)} req/s</strong><span>successful throughput</span></div> :
                  <p>Run a workload to see throughput and latency here.</p>}</div>
              </section>
            </div>
          </>}
          <Suspense fallback={<Loading/>}>
            {(path === '/simulation' || path === '/chaos') && <SimulationPanel key={path + project.id} projectId={project.id}
              architecture={graph} run={run} config={config} setConfig={setConfig} chaos={path === '/chaos'}/>}
            {(path === '/performance' || path === '/compare') && <Experiments key={path + project.id} graph={graph} projectId={project.id}
              projects={projects.data ?? []} config={config} create={create} compare={path === '/compare'}/>}
            {path === '/security' && <Security analysis={analysis.data} error={analysis.error?.message}/>}
            {path === '/cost' && <Costs graph={graph}/>}
            {path === '/docs' && <Docs graph={graph} analysis={analysis.data} result={matchingResult}/>}
            {path === '/overview' && <Overview graph={graph} analysis={analysis.data} totalProjects={projects.data?.length ?? 0}/>}
            {(path === '/code' || path === '/infrastructure') &&
              <BuildStudio key={path + project.id} architecture={graph} mode={path === '/code' ? 'code' : 'infrastructure'}/>}
          </Suspense>
        </> : !projectError && !projects.isError && <Loading/>}
      </main>
    </div>
    <input hidden ref={importRef} type="file" accept=".json,application/json" onChange={event => {
      const file = event.target.files?.[0]; event.target.value = ''; void importGraph(file);
    }}/>
    {dialog === 'new' && <Dialog title="New architecture project" onClose={() => setDialog(null)}>
      <form className="dialog-form" onSubmit={event => { event.preventDefault(); if (newName.trim()) void create({ schema_version: 1, name: newName.trim(), nodes: [], edges: [] }); }}>
        <label>Project name<input autoFocus value={newName} maxLength={100} required placeholder="e.g. Payments Platform" onChange={event => setNewName(event.target.value)}/></label>
        <button type="submit" className="button primary" disabled={busy || !newName.trim()}>Create project</button>
      </form></Dialog>}
    {dialog === 'versions' && <Dialog title="Version history" onClose={() => setDialog(null)}>
      {versions.isPending ? <p>Loading revisions…</p> : versions.isError ? <p className="error-text">{(versions.error as Error).message}</p> :
        <div className="versions-list">{versions.data?.map(version => <div className="version-row" key={version.revision}>
          <div><strong>Revision {version.revision}</strong><small>{new Date(version.created_at).toLocaleString()}</small></div>
          {version.revision === project?.revision ? <span className="current-tag">Current</span> :
            <button type="button" className="button secondary" disabled={busy} onClick={() => void restore(version.revision)}>Restore</button>}
        </div>)}</div>}</Dialog>}
    {dialog === 'command' && <Dialog title="Command palette" onClose={() => setDialog(null)}>
      <form className="command-form" onSubmit={event => { event.preventDefault(); commandItems[0]?.action(); }}>
        <label className="command-input"><Search size={18}/><input autoFocus placeholder="Type a command…" aria-label="Search actions" value={command} onChange={event => setCommand(event.target.value)}/></label>
        <div className="command-results">{commandItems.map(({ label, icon: Icon, action }) =>
          <button type="button" key={label} onClick={action}><Icon size={17}/>{label}<ChevronRight size={14}/></button>)}
          {!commandItems.length && <p>No matching commands.</p>}</div>
      </form></Dialog>}
    {dialog === 'help' && <Dialog title="Keyboard shortcuts" onClose={() => setDialog(null)}>
      <div className="shortcut-list"><div><span>Command palette</span><kbd>Ctrl / ⌘ + K</kbd></div><div><span>Undo canvas edit</span><kbd>Ctrl / ⌘ + Z</kbd></div>
        <div><span>Redo canvas edit</span><kbd>Ctrl / ⌘ + Shift + Z</kbd></div><div><span>Copy / paste canvas selection</span><kbd>Ctrl / ⌘ + C / V</kbd></div></div>
    </Dialog>}
  </div>;
}
