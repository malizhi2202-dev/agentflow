import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import MemoryPane from '../components/agent-detail/MemoryPane';
import { useAuth } from '../stores/auth';
import { useAgents } from '../stores/agents';

const eligibleSources = [
  { id: 11, owner_id: 'alice', visibility: 'private', status: 'promoted', life_status: 'active', cue: '我的工作偏好', lesson: '保持简洁' },
  { id: 12, mountable: true, visibility: 'public', cue: '公开的值班政策', lesson: '轮值安排' },
  { id: 13, owner_id: 'alice', visibility: 'private', status: 'no_entry', life_status: 'active', cue: '未通过治理的草稿', lesson: '不要挂载' },
  { id: 14, owner_id: 'alice', visibility: 'private', status: 'promoted', life_status: 'revoked', cue: '已撤销的记忆', lesson: '不要挂载' },
  { id: 15, owner_id: 'carol', visibility: 'private', status: 'promoted', life_status: 'active', cue: '他人的私有记忆', lesson: '不可挂载', mountable: false },
];

function setup({
  ownerId = 'alice', userId = 'alice', mounts = [] as any[], projectMemorySpace = null,
}: {
  ownerId?: string; userId?: string; mounts?: any[]; projectMemorySpace?: any;
} = {}) {
  useAuth.setState({ currentUser: { id: userId } as any, isAdmin: false });
  useAgents.setState({ agents: [{ id: 7, owner_id: ownerId } as any] });
  let currentMounts = [...mounts];
  const calls: { url: string; method: string; body?: any }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = String(init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: String(url), method, body });
    let response: any = { ok: true, status: 200, json: async () => ({}) };
    if (method === 'GET' && url === '/api/agents/7/memory?limit=100') response = { ok: true, status: 200, json: async () => [] };
    else if (method === 'GET' && url === '/api/agents/7/memory/channels') response = { ok: true, status: 200, json: async () => ({ channels: {} }) };
    else if (method === 'GET' && url === '/api/agents/7/memory-spaces') response = { ok: false, status: 404, json: async () => ({ detail: 'Agent 不存在' }) };
    else if (method === 'GET' && url === '/api/projects') response = { ok: true, status: 200, json: async () => ({
      projects: projectMemorySpace ? [{ id: 44, name: '公开项目', memory_space: projectMemorySpace }] : [],
    }) };
    else if (method === 'GET' && url === '/api/rsi/memories') response = { ok: true, status: 200, json: async () => ({ memories: eligibleSources }) };
    else if (method === 'GET' && url === '/api/agents/7/mounted-memories') response = { ok: true, status: 200, json: async () => currentMounts };
    else if (method === 'POST' && url === '/api/agents/7/mounted-memories') {
      const memory = eligibleSources.find((source) => source.id === body.memory_id);
      currentMounts = [{ id: 101, agent_id: 7, memory_id: body.memory_id, available: true, memory, created_at: '2026-11-18T00:00:00Z' }];
      response = { ok: true, status: 200, json: async () => currentMounts[0] };
    } else if (method === 'DELETE' && url === '/api/agents/7/mounted-memories/99') {
      currentMounts = [];
    }
    return response as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return { calls, fetchMock };
}

describe('Agent RSI 记忆挂载', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('拥有者可选择自己的或公开的已晋升活跃记忆并挂载', async () => {
    const { calls } = setup();
    render(<MemoryPane agentId={7} />);

    const select = await screen.findByRole('combobox', { name: '选择 RSI 记忆' });
    const options = within(select).getAllByRole('option').map((option) => option.textContent);
    expect(options.some((text) => text?.includes('我的工作偏好'))).toBe(true);
    expect(options.some((text) => text?.includes('公开的值班政策'))).toBe(true);
    expect(options.some((text) => text?.includes('未通过治理的草稿'))).toBe(false);
    expect(options.some((text) => text?.includes('已撤销的记忆'))).toBe(false);
    expect(options.some((text) => text?.includes('他人的私有记忆'))).toBe(false);

    fireEvent.change(select, { target: { value: '12' } });
    fireEvent.click(screen.getByRole('button', { name: '挂载 RSI 记忆' }));
    await waitFor(() => expect(calls).toContainEqual({
      url: '/api/agents/7/mounted-memories', method: 'POST', body: { memory_id: 12 },
    }));
    expect(await screen.findByText('公开的值班政策')).toBeInTheDocument();
  });

  it('非拥有者只读查看，不出现挂载或移除控件', async () => {
    setup({ userId: 'bob', ownerId: 'alice' });
    render(<MemoryPane agentId={7} />);
    await waitFor(() => expect(screen.queryByRole('combobox', { name: '选择 RSI 记忆' })).not.toBeInTheDocument());
    expect(screen.queryByRole('button', { name: '挂载 RSI 记忆' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '移除 RSI 记忆 99' })).not.toBeInTheDocument();
  });

  it('非 Agent 拥有者不读取或管理 Agent 级项目空间挂载，但保留个人 AgentMemory 入口', async () => {
    const { calls } = setup({
      userId: 'bob', ownerId: 'alice',
      projectMemorySpace: { id: 44, name: 'Bob 的公开项目空间', visibility: 'public' },
    });
    render(<MemoryPane agentId={7} />);

    expect(await screen.findByText('仅 Agent 拥有者可查看和管理项目记忆空间挂载')).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: '选择记忆空间' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '挂载' })).not.toBeInTheDocument();
    expect(screen.queryByText('Bob 的公开项目空间')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '添加记忆' })).toBeInTheDocument();
    expect(calls.some((call) => call.url === '/api/agents/7/memory-spaces' && call.method === 'GET')).toBe(false);
    expect(calls.some((call) => call.url === '/api/projects' && call.method === 'GET')).toBe(false);
  });

  it('撤权后的挂载仍显示不可用状态但不泄露来源数据，并可移除', async () => {
    const { calls } = setup({ mounts: [{
      id: 102, agent_id: 7, memory_id: 99, available: false, memory: null, created_at: '2026-11-18T00:00:00Z',
    }] });
    render(<MemoryPane agentId={7} />);
    const row = await screen.findByRole('article', { name: /不可用的 RSI 记忆/ });
    expect(within(row).getByText('来源已不可用')).toBeInTheDocument();
    expect(within(row).queryByText(/secret source cue/i)).not.toBeInTheDocument();
    fireEvent.click(within(row).getByRole('button', { name: '移除 RSI 记忆 99' }));
    await waitFor(() => expect(calls).toContainEqual({
      url: '/api/agents/7/mounted-memories/99', method: 'DELETE',
    }));
    await waitFor(() => expect(screen.getByText('尚未挂载 RSI 记忆')).toBeInTheDocument());
  });
});
