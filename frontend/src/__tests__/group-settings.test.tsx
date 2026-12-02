import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import GroupSettings from '../components/chat/GroupSettings';
import { useAuth } from '../stores/auth';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { invalidateCache } from '../utils/requestDedup';

const group = { id: 41, kind: 'group' as const, workspace_id: 7, owner_id: 'alice', agent_id: null,
  channel_type: 'web', title: '协作群', created_at: '', updated_at: '' };
const agents = [{ id: 9, name: '研究 Agent', available: true }, { id: 10, name: '待授权 Agent', available: false }];
const props = { group, canManage: true, agents, permissionKey: '9:1' };
const fetchMock = vi.fn();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
let revision: number;
let mode: string;
let routingAgent: number | null;
let budget: number;
let rules: { id: number; intent: string; mime_type: string | null; target_agent_id: number; priority: number; version: number; hit_count: number; target_available: boolean }[];
beforeEach(() => {
  invalidateCache(); revision = 3; mode = 'mention_only'; routingAgent = null; budget = 0; rules = [];
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'user' } as never }); setActiveWorkspaceId(7);
  vi.stubGlobal('fetch', fetchMock); fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
    const method = init.method || 'GET', body = init.body ? JSON.parse(String(init.body)) : {};
    if (url.endsWith('/policy')) {
      if (method === 'PUT') { mode = body.mode; revision++; }
      return json({ mode, revision });
    }
    if (url.endsWith('/routing-config')) {
      if (method === 'PUT') { routingAgent = body.routing_agent_id; budget = body.max_route_tokens; revision++; }
      return json({ conversation_id: 41, mode, revision, routing_agent_id: routingAgent, max_route_tokens: budget, target_available: routingAgent === 9 });
    }
    if (url.endsWith('/agent-model-grants')) return json({ items: [{ agent_id: 9, target_available: true, budget_tokens: 800 }] });
    if (url.endsWith('/routing-rules')) {
      if (method === 'POST') { rules.push({ ...body, id: 2, version: 1, hit_count: 0, target_available: true }); revision++; return json(rules[0], 201); }
      return json({ policy_revision: revision, rules });
    }
    if (url.includes('/routing-rules/2')) {
      if (method === 'PATCH') { rules[0] = { ...rules[0], ...body, version: rules[0].version + 1 }; revision++; return json(rules[0]); }
      if (method === 'DELETE') { rules = []; revision++; return new Response(null, { status: 204 }); }
    }
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); setActiveWorkspaceId(null); useAuth.setState({ currentUser: null }); });
const ready = async () => { await screen.findByText(/当前策略版本：/); return screen.getByRole('button', { name: '保存触发模式' }); };
const seed = () => { rules = [{ id: 2, intent: 'summarize', mime_type: 'application/pdf', target_agent_id: 9, priority: 50, version: 4, hit_count: 12, target_available: true }]; };

describe('群策略与规则设置', () => {
  it('三种模式明确展示，普通成员只读且不能提交规则', async () => {
    render(<GroupSettings {...props} canManage={false} />);
    expect(await ready()).toBeDisabled(); expect(screen.getByText(/仅群主和管理员可以修改/)).toBeInTheDocument();
    expect(screen.getByRole('option', { name: '仅点名' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: '自动分派' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: '先建议，确认后执行' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '创建规则' })).toBeDisabled();
  });
  it('修改触发模式附带当前版本，不暗示已具备模型执行资格', async () => {
    render(<GroupSettings {...props} />); await ready();
    fireEvent.change(screen.getByLabelText('群触发模式'), { target: { value: 'suggest' } });
    fireEvent.click(screen.getByRole('button', { name: '保存触发模式' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/policy', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ mode: 'suggest', revision: 3 }) })));
    expect(screen.getByText(/明确 @ 也需要确认/)).toBeInTheDocument();
  });
  it('路由候选需要两层授权，预算按合同保存，关闭使用null和0', async () => {
    render(<GroupSettings {...props} />); await ready();
    const picker = screen.getByLabelText('路由 Agent');
    expect(within(picker).queryByRole('option', { name: '待授权 Agent' })).not.toBeInTheDocument();
    fireEvent.change(picker, { target: { value: '9' } });
    fireEvent.change(screen.getByLabelText('每消息路由 Token 上限'), { target: { value: '700' } });
    fireEvent.click(screen.getByRole('button', { name: '保存路由配置' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/routing-config', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ policy_revision: 3, routing_agent_id: 9, max_route_tokens: 700 }) })));
    await screen.findByText('路由配置已保存');
    fireEvent.change(picker, { target: { value: '' } }); fireEvent.click(screen.getByRole('button', { name: '保存路由配置' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/routing-config', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ policy_revision: 4, routing_agent_id: null, max_route_tokens: 0 }) })));
  });
  it('创建规则只提交合法字段和策略版本', async () => {
    render(<GroupSettings {...props} />); await ready();
    fireEvent.change(screen.getByLabelText('意图标识'), { target: { value: 'summarize' } });
    fireEvent.change(screen.getByLabelText('文件类型（可选）'), { target: { value: 'application/pdf' } });
    fireEvent.change(screen.getByLabelText('处理 Agent'), { target: { value: '9' } });
    fireEvent.click(screen.getByRole('button', { name: '创建规则' }));
    await screen.findByText('规则已创建');
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/routing-rules', expect.objectContaining({ method: 'POST', body: JSON.stringify({ intent: 'summarize', mime_type: 'application/pdf', target_agent_id: 9, priority: 50, policy_revision: 3 }) }));
  });
  it('编辑与撤销携带规则版本及最新策略版本；撤销先确认', async () => {
    seed(); render(<GroupSettings {...props} />); await screen.findByText('summarize');
    fireEvent.click(screen.getByRole('button', { name: '编辑规则 summarize' }));
    fireEvent.change(screen.getByLabelText('优先级'), { target: { value: '80' } });
    fireEvent.click(screen.getByRole('button', { name: '保存规则修改' })); await screen.findByText('规则已更新');
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/routing-rules/2', expect.objectContaining({ method: 'PATCH', body: expect.stringContaining('"version":4') }));
    fireEvent.click(screen.getByRole('button', { name: '撤销规则 summarize' }));
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: '确认撤销规则' })); await screen.findByText('规则已撤销');
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/routing-rules/2?version=5&policy_revision=4', expect.objectContaining({ method: 'DELETE' }));
  });
  it('409冲突不重试写入，要求重新读取后再确认', async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((url: string, init: RequestInit = {}) => init.method === 'PUT' ? Promise.resolve(json({ detail: '群策略版本已变化，请刷新后重试' }, 409)) : original(url, init));
    render(<GroupSettings {...props} />); await ready();
    fireEvent.click(screen.getByRole('button', { name: '保存触发模式' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('刷新');
    expect(screen.getByRole('button', { name: '保存触发模式' })).toBeDisabled();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'PUT')).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: '刷新设置' }));
    await waitFor(() => expect(screen.getByRole('button', { name: '保存触发模式' })).toBeEnabled());
  });
  it('读取失败清空旧规则并关闭修改入口', async () => {
    seed(); render(<GroupSettings {...props} />); await screen.findByText('summarize');
    fetchMock.mockResolvedValue(json({ detail: '成员已移除' }, 404));
    fireEvent.click(screen.getByRole('button', { name: '刷新设置' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('加载');
    expect(screen.queryByText('summarize')).not.toBeInTheDocument(); expect(screen.getByRole('button', { name: '保存触发模式' })).toBeDisabled();
  });
  it('策略、路由和规则版本不一致时不能用混合快照写入', async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((url: string, init: RequestInit = {}) => url.endsWith('/routing-rules') ? Promise.resolve(json({ policy_revision: 4, rules: [] })) : original(url, init));
    render(<GroupSettings {...props} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('变化');
    expect(screen.getByRole('button', { name: '保存路由配置' })).toBeDisabled();
  });
  it('非法文件类型显示可纠正的提示而不静默失败或提交', async () => {
    render(<GroupSettings {...props} />); await ready();
    fireEvent.change(screen.getByLabelText('意图标识'), { target: { value: 'summarize' } });
    fireEvent.change(screen.getByLabelText('处理 Agent'), { target: { value: '9' } });
    fireEvent.change(screen.getByLabelText('文件类型（可选）'), { target: { value: 'PDF' } });
    fireEvent.click(screen.getByRole('button', { name: '创建规则' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('文件类型');
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  });
});
