import { useI18n } from '../i18n';
import { useState } from 'react'
import { ArrowLeft, ArrowRight, ChevronDown, Copy, GripVertical, Layers3, Search, Trash2, X } from 'lucide-react'
import { NODE_CATALOG, type Architecture, type ArchEdge, type ArchNode, type EdgeConfig, type NodeConfig, type NodeType } from '../model'
import { accent, ComponentIcon, modeIcons } from './graph'

export const dragMime = 'application/x-archforge-component'
const catalog = Object.entries(NODE_CATALOG) as [NodeType, (typeof NODE_CATALOG)[NodeType]][]

export function Library({ onAdd, onClose }: { onAdd: (type: NodeType) => void; onClose: () => void }) {
  const { t, formatLocale } = useI18n();
  const [query, setQuery] = useState('')
  const groups = new Map<string, typeof catalog>()
  for (const entry of catalog) {
    const [type, info] = entry
    const searchable = [type, info.name, info.category, t(info.name), t(info.category), t(info.description)].join(' ');
    if (!searchable.toLocaleLowerCase(formatLocale).includes(query.trim().toLocaleLowerCase(formatLocale))) continue
    if (!groups.has(info.category)) groups.set(info.category, [])
    groups.get(info.category)!.push(entry)
  }
  return <aside className="sf-panel" aria-label={t("Component library")}>
    <div className="sf-panel-title"><div><Layers3 size={16}/><h3>{t("Component library")}</h3></div><button className="sf-icon-button" aria-label={t("Close component library")} onClick={onClose}><X size={15}/></button></div>
    <label className="sf-library-search"><Search size={14}/><input value={query} onChange={e => setQuery(e.target.value)} placeholder={t("Find a component…")} aria-label={t("Find a component")}/></label>
    <div className="sf-panel-scroll sf-catalog">
      {[...groups].map(([category, entries]) => <section key={category}><h4>{t(category)}</h4>
        {entries.map(([type, info]) => <button key={type} type="button" className="sf-library-item" style={accent(info.color)} onClick={() => onAdd(type)} draggable
          onDragStart={e => { e.dataTransfer.setData(dragMime, type); e.dataTransfer.effectAllowed = 'copy' }} title={t(info.description)}>
          <span className="sf-library-icon"><ComponentIcon type={type}/></span><span>{t(info.name)}</span><GripVertical size={13} className="sf-grip"/>
        </button>)}
      </section>)}
      {groups.size === 0 && <p className="sf-empty-search">{t('No components match “{query}”.', { query })}</p>}
    </div>
    <div className="sf-panel-hint"><GripVertical size={12}/>{t("Drag or click to add")}</div>
  </aside>
}

type NumberKey = { [K in keyof NodeConfig]-?: NodeConfig[K] extends number ? K : never }[keyof NodeConfig]
type Field = [NumberKey, string, number, number?, number?]
const resources: Field[] = [
  ['replicas', 'Replicas', 1, 32, 1], ['cpu_cores', 'CPU cores', Number.MIN_VALUE, 128], ['memory_mb', 'Memory (MB)', 1, 1048576, 1],
  ['capacity_rps', 'Capacity (req/s)', Number.MIN_VALUE, 100000], ['latency_ms', 'Latency (ms)', 0, 60000],
  ['cost_per_hour', 'Hourly cost ($)', 0, 10000], ['availability', 'Availability', 0, 1],
]
const reliability: Field[] = [
  ['failure_probability', 'Failure probability', 0, 1], ['retries', 'Retries', 0, 5, 1],
  ['timeout_ms', 'Timeout (ms)', Number.MIN_VALUE, 120000], ['queue_capacity', 'Queue capacity', 0, 2000, 1],
  ['breaker_threshold', 'Breaker threshold', 0, 1000, 1], ['breaker_recovery_ms', 'Breaker recovery (ms)', Number.MIN_VALUE, 120000],
  ['autoscale_max_replicas', 'Autoscaling limit', 1, 32, 1],
]
const workload: Field[] = [
  ['latency_cv', 'Latency variation', 0, 3], ['request_memory_mb', 'Request memory (MB)', Number.MIN_VALUE, 1048576],
  ['connection_pool', 'Connection pool', 1, 256, 1], ['cache_hit_rate', 'Cache hit rate', 0, 1], ['rate_limit_rps', 'Rate limit (req/s)', 0, 100000],
]

function TextField({ label, value, onSave, required = false, maxLength }: { label: string; value: string; onSave: (v: string) => void; required?: boolean; maxLength: number }) {
  return <label className="sf-field sf-text-field"><span>{label}</span><input key={value} defaultValue={value} required={required} maxLength={maxLength}
    onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }}
    onBlur={e => { const next = e.target.value.trim(); if (required && !next) e.target.value = value; else if (next !== value) onSave(next) }} /></label>
}

function NumericField({ label, value, min, max, step, onSave }: { label: string; value: number; min: number; max?: number; step?: number; onSave: (v: number) => void }) {
  return <label className="sf-field"><span>{label}</span><input key={value} type="number" min={min} max={max} step={step ?? 'any'} defaultValue={value} required
    onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }} onBlur={e => {
      const n = e.currentTarget.valueAsNumber
      if (e.currentTarget.validity.valid && Number.isFinite(n)) { if (n !== value) onSave(n) }
      else { e.currentTarget.reportValidity(); e.currentTarget.value = String(value) }
    }}/></label>
}

function SettingGroup({ title, children, open }: { title: string; children: React.ReactNode; open?: boolean }) {
  return <details className="sf-group" open={open}><summary>{title}<ChevronDown size={13}/></summary><div>{children}</div></details>
}

export function Inspector({ node, edge, architecture, onNode, onEdge, onBack, onDuplicate, onDelete }: {
  node?: ArchNode; edge?: ArchEdge; architecture: Architecture; onNode: (n: ArchNode) => void; onEdge: (e: ArchEdge) => void
  onBack: () => void; onDuplicate: () => void; onDelete: () => void
}) {
  const { t } = useI18n();
  function numeric(fields: Field[]) {
    return node && fields.map(([key, label, min, max, step]) => <NumericField key={key} label={t(label)} min={min} max={max} step={step} value={node.config[key]}
      onSave={v => onNode({ ...node, config: { ...node.config, [key]: v } })}/>)
  }
  const edgeConfig = (value: Partial<EdgeConfig>) => { if (edge) onEdge({ ...edge, config: { ...edge.config, ...value } }) }
  const ModeIcon = edge ? modeIcons[edge.config.mode] : null
  return <aside className="sf-panel sf-inspector" aria-label={t("Properties inspector")}>
    <div className="sf-panel-title"><div><button className="sf-icon-button" aria-label={t("Back to component library")} onClick={onBack}><ArrowLeft size={15}/></button><h3>{t("Inspector")}</h3></div><span className="sf-id-tag">{node ? t("NODE") : t("EDGE")}</span></div>
    <div className="sf-panel-scroll" key={node?.id ?? edge?.id}>
      {node && <>
        <div className="sf-inspect-name" style={accent(NODE_CATALOG[node.type].color)}><span className="sf-library-icon"><ComponentIcon type={node.type} size={20}/></span><div><small>{t(NODE_CATALOG[node.type].category)}</small><strong>{t(NODE_CATALOG[node.type].name)}</strong></div></div>
        <div className="sf-edit-name"><TextField label={t("Component name")} value={node.label} maxLength={90} required onSave={label => onNode({ ...node, label })}/></div>
        <SettingGroup title={t("Resources")} open>{numeric(resources)}</SettingGroup>
        <SettingGroup title={t("Reliability")}>{numeric(reliability)}</SettingGroup>
        <SettingGroup title={t("Traffic and security")}>{numeric(workload)}
          <label className="sf-field sf-text-field"><span>{t("Load balancing")}</span><select value={node.config.balancing} onChange={e => onNode({ ...node, config: { ...node.config, balancing: e.target.value as NodeConfig['balancing'] } })}>
            {['round_robin','weighted_round_robin','least_connections','random','consistent_hashing'].map(i => <option key={i} value={i}>{t(i).replaceAll('_', ' ')}</option>)}</select></label>
          <TextField label={t("Region")} value={node.config.region} maxLength={48} required onSave={region => onNode({ ...node, config: { ...node.config, region } })}/>
          {(['authenticated','public'] as const).map(k => <label className="sf-field" key={k}><span>{k === 'public' ? t("Public access") : t("Authenticated")}</span><input type="checkbox" checked={node.config[k]} onChange={e => onNode({ ...node, config: { ...node.config, [k]: e.target.checked } })}/></label>)}
        </SettingGroup>
      </>}
      {edge && <>
        <div className="sf-inspect-name" style={accent('#a599f3')}><span className="sf-library-icon">{ModeIcon && <ModeIcon size={19}/>}</span><div><small>{t("Connection")}</small><strong>{t(edge.config.mode)}</strong></div></div>
        <div className="sf-connection-ends"><span>{architecture.nodes.find(n => n.id === edge.source)?.label}</span><ArrowRight size={13}/><span>{architecture.nodes.find(n => n.id === edge.target)?.label}</span></div>
        <SettingGroup title={t("Connection settings")} open>
          <TextField label={t("Label")} value={edge.config.label} maxLength={40} onSave={label => edgeConfig({ label })}/>
          <label className="sf-field"><span>{t("Mode")}</span><select value={edge.config.mode} onChange={e => edgeConfig({ mode: e.target.value as EdgeConfig['mode'] })}>
            {Object.keys(modeIcons).map(m => <option value={m} key={m} disabled={edge.source === edge.target && m !== 'feedback'}>{t(m)}</option>)}</select></label>
          <NumericField label={t("Latency (ms)")} value={edge.config.latency_ms} min={0} max={60000} onSave={latency_ms => edgeConfig({ latency_ms })}/>
          <NumericField label={t("Weight")} value={edge.config.weight} min={Number.MIN_VALUE} max={10000} onSave={weight => edgeConfig({ weight })}/>
          <label className="sf-field"><span>{t("Encrypted (TLS)")}</span><input type="checkbox" checked={edge.config.tls} onChange={e => edgeConfig({ tls: e.target.checked })}/></label>
        </SettingGroup>
      </>}
    </div>
    <div className="sf-inspect-actions">{node && <button onClick={onDuplicate}><Copy size={13}/>{t("Duplicate")}</button>}<button onClick={onDelete}><Trash2 size={13}/>{t("Delete")}</button></div>
  </aside>
}
