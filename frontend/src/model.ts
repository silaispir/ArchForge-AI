export type NodeType =
  | 'client' | 'load_balancer' | 'api_gateway' | 'rest_api' | 'graphql' | 'microservice' | 'auth'
  | 'postgresql' | 'mysql' | 'mongodb' | 'redis' | 'kafka' | 'rabbitmq' | 'worker' | 'object_storage'
  | 'cdn' | 'firewall' | 'kubernetes_pod' | 'container' | 'external_api' | 'monitoring';

export interface NodeConfig {
  cpu_cores: number;
  memory_mb: number;
  capacity_rps: number;
  latency_ms: number;
  replicas: number;
  failure_probability: number;
  availability: number;
  queue_capacity: number;
  timeout_ms: number;
  retries: number;
  cost_per_hour: number;
  latency_cv: number;
  request_memory_mb: number;
  connection_pool: number;
  cache_hit_rate: number;
  balancing: 'round_robin' | 'weighted_round_robin' | 'least_connections' | 'random' | 'consistent_hashing';
  autoscale_max_replicas: number;
  breaker_threshold: number;
  breaker_recovery_ms: number;
  authenticated: boolean;
  public: boolean;
  rate_limit_rps: number;
  region: string;
}

export interface EdgeConfig {
  latency_ms: number;
  weight: number;
  mode: 'dependency' | 'route' | 'async' | 'feedback';
  tls: boolean;
  label: string;
}

export interface ArchNode {
  id: string;
  type: NodeType;
  label: string;
  position: { x: number; y: number };
  config: NodeConfig;
}

export interface ArchEdge {
  id: string;
  source: string;
  target: string;
  config: EdgeConfig;
}

export interface Architecture {
  schema_version: 1;
  name: string;
  nodes: ArchNode[];
  edges: ArchEdge[];
}

export const DEFAULT_NODE_CONFIG: NodeConfig = {
  cpu_cores: 2, memory_mb: 1024, capacity_rps: 500, latency_ms: 8, replicas: 1, failure_probability: 0,
  availability: 1, queue_capacity: 128, timeout_ms: 700, retries: 0, cost_per_hour: 0.08, latency_cv: 0.2,
  request_memory_mb: 8, connection_pool: 16, cache_hit_rate: 0, balancing: 'round_robin', autoscale_max_replicas: 1,
  breaker_threshold: 0, breaker_recovery_ms: 500, authenticated: false, public: false, rate_limit_rps: 0, region: 'local',
};

export const DEFAULT_EDGE_CONFIG: EdgeConfig = { latency_ms: 2, weight: 1, mode: 'dependency', tls: true, label: '' };

export const NODE_CATALOG: Record<NodeType, { name: string; description: string; category: string; color: string }> = {
  client: { name: 'Client', description: 'Traffic entry point', category: 'Networking', color: '#68A7FA' },
  load_balancer: { name: 'Load Balancer', description: 'Distribute incoming traffic', category: 'Networking', color: '#68A7FA' },
  api_gateway: { name: 'API Gateway', description: 'Central request routing', category: 'Networking', color: '#8B7CF6' },
  cdn: { name: 'CDN', description: 'Edge content delivery', category: 'Networking', color: '#68A7FA' },
  firewall: { name: 'Firewall', description: 'Network boundary', category: 'Networking', color: '#68A7FA' },
  rest_api: { name: 'REST API', description: 'HTTP application interface', category: 'Services', color: '#A89AFF' },
  graphql: { name: 'GraphQL', description: 'Schema-driven API', category: 'Services', color: '#A89AFF' },
  microservice: { name: 'Microservice', description: 'Independent application service', category: 'Services', color: '#A89AFF' },
  auth: { name: 'Auth Service', description: 'Identity and access', category: 'Services', color: '#A89AFF' },
  worker: { name: 'Worker', description: 'Background job processing', category: 'Services', color: '#A89AFF' },
  external_api: { name: 'External API', description: 'Third-party dependency', category: 'Services', color: '#A89AFF' },
  postgresql: { name: 'PostgreSQL', description: 'Relational database', category: 'Data stores', color: '#5ED6C1' },
  mysql: { name: 'MySQL', description: 'Relational database', category: 'Data stores', color: '#5ED6C1' },
  mongodb: { name: 'MongoDB', description: 'Document database', category: 'Data stores', color: '#5ED6C1' },
  redis: { name: 'Redis', description: 'In-memory cache', category: 'Data stores', color: '#5ED6C1' },
  object_storage: { name: 'Object Storage', description: 'Unstructured data storage', category: 'Data stores', color: '#5ED6C1' },
  kafka: { name: 'Kafka', description: 'Event streaming', category: 'Messaging', color: '#F1B675' },
  rabbitmq: { name: 'RabbitMQ', description: 'Message broker', category: 'Messaging', color: '#F1B675' },
  kubernetes_pod: { name: 'Kubernetes Pod', description: 'Orchestrated runtime', category: 'Infrastructure', color: '#76A6F0' },
  container: { name: 'Container', description: 'Packaged runtime', category: 'Infrastructure', color: '#76A6F0' },
  monitoring: { name: 'Monitoring', description: 'Telemetry and alerting', category: 'Infrastructure', color: '#76A6F0' },
};

export interface ProjectRef { id: string; name: string; revision: number; updated_at: string }
export interface Project extends ProjectRef { architecture: Architecture }
export interface Version { revision: number; created_at: string }
export interface Template {
  id: string;
  name: string;
  description: string;
  architecture: Architecture;
  workload: Pick<RunConfig, 'duration_s' | 'arrival_rps' | 'arrival_pattern' | 'seed'>;
}

export const graphFingerprint = (architecture: Architecture) => JSON.stringify(architecture);

export type FailureKind = 'outage' | 'latency_spike' | 'packet_loss' | 'capacity_loss';
export interface FailureWindow { node_id: string; start_s: number; duration_s: number; kind: FailureKind; severity: number }
export interface RunConfig {
  duration_s: number;
  arrival_rps: number;
  arrival_pattern: 'poisson' | 'burst' | 'custom';
  seed: number;
  sample_interval_s: number;
  burst_multiplier: number;
  burst_period_s: number;
  custom_rates: { time_s: number; rps: number }[];
  failures: FailureWindow[];
}

export const DEFAULT_RUN_CONFIG: RunConfig = {
  duration_s: 20, arrival_rps: 175, arrival_pattern: 'poisson', seed: 42, sample_interval_s: 1,
  burst_multiplier: 3, burst_period_s: 5, custom_rates: [], failures: [],
};

export interface Summary {
  requests: number; completed: number; succeeded: number; failed: number; in_flight: number;
  dropped: number; retries: number; timeouts: number; avg_latency_ms: number | null; p50_latency_ms: number | null;
  p95_latency_ms: number | null; p99_latency_ms: number | null; throughput_rps: number;
  error_rate: number; availability: number; saturation: number; availability_ci95?: [number, number];
}
export interface RunSample {
  time_s: number; arrivals: number; throughput_rps: number; error_rate: number;
  p95_latency_ms: number | null; mean_queue_length: number; utilization: number; in_flight: number;
}
export interface NodeResult {
  id: string; visits: number; completed: number; failed: number; dropped: number; utilization: number;
  mean_queue_length: number; max_queue_length: number; avg_wait_ms: number;
  cache_hits: number; cache_misses: number; saturation: number;
}
export interface RunResult { summary: Summary; samples: RunSample[]; nodes: NodeResult[] }
export interface SimulationJob {
  id: string;
  status: 'queued' | 'running' | 'paused' | 'completed' | 'cancelled' | 'failed';
  progress: number;
  elapsed_s: number;
  result?: RunResult | null;
  error?: string | null;
}
export interface RunRecord {
  id: string; project_id: string; created_at: string; architecture_name: string; config: RunConfig; summary: Summary;
}
export interface SavedRun extends SimulationJob {
  architecture: Architecture; config: RunConfig; created_at: string; project_id: string;
}

export interface Finding { code: string; severity: 'critical' | 'warning' | 'info'; nodes: string[]; detail: string }
export interface Analysis {
  entries: string[];
  topological_order: string[];
  cycles: string[][];
  unreachable: string[];
  critical_path: string[];
  critical_path_latency_ms: number | null;
  dependency_impact: { node_id: string; downstream: number; unreachable_if_removed: number }[];
  findings: Finding[];
  security: Finding[];
  estimated_hourly_cost: number;
  configured_capacity_rps: Record<string, number>;
}

export interface DesignBrief {
  name: string; requirements: string; expected_rps: number; read_share: number; availability_target: number;
  monthly_budget: number; consistency: 'standard' | 'strong' | 'eventual'; protected_ingress: boolean;
  use_provider?: boolean;
  language?: 'en' | 'tr';
}
export interface Proposal {
  method: 'rules-based' | 'llm'; template: string; matched_terms: string[]; architecture: Architecture;
  fallback_reason?: string | null; model?: string | null; retrieved_patterns?: string[];
  workload: Template['workload']; decisions: string[]; alternative: string; assumptions: string[]; risks: string[];
}

export interface AlternativeMetrics {
  hourly_cost: number; p95_latency_ms: number | null; availability: number | null;
  throughput_rps: number; requests: number; completed: number;
}
export interface Alternative {
  id: string; label: string; architecture: Architecture;
  changes: { node_id: string; field: string; before: number | string; after: number | string }[];
  evidence: string[]; metrics: AlternativeMetrics; delta: {
    hourly_cost: number | null; p95_latency_ms: number | null; availability: number | null; throughput_rps: number | null;
  }; pareto: boolean;
}
export interface Experiment { seed: number; baseline: Alternative; candidates: Alternative[]; assumptions: string[] }
