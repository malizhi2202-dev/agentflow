/**
 * 运行时状态（v21 T-05 观测 + v22 §6.28 发现注册表）
 *
 * 观测：`/api/runtime/summary|stats|sessions`（重试是唯一的写操作）。
 * 发现：`/api/runtimes`（daemon 上报的注册表），owner 可重命名或修改可见性。
 * 两块口径不混：观测看会话，发现看「机器 × CLI × 协议族」。
 */
import { create } from 'zustand';
import { safeFetch, dedupedFetch, invalidateCache } from '../utils/requestDedup';

export interface RuntimeSummary {
  [key: string]: any;
}

export interface RuntimeSession {
  session_id: string;
  runtime?: string;
  agent_id?: number;
  status?: string;
  started_at?: string;
  finished_at?: string;
  error?: string | null;
  [key: string]: any;
}

export interface RuntimeRegistryRow {
  availability?: string;
  availability_source?: string;
  process_state?: string;
  availability_checked_at?: string;
  id: number;
  machine_id: string;
  machine_name: string;
  custom_name?: string;
  cli: string;
  protocol_family: string;
  profile_id?: string | null;
  binary_path: string;
  source_file: string;
  version: string;
  models: string[];
  models_error: string;
  capabilities: string[];
  status: 'online' | 'offline';
  last_seen: string;
  visibility: 'private' | 'public';
  bound_agents: number;
  mine: boolean;
  source?: 'daemon_registry' | 'local_provider';
  display_name?: string;
  executor_id?: string | null;
  executor_active?: boolean;
  task_execution_ready?: boolean;
  chat_execution_ready?: boolean;
  host_kind?: 'server_shared' | 'local_cli';
  shared_scope?: 'private' | 'workspace' | 'public';
  accepting?: boolean;
}

export interface RuntimeExecutor {
  id: string;
  owner_id: string;
  machine_id: string;
  name: string;
  last_seen: string | null;
  revoked: boolean;
  created_at: string | null;
}

type WriteResult = { ok: boolean; data?: any; error?: string };

interface RuntimesState {
  summary: RuntimeSummary | null;
  stats: RuntimeSummary | null;
  sessions: RuntimeSession[];
  error: string | null;
  loading: boolean;
  /** v22 §6.28：daemon 上报的注册表 */
  registry: RuntimeRegistryRow[];
  executors: RuntimeExecutor[];
  executorsError: string | null;
  executorsLoading: boolean;
  agentOptions: RuntimeRegistryRow[];
  agentOptionsLoaded: boolean;
  registryError: string | null;
  registryLoading: boolean;
  fetchAll: () => Promise<void>;
  fetchRegistry: () => Promise<void>;
  fetchExecutors: () => Promise<void>;
  createExecutor: (name: string) => Promise<WriteResult>;
  rotateExecutor: (id: string) => Promise<WriteResult>;
  revokeExecutor: (id: string) => Promise<WriteResult>;
  fetchAgentOptions: () => Promise<void>;
  setVisibility: (id: number, isPublic: boolean) => Promise<WriteResult>;
  setAccepting: (id: number, accepting: boolean) => Promise<WriteResult>;
  renameRuntime: (id: number, customName: string, applyToMachine: boolean) => Promise<WriteResult>;
  retry: (sessionId: string) => Promise<WriteResult>;
}

export const useRuntimes = create<RuntimesState>((set, get) => ({
  summary: null,
  stats: null,
  sessions: [],
  error: null,
  loading: false,
  registry: [],
  executors: [],
  executorsError: null,
  executorsLoading: false,
  agentOptions: [],
  agentOptionsLoaded: false,
  registryError: null,
  registryLoading: false,

  fetchAll: async () => {
    set({ loading: true });
    const [summary, stats, sessions] = await Promise.all([
      safeFetch('/api/runtime/summary', { cache: 'no-store' }),
      safeFetch('/api/runtime/stats', { cache: 'no-store' }),
      safeFetch('/api/runtime/sessions', { cache: 'no-store' }),
    ]);
    const firstErr = [summary, stats, sessions].find((r) => !r.ok);
    set({
      summary: (summary.ok && summary.data) || null,
      stats: (stats.ok && stats.data) || null,
      sessions: (sessions.ok && (sessions.data?.sessions || sessions.data)) || [],
      error: firstErr ? firstErr.error || '加载失败' : null,
      loading: false,
    });
  },

  fetchRegistry: async () => {
    set({ registryLoading: true, registryError: null });
    const res = await safeFetch('/api/runtimes', { cache: 'no-store' });
    if (!res.ok) {
      set({ registryLoading: false, registryError: res.error || '运行时注册表读取失败' });
      return;
    }
    set({
      registry: (res.data?.runtimes as RuntimeRegistryRow[]) || [],
      registryLoading: false,
    });
  },

  fetchExecutors: async () => {
    set({ executorsLoading: true, executorsError: null });
    const res = await safeFetch('/api/runtimes/executors', { cache: 'no-store' });
    if (!res.ok) {
      set({ executorsLoading: false, executorsError: res.error || '执行器列表读取失败' });
      return;
    }
    set({ executors: (res.data?.executors as RuntimeExecutor[]) || [], executorsLoading: false });
  },

  createExecutor: (name) => executorWrite('/api/runtimes/executors', 'POST', { name }, true),
  rotateExecutor: (id) => executorWrite(`/api/runtimes/executors/${encodeURIComponent(id)}/rotate`, 'POST'),
  revokeExecutor: (id) => executorWrite(`/api/runtimes/executors/${encodeURIComponent(id)}`, 'DELETE'),

  fetchAgentOptions: async () => {
    const res = await safeFetch('/api/agent-runtime-options', { cache: 'no-store' });
    if (!res.ok) {
      // 老版本后端兼容：已有 daemon 注册运行时仍可配置。
      set({ agentOptions: [], agentOptionsLoaded: true });
      return;
    }
    set({ agentOptions: (res.data?.runtimes as RuntimeRegistryRow[]) || [], agentOptionsLoaded: true });
  },

  /**
   * 可见性：默认 private（仅自己可见）；置公开 = 只共享路由权，凭据仍在成员本机。
   * 非 owner 由后端返回 404（越权与不存在同码），这里只透传文案。
   */
  setVisibility: async (id, isPublic) => {
    try {
      const res = await dedupedFetch(`/api/runtimes/${id}/visibility`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ public: isPublic }),
      });
      invalidateCache();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
      await get().fetchRegistry();
      return { ok: true, data };
    } catch (err: any) {
      return { ok: false, error: err?.message || '网络错误' };
    }
  },

  setAccepting: async (id, accepting) => {
    try {
      const res = await dedupedFetch(`/api/runtimes/${id}/accepting`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accepting }),
      });
      invalidateCache();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
      await get().fetchRegistry();
      return { ok: true, data };
    } catch (err: any) {
      return { ok: false, error: err?.message || '网络错误' };
    }
  },

  renameRuntime: async (id, customName, applyToMachine) => {
    try {
      const res = await dedupedFetch(`/api/runtimes/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ custom_name: customName, apply_to_machine: applyToMachine }),
      });
      invalidateCache();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
      await get().fetchRegistry();
      return { ok: true, data };
    } catch (err: any) {
      return { ok: false, error: err?.message || '网络错误' };
    }
  },

  retry: async (sessionId) => {
    try {
      const res = await dedupedFetch(`/api/runtime/sessions/${encodeURIComponent(sessionId)}/retry`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
      });
      invalidateCache();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
      await get().fetchAll();
      return { ok: true, data };
    } catch (err: any) {
      return { ok: false, error: err?.message || '网络错误' };
    }
  },
}));

async function executorWrite(path: string, method: string, body?: unknown, created = false): Promise<WriteResult> {
  try {
    const res = await dedupedFetch(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    invalidateCache();
    const data = await res.json().catch(() => ({}));
    if (!res.ok) return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
    if (created) {
      // Do not cache or retain the one-time credential beyond the immediate UI response.
      await useRuntimes.getState().fetchExecutors();
      return { ok: true, data };
    }
    await useRuntimes.getState().fetchExecutors();
    await useRuntimes.getState().fetchRegistry();
    return { ok: true, data };
  } catch (err: any) {
    return { ok: false, error: err?.message || '网络错误' };
  }
}

