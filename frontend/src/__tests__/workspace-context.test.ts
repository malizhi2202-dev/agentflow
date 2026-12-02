import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  getActiveWorkspaceId,
  installWorkspaceFetchContext,
  setActiveWorkspaceId,
} from '../lib/workspaceContext';

describe('workspace request context', () => {
  afterEach(() => setActiveWorkspaceId(null));

  it('adds the selected workspace to same-origin API requests and preserves headers', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{}'));
    const original = window.fetch;
    window.fetch = fetchMock;
    installWorkspaceFetchContext();
    setActiveWorkspaceId(42);

    await window.fetch('/api/tasks', { headers: { Authorization: 'Bearer test' } });

    const [, init] = fetchMock.mock.calls[0] as [RequestInfo | URL, RequestInit];
    const headers = new Headers(init.headers);
    expect(headers.get('X-Workspace-ID')).toBe('42');
    expect(headers.get('Authorization')).toBe('Bearer test');
    window.fetch = original;
  });

  it('rejects invalid workspace ids', () => {
    setActiveWorkspaceId(0);
    expect(getActiveWorkspaceId()).toBeNull();
  });
});
