/**
 * v22-nav-groups 回归：侧栏按业务大类分组（父级标题 + 组内条目）。
 *
 * 覆盖点：
 * ① 冻结 v1.1 的 6 个 `role="group"` 按顺序出现；
 * ② 当前业务入口齐全，已退场的工作流/回放/独立集成不再出现；
 * ③ 治理项按权限过滤，审批属于协同交付；
 * ④ 告警中心在「观测与系统治理」组内，且未确认角标显示数量；
 * ⑤ 折叠态（48px）隐藏组标题但保留全部条目（`aria-label` 可查）。
 */
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, within, waitFor, fireEvent, act } from '@testing-library/react';
import App from '../App';
import { invalidateCache } from '../utils/requestDedup';

const ADMIN_PERMS = ['project:read', 'project:write', 'project:delete', 'workflow:stop', 'user:manage', 'audit:view'];

function mePayload(role: 'admin' | 'member', extraPermissions: string[] = []) {
  return {
    user: {
      id: role === 'admin' ? 'admin' : 'bob',
      name: role === 'admin' ? '管理员' : 'bob',
      role, must_change_password: false, project_ids: [], custom_permissions: [],
      active: true, created_at: '2026-10-24T00:00:00',
    },
    permissions: {},
    role_permissions: role === 'admin' ? ADMIN_PERMS : extraPermissions,
    must_change_password: false,
  };
}

function mockApi(role: 'admin' | 'member', extraPermissions: string[] = [], unreadSummary: unknown[] = [], workspaceCreationDisabled = false) {
  const fetchMock = vi.fn(async (url: string) => {
    const path = String(url).split('?')[0];
    const body =
      path.endsWith('/api/auth/me') ? mePayload(role, extraPermissions)
      : path.endsWith('/api/config') ? { workspace_creation_disabled: workspaceCreationDisabled }
      : path.endsWith('/api/auth/users') ? { users: [] }
      : path.endsWith('/api/inbox/unread-summary') ? unreadSummary
      : path.endsWith('/api/workspaces') ? { workspaces: [
        { id: 1, name: '默认工作区', slug: 'default', issue_prefix: 'TASK', role: 'member' },
        { id: 2, name: '研发空间', slug: 'engineering', issue_prefix: 'DEV', role: 'owner' },
      ] }
      : path.endsWith('/api/alerts/count') ? { unacknowledged: 3 }
      : path.endsWith('/api/audit/stats') ? { total: 0, today: 0, by_action: [], by_user: [] }
      : path.endsWith('/api/audit') ? { entries: [] }
      : path.endsWith('/api/admin/workflow') ? { stages: [] }
      : path.endsWith('/api/projects') ? { projects: [] }
      : path.endsWith('/api/agents') ? { agents: [] }
      : path.endsWith('/api/rsi/automatic-status') ? { running: false, paused_reasons: ['extractor_unconfigured'], interval_seconds: 60, memory_counts: {}, recent_conversations: [] }
      : {};
    const res: any = {
      ok: true, status: 200, headers: new Map(),
      json: async () => body, text: async () => JSON.stringify(body),
    };
    res.clone = () => res;
    return res as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
}

async function renderApp(role: 'admin' | 'member', extraPermissions: string[] = [], unreadSummary: unknown[] = [], workspaceCreationDisabled = false) {
  mockApi(role, extraPermissions, unreadSummary, workspaceCreationDisabled);
  invalidateCache();
  const utils = render(<App />);
  fireEvent.click(await screen.findByRole('button', { name: '展开全部分组' }));
  expect(within(screen.getByRole('complementary', { name: '主导航侧栏' })).getAllByRole('group')).toHaveLength(6);
  return utils;
}

afterEach(() => {
  vi.unstubAllGlobals();
  invalidateCache();
});

describe('侧栏分组', () => {
  it('直接进入工作台时只展开协同交付，其他分组可从标题打开', async () => {
    window.history.replaceState({}, '', '/');
    mockApi('admin');
    invalidateCache();
    render(<App />);
    const sidebar = within(await screen.findByRole('complementary', { name: '主导航侧栏' }));
    expect(sidebar.getAllByRole('group')).toHaveLength(1);
    expect(sidebar.getByRole('group', { name: '协同交付' })).toBeInTheDocument();
    fireEvent.click(sidebar.getByRole('button', { name: /项目与任务/ }));
    expect(sidebar.getByRole('button', { name: '任务' })).toBeVisible();
  });

  it('切换监控、记忆和知识库时保留同一套分组且页面主题不包裹侧栏', async () => {
    await renderApp('admin');
    const sidebar = screen.getByRole('complementary', { name: '主导航侧栏' });
    const groupNames = () => within(sidebar).getAllByRole('group').map(group => group.getAttribute('aria-label'));
    const original = groupNames();
    for (const page of ['监控', '记忆中心', '知识库', '工作台']) {
      fireEvent.click(within(sidebar).getByRole('button', { name: page }));
      expect(groupNames()).toEqual(original);
      expect(sidebar.closest('.approved-design-shell')).toBeNull();
      expect(within(sidebar).queryByText('更多功能')).toBeNull();
    }
  });
  it('工作区切换器只展示当前用户有成员资格的工作区', async () => {
    await renderApp('admin');
    const selector = screen.getByRole('combobox', { name: '当前工作区' });
    expect(Array.from((selector as HTMLSelectElement).options).map((option) => option.text)).toEqual([
      '默认工作区', '研发空间',
    ]);
    expect(selector).toHaveValue('1');
  });

  it('其他工作区有未读时显示工作区提示点并加载摘要接口', async () => {
    const summary = [{ workspace_id: '2', count: 3 }];
    await renderApp('admin', [], summary);
    expect(await screen.findByLabelText('其他工作区有未读通知')).toBeInTheDocument();
    expect((globalThis.fetch as any).mock.calls.some(([url]: [string]) =>
      String(url).split('?')[0].endsWith('/api/inbox/unread-summary'))).toBe(true);
  });

  it('工作区选择器可以打开成员管理窗口', async () => {
    await renderApp('admin');
    fireEvent.click(screen.getByRole('button', { name: '管理工作区成员' }));
    expect(await screen.findByRole('dialog', { name: '工作区成员' })).toBeInTheDocument();
  });

  it('部署关闭工作区创建时隐藏工作区创建入口', async () => {
    await renderApp('admin', [], [], true);
    expect(screen.queryByRole('button', { name: '新建' })).toBeNull();
    expect(screen.queryByRole('button', { name: '创建工作区' })).toBeNull();
  });

  it('6 个父级分组按冻结 v1.1 顺序出现', async () => {
    await renderApp('admin');
    const labels = within(screen.getByRole('complementary', { name: '主导航侧栏' })).getAllByRole('group').map(g => g.getAttribute('aria-label'));
    expect(labels).toEqual(['协同交付', '项目与任务', '智能体与能力', '编排与执行', '模型与微调', '观测与系统治理']);
  });

  it('每个组的条目集合正确（分组不丢条目）', async () => {
    await renderApp('admin');
    const group = (name: string) => within(screen.getByRole('group', { name }));
    const names = (name: string) =>
      group(name).getAllByRole('button').map(b => b.getAttribute('aria-label'));

    expect(names('智能体与能力')).toEqual(['Agent', '工具库', '知识库', '记忆中心']);
    // v26：侧栏「Agent 详情」二级入口已移除（列表点卡片即进详情），这里锁死不再回来
    expect(names('智能体与能力')).not.toContain('Agent 详情');
    expect(names('编排与执行')).toEqual(['场景', '自动化', 'Agent 管控', '运行时']);
    expect(names('协同交付')).toEqual(['工作台', '对话中心', '收件箱', '审批', '团队']);
    expect(names('项目与任务')).toEqual(['项目', '任务', '任务状态']);
    // v27-A：「小队中心」独立页与 Teams·squads tab 是同实体双入口，侧栏项已删（功能并入 团队与小队）
    expect(names('协同交付')).not.toContain('小队中心');
    expect(names('模型与微调')).toEqual(['决策模型目录', '微调工厂']);
    for (const label of ['工作流', '回放', '对外集成', '小队中心', '角色', '执行隔离', '环境参谋']) {
      expect(screen.queryByRole('button', { name: label })).toBeNull();
    }
    expect(names('观测与系统治理')).toEqual(['监控', '告警中心', '用户管理', '审计日志', '安全策略']);
  });

  it('系统治理项按权限过滤，member 仍能看到协同审批', async () => {
    await renderApp('member');
    const govern = within(screen.getByRole('group', { name: '观测与系统治理' }));
    expect(govern.getAllByRole('button').map(b => b.getAttribute('aria-label'))).toEqual(['告警中心']);
    expect(within(screen.getByRole('group', { name: '协同交付' })).getByRole('button', { name: '审批' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '用户管理' })).toBeNull();
    expect(screen.queryByRole('button', { name: '审计日志' })).toBeNull();
    expect(screen.queryByRole('button', { name: '安全策略' })).toBeNull();
  });

  it('运行时监控是主机级数据，只向管理员展示', async () => {
    await renderApp('member', ['project:read']);
    expect(screen.queryByRole('button', { name: '监控' })).toBeNull();
  });

  it('user:manage 自定义权限不暴露只接受管理员身份的安全策略', async () => {
    await renderApp('member', ['user:manage']);
    expect(screen.getByRole('button', { name: '用户管理' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '安全策略' })).toBeNull();
  });

  it('管理员可从治理导航打开安全策略和任务编号设置', async () => {
    await renderApp('admin');
    fireEvent.click(screen.getByRole('button', { name: '安全策略' }));
    expect(await screen.findByRole('textbox', { name: '任务编号前缀' })).toBeInTheDocument();
    expect(Array.from(document.querySelectorAll('main h1, main h2'))
      .filter((el) => !el.closest('.app-top'))
      .map((el) => (el.textContent || '').trim())
      .filter((text) => text === '安全策略')).toEqual([]);
  });

  it('告警中心落在观测组，且显示未确认角标', async () => {
    await renderApp('admin');
    const alertsBtn = within(screen.getByRole('group', { name: '观测与系统治理' }))
      .getByRole('button', { name: '告警中心' });
    expect(alertsBtn.textContent).toContain('3');
  });

  it('侧栏可单独折叠和全部展开，恢复管理员全部入口', async () => {
    await renderApp('admin');
    const sidebar = within(screen.getByRole('complementary', { name: '主导航侧栏' }));
    const toggle = sidebar.getByRole('button', { name: /智能体与能力/ });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(sidebar.queryByRole('button', { name: '知识库' })).toBeNull();
    fireEvent.click(toggle);
    fireEvent.click(sidebar.getByRole('button', { name: '折叠全部分组' }));
    expect(sidebar.queryAllByRole('group')).toHaveLength(0);
    fireEvent.click(sidebar.getByRole('button', { name: '展开全部分组' }));
    expect(sidebar.getAllByRole('group').flatMap(group => within(group).getAllByRole('button'))).toHaveLength(23);
  });

  it('折叠态隐藏组标题，但条目仍可通过 aria-label 定位', async () => {
    await renderApp('admin');
    expect(screen.queryByText('智能体与能力')).not.toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /收起/ }));
    await waitFor(() => expect(screen.queryByText('智能体与能力')).toBeNull());
    // 条目仍在（图标按钮，aria-label 不变）
    expect(screen.getByRole('button', { name: '用户管理' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '团队' })).toBeInTheDocument();
  });

  it.each(['/detail', '/specs', '/runtime', '/workflow', '/roles', '/docs', '/templates'])(
    '旧入口 %s 不再挂载遗留页面，回落到项目页', async (path) => {
      window.history.replaceState({}, '', path);
      await renderApp('admin');
      expect(screen.getByRole('heading', { name: '项目' })).toBeInTheDocument();
      expect(screen.queryByRole('heading', { name: /工作台|变更详情|规格|运行时数据|工作流画布|文档/ })).toBeNull();
    },
  );
});

describe('文档资料 · 原型入口仅管理员可见', () => {
  const LINK_NAME = /文档资料/;

  it('admin 页面不提供内部原型链接', async () => {
    await renderApp('admin');
    expect(screen.queryByRole('link', { name: LINK_NAME })).toBeNull();
  });

  it('普通成员看不到（不是隐藏，是不渲染）', async () => {
    await renderApp('member');
    expect(screen.queryByRole('link', { name: LINK_NAME })).toBeNull();
    expect(screen.queryByText(/原型/)).toBeNull();
  });
});

describe('页内不再重复页名（壳层 .crumb 唯一）', () => {
  // W2 批 2 已迁移的 13 个视图；Agent 列表页因并行 change（v22-agent-runtime-model）暂未迁移
  const MIGRATED = ['工具库', '场景', '自动化', '项目', '任务', '收件箱',
    '团队', '知识库', '记忆中心', '监控', '告警中心', '审批', '用户管理', '审计日志', '安全策略'];

  it.each(MIGRATED)('%s 页内没有与页名相同的大字标题', async (label) => {
    await renderApp('admin');
    fireEvent.click(screen.getByRole('button', { name: label }));
    await act(async () => { await Promise.resolve(); });
    expect(screen.queryByRole('heading', { name: '页面渲染出错' })).toBeNull();
    await waitFor(() => {
      // 壳层顶栏的 .crumb 现在用 h1 承载（a11y），它不属于「页内标题」，要排除
      const headings = Array.from(document.querySelectorAll('main h1, main h2'))
        .filter((el) => !el.closest('.app-top'))
        .map((el) => (el.textContent || '').trim());
      const dup = headings.filter((t) => t === label || t.endsWith(label));
      expect(dup).toEqual([]);
    });
  });
});
