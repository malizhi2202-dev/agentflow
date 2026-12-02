import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WorkspaceSettingsDialog from '../components/workspace/WorkspaceSettingsDialog';

describe('WorkspaceSettingsDialog', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows workspace deletion only to owners and reports delete failures', async () => {
    const workspace = {
      id: 12, name: '研发', slug: 'dev', role: 'owner', description: '', context: '',
      issue_prefix: 'DEV', settings: {}, repos: [], avatar_url: null,
    };
    vi.stubGlobal('confirm', vi.fn(() => true));
    vi.stubGlobal('fetch', vi.fn(async (_url, init?: RequestInit) => {
      if (init?.method === 'DELETE') return new Response(JSON.stringify({ detail: '仍有运行中的任务' }), { status: 409 });
      if (String(_url).includes('/mcp-servers')) return new Response('[]', { status: 200 });
      if (String(_url).includes('/runtime-profiles')) return new Response('[]', { status: 200 });
      if (String(_url).includes('/quick-actions')) return new Response('[]', { status: 200 });
      if (String(_url) === '/api/agents') return new Response(JSON.stringify({ agents: [] }), { status: 200 });
      return new Response(JSON.stringify({ workspace }), { status: 200,
        headers: { 'Content-Type': 'application/json' } });
    }));
    render(<WorkspaceSettingsDialog workspaceId={12} onClose={vi.fn()} onSaved={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '删除工作区' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('仍有运行中的任务');
  });

  it('does not offer workspace deletion to admins', async () => {
    const workspace = {
      id: 12, name: '研发', slug: 'dev', role: 'admin', description: '', context: '',
      issue_prefix: 'DEV', settings: {}, repos: [], avatar_url: null,
    };
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(
      String(url).includes('/mcp-servers') || String(url).includes('/runtime-profiles') || String(url).includes('/quick-actions') ? '[]'
        : String(url) === '/api/agents' ? JSON.stringify({ agents: [] }) : JSON.stringify({ workspace }), { status: 200,
        headers: { 'Content-Type': 'application/json' } })));
    render(<WorkspaceSettingsDialog workspaceId={12} onClose={vi.fn()} onSaved={vi.fn()} />);
    await screen.findByRole('button', { name: '保存设置' });
    expect(screen.queryByRole('button', { name: '删除工作区' })).not.toBeInTheDocument();
  });

  it('loads workspace metadata and saves editable fields together', async () => {
    const workspace = {
      id: 12, name: '研发', slug: 'dev', role: 'owner', description: '旧简介', context: '旧约定',
      issue_prefix: 'DEV', settings: { github_enabled: true }, repos: [], avatar_url: null,
    };
    const requests: Array<{ url: string; method: string; body?: any }> = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('/mcp-servers') || String(url).includes('/runtime-profiles') || String(url).includes('/quick-actions')) return new Response('[]', { status: 200 });
      if (String(url) === '/api/agents') return new Response(JSON.stringify({ agents: [] }), { status: 200 });
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      requests.push({ url, method, body });
      return new Response(JSON.stringify({ workspace }), { status: 200,
        headers: { 'Content-Type': 'application/json' } });
    }));
    const onSaved = vi.fn();
    render(<WorkspaceSettingsDialog workspaceId={12} onClose={vi.fn()} onSaved={onSaved} />);

    const name = await screen.findByDisplayValue('研发');
    fireEvent.change(name, { target: { value: '平台组' } });
    fireEvent.change(screen.getByLabelText('团队约定与 Agent 上下文'), {
      target: { value: '所有任务需附测试证据' },
    });
    fireEvent.click(screen.getByRole('button', { name: '添加仓库' }));
    fireEvent.change(screen.getByRole('textbox', { name: '仓库地址 1' }), {
      target: { value: 'git@github.com:org/repo.git' },
    });
    fireEvent.click(screen.getByRole('button', { name: '保存设置' }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    const patch = requests.find(request => request.method === 'PATCH');
    expect(patch?.body).toMatchObject({
      name: '平台组', context: '所有任务需附测试证据',
      repos: [{ url: 'git@github.com:org/repo.git' }], issue_prefix: 'DEV',
    });
  });
});
