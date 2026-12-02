import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import TaskDetail from '../pages/TaskDetail';
import { useAuth } from '../stores/auth';
import { useAgents } from '../stores/agents';

afterEach(() => vi.unstubAllGlobals());

describe('task revision optimistic updates', () => {
  it('sends the displayed revision with task edits, triage, and status changes', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    let task: Record<string, any> = {
      id: 5, title: '初始任务', description: '', creator_id: 'alice', status: 'backlog',
      triage_state: 'needs_triage', revision: 7,
    };
    const writes: { url: string; method?: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      writes.push({ url, method, body });
      if (url === '/api/tasks/5' && method === 'PUT') task = { ...task, ...body, revision: task.revision + 1 };
      if (url === '/api/tasks/5/status' || url === '/api/tasks/5/triage') task = { ...task, revision: task.revision + 1 };
      const data = url === '/api/tasks/5' ? { task: { ...task } }
        : url.endsWith('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : { ok: true, task: { ...task } };
      return { ok: true, status: 200, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await screen.findByText('初始任务');
    fireEvent.click(screen.getByRole('button', { name: '编辑任务' }));
    fireEvent.change(screen.getByLabelText('任务标题'), { target: { value: '更新后的任务' } });
    fireEvent.click(screen.getByRole('button', { name: '保存任务' }));
    await waitFor(() => expect(writes.some((write) => write.method === 'PUT' && write.body?.title === '更新后的任务')).toBe(true));
    expect(writes.find((write) => write.method === 'PUT' && write.body?.title === '更新后的任务')?.body)
      .toMatchObject({ expected_revision: 7 });

    fireEvent.click(screen.getByRole('button', { name: /待受理/ }));
    await waitFor(() => expect(writes.some((write) => write.url.endsWith('/triage'))).toBe(true));
    expect(writes.find((write) => write.url.endsWith('/triage'))?.body).toMatchObject({ expected_revision: 8 });

    fireEvent.click(screen.getByRole('button', { name: '待开始' }));
    fireEvent.change(await screen.findByLabelText('更新状态'), { target: { value: 'todo' } });
    await waitFor(() => expect(writes.some((write) => write.url.endsWith('/status'))).toBe(true));
    expect(writes.find((write) => write.url.endsWith('/status'))?.body).toMatchObject({ status: 'todo', expected_revision: 9 });
  });

  it('refreshes the current task after a revision conflict and offers an explicit reload action', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    let detailReads = 0;
    const writes: any[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/tasks/5' && init?.method === 'PUT') {
        writes.push(JSON.parse(String(init.body)));
        return { ok: false, status: 409, json: async () => ({ detail: '任务已被其他操作更新，请刷新后重试' }) } as Response;
      }
      const data = url === '/api/tasks/5'
        ? { task: { id: 5, title: ++detailReads === 1 ? '旧快照' : '其他成员的新版本', description: '', creator_id: 'alice', status: 'todo', revision: detailReads === 1 ? 3 : 4 } }
        : url.endsWith('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : { events: [], total: 0 };
      return { ok: true, status: 200, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await screen.findByText('旧快照');
    fireEvent.click(screen.getByRole('button', { name: '编辑任务' }));
    fireEvent.change(screen.getByLabelText('任务标题'), { target: { value: '我的旧编辑' } });
    fireEvent.click(screen.getByRole('button', { name: '保存任务' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('已加载最新内容');
    expect(await screen.findByText('其他成员的新版本')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '重新加载任务' })).toBeInTheDocument();
    expect(writes).toEqual([{ title: '我的旧编辑', description: '', expected_revision: 3 }]);

    fireEvent.click(screen.getByRole('button', { name: '重新加载任务' }));
    await waitFor(() => expect(screen.queryByLabelText('任务标题')).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '编辑任务' }));
    expect(await screen.findByLabelText('任务标题')).toHaveValue('其他成员的新版本');
  });

  it('shows and writes the canonical five-level priority while preserving the numeric field', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    let task: Record<string, any> = {
      id: 5, title: '优先级任务', creator_id: 'alice', status: 'todo',
      priority: 50, priority_level: 'none', revision: 7,
    };
    const writes: any[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (url === '/api/tasks/5' && init?.method === 'PUT') {
        writes.push(body);
        task = { ...task, ...body, priority: 100, priority_level: 'urgent', revision: 8 };
      }
      const data = url === '/api/tasks/5' ? { task: { ...task } }
        : url.endsWith('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : { events: [], total: 0 };
      return { ok: true, status: 200, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '无优先级' }));
    const select = screen.getByLabelText('设置优先级') as HTMLSelectElement;
    expect(Array.from(select.options).map((option) => option.value))
      .toEqual(['urgent', 'high', 'medium', 'low', 'none']);
    fireEvent.change(select, { target: { value: 'urgent' } });
    await waitFor(() => expect(writes).toEqual([{ priority_level: 'urgent', expected_revision: 7 }]));
    expect(await screen.findByRole('button', { name: '紧急' })).toBeInTheDocument();
    expect(task.priority).toBe(100);
  });
});
