import { detectClientPlatform, getSyncServerBaseUrl } from './apiClient';

let activeWorkspaceId: number | null = null;
let installed = false;

export function setActiveWorkspaceId(value: number | null): void {
  activeWorkspaceId = value !== null && Number.isInteger(value) && value > 0 ? value : null;
}

export function getActiveWorkspaceId(): number | null {
  return activeWorkspaceId;
}

/** Attach workspace, client platform, and optional remote sync server base URL to API calls. */
export function installWorkspaceFetchContext(): void {
  if (installed || typeof window === 'undefined') return;
  installed = true;
  const originalFetch = window.fetch.bind(window);

  window.fetch = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const isRequest = typeof Request !== 'undefined' && input instanceof Request;
    const rawUrl = isRequest ? input.url : String(input);
    let url: URL;
    try {
      url = new URL(rawUrl, window.location.href);
    } catch {
      return originalFetch(input, init);
    }
    const syncBase = getSyncServerBaseUrl();
    const isSameOriginApi = url.origin === window.location.origin && url.pathname.startsWith('/api/');
    const isRemoteSyncApi = Boolean(syncBase && rawUrl.startsWith(syncBase + '/api/'));
    if (!isSameOriginApi && !isRemoteSyncApi) {
      return originalFetch(input, init);
    }

    const headers = new Headers(isRequest ? input.headers : undefined);
    new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
    if (activeWorkspaceId !== null && !headers.has('X-Workspace-ID')) {
      headers.set('X-Workspace-ID', String(activeWorkspaceId));
    }
    if (!headers.has('X-Client-Platform')) {
      headers.set('X-Client-Platform', detectClientPlatform());
    }

    if (isSameOriginApi && syncBase && !isRequest) {
      const targetUrl = `${syncBase}${url.pathname}${url.search}`;
      return originalFetch(targetUrl, {
        ...init,
        headers,
        credentials: 'include',
      });
    }
    if (isRemoteSyncApi) return originalFetch(input, { ...init, headers, credentials: 'include' });
    return originalFetch(input, { ...init, headers });
  };
}
