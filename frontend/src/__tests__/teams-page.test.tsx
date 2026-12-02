import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import Teams from '../pages/Teams';
import { useTeams } from '../stores/teams';
import { useAgents } from '../stores/agents';
import { useAuth } from '../stores/auth';
import { invalidateCache } from '../utils/requestDedup';

const TEAM = (over: Record<string, any> = {}) => ({
  id: 1, slug: 'core', name: '研发团队', description: '研发交付', owner_user_id: 'alice', status: 'active',
  leader_agent_id: 7, leader_name: '审查助手', instructions: '拆解、评审和汇总',
  quota: { max_agents: 20, max_members: 5, token_soft_limit: 80000, token_hard_limit: 100000 },
  member_count: 2, agent_count: 1, ...over,
});
const MEMBERS = [{ id: 1, user_id: 'alice', role: 'owner' }, { id: 2, user_id: 'bob', role: 'member' }];
const ASSETS = { agents: [], tools: [], knowledge_sources: [], domains: [] };
const DETAIL = (over: Record<string, any> = {}) => ({
  team: TEAM(), members: MEMBERS, assets: ASSETS,
  agent_members: [{ id: 1, agent_id: 7, name: '审查助手', role: 'leader', status: 'active', runtime: 'hermes' }], ...over,
});
function mockApi(over: Record<string, { status?: number; body: any }> = {}) {
  const calls: { url: string; method: string; body?: any }[] = [];
  const routes: Record<string, { status?: number; body: any }> = {
    'GET /api/teams': { body: { teams: [TEAM()] } },
    'GET /api/teams/core': { body: DETAIL() },
    'GET /api/teams/core/tasks': { body: { tasks: [], total: 0 } },
    'GET /api/tasks': { body: { tasks: [{ id: 5, title: '实现登录' }] } },
    'GET /api/auth/users': { body: { users: ['alice', 'bob', 'carol'].map(id => ({ id, name: id, role: 'member' })) } },
    'GET /api/agents': { body: { agents: [{ id: 7, name: '审查助手', owner_id: 'alice', status: 'active' }] } },
    ...over,
  };
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const method = init?.method || 'GET'; const path = String(url);
    calls.push({ url: path, method, body: init?.body ? JSON.parse(init.body) : undefined });
    const hit = routes[`${method} ${path}` as keyof typeof routes]
      || routes[`${method} ${path.split('?')[0]}` as keyof typeof routes]
      || { status: 404, body: { detail: '未配置接口' } };
    return new Response(JSON.stringify(hit.body), { status: hit.status ?? 200,
      headers: { 'Content-Type': 'application/json' } });
  }));
  return calls;
}
async function open(section?: string) {
  fireEvent.click(await screen.findByRole('button', { name: '打开团队 研发团队' }));
  await screen.findByLabelText('团队详情');
  if (section) fireEvent.click(screen.getByRole('button', { name: section }));
}
beforeEach(() => {
  invalidateCache(); vi.clearAllMocks();
  useAuth.setState({ currentUser: { id: 'alice', name: 'alice', role: 'admin' } as any, isAdmin: true });
  useAgents.setState({ agents: [], loading: false });
  useTeams.setState({ teams: [], teamsError: null, teamsLoading: false, detail: null, detailError: null, detailLoading: false });
});

describe('统一团队页面', () => {
  it('展示领导者和职责，合并后不再访问独立小队列表', async () => {
    const calls = mockApi(); render(<Teams />);
    await screen.findByText('研发团队');
    expect(screen.getByText('审查助手')).toBeInTheDocument();
    expect(screen.getByText('拆解、评审和汇总')).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: '小队' })).toBeNull();
    expect(calls.some(c => c.url === '/api/squads')).toBe(false);
  });
  it('空态提供真实创建入口，不展示资产容器需求说明', async () => {
    mockApi({ 'GET /api/teams': { body: { teams: [] } } }); render(<Teams />);
    expect(await screen.findByRole('button', { name: '创建第一个团队' })).toBeInTheDocument();
    expect(screen.queryByText(/谁的资产/)).toBeNull();
  });
  it('非法slug阻止提交', async () => {
    const calls = mockApi(); render(<Teams />);
    fireEvent.click(screen.getByRole('button', { name: '新建团队' }));
    fireEvent.change(screen.getByLabelText('团队 slug'), { target: { value: 'Bad Slug' } });
    fireEvent.click(screen.getByRole('button', { name: '创建团队' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('slug 必须匹配');
    expect(calls.some(c => c.method === 'POST')).toBe(false);
  });
  it('创建冲突展示后端错误，拥有者从用户目录选择', async () => {
    const calls = mockApi({ 'POST /api/teams': { status: 409, body: { detail: 'slug 已占用' } } }); render(<Teams />);
    fireEvent.click(screen.getByRole('button', { name: '新建团队' }));
    fireEvent.change(screen.getByLabelText('团队 slug'), { target: { value: 'new-team' } });
    fireEvent.change(screen.getByLabelText('团队名称'), { target: { value: '新团队' } });
    await screen.findByRole('option', { name: 'carol · carol' });
    fireEvent.change(screen.getByLabelText('团队 Owner'), { target: { value: 'carol' } });
    fireEvent.click(screen.getByRole('button', { name: '创建团队' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('slug 已占用');
    expect(calls.find(c => c.method === 'POST')?.body.owner_user_id).toBe('carol');
  });
  it('成员下拉只提供未加入用户，添加后身份固定为成员', async () => {
    const calls = mockApi({ 'POST /api/teams/core/members': { body: { ok: true } } }); render(<Teams />); await open('成员与 Agent');
    const selector = screen.getByRole('combobox', { name: '选择团队成员' });
    await within(selector).findByRole('option', { name: 'carol · carol' });
    expect(within(selector).queryByRole('option', { name: 'bob · bob' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: '成员角色' })).toBeNull();
    fireEvent.change(selector, { target: { value: 'carol' } });
    fireEvent.click(screen.getByRole('button', { name: '添加成员' }));
    await waitFor(() => expect(calls.find(c => c.method === 'POST')?.body).toEqual({ user_id: 'carol', role: 'member' }));
    expect(screen.getByRole('button', { name: '移出团队 审查助手' })).toBeDisabled();
  });
  it('可移除普通成员，拥有者通过转让产生', async () => {
    const calls = mockApi({ 'DELETE /api/teams/core/members/bob': { body: { ok: true } } }); render(<Teams />); await open('成员与 Agent');
    expect(screen.queryByRole('button', { name: /移除 alice/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '移除 bob（bob）' }));
    await waitFor(() => expect(calls.some(c => c.method === 'DELETE' && c.url.endsWith('/members/bob'))).toBe(true));
  });
  it('归档后成员添加、Agent创建与资源挂载均禁用', async () => {
    mockApi({ 'GET /api/teams/core': { body: DETAIL({ team: TEAM({ status: 'archived' }) }) } }); render(<Teams />); await open('成员与 Agent');
    expect(screen.getByRole('button', { name: '添加成员' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '创建 Agent 并加入团队' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: '资源与配额' }));
    expect(screen.getByRole('button', { name: '挂载' })).toBeDisabled();
  });
  it('释放资源保留资源种类，已退场工作流不重新出现', async () => {
    const calls = mockApi({
      'GET /api/teams/core': { body: DETAIL({ assets: { ...ASSETS, tools: [{ id: 42, name: '审查技能' }] } }) },
      'POST /api/teams/core/assets/tools/42/release': { body: { ok: true } },
    }); render(<Teams />); await open('资源与配额');
    fireEvent.click(screen.getByRole('button', { name: '释放' }));
    await waitFor(() => expect(calls.some(c => c.url === '/api/teams/core/assets/tools/42/release')).toBe(true));
    expect(screen.queryByRole('option', { name: '工作流' })).toBeNull();
  });
  it('转让拥有者需要确认，降为成员而非admin', async () => {
    const calls = mockApi({ 'POST /api/teams/core/transfer-owner': { body: { ok: true } } }); render(<Teams />); await open('团队设置');
    fireEvent.change(screen.getByLabelText('选择新 Owner'), { target: { value: 'bob' } });
    const submit = screen.getByRole('button', { name: '转让 owner' });
    expect(submit).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: '我确认转让后自己降为成员' }));
    fireEvent.click(submit);
    await waitFor(() => expect(calls.find(c => c.method === 'POST')?.body).toEqual({ new_owner: 'bob', confirm: true }));
  });
  it('资源挂载冲突原样显示', async () => {
    mockApi({ 'POST /api/teams/core/assets/tools/9/claim': { status: 400, body: { detail: '只能转让自己的资产' } } });
    render(<Teams />); await open('资源与配额');
    fireEvent.change(screen.getByLabelText('资产类型'), { target: { value: 'tools' } });
    fireEvent.change(screen.getByLabelText('资产 ID'), { target: { value: '9' } });
    fireEvent.click(screen.getByRole('button', { name: '挂载' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('只能转让自己的资产');
  });
  it('创建Agent入口回传当前团队，不要求手填编号', async () => {
    mockApi(); const create = vi.fn(); render(<Teams onCreateAgent={create} />); await open('成员与 Agent');
    fireEvent.click(screen.getByRole('button', { name: '创建 Agent 并加入团队' }));
    expect(create).toHaveBeenCalledWith({ kind: 'team', ref: 'core' });
  });
  it('领导者和规约由成员选择并准确保存', async () => {
    const calls = mockApi({ 'PUT /api/teams/core/execution': { body: { ok: true } } }); render(<Teams />); await open('任务执行');
    fireEvent.change(screen.getByLabelText('团队职责与协作规约'), { target: { value: '先拆解，再汇总' } });
    fireEvent.click(screen.getByRole('button', { name: '保存执行配置' }));
    await waitFor(() => expect(calls.find(c => c.method === 'PUT')?.body).toEqual({ leader_agent_id: 7, instructions: '先拆解，再汇总' }));
  });
  it('团队任务指派使用统一团队端点并传递任务 ID', async () => {
    const calls = mockApi({ 'POST /api/teams/core/assign': { body: { ok: true, deduped: false } } });
    render(<Teams />); await open('任务执行');
    await screen.findByRole('option', { name: '#5 实现登录' });
    fireEvent.change(screen.getByRole('combobox', { name: '选择任务指派给团队' }), { target: { value: '5' } });
    await waitFor(() => expect(calls.find(c => c.url === '/api/teams/core/assign' && c.method === 'POST')?.body).toEqual({ task_id: 5 }));
    expect(calls.some(c => c.url.startsWith('/api/squads'))).toBe(false);
  });
  it('任务读取失败显示错误而不是空列表', async () => {
    mockApi({ 'GET /api/teams/core/tasks': { status: 403, body: { detail: '团队任务不可访问' } } }); render(<Teams />); await open();
    expect(await screen.findByRole('alert')).toHaveTextContent('团队任务不可访问');
    expect(screen.queryByText('当前筛选下没有团队任务。')).toBeNull();
  });
  it('创建团队任务失败在当前任务分区显示', async () => {
    mockApi({ 'POST /api/tasks': { status: 400, body: { detail: '任务标题不合法' } } }); render(<Teams />); await open();
    fireEvent.change(screen.getByRole('textbox', { name: '新任务标题' }), { target: { value: '错误任务' } });
    fireEvent.click(screen.getByRole('button', { name: '创建任务' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('任务标题不合法');
  });
  it('筛选切换后迟到的旧任务请求不得覆盖新列表', async () => {
    mockApi(); const baseFetch = globalThis.fetch;
    let resolveOld!: (value: Response) => void;
    const old = new Promise<Response>(resolve => { resolveOld = resolve; });
    const fetcher = vi.fn((url: any, init?: any) => {
      const path = String(url);
      if (path.startsWith('/api/teams/core/tasks?')) {
        if (!path.includes('status=')) return old;
        return Promise.resolve(new Response(JSON.stringify({ tasks: [{ id: 20, title: '新筛选任务', status: 'todo' }], total: 1 })));
      }
      return baseFetch(url, init);
    });
    vi.stubGlobal('fetch', fetcher); render(<Teams />); await open();
    await waitFor(() => expect(fetcher.mock.calls.some(call => String(call[0]).startsWith('/api/teams/core/tasks?'))).toBe(true));
    fireEvent.change(screen.getByLabelText('状态'), { target: { value: 'todo' } });
    await screen.findByText('新筛选任务');
    resolveOld(new Response(JSON.stringify({ tasks: [{ id: 10, title: '过期任务', status: 'done' }], total: 1 })));
    await old;
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(screen.queryByText('过期任务')).toBeNull();
    expect(screen.getByText('新筛选任务')).toBeInTheDocument();
  });
  it('创建成功后立即显示新增任务，不复用创建前缓存', async () => {
    mockApi(); const baseFetch = globalThis.fetch; let created = false;
    vi.stubGlobal('fetch', vi.fn((url: any, init?: any) => {
      if (String(url) === '/api/tasks' && init?.method === 'POST') {
        created = true;
        return Promise.resolve(new Response(JSON.stringify({ id: 30, title: '新建团队任务' })));
      }
      if (String(url).startsWith('/api/teams/core/tasks?')) {
        return Promise.resolve(new Response(JSON.stringify({
          tasks: created ? [{ id: 30, title: '新建团队任务', status: 'backlog' }] : [], total: created ? 1 : 0,
        })));
      }
      return baseFetch(url, init);
    }));
    render(<Teams />); await open(); await screen.findByText('当前筛选下没有团队任务。');
    fireEvent.change(screen.getByRole('textbox', { name: '新任务标题' }), { target: { value: '新建团队任务' } });
    fireEvent.click(screen.getByRole('button', { name: '创建任务' }));
    expect(await screen.findByText('新建团队任务')).toBeInTheDocument();
  });
});
