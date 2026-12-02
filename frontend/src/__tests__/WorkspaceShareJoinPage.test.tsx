import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import WorkspaceShareJoinPage from '../components/workspace/WorkspaceShareJoinPage';

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
  localStorage.clear();
});

describe('WorkspaceShareJoinPage', () => {
  it('previews the workspace before login without exposing internal identity', async () => {
    window.history.replaceState({}, '', '/join?code=0123456789abcdef01234567');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      workspace_name: '研发空间', workspace_slug: 'research', creator_name: 'Alice', role: 'member',
    })));
    render(<WorkspaceShareJoinPage currentUser={null} />);

    expect(await screen.findByRole('heading', { name: '加入研发空间' })).toBeTruthy();
    expect(screen.getByText(/身份加入/)).toBeTruthy();
    expect(screen.queryByText('workspace_id')).toBeNull();
    expect(fetch).toHaveBeenCalledWith('/api/share-links/0123456789abcdef01234567');
  });

  it('joins using the current account and selects the joined workspace', async () => {
    window.history.replaceState({}, '', '/join?code=0123456789abcdef01234567');
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({
        workspace_name: '研发空间', workspace_slug: 'research', creator_name: 'Alice', role: 'member',
      }))
      .mockResolvedValueOnce(jsonResponse({ workspace_id: 9, workspace_slug: 'research' }));
    vi.stubGlobal('fetch', fetchMock);
    const onJoined = vi.fn();
    render(<WorkspaceShareJoinPage currentUser={{ id: 'bob', name: 'Bob' }} onJoined={onJoined} />);

    fireEvent.click(await screen.findByRole('button', { name: '加入工作区' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/share-links/join', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ code: '0123456789abcdef01234567' }),
    })));
    await waitFor(() => expect(localStorage.getItem('agentflow:workspace:bob')).toBe('9'));
    expect(onJoined).toHaveBeenCalledOnce();
  });

  it('shows an expired-link message when preview is unavailable', async () => {
    window.history.replaceState({}, '', '/join?code=0123456789abcdef01234567');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'expired' }, 404)));
    render(<WorkspaceShareJoinPage currentUser={null} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('链接无效或已过期');
  });
});
