import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import GroupModelConnection from '../components/chat/GroupModelConnection';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { useAuth } from '../stores/auth';
import { invalidateCache } from '../utils/requestDedup';

const group = { id: 41, kind: 'group' as const, workspace_id: 7, owner_id: 'alice',
  agent_id: null, channel_type: 'web', title: '协作群', created_at: '', updated_at: '' };
const ownedAgents = [{ id: 9, name: '我的 Agent' }];
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json' },
});
const fetchMock = vi.fn();
let connections: unknown[];
let grants: unknown[];

beforeEach(() => {
  connections = []; grants = [];
  invalidateCache();
  setActiveWorkspaceId(7);
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'user' } as never });
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
    if (url === '/api/group-model-connections' && (!init.method || init.method === 'GET'))
      return response({ items: connections });
    if (url === '/api/chat/groups/41/agent-model-grants' && (!init.method || init.method === 'GET'))
      return response({ items: grants });
    if (url === '/api/group-model-connections' && init.method === 'POST') {
      connections = [{ id: 5, provider: 'openai', status: 'unverified', version: 1,
        has_credential: true, verified_at: null, executable: false }];
      return response(connections[0], 201);
    }
    if (url === '/api/chat/groups/41/agent-model-grants/9' && init.method === 'PUT') {
      grants = [{ id: 3, agent_id: 9, connection_id: 5, model_slug: 'example-model',
        budget_tokens: 4096, target_available: true, executable: false }];
      return response(grants[0]);
    }
    if (init.method === 'DELETE') return new Response(null, { status: 204 });
    return response({ detail: 'unexpected' }, 500);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); setActiveWorkspaceId(null); useAuth.setState({ currentUser: null }); });

describe('群模型连接的两个授权步骤', () => {
  it('密钥提交后立即清空输入，接口与页面只显示脱敏状态', async () => {
    render(<GroupModelConnection group={group} ownedAgents={ownedAgents} grantableAgentIds={[9]} canManage={false} chatGrantKey="9:1" />);
    const input = await screen.findByLabelText('API Key') as HTMLInputElement;
    fireEvent.change(input, { target: { value: 'sk-test-secret-value' } });
    fireEvent.click(screen.getByRole('button', { name: '加密保存连接' }));
    await waitFor(() => expect(input.value).toBe(''));
    expect(await screen.findByText('OpenAI 连接 #5')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/group-model-connections', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ provider: 'openai', api_key: 'sk-test-secret-value' }),
    }));
    expect(screen.queryByText(/sk-test-secret-value/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/执行通道待验/).length).toBeGreaterThan(0);
  });

  it('仅列拥有的群 Agent，固定模型和预算单独授权', async () => {
    connections = [{ id: 5, provider: 'openai', status: 'catalog_verified', version: 1,
      has_credential: true, verified_at: null, executable: false }];
    render(<GroupModelConnection group={group} ownedAgents={ownedAgents} grantableAgentIds={[9]} canManage={false} chatGrantKey="9:1" />);
    fireEvent.change(await screen.findByLabelText('我的群 Agent'), { target: { value: '9' } });
    fireEvent.change(screen.getByLabelText('我的连接'), { target: { value: '5' } });
    fireEvent.change(screen.getByLabelText('固定模型'), { target: { value: 'example-model' } });
    fireEvent.click(screen.getByRole('button', { name: '验证模型并授权' }));
    await screen.findByText('授权有效');
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/agent-model-grants/9', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ connection_id: 5, model_slug: 'example-model', budget_tokens: 4096 }),
    }));
    expect(screen.getAllByText(/执行通道待验/).length).toBeGreaterThan(0);
  });

  it('凭据保存失败不回显错误体中的秘密，输入已清空', async () => {
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (init.method === 'POST') return response({ detail: 'sk-test-secret-value' }, 400);
      return url.endsWith('agent-model-grants') ? response({ items: [] }) : response({ items: [] });
    });
    render(<GroupModelConnection group={group} ownedAgents={ownedAgents} grantableAgentIds={[9]} canManage={false} chatGrantKey="9:1" />);
    const input = await screen.findByLabelText('API Key') as HTMLInputElement;
    fireEvent.change(input, { target: { value: 'sk-test-secret-value' } });
    fireEvent.click(screen.getByRole('button', { name: '加密保存连接' }));
    await screen.findByRole('alert');
    expect(input.value).toBe('');
    expect(screen.queryByText(/sk-test-secret-value/)).not.toBeInTheDocument();
  });

  it('通过当前连接读取账号模型目录，切换连接时清除旧目录', async () => {
    connections = [{ id: 5, provider: 'openai', status: 'unverified', version: 1,
      has_credential: true, verified_at: null, executable: false },
    { id: 6, provider: 'openai', status: 'unverified', version: 1,
      has_credential: true, verified_at: null, executable: false }];
    const previous = fetchMock.getMockImplementation();
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/group-model-connections/5/models')
        return response({ connection_id: 5, connection_version: 1, models: ['example-model'], executable: false });
      return previous!(url, init);
    });
    render(<GroupModelConnection group={group} ownedAgents={ownedAgents} grantableAgentIds={[9]} canManage={false} chatGrantKey="9:1" />);
    const picker = await screen.findByLabelText('我的连接');
    fireEvent.change(picker, { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: '获取此连接的模型目录' }));
    expect(await screen.findByText(/目录中有 1 个模型/)).toBeInTheDocument();
    expect(document.querySelector('#group-model-options-41 option')?.getAttribute('value')).toBe('example-model');
    fireEvent.change(picker, { target: { value: '6' } });
    expect(screen.queryByText(/目录中有 1 个模型/)).not.toBeInTheDocument();
  });

  it('群管理员可撤销他人模型授权，群调用授权变化会刷新可用状态', async () => {
    grants = [{ id: 3, agent_id: 88, connection_id: 5, model_slug: 'example-model',
      budget_tokens: 4096, target_available: true, executable: false }];
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const { rerender } = render(<GroupModelConnection group={group} ownedAgents={[]} grantableAgentIds={[]} canManage
      chatGrantKey="88:1" />);
    expect(await screen.findByText('授权有效')).toBeInTheDocument();
    grants = [{ id: 3, agent_id: 88, connection_id: 5, model_slug: 'example-model',
      budget_tokens: 4096, target_available: false, executable: false }];
    rerender(<GroupModelConnection group={group} ownedAgents={[]} grantableAgentIds={[]} canManage chatGrantKey="" />);
    expect(await screen.findByText('授权失效')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '撤销模型授权' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/chat/groups/41/agent-model-grants/88', expect.objectContaining({ method: 'DELETE' })));
  });

  it('切换连接会取消旧目录加载状态，迟到目录不能污染新连接', async () => {
    connections = [5, 6].map(id => ({ id, provider: 'openai', status: 'unverified',
      version: 1, has_credential: true, verified_at: null, executable: false }));
    let resolveOld!: (value: Response) => void;
    const old = new Promise<Response>(resolve => { resolveOld = resolve; });
    const previous = fetchMock.getMockImplementation();
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/group-model-connections/5/models') return old;
      return previous!(url, init);
    });
    render(<GroupModelConnection group={group} ownedAgents={ownedAgents} grantableAgentIds={[9]} canManage={false} chatGrantKey="9:1" />);
    const picker = await screen.findByLabelText('我的连接');
    fireEvent.change(picker, { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: '获取此连接的模型目录' }));
    expect(screen.getByRole('button', { name: '读取目录中…' })).toBeDisabled();
    fireEvent.change(picker, { target: { value: '6' } });
    expect(screen.getByRole('button', { name: '获取此连接的模型目录' })).toBeEnabled();
    resolveOld(response({ connection_id: 5, models: ['stale-model'] }));
    await waitFor(() => expect(document.querySelector('#group-model-options-41 option')).toBeNull());
  });

  it('撤销群调用后，拥有者仍能撤销旧模型授权，但不能新授权', async () => {
    grants = [{ id: 3, agent_id: 9, connection_id: 5, model_slug: 'example-model',
      budget_tokens: 4096, target_available: false, executable: false }];
    render(<GroupModelConnection group={group} ownedAgents={ownedAgents} grantableAgentIds={[]}
      canManage={false} chatGrantKey="" />);
    expect(await screen.findByText('授权失效')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '撤销模型授权' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '我的 Agent' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '验证模型并授权' })).toBeDisabled();
  });
});
