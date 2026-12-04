/**
 * 独立同步服务端连接配置与客户端端态识别（v1.1 · DESIGN-SYSTEM §11）
 *
 * - 默认同源（baseUrl = ''），零破坏现有部署与 Vitest 测试；
 * - 配置远端同步服务端 URL 后，Web / 桌面 / 手机三端统一将 `/api/*` 与 SSE 指向该服务端；
 * - 自动识别 `web | mobile | desktop`，手机端随请求头附带 `X-Client-Platform: mobile`（后端 403 禁止注册本机 CLI）。
 */

export type ClientPlatform = 'web' | 'desktop' | 'mobile';
export type RuntimePreference = 'auto' | 'server_shared' | 'local_cli';

const SYNC_URL_KEY = 'agentflow:sync_server_url';
const RUNTIME_PREF_KEY = 'agentflow:runtime_preference';

export function normalizeBaseUrl(raw: string): string {
  const trimmed = raw.trim().replace(/\/+$/, '');
  if (!trimmed) return '';
  if (!/^https?:\/\//i.test(trimmed)) return '';
  try {
    const parsed = new URL(trimmed);
    return parsed.origin + parsed.pathname.replace(/\/+$/, '');
  } catch {
    return '';
  }
}

export function getSyncServerBaseUrl(): string {
  if (typeof window === 'undefined') return '';
  try {
    return normalizeBaseUrl(window.localStorage.getItem(SYNC_URL_KEY) || '');
  } catch {
    return '';
  }
}

export function setSyncServerBaseUrl(raw: string): string {
  const normalized = normalizeBaseUrl(raw);
  if (typeof window !== 'undefined') {
    try {
      if (normalized) window.localStorage.setItem(SYNC_URL_KEY, normalized);
      else window.localStorage.removeItem(SYNC_URL_KEY);
    } catch { /* ignore storage errors */ }
  }
  return normalized;
}

export function getRuntimePreference(): RuntimePreference {
  if (typeof window === 'undefined') return 'auto';
  try {
    const raw = window.localStorage.getItem(RUNTIME_PREF_KEY);
    if (raw === 'server_shared' || raw === 'local_cli' || raw === 'auto') return raw;
  } catch { /* ignore */ }
  return 'auto';
}

export function setRuntimePreference(pref: RuntimePreference): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(RUNTIME_PREF_KEY, pref);
  } catch { /* ignore */ }
}

export function detectClientPlatform(): ClientPlatform {
  if (typeof window === 'undefined') return 'web';
  if ((window as any).__AGENTFLOW_DESKTOP__) return 'desktop';
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent || '' : '';
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua) || window.innerWidth <= 768) {
    return 'mobile';
  }
  return 'web';
}

export function resolveApiUrl(path: string): string {
  const base = getSyncServerBaseUrl();
  if (!base || !path.startsWith('/api/')) return path;
  return `${base}${path}`;
}

/** EventSource bypasses the fetch wrapper, so it must resolve the sync origin itself. */
export function createSyncEventSource(path: string): EventSource {
  const url = resolveApiUrl(path);
  const remote = new URL(url, window.location.href).origin !== window.location.origin;
  return remote ? new EventSource(url, { withCredentials: true }) : new EventSource(url);
}

export function effectiveDaemonApiOrigin(): string {
  return getSyncServerBaseUrl() || (typeof window !== 'undefined' ? window.location.origin : 'http://127.0.0.1:8000');
}
