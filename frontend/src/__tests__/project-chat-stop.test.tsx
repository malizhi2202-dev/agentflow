import { afterEach, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectDetail from '../pages/ProjectDetail';
import { useAuth } from '../stores/auth';

vi.mock('../stores/projects', () => ({ useProjects: () => ({
  projects: [{ id: 1, name: '示例项目', owner_id: 'alice', agent_id: 7,
    status: 'pending', orchestration_id: null, created_at: '' }],
  fetchProjects: vi.fn(), executeProject: vi.fn(), stopProject: vi.fn(),
}) }));
vi.mock('../stores/agents', () => ({ useAgents: () => ({
  agents: [{ id: 7, name: '项目助手', status: 'standby', runtime: 'hermes', model_name: 'test' }],
  fetchAgents: vi.fn(),
}) }));
vi.mock('../stores/workflows', () => ({ useWorkflows: () => ({ workflows: [], fetchWorkflows: vi.fn() }) }));
vi.mock('../stores/metrics', () => ({ useMetrics: () => ({ data: {}, fetchMetrics: vi.fn() }) }));
vi.mock('../components/EntityBreakdownPanel', () => ({ default: () => null }));

afterEach(() => vi.unstubAllGlobals());

it('项目对话沿用原会话，停止排队消息并恢复输入', async () => {
  useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any });
  const calls: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method || 'GET'} ${url}`);
    const path = String(url);
    if (path.startsWith('/api/chat/conversations?')) return new Response(JSON.stringify([
      { id: 42, agent_id: 7, project_id: 1, channel_type: 'web', archived_at: null },
    ]));
    if (path.startsWith('/api/chat/42/messages')) return new Response(JSON.stringify([
      { id: 1, role: 'user', content: '待执行输入', status: 'done', created_at: '' },
      { id: 2, role: 'agent', content: '', status: 'pending', created_at: '' },
    ]));
    if (path === '/api/chat/runs/2/stop') return new Response(JSON.stringify({
      status: 'cancelled', restore_to_input: true, content: '待执行输入', removed_message_ids: [1, 2],
    }));
    return new Response(JSON.stringify({ teams: [], squads: [], users: [], sessions: [] }));
  }));
  render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
  fireEvent.click(screen.getByRole('tab', { name: '对话' }));
  fireEvent.click(await screen.findByRole('button', { name: '停止运行 2' }));
  await waitFor(() => expect(screen.getByRole('textbox', { name: '消息输入' })).toHaveValue('待执行输入'));
  expect(calls).toContain('POST /api/chat/runs/2/stop');
});
