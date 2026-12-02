import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectDetail from '../pages/ProjectDetail';

const state = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock('../stores/projects', () => ({ useProjects: () => ({
  projects: [{ id: 1, name: '未分配项目', owner_id: 'alice', lead_kind: null, lead_id: null,
    lead_name: '未设置', agent_id: null, orchestration_id: null, created_at: '2026-11-14T00:00:00' }],
  fetchProjects: state.refresh,
}) }));
vi.mock('../stores/agents', () => ({ useAgents: () => ({
  agents: [{ id: 7, name: '执行 Agent', runtime: 'hermes' }], fetchAgents: vi.fn(),
}) }));
vi.mock('../components/ChatWindow', () => ({ default: ({ messages }: any) => <div>{messages.map((message: any) => <p key={message.id}>{message.content}</p>)}</div> }));
vi.mock('../components/EntityBreakdownPanel', () => ({ default: () => null }));

afterEach(() => { vi.unstubAllGlobals(); state.refresh.mockReset(); });

describe('项目详情分配', () => {
  it('未绑定 Agent 的项目可以选择对话对象并恢复自己的项目历史', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url.startsWith('/api/chat/conversations?') ? [{ id: 101, channel_type: 'web', agent_id: 7, project_id: 1 }]
        : url === '/api/chat/101/messages' ? [{ id: 5, role: 'user', content: '自己的项目历史' }]
        : url === '/api/auth/list' ? { users: [] } : url === '/api/teams' ? { teams: [] } : { squads: [] };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '对话' }));
    fireEvent.change(screen.getByLabelText('项目对话 Agent'), { target: { value: '7' } });
    expect(await screen.findByText('自己的项目历史')).toBeInTheDocument();
  });
  it('未绑定项目可以选择用户负责人和默认 Agent 并保存', async () => {
    const requests: { url: string; method: string; body: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      requests.push({ url, method: init?.method || 'GET', body: init?.body ? JSON.parse(String(init.body)) : null });
      const data = url === '/api/auth/list' ? { users: [{ id: 'alice', name: 'Alice' }] }
        : url === '/api/teams' ? { teams: [] } : url === '/api/squads' ? { squads: [] } : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: '设置负责人 / Agent' }));
    await waitFor(() => expect(screen.getByRole('option', { name: 'Alice' })).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText('选择项目负责人'), { target: { value: 'member:alice' } });
    fireEvent.change(screen.getByLabelText('选择默认执行 Agent'), { target: { value: '7' } });
    fireEvent.click(screen.getByRole('button', { name: '保存分配' }));
    await waitFor(() => expect(requests.some((request) => request.url === '/api/projects/1' && request.method === 'PUT'
      && request.body.lead_kind === 'member' && request.body.lead_id === 'alice' && request.body.agent_id === 7)).toBe(true));
  });
});
