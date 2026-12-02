import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import WorkspaceMemberDialog from '../components/workspace/WorkspaceMemberDialog';

const workspace = { id: 7, name: '研发空间', role: 'owner' };
const members = [
  { id: 1, user_id: 'alice', name: 'Alice', role: 'owner' },
  { id: 2, user_id: 'bob', name: 'Bob', role: 'member' },
];
const membersWithSecondOwner = [...members, { id: 4, user_id: 'carol', name: 'Carol', role: 'owner' as const }];

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => vi.unstubAllGlobals());

describe('WorkspaceMemberDialog', () => {
  it('loads members and allows owner to change a member role', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ workspace, members }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }))
      .mockResolvedValueOnce(jsonResponse({ member: { ...members[1], role: 'admin' } }))
      .mockResolvedValueOnce(jsonResponse({ workspace, members: [members[0], { ...members[1], role: 'admin' }] }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceMemberDialog workspace={workspace} currentUserId="alice" onClose={vi.fn()} onLeave={vi.fn()} />);

    const role = await screen.findByRole('combobox', { name: '更改 Bob 的角色' });
    fireEvent.change(role, { target: { value: 'admin' } });

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/7/members/2',
      expect.objectContaining({ method: 'PATCH', body: JSON.stringify({ role: 'admin' }) }),
    ));
    expect((await screen.findAllByText('管理员')).length).toBeGreaterThan(0);
  });

  it('adds a selected existing user and offers remove and leave actions', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ workspace, members: membersWithSecondOwner }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [{ user_id: 'root', name: 'Root' }] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }))
      .mockResolvedValueOnce(jsonResponse({ member: { id: 3, user_id: 'root', name: 'Root', role: 'member' } }))
      .mockResolvedValueOnce(jsonResponse({ workspace, members: [...membersWithSecondOwner, { id: 3, user_id: 'root', name: 'Root', role: 'member' }] }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse({ workspace, members: [membersWithSecondOwner[0], membersWithSecondOwner[2], { id: 3, user_id: 'root', name: 'Root', role: 'member' }] }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [{ user_id: 'bob', name: 'Bob' }] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse({ workspace, members: [membersWithSecondOwner[0], membersWithSecondOwner[2], { id: 3, user_id: 'root', name: 'Root', role: 'member' }] }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [{ user_id: 'bob', name: 'Bob' }] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }));
    const onLeave = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceMemberDialog workspace={workspace} currentUserId="alice" onClose={vi.fn()} onLeave={onLeave} />);

    fireEvent.change(await screen.findByRole('combobox', { name: '选择要添加的用户' }), {
      target: { value: 'root' },
    });
    fireEvent.click(screen.getByRole('button', { name: '添加成员' }));
    await screen.findByText('Root');
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/7/members',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ user_id: 'root' }) }),
    ));

    fireEvent.click(screen.getByRole('button', { name: '移除 Bob' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/7/members/2', expect.objectContaining({ method: 'DELETE' }),
    ));
    await waitFor(() => expect(screen.getByRole('button', { name: '退出工作区' })).not.toBeDisabled());

    fireEvent.click(screen.getByRole('button', { name: '退出工作区' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/7/leave', expect.objectContaining({ method: 'POST' }),
    ));
    expect(onLeave).toHaveBeenCalledWith(7);
  });

  it('does not offer owner-only role escalation to an admin', async () => {
    const adminMembers = [members[0], { ...members[1], role: 'admin' as const }];
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse({ workspace: { id: 7, name: '研发空间', role: 'admin' }, members: adminMembers }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceMemberDialog workspace={{ ...workspace, role: 'admin' }} currentUserId="bob" onClose={vi.fn()} onLeave={vi.fn()} />);

    await screen.findByText('Alice');
    expect(screen.queryByRole('combobox', { name: '更改 Alice 的角色' })).toBeNull();
    expect(fetchMock).toHaveBeenCalled();
    expect(adminMembers[1].role).toBe('admin');
  });

  it('sends an email invitation and shows it in the pending list', async () => {
    const invite = { id: 'inv-1', invitee_email: 'new@example.com', role: 'member', expires_at: '2026-11-27T00:00:00Z' };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ workspace, members }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitation: invite }, 201))
      .mockResolvedValueOnce(jsonResponse({ workspace, members }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [invite] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceMemberDialog workspace={workspace} currentUserId="alice" onClose={vi.fn()} onLeave={vi.fn()} />);

    fireEvent.change(await screen.findByRole('textbox', { name: '邀请用户邮箱' }), {
      target: { value: 'new@example.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: '发送工作区邀请' }));
    await screen.findByText('new@example.com');
    expect(fetchMock).toHaveBeenCalledWith('/api/workspaces/7/members', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ email: 'new@example.com', role: 'member' }),
    }));
  });

  it('creates, displays and revokes a share link', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const link = { id: 11, code: '0123456789abcdef01234567', role: 'member',
      expires_at: null, max_uses: 2, use_count: 0 };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ workspace, members }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }))
      .mockResolvedValueOnce(jsonResponse(link, 201))
      .mockResolvedValueOnce(jsonResponse({ workspace, members }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [link] }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse({ workspace, members }))
      .mockResolvedValueOnce(jsonResponse({ candidates: [] }))
      .mockResolvedValueOnce(jsonResponse({ invitations: [] }))
      .mockResolvedValueOnce(jsonResponse({ share_links: [] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<WorkspaceMemberDialog workspace={workspace} currentUserId="alice" onClose={vi.fn()} onLeave={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: '创建链接' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/workspaces/7/share-links', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ role: 'member', expires_in: 168 }),
    })));
    const shareLinkInput = await screen.findByRole('textbox', { name: '工作区分享链接' });
    expect((shareLinkInput as HTMLInputElement).value).toContain('/join?code=0123456789abcdef01234567');

    fireEvent.click(screen.getByRole('button', { name: '撤销分享链接' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/workspaces/7/share-links/11', expect.objectContaining({ method: 'DELETE' }),
    ));
    await waitFor(() => expect(screen.getByText('还没有有效分享链接')).toBeTruthy());
  });
});
