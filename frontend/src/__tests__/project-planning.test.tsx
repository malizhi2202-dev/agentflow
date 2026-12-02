import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectDetail from '../pages/ProjectDetail';
import { flushImmediateEffects } from './flush-immediate-effects';

vi.mock('../stores/projects', () => ({
  useProjects: () => ({
    projects: [{ id: 1, name: '发布项目', owner_id: 'alice', status: 'running',
      planning_status: 'planned', priority: 'medium', description: '发布准备', icon: '🚀',
      start_date: '2026-03-01', due_date: '2026-03-31', created_at: '2026-02-01T00:00:00' }],
    fetchProjects: vi.fn(),
  }),
}));
vi.mock('../stores/agents', () => ({ useAgents: () => ({ agents: [], fetchAgents: vi.fn() }) }));
vi.mock('../stores/auth', () => ({ useAuth: (selector: (state: any) => unknown) => selector({ currentUser: { id: 'alice', role: 'member' } }) }));
vi.mock('../stores/runtimes', () => ({ useRuntimes: () => ({
  registry: [], executors: [], fetchRegistry: vi.fn(), fetchExecutors: vi.fn(),
}) }));
vi.mock('../stores/workflows', () => ({ useWorkflows: () => ({ workflows: [], fetchWorkflows: vi.fn() }) }));
vi.mock('../stores/metrics', () => ({ useMetrics: () => ({ data: {}, fetchMetrics: vi.fn() }) }));
vi.mock('../components/ChatWindow', () => ({ default: () => <div /> }));
vi.mock('../components/EntityBreakdownPanel', () => ({ default: () => <div /> }));

afterEach(() => vi.unstubAllGlobals());

describe('Project planning fields', () => {
  it('edits planning metadata while sending no change to runtime status', async () => {
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url === '/api/projects/1' && options?.method === 'PUT') {
        return { ok: true, status: 200, json: async () => ({ planning_status: 'paused' }) };
      }
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], teams: [], squads: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    await flushImmediateEffects(fetchMock);

    expect(screen.getByText('运行状态')).toBeInTheDocument();
    expect(screen.getByText('running')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '编辑规划' }));
    fireEvent.change(screen.getByLabelText('规划状态'), { target: { value: 'paused' } });
    fireEvent.change(screen.getByLabelText('项目优先级'), { target: { value: 'urgent' } });
    fireEvent.change(screen.getByLabelText('项目描述'), { target: { value: '暂停发布，等待审批' } });
    fireEvent.change(screen.getByLabelText('项目图标'), { target: { value: '⏸️' } });
    fireEvent.change(screen.getByLabelText('项目开始日期'), { target: { value: '2026-03-04' } });
    fireEvent.change(screen.getByLabelText('项目截止日期'), { target: { value: '2026-04-01' } });
    fireEvent.click(screen.getByRole('button', { name: '保存规划' }));

    await waitFor(() => expect(screen.queryByRole('button', { name: '保存规划' })).not.toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1', expect.objectContaining({
      method: 'PUT',
      body: JSON.stringify({ planning_status: 'paused', priority: 'urgent',
        description: '暂停发布，等待审批', icon: '⏸️',
        start_date: '2026-03-04', due_date: '2026-04-01' }),
    }));
  });
});
