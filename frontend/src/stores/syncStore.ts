import { create } from 'zustand';
import {
  detectClientPlatform,
  getRuntimePreference,
  getSyncServerBaseUrl,
  normalizeBaseUrl,
  resolveApiUrl,
  setRuntimePreference as saveRuntimePreference,
  setSyncServerBaseUrl as saveSyncServerBaseUrl,
  type ClientPlatform,
  type RuntimePreference,
} from '../lib/apiClient';
import { invalidateCache } from '../utils/requestDedup';

export type SyncConnectionState = 'online' | 'connecting' | 'offline';

export interface SyncStatusInfo {
  instance_id: string;
  version: string;
  deploy_mode: string;
  watch_cursor: number;
  server_shared_enabled: boolean;
  server_shared_runtimes: number;
  online_executors: number;
  client_platform: ClientPlatform;
  mobile_cli_blocked: boolean;
}

interface SyncState {
  serverUrl: string;
  runtimePreference: RuntimePreference;
  clientPlatform: ClientPlatform;
  connection: SyncConnectionState;
  latencyMs: number | null;
  statusInfo: SyncStatusInfo | null;
  lastError: string | null;
  refreshStatus: () => Promise<boolean>;
  updateServerUrl: (url: string) => Promise<boolean>;
  updateRuntimePreference: (pref: RuntimePreference) => void;
  refreshPlatform: () => void;
}

export const useSyncStore = create<SyncState>((set, get) => ({
  serverUrl: getSyncServerBaseUrl(),
  runtimePreference: getRuntimePreference(),
  clientPlatform: detectClientPlatform(),
  connection: 'connecting',
  latencyMs: null,
  statusInfo: null,
  lastError: null,

  refreshPlatform: () => {
    set({ clientPlatform: detectClientPlatform() });
  },

  updateRuntimePreference: (pref) => {
    const platform = get().clientPlatform;
    const effective: RuntimePreference = platform === 'mobile' && pref === 'local_cli' ? 'server_shared' : pref;
    saveRuntimePreference(effective);
    set({ runtimePreference: effective });
  },

  refreshStatus: async () => {
    const started = performance.now();
    set({ connection: 'connecting', lastError: null });
    try {
      const res = await fetch(resolveApiUrl('/api/sync/status'), {
        credentials: 'include',
        cache: 'no-store',
      });
      const elapsed = Math.max(1, Math.round(performance.now() - started));
      if (!res.ok) {
        set({ connection: 'offline', latencyMs: null, lastError: `同步服务端返回 HTTP ${res.status}` });
        return false;
      }
      const data = await res.json();
      set({
        connection: 'online',
        latencyMs: elapsed,
        statusInfo: data as SyncStatusInfo,
        lastError: null,
      });
      return true;
    } catch (err: any) {
      set({
        connection: 'offline',
        latencyMs: null,
        lastError: err?.message || '无法连接同步服务端',
      });
      return false;
    }
  },

  updateServerUrl: async (rawUrl) => {
    const normalized = normalizeBaseUrl(rawUrl);
    if (rawUrl.trim() && !normalized) {
      set({ lastError: '请输入有效的 http:// 或 https:// 服务端地址' });
      return false;
    }
    const previous = get().serverUrl;
    if (normalized === previous) return get().refreshStatus();
    const previousConnection = get().connection;
    const previousLatency = get().latencyMs;
    const previousStatus = get().statusInfo;
    set({ connection: 'connecting', lastError: null });
    try {
      const origin = normalized || window.location.origin;
      const started = performance.now();
      const [status, account] = await Promise.all([
        fetch(`${origin}/api/sync/status`, { credentials: 'include', cache: 'no-store' }),
        fetch(`${origin}/api/auth/me`, { credentials: 'include', cache: 'no-store' }),
      ]);
      if (!status.ok || !account.ok) {
        set({ connection: previousConnection, latencyMs: previousLatency, statusInfo: previousStatus, lastError: '目标服务端未连通或当前账号未登录，已保留原连接' });
        return false;
      }
      const [statusData, accountData] = await Promise.all([status.json(), account.json()]);
      if (typeof statusData?.instance_id !== 'string' || !accountData?.user?.id) {
        set({ connection: previousConnection, latencyMs: previousLatency, statusInfo: previousStatus, lastError: '目标服务端响应格式不正确，已保留原连接' });
        return false;
      }
      const saved = saveSyncServerBaseUrl(normalized);
      invalidateCache();
      set({ serverUrl: saved, connection: 'online', latencyMs: Math.max(1, Math.round(performance.now() - started)), statusInfo: statusData as SyncStatusInfo, lastError: null });
      return true;
    } catch {
      set({ connection: previousConnection, latencyMs: previousLatency, statusInfo: previousStatus, lastError: '目标服务端连接失败，已保留原连接' });
      return false;
    }
  },
}));
