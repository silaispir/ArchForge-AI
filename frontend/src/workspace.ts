import { create } from 'zustand';
import { ApiError, api } from './api';
import { graphFingerprint, type Architecture, type Project } from './model';

interface Workspace {
  project: Project | null;
  graph: Architecture | null;
  past: Architecture[];
  future: Architecture[];
  pending: boolean;
  saving: boolean;
  saveError: string | null;
  conflict: boolean;
  load: (project: Project) => void;
  change: (graph: Architecture, mode?: 'preview' | 'commit') => void;
  undo: () => void;
  redo: () => void;
  save: () => Promise<boolean>;
}

let committed: Architecture | null = null;
let activeSave: Promise<boolean> | null = null;

export const useWorkspace = create<Workspace>((set, get) => ({
  project: null, graph: null, past: [], future: [], pending: false, saving: false, saveError: null, conflict: false,
  load: project => {
    committed = project.architecture;
    set({ project, graph: project.architecture, past: [], future: [], pending: false, saving: false, saveError: null, conflict: false });
  },
  change: (graph, mode = 'commit') => {
    if (mode === 'preview') {
      set({ graph });
      return;
    }
    const original = committed;
    if (!original || graphFingerprint(original) === graphFingerprint(graph)) {
      set({ graph });
      return;
    }
    committed = graph;
    set(state => ({ graph, past: [...state.past.slice(-59), original], future: [], pending: true,
      saveError: state.conflict ? state.saveError : null }));
  },
  undo: () => {
    const { past, future } = get();
    const graph = past.at(-1);
    if (!graph || !committed) return;
    set({ graph, past: past.slice(0, -1), future: [committed, ...future], pending: true });
    committed = graph;
  },
  redo: () => {
    const { past, future } = get();
    const graph = future[0];
    if (!graph || !committed) return;
    set({ graph, past: [...past, committed], future: future.slice(1), pending: true });
    committed = graph;
  },
  save: () => {
    if (activeSave) return activeSave;
    const { project, conflict } = get();
    const graph = committed;
    if (!project || !graph || conflict) return Promise.resolve(!conflict);
    if (graphFingerprint(graph) === graphFingerprint(project.architecture)) {
      set({ pending: false, saveError: null });
      return Promise.resolve(true);
    }
    set({ saving: true, saveError: null });
    activeSave = api.save(project.id, graph, project.revision).then(saved => {
      if (get().project?.id === project.id) {
        set({ project: saved, pending: committed !== graph, saving: false });
      }
      return true;
    }).catch(error => {
      if (get().project?.id === project.id) {
        set({ saving: false, saveError: (error as Error).message, conflict: error instanceof ApiError && error.status === 409 });
      }
      return false;
    }).finally(() => { activeSave = null; });
    return activeSave;
  },
}));
