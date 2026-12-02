import { afterEach, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import TaskDetail from '../pages/TaskDetail';
import { useAuth } from '../stores/auth';
import { useAgents } from '../stores/agents';
afterEach(() => vi.unstubAllGlobals());
it('任务侧栏显示领导者评估的结论与原因', async () => {
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
  useAgents.setState({ agents: [{ id: 7, name: '领导者' }] as any, fetchAgents: vi.fn() });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const data = url === '/api/tasks/5' ? { task: { id: 5, title: '评估任务', creator_id: 'alice', status: 'in_progress' } }
      : url.includes('/timeline?') ? { total: 1, events: [{ id: 'execution:3', type: 'execution', occurred_at: '2026-11-17T10:00:00', actor: { kind: 'agent', id: '7' }, data: { event_type: 'team_leader_evaluated', outcome: 'no_action', reason: '等待所有子任务完成' } }] }
      : url.endsWith('/runs') ? { runs: [] } : url.includes('/comments') ? { comments: [], total: 0 } : { tasks: [], total: 0 };
    return { ok: true, json: async () => data } as Response;
  }));
  render(<TaskDetail taskId={5} onBack={vi.fn()} />);
  expect(await screen.findByText('领导者评估：无需行动 · 等待所有子任务完成')).toBeInTheDocument();
});
