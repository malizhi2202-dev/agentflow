import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectMembers from '../components/project/ProjectMembers';

afterEach(() => vi.unstubAllGlobals());

describe('ProjectMembers owner handoff', () => {
  it('offers eligible workspace members and requires a named confirmation before refreshing the project', async () => {
    let ownerId = 'alice';
    let members: Array<{ id: number; user_id: string; name: string }> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/owner-transfer-options')) {
        return new Response(JSON.stringify({ owners: [
          { id: 'bob', name: 'Bob' }, { id: 'carol', name: 'Carol' },
        ] }), { status: 200 });
      }
      if (url.includes('/members?') && (init?.method || 'GET') === 'GET') {
        return new Response(JSON.stringify({
          owner: { id: ownerId, name: ownerId === 'alice' ? 'Alice' : 'Bob' }, members,
          total: members.length, limit: 10, offset: 0,
        }), { status: 200 });
      }
      if (url.endsWith('/transfer-owner')) {
        ownerId = 'bob';
        members = [{ id: 1, user_id: 'alice', name: 'Alice' }];
        return new Response(JSON.stringify({ project: { id: 7, owner_id: 'bob' } }), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: `unexpected ${url}` }), { status: 500 });
    });
    const onOwnershipChanged = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectMembers projectId={7} projectName="Launch project" canManage
      onOwnershipChanged={onOwnershipChanged} />);

    fireEvent.click(await screen.findByRole('button', { name: '转移项目所有权' }));
    const select = await screen.findByRole('combobox', { name: '新项目拥有者' });
    expect(select.querySelectorAll('option')).toHaveLength(3);
    fireEvent.change(select, { target: { value: 'bob' } });
    expect(screen.getByText('确认将“Launch project”的所有权转给 Bob？')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '确认转移给 Bob' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/projects/7/transfer-owner', expect.objectContaining({
        method: 'POST', body: JSON.stringify({ new_owner_id: 'bob' }),
      }),
    ));
    await waitFor(() => expect(onOwnershipChanged).toHaveBeenCalledTimes(1));
    expect(await screen.findByText('Bob')).toBeInTheDocument();
    expect(screen.getByText('Alice')).toBeInTheDocument();
  });

  it('shows server blocker reasons and leaves the ownership display unchanged', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/owner-transfer-options')) {
        return new Response(JSON.stringify({ owners: [{ id: 'bob', name: 'Bob' }] }), { status: 200 });
      }
      if (url.includes('/members?')) {
        return new Response(JSON.stringify({ owner: { id: 'alice', name: 'Alice' }, members: [], total: 0 }), { status: 200 });
      }
      if (url.endsWith('/transfer-owner') && init?.method === 'POST') {
        return new Response(JSON.stringify({ detail: {
          code: 'project_owner_handoff_blocked',
          blockers: [{ code: 'owner_bound_local_directory', message: '项目仍绑定原拥有者的本地目录执行器。' }],
        } }), { status: 409 });
      }
      return new Response(JSON.stringify({ detail: 'unexpected request' }), { status: 500 });
    });
    const onOwnershipChanged = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectMembers projectId={7} projectName="Launch project" canManage
      onOwnershipChanged={onOwnershipChanged} />);

    fireEvent.click(await screen.findByRole('button', { name: '转移项目所有权' }));
    fireEvent.change(await screen.findByRole('combobox', { name: '新项目拥有者' }), {
      target: { value: 'bob' },
    });
    fireEvent.click(screen.getByRole('button', { name: '确认转移给 Bob' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('项目仍绑定原拥有者的本地目录执行器。');
    expect(screen.getByText('Alice')).toBeInTheDocument();
    expect(onOwnershipChanged).not.toHaveBeenCalled();
  });
});
