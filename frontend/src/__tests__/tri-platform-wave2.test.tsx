import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import Workbench from '../pages/Workbench';
import TaskDetail from '../pages/TaskDetail';
import GroupChat from '../components/chat/GroupChat';
import { useAuth } from '../stores/auth';
import { useGroupChat } from '../stores/groupChat';
import { invalidateCache } from '../utils/requestDedup';

describe('Wave 2 · 行动优先工作台、任务详情全量能力与群聊待我处理', () => {
  beforeEach(() => {
    invalidateCache();
    useAuth.setState({
      isAdmin: true,
      currentUser: { id: 'alice', name: 'Alice', role: 'admin', must_change_password: false } as any,
    });
  });

  afterEach(() => {
    cleanup();
    useGroupChat.getState().close();
    vi.unstubAllGlobals();
    invalidateCache();
  });

  it('工作台支持需求解析规格创建与一键派发父子任务，并展示置顶任务与待审批', async () => {
    const calls: Array<{ method: string; url: string; body?: any }> = [];
    const onOpenTask = vi.fn();

    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, url: String(url), body });

      let payload: any = {};
      if (url.startsWith('/api/approvals?')) {
        payload = { approvals: [{ id: 9, agent_id: 3, status: 'pending', form_data: { title: '数据库迁移上线审批' }, created_at: '2026-12-07T00:00:00Z' }], total: 1 };
      } else if (url === '/api/tasks/pinned') {
        payload = { tasks: [{ id: 88, identifier: 'AF-88', title: '置顶架构评审任务', status: 'in_progress' }] };
      } else if (url.startsWith('/api/requirement-specs') && method === 'GET') {
        payload = { specs: [] };
      } else if (url === '/api/requirement-specs' && method === 'POST') {
        payload = {
          ok: true,
          spec: {
            id: 12,
            title: '三端实时同步重构',
            raw_input: body?.raw_input || '',
            summary: '拆解为 2 个阶段子任务',
            subtasks: [{ title: '同步状态接口', stage: 1, priority_level: 'high' }, { title: '手机壳层联调', stage: 2, priority_level: 'medium' }],
            status: 'draft',
            project_id: null,
            root_work_item_id: null,
            created_at: '2026-12-07T01:00:00Z',
          },
        };
      } else if (url === '/api/requirement-specs/12/dispatch' && method === 'POST') {
        payload = {
          ok: true,
          spec: { id: 12, title: '三端实时同步重构', summary: '已派发', subtasks: [], status: 'dispatched', project_id: null, root_work_item_id: 501, created_at: '2026-12-07T01:00:00Z' },
          root_task: { id: 501, title: '三端实时同步重构' },
          child_tasks: [{ id: 502 }, { id: 503 }],
        };
      } else if (url.startsWith('/api/projects')) {
        payload = { projects: [] };
      } else if (url.startsWith('/api/agents')) {
        payload = { agents: [] };
      } else if (url.startsWith('/api/tasks')) {
        payload = { items: [], tasks: [] };
      }

      const r: any = { ok: true, status: 200, headers: new Map(), json: async () => payload, text: async () => JSON.stringify(payload) };
      r.clone = () => r;
      return r as Response;
    }));

    render(<Workbench onOpenTask={onOpenTask} />);

    expect(await screen.findByText('置顶架构评审任务')).toBeInTheDocument();
    expect(await screen.findByText(/数据库迁移上线审批/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /需求拆解派发/ }));
    fireEvent.change(screen.getByLabelText('需求描述原文'), { target: { value: '1. 同步状态接口\n2. 手机壳层联调' } });
    fireEvent.click(screen.getByRole('button', { name: '解析并保存规格' }));

    expect(await screen.findByText('三端实时同步重构')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /一键派发/ }));

    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.url === '/api/requirement-specs/12/dispatch')).toBe(true);
      expect(onOpenTask).toHaveBeenCalledWith(501);
    });
  });

  it('任务详情支持置顶、订阅、评论解决、关联 PR、甘特图与 Token 用量弹窗', async () => {
    const calls: Array<{ method: string; url: string; body?: any }> = [];

    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : undefined;
      calls.push({ method, url: String(url), body });

      let payload: any = {};
      if (url === '/api/tasks/77') {
        payload = {
          task: {
            id: 77,
            number: 77,
            identifier: 'AF-77',
            title: '实现任务甘特与缓存观测',
            description: '支持三级运行与缓存命中率',
            status: 'in_progress',
            triage_state: 'triaged',
            creator_id: 'alice',
            revision: 1,
            pinned: false,
            subscribed: false,
            subscribers: [],
            pull_requests_count: 0,
            created_at: '2026-12-07T00:00:00Z',
            updated_at: '2026-12-07T00:10:00Z',
          },
        };
      } else if (url === '/api/tasks/77/runs') {
        payload = {
          runs: [{
            id: 301,
            run_id: 'assign-301',
            agent_id: 5,
            status: 'succeeded',
            summary: '已完成代码提交',
            started_at: '2026-12-07T00:01:00Z',
            finished_at: '2026-12-07T00:01:42Z',
            usage_input_tokens: 12000,
            usage_output_tokens: 1800,
            usage_cache_read_tokens: 8000,
            usage_model: 'gpt-5-codex',
          }],
        };
      } else if (url.startsWith('/api/tasks/77/comments?')) {
        payload = {
          comments: [{
            id: 901,
            author_kind: 'member',
            author_id: 'bob',
            body: '请确认缓存命中率计算分母',
            resolved: false,
            reactions: [],
            attachments: [],
            created_at: '2026-12-07T00:05:00Z',
          }],
          total: 1,
        };
      } else if (url.startsWith('/api/tasks/77/children?')) {
        payload = { children: [], total: 0 };
      } else if (url.startsWith('/api/tasks/77/timeline?')) {
        payload = { events: [], total: 0, has_more: false };
      } else if (url === '/api/tasks/77/comments/901/resolve' && method === 'POST') {
        payload = { ok: true, comment: { id: 901, resolved: true, resolved_by: 'alice' } };
      } else if (url === '/api/tasks/77/pull-requests' && method === 'POST') {
        payload = {
          ok: true,
          pull_request: {
            id: 15,
            provider: 'github',
            repo: 'org/agentflow',
            pr_number: 248,
            title: 'feat: task usage modal',
            url: 'https://github.com/org/agentflow/pull/248',
            branch: 'feat/usage',
            state: 'open',
            author: 'alice',
          },
        };
      } else if (url === '/api/tasks/77/usage-summary') {
        payload = {
          task_id: 77,
          total_runs: 1,
          reported_runs: 1,
          input_tokens: 12000,
          output_tokens: 1800,
          cache_read_tokens: 8000,
          cache_write_tokens: 500,
          total_tokens: 22300,
          cache_hit_ratio: 0.4,
          cost_usd_ticks: 45200,
          cost_usd: 0.0452,
          by_model: [{ provider: 'openai', model: 'gpt-5-codex', runs: 1, input_tokens: 12000, output_tokens: 1800, cache_read_tokens: 8000, cache_write_tokens: 500, cost_usd_ticks: 45200 }],
        };
      } else if (url.startsWith('/api/task-statuses')) {
        payload = { statuses: [] };
      } else if (url.startsWith('/api/agents')) {
        payload = { agents: [{ id: 5, name: 'Codex 工程师', status: 'idle' }] };
      } else if (url.startsWith('/api/teams')) {
        payload = { teams: [] };
      } else {
        payload = { ok: true, reactions: [], attachments: [], quick_actions: [], pull_requests: [] };
      }

      const r: any = { ok: true, status: 200, headers: new Map(), json: async () => payload, text: async () => JSON.stringify(payload) };
      r.clone = () => r;
      return r as Response;
    }));

    render(<TaskDetail taskId={77} onBack={vi.fn()} />);

    expect(await screen.findByRole('heading', { name: '实现任务甘特与缓存观测' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /^置顶$/ }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/tasks/77/pin')).toBe(true));
    expect(await screen.findByRole('button', { name: /已置顶/ })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '标记已解决' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/tasks/77/comments/901/resolve')).toBe(true));
    expect(await screen.findByText('已解决')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /关联 PR/ }));
    fireEvent.change(screen.getByLabelText('PR 链接地址'), { target: { value: 'https://github.com/org/agentflow/pull/248' } });
    fireEvent.change(screen.getByLabelText('PR 标题'), { target: { value: 'feat: task usage modal' } });
    fireEvent.click(screen.getByRole('button', { name: '保存关联' }));
    expect(await screen.findByText(/#248 feat: task usage modal/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /甘特图/ }));
    expect(await screen.findByRole('dialog', { name: '运行甘特时序图' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '关闭甘特图' }));

    fireEvent.click(screen.getByRole('button', { name: /用量/ }));
    expect(await screen.findByRole('dialog', { name: '任务 Token 与缓存用量明细' })).toBeInTheDocument();
    expect(await screen.findByText('40.0%')).toBeInTheDocument();
  });

  it('群聊启用「待我处理」Tab 并加载与当前成员相关的 @提及与待确认请求', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      let payload: any = {};
      if (url.includes('/messages')) {
        payload = { messages: [{ id: 10, conversation_id: 41, role: 'user', sender_user_id: 'bob', content: '@Alice 请确认发布窗口', mentions: [1], mention_all: false, status: 'done', created_at: '2026-12-07T02:00:00Z' }], has_more: false, event_watermark: 10 };
      } else if (url.includes('/unread')) {
        payload = { unread_count: 1, last_read_message_id: 0 };
      } else if (url.includes('/members')) {
        payload = [{ id: 1, member_kind: 'user', user_id: 'alice', role: 'owner' }, { id: 2, member_kind: 'user', user_id: 'bob', role: 'member' }];
      } else if (url.includes('/agent-grants')) {
        payload = [];
      } else if (url.includes('/my-actions')) {
        payload = {
          items: [{ id: 'mention:10', kind: 'mention', message_id: 10, sender_user_id: 'bob', unread: true, title: '@提及我的消息', excerpt: '@Alice 请确认发布窗口', created_at: '2026-12-07T02:00:00Z' }],
          counts: { mentions: 1, requests: 0, total: 1 },
        };
      } else {
        payload = { users: [] };
      }
      const r: any = { ok: true, status: 200, headers: new Map(), json: async () => payload, text: async () => JSON.stringify(payload) };
      r.clone = () => r;
      return r as Response;
    }));

    render(
      <GroupChat
        group={{ id: 41, workspace_id: 1, title: '架构协同群', owner_id: 'alice' } as any}
        userId="alice"
        agents={[]}
        onBack={vi.fn()}
      />,
    );

    const actionsTab = await screen.findByRole('button', { name: /待我处理/ });
    expect(actionsTab).not.toBeDisabled();
    fireEvent.click(actionsTab);

    expect(await screen.findByText('@提及我的消息')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '定位到消息 10' })).toBeInTheDocument();
  });
});
