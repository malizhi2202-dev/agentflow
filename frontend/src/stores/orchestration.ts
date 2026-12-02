import { create } from 'zustand';
import { invalidateCache, safeFetch } from '../utils/requestDedup';
import type { EdgeConfig } from '../lib/orchestration-sync';

export interface OrchestrationInstance {
  id: number; name: string; status: string;
  owner_id?: string; visibility?: 'private' | 'public';
  status_color?: string;
  transition_status?: string; agent_count: number; priority: number;
  created_at: string; updated_at?: string;
}

export interface OrchestrationDetail extends OrchestrationInstance {
  yaml_raw: string; edges_json?: EdgeConfig[]; agent_ids: number[];
  token_soft_limit: number; token_hard_limit: number;
  max_retries: number; retry_backoff: string; on_failure: string;
  snapshot?: { node_count: number; edge_count: number; created_at: string };
  updated_at: string;
}

export interface OrchestrationTemplate {
  id: number; name: string; description: string;
  params: string[]; published: boolean; deploy_count: number; owner_id: string;
}

export interface AgentPoolItem {
  id: number; name: string; runtime: string; model_name: string;
}

interface OrchestrationState {
  orchestrations: OrchestrationInstance[];
  loading: boolean;
  yamlContent: string;
  topologyState: { nodes: any[]; edges: any[] };
  edgeConfigs: Map<string, EdgeConfig>;
  nodePool: AgentPoolItem[];
  canvasDirty: boolean;
  yamlDirty: boolean;
  selectedEdgeId: string | null;
  reconcileStatus: any;
  queue: any[];
  templates: OrchestrationTemplate[];
  traceSpans: any[];
  metricData: any;

  fetchOrchestrations: () => Promise<void>;
  setVisibility: (id: number, visibility: 'private' | 'public') => Promise<{ ok: boolean; error?: string }>;
  fetchDetail: (id: number) => Promise<OrchestrationDetail | null>;
  applyYaml: (yaml: string, edgesConfig?: EdgeConfig[], instanceId?: number | null) => Promise<any>;
  validateYaml: (yaml: string) => Promise<any>;
  fetchQueue: () => Promise<void>;
  fetchTemplates: () => Promise<void>;
  deployTemplate: (id: number, values: Record<string, string>) => Promise<any>;
  fetchTrace: (id: number) => Promise<void>;
  fetchMetrics: (id: number, minutes?: number) => Promise<void>;
  setYamlContent: (yaml: string) => void;
  setTopologyState: (state: { nodes: any[]; edges: any[] }) => void;
  setEdgeConfig: (edgeId: string, config: EdgeConfig) => void;
  removeEdgeConfig: (edgeId: string) => void;
  setNodePool: (agents: AgentPoolItem[]) => void;
  fetchNodePool: () => Promise<void>;
  setSelectedEdge: (edgeId: string | null) => void;
  setCanvasDirty: (dirty: boolean) => void;
  setYamlDirty: (dirty: boolean) => void;
}

export const useOrchestration = create<OrchestrationState>((set, get) => ({
  orchestrations: [], loading: false,
  yamlContent: '',
  topologyState: { nodes: [], edges: [] },
  edgeConfigs: new Map<string, EdgeConfig>(),
  nodePool: [],
  canvasDirty: false,
  yamlDirty: false,
  selectedEdgeId: null,
  reconcileStatus: null,
  queue: [],
  templates: [],
  traceSpans: [],
  metricData: null,

  fetchOrchestrations: async () => {
    set({ loading: true });
    const result = await safeFetch('/api/orchestration');
    set({ orchestrations: (result.ok && result.data ? (Array.isArray(result.data) ? result.data : []) : []), loading: false });
  },

  setVisibility: async (id, visibility) => {
    const result = await safeFetch(`/api/orchestration/${id}/visibility`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ visibility }),
    });
    if (!result.ok) return { ok: false, error: result.error || '场景公开范围更新失败' };
    invalidateCache();
    await get().fetchOrchestrations();
    return { ok: true };
  },

  fetchDetail: async (id: number) => {
    const res = await fetch(`/api/orchestration/${id}`);
    if (!res.ok) return null;
    return await res.json();
  },

  applyYaml: async (yaml: string, edgesConfig?: EdgeConfig[], instanceId?: number | null) => {
    const res = await fetch('/api/orchestration/apply', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ yaml_raw: yaml, edges_config: edgesConfig || [], instance_id: instanceId || undefined }),
    });
    const data = await res.json().catch(() => ({}));
    return res.ok ? data : { ...data, ok: false, detail: data?.detail || `请求失败 (${res.status})` };
  },

  validateYaml: async (yaml: string) => {
    const res = await fetch('/api/orchestration/validate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ yaml_raw: yaml }),
    });
    return await res.json();
  },

  fetchQueue: async () => {
    const res = await fetch('/api/orchestration/queue/list');
    const data = await res.json();
    set({ queue: Array.isArray(data) ? data : [] });
  },

  fetchTemplates: async () => {
    const res = await fetch('/api/orchestration/templates');
    const data = await res.json();
    set({ templates: Array.isArray(data) ? data : [] });
  },

  deployTemplate: async (id: number, values: Record<string, string>) => {
    const res = await fetch(`/api/orchestration/templates/${id}/deploy`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values }),
    });
    return await res.json();
  },

  fetchTrace: async (id: number) => {
    const res = await fetch(`/api/metrics/orchestration/${id}/trace`);
    const data = await res.json();
    set({ traceSpans: Array.isArray(data) ? data : [] });
  },

  fetchMetrics: async (id: number, minutes: number = 60) => {
    const res = await fetch(`/api/metrics/orchestration/${id}?minutes=${minutes}`);
    const data = await res.json();
    set({ metricData: data });
  },

  setYamlContent: (yaml: string) => set({ yamlContent: yaml }),
  setTopologyState: (state: { nodes: any[]; edges: any[] }) => set({ topologyState: state }),
  setEdgeConfig: (edgeId: string, config: EdgeConfig) => {
    const next = new Map(get().edgeConfigs);
    next.set(edgeId, config);
    set({ edgeConfigs: next });
  },
  removeEdgeConfig: (edgeId: string) => {
    const next = new Map(get().edgeConfigs);
    next.delete(edgeId);
    set({ edgeConfigs: next });
  },
  setNodePool: (agents: AgentPoolItem[]) => set({ nodePool: agents }),
  fetchNodePool: async () => {
    const res = await fetch('/api/agents');
    const data = await res.json();
    const agents = Array.isArray(data) ? data : (data.agents || []);
    set({ nodePool: agents.map((a: any) => ({
      id: a.id, name: a.name,
      runtime: a.runtime || 'custom',
      model_name: a.model_name || a.model || '',
    })) });
  },
  setSelectedEdge: (edgeId: string | null) => set({ selectedEdgeId: edgeId }),
  setCanvasDirty: (dirty: boolean) => set({ canvasDirty: dirty }),
  setYamlDirty: (dirty: boolean) => set({ yamlDirty: dirty }),
}));
