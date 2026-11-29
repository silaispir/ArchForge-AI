import { useI18n } from './i18n';
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent, type ReactNode } from 'react'
import {
  Background, BackgroundVariant, MarkerType, MiniMap, Position, ReactFlow, ReactFlowProvider, SelectionMode,
  useReactFlow, type Connection, type EdgeChange, type NodeChange, type XYPosition,
} from '@xyflow/react'
import {
  ArrowUpRight, Boxes, ChevronDown, ClipboardPaste, Copy, Focus, Hand,
  Keyboard, Layers3, LayoutDashboard, Link2, Map, Maximize, Minimize, Minus, MousePointer2,
  PanelRightClose, PanelRightOpen, Plus, Redo2, Share2, Trash2, Undo2, X,
} from 'lucide-react'
import { DEFAULT_EDGE_CONFIG, DEFAULT_NODE_CONFIG, NODE_CATALOG, type Architecture, type ArchEdge, type ArchNode, type NodeType } from './model'
import { edgeTypes, layout, NODE_HEIGHT, NODE_WIDTH, nodeTypes, type FlowEdge, type FlowNode } from './studio/graph'
import { dragMime, Inspector, Library } from './studio/Panels'
import '@xyflow/react/dist/style.css'
import './studio.css'

type StudioProps = {
  architecture: Architecture; onChange: (architecture: Architecture, mode?: 'preview' | 'commit') => void
  onUndo: () => void; onRedo: () => void; canUndo: boolean; canRedo: boolean
}
type Tool = 'select' | 'pan' | 'connect'
type Selected = { nodes: string[]; edges: string[] }
type GraphClip = { nodes: ArchNode[]; edges: ArchEdge[] }
type ContextMenu = { x: number; y: number; position: XYPosition; selection: Selected }
const emptySelection: Selected = { nodes: [], edges: [] }
const fitOptions = { padding: 0.09, minZoom: 0.14, maxZoom: 1.18 }
const portraitFitOptions = { ...fitOptions, padding: { top: '46px', bottom: '47px', left: '10px', right: '10px' } } as const
function canvasPosition(p: XYPosition, portrait: boolean) {
  return portrait ? { x: p.y * 1.48, y: p.x * .46 } : p
}
function architecturePosition(p: XYPosition, portrait: boolean) {
  return portrait ? { x: p.y / .46, y: p.x / 1.48 } : p
}
const shortcutRows = [['Select', 'V'], ['Pan', 'H'], ['Connect components', 'C'], ['Fit canvas', 'F'], ['Multi-select', 'Shift + click'], ['Copy / paste', 'Ctrl/⌘ C / V'], ['Duplicate', 'Ctrl/⌘ D'], ['Undo / redo', 'Ctrl/⌘ Z / ⇧ Z'], ['Delete selection', 'Delete']]

function IconButton({ label, children, onClick, active, disabled, className = '' }: {
  label: string; children: ReactNode; onClick: () => void; active?: boolean; disabled?: boolean; className?: string
}) {
  return <button type="button" aria-label={label} title={label} aria-pressed={active} onClick={onClick} disabled={disabled}
    className={'sf-icon-button ' + (active ? 'is-active ' : '') + className}>{children}</button>
}

function updateSelection(ids: string[], changes: { id: string; selected: boolean }[]) {
  const next = new Set(ids)
  for (const change of changes) { if (change.selected) next.add(change.id); else next.delete(change.id) }
  return [...next]
}

function StudioEditor({ architecture, onChange, onUndo, onRedo, canUndo, canRedo }: StudioProps) {
  const { t } = useI18n();
  const { fitView, zoomIn, zoomOut, screenToFlowPosition, setCenter, getZoom } = useReactFlow<FlowNode, FlowEdge>()
  const [selection, setSelection] = useState<Selected>(emptySelection)
  const [inspecting, setInspecting] = useState<string | null>(null)
  const [panelOpen, setPanelOpen] = useState(() => window.matchMedia('(min-width: 900px)').matches)
  const [portrait, setPortrait] = useState(() => window.innerWidth <= 500)
  const [tool, setTool] = useState<Tool>('select')
  const [connectFrom, setConnectFrom] = useState<string | null>(null)
  const [zoom, setZoom] = useState(100)
  const [showMap, setShowMap] = useState(() => window.innerWidth > 600)
  const [expanded, setExpanded] = useState(false)
  const [help, setHelp] = useState(false)
  const [menu, setMenu] = useState<ContextMenu | null>(null)
  const [notice, setNotice] = useState('')
  const section = useRef<HTMLElement>(null)
  const canvas = useRef<HTMLDivElement>(null)
  const clip = useRef<GraphClip | null>(null)
  const latest = useRef(architecture)
  latest.current = architecture
  const commit = useCallback((next: Architecture, mode: 'preview' | 'commit' = 'commit') => {
    latest.current = next
    onChange(next, mode)
  }, [onChange])
  const selectedNode = architecture.nodes.find(n => n.id === inspecting)
  const selectedEdge = architecture.edges.find(e => e.id === inspecting)
  const retainedNodes = useMemo(() => new Set(selection.nodes), [selection.nodes])
  const retainedEdges = useMemo(() => new Set(selection.edges), [selection.edges])
  const nodes: FlowNode[] = useMemo(() => architecture.nodes.map(item => ({
    id: item.id, type: 'component', data: { item, portrait }, position: canvasPosition(item.position, portrait), width: NODE_WIDTH, height: NODE_HEIGHT,
    sourcePosition: portrait ? Position.Bottom : Position.Right, targetPosition: portrait ? Position.Top : Position.Left,
    selected: retainedNodes.has(item.id) || connectFrom === item.id, ariaLabel: item.label + ', ' + NODE_CATALOG[item.type].name,
  })), [architecture.nodes, retainedNodes, connectFrom, portrait])
  const edges: FlowEdge[] = useMemo(() => {
    const byId = new globalThis.Map(architecture.nodes.map(n => [n.id, n]))
    return architecture.edges.map(item => {
      const target = byId.get(item.target)
      const source = byId.get(item.source)
      const color = target ? NODE_CATALOG[target.type].color : '#9a8be8'
      const crossLane = source && target && Math.abs(source.position.x - target.position.x) < 35 && target.position.y - source.position.y > NODE_HEIGHT
      return { id: item.id, source: item.source, target: item.target, type: 'connection', data: { item, color },
        sourceHandle: crossLane ? 'cross-out' : 'output', targetHandle: crossLane ? 'cross-in' : 'input',
        selected: retainedEdges.has(item.id), markerEnd: { type: MarkerType.ArrowClosed, color, width: 12, height: 12 },
        ariaLabel: 'Connection ' + item.source + ' to ' + item.target }
    })
  }, [architecture.edges, architecture.nodes, retainedEdges])
  const options = portrait ? portraitFitOptions : fitOptions
  const fit = useCallback(() => { void fitView({ ...options, duration: 260 }) }, [fitView, options])

  useEffect(() => {
    if (!canvas.current) return
    let timeout: ReturnType<typeof setTimeout>
    const observer = new ResizeObserver(([entry]) => {
      setPortrait(entry.contentRect.width < 500 && entry.contentRect.height > entry.contentRect.width)
      clearTimeout(timeout); timeout = setTimeout(fit, 75)
    })
    observer.observe(canvas.current)
    return () => { clearTimeout(timeout); observer.disconnect() }
  }, [fit])
  useEffect(() => {
    const id = setTimeout(fit, 100)
    return () => clearTimeout(id)
  }, [architecture.name, fit])
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 2800)
    return () => clearTimeout(timer)
  }, [notice])
  useEffect(() => {
    if (!menu) return
    const close = () => setMenu(null)
    window.addEventListener('pointerdown', close)
    window.addEventListener('blur', close)
    return () => { window.removeEventListener('pointerdown', close); window.removeEventListener('blur', close) }
  }, [menu])

  function pickTool(value: Tool) { setTool(value); setConnectFrom(null); setMenu(null) }
  function inspect(id: string) { setInspecting(id); setPanelOpen(true) }
  function centerPosition() {
    const rect = canvas.current!.getBoundingClientRect()
    return screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 })
  }
  function addNode(type: NodeType, position?: XYPosition) {
    const graph = latest.current
    if (graph.nodes.length >= 150) { setNotice(t("This architecture has reached its limit of 150 components.")); return }
    const midpoint = position ?? centerPosition()
    const logical = architecturePosition({x: midpoint.x - NODE_WIDTH / 2, y: midpoint.y - NODE_HEIGHT / 2}, portrait)
    let point = { x: Math.round(logical.x / 12) * 12, y: Math.round(logical.y / 12) * 12 }
    while (!position && graph.nodes.some(n => Math.abs(n.position.x - point.x) < NODE_WIDTH && Math.abs(n.position.y - point.y) < NODE_HEIGHT)) {
      point = { x: point.x + 24, y: point.y + 84 }
    }
    const name = t(NODE_CATALOG[type].name)
    let label = name
    let count = 2
    while (graph.nodes.some(n => n.label === label)) label = name + ' ' + count++
    const node: ArchNode = { id: crypto.randomUUID(), type, label, position: point, config: { ...DEFAULT_NODE_CONFIG } }
    commit({ ...graph, nodes: [...graph.nodes, node] })
    setSelection({ nodes: [node.id], edges: [] }); inspect(node.id); setMenu(null)
    const placed = canvasPosition(point, portrait)
    if (!position) void setCenter(placed.x + NODE_WIDTH / 2, placed.y + NODE_HEIGHT / 2, { zoom: Math.max(getZoom(), .75), duration: 220 })
  }
  function onNodesChange(changes: NodeChange<FlowNode>[]) {
    const selected = changes.filter(c => c.type === 'select')
    if (selected.length) setSelection(s => ({ ...s, nodes: updateSelection(s.nodes, selected) }))
    const positions = changes.filter(c => c.type === 'position' && c.position)
    if (!positions.length) return
    const graph = latest.current
    const moved = new globalThis.Map<string, XYPosition>()
    let dragging = false
    for (const c of positions) if (c.type === 'position' && c.position) { moved.set(c.id, architecturePosition(c.position, portrait)); dragging ||= !!c.dragging }
    commit({ ...graph, nodes: graph.nodes.map(n => moved.has(n.id) ? { ...n, position: moved.get(n.id)! } : n) }, dragging ? 'preview' : 'commit')
  }
  function onEdgesChange(changes: EdgeChange<FlowEdge>[]) {
    const selected = changes.filter(c => c.type === 'select')
    if (selected.length) setSelection(s => ({ ...s, edges: updateSelection(s.edges, selected) }))
  }
  function connect({ source, target }: Pick<Connection, 'source' | 'target'>) {
    const graph = latest.current
    if (!source || !target) return
    if (graph.edges.length >= 600) { setNotice(t("This architecture has reached its limit of 600 connections.")); return }
    if (graph.edges.some(e => e.source === source && e.target === target)) { setNotice(t("These components already have a connection.")); return }
    const edge: ArchEdge = { id: crypto.randomUUID(), source, target, config: { ...DEFAULT_EDGE_CONFIG, mode: source === target ? 'feedback' : DEFAULT_EDGE_CONFIG.mode } }
    commit({ ...graph, edges: [...graph.edges, edge] })
    setSelection({ nodes: [], edges: [edge.id] }); inspect(edge.id)
  }
  function remove(selected: Selected = selection) {
    const graph = latest.current
    if (!selected.nodes.length && !selected.edges.length) return
    const nodes = graph.nodes.filter(n => !selected.nodes.includes(n.id))
    const edges = graph.edges.filter(e => !selected.edges.includes(e.id) && !selected.nodes.includes(e.source) && !selected.nodes.includes(e.target))
    if (nodes.length === graph.nodes.length && edges.length === graph.edges.length) return
    commit({ ...graph, nodes, edges }); setSelection(emptySelection); setInspecting(null); setMenu(null)
  }
  function copy(selected: Selected = selection) {
    const graph = latest.current
    const nodes = graph.nodes.filter(n => selected.nodes.includes(n.id))
    if (!nodes.length) return null
    const data = { nodes, edges: graph.edges.filter(e => selected.nodes.includes(e.source) && selected.nodes.includes(e.target)) }
    clip.current = data
    setMenu(null)
    return data
  }
  function paste(data = clip.current, point?: XYPosition) {
    if (!data?.nodes.length) return
    const graph = latest.current
    if (graph.nodes.length + data.nodes.length > 150 || graph.edges.length + data.edges.length > 600) {
      setNotice(t("This selection exceeds the architecture limit.")); return
    }
    const ids = new globalThis.Map(data.nodes.map(n => [n.id, crypto.randomUUID()]))
    const dx = point ? point.x - Math.min(...data.nodes.map(n => n.position.x)) : 30
    const dy = point ? point.y - Math.min(...data.nodes.map(n => n.position.y)) : 36
    const nodes = data.nodes.map(n => ({ ...n, id: ids.get(n.id)!, label: n.label.slice(0, 85) + ' copy', config: { ...n.config }, position: { x: n.position.x + dx, y: n.position.y + dy } }))
    const edges = data.edges.map(e => ({ ...e, id: crypto.randomUUID(), source: ids.get(e.source)!, target: ids.get(e.target)!, config: { ...e.config } }))
    commit({ ...graph, nodes: [...graph.nodes, ...nodes], edges: [...graph.edges, ...edges] })
    setSelection({ nodes: nodes.map(n => n.id), edges: [] }); setInspecting(nodes.length === 1 ? nodes[0].id : null); setMenu(null)
  }
  function autoLayout() { commit(layout(latest.current)); requestAnimationFrame(fit); setMenu(null) }
  function contextMenu(event: MouseEvent | ReactMouseEvent, id?: string, isEdge = false) {
    event.preventDefault()
    const bounds = canvas.current!.getBoundingClientRect()
    let selected = emptySelection
    if (id) {
      selected = (isEdge ? selection.edges : selection.nodes).includes(id) ? selection : { nodes: isEdge ? [] : [id], edges: isEdge ? [id] : [] }
      setSelection(selected)
    }
    setMenu({ x: Math.max(6, Math.min(event.clientX - bounds.left, bounds.width - 185)), y: Math.max(6, Math.min(event.clientY - bounds.top, bounds.height - 190)),
      position: architecturePosition(screenToFlowPosition({ x: event.clientX, y: event.clientY }), portrait), selection: selected })
  }
  useEffect(() => {
    const keydown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable || target.closest('[role=dialog], dialog')) return
      if (target !== document.body && !section.current?.contains(target)) return
      if (e.key === 'Escape') { setMenu(null); setHelp(false); setExpanded(false); pickTool('select'); return }
      const mod = e.ctrlKey || e.metaKey
      const key = e.key.toLowerCase()
      if (key === 'enter' && target.classList.contains('react-flow__node') && target.dataset.id) {
        const id = target.dataset.id
        if (tool === 'connect' && connectFrom) { connect({source: connectFrom, target: id}); pickTool('select') }
        else if (tool === 'connect') setConnectFrom(id)
        else inspect(id)
        return
      }
      if (key === 'enter' && target.classList.contains('react-flow__edge') && target.dataset.id) {
        inspect(target.dataset.id); return
      }
      if (mod) {
        if (key === 'z') { e.preventDefault(); if (e.shiftKey) onRedo(); else onUndo() }
        else if (key === 'y') { e.preventDefault(); onRedo() }
        else if (key === 'c' && selection.nodes.length) { e.preventDefault(); copy(); setNotice(t("Selection copied")) }
        else if (key === 'v' && clip.current) { e.preventDefault(); paste() }
        else if (key === 'd' && selection.nodes.length) { e.preventDefault(); paste(copy()) }
        else if (key === 'a') { e.preventDefault(); setSelection({ nodes: architecture.nodes.map(n => n.id), edges: [] }) }
        return
      }
      if (key === 'delete' || key === 'backspace') { e.preventDefault(); remove() }
      if (key === 'v') pickTool('select')
      if (key === 'h') pickTool('pan')
      if (key === 'c') pickTool('connect')
      if (key === 'f') fit()
      if (key === '?') setHelp(h => !h)
    }
    window.addEventListener('keydown', keydown)
    return () => window.removeEventListener('keydown', keydown)
  })

  return <section ref={section} className={'sf-studio' + (expanded ? ' sf-expanded' : '')} aria-label={t("Architecture Studio")}>
    <header className="sf-header">
      <div className="sf-heading"><span className="sf-heading-icon"><Share2 size={16}/></span><h2>{t("Architecture canvas")}</h2></div>
      <div className="sf-header-tools">
        <button className="sf-layout-button" onClick={autoLayout} disabled={!nodes.length} title={t("Auto layout")}><LayoutDashboard size={14}/><span>{t("Auto layout")}</span></button>
        <span className="sf-divider"/>
        <IconButton label={t("Undo (Ctrl/⌘ Z)")} onClick={onUndo} disabled={!canUndo}><Undo2 size={15}/></IconButton>
        <IconButton label={t("Redo (Ctrl/⌘ Shift Z)")} onClick={onRedo} disabled={!canRedo}><Redo2 size={15}/></IconButton>
        <span className="sf-divider"/>
        <IconButton label={panelOpen ? t("Hide side panel") : t("Show component library")} active={panelOpen} onClick={() => { setPanelOpen(o => !o); if (!panelOpen) setInspecting(null) }}>{panelOpen ? <PanelRightClose size={15}/> : <PanelRightOpen size={15}/>}</IconButton>
        <IconButton label={expanded ? t("Exit fullscreen") : t("Fullscreen canvas")} onClick={() => { setExpanded(s => !s); section.current?.focus() }}>{expanded ? <Minimize size={15}/> : <Maximize size={15}/>}</IconButton>
      </div>
    </header>
    <div className={'sf-body' + (panelOpen ? ' sf-has-panel' : '')}>
      <div ref={canvas} className={'sf-canvas sf-tool-' + tool} tabIndex={0} aria-label={t("Topology editor")}
        onDragOver={e => { if (e.dataTransfer.types.includes(dragMime)) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' } }}
        onDrop={e => { const type = e.dataTransfer.getData(dragMime) as NodeType; if (Object.hasOwn(NODE_CATALOG, type)) { e.preventDefault(); addNode(type, screenToFlowPosition({ x: e.clientX, y: e.clientY })) } }}>
        <ReactFlow<FlowNode, FlowEdge> nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
          fitView fitViewOptions={options} minZoom={0.12} maxZoom={2.5} onMoveEnd={(_, viewport) => setZoom(Math.round(viewport.zoom * 100))}
          onInit={i => setZoom(Math.round(i.getZoom() * 100))} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange}
          onConnect={connect} onNodeClick={(e, node) => {
            if (tool === 'connect') { if (connectFrom) { connect({ source: connectFrom, target: node.id }); setConnectFrom(null); setTool('select') } else setConnectFrom(node.id); return }
            if (!e.shiftKey && !e.metaKey && !e.ctrlKey && tool !== 'pan') inspect(node.id)
          }} onEdgeClick={(_, edge) => inspect(edge.id)}
          onPaneClick={() => { setMenu(null); setInspecting(null); setConnectFrom(null); setHelp(false) }}
          onNodeContextMenu={(e, n) => contextMenu(e, n.id)} onEdgeContextMenu={(e, edge) => contextMenu(e, edge.id, true)} onPaneContextMenu={e => contextMenu(e)}
          deleteKeyCode={null} multiSelectionKeyCode={['Shift','Control','Meta']} selectionKeyCode="Shift" selectionMode={SelectionMode.Partial}
          panOnDrag={tool === 'pan' ? true : [1,2]} selectionOnDrag={tool === 'select'} nodesDraggable={tool === 'select'} nodesConnectable={tool !== 'pan'}
          panActivationKeyCode="Space" zoomOnDoubleClick={false} proOptions={{ hideAttribution: true }} colorMode="dark">
          <Background variant={BackgroundVariant.Dots} gap={18} size={1.15} color="var(--sf-grid, #33415a)" />
          {showMap && nodes.length > 0 && <MiniMap position="bottom-right" pannable zoomable nodeColor={n => NODE_CATALOG[(n as FlowNode).data.item.type].color} nodeBorderRadius={3} maskColor="rgba(9,15,27,.62)" ariaLabel={t("Architecture minimap")} />}
        </ReactFlow>
        <div className="sf-tools-float sf-toolbox" aria-label={t("Canvas tools")}>
          <IconButton label={t("Select (V)")} active={tool === 'select'} onClick={() => pickTool('select')}><MousePointer2 size={16}/></IconButton>
          <IconButton label={t("Pan (H)")} active={tool === 'pan'} onClick={() => pickTool('pan')}><Hand size={16}/></IconButton>
          <IconButton label={t("Connect components (C)")} active={tool === 'connect'} onClick={() => pickTool('connect')}><Link2 size={16}/></IconButton>
          <span className="sf-divider"/><IconButton label={t("Add component")} onClick={() => { setPanelOpen(true); setInspecting(null) }}><Plus size={17}/></IconButton>
        </div>
        {(notice || tool === 'connect') && <div className="sf-notice" role="status">{notice || (connectFrom ? t("Choose a destination component") : t("Choose a source component"))}</div>}
        {!nodes.length && <div className="sf-empty-canvas"><span><Boxes size={28}/></span><h3>{t("Add your first component")}</h3><p>{t("Drag a component onto the canvas to begin.")}</p><button onClick={() => { setPanelOpen(true); setInspecting(null) }}>{t("Open component library")}{' '}<ArrowUpRight size={14}/></button></div>}
        <div className="sf-tools-float sf-zoom" aria-label={t("Zoom controls")}>
          <IconButton label={t("Zoom out")} onClick={() => { void zoomOut({ duration: 170 }) }}><Minus size={15}/></IconButton><button className="sf-zoom-value" onClick={fit} title={t("Fit canvas")}>{zoom}%</button>
          <IconButton label={t("Zoom in")} onClick={() => { void zoomIn({ duration: 170 }) }}><Plus size={15}/></IconButton><span className="sf-divider"/>
          <IconButton label={t("Fit canvas (F)")} onClick={fit}><Focus size={15}/></IconButton>
          <IconButton label={t("Toggle minimap")} active={showMap} onClick={() => setShowMap(v => !v)}><Map size={14}/></IconButton>
        </div>
        {help && <div className="sf-shortcuts"><div><h3>{t("Keyboard shortcuts")}</h3><IconButton label={t("Close keyboard shortcuts")} onClick={() => setHelp(false)}><X size={14}/></IconButton></div>
          {shortcutRows.map(([label,key]) => <p key={label}><span>{t(label)}</span><kbd>{key}</kbd></p>)}</div>}
        {menu && <div className="sf-context" role="menu" aria-label={t("Canvas context menu")} style={{ left: menu.x, top: menu.y }} onPointerDown={e => e.stopPropagation()}>
          {menu.selection.nodes.length || menu.selection.edges.length ? <>
            <button role="menuitem" onClick={() => { inspect(menu.selection.nodes[0] ?? menu.selection.edges[0]); setMenu(null) }}><Layers3 size={14}/>{t("Inspect")}</button>
            {menu.selection.nodes.length > 0 && <><button role="menuitem" onClick={() => copy(menu.selection)}><Copy size={14}/>{t("Copy selection")}</button><button role="menuitem" onClick={() => paste(copy(menu.selection))}><Boxes size={14}/>{t("Duplicate")}</button></>}
            <button className="sf-destructive" role="menuitem" onClick={() => remove(menu.selection)}><Trash2 size={14}/>{t("Delete selection")}</button>
          </> : <><button role="menuitem" onClick={() => { setPanelOpen(true); setInspecting(null); setMenu(null) }}><Plus size={14}/>{t("Add component")}</button>
            <button role="menuitem" disabled={!clip.current} onClick={() => paste(clip.current, menu.position)}><ClipboardPaste size={14}/>{t("Paste here")}</button>
            <button role="menuitem" onClick={autoLayout}><LayoutDashboard size={14}/>{t("Auto layout")}</button><button role="menuitem" onClick={() => { fit(); setMenu(null) }}><Focus size={14}/>{t("Fit canvas")}</button></>}
        </div>}
      </div>
      {panelOpen && (selectedNode || selectedEdge ? <Inspector node={selectedNode} edge={selectedEdge} architecture={architecture}
        onNode={node => commit({ ...architecture, nodes: architecture.nodes.map(n => n.id === node.id ? node : n) })}
        onEdge={edge => commit({ ...architecture, edges: architecture.edges.map(e => e.id === edge.id ? edge : e) })}
        onBack={() => setInspecting(null)} onDuplicate={() => { if (selectedNode) paste(copy({ nodes: [selectedNode.id], edges: [] })) }}
        onDelete={() => remove({ nodes: selectedNode ? [selectedNode.id] : [], edges: selectedEdge ? [selectedEdge.id] : [] })}/>
        : <Library onAdd={addNode} onClose={() => setPanelOpen(false)}/>)}
    </div>
    <footer className="sf-footer"><div aria-label={t("Connection styles")}><span><i className="sf-legend-line"/>{t("Dependency / route")}</span><span className="sf-footer-rule"/><span><i className="sf-legend-line sf-legend-dashed"/>{t("Async / feedback")}</span></div>
      <button onClick={() => setHelp(v => !v)} aria-expanded={help}><Keyboard size={13}/><span>{t("Shortcuts")}</span><ChevronDown size={11}/></button></footer>
  </section>
}

export default function Studio(props: StudioProps) {
  return <ReactFlowProvider><StudioEditor {...props}/></ReactFlowProvider>
}
