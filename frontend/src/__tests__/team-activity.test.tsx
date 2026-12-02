import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import TeamActivity from '../components/team/TeamActivity';

beforeEach(() => vi.clearAllMocks());
describe('团队成员活动', () => {
  it('分页读取成员状态，活动任务可进入详情，领导者评估有独立记录', async () => {
    const opened = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (input: string) => {
      const url = new URL(input, 'http://localhost');
      const body = url.pathname.endsWith('/activity')
        ? { events: [{ id: 9, run_id: 'r1', type: 'team_leader_evaluated', data: { task_id: 45, agent_id: 7, outcome: 'no_action', reason: '等待需求确认' } }], total: 1 }
        : { members: [{ member_type: 'agent', member_id: '7', status: 'working', active_issues: [{ issue_id: 45, identifier: 'TASK-45', title: '设计方案', issue_status: 'in_progress' }], last_active_at: '2026-11-17T00:00:00Z' }], total: 22 };
      return new Response(JSON.stringify(body), { status: 200 });
    }));
    render(<TeamActivity teamRef="core" names={{ 'agent:7': '设计助手' }} onOpenTask={opened} />);
    expect(await screen.findByText('执行中')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /TASK-45.*设计方案/ }));
    expect(opened).toHaveBeenCalledWith(45);
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('offset=20'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '领导者评估' }));
    expect(await screen.findByText('无需行动')).toBeInTheDocument();
    expect(screen.getByText('等待需求确认')).toBeInTheDocument();
  });
  it('接口错误可见', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: '不可访问' }), { status: 404 })));
    render(<TeamActivity teamRef="core" names={{}} onOpenTask={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('不可访问');
  });
});
