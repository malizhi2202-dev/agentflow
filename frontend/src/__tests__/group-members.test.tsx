import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, within, waitFor } from '@testing-library/react';
import ConversationCenter from '../pages/ConversationCenter';
import GroupMembers from '../components/chat/GroupMembers';
import type { GroupMember } from '../components/chat/types';
import { useChat } from '../stores/chat';
import { useAuth } from '../stores/auth';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { invalidateCache } from '../utils/requestDedup';

const group = { id: 41, kind: 'group' as const, workspace_id: 7, owner_id: 'bob',
  agent_id: null, channel_type: 'web', title: '协作测试群', created_at: '', updated_at: '' };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json' },
});

describe('群成员操作', () => {
  let members: GroupMember[];
  let grants: { agent_id: number; status: string }[];
  const agents = [{ id: 9, name: '研究 Agent', owner_id: 'alice', status: 'running' },
    { id: 10, name: '他人的 Agent', owner_id: 'bob', status: 'running' }];
  const onLeave = vi.fn();
  const onChanged = vi.fn();
  const renderMembers = () => render(<GroupMembers group={group} userId="alice" agents={agents}
    onLeave={onLeave} onChanged={onChanged} onBack={vi.fn()} />);
  beforeEach(() => {
    onLeave.mockReset(); onChanged.mockReset();
    members = [
      { id: 1, conversation_id: 41, member_kind: 'user', user_id: 'alice', agent_id: null,
        role: 'owner', membership_version: 1, left_at: null },
      { id: 2, conversation_id: 41, member_kind: 'user', user_id: 'bob', agent_id: null,
        role: 'member', membership_version: 1, left_at: null },
      { id: 3, conversation_id: 41, member_kind: 'agent', user_id: null, agent_id: 9,
        role: 'member', membership_version: 1, left_at: null },
    ];
    grants = [];
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/workspaces/7/members') return json({ members: [
        { user_id: 'alice', name: 'Alice' }, { user_id: 'bob', name: 'Bob' }, { user_id: 'carol', name: 'Carol' },
      ] });
      if (url.endsWith('/members') && (!init.method || init.method === 'GET')) return json(members);
      if (url.endsWith('/agent-grants')) return json(grants);
      if (url.endsWith('/owner')) {
        members = members.map(member => ({ ...member, role: member.id === 2 ? 'owner' : 'member' }));
        return json({ ...group, owner_id: 'bob' });
      }
      if (url.endsWith('/agent-grants/9')) {
        grants = init.method === 'PUT' ? [{ agent_id: 9, status: 'authorized' }] : [];
      }
      return new Response(null, { status: 204 });
    });
  });

  it('独立显示人类和 Agent，未授权状态明确且群主不能直接退出', async () => {
    renderMembers();
    expect(await screen.findByText('Alice')).toBeInTheDocument();
    expect(screen.getByText('研究 Agent')).toBeInTheDocument();
    expect(screen.getByText('未授权群调用')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '退出群' })).toBeDisabled();
    expect(screen.getByText(/群主须先把群转让/)).toBeInTheDocument();
  });

  it('模型连接设置由成员主动展开，区分连接和群模型授权', async () => {
    const previous = fetchMock.getMockImplementation();
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/group-model-connections') return json({ items: [] });
      if (url.endsWith('/agent-model-grants')) return json({ items: [] });
      return previous!(url, init);
    });
    renderMembers();
    await screen.findByText('Alice');
    expect(screen.queryByRole('region', { name: '模型连接与群 Agent 授权' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '配置模型连接' }));
    expect(await screen.findByRole('region', { name: '模型连接与群 Agent 授权' })).toBeInTheDocument();
    expect(screen.getByText('1 · 保存自己的 API 连接')).toBeInTheDocument();
    expect(screen.getByText('2 · 授权群内 Agent 的固定模型')).toBeInTheDocument();
  });

  it('新群直接添加自己的待命 Agent，保存后更新列表', async () => {
    const agentMember=members[2];
    members=members.slice(0,1);
    const original=fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async(url:string,init:RequestInit={})=>{
      if(url.endsWith('/members')&&init.method==='POST'){
        members=[...members,agentMember];
        grants=[{agent_id:9,status:'authorized'}];
        return json(agentMember);
      }
      return original(url,init);
    });
    render(<GroupMembers initialAgentInvite group={group} userId="alice" agents={[{...agents[0],status:'standby'},agents[1]]}
      onLeave={onLeave} onChanged={onChanged} onBack={vi.fn()}/>);
    const search=await screen.findByLabelText('搜索可添加的 Agent');
    expect(screen.queryByRole('button',{name:'添加 他人的 Agent 入群'})).toBeNull();
    fireEvent.change(search,{target:{value:'研究'}});
    fireEvent.click(screen.getByRole('button',{name:'添加 研究 Agent 入群'}));
    await screen.findByText('研究 Agent 已加入群聊');
    expect(screen.queryByRole('button',{name:'添加 研究 Agent 入群'})).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/members',expect.objectContaining({
      method:'POST',body:JSON.stringify({member_kind:'agent',agent_id:9})}));
  });

  it('邀请人和 Agent 使用各自真实身份字段', async () => {
    renderMembers();
    const peopleSelect = await screen.findByRole('combobox', { name: '工作区成员' });
    fireEvent.change(peopleSelect, { target: { value: 'carol' } });
    fireEvent.click(screen.getByRole('button', { name: '邀请入群' }));
    await screen.findByText('已保存');
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/members', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ member_kind: 'user', user_id: 'carol' }),
    }));
    fireEvent.change(screen.getByRole('combobox', { name: '成员类型' }), { target: { value: 'agent' } });
    fireEvent.change(screen.getByRole('combobox', { name: '可用 Agent' }), { target: { value: '10' } });
    fireEvent.click(screen.getByRole('button', { name: '邀请入群' }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(2));
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/members', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ member_kind: 'agent', agent_id: 10 }),
    }));
  });

  it('授权需确认，可撤销，状态来自刷新后的 API', async () => {
    renderMembers();
    fireEvent.click(await screen.findByRole('button', { name: '授权群调用' }));
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PUT')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: '确认操作' }));
    expect(await screen.findByText('已授权群调用')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '撤销授权' }));
    fireEvent.click(screen.getByRole('button', { name: '确认操作' }));
    expect(await screen.findByText('未授权群调用')).toBeInTheDocument();
  });

  it('群主不能授予他人 Agent 权限，普通成员不能管理其他成员', async () => {
    members[2].agent_id = 10;
    renderMembers();
    expect(await screen.findByText('待 Agent 拥有者授权')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '授权群调用' })).not.toBeInTheDocument();
    cleanup();
    members[0].role = 'member'; members[1].role = 'owner';
    renderMembers();
    await screen.findByText('Alice');
    expect(screen.queryByRole('button', { name: '邀请入群' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '转让群主' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^移除/ })).not.toBeInTheDocument();
  });

  it('邀请候选仅保留同工作区或未绑定工作区的可用 Agent', async () => {
    render(<GroupMembers group={group} userId="alice" agents={[
      { id: 20, name: '同工作区', workspace_id: 7, status: 'running' },
      { id: 21, name: '未绑定工作区', workspace_id: null, status: 'running' },
      { id: 22, name: '其他工作区', workspace_id: 8, status: 'running' },
      { id: 23, name: '已禁用', workspace_id: 7, status: 'disabled' },
      { id: 9, name: '已经入群', workspace_id: 7, status: 'running' },
    ]} onLeave={onLeave} onChanged={onChanged} onBack={vi.fn()} />);
    fireEvent.change(await screen.findByRole('combobox', { name: '成员类型' }), { target: { value: 'agent' } });
    const options = within(screen.getByRole('combobox', { name: '可用 Agent' }));
    expect(options.getByRole('option', { name: '同工作区' })).toBeInTheDocument();
    expect(options.getByRole('option', { name: '未绑定工作区' })).toBeInTheDocument();
    expect(options.queryByRole('option', { name: '其他工作区' })).not.toBeInTheDocument();
    expect(options.queryByRole('option', { name: '已禁用' })).not.toBeInTheDocument();
    expect(options.queryByRole('option', { name: '已经入群' })).not.toBeInTheDocument();
  });

  it('转让给人类成员后才能退出，取消不发送写请求', async () => {
    renderMembers();
    fireEvent.click(await screen.findByRole('button', { name: '转让群主' }));
    fireEvent.click(screen.getByRole('button', { name: '取消' }));
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/owner'))).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: '转让群主' }));
    fireEvent.click(screen.getByRole('button', { name: '确认操作' }));
    await waitFor(() => expect(screen.getByRole('button', { name: '退出群' })).toBeEnabled());
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/owner', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ member_id: 2 }),
    }));
    fireEvent.click(screen.getByRole('button', { name: '退出群' }));
    fireEvent.click(screen.getByRole('button', { name: '确认操作' }));
    await waitFor(() => expect(onLeave).toHaveBeenCalledOnce());
  });

  it('移除成员有确认且使用群成员 ID', async () => {
    renderMembers();
    fireEvent.click(await screen.findByRole('button', { name: '移除 Bob' }));
    expect(within(screen.getByRole('group', { name: '确认成员操作' })).getByText(/从群中移除 Bob/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '确认操作' }));
    await screen.findByText('已保存');
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups/41/members/2', expect.objectContaining({ method: 'DELETE' }));
  });

  it('撤权后刷新清除旧成员与管理按钮，失败可见', async () => {
    renderMembers();
    await screen.findByText('Alice');
    fetchMock.mockImplementation(async () => json({ detail: '群不存在或无权限' }, 404));
    fireEvent.click(screen.getByRole('button', { name: '刷新成员' }));
    await screen.findByText(/群不存在或无权限/);
    expect(screen.queryByText('Alice')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '邀请入群' })).not.toBeInTheDocument();
  });
});
const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
  invalidateCache();
  setActiveWorkspaceId(7);
  useAuth.setState({ currentUser: null });
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'user' } as never });
  fetchMock.mockImplementation(async (url: string) => {
    if (url === '/api/chat/groups') return json([group]);
    if (url === '/api/agents') return json({ agents: [] });
    if (url === '/api/chat/pinned-agents') return json({ agents: [] });
    return json([]);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setActiveWorkspaceId(null); });

describe('群列表与私聊隔离', () => {
  it('显示服务端授权的群，即使当前用户不是群主', async () => {
    await useChat.getState().loadGroups();
    expect(useChat.getState().groups).toEqual([group]);
    expect(useChat.getState().conversations).toEqual([]);
  });

  it('选择群清空私聊选择，轮询不能访问私聊消息入口', async () => {
    await useChat.getState().loadGroups();
    useChat.setState({ currentConversationId: 1, currentAgentId: 2 });
    fetchMock.mockClear();
    useChat.getState().selectGroup(group.id);
    useChat.getState().pollMessages();
    expect(useChat.getState().currentGroupId).toBe(41);
    expect(useChat.getState().currentConversationId).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('丢弃切工作区后返回的旧群列表', async () => {
    let resolve!: (value: Response) => void;
    fetchMock.mockReturnValueOnce(new Promise<Response>(done => { resolve = done; }));
    const request = useChat.getState().loadGroups();
    setActiveWorkspaceId(8);
    resolve(json([group]));
    await request;
    expect(useChat.getState().groups).toEqual([]);
  });

  it('建群失败保留错误且不制造本地群', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: '工作区成员不存在' }, 404));
    expect(await useChat.getState().createGroup('测试')).toBeNull();
    expect(useChat.getState().groupsError).toContain('工作区成员不存在');
    expect(useChat.getState().groups).toEqual([]);
  });

  it('创建群后选中服务端群 ID，清除私聊并不带入旧工作区群', async () => {
    useChat.setState({ groups: [{ ...group, workspace_id: 6 }], groupsWorkspaceId: 6,
      currentConversationId: 1, currentAgentId: 2 });
    fetchMock.mockResolvedValueOnce(json({ ...group, id: 42, owner_id: 'alice', title: '新群' }, 201));
    await useChat.getState().createGroup(' 新群 ');
    expect(useChat.getState().groups.map(item => item.id)).toEqual([42]);
    expect(useChat.getState().currentGroupId).toBe(42);
    expect(useChat.getState().currentConversationId).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/groups', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ title: '新群' }), cache: 'no-store',
    }));
  });

  it('退出登录清除群内存且旧账号响应不能恢复群', async () => {
    await useChat.getState().loadGroups();
    useChat.getState().selectGroup(group.id);
    let resolve!: (value: Response) => void;
    fetchMock.mockReturnValueOnce(new Promise<Response>(done => { resolve = done; }));
    const request = useChat.getState().loadGroups();
    useAuth.setState({ currentUser: null });
    resolve(json([group]));
    await request;
    expect(useChat.getState().groups).toEqual([]);
    expect(useChat.getState().currentGroupId).toBeNull();
  });

  it('成员资格被撤销后列表刷新取消选中并显示原因', async () => {
    await useChat.getState().loadGroups();
    useChat.getState().selectGroup(group.id);
    fetchMock.mockResolvedValueOnce(json([]));
    await useChat.getState().loadGroups();
    expect(useChat.getState().currentGroupId).toBeNull();
    expect(useChat.getState().groupsError).toContain('不可访问');
  });

  it('会话中心提供建群入口和群/私聊分区', async () => {
    render(<ConversationCenter />);
    expect(await screen.findByRole('button', { name: '创建群' })).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: '协作测试群' })).toBeInTheDocument();
    expect(screen.getByText('单独对话')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '创建群' }));
    expect(screen.getByRole('textbox', { name: '群名称' })).toHaveFocus();
    await act(async () => {});
  });
});
