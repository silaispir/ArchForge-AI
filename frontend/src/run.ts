import { useEffect, useRef, useState } from 'react';
import { api, getApiWorkspace, isTerminal } from './api';
import type { Architecture, RunConfig, SimulationJob } from './model';

type RunState = {
  job: SimulationJob;
  architecture: Architecture;
  config: RunConfig;
  projectId?: string;
} | null;

export function useSimulation(projectId?: string) {
  const [current, setState] = useState<RunState>(null);
  const state = current?.projectId === projectId ? current : null;
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = useRef<SimulationJob | null>(null);
  const launchLock = useRef(false);
  const scope = useRef(projectId);
  const jobId = state?.job.id;
  const running = Boolean(state && !isTerminal(state.job.status));

  useEffect(() => {
    scope.current = projectId;
    active.current = null;
    setState(null);
    setError(null);
    setStarting(false);
  }, [projectId]);

  function update(job: SimulationJob) {
    if (active.current?.id !== job.id || isTerminal(active.current.status)) return;
    active.current = job;
    setState(current => current?.job.id === job.id ? { ...current, job } : current);
  }

  useEffect(() => {
    if (!jobId || !running) return;
    let disposed = false;
    let polling: number | undefined;
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const workspace = getApiWorkspace();
    const socket = new WebSocket(protocol + '//' + location.host + '/api/simulations/' + jobId + '/ws' +
      (workspace ? '?workspace=' + encodeURIComponent(workspace) : ''));
    const recover = () => {
      if (disposed || polling !== undefined || !active.current || isTerminal(active.current.status)) return;
      const tick = async () => {
        try { update(await api.job(jobId)); }
        catch (failure) { if (!disposed) setError((failure as Error).message); }
      };
      void tick();
      polling = window.setInterval(tick, 1100);
    };
    socket.onmessage = event => {
      if (!disposed) {
        update(JSON.parse(event.data) as SimulationJob);
        setError(null);
      }
    };
    socket.onerror = recover;
    socket.onclose = recover;
    return () => { disposed = true; window.clearInterval(polling); socket.close(); };
  }, [jobId, running]);

  async function start(architecture: Architecture, config: RunConfig) {
    if (launchLock.current || (active.current && !isTerminal(active.current.status))) return;
    launchLock.current = true;
    setError(null);
    setStarting(true);
    try {
      const job = await api.simulate(architecture, config, projectId);
      if (scope.current !== projectId) return;
      active.current = job;
      setState({ job, architecture, config, projectId });
    } catch (failure) {
      if (scope.current === projectId) setError((failure as Error).message);
    } finally {
      launchLock.current = false;
      if (scope.current === projectId) setStarting(false);
    }
  }

  async function restore(id: string) {
    if (!projectId || launchLock.current || (active.current && !isTerminal(active.current.status))) return;
    try {
      const job = await api.run(projectId, id);
      if (scope.current !== projectId || launchLock.current || (active.current && !isTerminal(active.current.status))) return;
      active.current = job;
      setState({ job, architecture: job.architecture, config: job.config, projectId });
      setError(null);
    } catch (failure) {
      if (scope.current === projectId) setError((failure as Error).message);
    }
  }

  async function control(action: 'pause' | 'resume' | 'cancel') {
    if (!jobId) return;
    try { update(await api.control(jobId, action)); }
    catch (failure) {
      const current = await api.job(jobId).catch(() => null);
      if (current) update(current);
      if (!current || !isTerminal(current.status)) setError((failure as Error).message);
    }
  }

  return { state, starting, running, error, start, control, restore };
}

export type SimulationController = ReturnType<typeof useSimulation>;
