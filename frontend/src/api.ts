import type { Analysis, Architecture, DesignBrief, Experiment, Project, ProjectRef, Proposal, RunConfig, RunRecord, SavedRun, SimulationJob, Template, Version } from './model';

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}

let apiWorkspace: string | null = null;

export const setApiWorkspace = (id: string | null) => { apiWorkspace = id; };
export const getApiWorkspace = () => apiWorkspace;

export function apiHeaders(method = 'GET'): Record<string, string> {
  return {
    ...(apiWorkspace ? { 'X-ArchForge-Workspace': apiWorkspace } : {}),
    ...(!['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase()) ? { 'X-ArchForge-Request': '1' } : {}),
  };
}

export async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api' + path, {
    method,
    headers: { ...apiHeaders(method), ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = typeof detail === 'string' ? detail
      : Array.isArray(detail) ? detail.slice(0, 2).map(item => (item.loc ?? []).slice(1).join('.') + ' · ' + item.msg).join(' / ')
      : 'Request failed (' + response.status + ').';
    throw new ApiError(response.status, message);
  }
  return data as T;
}

export const api = {
  projects: () => request<ProjectRef[]>('/projects'),
  project: (id: string) => request<Project>('/projects/' + id),
  create: (architecture: Architecture) => request<Project>('/projects', 'POST', architecture),
  save: (id: string, architecture: Architecture, revision: number) =>
    request<Project>('/projects/' + id, 'PUT', { architecture, expected_revision: revision }),
  templates: () => request<Template[]>('/templates'),
  versions: (id: string) => request<Version[]>('/projects/' + id + '/versions'),
  version: (id: string, revision: number) => request<Version & { architecture: Architecture }>('/projects/' + id + '/versions/' + revision),
  validate: (graph: unknown) => request<Architecture>('/architecture/validate', 'POST', graph),
  analyze: (graph: Architecture) => request<Analysis>('/architecture/analyze', 'POST', graph),
  propose: (brief: DesignBrief) => request<Proposal>('/architect/propose', 'POST', brief),
  provider: () => request<{ configured: boolean; model: string | null; host: string | null }>('/architect/provider'),
  health: () => request<{ status: string; simulation_mode?: 'request' | 'live' }>('/health'),
  pricingCatalog: () => request<PricingCatalog>('/pricing/catalog'),
  price: (architecture: Architecture, hours: number, storage_gib: number, egress_gib: number, profiles: Record<string, 'small' | 'medium'>) =>
    request<PricingComparison>('/pricing/compare', 'POST', { architecture, hours, storage_gib, egress_gib, profiles }),
  optimize: (architecture: Architecture, config: RunConfig) =>
    request<Experiment>('/optimize', 'POST', { architecture, config, max_candidates: 4 }),
  compare: (baseline: Architecture, candidate: Architecture, config: RunConfig) =>
    request<Experiment>('/compare', 'POST', { baseline, candidate, config }),
  simulate: (architecture: Architecture, config: RunConfig, project_id?: string) =>
    request<SimulationJob>('/simulations', 'POST', { architecture, config, project_id }),
  job: (id: string) => request<SimulationJob>('/simulations/' + id),
  control: (id: string, action: 'pause' | 'resume' | 'cancel') => request<SimulationJob>('/simulations/' + id + '/' + action, 'POST'),
  runs: (projectId: string) => request<RunRecord[]>('/projects/' + projectId + '/runs'),
  run: (projectId: string, id: string) => request<SavedRun>('/projects/' + projectId + '/runs/' + id),
};

export const isTerminal = (status: SimulationJob['status']) => ['completed', 'cancelled', 'failed'].includes(status);

export interface PricingSku {
  id: string; name: string; profile: 'small' | 'medium' | 'storage' | 'transfer'; unit: string; rate: number; source: string;
}
export interface PricingCatalog {
  version: string; retrieved_at: string; currency: string; assumptions: string[];
  providers: { id: string; name: string; region: string; skus: PricingSku[] }[];
}
export interface PricingComparison {
  version: string; currency: string; assumptions: string[];
  providers: { id: string; name: string; region: string; compute: number; storage: number; total: number;
    transfer: number; items: { node_id: string; label: string; sku: string; quantity: number;
      metered_hours: number; rate: number; subtotal: number }[] }[];
}
