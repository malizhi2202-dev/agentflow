import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import WorkspaceInvitationsDialog from '../components/workspace/WorkspaceInvitationsDialog';

const invitation = {
  id: 'inv-1', workspace_id: 7, workspace_name: '研发空间', inviter_name: 'Alice',
  invitee_email: 'bob@example.com', role: 'member', expires_at: '2026-11-27T00:00:00Z',
};

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

afterEach(() => vi.unstubAllGlobals());

describe('WorkspaceInvitationsDialog', () => {
  it('accepts an invitation and selects its workspace', async () => {
    const onAccepted = vi.fn();
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ invitations: [invitation] }))
      .mockResolvedValueOnce(jsonResponse({ member: { id: 3, user_id: 'bob', role: 'member' } }));
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceInvitationsDialog onClose={vi.fn()} onAccepted={onAccepted} />);

    fireEvent.click(await screen.findByRole('button', { name: '接受 研发空间 邀请' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/invitations/inv-1/accept', { method: 'POST' }));
    expect(onAccepted).toHaveBeenCalledWith(7);
  });

  it('declines an invitation and refreshes the list', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ invitations: [invitation] }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceInvitationsDialog onClose={vi.fn()} onAccepted={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: '拒绝 研发空间 邀请' }));
    await screen.findByText('当前没有待处理邀请');
    expect(fetchMock).toHaveBeenCalledWith('/api/invitations/inv-1/decline', { method: 'POST' });
  });
});
