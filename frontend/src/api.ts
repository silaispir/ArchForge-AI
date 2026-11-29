import type { Analysis, Architecture, DesignBrief, Experiment, Project, ProjectRef, Proposal, RunConfig, RunRecord, SavedRun, SimulationJob, Template, Version } from './model';

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api' + path, {
    method,
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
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
