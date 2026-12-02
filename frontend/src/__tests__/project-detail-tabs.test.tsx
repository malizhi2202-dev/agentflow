import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectDetail from '../pages/ProjectDetail';
import { flushImmediateEffects } from './flush-immediate-effects';

const spies = vi.hoisted(() => ({ fetchMetrics: vi.fn(), fetchRegistry: vi.fn(), fetchExecutors: vi.fn(), fetchProjects: vi.fn(),
  runtimeCapabilities: ['task_execute_v1', 'local_directory_v1', 'local_directory_worktree_v1'] }));

vi.mock('../stores/projects', () => ({
  useProjects: () => ({
    projects: [{ id: 1, name: '示例项目', status: 'pending', owner_id: 'alice', agent_id: 7,
      orchestration_id: null, memory_space: { id: 3, project_id: 1, owner_id: 'alice', name: '示例空间', visibility: 'private' },
      parsed_summary: '需要完成一次发布验证', created_at: '2026-10-28T00:00:00' }],
    fetchProjects: spies.fetchProjects, executeProject: vi.fn(), stopProject: vi.fn(),
  }),
}));
vi.mock('../stores/agents', () => ({
  useAgents: () => ({ agents: [{ id: 7, name: '发布 Agent', model_name: 'test', runtime: 'hermes', workflow_ids: [] }], fetchAgents: vi.fn() }),
}));
vi.mock('../stores/auth', () => ({ useAuth: (selector: (state: any) => unknown) => selector({ currentUser: { id: 'alice', role: 'member' } }) }));
vi.mock('../stores/runtimes', () => ({ useRuntimes: () => ({
  registry: [{ id: 1, executor_id: 'exec-a', status: 'online', task_execution_ready: true,
    capabilities: spies.runtimeCapabilities }],
  executors: [{ id: 'exec-a', name: '开发机 A', revoked: false }],
  fetchRegistry: spies.fetchRegistry, fetchExecutors: spies.fetchExecutors,
}) }));
vi.mock('../stores/workflows', () => ({ useWorkflows: () => ({ workflows: [], fetchWorkflows: vi.fn() }) }));
vi.mock('../stores/metrics', () => ({
  useMetrics: () => ({ data: {}, fetchMetrics: spies.fetchMetrics }),
}));
vi.mock('../components/ChatWindow', () => ({ default: () => <div data-testid="project-chat-window" /> }));
vi.mock('../components/EntityBreakdownPanel', () => ({ default: () => <div data-testid="entity-breakdown" /> }));

afterEach(() => {
  vi.unstubAllGlobals();
  spies.fetchProjects.mockClear();
  spies.fetchMetrics.mockClear();
  spies.runtimeCapabilities.splice(0, spies.runtimeCapabilities.length,
    'task_execute_v1', 'local_directory_v1', 'local_directory_worktree_v1');
});

describe('ProjectDetail tabs', () => {
  it('项目更新事件到达后会重新读取详情使用的项目数据', async () => {
    const listeners = new Map<string, EventListener>();
    const source = {
      addEventListener: vi.fn((type: string, listener: EventListener) => listeners.set(type, listener)),
      close: vi.fn(),
    };
    const EventSourceMock = vi.fn(() => source) as any;
    vi.stubGlobal('EventSource', EventSourceMock);
    const resourceFetch = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url === '/api/watch/cursor') return { ok: true, json: async () => ({ cursor: 5 }) };
      if (url.endsWith('/resources')) {
        resourceFetch();
        return { ok: true, json: async () => ({ resources: [] }) };
      }
      return { ok: true, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    }));

    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    await waitFor(() => expect(EventSourceMock).toHaveBeenCalledWith('/api/watch?since=5&max_polls=600'));
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await waitFor(() => expect(resourceFetch).toHaveBeenCalledTimes(1));
    const callsAfterConnection = spies.fetchProjects.mock.calls.length;
    await act(async () => {
      listeners.get('project:updated')?.({ data: '{"project_id":1}', lastEventId: '6' } as MessageEvent);
    });
    expect(spies.fetchProjects).toHaveBeenCalledTimes(callsAfterConnection + 1);
    await waitFor(() => expect(resourceFetch).toHaveBeenCalledTimes(2));
  });

  it('支持键盘切换，聊天面板保持挂载且分区切换不触发额外指标请求', async () => {
    const fetchMock = vi.fn(async (url: string) => { void url; return { ok: true, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) }; });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    await flushImmediateEffects(fetchMock);

    const tabs = screen.getByRole('tablist', { name: '项目详情分区' });
    expect(tabs).toBeInTheDocument();
    const overview = screen.getByRole('tab', { name: '概览' });
    fireEvent.keyDown(overview, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '项目任务' })).toHaveAttribute('aria-selected', 'true');
    fireEvent.keyDown(screen.getByRole('tab', { name: '项目任务' }), { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '代码资源' })).toHaveAttribute('aria-selected', 'true');
    await flushImmediateEffects(fetchMock);
    fireEvent.keyDown(screen.getByRole('tab', { name: '代码资源' }), { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '成员' })).toHaveAttribute('aria-selected', 'true');
    await flushImmediateEffects(fetchMock);
    fireEvent.keyDown(screen.getByRole('tab', { name: '成员' }), { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '记忆空间' })).toHaveAttribute('aria-selected', 'true');
    fireEvent.keyDown(screen.getByRole('tab', { name: '记忆空间' }), { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '对话' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('project-chat-window')).toBeInTheDocument();

    fireEvent.keyDown(screen.getByRole('tab', { name: '对话' }), { key: 'End' });
    await flushImmediateEffects(fetchMock);
    expect(screen.getByRole('tab', { name: '历史' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('project-chat-window')).toBeInTheDocument();
    expect(spies.fetchMetrics).not.toHaveBeenCalled();
  });

  it('Agent 详情数据在离开后再进入时只读取一次', async () => {
    const fetchMock = vi.fn(async (url: string) => { void url; return { ok: true, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) }; });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);

    fireEvent.click(screen.getByRole('tab', { name: 'Agent' }));
    fireEvent.click(screen.getByRole('tab', { name: '概览' }));
    fireEvent.click(screen.getByRole('tab', { name: 'Agent' }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/metrics/project/1/breakdown'))).toHaveLength(1);
      expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/metrics/sessions'))).toHaveLength(1);
    });
  });

  it('项目代码资源分区允许拥有者关联仓库并显示服务端返回的资源', async () => {
    const repo = { id: 12, project_id: 1, type: 'github_repo', url: 'https://github.com/example/repo.git',
      ref: 'main', default_branch_hint: '', label: 'Web 应用', position: 0, created_by: 'alice', created_at: null };
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith('/resources') && options?.method === 'POST') {
        return { ok: true, status: 201, json: async () => ({ resource: repo }) };
      }
      if (url.endsWith('/resources')) return { ok: true, status: 200, json: async () => ({ resources: [] }) };
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await screen.findByRole('heading', { name: '项目代码资源' });
    fireEvent.change(screen.getByLabelText('资源显示名称'), { target: { value: 'Web 应用' } });
    fireEvent.change(screen.getByLabelText('项目仓库 URL'), { target: { value: repo.url } });
    fireEvent.change(screen.getByLabelText('仓库 ref'), { target: { value: 'main' } });
    fireEvent.click(screen.getByRole('button', { name: '关联仓库' }));
    expect(await screen.findByRole('link', { name: repo.url })).toHaveAttribute('href', repo.url);
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1/resources', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ type: 'github_repo', url: repo.url, ref: 'main', default_branch_hint: '', label: 'Web 应用' }),
    }));
  });

  it('Git resource layout keeps the URL readable and separates it from actions', async () => {
    const repo = { id: 32, project_id: 1, type: 'github_repo',
      url: 'https://github.com/example/very-long-organization-name/large-repository-name.git',
      ref: 'main', default_branch_hint: '', label: '主应用仓库', position: 0,
      created_by: 'alice', created_at: null };
    const fetchMock = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ resources: [repo] }) }));
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));

    const panel = await screen.findByRole('tabpanel', { name: '代码资源' });
    expect(panel).toHaveStyle({ maxWidth: 'none' });
    const list = panel.querySelector('.project-resource-list');
    expect(list).toHaveClass('project-resource-list');
    const card = panel.querySelector('[data-testid="project-resource-card-32"]');
    expect(card).not.toBeNull();
    const link = screen.getByRole('link', { name: repo.url });
    expect(card?.querySelector('.project-resource-details')).toContainElement(link);
    expect(card?.querySelector('.project-resource-actions')).not.toContainElement(link);
  });

  it('资源列表显示名称并允许修改标签和顺序', async () => {
    const repo = { id: 12, project_id: 1, type: 'github_repo', url: 'https://github.com/example/repo.git',
      ref: 'main', default_branch_hint: '', label: 'Backend', position: 0, created_by: 'alice', created_at: null };
    const updated = { ...repo, label: 'Web client', position: 2 };
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith('/resources/12') && options?.method === 'PUT') {
        return { ok: true, status: 200, json: async () => ({ resource: updated }) };
      }
      if (url.endsWith('/resources')) return { ok: true, status: 200, json: async () => ({ resources: [repo] }) };
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await screen.findByRole('heading', { name: '项目代码资源' });
    expect(await screen.findByText('Backend')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '编辑名称与顺序' }));
    fireEvent.change(screen.getByLabelText('资源名称'), { target: { value: 'Web client' } });
    fireEvent.change(screen.getByLabelText('显示顺序'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: '保存资源显示设置' }));
    expect(await screen.findByText('Web client')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1/resources/12', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ label: 'Web client', position: 2 }),
    }));
  });

  it('项目拥有者可在详情页编辑 Git 仓库 URL 并保存', async () => {
    const original = { id: 15, project_id: 1, type: 'github_repo', url: 'https://github.com/example/old.git',
      ref: 'main', default_branch_hint: 'main', label: 'Service', position: 0,
      created_by: 'alice', created_at: null };
    const updated = { ...original, url: 'https://github.com/example/new.git' };
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith('/resources/15') && options?.method === 'PUT') {
        return { ok: true, status: 200, json: async () => ({ resource: updated }) };
      }
      if (url.endsWith('/resources')) return { ok: true, status: 200, json: async () => ({ resources: [original] }) };
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await screen.findByRole('heading', { name: '项目代码资源' });
    fireEvent.click(await screen.findByRole('button', { name: '编辑 Git 仓库' }));
    expect(screen.getByLabelText('项目仓库 URL')).toHaveValue(original.url);
    fireEvent.change(screen.getByLabelText('项目仓库 URL'), { target: { value: updated.url } });
    fireEvent.click(screen.getByRole('button', { name: '保存仓库' }));
    expect(await screen.findByRole('link', { name: updated.url })).toHaveAttribute('href', updated.url);
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1/resources/15', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ url: updated.url, ref: 'main', default_branch_hint: 'main', label: 'Service' }),
    }));
  });

  it('项目代码资源可绑定执行器本地目录并选择执行模式', async () => {
    const local = { id: 13, project_id: 1, type: 'local_directory', url: '/home/alice/work/service',
      executor_id: 'exec-a', execution_mode: 'worktree', path_configured: true,
      ref: '', default_branch_hint: '', created_by: 'alice', created_at: null };
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith('/resources') && options?.method === 'POST') {
        return { ok: true, status: 201, json: async () => ({ resource: local }) };
      }
      if (url.endsWith('/resources')) return { ok: true, status: 200, json: async () => ({ resources: [] }) };
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await screen.findByRole('heading', { name: '项目代码资源' });
    fireEvent.change(screen.getByLabelText('项目资源类型'), { target: { value: 'local_directory' } });
    fireEvent.change(screen.getByLabelText('本地目录执行器'), { target: { value: 'exec-a' } });
    fireEvent.change(screen.getByLabelText('执行器本地目录'), { target: { value: local.url } });
    fireEvent.change(screen.getByLabelText('本地目录执行方式'), { target: { value: 'worktree' } });
    fireEvent.click(screen.getByRole('button', { name: '绑定本机目录' }));
    expect(await screen.findByText(local.url)).toBeInTheDocument();
    expect(screen.getByText('执行器 · 开发机 A')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1/resources', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ type: 'local_directory', local_path: local.url,
        executor_id: 'exec-a', execution_mode: 'worktree', label: null }),
    }));
  });

  it('旧执行器未声明本地目录能力时不显示为可绑定选项', async () => {
    spies.runtimeCapabilities.splice(0, spies.runtimeCapabilities.length, 'task_execute_v1');
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) }));
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await screen.findByRole('heading', { name: '项目代码资源' });
    fireEvent.change(screen.getByLabelText('项目资源类型'), { target: { value: 'local_directory' } });
    expect(screen.getByLabelText('本地目录执行器').querySelectorAll('option')).toHaveLength(1);
    expect(screen.getByLabelText('本地目录执行方式').querySelector('option[value="worktree"]'))
      .toBeDisabled();
  });

  it('项目拥有者可以编辑已绑定本机目录的路径', async () => {
    const original = { id: 14, project_id: 1, type: 'local_directory', url: '/home/alice/old',
      executor_id: 'exec-a', execution_mode: 'in_place', path_configured: true,
      ref: '', default_branch_hint: '', created_by: 'alice', created_at: null };
    const updated = { ...original, url: '/home/alice/new' };
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith('/resources/14') && options?.method === 'PUT') {
        return { ok: true, status: 200, json: async () => ({ resource: updated }) };
      }
      if (url.endsWith('/resources')) return { ok: true, status: 200, json: async () => ({ resources: [original] }) };
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '代码资源' }));
    await screen.findByRole('heading', { name: '项目代码资源' });
    fireEvent.click(await screen.findByRole('button', { name: '编辑本机目录' }));
    expect(screen.getByLabelText('执行器本地目录')).toHaveValue(original.url);
    fireEvent.change(screen.getByLabelText('执行器本地目录'), { target: { value: updated.url } });
    fireEvent.click(screen.getByRole('button', { name: '保存本机目录' }));
    expect(await screen.findByText(updated.url)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1/resources/14', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ type: 'local_directory', local_path: updated.url,
        executor_id: 'exec-a', execution_mode: 'in_place' }),
    }));
  });

  it('项目可关联可见场景、提交 JSON 输入并查看运行结果', async () => {
    const scene = { id: 23, name: '发布检查', status: 'draft', agent_count: 2, priority: 50,
      visibility: 'public', owner_id: 'bob' };
    const run = { id: 81, scene_id: 23, status: 'succeeded', output: '发布检查完成',
      node_outputs: { reviewer: '通过' }, started_at: '2026-11-20T00:00:00' };
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url === '/api/orchestration') return { ok: true, status: 200, json: async () => [scene] };
      if (url === '/api/projects/1/members?limit=1&offset=0') {
        return { ok: true, status: 200, json: async () => ({ owner: { id: 'alice' }, members: [], total: 0 }) };
      }
      if (url === '/api/projects/1' && options?.method === 'PUT') {
        return { ok: true, status: 200, json: async () => ({ orchestration_id: 23 }) };
      }
      if (url === '/api/projects/1/invoke-scene' && options?.method === 'POST') {
        return { ok: true, status: 200, json: async () => ({ ok: true, ...run }) };
      }
      if (url === '/api/orchestration/23/runs?limit=10&offset=0') {
        return { ok: true, status: 200, json: async () => ({ runs: [run], total: 1 }) };
      }
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '场景' }));

    const scenePicker = await screen.findByLabelText('项目关联场景');
    fireEvent.change(scenePicker, { target: { value: '23' } });
    fireEvent.click(screen.getByRole('button', { name: '保存场景关联' }));
    await screen.findByRole('button', { name: '运行场景' });
    const input = screen.getByLabelText('场景输入 JSON');
    fireEvent.change(input, { target: { value: '{"request":"检查发布计划"}' } });
    fireEvent.click(screen.getByRole('button', { name: '运行场景' }));

    expect(await screen.findByText('发布检查完成')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ orchestration_id: 23 }),
    }));
    expect(fetchMock).toHaveBeenCalledWith('/api/projects/1/invoke-scene', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ input: { request: '检查发布计划' } }),
    }));
  });

  it('项目任务由服务端按状态和搜索条件分页，并使用服务端总数', async () => {
    const makeTask = (id: number) => ({ id, title: `任务 ${id}`, description: '', status: 'todo',
      priority: 50, assignee_kind: null, assignee_id: null, due_date: null, updated_at: null });
    const requests: URL[] = [];
    const lastRequest = () => requests[requests.length - 1];
    const fetchMock = vi.fn(async (input: string) => {
      if (input.startsWith('/api/tasks?')) {
        const url = new URL(input, 'http://localhost');
        requests.push(url);
        const offset = Number(url.searchParams.get('offset') || 0);
        const tasks = url.searchParams.has('q')
          ? [{ ...makeTask(offset + 1), match_source: 'comment',
            matched_comment_snippet: '讨论中提到发布窗口周三' }]
          : Array.from({ length: 10 }, (_, i) => makeTask(offset + i + 1));
        return { ok: true, status: 200, json: async () => ({ tasks, total: 25 }) };
      }
      return { ok: true, status: 200, json: async () => ({ sessions: [], users: [], members: [], total: 0 }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);
    fireEvent.click(screen.getByRole('tab', { name: '项目任务' }));
    await screen.findByRole('button', { name: '打开任务 任务 1' });
    await waitFor(() => expect(lastRequest()?.searchParams.get('limit')).toBe('10'));
    expect(lastRequest()?.searchParams.get('project_id')).toBe('1');
    expect(lastRequest()?.searchParams.get('offset')).toBe('0');
    expect(screen.getByText('符合条件 25 项')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await screen.findByRole('button', { name: '打开任务 任务 11' });
    expect(lastRequest()?.searchParams.get('offset')).toBe('10');

    fireEvent.change(screen.getByLabelText('搜索项目任务'), { target: { value: '发布' } });
    await waitFor(() => expect(lastRequest()?.searchParams.get('q')).toBe('发布'));
    expect(lastRequest()?.searchParams.get('offset')).toBe('0');
    expect(await screen.findByText('命中讨论')).toBeInTheDocument();
    expect(screen.getByText('讨论中提到发布窗口周三')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('按状态筛选任务'), { target: { value: 'in_progress' } });
    await waitFor(() => expect(lastRequest()?.searchParams.get('status')).toBe('in_progress'));
  });
});
