import { useI18n } from '../i18n';
import { memo, type CSSProperties } from 'react'
import {
  Activity, ArrowLeftRight, Blocks, Box, Braces, Cable, Cloud, Container, Database,
  Fence, Globe2, HardDrive, Layers3, ListOrdered, Monitor, Network, Radio,
  Server, ShieldCheck, Split, Waypoints, Workflow, Zap, type LucideIcon,
} from 'lucide-react'
import {
  BaseEdge, EdgeLabelRenderer, getBezierPath, Handle, Position,
  type Edge, type EdgeProps, type Node, type NodeProps,
} from '@xyflow/react'
import { NODE_CATALOG, type Architecture, type ArchEdge, type ArchNode, type NodeType } from '../model'

export const NODE_WIDTH = 188
export const NODE_HEIGHT = 80

const icons: Record<NodeType, LucideIcon> = {
  client: Monitor, load_balancer: Split, api_gateway: Waypoints, rest_api: Braces,
  graphql: Workflow, microservice: Blocks, auth: ShieldCheck, postgresql: Database,
  mysql: Database, mongodb: Layers3, redis: Zap, kafka: Radio, rabbitmq: ListOrdered,
  worker: Server, object_storage: HardDrive, cdn: Globe2, firewall: Fence,
  kubernetes_pod: Network, container: Container, external_api: Cloud, monitoring: Activity,
}

export function ComponentIcon({ type, size = 17 }: { type: NodeType; size?: number }) {
  const Icon = icons[type] ?? Box
  return <Icon size={size} strokeWidth={1.7} aria-hidden />
}

export type FlowNode = Node<{ item: ArchNode; portrait: boolean }, 'component'>
export type FlowEdge = Edge<{ item: ArchEdge; color: string }, 'connection'>

export function accent(color: string): CSSProperties {
  return { '--component-color': color } as CSSProperties
}

export const GraphNode = memo(function GraphNode({ data, selected }: NodeProps<FlowNode>) {
  const { t } = useI18n();
  const { item } = data
  const meta = NODE_CATALOG[item.type]
  const input = data.portrait ? Position.Top : Position.Left
  const output = data.portrait ? Position.Bottom : Position.Right
  return (
    <div className={'sf-node' + (selected ? ' is-selected' : '')} style={accent(meta.color)}>
      <Handle id="input" type="target" position={input} className="sf-handle" aria-label={t('Connect to {component}', { component: item.label })} />
      <div className="sf-node-body">
        <span className="sf-node-icon"><ComponentIcon type={item.type} size={21} /></span>
        <div className="sf-node-names"><span className="sf-node-type">{t(meta.category)}</span><strong className={item.label.length > 16 ? 'sf-long-label' : ''} title={item.label}>{item.label}</strong></div>
      </div>
      <div className="sf-node-foot"><span><Layers3 size={10}/>{item.config.replicas}×</span><b>·</b><span>{item.config.latency_ms} ms</span><i title={t("Configured")} /></div>
      <Handle id="output" type="source" position={output} className="sf-handle" aria-label={t('Connect from {component}', { component: item.label })} />
      <Handle id="cross-in" type="target" position={data.portrait ? Position.Left : Position.Top} className="sf-cross-handle" isConnectable={false}/>
      <Handle id="cross-out" type="source" position={data.portrait ? Position.Right : Position.Bottom} className="sf-cross-handle" isConnectable={false}/>
    </div>
  )
})

export const GraphEdge = memo(function GraphEdge(props: EdgeProps<FlowEdge>) {
  const { id, data, selected, markerEnd } = props
  let [path, labelX, labelY] = getBezierPath({ ...props, curvature: 0.4 })
  if (props.source === props.target) {
    const { sourceX: sx, sourceY: sy, targetX: tx, targetY: ty } = props
    if (props.sourcePosition === Position.Right) {
      labelX = (sx + tx) / 2
      labelY = sy - NODE_HEIGHT / 2 - 25
      path = `M${sx},${sy} C${sx+55},${sy} ${sx+55},${labelY} ${sx},${labelY} L${tx},${labelY} C${tx-55},${labelY} ${tx-55},${ty} ${tx},${ty}`
    } else {
      labelX = sx + NODE_WIDTH / 2 + 25
      labelY = (sy + ty) / 2
      path = `M${sx},${sy} C${sx},${sy+45} ${labelX},${sy+45} ${labelX},${sy} L${labelX},${ty} C${labelX},${ty-45} ${tx},${ty-45} ${tx},${ty}`
    }
  }
  const color = selected ? '#c1b5ff' : (data?.color ?? '#827bb4')
  const config = data?.item.config
  if (config?.label && Math.abs(props.sourceY - props.targetY) < 18 &&
      Math.abs(props.sourceX - props.targetX) < config.label.length * 6 + 14 && props.source !== props.target) {
    labelY += NODE_HEIGHT / 2 + 12
  }
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} interactionWidth={21}
        style={{ stroke: color, strokeWidth: selected ? 2.5 : 1.8, strokeDasharray: config?.mode === 'async' || config?.mode === 'feedback' ? '5 4' : undefined }} />
      {config?.label && <EdgeLabelRenderer><span className="sf-edge-label" style={{ left: labelX, top: labelY }}>{config.label}</span></EdgeLabelRenderer>}
    </>
  )
})

export const nodeTypes = { component: GraphNode }
export const edgeTypes = { connection: GraphEdge }

export const modeIcons = { dependency: Cable, route: Waypoints, async: Radio, feedback: ArrowLeftRight }

// Use breadth-first layers for feedback loops and disconnected subgraphs alike.
export function layout(architecture: Architecture): Architecture {
  const { nodes, edges } = architecture
  const successors = new Map(nodes.map(n => [n.id, [] as string[]]))
  const incoming = new Map(nodes.map(n => [n.id, 0]))
  for (const edge of edges) {
    if (edge.config.mode === 'feedback' || !incoming.has(edge.target) || !successors.has(edge.source)) continue
    successors.get(edge.source)!.push(edge.target)
    incoming.set(edge.target, incoming.get(edge.target)! + 1)
  }
  const ranks = new Map<string, number>()
  const queue = nodes.filter(n => !incoming.get(n.id)).map(n => n.id)
  function visit() {
    for (let i = 0; i < queue.length; i++) {
      const id = queue[i]
      const rank = ranks.get(id) ?? 0
      ranks.set(id, rank)
      for (const target of successors.get(id) ?? []) {
        if (ranks.has(target)) continue
        ranks.set(target, rank + 1)
        queue.push(target)
      }
    }
    queue.length = 0
  }
  visit()
  for (const node of nodes) {
    if (ranks.has(node.id)) continue
    queue.push(node.id)
    visit()
  }
  const columns = new Map<number, ArchNode[]>()
  for (const node of nodes) {
    const rank = ranks.get(node.id)!
    if (!columns.has(rank)) columns.set(rank, [])
    columns.get(rank)!.push(node)
  }
  const positions = new Map<string, { x: number; y: number }>()
  for (const [rank, group] of columns) {
    group.sort((a, b) => a.position.y - b.position.y)
    group.forEach((n, i) => positions.set(n.id, { x: rank * 265, y: (i - (group.length - 1) / 2) * 145 }))
  }
  return { ...architecture, nodes: nodes.map(node => ({ ...node, position: positions.get(node.id)! })) }
}
