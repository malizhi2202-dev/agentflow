import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WorkspaceQuickActionLibrary from '../components/workspace/WorkspaceQuickActionLibrary';

afterEach(() => vi.unstubAllGlobals());

describe('WorkspaceQuickActionLibrary', () => {
  it('creates a workspace-shared action for a public Agent and omits agents from other workspaces', async () => {
    const calls: Array<{ url: string; method: string; body?: any }> = [];
    let actions: any[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body });
      if (url.endsWith('/api/agents')) return new Response(JSON.stringify({ agents: [
        { id: 7, name: '发布 Agent', workspace_id: 12, status: 'standby', visibility: 'public' },
        { id: 8, name: '其他工作区 Agent', workspace_id: 13, status: 'standby', visibility: 'public' },
      ] }), { status: 200 });
      if (method === 'POST') {
        actions = [{ id: 31, ...body, usage_count: 0, archived: false }];
        return new Response(JSON.stringify(actions[0]), { status: 201 });
      }
      return new Response(JSON.stringify(actions), { status: 200 });
    }));

    render(<WorkspaceQuickActionLibrary workspaceId={12} canManagePublic />);
    const target = await screen.findByLabelText('快捷操作目标 Agent');
    fireEvent.change(screen.getByLabelText('快捷操作名称'), { target: { value: '上线检查' } });
    fireEvent.change(screen.getByLabelText('快捷操作指令'), { target: { value: '检查任务的上线风险。' } });
    fireEvent.change(screen.getByLabelText('可见范围'), { target: { value: 'public' } });
    expect(screen.getByRole('option', { name: '发布 Agent' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '其他工作区 Agent' })).not.toBeInTheDocument();
    fireEvent.change(target, { target: { value: '7' } });
    fireEvent.click(screen.getByRole('button', { name: '添加快捷操作' }));

    await waitFor(() => expect(calls.some(call => call.method === 'POST')).toBe(true));
    expect(calls.find(call => call.method === 'POST')?.body).toEqual({
      name: '上线检查', prompt: '检查任务的上线风险。', target_agent_id: 7, visibility: 'public',
    });
  });

  it('keeps private action creation available while hiding public visibility for members', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(
      JSON.stringify(String(url).endsWith('/api/agents') ? { agents: [] } : []), { status: 200 },
    )));
    render(<WorkspaceQuickActionLibrary workspaceId={12} canManagePublic={false} />);
    expect(await screen.findByLabelText('可见范围')).toBeInTheDocument();
    expect(screen.getByRole('option', { name: '仅自己' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '工作区共享' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '添加快捷操作' })).toBeEnabled();
  });
});
