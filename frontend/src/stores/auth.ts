import { create } from 'zustand';
import { invalidateUserRequests, safeFetch } from '../utils/requestDedup';
import { resetAnalytics } from '../lib/analytics';

const AUTH_CHANGE_KEY = 'agentflow:auth-change';
let identityRequestVersion = 0;
let lastAuthSignal = '';

export interface UserInfo {
  id: string; name: string; email?: string; role: string;
  project_ids: string[]; custom_permissions: string[]; created_at: string; active: boolean;
  language?: string | null; timezone?: string | null; profile_description?: string;
  onboarding_questionnaire?: { version: number; role?: string; use_case?: string[] } | null;
  onboarded_at?: string | null;
}

interface AuthState {
  currentUser: UserInfo | null;
  userList: UserInfo[];
  isAdmin: boolean;
  /** true = 已向服务端问过身份（无论有没有会话）；页面据此决定登录页/主体 */
  loaded: boolean;
  /** 服务端 must_change_password：true 时除 /api/auth/* 外全被 403 */
  mustChangePassword: boolean;
  rolePermissions: string[];
  permissionDefs: Record<string, { name: string; description: string; dangerous: boolean }>;
  fetchMe: () => Promise<void>;
  refreshMe: () => Promise<void>;
  fetchUsers: () => Promise<void>;
  logout: () => Promise<void>;
}

export const useAuth = create<AuthState>((set) => ({
  currentUser: null,
  userList: [],
  isAdmin: false,
  loaded: false,
  mustChangePassword: false,
  rolePermissions: [],
  permissionDefs: {},

  /**
   * 身份的**唯一真相源**是服务端会话（HttpOnly cookie）：
   * 不再读 localStorage，也不再有「本地有 id 就算登录」。
   */
  fetchMe: async () => {
    const version = ++identityRequestVersion;
    // Backend startup can lag behind the Vite server. Only a definite 401
    // means the cookie is invalid; transient proxy/network failures get retried.
    let result;
    for (let attempt = 0; attempt < 10; attempt += 1) {
      result = await safeFetch('/api/auth/me', { credentials: 'same-origin', cache: 'no-store' }, { redirectOn401: false });
      if (version !== identityRequestVersion) return;
      if (result.ok || result.status === 401) break;
      if (attempt < 9) await new Promise(resolve => setTimeout(resolve, 2000));
    }
    if (!result) return;
    if (version !== identityRequestVersion) return;
    if (result.ok && result.data) {
      const u = result.data.user;
      set({
        currentUser: u,
        isAdmin: u?.role === 'admin',
        loaded: true,
        mustChangePassword: !!result.data.must_change_password,
        rolePermissions: result.data.role_permissions || [],
        permissionDefs: result.data.permissions || {} });
    } else {
      set({
        currentUser: null, isAdmin: false, loaded: true, mustChangePassword: false,
        rolePermissions: [], permissionDefs: {} });
    }
  },

  refreshMe: async () => {
    const result = await safeFetch('/api/auth/me', { credentials: 'same-origin', cache: 'no-store' }, { redirectOn401: false });
    if (result.ok && result.data) {
      const u = result.data.user;
      set({ currentUser: u, isAdmin: u?.role === 'admin' });
    }
  },

  fetchUsers: async () => {
    const result = await safeFetch('/api/auth/users', { credentials: 'same-origin' });
    if (result.ok && result.data) {
      set({ userList: result.data.users || [] });
    } else if (result.status === 403) {
      set({ userList: [] });
    }
  },

  logout: async () => {
    // 先吊销服务端会话，再清前端状态（顺序反了会留下「服务端还认为你登录着」）
    try {
      await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
    } catch {
      // 网络失败也要把界面退回登录页
    }
    notifyAuthenticationChanged();
    window.location.replace('/login');
  } }));

function clearAuthentication(): void {
  ++identityRequestVersion;
  invalidateUserRequests();
  useAuth.setState({ currentUser: null, isAdmin: false, loaded: false,
    mustChangePassword: false, rolePermissions: [], permissionDefs: {}, userList: [] });
}

/** Broadcast an opaque nonce only; session credentials remain in HttpOnly cookies. */
export function notifyAuthenticationChanged(): void {
  clearAuthentication();
  lastAuthSignal = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  try { localStorage.setItem(AUTH_CHANGE_KEY, lastAuthSignal); } catch { /* Channel/focus fallback. */ }
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel(AUTH_CHANGE_KEY);
      channel.postMessage(lastAuthSignal);
      channel.close();
    }
  } catch { /* Storage/focus fallback. */ }
}

/** Other tabs clear private UI before navigation; focus also catches missed signals. */
export function startAuthSynchronization(reload = () => window.location.reload()): () => void {
  let disposed = false;
  let reloading = false;
  let checking = false;
  let lastInteraction = Date.now();
  const resetAndReload = () => {
    if (disposed || reloading) return;
    reloading = true;
    clearAuthentication();
    reload();
  };
  const receive = (signal: unknown) => {
    if (typeof signal !== 'string' || !signal || signal === lastAuthSignal) return;
    lastAuthSignal = signal;
    resetAndReload();
  };
  const onStorage = (event: StorageEvent) => {
    if (event.key === AUTH_CHANGE_KEY) receive(event.newValue);
  };
  const revalidate = async () => {
    if (checking || reloading || disposed || document.visibilityState === 'hidden'
        || !useAuth.getState().loaded) return;
    checking = true;
    const version = identityRequestVersion;
    const expectedUserId = useAuth.getState().currentUser?.id || null;
    try {
      let result = await safeFetch('/api/auth/me', { credentials: 'same-origin', cache: 'no-store' },
        { redirectOn401: false });
      // A request may leave just before another tab's Set-Cookie rotation.
      // Give the shared cookie a brief chance to settle before clearing private UI.
      for (let attempt = 0; result.status === 401 && expectedUserId && attempt < 2; attempt++) {
        await new Promise(resolve => window.setTimeout(resolve, 75));
        if (disposed || version !== identityRequestVersion) return;
        result = await safeFetch('/api/auth/me',
          { credentials: 'same-origin', cache: 'no-store' }, { redirectOn401: false });
      }
      if (disposed || version !== identityRequestVersion) return;
      if ((result.ok && (result.data?.user?.id || null) !== expectedUserId)
          || ((result.status === 401 || result.status === 403) && expectedUserId !== null)) {
        resetAndReload();
      } else if (result.ok && expectedUserId) {
        // The server decides whether the current cookie entered its renewal window.
        // Keep the credential in HttpOnly Set-Cookie; never copy it into JS state.
        const refresh = await safeFetch('/api/auth/refresh',
          { method: 'POST', credentials: 'same-origin', cache: 'no-store' },
          { redirectOn401: false });
        if (refresh.status === 401 && !disposed && version === identityRequestVersion) {
          // Another tab may have rotated the shared cookie concurrently.
          const afterRace = await safeFetch('/api/auth/me',
            { credentials: 'same-origin', cache: 'no-store' }, { redirectOn401: false });
          if (!afterRace.ok || afterRace.data?.user?.id !== expectedUserId) resetAndReload();
        }
      }
    } finally { checking = false; }
  };
  const onFocus = () => { void revalidate(); };
  const onInteraction = () => { lastInteraction = Date.now(); };
  const renewalTimer = window.setInterval(() => {
    if (Date.now() - lastInteraction <= 10 * 60 * 1000) void revalidate();
  }, 10 * 60 * 1000);
  let channel: BroadcastChannel | null = null;
  try { if (typeof BroadcastChannel !== 'undefined') channel = new BroadcastChannel(AUTH_CHANGE_KEY); }
  catch { /* Storage/focus fallback. */ }
  if (channel) channel.onmessage = event => receive(event.data);
  window.addEventListener('storage', onStorage);
  window.addEventListener('focus', onFocus);
  window.addEventListener('pointerdown', onInteraction);
  window.addEventListener('keydown', onInteraction);
  document.addEventListener('visibilitychange', onFocus);
  return () => {
    disposed = true;
    window.clearInterval(renewalTimer);
    channel?.close();
    window.removeEventListener('storage', onStorage);
    window.removeEventListener('focus', onFocus);
    window.removeEventListener('pointerdown', onInteraction);
    window.removeEventListener('keydown', onInteraction);
    document.removeEventListener('visibilitychange', onFocus);
  };
}

useAuth.subscribe((state, previous) => {
  if ((state.currentUser?.id || null) !== (previous.currentUser?.id || null)) {
    ++identityRequestVersion;
    invalidateUserRequests();
    if (previous.currentUser?.id) resetAnalytics();
  }
});

/** 请求头（身份由 cookie 携带，这里只声明 JSON）。 */
export function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json' };
}
