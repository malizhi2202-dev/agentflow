/**
 * 任务看板 P3-3 的前端验收（原型 6.20 board.html + 5 个变体）
 *
 * 断言的是「变体态真的分支了」而不是「页面渲染出来了」：
 * 1. 两轴分开显示 + 「状态标签不授予行为」+ 受理门未接入如实标注；
 * 2. 指派三轨：选小队出现「给 leader 入队 / 成员不抢单」，提交打三轨端点，失败 detail 透传；
 * 3. 标记完成（board__mark-done）：证据 label + ref 随请求发出；**空证据仍可完成**，
 *    并把后端 warning 文案显示出来（警告式，不是 400）；
 * 4. 视图过滤（board__af-109 / af-116）：需我处理 → mine+triage_state；负责人含 Agent →
 *    assignee_kind；过滤状态可见、可清、可一键清空；
 * 5. done 列表：有证据显示证据 chip，无证据显示「缺证据」警告 chip + 补证据提示。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';

import Tasks from '../pages/Tasks';
import { useAuth } from '../stores/auth';
import { useCollab } from '../stores/collab';
import { invalidateCache } from '../utils/requestDedup';

const TASK = (over: Partial<any> = {}) => ({
  id: 1, title: '修构建', description: '', status: 'in_progress',
  status_category: 'started', triage_state: 'triaged',
  assignee_kind: 'member', assignee_id: 'bob', priority: 60,
  position: 1,
  due_date: null, squad_id: null, is_leader_task: false, evidence: [],
  evidence_warned: false, originator_id: 'alice', accountable_id: 'alice',
  parent_id: null, created_at: '2026-10-24T00:00:00', updated_at: '2026-10-24T00:00:00',
  ...over,
});

type Call = { url: string; method: string; body?: any };

function mockApi(routes: Record<string, { status?: number; body: any }>) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: String(url), method, body });
    const key = `${method} ${String(url).split('?')[0]}`;
    const hit = routes[key] ?? (key === 'GET /api/tasks/views'
      ? { body: { views: [] } }
      : key === 'POST /api/tasks/batch'
        ? { body: { ok: true } }
      : (method === 'PUT' && /^\/api\/tasks\/\d+$/.test(String(url).split('?')[0]))
        ? { body: {} }
      : (method === 'POST' && /^\/api\/tasks\/\d+\/move$/.test(String(url).split('?')[0]))
        ? { body: { ok: true } }
      : { status: 404, body: { detail: `no mock for ${key}` } });
    let payload = hit.body;
    if (method === 'GET' && key === 'GET /api/tasks' && Array.isArray(hit.body.tasks)) {
      const params = new URL(String(url), 'http://localhost').searchParams;
      const status = params.get('status');
      const groupBy = params.get('group_by');
      const groupKey = params.get('group_key');
      let filtered = status ? hit.body.tasks.filter((task: any) => task.status === status) : [...hit.body.tasks];
      if (groupBy === 'status' && groupKey) filtered = filtered.filter((task: any) => task.status === groupKey);
      if (groupBy === 'parent' && groupKey === '__none__') filtered = filtered.filter((task: any) => task.parent_id == null);
      if (groupBy === 'parent' && groupKey && groupKey !== '__none__') filtered = filtered.filter((task: any) => String(task.parent_id) === groupKey);
      if (groupBy === 'project' && groupKey && groupKey !== '__none__') filtered = filtered.filter((task: any) => String(task.project_id) === groupKey);
      if (groupBy === 'assignee' && groupKey && groupKey !== '__none__') {
        const [kind, id] = groupKey.split(':');
        filtered = filtered.filter((task: any) => task.assignee_kind === kind && String(task.assignee_id) === id);
      }
      const total = filtered.length;
      if (params.get('sort') === 'position') {
        filtered.sort((left: any, right: any) => left.position - right.position || left.id - right.id);
      }
      const offset = Number(params.get('offset') || 0);
      const limit = Number(params.get('limit') || 25);
      payload = { ...hit.body, tasks: filtered.slice(offset, offset + limit), total };
    }
    if (method === 'PUT' && /^\/api\/tasks\/\d+$/.test(String(url).split('?')[0]) && (hit.status ?? 200) < 400) {
      const taskId = Number(String(url).split('/').pop());
      const task = routes['GET /api/tasks']?.body?.tasks?.find((candidate: any) => candidate.id === taskId);
      if (task) Object.assign(task, body);
    }
    if (method === 'POST' && /^\/api\/tasks\/\d+\/move$/.test(String(url).split('?')[0]) && (hit.status ?? 200) < 400) {
      const pathSegments = String(url).split('/');
      const taskId = Number(pathSegments[pathSegments.length - 2]);
      const tasks = routes['GET /api/tasks']?.body?.tasks as any[] | undefined;
      if (tasks) {
        const ordered = [...tasks].sort((left, right) => left.position - right.position);
        const movingIndex = ordered.findIndex((task) => task.id === taskId);
        const [moving] = ordered.splice(movingIndex, 1);
        Object.assign(moving, Object.fromEntries(Object.entries(body).filter(([key]) =>
          ['status', 'project_id', 'assignee_kind', 'assignee_id', 'parent_id'].includes(key))));
        const insertAt = body.after_id != null
          ? ordered.findIndex((task) => task.id === body.after_id)
          : body.before_id != null ? ordered.findIndex((task) => task.id === body.before_id) + 1 : ordered.length;
        if (typeof body.status === 'string') moving.status = body.status;
        ordered.splice(Math.max(0, insertAt), 0, moving);
        ordered.forEach((task, index) => { task.position = index * 10; });
      }
    }
    const res: any = {
      ok: (hit.status ?? 200) < 400,
      status: hit.status ?? 200,
      headers: new Map(),
      json: async () => payload,
      text: async () => JSON.stringify(payload),
    };
    res.clone = () => res;
    return res as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

/** 卡片按 aria-label 定位（卡片内文本断言用 textContent，避免 getByText 命中祖先）。 */
function card(title: string): HTMLElement {
  const el = document.querySelector(`[aria-label="任务 ${title}"]`);
  if (!el) throw new Error(`找不到卡片：${title}`);
  return el as HTMLElement;
}

function picker(): HTMLElement {
  const el = document.querySelector('[aria-label="指派负责人"]');
  if (!el) throw new Error('指派选择器没打开');
  return el as HTMLElement;
}

const lastTaskGet = (calls: Call[]) => [...calls].reverse().find((c) => c.method === 'GET' && c.url.startsWith('/api/tasks?'));
const lastPost = (calls: Call[], suffix: string) =>
  [...calls].reverse().find((c) => c.method === 'POST' && c.url.endsWith(suffix));

beforeEach(() => {
  invalidateCache();
  localStorage.clear();
  vi.clearAllMocks();
  useAuth.setState({ currentUser: null });
  useCollab.setState({
    tasks: [], tasksError: null, tasksLoading: false,
    actionRequired: [], muted: [], unreadCount: 0, inboxError: null, inboxLoading: false,
  });
});

import { LanguageSelect } from '../language';

describe('任务看板 · 两轴与状态标签不授予行为', () => {
  it('switches table headers and opens the same task in either language', async () => {
    mockApi({ 'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } } });
    const onOpenTask = vi.fn();
    render(<><LanguageSelect /><Tasks onOpenTask={onOpenTask} /></>);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('修构建');
    const language = screen.getByLabelText('界面语言');
    fireEvent.change(language, { target: { value: 'en' } });
    try {
      expect(table).toHaveAccessibleName('Task table');
      for (const name of ['Task', 'Status', 'Assignee', 'Priority']) {
        expect(within(table).getByRole('columnheader', { name })).toBeInTheDocument();
      }
      expect(within(table).getByText('In progress')).toBeInTheDocument();
      fireEvent.click(within(table).getByRole('button', { name: 'View task: 修构建' }));
      expect(onOpenTask).toHaveBeenCalledWith(1);
    } finally {
      fireEvent.change(language, { target: { value: 'zh-CN' } });
    }
    expect(table).toHaveAccessibleName('任务表格');
  });
  it('localizes board controls without translating task data or writing changes', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } },
    });
    render(<><LanguageSelect /><Tasks /></>);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    const language = screen.getByLabelText('界面语言');
    fireEvent.change(language, { target: { value: 'en' } });
    try {
      for (const label of ['Needs my attention', 'Assigned to agents', 'Scheduled', 'By status',
        'Select all on this page', 'Completion progress', 'To do', 'In review', '修构建']) {
        expect(screen.getAllByText(label).length).toBeGreaterThan(0);
      }
      expect(calls.filter(call => call.method !== 'GET')).toHaveLength(0);
    } finally {
      fireEvent.change(language, { target: { value: 'zh-CN' } });
    }
    expect(screen.getByText('完成进度')).toBeInTheDocument();
  });
  it('提供独立表格视图并通过任务行打开详情', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ project_id: 12, start_date: '2026-11-01', due_date: '2026-11-20' })], total: 1 } },
    });
    const onOpenTask = vi.fn();
    render(<Tasks onOpenTask={onOpenTask} />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));

    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('修构建')).toBeInTheDocument());
    expect(within(table).getByText('进行中')).toBeInTheDocument();
    expect(within(table).getByText('member · bob')).toBeInTheDocument();
    expect(within(table).getByText('项目 #12')).toBeInTheDocument();
    expect(within(table).getByText('2026-11-01')).toBeInTheDocument();
    fireEvent.click(within(table).getByRole('button', { name: '查看任务详情：修构建' }));
    expect(onOpenTask).toHaveBeenCalledWith(1);
    expect(lastTaskGet(calls)?.url).toContain('limit=25');
  });

  it('表格按需展开父子任务、缩进显示且折叠后保留已加载子任务', async () => {
    const child = TASK({ id: 2, title: '子任务', parent_id: 1, revision: 2 });
    const grandchild = TASK({ id: 3, title: '孙任务', parent_id: 2, revision: 3 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 1, title: '父任务' }), child, grandchild], total: 3 } },
      'GET /api/tasks/1/children': { body: { tasks: [child], total: 1, limit: 30, offset: 0 } },
      'GET /api/tasks/2/children': { body: { tasks: [grandchild], total: 1, limit: 30, offset: 0 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('父任务')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('父任务');
    expect(within(table).queryByRole('row', { name: /子任务/ })).not.toBeInTheDocument();

    fireEvent.click(within(table).getByRole('button', { name: '展开子任务：父任务' }));
    const childRow = await within(table).findByRole('row', { name: /子任务/ });
    expect(childRow).toHaveAttribute('data-task-depth', '1');
    expect(within(table).getAllByRole('row', { name: /子任务/ })).toHaveLength(1);
    expect(calls.filter((call) => call.url.startsWith('/api/tasks/1/children'))).toHaveLength(1);

    fireEvent.click(within(table).getByRole('button', { name: '展开子任务：子任务' }));
    expect(await within(table).findByRole('row', { name: /孙任务/ })).toHaveAttribute('data-task-depth', '2');
    expect(calls.filter((call) => call.url.startsWith('/api/tasks/2/children'))).toHaveLength(1);

    fireEvent.click(within(table).getByRole('button', { name: '折叠子任务：父任务' }));
    expect(within(table).queryByRole('row', { name: /子任务/ })).not.toBeInTheDocument();
    expect(within(table).queryByRole('row', { name: /孙任务/ })).not.toBeInTheDocument();
    fireEvent.click(within(table).getByRole('button', { name: '展开子任务：父任务' }));
    expect(await within(table).findByRole('row', { name: /子任务/ })).toHaveAttribute('data-task-depth', '1');
    expect(calls.filter((call) => call.url.startsWith('/api/tasks/1/children'))).toHaveLength(1);
  });

  it('表格读取子任务失败时显示后端原因并提供重试', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 1, title: '父任务' })], total: 1 } },
      'GET /api/tasks/1/children': { status: 403, body: { detail: '无权读取子任务' } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('父任务')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    fireEvent.click(await within(table).findByRole('button', { name: '展开子任务：父任务' }));
    const retry = await within(table).findByRole('button', { name: '读取失败：无权读取子任务 · 重试' });
    expect(retry).toBeEnabled();
    expect(calls.filter((call) => call.url.startsWith('/api/tasks/1/children'))).toHaveLength(1);
    fireEvent.click(retry);
    await waitFor(() => expect(calls.filter((call) => call.url.startsWith('/api/tasks/1/children'))).toHaveLength(2));
    expect(await within(table).findByRole('button', { name: '读取失败：无权读取子任务 · 重试' })).toBeInTheDocument();
  });

  it('父任务不在当前页时仍将子任务作为独立行显示', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 2, title: '孤立显示的子任务', parent_id: 99 })], total: 1 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('孤立显示的子任务')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    const childRow = await within(table).findByRole('row', { name: /孤立显示的子任务/ });
    expect(childRow).toHaveAttribute('data-task-depth', '0');
  });

  it('表格列可显示/隐藏，并随保存视图条件一并保留', async () => {
    mockApi({ 'GET /api/tasks': { body: { tasks: [TASK({ id: 42, identifier: 'AF-42', project_id: 12 })], total: 1 } } });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('项目 #12')).toBeInTheDocument());

    fireEvent.click(screen.getByText('表格列'));
    expect(within(table).getByRole('columnheader', { name: '编号' })).toBeInTheDocument();
    expect(within(table).getByText('AF-42')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: '项目' }));
    expect(within(table).queryByRole('columnheader', { name: '项目' })).not.toBeInTheDocument();
    expect(within(table).queryByText('项目 #12')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: '项目' }));
    expect(within(table).getByRole('columnheader', { name: '项目' })).toBeInTheDocument();
  });

  it('表格列可调整顺序和宽度', async () => {
    mockApi({ 'GET /api/tasks': { body: { tasks: [TASK({ project_id: 12 })], total: 1 } } });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('项目 #12')).toBeInTheDocument());
    fireEvent.click(screen.getByText('表格列'));

    const moveProjectUp = screen.getByRole('button', { name: '项目列上移' });
    expect(moveProjectUp).toBeEnabled();
    fireEvent.click(moveProjectUp);
    await waitFor(() => {
      const headers = within(table).getAllByRole('columnheader').map((header) => header.textContent);
      expect(headers.indexOf('项目')).toBe(headers.indexOf('负责人') - 1);
    });
    fireEvent.change(screen.getByRole('spinbutton', { name: '项目列宽' }), { target: { value: '320' } });
    expect(within(table).getByRole('columnheader', { name: '项目' })).toHaveStyle({ width: '320px' });
  });

  it('表格状态可内联编辑并带 revision 保存', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 7 })], total: 1 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('修构建')).toBeInTheDocument());
    fireEvent.click(within(table).getByRole('button', { name: '编辑状态：修构建' }));
    fireEvent.change(within(table).getByRole('combobox', { name: '状态编辑：修构建' }), { target: { value: 'blocked' } });

    await waitFor(() => expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1')?.body)
      .toEqual({ status: 'blocked', expected_revision: 7 }));
  });

  it('表格优先级按 canonical 值内联编辑', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 4 })], total: 1 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('修构建')).toBeInTheDocument());
    fireEvent.click(within(table).getByRole('button', { name: '编辑优先级：修构建' }));
    fireEvent.change(within(table).getByRole('combobox', { name: '优先级编辑：修构建' }), { target: { value: 'urgent' } });

    await waitFor(() => expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1')?.body)
      .toEqual({ priority_level: 'urgent', expected_revision: 4 }));
  });

  it('表格受理状态可独立于任务状态内联编辑', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 5, triage_state: 'needs_triage' })], total: 1 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('修构建')).toBeInTheDocument());
    fireEvent.click(within(table).getByRole('button', { name: '编辑受理：修构建' }));
    fireEvent.change(within(table).getByRole('combobox', { name: '受理编辑：修构建' }), { target: { value: 'triaged' } });

    await waitFor(() => expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1')?.body)
      .toEqual({ triage_state: 'triaged', expected_revision: 5 }));
  });

  it('表格项目归属可从项目选择器编辑并带 revision 保存', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 8 })], total: 1 } },
      'GET /api/projects': { body: { projects: [{ id: 12, name: '目标项目' }] } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await waitFor(() => expect(within(table).getByText('修构建')).toBeInTheDocument());
    fireEvent.click(within(table).getByRole('button', { name: '编辑项目：修构建' }));
    fireEvent.change(within(table).getByRole('combobox', { name: '项目编辑：修构建' }), { target: { value: '12' } });

    await waitFor(() => expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1')?.body)
      .toEqual({ project_id: 12, expected_revision: 8 }));
  });

  it('表格开始日期可清空或设置并携带 revision', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 8, start_date: '2026-11-01' })], total: 1 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('修构建');
    fireEvent.click(within(table).getByRole('button', { name: '编辑开始日期：修构建' }));
    fireEvent.change(within(table).getByLabelText('开始日期编辑：修构建'), { target: { value: '2026-11-05' } });
    await waitFor(() => expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1')?.body)
      .toEqual({ start_date: '2026-11-05', expected_revision: 8 }));
  });

  it('表格截止日期冲突时保留错误并刷新任务', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 6 })], total: 1 } },
      'PUT /api/tasks/1': { status: 409, body: { detail: '任务已被其他人修改' } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('修构建');
    fireEvent.click(within(table).getByRole('button', { name: '编辑截止日期：修构建' }));
    fireEvent.change(within(table).getByLabelText('截止日期编辑：修构建'), { target: { value: '2026-11-21' } });
    expect(await screen.findByRole('alert')).toHaveTextContent('任务已被其他人修改');
    await waitFor(() => expect(calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/tasks?')).length).toBeGreaterThan(1));
    expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1')?.body)
      .toEqual({ due_date: '2026-11-21', expected_revision: 6 });
  });

  it('表格负责人通过受 revision 保护的指派端点编辑', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 9 })], total: 1 } },
      'GET /api/auth/list': { body: { users: [{ id: 'bob', name: 'Bob' }, { id: 'alice', name: 'Alice' }] } },
      'GET /api/agents': { body: { agents: [{ id: 5, name: 'Agent 5' }] } },
      'GET /api/teams': { body: { teams: [] } },
      'POST /api/tasks/1/assign': { body: { ok: true } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('修构建');
    fireEvent.click(within(table).getByRole('button', { name: '编辑负责人：修构建' }));
    fireEvent.change(within(table).getByLabelText('负责人类型编辑：修构建'), { target: { value: 'agent' } });
    fireEvent.change(within(table).getByLabelText('负责人编辑：修构建'), { target: { value: '5' } });
    await waitFor(() => expect(calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/1/assign')?.body)
      .toEqual({ assignee_kind: 'agent', assignee_id: '5', start: false, expected_revision: 9 }));
  });

  it('表格负责人可清除当前指派', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 10 })], total: 1 } },
      'GET /api/auth/list': { body: { users: [{ id: 'bob', name: 'Bob' }, { id: 'alice', name: 'Alice' }] } },
      'GET /api/agents': { body: { agents: [] } },
      'GET /api/teams': { body: { teams: [] } },
      'POST /api/tasks/1/assign': { body: { ok: true, task: TASK({ revision: 11, assignee_kind: null, assignee_id: null }) } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('修构建');
    fireEvent.click(within(table).getByRole('button', { name: '编辑负责人：修构建' }));
    fireEvent.change(within(table).getByLabelText('负责人编辑：修构建'), { target: { value: '' } });
    await waitFor(() => expect(calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/1/assign')?.body)
      .toEqual({ assignee_kind: null, assignee_id: null, start: false, expected_revision: 10 }));
  });

  it('表格标签只允许选择任务元数据范围内的标签并携带 revision', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ revision: 10, labels: [{ id: 2, name: '旧标签' }] })], total: 1 } },
      'GET /api/tasks/labels': { body: { labels: [{ id: 2, name: '旧标签' }, { id: 3, name: '修复' }] } },
      'PUT /api/tasks/1/labels': { body: { labels: [] } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    const table = await screen.findByRole('table', { name: '任务表格' });
    await within(table).findByText('修构建');
    fireEvent.click(within(table).getByRole('button', { name: '编辑标签：修构建' }));
    const labels = await within(table).findByLabelText('标签编辑：修构建');
    const option = within(labels).getByRole('option', { name: '修复' }) as HTMLOptionElement;
    option.selected = true;
    fireEvent.change(labels);
    await waitFor(() => expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/1/labels')?.body)
      .toEqual({ label_ids: [2, 3], expected_revision: 10 }));
  });

  it('状态轴与受理轴分开显示，受理操作仍可用', async () => {
    mockApi({
      'GET /api/tasks': {
        body: { tasks: [TASK({ triage_state: 'needs_triage' })], total: 1 },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());

    // 两轴分开：状态 chip 带生命周期值，受理 chip 独立
    const text = card('修构建').textContent || '';
    expect(text).toContain('进行中');
    expect(text).toContain('待受理');

    // 两根轴各自可点，互不改：triage 按钮仍在（与 status 正交）
    expect(screen.getByTitle('确认受理')).toBeInTheDocument();
  });

  it('任务卡片显示服务端返回的彩色标签', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ labels: [
        { id: 9, name: '需复核', color: '#a52a2a' },
      ] })], total: 1 } },
    });
    render(<Tasks />);
    const taskCard = await screen.findByLabelText('任务 修构建');
    const label = within(taskCard).getByText('需复核');
    expect(label).toHaveStyle({ color: '#a52a2a', borderColor: '#a52a2a' });
  });

  it('任务列表按类型化属性比较过滤，并允许属性排序', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [], total: 0 } },
      'GET /api/tasks/properties': { body: { properties: [
        { id: 12, name: '故事点', type: 'number', config: {}, scope_type: 'project', scope_id: '3' },
      ], total: 1 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    await screen.findByLabelText('筛选自定义属性');
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/properties')).toBe(true));
    await within(screen.getByLabelText('筛选自定义属性')).findByRole('option', { name: /故事点/ });
    fireEvent.change(screen.getByLabelText('筛选自定义属性'), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText('属性比较方式'), { target: { value: 'gte' } });
    fireEvent.change(screen.getByLabelText('属性筛选值'), { target: { value: '3.5' } });
    fireEvent.click(screen.getByRole('button', { name: '应用属性筛选' }));
    await waitFor(() => {
      const params = new URL(lastTaskGet(calls)?.url || '', 'http://localhost').searchParams;
      expect(JSON.parse(params.get('properties') || '{}')).toEqual({ '12': [{ op: 'gte', value: '3.5' }] });
    });

    fireEvent.change(screen.getByLabelText('排序字段'), { target: { value: 'property:12' } });
    await waitFor(() => expect(lastTaskGet(calls)?.url).toContain('sort=property%3A12'));
  });

  it('看板可按项目动态分组，并按服务端分组键加载任务', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ project_id: 8, title: '项目任务' })], total: 1 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, count: 1 },
      ], total: 1, group_total: 1, limit: 100, offset: 0, has_more: false } },
      'GET /api/projects': { body: { projects: [{ id: 8, name: '项目 8' }] } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.change(await screen.findByLabelText('按列分组'), { target: { value: 'project' } });

    await waitFor(() => {
      const groupCall = calls.find((call) => call.url.startsWith('/api/tasks/groups?'));
      expect(groupCall && new URL(groupCall.url, 'http://localhost').searchParams.get('group_by')).toBe('project');
      const taskCall = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '8');
      expect(taskCall && new URL(taskCall.url, 'http://localhost').searchParams.get('group_by')).toBe('project');
    });
    expect(await screen.findByRole('region', { name: '项目 8任务' })).toBeInTheDocument();
    expect(await screen.findByLabelText('任务 项目任务')).toBeInTheDocument();
  });

  it('泳道按父任务分组，支持筛选、详情打开和每泳道服务端分页', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 30, title: '父任务', status: 'todo' }),
        ...Array.from({ length: 13 }, (_, index) => TASK({
          id: 31 + index, title: index === 0 ? '泳道中的任务' : `泳道任务 ${index + 1}`,
          parent_id: 30, status: 'in_progress',
        })),
      ], total: 13 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '30', kind: 'parent', parent_id: 30, label: '父任务', count: 13 },
      ], total: 13, group_total: 1, limit: 20, offset: 0, has_more: false } },
    });
    const onOpenTask = vi.fn();
    render(<Tasks onOpenTask={onOpenTask} />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'parent' } });

    const lane = await screen.findByRole('region', { name: '父任务泳道' });
    expect(await within(lane).findByLabelText('查看任务详情：泳道中的任务')).toBeInTheDocument();
    fireEvent.click(within(lane).getByLabelText('查看任务详情：泳道中的任务'));
    expect(onOpenTask).toHaveBeenCalledWith(31);

    expect(within(lane).getByRole('region', { name: '待开始任务' })).toBeInTheDocument();
    expect(within(lane).getByRole('region', { name: '待验收任务' })).toBeInTheDocument();
    expect(within(lane).getByRole('region', { name: '已取消任务' })).toBeInTheDocument();
    const inProgressCell = within(lane).getByRole('region', { name: '进行中任务' });
    expect(within(inProgressCell).getByText('第 1 / 2 页 · 显示 12 条')).toBeInTheDocument();

    fireEvent.click(within(inProgressCell).getByRole('button', { name: '下一页 父任务 进行中' }));
    await waitFor(() => {
      const next = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '30' &&
        new URL(call.url, 'http://localhost').searchParams.get('status') === 'in_progress');
      const params = new URL(next!.url, 'http://localhost').searchParams;
      expect(params.get('offset')).toBe('12');
    });

    fireEvent.click(screen.getByLabelText('按状态筛选'));
    fireEvent.click(screen.getByLabelText('筛选状态 进行中'));
    await waitFor(() => {
      const grouped = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '30');
      const params = new URL(grouped!.url, 'http://localhost').searchParams;
      expect(params.get('group_by')).toBe('parent');
      expect(params.get('status')).toBe('in_progress');
    });
  });

  it('看板和列表提供 优先级、标签分组选项并按分组键加载', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [], total: 0 } },
      'GET /api/tasks/labels': { body: { labels: [{ id: 91, name: '缺陷', color: '#cc2233' }] } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: 'high', kind: 'priority_level', priority_level: 'high', label: '高', count: 0 },
        { key: '91', kind: 'label', label_id: 91, label: '缺陷', color: '#cc2233', count: 0 },
      ], total: 0, group_total: 2, limit: 500, offset: 0, has_more: false } },
    });
    render(<Tasks />);

    const boardGrouping = await screen.findByLabelText('按列分组');
    expect(within(boardGrouping).getByRole('option', { name: '按优先级（五档）' })).toBeInTheDocument();
    expect(within(boardGrouping).getByRole('option', { name: '按标签' })).toBeInTheDocument();
    fireEvent.change(boardGrouping, { target: { value: 'priority_level' } });
    await waitFor(() => {
      const groupRequest = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks/groups?'));
      expect(new URL(groupRequest!.url, 'http://localhost').searchParams.get('group_by')).toBe('priority_level');
    });
    expect(await screen.findByRole('region', { name: '高任务' })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('按列分组'), { target: { value: 'label' } });
    await waitFor(() => {
      const groupRequest = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks/groups?'));
      expect(new URL(groupRequest!.url, 'http://localhost').searchParams.get('group_by')).toBe('label');
      const taskRequest = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '91');
      expect(new URL(taskRequest!.url, 'http://localhost').searchParams.get('group_by')).toBe('label');
    });
    expect(await screen.findByRole('region', { name: '缺陷任务' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    const tableGrouping = await screen.findByLabelText('按列表分组');
    expect(within(tableGrouping).getByRole('option', { name: '按优先级（五档）' })).toBeInTheDocument();
    expect(within(tableGrouping).getByRole('option', { name: '按标签' })).toBeInTheDocument();
    expect(within(tableGrouping).getByRole('option', { name: '按父任务' })).toBeInTheDocument();
  });

  it('按 disjunctive facets 显示计数并把创建者过滤发送到服务端', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [], total: 0 } },
      'GET /api/auth/list': { body: { users: [{ id: 'alice', name: 'Alice' }] } },
      'GET /api/tasks/facets': { body: { total: 4, facets: {
        status: [{ value: 'todo', count: 3 }],
        priority: [{ value: 'high', count: 2 }],
        creator: [{ value: 'alice', count: 2 }],
        assignee: [], project: [], label: [], property: [],
      } } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByLabelText('按状态筛选'));
    expect(await screen.findByLabelText('筛选状态 待做')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('按创建者筛选'));
    fireEvent.click(await screen.findByLabelText('筛选创建者 Alice'));
    await waitFor(() => {
      const listCall = calls.find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('creators') === 'alice');
      expect(listCall).toBeDefined();
      const facetCall = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks/facets?'));
      expect(new URL(facetCall!.url, 'http://localhost').searchParams.get('creators')).toBe('alice');
    });
    expect(screen.getByText('Alice (2)')).toBeInTheDocument();
  });

  it('任务列表可按项目分组，并保留每组服务端分页', async () => {
    const firstPage = Array.from({ length: 27 }, (_, index) => TASK({
      id: 81 + index, project_id: 8, title: index === 0 ? '表格分组任务' : `表格任务 ${index}`,
    }));
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: firstPage, total: 27 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, count: 27 },
      ], total: 27, group_total: 1, limit: 500, offset: 0, has_more: false } },
      'GET /api/projects': { body: { projects: [{ id: 8, name: '项目 8' }] } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'project' } });

    await waitFor(() => {
      const groupCall = calls.find((call) => call.url.startsWith('/api/tasks/groups?'));
      expect(new URL(groupCall!.url, 'http://localhost').searchParams.get('group_by')).toBe('project');
      const taskCall = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '8');
      expect(new URL(taskCall!.url, 'http://localhost').searchParams.get('group_by')).toBe('project');
    });
    expect(await screen.findByRole('region', { name: '项目 8任务' })).toBeInTheDocument();
    expect(await screen.findByText('表格分组任务')).toBeInTheDocument();
    expect(screen.getByText('第 1 / 2 页')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => {
      const nextPageCall = [...calls].reverse().find((call) => call.url.startsWith('/api/tasks?')
        && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '8');
      const params = new URL(nextPageCall!.url, 'http://localhost').searchParams;
      expect(params.get('group_by')).toBe('project');
      expect(params.get('offset')).toBe('25');
    });
  });

  it('列表在自动排序下可跨项目组移动，并用目标行锚点原子更新项目', async () => {
    const moving = TASK({ id: 83, title: '待移项目任务', project_id: 8, revision: 4, status: 'in_progress' });
    const target = TASK({ id: 84, title: '目标项目任务', project_id: 9, revision: 2, status: 'todo' });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [moving, target], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, label: '项目 8', count: 1 },
        { key: '9', kind: 'project', project_id: 9, label: '项目 9', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0 } },
      'GET /api/projects': { body: { projects: [{ id: 8, name: '项目 8' }, { id: 9, name: '项目 9' }] } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'project' } });

    const source = await screen.findByRole('region', { name: '项目 8任务' });
    const destination = await screen.findByRole('region', { name: '项目 9任务' });
    const movingRow = (await within(source).findByRole('button', { name: '查看任务详情：待移项目任务' })).closest('article')!;
    const targetRow = (await within(destination).findByRole('button', { name: '查看任务详情：目标项目任务' })).closest('article')!;
    expect(movingRow).toHaveAttribute('draggable', 'true');
    fireEvent.dragStart(movingRow);
    fireEvent.dragOver(targetRow);
    fireEvent.drop(targetRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/83/move');
      expect(move?.body).toEqual({ project_id: 9, before_id: null, after_id: null, expected_revision: 4 });
    });
  });

  it('看板按项目分组时可跨组拖动，并用目标行锚点更新项目', async () => {
    const moving = TASK({ id: 83, title: '看板待移项目任务', project_id: 8, revision: 4 });
    const target = TASK({ id: 84, title: '看板目标项目任务', project_id: 9, revision: 2 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [moving, target], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, label: '项目 8', count: 1 },
        { key: '9', kind: 'project', project_id: 9, label: '项目 9', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0 } },
      'GET /api/projects': { body: { projects: [{ id: 8, name: '项目 8' }, { id: 9, name: '项目 9' }] } },
    });
    render(<Tasks />);
    fireEvent.change(await screen.findByLabelText('按列分组'), { target: { value: 'project' } });

    const source = await screen.findByRole('region', { name: '项目 8任务' });
    const destination = await screen.findByRole('region', { name: '项目 9任务' });
    const movingCard = await within(source).findByRole('article', { name: '任务 看板待移项目任务' });
    const targetCard = await within(destination).findByRole('article', { name: '任务 看板目标项目任务' });
    fireEvent.dragStart(movingCard);
    fireEvent.dragOver(targetCard);
    fireEvent.drop(targetCard);

    await waitFor(() => expect(lastPost(calls, '/move')?.body).toEqual({
      project_id: 9, before_id: null, after_id: 84, expected_revision: 4,
    }));
  });

  it('列表跨负责人组移动会同时更新负责人类型与编号', async () => {
    const moving = TASK({ id: 85, title: '待改派任务', assignee_kind: 'member', assignee_id: 'alice', revision: 6 });
    const target = TASK({ id: 86, title: '目标负责人任务', assignee_kind: 'agent', assignee_id: 'agent-1', revision: 3 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [moving, target], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: 'member:alice', kind: 'assignee', assignee_kind: 'member', assignee_id: 'alice', label: 'Alice', count: 1 },
        { key: 'agent:agent-1', kind: 'assignee', assignee_kind: 'agent', assignee_id: 'agent-1', label: 'Agent 1', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0 } },
      'GET /api/auth/list': { body: { users: [{ id: 'alice', name: 'Alice' }] } },
      'GET /api/agents': { body: { agents: [{ id: 'agent-1', name: 'Agent 1' }] } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'assignee' } });

    const source = await screen.findByRole('region', { name: 'Alice任务' });
    const destination = await screen.findByRole('region', { name: 'Agent 1任务' });
    const movingRow = (await within(source).findByRole('button', { name: '查看任务详情：待改派任务' })).closest('article')!;
    const targetRow = (await within(destination).findByRole('button', { name: '查看任务详情：目标负责人任务' })).closest('article')!;
    fireEvent.dragStart(movingRow);
    fireEvent.dragOver(targetRow);
    fireEvent.drop(targetRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/85/move');
      expect(move?.body).toEqual({ assignee_kind: 'agent', assignee_id: 'agent-1', before_id: 86, after_id: null, expected_revision: 6 });
    });
  });

  it('列表跨父任务组移动会携带 parent_id 和目标组锚点', async () => {
    const moving = TASK({ id: 89, title: '待归入父任务的项', parent_id: null, project_id: 8, revision: 5 });
    const target = TASK({ id: 91, title: '目标父任务下的项', parent_id: 90, project_id: 8, revision: 2 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [moving, TASK({ id: 90, title: '父任务', project_id: 8 }), target], total: 3 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '__none__', kind: 'parent', parent_id: null, label: '无父任务', count: 1 },
        { key: '90', kind: 'parent', parent_id: 90, label: '父任务', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'parent' } });

    const source = await screen.findByRole('region', { name: '无父任务任务' });
    const destination = await screen.findByRole('region', { name: '父任务任务' });
    const movingRow = (await within(source).findByRole('button', { name: '查看任务详情：待归入父任务的项' })).closest('article')!;
    const targetRow = (await within(destination).findByRole('button', { name: '查看任务详情：目标父任务下的项' })).closest('article')!;
    fireEvent.dragStart(movingRow);
    fireEvent.dragOver(targetRow);
    fireEvent.drop(targetRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/89/move');
      expect(move?.body).toEqual({ parent_id: 90, before_id: 91, after_id: null, expected_revision: 5 });
    });
  });

  it('状态分组列表可跨状态移动任务并原子更新状态', async () => {
    const moving = TASK({ id: 92, title: '待推进任务', status: 'todo', project_id: 8, revision: 3 });
    const target = TASK({ id: 93, title: '进行中锚点', status: 'in_progress', project_id: 8, revision: 6 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [moving, target], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        ...['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'].map((status) => ({
          key: status, kind: 'status', status, count: status === 'todo' || status === 'in_progress' ? 1 : 0,
        })),
      ], total: 2, group_total: 7, limit: 20, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'status' } });

    const source = await screen.findByRole('region', { name: '待做任务' });
    const destination = await screen.findByRole('region', { name: '进行中任务' });
    const movingRow = (await within(source).findByRole('button', { name: '查看任务详情：待推进任务' })).closest('article')!;
    const targetRow = (await within(destination).findByRole('button', { name: '查看任务详情：进行中锚点' })).closest('article')!;
    fireEvent.dragStart(movingRow);
    fireEvent.dragOver(targetRow);
    fireEvent.drop(targetRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/92');
      expect(move?.body).toEqual({ status: 'in_progress', expected_revision: 3 });
    });
  });

  it('状态分组列表自动排序时同组拖动不改顺序', async () => {
    const first = TASK({ id: 94, title: '自动排序首项', status: 'todo', revision: 2, position: 1 });
    const second = TASK({ id: 95, title: '自动排序次项', status: 'todo', revision: 3, position: 2 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [first, second], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        ...['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'].map((status) => ({
          key: status, kind: 'status', status, count: status === 'todo' ? 2 : 0,
        })),
      ], total: 2, group_total: 7, limit: 20, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'status' } });
    const group = await screen.findByRole('region', { name: '待做任务' });
    const firstRow = (await within(group).findByRole('button', { name: '查看任务详情：自动排序首项' })).closest('article')!;
    const secondRow = (await within(group).findByRole('button', { name: '查看任务详情：自动排序次项' })).closest('article')!;
    fireEvent.dragStart(firstRow);
    fireEvent.dragOver(secondRow);
    fireEvent.drop(secondRow);
    expect(calls.some((call) => call.method === 'POST' && call.url.endsWith('/move'))).toBe(false);
    expect(calls.some((call) => call.method === 'PUT' && call.url === '/api/tasks/94')).toBe(false);
    expect(screen.getByRole('status')).toHaveTextContent('切换到人工排序后可调整当前分组内顺序。');
  });

  it('状态分组列表人工排序时同组拖动发送相邻锚点', async () => {
    const first = TASK({ id: 96, title: '手动排序首项', status: 'todo', revision: 2, position: 1 });
    const second = TASK({ id: 97, title: '手动排序次项', status: 'todo', revision: 3, position: 2 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [first, second], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        ...['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'].map((status) => ({
          key: status, kind: 'status', status, count: status === 'todo' ? 2 : 0,
        })),
      ], total: 2, group_total: 7, limit: 20, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'status' } });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    const group = await screen.findByRole('region', { name: '待做任务' });
    const firstRow = (await within(group).findByRole('button', { name: '查看任务详情：手动排序首项' })).closest('article')!;
    const secondRow = (await within(group).findByRole('button', { name: '查看任务详情：手动排序次项' })).closest('article')!;
    fireEvent.dragStart(firstRow);
    fireEvent.dragOver(secondRow);
    fireEvent.drop(secondRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/96/move');
      expect(move?.body).toEqual({ status: 'todo', before_id: null, after_id: 97, expected_revision: 2 });
    });
  });

  it('状态分组表格人工排序时同组拖动发送相邻锚点', async () => {
    const first = TASK({ id: 98, title: '表格手动排序首项', status: 'todo', revision: 2, position: 1 });
    const second = TASK({ id: 99, title: '表格手动排序次项', status: 'todo', revision: 3, position: 2 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [first, second], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        ...['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'].map((status) => ({
          key: status, kind: 'status', status, count: status === 'todo' ? 2 : 0,
        })),
      ], total: 2, group_total: 7, limit: 20, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'status' } });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    const table = await screen.findByRole('table', { name: '待做任务表格' });
    const firstRow = (await within(table).findByRole('button', { name: '查看任务详情：表格手动排序首项' })).closest('tr')!;
    const secondRow = (await within(table).findByRole('button', { name: '查看任务详情：表格手动排序次项' })).closest('tr')!;
    fireEvent.dragStart(secondRow);
    fireEvent.dragOver(firstRow);
    fireEvent.drop(firstRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/99/move');
      expect(move?.body).toEqual({ status: 'todo', before_id: null, after_id: 98, expected_revision: 3 });
    });
  });

  it('项目分组表格人工排序时同组拖动更新相对位置', async () => {
    const first = TASK({ id: 301, title: '项目表格排序首项', project_id: 8, status: 'todo', revision: 2, position: 1 });
    const second = TASK({ id: 302, title: '项目表格排序次项', project_id: 8, status: 'todo', revision: 3, position: 2 });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [first, second], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, label: '项目 8', count: 2 },
      ], total: 2, group_total: 1, limit: 20, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'project' } });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    const table = await screen.findByRole('table', { name: '项目 8任务表格' });
    const firstRow = (await within(table).findByRole('button', { name: '查看任务详情：项目表格排序首项' })).closest('tr')!;
    const secondRow = (await within(table).findByRole('button', { name: '查看任务详情：项目表格排序次项' })).closest('tr')!;
    fireEvent.dragStart(secondRow);
    fireEvent.dragOver(firstRow);
    fireEvent.drop(firstRow);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/302/move');
      expect(move?.body).toEqual({ project_id: 8, before_id: null, after_id: 301, expected_revision: 3 });
    });
  });

  it('跨组 move 冲突时回滚来源和目标列表并提示重新加载', async () => {
    const moving = TASK({ id: 87, title: '冲突移动任务', project_id: 8, revision: 1 });
    const target = TASK({ id: 88, title: '冲突目标任务', project_id: 9, revision: 4 });
    mockApi({
      'GET /api/tasks': { body: { tasks: [moving, target], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, label: '项目 8', count: 1 },
        { key: '9', kind: 'project', project_id: 9, label: '项目 9', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0 } },
      'POST /api/tasks/87/move': { status: 409, body: { detail: '任务已被其他人修改，请重新加载' } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'project' } });

    const source = await screen.findByRole('region', { name: '项目 8任务' });
    const destination = await screen.findByRole('region', { name: '项目 9任务' });
    const movingRow = (await within(source).findByRole('button', { name: '查看任务详情：冲突移动任务' })).closest('article')!;
    const targetRow = (await within(destination).findByRole('button', { name: '查看任务详情：冲突目标任务' })).closest('article')!;
    fireEvent.dragStart(movingRow);
    fireEvent.dragOver(targetRow);
    fireEvent.drop(targetRow);

    expect(await screen.findByRole('alert')).toHaveTextContent('任务已被其他人修改，请重新加载');
    expect(within(source).getByRole('button', { name: '查看任务详情：冲突移动任务' })).toBeInTheDocument();
    expect(within(destination).queryByRole('button', { name: '查看任务详情：冲突移动任务' })).not.toBeInTheDocument();
  });

  it('表格分组可折叠与展开，并保留该组当前页和任务', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 81, title: '表格折叠任务', project_id: 8 })], total: 1 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, count: 1 },
      ], total: 1, group_total: 1, limit: 20, offset: 0 } },
      'GET /api/projects': { body: { projects: [{ id: 8, name: '折叠项目' }] } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '表格' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'project' } });

    const group = await screen.findByRole('region', { name: '折叠项目任务' });
    await within(group).findByRole('button', { name: '查看任务详情：表格折叠任务' });
    const collapse = within(group).getByRole('button', { name: '折叠分组：折叠项目' });
    expect(collapse).toHaveAttribute('aria-expanded', 'true');
    fireEvent.click(collapse);
    expect(within(group).getByRole('button', { name: '展开分组：折叠项目' })).toHaveAttribute('aria-expanded', 'false');
    expect(within(group).queryByRole('button', { name: '查看任务详情：表格折叠任务' })).not.toBeInTheDocument();

    const callsBeforeExpand = calls.length;
    fireEvent.click(within(group).getByRole('button', { name: '展开分组：折叠项目' }));
    expect(await within(group).findByRole('button', { name: '查看任务详情：表格折叠任务' })).toBeInTheDocument();
    const groupedTaskReads = (items: Call[]) => items.filter((call) => call.method === 'GET'
      && call.url.startsWith('/api/tasks?')
      && new URL(call.url, 'http://localhost').searchParams.get('group_key') === '8');
    expect(groupedTaskReads(calls)).toHaveLength(groupedTaskReads(calls.slice(0, callsBeforeExpand)).length);
  });

  it('列表分组可折叠，筛选变化后清除过期折叠状态', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 82, title: '列表折叠任务', project_id: 8, status: 'todo' })], total: 1 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, count: 1 },
      ], total: 1, group_total: 1, limit: 20, offset: 0 } },
      'GET /api/projects': { body: { projects: [{ id: 8, name: '折叠项目' }] } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('按列表分组'), { target: { value: 'project' } });

    const group = await screen.findByRole('region', { name: '折叠项目任务' });
    fireEvent.click(within(group).getByRole('button', { name: '折叠分组：折叠项目' }));
    expect(within(group).queryByText('列表折叠任务')).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('按状态筛选'));
    fireEvent.click(screen.getByLabelText('筛选状态 待做'));
    await waitFor(() => expect(within(group).getByRole('button', { name: '折叠分组：折叠项目' })).toHaveAttribute('aria-expanded', 'true'));
    expect(await within(group).findByText('列表折叠任务')).toBeInTheDocument();
  });
});

describe('任务列表 · 服务端过滤与分页', () => {
  it('按创建/更新时间范围和 Agent 运行状态筛选，并允许逐项移除', async () => {
    const calls: Call[] = [];
    const fetchMock = vi.fn(async (input: string) => {
      calls.push({ url: input, method: 'GET' });
      const path = new URL(input, 'http://localhost').pathname;
      const body = path === '/api/auth/list' ? { users: [] }
        : path === '/api/tasks/facets' ? { tasks: [], total: 0, facets: {} }
          : { tasks: [], total: 0, limit: 25, offset: 0 };
      return new Response(JSON.stringify(body), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '列表' }));
    fireEvent.click(screen.getByLabelText('按日期筛选'));
    fireEvent.change(screen.getByLabelText('日期字段'), { target: { value: 'updated_at' } });
    fireEvent.change(screen.getByLabelText('开始日期'), { target: { value: '2026-11-02' } });
    fireEvent.change(screen.getByLabelText('结束日期'), { target: { value: '2026-11-03' } });
    fireEvent.click(screen.getByLabelText('只看 Agent 正在运行的任务'));

    const start = new Date(2026, 10, 2).toISOString();
    const end = new Date(2026, 10, 4).toISOString();
    await waitFor(() => {
      const taskCall = [...calls].reverse().find((call) => new URL(call.url, 'http://localhost').pathname === '/api/tasks');
      const params = new URL(taskCall!.url, 'http://localhost').searchParams;
      expect(params.get('date_field')).toBe('updated_at');
      expect(params.get('date_start')).toBe(start);
      expect(params.get('date_end')).toBe(end);
      expect(params.get('running_only')).toBe('true');
      const facetCall = [...calls].reverse().find((call) => new URL(call.url, 'http://localhost').pathname === '/api/tasks/facets');
      const facetParams = new URL(facetCall!.url, 'http://localhost').searchParams;
      expect(facetParams.get('date_start')).toBe(start);
      expect(facetParams.get('date_end')).toBe(end);
      expect(facetParams.get('running_only')).toBe('true');
    });

    fireEvent.click(screen.getByLabelText('移除日期筛选'));
    await waitFor(() => {
      const taskCall = [...calls].reverse().find((call) => new URL(call.url, 'http://localhost').pathname === '/api/tasks');
      const params = new URL(taskCall!.url, 'http://localhost').searchParams;
      expect(params.has('date_field')).toBe(false);
      expect(params.get('running_only')).toBe('true');
    });
    fireEvent.click(screen.getByLabelText('移除正在运行筛选'));
    await waitFor(() => {
      const taskCall = [...calls].reverse().find((call) => new URL(call.url, 'http://localhost').pathname === '/api/tasks');
      expect(new URL(taskCall!.url, 'http://localhost').searchParams.has('running_only')).toBe(false);
    });
  });

  it('快捷日期范围选择近七天（含今天）', async () => {
    const calls: string[] = [];
    const fetchMock = vi.fn(async (input: string) => {
      calls.push(input);
      const path = new URL(input, 'http://localhost').pathname;
      return new Response(JSON.stringify(path === '/api/auth/list' ? { users: [] }
        : path === '/api/tasks/facets' ? { tasks: [], total: 0, facets: {} }
          : { tasks: [], total: 0, limit: 25, offset: 0 }), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByLabelText('按日期筛选'));
    fireEvent.click(screen.getByRole('button', { name: '近 7 天' }));
    const today = new Date();
    const expectedStart = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6);
    const expectedEnd = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
    const localDate = (value: Date) => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`;
    expect(screen.getByLabelText('开始日期')).toHaveValue(localDate(expectedStart));
    expect(screen.getByLabelText('结束日期')).toHaveValue(localDate(today));
    await waitFor(() => expect(calls.some((url) => new URL(url, 'http://localhost').searchParams.get('date_end')
      === expectedEnd.toISOString())).toBe(true));
    fireEvent.click(screen.getByLabelText('只看 Agent 正在运行的任务'));
    fireEvent.click(screen.getByRole('button', { name: '清除全部过滤' }));
    expect(screen.getByLabelText('开始日期')).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    await waitFor(() => {
      const taskCall = [...calls].reverse().find((url) => {
        const parsed = new URL(url, 'http://localhost');
        return parsed.pathname === '/api/tasks' && parsed.searchParams.get('limit') === '25';
      });
      const params = new URL(taskCall!, 'http://localhost').searchParams;
      expect(params.has('date_field')).toBe(false);
      expect(params.has('running_only')).toBe(false);
    });
  });

  it('多选任务筛选支持维度内 OR，并把未指派条件发送给服务端', async () => {
    const calls: Call[] = [];
    const fetchMock = vi.fn(async (input: string) => {
      calls.push({ url: input, method: 'GET' });
      const path = new URL(input, 'http://localhost').pathname;
      const body = path === '/api/auth/list' ? { users: [{ id: 'alice', name: 'Alice' }, { id: 'bob', name: 'Bob' }] }
        : path === '/api/agents' ? { agents: [{ id: 23, name: 'Agent 23' }] }
        : path === '/api/teams' ? { teams: [] }
        : path === '/api/projects' ? { projects: [{ id: 8, name: '项目 8' }, { id: 9, name: '项目 9' }] }
        : path === '/api/tasks/labels' ? { labels: [{ id: 4, name: '缺陷' }, { id: 5, name: '优化' }] }
        : { tasks: [], total: 0, limit: 25, offset: 0 };
      return new Response(JSON.stringify(body), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '列表' }));

    fireEvent.click(screen.getByLabelText('按状态筛选'));
    fireEvent.click(screen.getByLabelText('筛选状态 待做'));
    expect(screen.getByLabelText('筛选状态 待做')).toBeChecked();
    fireEvent.click(screen.getByLabelText('筛选状态 进行中'));
    fireEvent.click(screen.getByLabelText('按优先级筛选'));
    fireEvent.click(screen.getByLabelText('筛选优先级 高'));
    fireEvent.click(screen.getByLabelText('筛选优先级 普通'));
    fireEvent.click(screen.getByLabelText('按负责人筛选'));
    fireEvent.click(await screen.findByLabelText('筛选负责人 Alice'));
    fireEvent.click(await screen.findByLabelText('筛选负责人 Agent 23'));
    fireEvent.click(screen.getByLabelText('筛选未指派'));
    fireEvent.click(screen.getByLabelText('按创建者筛选'));
    fireEvent.click(screen.getByLabelText('筛选创建者 Alice'));
    fireEvent.click(screen.getByLabelText('筛选创建者 Bob'));
    fireEvent.click(screen.getByLabelText('按项目筛选'));
    fireEvent.click(await screen.findByLabelText('筛选项目 项目 8'));
    fireEvent.click(screen.getByLabelText('筛选无项目'));
    fireEvent.click(screen.getByLabelText('按标签筛选'));
    fireEvent.click(await screen.findByLabelText('筛选标签 缺陷'));
    fireEvent.click(await screen.findByLabelText('筛选标签 优化'));

    await waitFor(() => {
      const request = [...calls].reverse().find((call) => new URL(call.url, 'http://localhost').pathname === '/api/tasks');
      const params = new URL(request!.url, 'http://localhost').searchParams;
      expect(params.getAll('statuses')).toEqual(['todo', 'in_progress']);
      expect(params.getAll('priorities')).toEqual(['high', 'medium']);
      expect(params.getAll('assignees')).toEqual(['member:alice', 'agent:23']);
      expect(params.get('include_no_assignee')).toBe('true');
      expect(params.getAll('creators')).toEqual(['alice', 'bob']);
      expect(params.getAll('projects')).toEqual(['8']);
      expect(params.get('include_no_project')).toBe('true');
      expect(params.getAll('labels')).toEqual(['4', '5']);
    });

    fireEvent.click(screen.getByLabelText('移除状态筛选 待做'));
    await waitFor(() => {
      const request = [...calls].reverse().find((call) => new URL(call.url, 'http://localhost').pathname === '/api/tasks');
      expect(new URL(request!.url, 'http://localhost').searchParams.getAll('statuses')).toEqual(['in_progress']);
    });
  });

  it('看板和列表都把负责人、项目及归档排序条件发送到服务端', async () => {
    const calls: string[] = [];
    const fetchMock = vi.fn(async (input: string) => {
      calls.push(String(input));
      const path = new URL(String(input), 'http://localhost').pathname;
      const body = path === '/api/auth/list' ? { users: [] }
        : path === '/api/agents' ? { agents: [{ id: 23, name: 'Agent 23' }] }
        : path === '/api/teams' ? { teams: [] }
        : path === '/api/projects' ? { projects: [{ id: 8, name: '项目 8' }] }
        : path === '/api/tasks/labels' ? { labels: [{ id: 4, name: '缺陷', color: '#cc2233' }] }
        : { tasks: [], total: 0, limit: 8, offset: 0 };
      return new Response(JSON.stringify(body), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(screen.getByLabelText('按负责人筛选'));
    fireEvent.click(await screen.findByLabelText('筛选负责人 Agent 23'));
    fireEvent.click(screen.getByLabelText('按项目筛选'));
    fireEvent.click(await screen.findByLabelText('筛选项目 项目 8'));
    fireEvent.click(screen.getByLabelText('按标签筛选'));
    fireEvent.click(await screen.findByLabelText('筛选标签 缺陷'));
    fireEvent.click(screen.getByLabelText('包含已归档任务'));
    fireEvent.change(screen.getByLabelText('排序字段'), { target: { value: 'created_at' } });
    await waitFor(() => {
      const taskCall = [...calls].reverse().find((url) => new URL(url, 'http://localhost').pathname === '/api/tasks');
      const params = new URL(taskCall!, 'http://localhost').searchParams;
      expect(params.getAll('assignees')).toContain('agent:23');
      expect(params.getAll('projects')).toContain('8');
      expect(params.getAll('labels')).toContain('4');
      expect(params.get('include_archived')).toBe('true');
      expect(params.get('sort')).toBe('created_at');
    });
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    await waitFor(() => {
      const taskCalls = calls.filter((url) => new URL(url, 'http://localhost').pathname === '/api/tasks');
      const params = new URL(taskCalls[taskCalls.length - 1], 'http://localhost').searchParams;
      expect(params.getAll('assignees')).toContain('agent:23');
      expect(params.getAll('projects')).toContain('8');
      expect(params.getAll('labels')).toContain('4');
      expect(params.get('include_archived')).toBe('true');
      expect(params.get('sort')).toBe('created_at');
    });
  });

  it('将筛选条件发送到服务端，并按真实总数翻页', async () => {
    const calls: Call[] = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      calls.push({ url, method });
      const params = new URL(url, 'http://localhost').searchParams;
      const boardRequest = params.get('limit') === '500';
      const payload = boardRequest
        ? { tasks: [TASK()], total: 1 }
        : { tasks: [TASK({ title: '发布任务', status: 'done', due_date: '2026-11-20' })],
          total: 53, limit: 25, offset: Number(params.get('offset') || 0) };
      return new Response(JSON.stringify(payload), { status: 200, headers: { 'Content-Type': 'application/json' } });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '列表' }));
    await waitFor(() => expect(screen.getByRole('button', { name: '查看任务详情：发布任务' })).toBeInTheDocument());
    expect(screen.getByText('第 1 / 3 页')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('搜索任务'), { target: { value: '发布' } });
    fireEvent.click(screen.getByLabelText('按状态筛选'));
    fireEvent.click(screen.getByLabelText('筛选状态 已完成'));
    fireEvent.click(screen.getByLabelText('按优先级筛选'));
    fireEvent.click(screen.getByLabelText('筛选优先级 高'));
    fireEvent.change(screen.getByLabelText('按截止时间筛选'), { target: { value: 'upcoming' } });
    await waitFor(() => {
      const request = [...calls].reverse().find((call) => call.method === 'GET' && call.url.includes('offset='));
      const params = new URL(request?.url || '', 'http://localhost').searchParams;
      expect(params.get('q')).toBe('发布');
      expect(params.get('statuses')).toBe('done');
      expect(params.get('priorities')).toBe('high');
      expect(params.get('due')).toBe('upcoming');
    });

    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(calls.some((call) => call.url.includes('offset=25'))).toBe(true));
  });

  it('任务搜索结果显示命中的讨论片段，而不是把评论正文伪装成任务描述', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({
        id: 42, title: '讨论命中任务', description: '',
        match_source: 'comment', matched_snippet: '评论中的 deploy keyword',
        matched_comment_snippet: '发布计划提到 deploy keyword 周三上线',
      })], total: 1, limit: 25, offset: 0 } },
    });
    render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '列表' }));
    fireEvent.change(await screen.findByLabelText('搜索任务'), { target: { value: 'deploy keyword' } });

    expect(await screen.findByText('命中讨论')).toBeInTheDocument();
    expect(screen.getByText('发布计划提到 deploy keyword 周三上线')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '查看任务详情：讨论命中任务' })).toBeInTheDocument();
  });
});

describe('任务看板 · 跨服务端页完整读取', () => {
  it('拉取超过 API 单页上限的匹配任务，避免看板静默漏项', async () => {
    const calls: string[] = [];
    const fetchMock = vi.fn(async (input: string) => {
      calls.push(String(input));
      const url = new URL(String(input), 'http://localhost');
      const offset = Number(url.searchParams.get('offset') || 0);
      const tasks = offset === 0
        ? Array.from({ length: 500 }, (_, index) => TASK({ id: index + 1 }))
        : [TASK({ id: 501 })];
      return new Response(JSON.stringify({ tasks, total: 501, limit: 500, offset }), {
        status: 200, headers: { 'Content-Type': 'application/json' },
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    await useCollab.getState().fetchTasks();

    expect(useCollab.getState().tasks).toHaveLength(501);
    expect(calls).toHaveLength(2);
    expect(new URL(calls[0], 'http://localhost').searchParams.get('limit')).toBe('500');
    expect(new URL(calls[1], 'http://localhost').searchParams.get('offset')).toBe('500');
  });
});

describe('任务看板 · 服务端分页列', () => {
  it('一次请求各状态的当前页，并用服务端总数独立分页', async () => {
    const calls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (input: string) => {
      calls.push(String(input));
      const params = new URL(String(input), 'http://localhost').searchParams;
      const page = JSON.parse(params.get('board_pages') || '{}').todo || 0;
      const payload = { tasks: [TASK({ id: 101 + page, title: '待做页' + (page + 1), status: 'todo' })],
        status_totals: { todo: 17 }, total: 17, limit: 8, offset: 0 };
      return new Response(JSON.stringify(payload), { status: 200 });
    }));
    render(<Tasks />);
    const todoCol = screen.getByRole('region', { name: '待做任务' });
    await waitFor(() => expect(within(todoCol).getByText('17')).toBeInTheDocument());
    expect(calls.filter(url => url.startsWith('/api/tasks?'))).toHaveLength(1);
    expect(calls.some(url => url.includes('board_pages='))).toBe(true);
    fireEvent.click(within(todoCol).getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(calls.some((url) => {
      const params = new URL(url, 'http://localhost').searchParams;
      return params.get('limit') === '8' && JSON.parse(params.get('board_pages') || '{}').todo === 1;
    })).toBe(true));
  });
});

describe('任务看板 · 分组目录分页', () => {
  const groups = Array.from({ length: 20 }, (_, index) => ({
    key: String(index + 1), kind: 'label', label_id: index + 1,
    label: `标签 ${index + 1}`, count: 0,
  }));
  const routes = () => ({
    'GET /api/tasks': { body: { tasks: [], total: 0 } },
    'GET /api/tasks/groups': { body: { groups, total: 0, group_total: 21, limit: 20, offset: 0 } },
  });

  it('看板按标签分组时分页加载分组目录', async () => {
    const calls = mockApi(routes());
    render(<Tasks />);
    fireEvent.change(screen.getByLabelText('按列分组'), { target: { value: 'label' } });

    const pagination = await screen.findByLabelText('看板分组分页');
    expect(pagination).toHaveTextContent('第 1 / 2 组');
    expect(calls.some((call) => {
      const url = new URL(call.url, 'http://localhost');
      return url.pathname === '/api/tasks/groups' && url.searchParams.get('limit') === '20'
        && url.searchParams.get('offset') === '0';
    })).toBe(true);

    fireEvent.click(within(pagination).getByRole('button', { name: '下一组' }));
    await waitFor(() => expect(calls.some((call) => {
      const url = new URL(call.url, 'http://localhost');
      return url.pathname === '/api/tasks/groups' && url.searchParams.get('offset') === '20';
    })).toBe(true));
    await waitFor(() => expect(screen.getByLabelText('看板分组分页')).toHaveTextContent('第 2 / 2 组'));
  });

  it('列表分组目录也分页，翻页时保留按组任务分页', async () => {
    const calls = mockApi(routes());
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    fireEvent.change(screen.getByLabelText('按列表分组'), { target: { value: 'label' } });

    const pagination = await screen.findByLabelText('列表分组分页');
    expect(pagination).toHaveTextContent('第 1 / 2 组');
    expect(calls.some((call) => {
      const url = new URL(call.url, 'http://localhost');
      return url.pathname === '/api/tasks/groups' && url.searchParams.get('limit') === '20';
    })).toBe(true);
    fireEvent.click(within(pagination).getByRole('button', { name: '下一组' }));
    await waitFor(() => expect(calls.some((call) => {
      const url = new URL(call.url, 'http://localhost');
      return url.pathname === '/api/tasks/groups' && url.searchParams.get('offset') === '20';
    })).toBe(true));
    await waitFor(() => expect(screen.getByLabelText('列表分组分页')).toHaveTextContent('第 2 / 2 组'));
  });
});

describe('任务看板 · 指派三轨（board__assign-* / pp-assignee）', () => {
  it('选「团队」显示 Leader 承接语义，提交先弹两决定', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } },
      'GET /api/teams': { body: { teams: [{ id: 7, name: '代码评审', status: 'active', leader_agent_id: 5 }] } },
      'POST /api/tasks/1/assign': { body: { ok: true, task: TASK({ assignee_kind: 'team', assignee_id: '7' }) } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());

    fireEvent.click(within(card('修构建')).getByRole('button', { name: '指派' }));
    expect(picker()).toBeInTheDocument();
    // 三轨都在
    for (const label of ['人', 'Agent', '团队']) {
      expect(within(picker()).getByRole('button', { name: label })).toBeInTheDocument();
    }
    // 人轨默认文案：不产生 run
    expect(picker().textContent).toContain('不产生 run');

    fireEvent.click(within(picker()).getByRole('button', { name: '团队' }));
    expect(picker().textContent).toContain('团队 Leader 执行');

    await waitFor(() => expect(within(picker()).getByRole('option', { name: /代码评审/ })).toBeInTheDocument());
    fireEvent.change(within(picker()).getByLabelText('选择团队负责人'), { target: { value: '7' } });
    fireEvent.click(within(picker()).getByRole('button', { name: '确定指派' }));

    // v25 R25-8（board#md-assign-confirm）：点提交不直接开跑——先弹两决定
    await waitFor(() => expect(screen.getByText('指派确认 · 这次真的开跑谁？')).toBeInTheDocument());
    expect(lastPost(calls, '/assign')).toBeUndefined();   // 未点决定前不发写请求
    fireEvent.click(screen.getByRole('button', { name: '先不开工' }));

    await waitFor(() => {
      expect(lastPost(calls, '/assign')?.body).toMatchObject({
        assignee_kind: 'team', assignee_id: '7',
      });
    });
    expect(lastPost(calls, '/assign')?.body).not.toHaveProperty('start');  // 先不开工 = 不带 start
  });

  it('确认层「开始」= 显式运行请求：body 带 start:true', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } },
      'POST /api/tasks/dispatch-preview': { body: {
        ok: true, triggered: true, would_enqueue: true, reason: 'ready', agent_id: 5,
      } },
      'POST /api/tasks/1/assign': {
        body: { ok: true, task: TASK({ assignee_kind: 'agent', assignee_id: '5' }),
                run: { id: 9, run_id: 'assign-x', status: 'queued', agent_id: 5 } },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(within(card('修构建')).getByRole('button', { name: '指派' }));
    fireEvent.click(within(picker()).getByRole('button', { name: 'Agent' }));
    fireEvent.change(within(picker()).getByLabelText('负责人 ID'), { target: { value: '5' } });
    fireEvent.click(within(picker()).getByRole('button', { name: '确定指派' }));
    await waitFor(() => expect(screen.getByText('指派确认 · 这次真的开跑谁？')).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText(/将为 Agent #5 建立排队 run/)).toBeInTheDocument());
    expect(lastPost(calls, '/dispatch-preview')?.body).toMatchObject({
      event: 'assign', task_id: 1, assignee_kind: 'agent', assignee_id: '5',
    });
    // 已出停车闸（in_progress）→「开始」可点
    const startBtn = screen.getByRole('button', { name: '开始' });
    expect(startBtn).toBeEnabled();
    fireEvent.click(startBtn);
    await waitFor(() => expect(lastPost(calls, '/assign')?.body).toMatchObject({
      assignee_kind: 'agent', assignee_id: '5', start: true,
    }));
  });

  it('非终态 blocked 也可通过确认层开始运行', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ status: 'blocked', triage_state: 'triaged' })], total: 1 } },
      'POST /api/tasks/dispatch-preview': { body: {
        ok: true, triggered: true, would_enqueue: true, reason: 'ready', agent_id: 5,
      } },
      'POST /api/tasks/1/assign': { body: { ok: true, task: TASK(), run: { id: 10, status: 'queued' } } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(within(card('修构建')).getByRole('button', { name: '指派' }));
    fireEvent.click(within(picker()).getByRole('button', { name: 'Agent' }));
    fireEvent.change(within(picker()).getByLabelText('负责人 ID'), { target: { value: '5' } });
    fireEvent.click(within(picker()).getByRole('button', { name: '确定指派' }));
    await waitFor(() => expect(screen.getByText('指派确认 · 这次真的开跑谁？')).toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole('button', { name: '开始' })).toBeEnabled());
  });

  it('停车闸内（backlog）「开始」灰置，只留「先不开工」登记', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ status: 'backlog', status_category: 'unstarted' })], total: 1 } },
      'POST /api/tasks/1/assign': { body: { ok: true, task: TASK({ status: 'backlog' }) } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(within(card('修构建')).getByRole('button', { name: '指派' }));
    fireEvent.click(within(picker()).getByRole('button', { name: 'Agent' }));
    fireEvent.change(within(picker()).getByLabelText('负责人 ID'), { target: { value: '5' } });
    fireEvent.click(within(picker()).getByRole('button', { name: '确定指派' }));
    await waitFor(() => expect(screen.getByText('指派确认 · 这次真的开跑谁？')).toBeInTheDocument());
    expect(screen.getByRole('button', { name: '开始' })).toBeDisabled();   // 闸内不入队
    fireEvent.click(screen.getByRole('button', { name: '先不开工' }));      // 登记仍可以
    await waitFor(() => expect(lastPost(calls, '/assign')).toBeTruthy());
    expect(lastPost(calls, '/assign')?.body).not.toHaveProperty('start');
  });

  it('人轨不弹确认层（人不产生 run），提交即登记', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } },
      'POST /api/tasks/1/assign': { body: { ok: true, task: TASK({ assignee_kind: 'member', assignee_id: 'bob' }) } },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    fireEvent.click(within(card('修构建')).getByRole('button', { name: '指派' }));
    fireEvent.click(within(picker()).getByRole('button', { name: '人' }));
    fireEvent.change(within(picker()).getByLabelText('负责人 ID'), { target: { value: 'bob' } });
    fireEvent.click(within(picker()).getByRole('button', { name: '确定指派' }));
    await waitFor(() => expect(lastPost(calls, '/assign')).toBeTruthy());
    expect(screen.queryByText('指派确认 · 这次真的开跑谁？')).not.toBeInTheDocument();
  });

  it('指派失败把后端 detail 原样显示', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } },
      'POST /api/tasks/1/assign': {
        status: 400, body: { detail: 'runtime offline（心跳 > 75s）' },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());

    fireEvent.click(within(card('修构建')).getByRole('button', { name: '指派' }));
    fireEvent.click(within(picker()).getByRole('button', { name: 'Agent' }));
    fireEvent.change(within(picker()).getByLabelText('负责人 ID'), { target: { value: 'repo-hygiene' } });
    fireEvent.click(within(picker()).getByRole('button', { name: '确定指派' }));
    // v25 R25-8：Agent 轨先弹确认层；这里走「先不开工」仍打同一端点、detail 原样透传
    await waitFor(() => expect(screen.getByText('指派确认 · 这次真的开跑谁？')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '先不开工' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('runtime offline（心跳 > 75s）');
    });
  });
});

describe('任务看板 · 标记完成（board__mark-done）', () => {
  it('空证据仍可完成，但显示后端 warning 文案（警告式，不是 400）', async () => {
    const warning = '缺证据：done 建议补证据 + 请同伴复核（仅提醒，未阻断完成）';
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ status: 'in_review', status_category: 'started' })], total: 1 } },
      'POST /api/tasks/1/status': {
        body: {
          ok: true, task: TASK({ status: 'done', status_category: 'done', evidence_warned: true }),
          warnings: ['done_without_evidence'], evidence_warned: true, evidence_warning: warning,
        },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());

    fireEvent.change(within(card('修构建')).getByLabelText('更改任务 1 状态'), { target: { value: 'done' } });
    const form = document.querySelector('[aria-label="标记完成（附证据）"]') as HTMLElement;
    expect(form).toBeInTheDocument();
    expect(form.textContent).toContain('需证据 + 同伴复核');

    fireEvent.click(within(form).getByRole('button', { name: '确认完成' }));

    await waitFor(() => {
      // 空证据也发出完成请求（不硬拦）
      expect(lastPost(calls, '/status')?.body).toEqual({ status: 'done' });
    });
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('缺证据：done 建议补证据 + 请同伴复核');
    });
  });

  it('有证据时 label + ref 随请求发出，且不出现缺证据警告', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ status: 'in_review', status_category: 'started' })], total: 1 } },
      'POST /api/tasks/1/status': {
        body: {
          ok: true,
          task: TASK({ status: 'done', status_category: 'done', evidence: [{ label: 'npx tsc --noEmit → 0 errors', ref: 'run-8849' }] }),
          warnings: [], evidence_warned: false, evidence_warning: null,
        },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());

    fireEvent.change(within(card('修构建')).getByLabelText('更改任务 1 状态'), { target: { value: 'done' } });
    const form = document.querySelector('[aria-label="标记完成（附证据）"]') as HTMLElement;
    fireEvent.change(within(form).getByLabelText('证据 1 描述'), { target: { value: 'npx tsc --noEmit → 0 errors' } });
    fireEvent.change(within(form).getByLabelText('证据 1 引用'), { target: { value: 'run-8849' } });
    fireEvent.click(within(form).getByRole('button', { name: '确认完成' }));

    await waitFor(() => {
      expect(lastPost(calls, '/status')?.body).toEqual({
        status: 'done',
        evidence: [{ label: 'npx tsc --noEmit → 0 errors', ref: 'run-8849' }],
      });
    });
    expect(screen.queryByRole('alert')).toBeNull();
    expect((card('修构建').textContent || '')).not.toContain('缺证据');
  });

  it('「无证据提交」显式提交时不带 evidence（由后端按已存证据判定）', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ status: 'in_review' })], total: 1 } },
      'POST /api/tasks/1/status': {
        body: {
          ok: true, task: TASK({ status: 'done', status_category: 'done' }),
          warnings: ['done_without_evidence'], evidence_warned: true,
          evidence_warning: '缺证据：done 建议补证据 + 请同伴复核（仅提醒，未阻断完成）',
        },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());

    fireEvent.change(within(card('修构建')).getByLabelText('更改任务 1 状态'), { target: { value: 'done' } });
    const form = document.querySelector('[aria-label="标记完成（附证据）"]') as HTMLElement;
    fireEvent.click(within(form).getByRole('button', { name: '无证据提交（记为可疑完成）' }));

    await waitFor(() => {
      expect(lastPost(calls, '/status')?.body).toEqual({ status: 'done' });
    });
  });
});

describe('任务看板 · 视图过滤（board__af-109 / af-116）', () => {
  it('工作区视图栏回读个人隐藏与排序偏好，并将变更保存到服务端', async () => {
    useAuth.setState({ currentUser: { id: 'alice' } as any });
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [], total: 0 } },
      'GET /api/tasks/views': { body: { views: [
        { id: 4, name: '待验收', filters: { status: 'in_review' } },
        { id: 5, name: '阻塞项', filters: { status: 'blocked' } },
      ] } },
      'GET /api/tasks/view-preference': { body: { scope_type: 'workspace', scope_id: '1',
        prefs: { hidden: ['view:5'], order: ['view:4', 'builtin:all', 'view:5'] }, updated_at: '' } },
      'PUT /api/tasks/view-preference': { body: { scope_type: 'workspace', scope_id: '1', prefs: {} } },
    });
    render(<Tasks workspaceId={1} />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    await screen.findByRole('button', { name: '待验收' });
    const bar = screen.getByLabelText('任务视图栏');
    expect(within(bar).queryByRole('button', { name: '阻塞项' })).not.toBeInTheDocument();
    fireEvent.click(within(bar).getByRole('button', { name: '待验收' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'GET' &&
      call.url.startsWith('/api/tasks?') && call.url.includes('statuses=in_review'))).toBe(true));
    fireEvent.click(within(bar).getByText('管理视图栏'));
    fireEvent.click(within(bar).getByLabelText('显示阻塞项'));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/view-preference' &&
      call.method === 'PUT' && call.body?.prefs?.hidden?.length === 0)).toBe(true));
  });

  it('需我处理 / 负责人含 Agent 真打端点，且过滤状态可见可清', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK()], total: 1 } },
    });
    const { container } = render(<Tasks />);
    await waitFor(() => expect(card('修构建')).toBeInTheDocument());
    expect(lastTaskGet(calls)?.url).toContain('/api/tasks?');

    // 需我处理 = 与我有关 + 已受理
    fireEvent.click(screen.getByRole('button', { name: '需我处理' }));
    await waitFor(() => {
      const url = lastTaskGet(calls)?.url || '';
      expect(url).toContain('mine=true');
      expect(url).toContain('triage_state=triaged');
    });
    expect(container.textContent).toContain('已筛 1 项');
    expect(screen.getByRole('button', { name: '清除过滤：需我处理' })).toBeInTheDocument();

    // 负责人含 Agent
    fireEvent.click(screen.getByRole('button', { name: '负责人含 Agent' }));
    await waitFor(() => {
      const url = lastTaskGet(calls)?.url || '';
      expect(url).toContain('assignee_kind=agent');
      expect(url).toContain('mine=true');
    });

    // 逐条清除
    fireEvent.click(screen.getByRole('button', { name: '清除过滤：需我处理' }));
    await waitFor(() => {
      const url = lastTaskGet(calls)?.url || '';
      expect(url).not.toContain('mine=true');
      expect(url).toContain('assignee_kind=agent');
    });

    // 一键清除（先失效 5s 缓存，否则「回到全量」命中挂载时的同 URL 缓存、看不到新请求）
    invalidateCache();
    fireEvent.click(screen.getByRole('button', { name: '清除全部过滤' }));
    await waitFor(() => expect(lastTaskGet(calls)?.url).toContain('/api/tasks?'));
    expect(container.textContent).not.toContain('视图已收窄');
  });

  it('保存视图可以恢复筛选条件，并把当前筛选持久化到个人视图 API', async () => {
    const filters = {
      urgent: false, agentAssignee: false, search: 'fault', status: 'blocked', triage: '',
      priority: '', due: '', assigneeKind: '', assigneeId: '', projectId: '', labelId: '4',
      creatorId: '', boardGroupBy: 'label', tableGroupBy: 'priority',
      propertyFilters: { '12': [{ op: 'gte', value: '3.5' }] },
      includeArchived: false, sort: 'property:12', direction: 'desc',
    };
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ status: 'blocked', title: 'fault 重试' })], total: 1 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '__none__', kind: 'label', label: '无标签', count: 1 },
      ], total: 1, group_total: 1, limit: 500, offset: 0, has_more: false } },
      'GET /api/tasks/views': { body: { views: [{ id: 4, name: '阻塞故障', filters }] } },
      'PUT /api/tasks/views/4': { body: { view: { id: 4, name: '阻塞故障', filters } } },
      'POST /api/tasks/views': { status: 201, body: { view: { id: 5, name: '新保存视图', filters } } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    await screen.findByRole('option', { name: '阻塞故障' });

    fireEvent.change(screen.getByLabelText('已保存视图'), { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: '应用视图' }));
    await waitFor(() => expect(screen.getByLabelText('按列分组')).toHaveValue('label'));
    await waitFor(() => {
      const url = lastTaskGet(calls)?.url || '';
      expect(url).toContain('statuses=blocked');
      expect(url).toContain('q=fault');
      expect(url).toContain('label_id=4');
      expect(url).toContain('sort=property%3A12');
      expect(JSON.parse(new URL(url, 'http://localhost').searchParams.get('properties') || '{}'))
        .toEqual({ '12': [{ op: 'gte', value: '3.5' }] });
    });

    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    await waitFor(() => expect(screen.getByLabelText('按列表分组')).toHaveValue('priority'));

    fireEvent.change(screen.getByLabelText('搜索任务'), { target: { value: 'recheck' } });
    fireEvent.click(screen.getByRole('button', { name: '更新所选视图' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT' &&
      call.url === '/api/tasks/views/4' && call.body?.filters?.search === 'recheck' &&
      call.body?.filters?.propertyFilters?.['12']?.[0]?.op === 'gte' &&
      call.body?.filters?.sort === 'property:12' && call.body?.filters?.tableGroupBy === 'priority')).toBe(true));

    fireEvent.change(screen.getByLabelText('保存视图名称'), { target: { value: '重查任务' } });
    fireEvent.click(screen.getByRole('button', { name: '保存当前视图' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST' &&
      call.url === '/api/tasks/views' && call.body?.name === '重查任务' &&
      call.body?.filters?.search === 'recheck' &&
      call.body?.filters?.propertyFilters?.['12']?.[0]?.op === 'gte' &&
      call.body?.filters?.sort === 'property:12' && call.body?.filters?.tableGroupBy === 'priority')).toBe(true));
  });
});

describe('任务看板 · done 列证据 chip', () => {
  it('有证据显示证据 chip，无证据显示「缺证据」警告 chip + 补证据提示', async () => {
    mockApi({
      'GET /api/tasks': {
        body: {
          tasks: [
            TASK({
              id: 21, title: '能力分组三层树', status: 'done', status_category: 'done',
              evidence: [{ label: 'npx tsc --noEmit → 0 errors', ref: 'run-8849' }],
            }),
            TASK({
              id: 22, title: '可疑完成的任务', status: 'done', status_category: 'done',
              evidence: [], evidence_warned: true,
            }),
          ],
          total: 2,
        },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(card('能力分组三层树')).toBeInTheDocument());

    const withEvidence = card('能力分组三层树').textContent || '';
    expect(withEvidence).toContain('证据 · npx tsc --noEmit → 0 errors · run-8849');
    expect(withEvidence).not.toContain('缺证据');

    const withoutEvidence = card('可疑完成的任务').textContent || '';
    expect(withoutEvidence).toContain('缺少完成记录');
    expect(withoutEvidence).toContain('补证据 + 请同伴复核');
    expect(withoutEvidence).not.toContain('证据 ·');
  });
});

describe('任务看板 · 拖放状态列', () => {
  it('按人工排序将任务放到同列目标卡片之前，并持久化 position', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 51, title: '前置任务', status: 'todo', position: 10, revision: 2 }),
        TASK({ id: 52, title: '后置任务', status: 'todo', position: 20, revision: 1 }),
      ], total: 2 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    await waitFor(() => expect(lastTaskGet(calls)?.url).toContain('sort=position'));
    await screen.findByLabelText('任务 后置任务');

    fireEvent.dragStart(card('后置任务'));
    fireEvent.dragOver(card('前置任务'));
    fireEvent.drop(card('前置任务'));

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/52/move');
      expect(move?.body).toEqual({ before_id: null, after_id: 51, expected_revision: 1 });
    });
    const column = screen.getByRole('region', { name: '待做任务' });
    const cards = [...column.querySelectorAll('.task-column-list > article')];
    expect(cards.map((element) => element.getAttribute('aria-label'))).toEqual(['任务 后置任务', '任务 前置任务']);
  });

  it('放到其他状态列时同时更新状态和目标列位置', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 61, title: '待移动', status: 'todo', position: 3, revision: 3 }),
        TASK({ id: 62, title: '进行中已有任务', status: 'in_progress', position: 8, revision: 4 }),
      ], total: 2 } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    await waitFor(() => expect(lastTaskGet(calls)?.url).toContain('sort=position'));
    await screen.findByLabelText('任务 待移动');
    const target = screen.getByRole('region', { name: '进行中任务' });
    fireEvent.dragStart(card('待移动'));
    fireEvent.dragOver(target);
    fireEvent.drop(target);

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/61/move');
      expect(move?.body).toEqual({ status: 'in_progress', before_id: 62, after_id: null, expected_revision: 3 });
    });
    expect(within(target).getByLabelText('任务 待移动')).toBeInTheDocument();
  });

  it('服务端拒绝拖放时恢复原列并显示错误', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 71, title: '受保护任务', status: 'todo' })], total: 1 } },
      'PUT /api/tasks/71': { status: 403, body: { detail: '无权修改该任务' } },
    });
    render(<Tasks />);
    await screen.findByLabelText('任务 受保护任务');
    const target = screen.getByRole('region', { name: '进行中任务' });
    fireEvent.dragStart(card('受保护任务'));
    fireEvent.dragOver(target);
    fireEvent.drop(target);

    expect(await screen.findByRole('alert')).toHaveTextContent('无权修改该任务');
    expect(within(screen.getByRole('region', { name: '待做任务' })).getByLabelText('任务 受保护任务')).toBeInTheDocument();
    expect(within(target).queryByLabelText('任务 受保护任务')).not.toBeInTheDocument();
    expect(calls.some((call) => call.method === 'PUT' && call.url === '/api/tasks/71')).toBe(true);
  });

  it('拖到已完成列仍展示后端的证据提醒', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 81, title: '需要证据提醒', status: 'todo', position: 1 })], total: 1 } },
      'PUT /api/tasks/81': { body: { ok: true, evidence_warning: '缺证据：请补证据并请同伴复核' } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    await waitFor(() => expect(lastTaskGet(calls)?.url).toContain('sort=position'));
    await screen.findByLabelText('任务 需要证据提醒');
    const doneColumn = screen.getByRole('region', { name: '已完成任务' });
    fireEvent.dragStart(card('需要证据提醒'));
    fireEvent.dragOver(doneColumn);
    fireEvent.drop(doneColumn);

    expect(await screen.findByRole('status')).toHaveTextContent('缺证据：请补证据并请同伴复核');
    expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/81')?.body)
      .toMatchObject({ status: 'done' });
  });

  it('写入任务revision，并在409后回滚并重新读取服务器状态', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 91, title: '并发变更任务', status: 'todo', position: 1, revision: 6 })], total: 1 } },
      'PUT /api/tasks/91': { status: 409, body: { detail: '任务已被其他用户修改' } },
    });
    render(<Tasks />);
    await screen.findByLabelText('任务 并发变更任务');
    const previousReads = calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/tasks?')).length;
    const target = screen.getByRole('region', { name: '进行中任务' });
    fireEvent.dragStart(card('并发变更任务'));
    fireEvent.dragOver(target);
    fireEvent.drop(target);

    expect(await screen.findByRole('alert')).toHaveTextContent('任务已被其他用户修改');
    expect(calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/91')?.body)
      .toMatchObject({ status: 'in_progress', expected_revision: 6 });
    await waitFor(() => expect(calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/tasks?')).length)
      .toBeGreaterThan(previousReads));
    expect(within(screen.getByRole('region', { name: '待做任务' })).getByLabelText('任务 并发变更任务')).toBeInTheDocument();
    expect(within(target).queryByLabelText('任务 并发变更任务')).not.toBeInTheDocument();
  });

  it('泳道在同一条 lane 内按人工排序拖动状态列任务', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 101, title: '泳道先项', parent_id: 99, status: 'todo', position: 10 }),
        TASK({ id: 102, title: '泳道后项', parent_id: 99, status: 'todo', position: 20, revision: 1 }),
      ], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '99', kind: 'parent', parent_id: 99, label: '父任务 99', count: 2 },
      ], total: 2, group_total: 1, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'parent' } });
    const lane = await screen.findByRole('region', { name: '父任务 99泳道' });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    await waitFor(() => expect(calls.some((call) => call.url.startsWith('/api/tasks?') &&
      new URL(call.url, 'http://localhost').searchParams.get('sort') === 'position' &&
      new URL(call.url, 'http://localhost').searchParams.get('group_key') === '99')).toBe(true));
    const statusColumn = within(lane).getByRole('region', { name: '待做任务' });
    const otherStatusColumn = within(lane).getByRole('region', { name: '进行中任务' });
    fireEvent.dragStart(within(lane).getByLabelText('任务 泳道后项'));
    fireEvent.dragOver(within(lane).getByLabelText('任务 泳道先项'));
    expect(statusColumn).toHaveClass('is-drop-target');
    expect(otherStatusColumn).not.toHaveClass('is-drop-target');
    fireEvent.drop(within(lane).getByLabelText('任务 泳道先项'));

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/102/move');
      expect(move?.body).toEqual({ parent_id: 99, before_id: null, after_id: 101, expected_revision: 1 });
    });
    const cards = [...statusColumn.querySelectorAll('.task-swimlane-cards > article')];
    expect(cards.map((element) => element.getAttribute('aria-label'))).toEqual(['任务 泳道后项', '任务 泳道先项']);
  });

  it('泳道允许跨父任务 lane 移动并用目标 lane 相邻任务定位', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 201, title: '原父任务中的子任务', parent_id: 99, status: 'todo', position: 10, revision: 5 }),
        TASK({ id: 202, title: '目标父任务中的子任务', parent_id: 100, status: 'todo', position: 20, revision: 3 }),
      ], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '99', kind: 'parent', parent_id: 99, label: '父任务 99', count: 1 },
        { key: '100', kind: 'parent', parent_id: 100, label: '父任务 100', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'parent' } });
    const sourceLane = await screen.findByRole('region', { name: '父任务 99泳道' });
    const targetLane = await screen.findByRole('region', { name: '父任务 100泳道' });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    await waitFor(() => expect(lastTaskGet(calls)?.url).toContain('sort=position'));

    fireEvent.dragStart(within(sourceLane).getByLabelText('任务 原父任务中的子任务'));
    fireEvent.dragOver(within(targetLane).getByLabelText('任务 目标父任务中的子任务'));
    fireEvent.drop(within(targetLane).getByLabelText('任务 目标父任务中的子任务'));

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/201/move');
      expect(move?.body).toEqual({
        parent_id: 100, before_id: null, after_id: 202, expected_revision: 5,
      });
    });
  });

  it('泳道各状态单元格独立请求、计数和分页，不从泳道总页客户端拆列', async () => {
    const projectTasks = [
      ...Array.from({ length: 15 }, (_, index) => TASK({
        id: 300 + index, title: `项目待做 ${index + 1}`, project_id: 8,
        status: 'todo', position: index,
      })),
      ...Array.from({ length: 2 }, (_, index) => TASK({
        id: 330 + index, title: `项目进行中 ${index + 1}`, project_id: 8,
        status: 'in_progress', position: 30 + index,
      })),
    ];
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: projectTasks, total: projectTasks.length } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', label: '项目八', project_id: 8, count: 17 },
      ], total: 17, group_total: 1, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'project' } });

    const lane = await screen.findByRole('region', { name: '项目八泳道' });
    const todoCell = within(lane).getByRole('region', { name: '待做任务' });
    const inProgressCell = within(lane).getByRole('region', { name: '进行中任务' });
    await waitFor(() => expect(within(todoCell).getByText('项目待做 12')).toBeInTheDocument());
    expect(within(todoCell).queryByText('项目待做 13')).not.toBeInTheDocument();
    expect(within(todoCell).getByText('15')).toBeInTheDocument();
    expect(within(inProgressCell).getByText('项目进行中 1')).toBeInTheDocument();
    expect(within(inProgressCell).getByText('项目进行中 2')).toBeInTheDocument();

    await waitFor(() => {
      const cellRequests = calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/tasks?'))
        .map((call) => new URL(call.url, 'http://localhost').searchParams)
        .filter((params) => params.get('group_by') === 'project' && params.get('group_key') === '8');
      expect(new Set(cellRequests.map((params) => params.get('status')))
        .has('todo')).toBe(true);
      expect(new Set(cellRequests.map((params) => params.get('status')))
        .has('in_progress')).toBe(true);
    });

    fireEvent.click(within(todoCell).getByRole('button', { name: '下一页 项目八 待做' }));
    await waitFor(() => expect(within(todoCell).getByText('项目待做 13')).toBeInTheDocument());
    expect(within(todoCell).queryByText('项目待做 1')).not.toBeInTheDocument();
    await waitFor(() => expect(calls.some((call) => {
      if (call.method !== 'GET' || !call.url.startsWith('/api/tasks?')) return false;
      const params = new URL(call.url, 'http://localhost').searchParams;
      return params.get('group_by') === 'project' && params.get('group_key') === '8' &&
        params.get('status') === 'todo' && params.get('limit') === '12' && params.get('offset') === '12';
    })).toBe(true));
  });

  it('泳道可拖动排序，未加载的 lane 顺序保留且“无项目”固定在顶部', async () => {
    useAuth.setState({ currentUser: {
      id: 'alice', name: 'Alice', role: 'member', project_ids: [], custom_permissions: [],
      created_at: '', active: true,
    } });
    mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 241, title: '项目八任务', project_id: 8, status: 'todo' }),
        TASK({ id: 242, title: '项目九任务', project_id: 9, status: 'todo' }),
        TASK({ id: 243, title: '无项目任务', project_id: null, status: 'todo' }),
      ], total: 3 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '__none__', kind: 'project', label: '无项目', project_id: null, count: 1 },
        { key: '8', kind: 'project', label: '项目八', project_id: 8, count: 1 },
        { key: '9', kind: 'project', label: '项目九', project_id: 9, count: 1 },
      ], total: 3, group_total: 3, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组', { exact: true }), { target: { value: 'project' } });
    await waitFor(() => expect(document.querySelector('.task-swimlane-stack')).toBeInTheDocument());
    const stack = document.querySelector('.task-swimlane-stack') as HTMLElement;
    const laneTitles = () => [...stack.querySelectorAll('.task-swimlane-heading strong')].map((node) => node.textContent);
    await waitFor(() => expect(laneTitles()).toEqual(['无项目', '项目八', '项目九']));

    fireEvent.pointerDown(within(stack).getByRole('button', { name: '拖动泳道 项目九' }), { button: 0, pointerId: 1 });
    fireEvent.pointerUp(within(stack).getByRole('region', { name: '项目八泳道' }), { button: 0, pointerId: 1 });
    await waitFor(() => expect(laneTitles()).toEqual(['无项目', '项目九', '项目八']));
    const stored = JSON.parse(localStorage.getItem('agentflow:task-swimlane:v1:alice') || '{}');
    expect(stored.orderByGrouping.project).toEqual(['9', '8']);
  });

  it('泳道折叠状态按分组和用户隔离持久化', async () => {
    useAuth.setState({ currentUser: {
      id: 'alice', name: 'Alice', role: 'member', project_ids: [], custom_permissions: [],
      created_at: '', active: true,
    } });
    const routes = {
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 251, title: '可折叠任务', project_id: 8, status: 'todo' }),
      ], total: 1 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', label: '项目八', project_id: 8, count: 1 },
      ], total: 1, group_total: 1, limit: 20, offset: 0, has_more: false } },
    };
    const { unmount } = render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组', { exact: true }), { target: { value: 'project' } });
    let lane = await screen.findByRole('region', { name: '项目八泳道' });
    fireEvent.click(within(lane).getByRole('button', { name: '折叠泳道 项目八' }));
    await waitFor(() => expect(within(lane).queryByLabelText('待做任务')).not.toBeInTheDocument());
    expect(JSON.parse(localStorage.getItem('agentflow:task-swimlane:v1:alice') || '{}')
      .collapsedByGrouping.project).toEqual(['8']);
    unmount();

    mockApi(routes);
    const secondRender = render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组', { exact: true }), { target: { value: 'project' } });
    lane = await screen.findByRole('region', { name: '项目八泳道' });
    expect(within(lane).getByRole('button', { name: '展开泳道 项目八' })).toBeInTheDocument();
    expect(within(lane).queryByLabelText('待做任务')).not.toBeInTheDocument();

    secondRender.unmount();
    useAuth.setState({ currentUser: {
      id: 'bob', name: 'Bob', role: 'member', project_ids: [], custom_permissions: [],
      created_at: '', active: true,
    } });
    mockApi(routes);
    render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组', { exact: true }), { target: { value: 'project' } });
    lane = await screen.findByRole('region', { name: '项目八泳道' });
    expect(within(lane).getByRole('button', { name: '折叠泳道 项目八' })).toBeInTheDocument();
    expect(within(lane).getByRole('region', { name: '待做任务' })).toBeInTheDocument();
  });

  it('父任务泳道的无父任务和不可见父任务 fallback 固定且不可重排', async () => {
    useAuth.setState({ currentUser: {
      id: 'alice', name: 'Alice', role: 'member', project_ids: [], custom_permissions: [],
      created_at: '', active: true,
    } });
    mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 261, title: '无父任务卡片', parent_id: null, status: 'todo' }),
        TASK({ id: 262, title: '不可见父任务卡片', parent_id: 404, status: 'todo' }),
        TASK({ id: 263, title: '普通父任务卡片', parent_id: 100, status: 'todo' }),
      ], total: 3 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '__none__', kind: 'parent', label: '无父任务', parent_id: null, count: 1 },
        { key: '404', kind: 'parent', label: '不可见父任务', parent_id: 404, count: 1 },
        { key: '100', kind: 'parent', label: '普通父任务', parent_id: 100, count: 1 },
      ], total: 3, group_total: 3, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组', { exact: true }), { target: { value: 'parent' } });
    const noParentLane = await screen.findByRole('region', { name: '无父任务泳道' });
    const orphanLane = await screen.findByRole('region', { name: '不可见父任务泳道' });
    const normalLane = await screen.findByRole('region', { name: '普通父任务泳道' });
    expect(within(noParentLane).queryByRole('button', { name: '拖动泳道 无父任务' })).not.toBeInTheDocument();
    expect(within(orphanLane).queryByRole('button', { name: '拖动泳道 不可见父任务' })).not.toBeInTheDocument();
    const normalHandle = within(normalLane).getByRole('button', { name: '拖动泳道 普通父任务' });
    fireEvent.dragStart(normalHandle);
    fireEvent.drop(noParentLane);
    expect(JSON.parse(localStorage.getItem('agentflow:task-swimlane:v1:alice') || '{}')
      .orderByGrouping.parent).toEqual([]);
  });

  it('项目泳道 drop 同时改项目归属并使用目标泳道锚点', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 211, title: '项目泳道源任务', project_id: 8, status: 'todo', position: 10, revision: 2 }),
        TASK({ id: 212, title: '项目泳道目标任务', project_id: 9, status: 'todo', position: 20, revision: 4 }),
      ], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '8', kind: 'project', project_id: 8, label: '项目八', count: 1 },
        { key: '9', kind: 'project', project_id: 9, label: '项目九', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'project' } });
    const sourceLane = await screen.findByRole('region', { name: '项目八泳道' });
    const targetLane = await screen.findByRole('region', { name: '项目九泳道' });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    fireEvent.dragStart(within(sourceLane).getByLabelText('任务 项目泳道源任务'));
    fireEvent.drop(within(targetLane).getByLabelText('任务 项目泳道目标任务'));

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/211/move');
      expect(move?.body).toEqual({ project_id: 9, before_id: null, after_id: 212, expected_revision: 2 });
    });
  });

  it('负责人泳道 drop 改指派，未指派 lane 显式发送 null', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 221, title: '负责人泳道源任务', assignee_kind: 'member', assignee_id: 'alice', status: 'todo', position: 10, revision: 2 }),
        TASK({ id: 222, title: '未指派目标任务', assignee_kind: null, assignee_id: null, status: 'todo', position: 20, revision: 4 }),
      ], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: 'member:alice', kind: 'assignee', assignee_kind: 'member', assignee_id: 'alice', label: 'Alice', count: 1 },
        { key: '__none__', kind: 'assignee', assignee_kind: null, assignee_id: null, label: '未指派', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'assignee' } });
    const sourceLane = await screen.findByRole('region', { name: 'Alice泳道' });
    const targetLane = await screen.findByRole('region', { name: '未指派泳道' });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    fireEvent.dragStart(within(sourceLane).getByLabelText('任务 负责人泳道源任务'));
    fireEvent.drop(within(targetLane).getByLabelText('任务 未指派目标任务'));

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/221/move');
      expect(move?.body).toEqual({
        assignee_kind: null, assignee_id: null,
        before_id: null, after_id: 222, expected_revision: 2,
      });
    });
  });

  it('未按位置排序时仍可在同一泳道切换状态列', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 231, title: '泳道状态列移动', parent_id: 99, status: 'todo', position: 10, revision: 6 }),
        TASK({ id: 232, title: '目标状态任务', parent_id: 99, status: 'in_progress', position: 20, revision: 2 }),
      ], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '99', kind: 'parent', parent_id: 99, label: '状态移动父任务', count: 2 },
      ], total: 2, group_total: 1, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'parent' } });
    const lane = await screen.findByRole('region', { name: '状态移动父任务泳道' });
    fireEvent.dragStart(within(lane).getByLabelText('任务 泳道状态列移动'));
    fireEvent.drop(within(lane).getByLabelText('任务 目标状态任务'));

    await waitFor(() => {
      const move = calls.find((call) => call.method === 'PUT' && call.url === '/api/tasks/231');
      expect(move?.body).toEqual({ status: 'in_progress', expected_revision: 6 });
    });
  });

  it('父任务不可见的 fallback 泳道不可作为拖放来源或目标', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 241, title: '不可见父任务中的子任务', parent_id: 404, status: 'todo', revision: 2 }),
        TASK({ id: 242, title: '正常父任务中的子任务', parent_id: 100, status: 'todo', revision: 3 }),
      ], total: 2 } },
      'GET /api/tasks/groups': { body: { groups: [
        { key: '404', kind: 'parent', parent_id: 404, label: '不可见父任务', count: 1 },
        { key: '100', kind: 'parent', parent_id: 100, label: '正常父任务', count: 1 },
      ], total: 2, group_total: 2, limit: 20, offset: 0, has_more: false } },
    });
    render(<Tasks />);
    fireEvent.click(screen.getByRole('button', { name: /视图与高级筛选/ }));
    fireEvent.click(await screen.findByRole('button', { name: '泳道' }));
    fireEvent.change(await screen.findByLabelText('泳道分组'), { target: { value: 'parent' } });
    const sourceLane = await screen.findByRole('region', { name: '不可见父任务泳道' });
    const targetLane = await screen.findByRole('region', { name: '正常父任务泳道' });
    fireEvent.change(await screen.findByLabelText('排序字段'), { target: { value: 'position' } });
    fireEvent.dragStart(within(sourceLane).getByLabelText('任务 不可见父任务中的子任务'));
    fireEvent.drop(within(targetLane).getByLabelText('任务 正常父任务中的子任务'));

    expect(calls.some((call) => call.method === 'POST' && call.url.endsWith('/move'))).toBe(false);
  });

  it('批量更新携带每条任务的revision映射', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [
        TASK({ id: 111, title: '批量任务一', status: 'todo', revision: 4 }),
        TASK({ id: 112, title: '批量任务二', status: 'todo', revision: 9 }),
      ], total: 2 } },
    });
    render(<Tasks />);
    await screen.findByLabelText('任务 批量任务一');
    fireEvent.click(screen.getByLabelText('选择任务 111'));
    fireEvent.click(screen.getByLabelText('选择任务 112'));
    fireEvent.click(screen.getByRole('button', { name: '应用到所选任务' }));

    await waitFor(() => {
      const batch = calls.find((call) => call.method === 'POST' && call.url === '/api/tasks/batch');
      expect(batch?.body?.expected_revisions).toEqual({ '111': 4, '112': 9 });
    });
  });

  it('批量更新遇到409后提示冲突并刷新任务列表', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 121, title: '批量冲突任务', status: 'todo', revision: 5 })], total: 1 } },
      'POST /api/tasks/batch': { status: 409, body: { detail: '任务已被其他操作更新，请重新加载后重试' } },
    });
    render(<Tasks />);
    await screen.findByLabelText('任务 批量冲突任务');
    const previousReads = calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/tasks?')).length;
    fireEvent.click(screen.getByLabelText('选择任务 121'));
    fireEvent.click(screen.getByRole('button', { name: '应用到所选任务' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('任务已被其他操作更新');
    await waitFor(() => expect(calls.filter((call) => call.method === 'GET' && call.url.startsWith('/api/tasks?')).length)
      .toBeGreaterThan(previousReads));
  });
});
