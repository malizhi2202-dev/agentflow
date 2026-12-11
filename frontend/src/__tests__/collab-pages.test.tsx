import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import Tasks from '../pages/Tasks';
import Inbox from '../pages/Inbox';
import { useCollab } from '../stores/collab';
import { invalidateCache } from '../utils/requestDedup';

const TASK = (over: Partial<any> = {}) => ({
  id: 1, title: '修构建', description: '', status: 'in_progress',
  status_category: 'started', triage_state: 'triaged',
  assignee_kind: 'member', assignee_id: 'bob', priority: 60,
  due_date: null, squad_id: null, is_leader_task: false, evidence: [],
  evidence_warned: false, originator_id: 'alice', accountable_id: 'alice',
  parent_id: null, created_at: '2026-10-24T00:00:00', updated_at: '2026-10-24T00:00:00',
  ...over,
});

const INBOX = (over: Partial<any> = {}) => ({
  id: 1, work_item_id: 7, event_type: 'assigned', relation: 'responsible',
  title: '修复构建', body: '指派给你', action_required: true, has_failure: false,
  merged_count: 1, read: false, archived: false, read_at: null,
  updated_at: '2026-10-24T00:00:00', ...over,
});

/** 路由式 fetch mock：按 method+url 返回 JSON，并记录调用。 */
function mockApi(routes: Record<string, { status?: number; body: any }>) {
  const calls: { url: string; method: string; body?: any }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: String(url), method, body });
    const parsedUrl = new URL(String(url), 'http://localhost');
    const key = `${method} ${parsedUrl.pathname}`;
    // Tests that do not cover saved views still get the real empty-list shape.
    const defaultRoutes: Record<string, { body: any }> = {
      'GET /api/tasks/views': { body: { views: [] } },
    };
    const found = routes[`${method} ${String(url)}`] ?? routes[key] ?? defaultRoutes[key];
    let hit = found || { status: 404, body: { detail: `no mock for ${key}` } };
    // Keep the task-list mock faithful to GET /api/tasks query semantics. The
    // board now requests each status column independently, so returning the
    // same unfiltered fixture for every query would duplicate cards unlike the
    // real server.
    if (method === 'GET' && parsedUrl.pathname === '/api/tasks' && found?.body?.tasks) {
      const params = parsedUrl.searchParams;
      const allTasks = found.body.tasks as any[];
      const filteredTasks = allTasks.filter((task) => {
        const status = params.get('status');
        const triage = params.get('triage_state');
        const assigneeKind = params.get('assignee_kind');
        const assigneeId = params.get('assignee_id');
        const projectId = params.get('project_id');
        const priority = params.get('priority');
        return (!status || task.status === status)
          && (!triage || task.triage_state === triage)
          && (!assigneeKind || task.assignee_kind === assigneeKind)
          && (!assigneeId || String(task.assignee_id) === assigneeId)
          && (!projectId || String(task.project_id) === projectId)
          && (!priority || String(task.priority) === priority);
      });
      const offset = Number(params.get('offset') || 0);
      const limit = Number(params.get('limit') || filteredTasks.length || 500);
      hit = {
        ...found,
        body: { ...found.body, tasks: filteredTasks.slice(offset, offset + limit), total: filteredTasks.length },
      };
    }
    // dedupedFetch 会 res.clone()——mock 必须提供 clone（返回自身即可，body 可重复读）
    const res: any = {
      ok: (hit.status ?? 200) < 400,
      status: hit.status ?? 200,
      headers: new Map(),
      json: async () => hit.body,
      text: async () => JSON.stringify(hit.body),
    };
    res.clone = () => res;
    return res as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

describe('任务看板（/api/tasks）', () => {
  beforeEach(() => {
    invalidateCache();
    vi.clearAllMocks();
    useCollab.setState({
      tasks: [], tasksError: null, tasksLoading: false,
      actionRequired: [], muted: [], unreadCount: 0, inboxError: null, inboxLoading: false,
    });
  });

  it('显示七个独立状态列和单一状态筛选，并显示 done 缺证据警告', async () => {
    mockApi({
      'GET /api/tasks': {
        body: {
          tasks: [
            TASK({ id: 1, title: '修构建', status: 'in_progress' }),
            TASK({ id: 2, title: '写文档', status: 'in_review' }),
            TASK({ id: 3, title: '上线', status: 'done', evidence_warned: true }),
            TASK({ id: 4, title: '待分诊的', status: 'backlog', triage_state: 'needs_triage' }),
          ],
          total: 4,
        },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(screen.getByText('修构建')).toBeInTheDocument());
    expect(screen.queryByRole('navigation', { name: '七种任务状态' })).toBeNull();
    expect(screen.getAllByLabelText('按状态筛选')).toHaveLength(1);
    for (const label of ['待开始', '待做', '进行中', '待验收', '阻塞', '已完成', '已取消']) {
      expect(screen.getByRole('region', { name: `${label}任务` })).toBeInTheDocument();
    }
    expect(screen.getByText('缺少完成记录')).toBeInTheDocument();
    expect(screen.getByTitle('确认受理')).toBeInTheDocument();
  });

  it('新建任务：五档优先级按 priority_level 提交并重新拉列表', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [], total: 0 } },
      'POST /api/tasks': { body: { ok: true, task: TASK({ id: 9 }) } },
    });
    render(<Tasks />);
    await waitFor(() => expect(screen.getByText('还没有任务。点「新建任务」开始。')).toBeInTheDocument());

    fireEvent.click(screen.getByText('新建任务'));
    fireEvent.change(screen.getByLabelText('任务标题'), { target: { value: '新任务' } });
    fireEvent.change(screen.getByLabelText('任务优先级'), { target: { value: 'urgent' } });
    fireEvent.change(screen.getByLabelText('负责人 ID'), { target: { value: 'bob' } });
    fireEvent.click(screen.getByText('创建'));

    await waitFor(() => {
      const post = calls.find((c) => c.method === 'POST' && c.url === '/api/tasks');
      expect(post?.body).toMatchObject({ title: '新任务', priority_level: 'urgent', assignee_kind: 'member', assignee_id: 'bob' });
      expect(post?.body).not.toHaveProperty('priority');
    });
    // 创建后必须刷新（写后读）
    expect(calls.filter((c) => c.method === 'GET' && c.url.startsWith('/api/tasks')).length).toBeGreaterThan(1);
  });

  it('非法状态转移：把后端 400 的业务文案显示出来，而不是吞掉', async () => {
    mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 5, status: 'backlog' })], total: 1 } },
      'POST /api/tasks/5/status': {
        status: 400, body: { detail: '不允许的状态转移: backlog → done' },
      },
    });
    render(<Tasks />);
    await waitFor(() => expect(screen.getByText('修构建')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('更改任务 5 状态'), { target: { value: 'todo' } });
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('不允许的状态转移: backlog → done');
    });
  });

  it('列表显示五档优先级文案，并按 priority_level 批量更改', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 5, priority: 100, priority_level: 'urgent', start_date: '2026-03-01' }), TASK({ id: 6, title: '补充测试' })], total: 2 } },
      'POST /api/tasks/batch': { body: { ok: true, updated: 2, tasks: [] } },
    });
    render(<Tasks />);
    await waitFor(() => expect(screen.getByText('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    expect(await screen.findByText('优先级 紧急')).toBeInTheDocument();
    expect(screen.getByText('开始 2026-03-01')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText('选择任务 5')).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText('选择任务 5'));
    fireEvent.click(screen.getByLabelText('选择任务 6'));
    expect(screen.getByText('已选择 2 条任务')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('批量操作'), { target: { value: 'priority' } });
    fireEvent.change(screen.getByLabelText('批量优先级'), { target: { value: 'urgent' } });
    fireEvent.click(screen.getByRole('button', { name: '应用到所选任务' }));
    await waitFor(() => expect(calls.find((call) => call.url === '/api/tasks/batch')?.body).toEqual({
      ids: [5, 6], updates: { priority_level: 'urgent' },
    }));
  });

  it('批量删除需要二次确认，并把已选任务交给删除端点', async () => {
    const calls = mockApi({
      'GET /api/tasks': { body: { tasks: [TASK({ id: 5 })], total: 1 } },
      'POST /api/tasks/batch-delete': { body: { ok: true, deleted: 1 } },
    });
    render(<Tasks />);
    await waitFor(() => expect(screen.getByText('修构建')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: '列表' }));
    await waitFor(() => expect(screen.getByLabelText('选择任务 5')).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText('选择任务 5'));
    fireEvent.change(screen.getByLabelText('批量操作'), { target: { value: 'delete' } });
    fireEvent.click(screen.getByRole('button', { name: '删除所选任务' }));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('不可撤销');
    fireEvent.click(screen.getByRole('button', { name: '确认永久删除' }));
    await waitFor(() => expect(calls.find((call) => call.url === '/api/tasks/batch-delete')?.body).toEqual({ ids: [5] }));
  });
});

describe('收件箱（/api/inbox）', () => {
  beforeEach(() => {
    invalidateCache();
    vi.clearAllMocks();
    useCollab.setState({
      tasks: [], tasksError: null, tasksLoading: false,
      actionRequired: [], muted: [], unreadCount: 0, inboxError: null, inboxLoading: false,
    });
  });

  it('长正文默认摘要，可用键盘展开收起且不打开或标读通知', async () => {
    const body = '项目验收结果：' + '需要检查的详细内容。'.repeat(45) + '正文末尾标记';
    const calls = mockApi({
      'GET /api/inbox': { body: { action_required: [INBOX({body, event_type: 'review_requested'})],
        muted: [], total: 1, unread_count: 1, unarchived_count: 1 } },
    });
    const onOpenTask = vi.fn();
    render(<Inbox onOpenTask={onOpenTask} />);
    const expand = await screen.findByRole('button', {name: '展开全文'});
    expect(expand).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText(body)).not.toBeInTheDocument();
    expect(screen.getByText('请求评审')).toBeInTheDocument();
    fireEvent.keyDown(expand, {key: 'Enter'});
    fireEvent.click(expand);
    expect(screen.getByText(body)).toBeInTheDocument();
    const collapse = screen.getByRole('button', {name: '收起全文'});
    expect(collapse).toHaveAttribute('aria-expanded', 'true');
    fireEvent.click(collapse);
    expect(screen.queryByText(body)).not.toBeInTheDocument();
    expect(onOpenTask).not.toHaveBeenCalled();
    expect(calls.some(c => c.method === 'POST')).toBe(false);
    expect(screen.queryByText(/指针/)).not.toBeInTheDocument();
  });

  it('分两组渲染并显示未读/需处理计数', async () => {
    mockApi({
      'GET /api/inbox': {
        body: {
          action_required: [INBOX({ id: 1, title: '修复构建' })],
          muted: [INBOX({ id: 2, title: '状态变化', action_required: false, read: true })],
          total: 2, unread_count: 1, unarchived_count: 2,
        },
      },
    });
    render(<Inbox />);
    await waitFor(() => expect(screen.getByText('修复构建')).toBeInTheDocument());
    expect(screen.getByText(/未读 1 · 需我处理 1/)).toBeInTheDocument();
    expect(screen.getByText('需我处理（1）')).toBeInTheDocument();
    expect(screen.getByText('其余通知（1）')).toBeInTheDocument();
  });

  it('自动化熔断通知提供入口打开对应自动化', async () => {
    const openAutomation = vi.fn();
    mockApi({
      'GET /api/inbox': {
        body: {
          action_required: [INBOX({
            id: 21, work_item_id: null, automation_id: 9,
            event_type: 'automation', title: '自动化已自动暂停',
          })],
          muted: [], total: 1, unread_count: 1, unarchived_count: 1,
        },
      },
    });
    render(<Inbox onOpenAutomation={openAutomation} />);

    fireEvent.click(await screen.findByRole('button', { name: '打开自动化 #9' }));

    expect(openAutomation).toHaveBeenCalledWith(9);
  });

  it('单条标读只打 read 接口并刷新', async () => {
    const calls = mockApi({
      'GET /api/inbox': { body: { action_required: [INBOX({ id: 3 })], muted: [], total: 1, unread_count: 1, unarchived_count: 1 } },
      'POST /api/inbox/3/read': { body: { ok: true, item: INBOX({ id: 3, read: true }) } },
    });
    render(<Inbox />);
    await waitFor(() => expect(screen.getByTitle('标为已读')).toBeInTheDocument());
    fireEvent.click(screen.getByTitle('标为已读'));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.url === '/api/inbox/3/read')).toBe(true);
    });
    expect(calls.filter((c) => c.method === 'GET' && c.url.startsWith('/api/inbox')).length).toBeGreaterThan(1);
  });

  it('已读通知可标为未读，归档视图可取消归档', async () => {
    const firstArchivePage = Array.from({ length: 20 }, (_, index) => INBOX({
      id: 9 + index, read: true, archived: true,
      title: index === 0 ? '已归档通知' : `归档通知 ${index + 1}`,
    }));
    const calls = mockApi({
      'GET /api/inbox': { body: { action_required: [], muted: [INBOX({ id: 8, read: true })], total: 1, unread_count: 0, unarchived_count: 1 } },
      'GET /api/inbox/archived/page?limit=20&offset=0': { body: { items: firstArchivePage, total: 21, limit: 20, offset: 0, has_more: true } },
      'GET /api/inbox/archived/page?limit=20&offset=20': { body: { items: [INBOX({ id: 29, read: true, archived: true, title: '第二页通知' })], total: 21, limit: 20, offset: 20, has_more: false } },
      'POST /api/inbox/8/unread': { body: { ok: true, item: INBOX({ id: 8, read: false }) } },
      'POST /api/inbox/29/unarchive': { body: { ok: true, item: INBOX({ id: 29, read: true, archived: false }) } },
    });
    render(<Inbox />);
    await waitFor(() => expect(screen.getByTitle('标为未读')).toBeInTheDocument());
    fireEvent.click(screen.getByTitle('标为未读'));
    await waitFor(() => expect(calls.some(c => c.method === 'POST' && c.url === '/api/inbox/8/unread')).toBe(true));

    fireEvent.click(screen.getByRole('button', { name: '已归档' }));
    await screen.findByText('已归档通知');
    expect(calls.some(c => c.method === 'GET' && c.url === '/api/inbox/archived/page?limit=20&offset=0')).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await screen.findByText('第二页通知');
    expect(calls.some(c => c.method === 'GET' && c.url === '/api/inbox/archived/page?limit=20&offset=20')).toBe(true);
    fireEvent.click(screen.getByTitle('取消归档'));
    await waitFor(() => expect(calls.some(c => c.method === 'POST' && c.url === '/api/inbox/29/unarchive')).toBe(true));
  });

  it('归档通知使用服务端分面筛选并重置分页', async () => {
    const calls = mockApi({
      'GET /api/inbox': { body: { action_required: [], muted: [], total: 0, unread_count: 0, unarchived_count: 0 } },
      'GET /api/inbox/archived/page': { body: { items: [INBOX({ archived: true })], total: 1, limit: 20, offset: 0, has_more: false } },
      'GET /api/inbox/archived/facets': { body: {
        statuses: { todo: 3 }, priorities: { high: 2 },
        actors: { 'member:alice': 2, unknown: 1 }, unread_count: 2,
      } },
    });
    render(<Inbox />);
    fireEvent.click(await screen.findByRole('button', { name: '已归档' }));
    const statusFilter = await screen.findByLabelText('归档状态 · 待做 · 3');
    fireEvent.click(statusFilter);

    await waitFor(() => expect(calls.some(call => {
      if (call.method !== 'GET' || !call.url.startsWith('/api/inbox/archived/page?')) return false;
      const params = new URL(call.url, 'http://localhost').searchParams;
      return params.get('statuses') === 'todo' && params.get('offset') === '0';
    })).toBe(true));
    expect(calls.some(call => call.method === 'GET' && call.url.startsWith('/api/inbox/archived/facets'))).toBe(true);
  });

  it('批量动作显示条数，失败时报错', async () => {
    mockApi({
      'GET /api/inbox': { body: { action_required: [], muted: [], total: 0, unread_count: 0, unarchived_count: 0 } },
      'POST /api/inbox/read-all': { body: { ok: true, count: 4 } },
    });
    render(<Inbox />);
    await waitFor(() => expect(screen.getByText('全部标读')).toBeInTheDocument());
    fireEvent.click(screen.getByText('全部标读'));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('全部标读：4 条'));
  });

  it('按当前工作区读取通知偏好并原子保存单个类别', async () => {
    const calls = mockApi({
      'GET /api/inbox': { body: { action_required: [], muted: [], total: 0, unread_count: 0, unarchived_count: 0 } },
      'GET /api/notification-preferences': { body: { workspace_id: 1, preferences: {} } },
      'PATCH /api/notification-preferences': { body: { workspace_id: 1, preferences: { comments: 'muted' } } },
    });
    render(<Inbox />);
    fireEvent.click(await screen.findByRole('button', { name: '通知偏好' }));
    const comments = await screen.findByRole('combobox', { name: '任务评论' });
    fireEvent.change(comments, { target: { value: 'muted' } });
    await waitFor(() => expect(calls.some(call => call.method === 'PATCH'
      && call.url === '/api/notification-preferences'
      && call.body?.preferences?.comments === 'muted')).toBe(true));
  });
});
