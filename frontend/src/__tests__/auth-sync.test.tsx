import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { useAuth, notifyAuthenticationChanged, startAuthSynchronization } from '../stores/auth';
import { useChat } from '../stores/chat';
import { invalidateCache, safeFetch } from '../utils/requestDedup';

const alice = { id: 'alice', name: 'Alice', role: 'member' } as any;
let cleanup: (() => void) | undefined;
const response = (data: unknown) => new Response(JSON.stringify(data));

beforeEach(() => {
  invalidateCache();
  localStorage.clear();
  useAuth.setState({ currentUser: alice, loaded: true });
  useChat.setState({ userId: 'alice', currentConversationId: 1, currentAgentId: 5,
    conversations: [{ id: 1, owner_id: 'alice', agent_id: 5 } as any],
    messages: [{ id: 8, role: 'agent', content: 'Alice private answer', status: 'done', created_at: '' }] });
});
afterEach(() => { cleanup?.(); cleanup = undefined; vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it('clears private chat and unmounts local detail state before reloading on another tab auth change', async () => {
  const reload = vi.fn();
  const PrivateDetail = () => <div>Alice local detail chat</div>;
  const Shell = () => useAuth(state => state.currentUser) ? <PrivateDetail /> : <div>Identity unavailable</div>;
  render(<Shell />);
  cleanup = startAuthSynchronization(reload);

  act(() => window.dispatchEvent(new StorageEvent('storage', { key: 'agentflow:auth-change', newValue: 'opaque-nonce' })));

  expect(useAuth.getState().currentUser).toBeNull();
  expect(useChat.getState().messages).toEqual([]);
  expect(useChat.getState().conversations).toEqual([]);
  expect(await screen.findByText('Identity unavailable')).toBeInTheDocument();
  expect(screen.queryByText('Alice local detail chat')).not.toBeInTheDocument();
  expect(reload).toHaveBeenCalledOnce();
});

it('drops cached and delayed user-scoped GET results on auth change', async () => {
  let finish!: (value: Response) => void;
  const fetcher = vi.fn()
    .mockResolvedValueOnce(response({ private: 'Alice cached data' }))
    .mockReturnValueOnce(new Promise<Response>(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(response({ private: 'Bob data' }));
  vi.stubGlobal('fetch', fetcher);
  await safeFetch('/api/cached');
  const pending = safeFetch('/api/delayed');
  cleanup = startAuthSynchronization(vi.fn());
  window.dispatchEvent(new StorageEvent('storage', { key: 'agentflow:auth-change', newValue: 'cache-reset' }));
  finish(response({ private: 'Alice delayed data' }));
  expect((await pending).data).toBeUndefined();
  expect((await safeFetch('/api/cached')).data).toEqual({ private: 'Bob data' });
  expect(fetcher).toHaveBeenCalledTimes(3);
});

it('revalidates shared-cookie identity on focus even when no storage event arrived', async () => {
  const reload = vi.fn();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ user: { id: 'bob', role: 'member' } })));
  cleanup = startAuthSynchronization(reload);
  window.dispatchEvent(new Event('focus'));
  await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());
  expect(useAuth.getState().currentUser).toBeNull();
  expect(useChat.getState().messages).toEqual([]);
});

it('publishes only an opaque notification and invalidates an earlier identity response', async () => {
  let finish!: (value: Response) => void;
  vi.stubGlobal('fetch', vi.fn().mockReturnValue(new Promise<Response>(resolve => { finish = resolve; })));
  const probe = useAuth.getState().fetchMe();
  notifyAuthenticationChanged();
  const signal = localStorage.getItem('agentflow:auth-change');
  expect(signal).toBeTruthy();
  expect(signal).not.toContain('alice');
  expect(signal).not.toContain('session');
  finish(response({ user: alice }));
  await probe;
  expect(useAuth.getState().currentUser).toBeNull();
});

it('revalidates when a hidden tab becomes visible and clears an expired session', async () => {
  const reload = vi.fn();
  const fetcher = vi.fn().mockResolvedValue(new Response('{}', { status: 401 }));
  vi.stubGlobal('fetch', fetcher);
  cleanup = startAuthSynchronization(reload);
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
  document.dispatchEvent(new Event('visibilitychange'));
  expect(fetcher).not.toHaveBeenCalled();
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
  document.dispatchEvent(new Event('visibilitychange'));
  await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());
  expect(useChat.getState().messages).toEqual([]);
});

it('clears private UI when the account is disabled while the tab remains open', async () => {
  const reload = vi.fn();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 403 })));
  cleanup = startAuthSynchronization(reload);
  window.dispatchEvent(new Event('focus'));
  await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());
  expect(useAuth.getState().currentUser).toBeNull();
  expect(useChat.getState().messages).toEqual([]);
});

it('keeps the current session when focus verification returns the same user', async () => {
  const reload = vi.fn();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ user: alice })));
  cleanup = startAuthSynchronization(reload);
  window.dispatchEvent(new Event('focus'));
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/auth/me',
    expect.objectContaining({ cache: 'no-store' })));
  expect(reload).not.toHaveBeenCalled();
  expect(useAuth.getState().currentUser?.id).toBe('alice');
  expect(useChat.getState().messages[0].content).toBe('Alice private answer');
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/auth/refresh',
    expect.objectContaining({ method: 'POST', credentials: 'same-origin' })));
});

it('accepts a shared-cookie rotation by another tab after a refresh race', async () => {
  const reload = vi.fn();
  const fetcher = vi.fn()
    .mockResolvedValueOnce(response({ user: alice }))
    .mockResolvedValueOnce(new Response('{}', { status: 401 }))
    .mockResolvedValueOnce(response({ user: alice }));
  vi.stubGlobal('fetch', fetcher);
  cleanup = startAuthSynchronization(reload);
  window.dispatchEvent(new Event('focus'));
  await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3));
  expect(reload).not.toHaveBeenCalled();
  expect(useAuth.getState().currentUser?.id).toBe('alice');
});

it('rechecks a stale identity request after another tab rotates the shared cookie', async () => {
  const reload = vi.fn();
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response('{}', { status: 401 }))
    .mockResolvedValueOnce(response({ user: alice }))
    .mockResolvedValueOnce(response({ renewed: false }));
  vi.stubGlobal('fetch', fetcher);
  cleanup = startAuthSynchronization(reload);
  window.dispatchEvent(new Event('focus'));
  await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3));
  expect(reload).not.toHaveBeenCalled();
  expect(useAuth.getState().currentUser?.id).toBe('alice');
  expect(useChat.getState().messages[0].content).toBe('Alice private answer');
});
