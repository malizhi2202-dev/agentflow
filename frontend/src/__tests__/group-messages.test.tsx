import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ConversationCenter from '../pages/ConversationCenter';
import { useAuth } from '../stores/auth';
import { useGroupChat } from '../stores/groupChat';
import { useChat } from '../stores/chat';
import GroupComposer from '../components/chat/GroupComposer';
import { subscribeGroupEvents } from '../utils/groupChatEvents';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { invalidateCache } from '../utils/requestDedup';

const group = { id: 41, kind: 'group' as const, workspace_id: 7, owner_id: 'alice', agent_id: null,
  channel_type: 'web', title: '产品群', created_at: '', updated_at: '' };
const members = [
  { id: 1, user_id: 'alice', agent_id: null, member_kind: 'user', role: 'owner' },
  { id: 2, user_id: 'bob', agent_id: null, member_kind: 'user', role: 'member' },
  { id: 3, user_id: null, agent_id: 9, member_kind: 'agent', role: 'member' },
];
const message = { id: 100, conversation_id: 41, sender_user_id: 'bob', agent_id: null,
  role: 'user' as const, content: '请整理这份需求', status: 'done', mentions: [], created_at: '2026-11-30T10:00:00',
  reply_to_message_id: null, client_message_id: 'bob-1', mention_all: false };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status,
  headers: { 'Content-Type': 'application/json' } });
const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock); fetchMock.mockReset(); invalidateCache(); setActiveWorkspaceId(7);
  useAuth.setState({ currentUser: null });
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'user' } as never });
  fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
    if (url === '/api/chat/groups') return json([group]);
    if (url === '/api/agents') return json({ agents: [{ id: 9, name: '研究 Agent', owner_id: 'alice', status: 'running' }] });
    if (url === '/api/chat/pinned-agents') return json({ agents: [] });
    if (url === '/api/workspaces/7/members') return json({ members: [{ user_id: 'alice', name: 'Alice' }, { user_id: 'bob', name: 'Bob' }] });
    if (url.endsWith('/members')) return json(members);
    if (url.endsWith('/agent-grants')) return json([{ agent_id: 9, status: 'authorized' }]);
    if (url.includes('/groups/41/messages') && init.method === 'POST') {
      const payload = JSON.parse(String(init.body));
      return json({ message: { ...message, ...payload, id: 101, sender_user_id: 'alice' }, event_watermark: 6 }, 201);
    }
    if (url.includes('/groups/41/messages')) return json({ messages: url.includes('after_id') ? [] : [message],
      has_more: false, next_before_id: 100, next_after_id: 100, event_watermark: 5 });
    if (url.endsWith('/unread') || url.endsWith('/read')) return json({ unread_count: 1, last_read_message_id: 0, event_watermark: 5 });
    return json([]);
  });
});
afterEach(() => { cleanup(); useGroupChat.getState().close(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); setActiveWorkspaceId(null); });

describe('群消息入口', () => {
  const open = async () => {
    render(<ConversationCenter />);
    fireEvent.click(await screen.findByRole('button', { name: '产品群' }));
  };
  it('选择群显示真实作者和消息正文，并提供群消息输入', async () => {
    await open();
    expect(await screen.findByText('请整理这份需求')).toBeInTheDocument();
    expect(screen.getAllByText('Bob').length).toBeGreaterThan(0);
    expect(screen.getByRole('textbox', { name: '输入群消息' })).toBeInTheDocument();
  });
  it('发送消息只走群入口，不自报作者，并携带幂等键', async () => {
    await open();
    fireEvent.change(await screen.findByRole('textbox', { name: '输入群消息' }), { target: { value: '开始整理' } });
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => url === '/api/chat/groups/41/messages' && init.method === 'POST')).toBe(true));
    const [, init] = fetchMock.mock.calls.find(([url, init]) => url === '/api/chat/groups/41/messages' && init.method === 'POST')!;
    expect(JSON.parse(init.body)).toMatchObject({ content: '开始整理', client_message_id: expect.any(String) });
    expect(JSON.parse(init.body)).not.toHaveProperty('sender_user_id');
    expect(fetchMock.mock.calls.some(([url]) => /\/api\/agents\/\d+\/chat|\/api\/chat\/41\/messages/.test(url))).toBe(false);
  });
  it('后台不标已读；阅读较早位置时新消息不抢滚动，回最新后再标已读', async () => {
    // Hidden tabs suspend list polling. Start with the group already loaded.
    await useChat.getState().loadGroups();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    await open(); await screen.findByText('请整理这份需求');
    expect(fetchMock.mock.calls.some(([url, init]) => url.endsWith('/read') && init?.method === 'PUT')).toBe(false);
    const log = screen.getByRole('log', { name: '群消息记录' });
    Object.defineProperties(log, { scrollHeight: { configurable: true, value: 1000 },
      clientHeight: { configurable: true, value: 200 }, scrollTop: { configurable: true, writable: true, value: 0 } });
    fireEvent.scroll(log);
    await act(async () => {
      visibility.mockReturnValue('visible'); document.dispatchEvent(new Event('visibilitychange'));
      useGroupChat.setState({ messages: [message, { ...message, id: 101, content: '后续消息' }], syncCursor: 101 });
    });
    expect(log.scrollTop).toBe(0);
    expect(fetchMock.mock.calls.some(([url, init]) => url.endsWith('/read') && init?.method === 'PUT')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: /回到最新消息/ }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => url.endsWith('/read')
      && JSON.parse(init.body).last_read_message_id === 101)).toBe(true));
    visibility.mockRestore();
  });

  it('切到工作保留未发送草稿和结构化提及，工作页期间不清聊天未读', async () => {
    const previous = fetchMock.getMockImplementation();
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/chat/groups/41/requests') return json({ items: [] });
      return previous!(url, init);
    });
    await open(); await screen.findByText('请整理这份需求');
    fireEvent.change(screen.getByRole('textbox', { name: '输入群消息' }), { target: { value: '帮我整理' } });
    fireEvent.click(screen.getByRole('button', { name: '提及成员' }));
    fireEvent.click(screen.getByRole('option', { name: /Bob/ }));
    fireEvent.click(screen.getByRole('button', { name: '工作' }));
    expect(await screen.findByRole('region', { name: '群工作' })).toBeInTheDocument();
    fetchMock.mockClear();
    await act(async () => {
      useGroupChat.setState({ messages: [message, { ...message, id: 101, content: '新消息' }], syncCursor: 101 });
    });
    expect(fetchMock.mock.calls.some(([url, init]) => url.endsWith('/read') && init?.method === 'PUT')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: '群聊' }));
    expect(screen.getByRole('textbox', { name: '输入群消息' })).toHaveValue('帮我整理');
    expect(screen.getByRole('button', { name: '移除提及 Bob' })).toBeInTheDocument();
  });

  it('切到资料保留草稿与提及，资料页不清未读', async () => {
    const previous = fetchMock.getMockImplementation();
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.startsWith('/api/chat/groups/41/decisions')) return json({ items: [] });
      return previous!(url, init);
    });
    await open(); await screen.findByText('请整理这份需求');
    fireEvent.change(screen.getByRole('textbox', { name: '输入群消息' }), { target: { value: '帮我整理' } });
    fireEvent.click(screen.getByRole('button', { name: '提及成员' }));
    fireEvent.click(screen.getByRole('option', { name: /Bob/ }));
    fireEvent.click(screen.getByRole('button', { name: '资料' }));
    expect(await screen.findByRole('region', { name: '群资料与决定' })).toBeInTheDocument();
    fetchMock.mockClear();
    await act(async () => {
      useGroupChat.setState({ messages: [message, { ...message, id: 101, content: '新消息' }], syncCursor: 101 });
    });
    expect(fetchMock.mock.calls.some(([url, init]) => url.endsWith('/read') && init?.method === 'PUT')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: '群聊' }));
    expect(screen.getByRole('textbox', { name: '输入群消息' })).toHaveValue('帮我整理');
    expect(screen.getByRole('button', { name: '移除提及 Bob' })).toBeInTheDocument();
  });
});

describe('结构化提及与中文输入', () => {
  const options = [{ id: 2, name: 'Bob', kind: 'user' as const, available: true },
    { id: 3, name: '研究 Agent', kind: 'agent' as const, available: false }];
  const renderComposer = (send = vi.fn().mockResolvedValue(true)) => {
    render(<GroupComposer options={options} reply={message} onCancelReply={vi.fn()} onSend={send}
      onDiscard={vi.fn()} uncertain={false}
      disabled={false} sending={false} failed={false} />);
    return send;
  };
  it('输入 @全成员 后回车只选择，再发送结构化全员提及', async () => {
    const send = renderComposer();
    const input = screen.getByRole('textbox', { name: '输入群消息' });
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: '@全成员' } });
    expect(await screen.findByRole('option', { name: /所有人/ })).toBeInTheDocument();
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(send).not.toHaveBeenCalled();
    expect(input).toHaveValue('');
    fireEvent.change(input, { target: { value: '明天见' } });
    fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() => expect(send).toHaveBeenCalledWith({ content: '明天见', mentions: [],
      mention_all: true, reply_to_message_id: 100 }));
  });
  it('搜索候选并按 Enter 选择，发送成员ID和引用ID而非猜作者', async () => {
    const send = renderComposer();
    fireEvent.click(screen.getByRole('button', { name: '提及成员' }));
    const search = screen.getByRole('combobox', { name: '搜索提及成员' });
    fireEvent.change(search, { target: { value: 'Bob' } });
    fireEvent.keyDown(search, { key: 'Enter' });
    expect(screen.getByRole('textbox', { name: '输入群消息' })).toHaveFocus();
    fireEvent.change(screen.getByRole('textbox', { name: '输入群消息' }), { target: { value: '请确认' } });
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await waitFor(() => expect(send).toHaveBeenCalledWith({ content: '请确认', mentions: [2],
      mention_all: false, reply_to_message_id: 100 }));
  });
  it('未授权Agent不可选；所有人与单独提及互斥；Escape返回输入', () => {
    renderComposer();
    fireEvent.click(screen.getByRole('button', { name: '提及成员' }));
    const agent = screen.getByRole('option', { name: /研究 Agent/ });
    expect(agent).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(agent);
    expect(screen.queryByRole('button', { name: /移除提及/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('option', { name: /Bob/ }));
    fireEvent.click(screen.getByRole('button', { name: '提及成员' }));
    fireEvent.click(screen.getByRole('option', { name: /所有人/ }));
    expect(screen.queryByRole('button', { name: '移除提及 Bob' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /@所有人/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '提及成员' }));
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Escape' });
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: '输入群消息' })).toHaveFocus();
  });
  it('输入法选字及Shift+Enter不会发送，组合结束后的Enter才发送', async () => {
    const send = renderComposer();
    const input = screen.getByRole('textbox', { name: '输入群消息' });
    fireEvent.change(input, { target: { value: '你好' } });
    fireEvent.compositionStart(input); fireEvent.keyDown(input, { key: 'Enter' });
    fireEvent.compositionEnd(input); fireEvent.keyDown(input, { key: 'Enter', shiftKey: true });
    expect(send).not.toHaveBeenCalled();
    fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() => expect(send).toHaveBeenCalledOnce());
  });
});

describe('群消息持久化与游标', () => {
  it('网络失败重试保持同一个client key和内容，事件补查后也不重复', async () => {
    const original = fetchMock.getMockImplementation()!;
    let posted = 0;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST' && posted++ === 0) throw new Error('网络中断');
      return original(url, init);
    });
    await useGroupChat.getState().open(group);
    const draft = { content: '开始整理', mentions: [2], mention_all: false, reply_to_message_id: 100 };
    expect(await useGroupChat.getState().send(draft)).toBe(false);
    expect(useGroupChat.getState().failedDraft).toMatchObject(draft);
    expect(await useGroupChat.getState().send()).toBe(true);
    const bodies = fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST').map(([, init]) => init.body);
    expect(bodies).toHaveLength(2); expect(bodies[0]).toEqual(bodies[1]);
    expect(useGroupChat.getState().messages.map(item => item.id)).toEqual([100, 101]);
    expect(useGroupChat.getState().failedDraft).toBeNull();
  });
  it('网络未确认可放弃冻结草稿，放弃不发请求且重新编辑采用新key', async () => {
    const original = fetchMock.getMockImplementation()!;
    let posted = 0;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST' && posted++ === 0) throw new Error('网络中断');
      return original(url, init);
    });
    render(<ConversationCenter />);
    fireEvent.click(await screen.findByRole('button', { name: '产品群' }));
    let input = await screen.findByRole('textbox', { name: '输入群消息' });
    fireEvent.change(input, { target: { value: '原草稿' } });
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await screen.findByText(/可能与先前已送达的消息重复/);
    input = screen.getByRole('textbox', { name: '输入群消息' });
    expect(input).toBeDisabled();
    const originalKey = useGroupChat.getState().failedDraft!.client_message_id;
    fireEvent.click(screen.getByRole('button', { name: '放弃本次草稿' }));
    expect(posted).toBe(1); expect(input).toBeEnabled(); expect(input).toHaveValue('原草稿');
    fireEvent.change(input, { target: { value: '修订草稿' } });
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await waitFor(() => expect(posted).toBe(2));
    const body = JSON.parse(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')[1][1].body);
    expect(body.content).toBe('修订草稿'); expect(body.client_message_id).not.toBe(originalKey);
  });
  it('明确4xx拒绝后能放弃并编辑，不显示网络结果不明提示', async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST') return json({ detail: '消息校验失败' }, 400);
      return original(url, init);
    });
    render(<ConversationCenter />);
    fireEvent.click(await screen.findByRole('button', { name: '产品群' }));
    const input = await screen.findByRole('textbox', { name: '输入群消息' });
    fireEvent.change(input, { target: { value: '需要修改' } });
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await screen.findByText(/发送被拒绝/);
    expect(screen.queryByText(/可能与先前已送达的消息重复/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '放弃本次草稿' }));
    expect(screen.getByRole('textbox', { name: '输入群消息' })).toBeEnabled(); expect(useGroupChat.getState().failedDraft).toBeNull();
  });
  it('超时待确认经过成员页往返仍沿用原key重试', async () => {
    const original = fetchMock.getMockImplementation()!;
    let posted = 0;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST' && posted++ === 0) throw new Error('超时');
      return original(url, init);
    });
    render(<ConversationCenter />);
    fireEvent.click(await screen.findByRole('button', { name: '产品群' }));
    fireEvent.change(await screen.findByRole('textbox', { name: '输入群消息' }), { target: { value: '保留原key' } });
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await screen.findByRole('button', { name: '重试发送' });
    const key = useGroupChat.getState().failedDraft!.client_message_id;
    fireEvent.click(screen.getByRole('button', { name: '成员' }));
    fireEvent.click(await screen.findByRole('button', { name: '返回群聊' }));
    expect(await screen.findByRole('textbox', { name: '输入群消息' })).toHaveValue('保留原key');
    expect(useGroupChat.getState().failedDraft!.client_message_id).toBe(key);
    fireEvent.click(screen.getByRole('button', { name: '重试发送' }));
    await waitFor(() => expect(useGroupChat.getState().failedDraft).toBeNull());
    const bodies = fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST').map(([, init]) => JSON.parse(init.body));
    expect(bodies).toHaveLength(2); expect(bodies[0]).toEqual(bodies[1]);
  });
  it('切群和清空内存模拟刷新后，从会话存储恢复原草稿与key', async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST') throw new Error('超时');
      if (url.includes('/groups/42/messages')) return json({ messages: [], has_more: false,
        next_before_id: null, next_after_id: null, event_watermark: 0 });
      return original(url, init);
    });
    await useGroupChat.getState().open(group);
    await useGroupChat.getState().send({ content: '保留原文', mentions: [2], mention_all: false, reply_to_message_id: 100 });
    const pending = useGroupChat.getState().failedDraft;
    useGroupChat.getState().close();
    expect(useGroupChat.getState().failedDraft).toBeNull();
    setActiveWorkspaceId(8);
    await useGroupChat.getState().open({ ...group, id: 42, workspace_id: 8 });
    expect(useGroupChat.getState().failedDraft).toBeNull();
    useGroupChat.getState().close(); setActiveWorkspaceId(7);
    await useGroupChat.getState().open(group);
    expect(useGroupChat.getState().failedDraft).toEqual(pending);
    expect(sessionStorage.getItem('agentflow:group-outgoing:v1:alice:7:41')).toContain(pending!.client_message_id);
  });
  it('超时但服务端已提交，重新进入时对账清草稿且不再次POST', async () => {
    const original = fetchMock.getMockImplementation()!;
    let committed: typeof message | null = null;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST') {
        committed = { ...message, ...JSON.parse(String(init.body)), id: 101, sender_user_id: 'alice' };
        throw new Error('响应中断');
      }
      if (url.includes('/groups/41/messages') && committed) return json({ messages: [message, committed],
        has_more: false, next_before_id: 100, next_after_id: 101, event_watermark: 6 });
      return original(url, init);
    });
    await useGroupChat.getState().open(group);
    await useGroupChat.getState().send({ content: '已提交', mentions: [], mention_all: false, reply_to_message_id: null });
    useGroupChat.getState().close(); await useGroupChat.getState().open(group);
    expect(useGroupChat.getState().failedDraft).toBeNull();
    expect(useGroupChat.getState().messages).toHaveLength(2);
    expect(sessionStorage.getItem('agentflow:group-outgoing:v1:alice:7:41')).toBeNull();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1);
  });
  it('切账号与登出清除旧账号会话草稿', async () => {
    sessionStorage.setItem('agentflow:group-outgoing:v1:alice:7:41', 'private');
    useAuth.setState({ currentUser: { id: 'bob', name: 'Bob', role: 'user' } as never });
    expect(sessionStorage.getItem('agentflow:group-outgoing:v1:alice:7:41')).toBeNull();
    sessionStorage.setItem('agentflow:group-outgoing:v1:bob:7:41', 'private');
    useAuth.setState({ currentUser: null });
    expect(sessionStorage.getItem('agentflow:group-outgoing:v1:bob:7:41')).toBeNull();
  });
  it('对账不能用其他作者相同client key清除当前用户草稿', async () => {
    const pending = { content: 'Alice待确认', mentions: [], mention_all: false, reply_to_message_id: null, client_message_id: 'bob-1' };
    sessionStorage.setItem('agentflow:group-outgoing:v1:alice:7:41', JSON.stringify(pending));
    await useGroupChat.getState().open(group);
    expect(useGroupChat.getState().failedDraft).toEqual(pending);
  });
  it('会话存储无法保存时不发送POST，避免留下不可恢复的提交', async () => {
    await useGroupChat.getState().open(group);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('quota'); });
    expect(await useGroupChat.getState().send({ content: '安全失败', mentions: [], mention_all: false, reply_to_message_id: null })).toBe(false);
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
    expect(useGroupChat.getState().error).toContain('尚未发送');
  });
  it('损坏草稿不能静默生成新key，显式放弃后才解除发送阻止', async () => {
    sessionStorage.setItem('agentflow:group-outgoing:v1:alice:7:41', 'broken');
    await useGroupChat.getState().open(group);
    expect(useGroupChat.getState().storageBlocked).toBe(true);
    expect(await useGroupChat.getState().send({ content: '新内容', mentions: [], mention_all: false, reply_to_message_id: null })).toBe(false);
    useGroupChat.getState().discardDraft();
    expect(useGroupChat.getState().storageBlocked).toBe(false);
    expect(sessionStorage.getItem('agentflow:group-outgoing:v1:alice:7:41')).toBeNull();
  });
  it('发送回执不能跳过同时到达的他人消息，也不能提前标为已读', async () => {
    await useGroupChat.getState().open(group);
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/messages') && init.method === 'POST') return json({ message: { ...message, id: 103, sender_user_id: 'alice' }, event_watermark: 8 });
      if (url.includes('after_id=100')) return json({ messages: [{ ...message, id: 101 }, { ...message, id: 102 }],
        has_more: true, next_after_id: 102, event_watermark: 8 });
      if (url.includes('after_id=102')) return json({ messages: [{ ...message, id: 103, sender_user_id: 'alice' }],
        has_more: false, next_after_id: 103, event_watermark: 8 });
      return original(url, init);
    });
    await useGroupChat.getState().send({ content: '我发送', mentions: [], mention_all: false, reply_to_message_id: null });
    await useGroupChat.getState().markRead(103);
    const read = fetchMock.mock.calls.find(([url, init]) => url.endsWith('/read') && init?.method === 'PUT');
    expect(JSON.parse(read![1].body)).toEqual({ last_read_message_id: 100 });
    await useGroupChat.getState().sync();
    expect(useGroupChat.getState().messages.map(item => item.id)).toEqual([100, 101, 102, 103]);
    expect(useGroupChat.getState().syncCursor).toBe(103);
  });
  it('逐人已读不能被旧水位响应倒退，且不会调用私聊已读API', async () => {
    await useGroupChat.getState().open(group);
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.endsWith('/read')) return json({ unread_count: 0, last_read_message_id: 100, event_watermark: 6 });
      return original(url, init);
    });
    await useGroupChat.getState().markRead(100);
    await useGroupChat.getState().sync();
    expect(useGroupChat.getState().unread.last_read_message_id).toBe(100);
    expect(useChat.getState().groupUnread[41].unread_count).toBe(0);
    expect(fetchMock.mock.calls.some(([url]) => url.includes('/conversations/41/read'))).toBe(false);
  });
  it('切群丢弃旧异步响应，退出账号清除消息', async () => {
    const original = fetchMock.getMockImplementation()!;
    let resolve!: (value: Response) => void;
    fetchMock.mockImplementation((url: string, init: RequestInit = {}) => url.includes('/groups/41/messages')
      ? new Promise<Response>(done => { resolve = done; }) : original(url, init));
    const opening = useGroupChat.getState().open(group);
    useGroupChat.getState().close();
    resolve(json({ messages: [message], has_more: false, event_watermark: 5 }));
    await opening;
    expect(useGroupChat.getState().messages).toEqual([]);
    useAuth.setState({ currentUser: null });
    expect(useGroupChat.getState().groupId).toBeNull();
  });
  it('撤权时清除消息和提及候选并禁用发送', async () => {
    await useGroupChat.getState().open(group);
    fetchMock.mockImplementation(async () => json({ detail: '群不可访问' }, 404));
    expect(await useGroupChat.getState().sync()).toBe(false);
    expect(useGroupChat.getState()).toMatchObject({ ready: false, messages: [], members: [], error: '群不可访问' });
  });
  it('历史分页合并去重，并保留新消息补查游标', async () => {
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url.includes('before_id=100')) return json({ messages: [{ ...message, id: 99 }], has_more: false,
        next_before_id: 99, next_after_id: 99, event_watermark: 5 });
      return original(url, init);
    });
    await useGroupChat.getState().open(group); useGroupChat.setState({ hasOlder: true });
    await useGroupChat.getState().loadOlder();
    expect(useGroupChat.getState().messages.map(item => item.id)).toEqual([99, 100]);
    expect(useGroupChat.getState().syncCursor).toBe(100);
    expect(useGroupChat.getState().hasOlder).toBe(false);
  });
});

describe('群事件重连', () => {
  class Source extends EventTarget {
    static all: Source[] = [];
    onerror: (() => void) | null = null;
    onopen: (() => void) | null = null;
    close = vi.fn();
    constructor(public url: string) { super(); Source.all.push(this); }
    emit(id: string, groupId = 41) { this.dispatchEvent(new MessageEvent('message.created', {
      lastEventId: id, data: JSON.stringify({ conversation_id: groupId }),
    })); }
  }
  it('携带水位/工作区重连，重复与跨群事件不触发，关闭释放连接', async () => {
    vi.useFakeTimers(); Source.all = []; vi.stubGlobal('EventSource', Source);
    const event = vi.fn(), reconnect = vi.fn().mockResolvedValue(true), state = vi.fn();
    const close = subscribeGroupEvents({ conversationId: 41, workspaceId: 7, sinceId: 5,
      onEvent: event, onReconnect: reconnect, onState: state });
    expect(Source.all[0].url).toContain('workspace_id=7&since_id=5');
    Source.all[0].emit('6'); Source.all[0].emit('6'); Source.all[0].emit('7', 99);
    expect(event).toHaveBeenCalledOnce();
    Source.all[0].onerror?.(); await vi.advanceTimersByTimeAsync(1000);
    expect(reconnect).toHaveBeenCalledOnce();
    expect(Source.all[1].url).toContain('since_id=6');
    close(); expect(Source.all[1].close).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(20000); expect(Source.all).toHaveLength(2);
  });
  it('瞬时回源失败后继续有界重连，旧连接事件不能污染新连接', async () => {
    vi.useFakeTimers(); Source.all = []; vi.stubGlobal('EventSource', Source);
    const reconnect = vi.fn().mockResolvedValueOnce(false).mockResolvedValue(true), event = vi.fn();
    const close = subscribeGroupEvents({ conversationId: 41, workspaceId: 7, sinceId: 5,
      onEvent: event, onReconnect: reconnect, onState: vi.fn() });
    Source.all[0].onerror?.(); await vi.advanceTimersByTimeAsync(1000);
    expect(Source.all).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(2000); expect(Source.all).toHaveLength(2);
    Source.all[0].emit('99'); expect(event).not.toHaveBeenCalled();
    Source.all[1].emit('6'); expect(event).toHaveBeenCalledOnce();
    close();
  });
});
