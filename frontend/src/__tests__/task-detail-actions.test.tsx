import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import TaskDetail from '../pages/TaskDetail';
import { useAuth } from '../stores/auth';
import { useAgents } from '../stores/agents';

afterEach(() => vi.unstubAllGlobals());

describe('任务详情主体操作', () => {
  it('收到跨会话任务事件后刷新打开的详情和评论', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    let version = 1;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5'
        ? { task: { id: 5, title: `任务版本 ${version}`, creator_id: 'alice', status: 'todo' } }
        : url.endsWith('/runs') ? { runs: [] }
          : url.includes('/comments') ? { comments: [{ id: 1, author_kind: 'member', author_id: 'alice', body: `评论版本 ${version}` }], total: 1 }
            : url.includes('/children') ? { tasks: [], total: 0 }
              : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    expect(await screen.findByRole('heading', { name: '任务版本 1' })).toBeInTheDocument();
    expect(screen.getByText('评论版本 1')).toBeInTheDocument();
    version = 2;
    act(() => window.dispatchEvent(new CustomEvent('agentflow:web-sync', { detail: { type: 'task:updated' } })));
    expect(await screen.findByRole('heading', { name: '任务版本 2' })).toBeInTheDocument();
    expect(screen.getByText('评论版本 2')).toBeInTheDocument();
  });

  it('团队普通成员作为来源原请求者时可以重试失败运行', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: {
        id: 5, title: '来源子任务', creator_id: 'root', team_id: '1', status: 'todo', triage_state: 'triaged',
        source_context: {
          can_retry: true, display_state: 'unchanged', source_task_state: 'unchanged', comment_thread_state: 'unchanged',
          snapshot: { source_task: { id: 4, title: '来源任务', attachments: [] }, anchor_comment_id: 41, comment_thread: [] },
          change_reasons: [], change_details: { changed_comments: [], added_comments: [], removed_comment_ids: [] }, can_open_source: true,
        },
      } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'root' }, members: [{ user_id: 'alice' }], agent_members: [] }
          : url.endsWith('/runs') ? { runs: [{ id: 9, agent_id: 7, status: 'failed', run_id: 'failed-source-run' }] }
            : url.includes('/comments') ? { comments: [], total: 0 }
              : url.includes('/children') ? { tasks: [], total: 0 }
                : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: '查看历史运行 (1)' }));
    expect(await screen.findByRole('button', { name: '重试运行' })).toBeInTheDocument();
  });

  it('团队拥有者不能替来源上下文的原请求者重试', async () => {
    useAuth.setState({ currentUser: { id: 'root', name: 'Root', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: {
        id: 5, title: '来源子任务', creator_id: 'root', team_id: '1', status: 'todo', triage_state: 'triaged',
        source_context: {
          can_retry: false, display_state: 'unchanged', source_task_state: 'unchanged', comment_thread_state: 'unchanged',
          snapshot: { source_task: { id: 4, title: '来源任务', attachments: [] }, anchor_comment_id: 41, comment_thread: [] },
          change_reasons: [], change_details: { changed_comments: [], added_comments: [], removed_comment_ids: [] }, can_open_source: true,
        },
      } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'root' }, members: [], agent_members: [] }
          : url.endsWith('/runs') ? { runs: [{ id: 9, agent_id: 7, status: 'failed', run_id: 'failed-source-run' }] }
            : url.includes('/comments') ? { comments: [], total: 0 }
              : url.includes('/children') ? { tasks: [], total: 0 }
                : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: '查看历史运行 (1)' }));
    expect(screen.queryByRole('button', { name: '重试运行' })).not.toBeInTheDocument();
  });

  it('任务详情展示评论来源快照和来源变化', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    const sourceContext = {
      display_state: 'changed', source_task_state: 'changed', comment_thread_state: 'changed',
      attachment_copies: { 'source-comment-file': 'child-comment-file' },
      snapshot: {
        source_task: { id: 4, title: '原始来源标题', description: '冻结描述', attachments: [] },
        anchor_comment_id: 41,
        comment_thread: [{ id: 41, parent_id: null, author_kind: 'member', author_id: 'alice', body: '创建时评论', attachments: [{ id: 'source-comment-file', filename: '冻结说明.txt', size_bytes: 12 }] }],
      },
      change_reasons: ['source_task_title', 'comment_thread'],
      change_details: { changed_comments: [{ id: 41, captured_body: '创建时评论', current_body: '当前评论', deleted: false }], added_comments: [], removed_comment_ids: [] },
      current_source_task: { id: 4, title: '当前来源标题', description: '当前描述' }, can_open_source: true,
    };
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? {
        task: { id: 5, title: '来源子任务', creator_id: 'alice', parent_id: 4, status: 'todo', source_context: sourceContext },
      } : url === '/api/tasks/4' ? { task: { id: 4, title: '当前来源标题', creator_id: 'alice', status: 'todo' } }
        : url.endsWith('/runs') ? { runs: [] }
          : url.includes('/comments') ? { comments: [], total: 0 }
            : url.includes('/children') ? { tasks: [], total: 0 }
              : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} onOpenTask={vi.fn()} />);
    expect(await screen.findByRole('region', { name: '来源上下文' })).toBeInTheDocument();
    expect(screen.getByText('来源有变化')).toBeInTheDocument();
    expect(screen.getByText('来源任务标题已变化')).toBeInTheDocument();
    expect(screen.getAllByText('创建时评论')).toHaveLength(2);
    expect(screen.getByText('当前标题：当前来源标题')).toBeInTheDocument();
    fireEvent.click(screen.getByText('查看冻结内容（1 条评论）'));
    expect(screen.getByText('冻结描述')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '冻结说明.txt' })).toHaveAttribute(
      'href', '/api/tasks/5/attachments/child-comment-file/download',
    );
  });

  it('来源任务删除后显示冻结状态并从子任务读取附件副本', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    const sourceContext = {
      display_state: 'deleted', source_task_state: 'deleted', comment_thread_state: 'unavailable',
      attachment_copies: { 'source-file': 'child-file' },
      snapshot: {
        source_task: { id: 4, title: '已删除的来源任务', description: '删除前的说明', attachments: [
          { id: 'source-file', filename: '冻结设计稿.pdf', size_bytes: 42 },
        ] },
        anchor_comment_id: 41,
        comment_thread: [{ id: 41, parent_id: null, author_kind: 'member', author_id: 'alice',
          body: '删除前的评论', deleted: false, attachments: [] }],
      },
      change_reasons: ['source_task_deleted'],
      change_details: { changed_comments: [], added_comments: [], removed_comment_ids: [] },
      current_source_task: null, can_open_source: false, can_retry: true,
    };
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5'
        ? { task: { id: 5, title: '保留的子任务', creator_id: 'alice', parent_id: 4,
            status: 'todo', source_context: sourceContext } }
        : url.endsWith('/runs') ? { runs: [] }
          : url.includes('/comments') ? { comments: [], total: 0 }
            : url.includes('/children') ? { tasks: [], total: 0 } : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} onOpenTask={vi.fn()} />);

    expect(await screen.findByRole('region', { name: '来源上下文' })).toBeInTheDocument();
    expect(screen.getByText('来源已删除')).toBeInTheDocument();
    expect(screen.getByText('已删除的来源任务')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '已删除的来源任务' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('查看冻结内容（1 条评论）'));
    expect(screen.getByText('删除前的说明')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '冻结设计稿.pdf' })).toHaveAttribute(
      'href', '/api/tasks/5/attachments/child-file/download',
    );
  });

  it('可以从指定评论预览并创建带冻结来源的子任务', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    const onOpenTask = vi.fn();
    const preview = {
      capture_token: 'sha256:abc:5', source_task: { id: 5, title: '来源父任务', description: '来源说明', attachments: [{ id: 'att-1', filename: '设计稿.pdf', size_bytes: 8192 }] },
      anchor_comment_id: 41, comment_thread: [{ id: 41, author_kind: 'member', author_id: 'alice', body: '评论中的背景', deleted: false, attachments: [{ id: 'preview-file', filename: '评论附件.txt', size_bytes: 9 }] }],
    };
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '来源父任务', creator_id: 'alice', status: 'todo' } }
        : url.endsWith('/subtask-preview') ? preview
          : url.endsWith('/subtasks') ? { ok: true, task: { id: 6, title: body.title } }
            : url.includes('/comments') ? { comments: [{ id: 41, author_kind: 'member', author_id: 'alice', body: '评论中的背景' }], total: 1 }
              : url.includes('/children') ? { tasks: [], total: 0 }
                : url.endsWith('/runs') ? { runs: [] } : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} onOpenTask={onOpenTask} />);
    fireEvent.click(await screen.findByRole('button', { name: '从此评论创建子任务' }));
    expect(await screen.findByRole('dialog', { name: '从评论创建子任务' })).toBeInTheDocument();
    expect(screen.getAllByText('评论中的背景')).toHaveLength(2);
    expect(screen.getByRole('link', { name: '评论附件.txt' })).toHaveAttribute(
      'href', '/api/tasks/5/comment-attachments/preview-file/download',
    );
    expect(screen.getByText('设计稿.pdf')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('子任务标题'), { target: { value: '处理该问题' } });
    expect(screen.getByRole('button', { name: '创建子任务并保存来源' })).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: '创建子任务并保存来源' }));
    await waitFor(() => expect(calls.some((call) => call.url.endsWith('/subtasks') && call.method === 'POST')).toBe(true));
    expect(calls.find((call) => call.url.endsWith('/subtasks'))?.body).toMatchObject({
      capture_token: 'sha256:abc:5', title: '处理该问题', description: '',
    });
    expect(onOpenTask).toHaveBeenCalledWith(6);
  });

  it('可以给评论上传附件并在评论中读取附件', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    const attachment = { id: 'comment-file-1', filename: 'notes.txt', content_type: 'text/plain',
      size_bytes: 7, download_url: '/api/tasks/5/comment-attachments/comment-file-1/download' };
    const comment = { id: 51, author_kind: 'member', author_id: 'alice', body: '附上说明',
      created_at: '2026-11-29T08:00:00Z', attachments: [attachment] };
    let posted = false;
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '附件任务', creator_id: 'alice', status: 'todo' } }
        : url.endsWith('/comment-attachments') && init?.method === 'POST' ? attachment
          : url.endsWith('/comment') && init?.method === 'POST' ? (posted = true, { ok: true, comment, runs: [] })
          : (url.endsWith('/comments') || url.includes('/comments?')) ? { comments: posted ? [comment] : [], total: posted ? 1 : 0 }
              : url.endsWith('/children') ? { tasks: [], total: 0 }
                : url.endsWith('/runs') ? { runs: [] } : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText('添加评论附件'), {
      target: { files: [new File(['content'], 'notes.txt', { type: 'text/plain' })] },
    });
    expect(await screen.findByText('notes.txt')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('追加评论'), { target: { value: '附上说明' } });
    fireEvent.click(screen.getByRole('button', { name: '发表评论' }));

    await waitFor(() => expect(calls.some((call) => call.url.endsWith('/comment')
      && call.method === 'POST')).toBe(true));
    expect(calls.find((call) => call.url.endsWith('/comment') && call.method === 'POST')?.body)
      .toMatchObject({ body: '附上说明', attachment_ids: ['comment-file-1'] });
    const download = await screen.findByRole('link', { name: 'notes.txt' });
    expect(download).toHaveAttribute('href', attachment.download_url);
  });

  it('从任务详情预览并运行快捷操作，使用 render/run 接口而不是普通评论表单', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '评审 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: Array<{ url: string; method?: string; body?: any }> = [];
    const action = { id: 31, name: '风险检查', prompt: '检查交付风险。', target_agent_id: 7,
      target_agent_name: '评审 Agent', visibility: 'public', usage_count: 0 };
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: {
        id: 5, title: '发布任务', creator_id: 'alice', status: 'todo', triage_state: 'triaged',
      } }
        : url.endsWith('/quick-actions/31/render') ? {
          ok: true, action: { id: 31, name: action.name }, prompt: action.prompt,
          target_agent: { id: 7, name: '评审 Agent' },
        }
          : url.endsWith('/quick-actions/31/run') ? {
            ok: true, comment: { id: 90, quick_action_id: 31, body: action.prompt },
            run: { id: 91, run_id: 'quick-action-31-90-7', agent_id: 7, status: 'queued' },
          }
            : url.endsWith('/quick-actions') ? [action]
              : url.endsWith('/runs') ? { runs: [] }
                : url.includes('/comments') ? { comments: [], total: 0 }
                  : url.includes('/children') ? { tasks: [], total: 0 }
                    : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '风险检查 · 评审 Agent' }));
    expect(await screen.findByText('检查交付风险。')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '运行快捷操作' }));
    await waitFor(() => expect(calls.some(call => call.url.endsWith('/quick-actions/31/run'))).toBe(true));
    expect(calls.find(call => call.url.endsWith('/quick-actions/31/run'))?.body?.idempotency_key).toEqual(expect.any(String));
    expect(calls.find(call => call.url.endsWith('/quick-actions/31/render'))?.method).toBe('POST');
    expect(calls.some(call => call.url.endsWith('/comment') && call.method === 'POST')).toBe(false);
  });

  it('在右侧属性栏集成标签与自定义属性面板', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: {
        id: 5, title: '面板集成任务', creator_id: 'alice', status: 'todo', metadata_scope_manageable: true,
        labels: [{ id: 2, name: '准备验收', color: '#2870c7' }],
        properties: [{ definition: { id: 12, name: '变更窗口', type: 'text', config: {}, archived: false }, value: '周五晚间' }],
      } }
        : url === '/api/tasks/labels?task_id=5' ? { labels: [{ id: 2, name: '准备验收', color: '#2870c7' }] }
          : url.endsWith('/runs') ? { runs: [] }
            : url.includes('/comments') ? { comments: [], total: 0 }
              : url.includes('/children') ? { tasks: [], total: 0 }
                : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    expect(await screen.findByRole('region', { name: '任务标签与自定义属性' })).toBeInTheDocument();
    expect(screen.getByLabelText('选择标签 准备验收')).toBeChecked();
    expect(screen.getByDisplayValue('周五晚间')).toBeInTheDocument();
    expect(await screen.findByLabelText('新标签名称')).toBeInTheDocument();
  });

  it('在现有执行日志侧栏展示合并活动并分页加载更多', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      calls.push(url);
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '时间线任务', creator_id: 'alice', status: 'todo' } }
        : url.includes('/timeline?') && url.includes('offset=0') ? { total: 3, limit: 50, offset: 0, has_more: true, events: [
          { id: 'status:1', type: 'status', occurred_at: '2026-11-17T10:00:00', actor: { kind: 'member', id: 'alice' }, data: { from_status: 'backlog', to_status: 'todo' } },
          { id: 'comment:2', type: 'comment', occurred_at: '2026-11-17T10:01:00', actor: { kind: 'member', id: 'alice' }, data: { id: 2, body: '已写入需求', author_kind: 'member', author_id: 'alice' } },
        ] }
        : url.includes('/timeline?') ? { total: 3, limit: 50, offset: 2, has_more: false, events: [
          { id: 'execution:3', type: 'execution', occurred_at: '2026-11-17T10:02:00', actor: { kind: 'agent', id: '7' }, data: { event_type: 'text', text: '执行结果已生成' } },
        ] }
        : url.endsWith('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    expect(await screen.findByText('状态：待开始 → 待做')).toBeInTheDocument();
    expect(screen.getByText('已写入需求')).toBeInTheDocument();
    expect(screen.getAllByText('Alice').length).toBeGreaterThan(0);
    expect(calls.some((url) => url === '/api/tasks/5/timeline?limit=50&offset=0')).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: '加载更多动态' }));
    expect(await screen.findByText('执行结果已生成', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(calls.some((url) => url === '/api/tasks/5/timeline?limit=50&offset=2')).toBe(true);
  });

  it('任务详情提供确认后永久删除的入口', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    const onBack = vi.fn();
    const calls: { url: string; method?: string }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '待删除任务', creator_id: 'alice', status: 'todo' } }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.endsWith('/runs') ? { runs: [] } : { ok: true };
      return { ok: true, status: init?.method === 'DELETE' ? 204 : 200, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={onBack} />);
    await screen.findByText('待删除任务');
    fireEvent.click(screen.getByRole('button', { name: '删除任务' }));
    expect(await screen.findByRole('dialog', { name: '永久删除任务' })).toHaveTextContent('未完成的运行会请求停止');
    fireEvent.click(screen.getByRole('button', { name: '确定' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/5' && call.method === 'DELETE')).toBe(true));
    expect(onBack).toHaveBeenCalledOnce();
  });

  it('允许作者编辑并删除自己的评论，删除后显示线程占位', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    let comments: any[] = [{ id: 41, parent_id: null, author_kind: 'member', author_id: 'alice', body: '初始评论', revision: 1, agent_mentions: [] }];
    vi.stubGlobal('confirm', vi.fn(() => true));
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      if (init?.method === 'PUT') comments = [{ ...comments[0], body: body.body, agent_mentions: body.agent_mentions, revision: 2 }];
      if (init?.method === 'DELETE') comments = [{ ...comments[0], body: '', deleted_at: '2026-11-16T00:00:00Z' }];
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '评论编辑', creator_id: 'alice', team_id: '1', status: 'todo' } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'alice' }, members: [], agent_members: [{ agent_id: 7 }] }
        : url.includes('/comments') ? { comments, total: comments.length }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/runs') ? { runs: [] } : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await screen.findByText('初始评论');
    await waitFor(() => expect(calls.some((call) => call.url === '/api/teams/1')).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '编辑评论' }));
    fireEvent.change(screen.getByLabelText('编辑评论内容'), { target: { value: '已修正评论' } });
    fireEvent.click(await screen.findByRole('checkbox', { name: '执行 Agent' }));
    fireEvent.click(screen.getByRole('button', { name: '保存评论' }));
    await screen.findByText('已修正评论');
    expect(calls.find((call) => call.method === 'PUT')?.body).toMatchObject({ body: '已修正评论', expected_revision: 1, agent_mentions: [7] });
    fireEvent.click(screen.getByRole('button', { name: '删除评论' }));
    await screen.findByText('评论已删除');
    expect(calls.some((call) => call.method === 'DELETE' && call.url.endsWith('/comments/41'))).toBe(true);
  });

  it('评论输入时预览将被唤醒的团队 Agent 和离线排队策略', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '团队评论', creator_id: 'alice', team_id: '1', status: 'in_review' } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'alice' }, members: [], agent_members: [{ agent_id: 7 }] }
        : url.endsWith('/comment-preview') ? { ok: true, agents: [{ agent_id: 7, name: '执行 Agent', trigger: 'mention', would_queue: true, queue_action: 'coalesce' }], reason: 'agent_comment_trigger', reopens_task: true, runtime_offline_policy: 'queue' }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/runs') ? { runs: [] }
        : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    const input = await screen.findByLabelText('追加评论');
    fireEvent.change(input, { target: { value: '请继续处理 @执行' } });
    await screen.findByRole('option', { name: /执行 Agent/ });
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(await screen.findByText(/执行 Agent · 明确提及，将并入待运行批次/)).toBeInTheDocument();
    expect(screen.getByText('任务会从待验收恢复为进行中')).toBeInTheDocument();
    expect(screen.getByText('运行时离线时保留排队')).toBeInTheDocument();
    const preview = calls.find((call) => call.method === 'POST' && call.url.endsWith('/comment-preview'));
    expect(preview?.body).toMatchObject({ body: '请继续处理 @执行 Agent', agent_mentions: [7] });
  });

  it('新评论可一次选择多个 Agent，预览与实际提交使用相同目标', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }, { id: 8, name: '审查 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '多 Agent 评论', creator_id: 'alice', team_id: '1', status: 'todo' } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'alice' }, members: [], agent_members: [{ agent_id: 7 }, { agent_id: 8 }] }
        : url.endsWith('/comment-preview') ? { ok: true, agents: [7, 8].map((agent_id) => ({ agent_id, name: agent_id === 7 ? '执行 Agent' : '审查 Agent', trigger: 'mention', would_queue: true, queue_action: 'queue' })), reason: 'agent_comment_trigger', reopens_task: false, runtime_offline_policy: 'queue' }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.endsWith('/comment') ? { comment: { id: 77, author_kind: 'member', author_id: 'alice', body: body?.body || '' }, runs: [{ agent_id: 7 }, { agent_id: 8 }] }
        : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    const input = await screen.findByLabelText('追加评论');
    fireEvent.change(input, { target: { value: '请并行处理 @' } });
    fireEvent.click(await screen.findByRole('option', { name: /执行 Agent/ }));
    fireEvent.change(input, { target: { value: '请并行处理 @执行 Agent @审查' } });
    fireEvent.click(await screen.findByRole('option', { name: /审查 Agent/ }));
    expect(await screen.findByText(/执行 Agent · 明确提及/)).toBeInTheDocument();
    expect(screen.getByText(/审查 Agent · 明确提及/)).toBeInTheDocument();
    const preview = calls.find((call) => call.method === 'POST' && call.url.endsWith('/comment-preview'));
    expect(preview?.body).toMatchObject({ body: '请并行处理 @执行 Agent @审查 Agent', agent_mentions: [7, 8] });
    fireEvent.click(screen.getByRole('button', { name: '发表评论' }));
    await waitFor(() => expect(calls.some((call) => call.url.endsWith('/comment') && call.method === 'POST')).toBe(true));
    expect(calls.find((call) => call.url.endsWith('/comment'))?.body).toMatchObject({
      body: '请并行处理 @执行 Agent @审查 Agent', agent_mentions: [7, 8],
    });
  });

  it('插入 @所有人标记，并以可读文本展示历史评论', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '全体提及', creator_id: 'alice', status: 'todo' } }
        : url.endsWith('/comment-preview') ? { ok: true, agents: [], reason: 'all_mention_suppresses_implicit_routes', reopens_task: false, runtime_offline_policy: 'queue' }
        : url.includes('/comments') ? { comments: [{ id: 9, author_kind: 'member', author_id: 'alice', body: '同步一下 [@所有人](mention://all/all)' }], total: 1 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/runs') ? { runs: [] } : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    expect(await screen.findByText('同步一下 @所有人')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('追加评论'), { target: { value: '@所有' } });
    fireEvent.click(await screen.findByRole('option', { name: /所有人/ }));
    expect(screen.getByLabelText('追加评论')).toHaveValue('@所有人 ');
    expect(await screen.findByText('@所有人已阻止隐式续跑，不会自动唤醒 Agent。')).toBeInTheDocument();
  });

  it('选择团队成员会插入结构化提及、展示抑制负责人回落并提交通知目标', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '成员提及', creator_id: 'alice', team_id: '1', assignee_kind: 'agent', assignee_id: '7', status: 'todo' } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'alice' }, members: [{ user_id: 'bob' }], agent_members: [{ agent_id: 7 }] }
        : url.endsWith('/comment-preview') ? { ok: true, agents: [], reason: 'member_mention_suppresses_implicit_routes', reopens_task: false, runtime_offline_policy: 'queue' }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : { comment: { id: 77, author_kind: 'member', author_id: 'alice', body: body?.body || '' }, runs: [] };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText('追加评论'), { target: { value: '@bo' } });
    fireEvent.click(await screen.findByRole('option', { name: /bob/ }));
    expect(screen.getByLabelText('追加评论')).toHaveValue('@bob ');
    expect(await screen.findByText('已明确提及成员，不会自动唤醒任务负责人。')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '发表评论' }));
    await waitFor(() => expect(calls.some((call) => call.url.endsWith('/comment') && call.method === 'POST')).toBe(true));
    expect(calls.find((call) => call.url.endsWith('/comment'))?.body).toMatchObject({
      body: '[@bob](mention://member/bob)', mentions: ['bob'],
    });
  });

  it('评论目标已不可调用时显示明确阻塞原因', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '目标失效', creator_id: 'alice', team_id: '1', status: 'todo' } }
        : url === '/api/teams/1' ? { team: { owner_user_id: 'alice' }, members: [], agent_members: [{ agent_id: 7 }] }
        : url.endsWith('/comment-preview') ? { ok: true, agents: [], blocked: [{ agent_id: 7, status: 'blocked', reason: 'not_invocable_or_not_in_team' }], reason: 'no_eligible_agent', reopens_task: false, runtime_offline_policy: 'queue' }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/runs') ? { runs: [] }
        : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText('追加评论'), { target: { value: '请继续处理 @执行' } });
    fireEvent.click(await screen.findByRole('option', { name: /执行 Agent/ }));
    expect(await screen.findByText(/Agent #7.*不会运行/)).toBeInTheDocument();
  });

  it('回复 Agent 评论时把 parent_id 随回复一并提交', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '回复测试', creator_id: 'alice', status: 'todo' } }
        : url.includes('/comments') ? { comments: [{ id: 31, author_kind: 'agent', author_id: '7', body: '需要补充信息' }], total: 1 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/runs') ? { runs: [] }
        : { comment: { id: 32, parent_id: 31, author_kind: 'member', author_id: 'alice', body: '补充好了' } };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await screen.findByText('需要补充信息');
    fireEvent.click(screen.getByRole('button', { name: '回复 执行 Agent' }));
    fireEvent.change(screen.getByLabelText('追加评论'), { target: { value: '补充好了' } });
    fireEvent.click(screen.getByRole('button', { name: '发表评论' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST' && call.url.endsWith('/comment'))).toBe(true));
    const posted = calls.find((call) => call.method === 'POST' && call.url.endsWith('/comment'));
    expect(posted?.body).toMatchObject({ body: '补充好了', parent_id: 31 });
  });

  it('切换任务后丢弃迟到响应并清空评论草稿', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    let finishOld: (() => void) | undefined;
    let oldRequest = false;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url === '/api/tasks/5' && oldRequest) {
        await new Promise<void>((resolve) => { finishOld = resolve; });
      }
      const id = url.startsWith('/api/tasks/6') ? 6 : 5;
      const data = /\/api\/tasks\/\d+$/.test(url)
        ? { task: { id, title: `任务${id}`, creator_id: 'alice', status: 'backlog' } }
        : url.includes('/runs') ? { runs: [] }
        : url.endsWith('/comment-preview') ? { ok: true, agents: [], blocked: [],
          reason: 'plain_top_level_comment_does_not_trigger', reopens_task: false,
          runtime_offline_policy: 'queue' }
        : url.includes('/comments') ? { comments: [], total: 0 } : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    const props = { onBack: vi.fn() };
    const view = render(<TaskDetail taskId={5} {...props} />);
    await screen.findByRole('heading', { name: '任务5' });
    fireEvent.change(screen.getByLabelText('追加评论'), { target: { value: '仅属于任务5' } });
    oldRequest = true;
    fireEvent.click(screen.getByRole('button', { name: '刷新' }));
    await waitFor(() => expect(finishOld).toBeDefined());
    view.rerender(<TaskDetail taskId={6} {...props} />);
    await screen.findByRole('heading', { name: '任务6' });
    await act(async () => { finishOld!(); });
    expect(screen.getByRole('heading', { name: '任务6' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '任务5' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('追加评论')).toHaveValue('');
  });

  it('可以停止运行且保留任务', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    const calls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') calls.push(url);
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '运行任务', creator_id: 'alice', status: 'in_progress', triage_state: 'triaged' } }
        : url === '/api/tasks/5/runs' ? { runs: [{ id: 11, agent_id: 7, status: 'running' }] }
        : url.includes('/comments') ? { comments: [], total: 0 } : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '停止运行' }));
    await waitFor(() => expect(calls).toContain('/api/tasks/5/runs/11/stop'));
    expect(screen.getByRole('heading', { name: '运行任务' })).toBeInTheDocument();
  });
  it('运行中的任务会自动刷新状态，不需要手动点刷新', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    let runFetches = 0;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '自动更新任务', creator_id: 'alice', status: 'in_progress', triage_state: 'triaged' } }
        : url === '/api/tasks/5/runs' ? { runs: [++runFetches === 1
          ? { id: 11, agent_id: 7, status: 'running' }
          : { id: 11, agent_id: 7, status: 'succeeded' }] }
        : url.includes('/comments') ? { comments: [], total: 0 } : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    expect(await screen.findByRole('button', { name: /运行 #11 · 运行中/ })).toBeInTheDocument();
    await waitFor(() => expect(runFetches).toBeGreaterThanOrEqual(2), { timeout: 3500 });
    expect(await screen.findByRole('button', { name: /运行 #11 · 成功/ })).toBeInTheDocument();
  });
  it('运行展开时自动刷新逐条消息和工具调用', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    let transcriptFetches = 0;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '可观察执行', creator_id: 'alice', status: 'in_progress', triage_state: 'triaged' } }
        : url === '/api/tasks/5/runs' ? { runs: [{ id: 11, agent_id: 7, conversation_id: 12, status: 'running' }] }
        : url.includes('/runs/11/messages') ? { available: true, messages: ++transcriptFetches === 1
          ? [{ id: 20, role: 'agent', content: '', status: 'processing' }]
          : [{ id: 20, role: 'agent', content: '', status: 'processing', tool_calls: [
              { id: 'tool-1', name: 'list_projects', arguments: {}, status: 'succeeded', result: { projects: [] } },
            ] }] }
        : url.includes('/comments') ? { comments: [], total: 0 } : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: /运行 #11 · 运行中/ }));
    await waitFor(() => expect(transcriptFetches).toBeGreaterThanOrEqual(2), { timeout: 3500 });
    expect(await screen.findByText('查找项目')).toBeInTheDocument();
  });
  it('创建者可以在详情主体编辑任务并受理', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    const calls: { url: string; method: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body });
      const task = { id: 5, title: '旧标题', description: '旧说明', creator_id: 'alice', status: 'backlog', triage_state: 'needs_triage', priority: 50, priority_level: 'medium' };
      const data = url === '/api/tasks/5' && method === 'PUT' ? { task: { ...task, ...body } }
        : url === '/api/tasks/5' ? { task }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/runs') ? { runs: [] }
        : { ok: true };
      return { ok: true, json: async () => data } as Response;
    }));

    const { container } = render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await waitFor(() => expect(screen.getByText('旧标题')).toBeInTheDocument());
    expect(container.querySelector('.task-detail-title-card .project-task-status')).toBeNull();
    expect(container.querySelector('.task-detail-title-card .task-detail-description')).toBeNull();
    expect(screen.getByRole('heading', { name: '任务说明' })).toBeInTheDocument();
    expect(container.querySelector('.task-detail-main .task-detail-actions')).toBeNull();
    expect(container.querySelector('.task-detail-sidebar .task-properties-list')).not.toBeNull();
    expect(screen.getByText('未关联项目')).toBeInTheDocument();
    expect(screen.getByText('无父任务')).toBeInTheDocument();
    expect(container.querySelector('.task-property-editors')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '编辑任务' }));
    fireEvent.change(screen.getByLabelText('任务标题'), { target: { value: '新标题' } });
    fireEvent.click(screen.getByRole('button', { name: '保存任务' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT' && call.body.title === '新标题')).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: /待受理/ }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/5/triage' && call.method === 'POST')).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '待开始' }));
    expect(Array.from((screen.getByLabelText('更新状态') as HTMLSelectElement).options).map((option) => option.value))
      .toEqual(['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled']);
    fireEvent.change(screen.getByLabelText('更新状态'), { target: { value: 'todo' } });
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/5/status' && call.body.status === 'todo')).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '中' }));
    fireEvent.change(screen.getByLabelText('设置优先级'), { target: { value: 'high' } });
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT' && call.body.priority_level === 'high')).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '未设置' }));
    fireEvent.change(screen.getByLabelText('设置截止日期'), { target: { value: '2026-11-30' } });
    fireEvent.click(screen.getByRole('button', { name: '保存' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT' && call.body.due_date === '2026-11-30')).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '添加子任务' }));
    fireEvent.change(screen.getByLabelText('子任务标题'), { target: { value: '新子任务' } });
    fireEvent.click(screen.getByRole('button', { name: '创建子任务' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks' && call.method === 'POST' && call.body.parent_id === 5)).toBe(true));
  });

  it('右侧属性栏可编辑和清除任务开始日期', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [] as any, fetchAgents: vi.fn() } as any);
    let task: Record<string, any> = {
      id: 5, title: '计划起始日期', creator_id: 'alice', status: 'todo', start_date: null,
    };
    const writes: Record<string, any>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method || 'GET';
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (url === '/api/tasks/5' && method === 'PUT') {
        writes.push(body);
        task = { ...task, ...body };
      }
      const data = url === '/api/tasks/5' ? { task: { ...task } }
        : url.endsWith('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : url.includes('/labels') ? { labels: [] }
        : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '开始日期 未设置' }));
    fireEvent.change(screen.getByLabelText('设置开始日期'), { target: { value: '2026-11-18' } });
    fireEvent.click(screen.getByRole('button', { name: '保存开始日期' }));
    await waitFor(() => expect(writes).toContainEqual({ start_date: '2026-11-18' }));
    expect(await screen.findByRole('button', { name: '开始日期 2026-11-18' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '开始日期 2026-11-18' }));
    fireEvent.change(screen.getByLabelText('设置开始日期'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: '保存开始日期' }));
    await waitFor(() => expect(writes).toContainEqual({ start_date: null }));
    expect(await screen.findByRole('button', { name: '开始日期 未设置' })).toBeInTheDocument();
  });

  it('父任务可进入，执行日志可展开查看运行结果', async () => {
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [{ id: 7, name: '执行 Agent' }] as any, fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '子任务', creator_id: 'alice', parent_id: 3, status: 'todo', triage_state: 'triaged' } }
        : url === '/api/tasks/3' ? { task: { id: 3, title: '父任务标题', status: 'in_progress' } }
        : url.includes('/runs/11/messages') ? { available: true, messages: [{ id: 21, role: 'agent', content: '逐条执行内容', tool_calls: [
          { id: 'call-create', name: 'create_project', arguments: { name: '工具创建的项目' }, status: 'succeeded', result: { project: { id: 9 } } },
          { id: 'call-mcp', name: 'call_mcp_tool', arguments: { name: 'save' }, status: 'pending_approval', result: { approval_required: true } },
          { id: 'call-denied', name: 'get_task', arguments: { task_id: 99 }, status: 'error', result: { error: '无权读取此任务' } },
        ] }] }
        : url.includes('/runs') ? { runs: [{ id: 11, run_id: 'run-11', agent_id: 7, conversation_id: 12, status: 'succeeded', summary: '运行结果内容' }] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    const onOpenTask = vi.fn();
    render(<TaskDetail taskId={5} onBack={vi.fn()} onOpenTask={onOpenTask} />);
    await waitFor(() => expect(screen.getByRole('button', { name: /父任务标题/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /父任务标题/ }));
    expect(onOpenTask).toHaveBeenCalledWith(3);
    fireEvent.click(screen.getByRole('button', { name: /执行日志/ }));
    fireEvent.click(screen.getByRole('button', { name: /执行日志/ }));
    fireEvent.click(screen.getByRole('button', { name: /查看历史运行/ }));
    fireEvent.click(screen.getByRole('button', { name: /运行 #11/ }));
    expect(screen.getByText('运行结果内容')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('逐条执行内容')).toBeInTheDocument());
    const toolSummary = screen.getByText('创建项目').closest('summary')!;
    const toolDetails = toolSummary.closest('details')!;
    expect(toolDetails).not.toHaveAttribute('open');
    expect(screen.getByText('待审批')).toBeInTheDocument();
    expect(screen.getByText('无权读取此任务')).toBeInTheDocument();
    fireEvent.click(toolSummary);
    expect(toolDetails).toHaveAttribute('open');
    expect(toolDetails.textContent).toContain('工具创建的项目');
    expect(toolDetails.textContent).toContain('call-create');

  });

  it('子任务阶段可创建、编辑、清除，且进度使用跨分页汇总', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    let childStage: number | null = 2;
    let failStageWrite = false;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      if (url === '/api/tasks' && init?.method === 'POST') {
        return { ok: true, json: async () => ({ task: { id: 7, title: body.title, parent_id: 5, stage: body.stage, status: 'backlog' } }) } as Response;
      }
      if (url === '/api/tasks/6' && init?.method === 'PUT') {
        if (failStageWrite) return { ok: false, json: async () => ({ detail: '阶段更新被拒绝' }) } as Response;
        childStage = body.stage;
      }
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '阶段父任务', creator_id: 'alice', status: 'todo' } }
        : url.includes('/children') ? {
          tasks: [{ id: 6, title: 'Stage two child', parent_id: 5, stage: childStage, status: 'todo' }],
          total: 21, limit: 20, offset: 0,
          stages: { mode: 'explicit', total_visible: 21,
            items: [{ stage: 1, total: 10, done: 4, cancelled: 1, open: 5 },
              ...(childStage === 2 ? [{ stage: 2, total: 11, done: 5, cancelled: 0, open: 6 }] : [])],
            ungrouped: { total: 0, done: 0, cancelled: 0, open: 0 } },
        }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/runs') ? { runs: [] } : { ok: true, task: { id: 6, stage: childStage } };
      return { ok: true, json: async () => data } as Response;
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await screen.findByText('Stage two child');
    expect(screen.getByText('阶段 1')).toBeInTheDocument();
    expect(screen.getByText('已完成 4 · 已取消 1 · 未完成 5')).toBeInTheDocument();
    expect(screen.getAllByText('阶段 2').length).toBeGreaterThan(0);
    expect(screen.getAllByText('已完成 5 · 已取消 0 · 未完成 6').length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('button', { name: '编辑阶段 · Stage two child' }));
    fireEvent.change(screen.getByLabelText('阶段编号'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: '保存阶段' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/6' && call.method === 'PUT' && call.body.stage === 3)).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '编辑阶段 · Stage two child' }));
    fireEvent.click(screen.getByRole('button', { name: '清除阶段' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/6' && call.method === 'PUT' && call.body.stage === null)).toBe(true));
    failStageWrite = true;
    fireEvent.click(screen.getByRole('button', { name: '编辑阶段 · Stage two child' }));
    fireEvent.change(screen.getByLabelText('阶段编号'), { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: '保存阶段' }));
    expect(await screen.findByText('阶段更新被拒绝')).toBeInTheDocument();
  });

  it('创建子任务时可选阶段并将阶段写入创建请求', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '阶段父任务', creator_id: 'alice', status: 'todo' } }
        : url.includes('/children') ? { tasks: [], total: 0, stages: { mode: 'implicit', total_visible: 0, items: [], ungrouped: { total: 0, done: 0, cancelled: 0, open: 0 } } }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/runs') ? { runs: [] }
        : { task: { id: 7, title: body?.title, stage: body?.stage } };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    await screen.findByText('阶段父任务');
    fireEvent.click(screen.getByRole('button', { name: '添加子任务' }));
    fireEvent.change(screen.getByLabelText('子任务标题'), { target: { value: '阶段二工作' } });
    fireEvent.change(screen.getByLabelText('子任务阶段（可选）'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: '创建子任务' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks' && call.method === 'POST'
      && call.body.parent_id === 5 && call.body.stage === 2)).toBe(true));
  });

  it('没有聊天记录的远程运行展示执行器回传的事件日志', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/5' ? { task: { id: 5, title: '远程执行', creator_id: 'alice', status: 'in_progress', triage_state: 'triaged' } }
        : url === '/api/tasks/5/runs' ? { runs: [{ id: 11, run_id: 'remote-11', status: 'succeeded', summary: '完成摘要' }] }
        : url.endsWith('/runs/11/events') ? { events: [{ id: 91, sequence: 1, type: 'tool_call', data: { name: 'pytest', summary: '运行后端检查' }, created_at: '2026-11-16T10:00:00Z' }] }
        : url.includes('/comments') ? { comments: [], total: 0 } : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    render(<TaskDetail taskId={5} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: /查看历史运行/ }));
    fireEvent.click(await screen.findByRole('button', { name: /运行 #11/ }));
    expect(await screen.findByText('pytest')).toBeInTheDocument();
    expect(screen.getByText('调用工具')).toBeInTheDocument();
  });

  it('任务详情允许把项目任务指派给可调用的团队', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    const calls: { url: string; method?: string; body?: any }[] = [];
    let task = { id: 8, title: '项目任务', creator_id: 'alice', project_id: 3, status: 'todo', revision: 4 };
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method: init?.method, body });
      if (url.endsWith('/assign') && init?.method === 'POST') {
        task = { ...task, assignee_kind: body.assignee_kind, assignee_id: body.assignee_id } as typeof task;
        return { ok: true, json: async () => ({ ok: true, task, run: { id: 20, status: 'queued' } }) } as Response;
      }
      const data = url === '/api/tasks/8' ? { task }
        : url === '/api/teams' ? { teams: [
          { id: 17, name: '执行团队', status: 'active', leader_agent_id: 6, can_assign_tasks: true },
          { id: 18, name: '不可指派的公开团队', status: 'active', leader_agent_id: 7, can_assign_tasks: false },
          { id: 19, name: '已归档团队', status: 'archived', leader_agent_id: 9, can_assign_tasks: true },
        ] }
        : url.includes('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : url.includes('/children') ? { tasks: [], total: 0 }
        : { events: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));

    render(<TaskDetail taskId={8} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '未指派' }));
    const editor = await screen.findByRole('combobox', { name: '指派负责人' });
    expect(await screen.findByRole('option', { name: '执行团队' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '不可指派的公开团队' })).not.toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '已归档团队' })).not.toBeInTheDocument();

    fireEvent.change(editor, { target: { value: 'team:17' } });

    await waitFor(() => expect(calls.find((call) => call.url === '/api/tasks/8/assign')?.body)
      .toEqual({ assignee_kind: 'team', assignee_id: '17', expected_revision: 4 }));
    expect(await screen.findByRole('button', { name: /执行团队/ })).toBeInTheDocument();
  });

  it('右栏展示项目名称并可进入项目详情', async () => {
    useAuth.setState({ currentUser: { id: 'alice', role: 'admin' } as any, isAdmin: true });
    useAgents.setState({ agents: [], fetchAgents: vi.fn() } as any);
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const data = url === '/api/tasks/8' ? { task: { id: 8, title: '项目任务', creator_id: 'alice', project_id: 3, status: 'todo' } }
        : url === '/api/projects/3' ? { id: 3, name: '演示项目' }
        : url.includes('/runs') ? { runs: [] }
        : url.includes('/comments') ? { comments: [], total: 0 }
        : { tasks: [], total: 0 };
      return { ok: true, json: async () => data } as Response;
    }));
    const onOpenProject = vi.fn();
    render(<TaskDetail taskId={8} onBack={vi.fn()} onOpenProject={onOpenProject} />);
    await waitFor(() => expect(screen.getByRole('button', { name: /演示项目/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /演示项目/ }));
    expect(onOpenProject).toHaveBeenCalledWith(3);
  });
});
