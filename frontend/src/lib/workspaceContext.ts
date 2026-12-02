let activeWorkspaceId: number | null = null;
let installed = false;

export function setActiveWorkspaceId(value: number | null): void {
  activeWorkspaceId = value !== null && Number.isInteger(value) && value > 0 ? value : null;
}

export function getActiveWorkspaceId(): number | null {
  return activeWorkspaceId;
}

/** Attach the selected workspace to same-origin API calls once, preserving caller headers. */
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
    if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/')) {
      return originalFetch(input, init);
    }

    const headers = new Headers(isRequest ? input.headers : undefined);
    new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
    if (activeWorkspaceId !== null) headers.set('X-Workspace-ID', String(activeWorkspaceId));
    return originalFetch(input, { ...init, headers });
  };
}
