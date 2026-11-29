import { useI18n } from './i18n';
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowDownToLine, Box, Boxes, Check, ChevronRight, Container, Copy, FileCode2,
  FileJson, FileText, Folder, Layers3, LoaderCircle, Network, Search, Server, Terminal,
} from 'lucide-react'
import { download } from './exports'
import { apiHeaders } from './api'
import { graphFingerprint, type Architecture } from './model'
import './build-studio.css'

type Runtime = 'fastapi' | 'typescript' | 'go' | 'java'
type Mode = 'code' | 'infrastructure'
type SourceFile = { path: string; content: string }
type Workload = { id: string; name: string; type: string; service?: string }
type Preview = { runtime: Runtime; archive_name: string; entrypoint: string; files: SourceFile[]; workloads: Workload[]; references: Workload[] }
const runtimes = { fastapi: 'Python · FastAPI', typescript: 'Node · TypeScript', go: 'Go', java: 'Java' }
const runtimeStorage = 'archforge.generator.runtime'
const infraFile = (path: string) => path === 'Dockerfile' || path === 'compose.json' || path.startsWith('k8s/')
const commonFile = (path: string) => path === 'README.md' || path === 'architecture.json'

async function generate(endpoint: 'preview' | 'archive', architecture: Architecture, runtime: Runtime, signal?: AbortSignal) {
  const response = await fetch('/api/generation/' + endpoint, {
    method: 'POST', headers: { ...apiHeaders('POST'), 'Content-Type': 'application/json' },
    body: JSON.stringify({ architecture, runtime }), signal,
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'Generation failed (HTTP ' + response.status + ').')
  }
  return response
}

function FileIcon({ path }: { path: string }) {
  if (path === 'Dockerfile' || path === 'compose.json') return <Container size={14} className="bs-file-blue"/>
  if (path.startsWith('k8s/')) return <Network size={14} className="bs-file-teal"/>
  if (path.endsWith('.json')) return <FileJson size={14} className="bs-file-amber"/>
  if (/\.(ts|go|java|py)$/.test(path)) return <FileCode2 size={14} className="bs-file-purple"/>
  return <FileText size={14}/>
}

type Tree = { files: SourceFile[]; folders: Map<string, Tree> }
function treeOf(files: SourceFile[]) {
  const tree: Tree = { files: [], folders: new Map() }
  for (const file of files) {
    let parent = tree
    for (const folder of file.path.split('/').slice(0, -1)) {
      if (!parent.folders.has(folder)) parent.folders.set(folder, { files: [], folders: new Map() })
      parent = parent.folders.get(folder)!
    }
    parent.files.push(file)
  }
  return tree
}

function Explorer({ tree, active, onSelect, query }: { tree: Tree; active: string; onSelect: (p: string) => void; query: string }) {
  return <>
    {[...tree.folders].map(([name, child]) => <details key={name} className="bs-folder" open={Boolean(query) || name !== 'services' || active.startsWith('services/')}>
      <summary><ChevronRight size={11}/><Folder size={14}/>{name}</summary>
      <div><Explorer tree={child} active={active} onSelect={onSelect} query={query}/></div>
    </details>)}
    {tree.files.map(file => <button type="button" key={file.path} className={'bs-file' + (active === file.path ? ' active' : '')}
      title={file.path} aria-label={'Preview ' + file.path} aria-pressed={file.path === active} onClick={() => onSelect(file.path)}>
      <FileIcon path={file.path}/><span>{file.path.split('/').at(-1)}</span></button>)}
  </>
}

// Render every token as a text node so graph labels and code remain literal.
const tokens = /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\/\/.*$|#.*$|\b(?:class|public|static|var|const|if|else|return|import|from|def|async|await|func|package|export|new|true|false|null|None|for|try|finally|FROM|WORKDIR|COPY|RUN|CMD|EXPOSE|USER|ENTRYPOINT)\b|\b\d+(?:\.\d+)?\b)/g
function lineCode(line: string) {
  return line.split(tokens).map((part, i) => {
    if (!(i % 2)) return part
    const kind = part.startsWith('#') || part.startsWith('//') ? 'comment'
      : part.startsWith('"') || part.startsWith("'") ? 'string' : /^\d/.test(part) ? 'number' : 'keyword'
    return <span key={i} className={'bs-' + kind}>{part}</span>
  })
}

function FilePreview({ file }: { file: SourceFile }) {
  const { t } = useI18n();
  const [page, setPage] = useState(0)
  const [copyStatus, setCopyStatus] = useState('')
  const lines = useMemo(() => file.content.trimEnd().split('\n'), [file.content])
  const pageSize = 140
  const count = Math.ceil(lines.length / pageSize)
  async function copy() {
    try { await navigator.clipboard.writeText(file.content); setCopyStatus('Copied') }
    catch { setCopyStatus(t("Copy unavailable in this browser")) }
  }
  return <section className="bs-preview" aria-label={t("File preview")}>
    <header><span><FileIcon path={file.path}/><strong>{file.path}</strong></span>
      <button type="button" onClick={copy} aria-label={t("Copy file")} title={t("Copy file")}>{copyStatus === 'Copied' ? <Check size={14}/> : <Copy size={14}/>}<span>{copyStatus || 'Copy'}</span></button></header>
    <div className="bs-code" tabIndex={0} aria-label={'Contents of ' + file.path}>
      <pre><code>{lines.slice(page * pageSize, (page + 1) * pageSize).map((line, i) => <span className="bs-line" key={i}>
        <span aria-hidden className="bs-line-no">{page * pageSize + i + 1}</span><span>{lineCode(line)}</span>
      </span>)}</code></pre>
    </div>
    <footer><span>{lines.length.toLocaleString()}{' '}{t("lines")}</span>{count > 1 && <div>
      <button type="button" disabled={!page} onClick={() => setPage(n => n - 1)}>{t("Previous")}</button><span>{page + 1} / {count}</span>
      <button type="button" disabled={page + 1 === count} onClick={() => setPage(n => n + 1)}>{t("Next")}</button>
    </div>}<span>UTF-8</span></footer>
  </section>
}

export default function BuildStudio({ architecture, mode }: { architecture: Architecture; mode: Mode }) {
  const { t } = useI18n();
  const [runtime, setRuntime] = useState<Runtime>(() => {
    try { const value = localStorage.getItem(runtimeStorage); return value && Object.hasOwn(runtimes, value) ? value as Runtime : 'fastapi' }
    catch { return 'fastapi' }
  })
  const [selectedPath, setSelectedPath] = useState('')
  const [query, setQuery] = useState('')
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState('')
  const fingerprint = useMemo(() => graphFingerprint(architecture), [architecture])
  const preview = useQuery({
    queryKey: ['generation', runtime, fingerprint],
    queryFn: async ({ signal }): Promise<Preview> => (await generate('preview', architecture, runtime, signal)).json(),
    staleTime: Infinity, retry: 1,
  })
  const bundle = preview.data
  const files = useMemo(() => (bundle?.files ?? []).filter(f => commonFile(f.path) || (mode === 'code' ? !infraFile(f.path) : infraFile(f.path))), [bundle, mode])
  const tree = useMemo(() => treeOf(files.filter(f => f.path.toLowerCase().includes(query.toLowerCase()))), [files, query])
  const initial = mode === 'code' ? bundle?.entrypoint : 'compose.json'
  const active = files.find(f => f.path === selectedPath) ?? files.find(f => f.path === initial) ?? files.find(f => f.path === 'README.md') ?? files[0]
  async function downloadBundle() {
    if (!bundle) return
    setDownloading(true); setDownloadError('')
    try { const response = await generate('archive', architecture, runtime); download(await response.blob(), bundle.archive_name, 'application/zip') }
    catch (error) { setDownloadError(error instanceof Error ? error.message : t("Download failed.")) }
    finally { setDownloading(false) }
  }
  function chooseRuntime(value: Runtime) {
    setRuntime(value); setSelectedPath(''); setDownloadError(''); setQuery('')
    try { localStorage.setItem(runtimeStorage, value) } catch { /* Runtime selection still applies in memory. */ }
  }
  return <div className="bs-studio">
    <section className="surface bs-config" aria-label={t("Generation settings")}>
      <div className="bs-project"><span className={'bs-symbol ' + (mode === 'code' ? '' : 'teal')}>{mode === 'code' ? <Terminal size={21}/> : <Boxes size={21}/>}</span>
        <div><span>{t("Source architecture")}</span><strong>{architecture.name}</strong></div></div>
      <label className="bs-runtime"><span>{t("Application runtime")}</span><select value={runtime} onChange={e => chooseRuntime(e.target.value as Runtime)}>
        {Object.entries(runtimes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <button type="button" className="button primary" onClick={downloadBundle} disabled={!bundle || downloading}>
        {downloading ? <LoaderCircle size={15} className="bs-spin"/> : <ArrowDownToLine size={15}/>} {downloading ? t("Preparing ZIP…") : t("Download bundle")}</button>
    </section>
    {(preview.isError || downloadError) && <div className="surface bs-error" role="alert">{downloadError || preview.error?.message}
      {preview.isError && <button type="button" className="button" onClick={() => void preview.refetch()}>{t("Retry")}</button>}</div>}
    {preview.isPending && <div className="surface bs-loading"><LoaderCircle size={18} className="bs-spin"/>{t("Generating preview…")}</div>}
    {bundle && <>
      <div className="surface bs-browser">
        <aside aria-label={t("Generated files")} className="bs-explorer">
          <div className="bs-section-title"><Layers3 size={15}/><h2>{mode === 'code' ? t("Source files") : t("Infrastructure files")}</h2><span>{files.length}</span></div>
          <label className="bs-search"><Search size={13}/><input value={query} onChange={e => setQuery(e.target.value)} placeholder={t("Filter files…")} aria-label={t("Filter files")}/></label>
          <div className="bs-tree"><Explorer tree={tree} active={active?.path ?? ''} onSelect={setSelectedPath} query={query}/>
            {!tree.files.length && !tree.folders.size && <p>{t("No matching files.")}</p>}</div>
        </aside>
        {active && <FilePreview key={runtime + active.path + fingerprint} file={active}/>}
      </div>
      <section className="surface bs-coverage"><div className="panel-heading"><div><h2>{t("Workload coverage")}</h2>
        <p>{!bundle.workloads.length ? t("Add an application service, gateway, worker, container, or pod to generate runtime files.")
          : mode === 'code' ? t("Each workload exposes health and topology endpoints. Add business logic and dependency integrations in the starter.")
          : t("Compose and Kubernetes use the shared service image and configured replica counts. Provision external dependencies separately.")}</p></div>
        <span className="bs-zip-count"><Box size={13}/>{bundle.files.length}{' '}{t("files in ZIP")}</span></div>
        <div className="bs-coverage-grid">{([[t("Generated workloads"), bundle.workloads, Server], [t("External dependencies and clients"), bundle.references, Network]] as const).map(([title, items, Icon]) =>
          <details key={title}><summary><Icon size={15}/><strong>{title}</strong><span>{items.length}</span><ChevronRight size={13}/></summary>
            <div>{items.length ? items.map(item => <p key={item.id}><span>{item.name}</span><code>{item.service ?? item.type}</code></p>) : <p>{t("None in this architecture.")}</p>}</div></details>)}</div>
      </section>
    </>}
  </div>
}
