import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useAuth } from '../stores/auth';
import { useChat } from '../stores/chat';

beforeEach(() => {
  useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any });
  useChat.setState({ userId: 'alice', currentConversationId: 1, currentAgentId: 5, messages: [], loading: false, error: null });
});
afterEach(() => vi.unstubAllGlobals());

it('旧会话发送请求的网络错误不得覆盖新会话', async () => {
  let fail!: (error: Error) => void;
  vi.stubGlobal('fetch', vi.fn().mockReturnValueOnce(new Promise((_, reject) => { fail = reject; })));
  const pending = useChat.getState().sendMessage('旧会话消息');
  useChat.setState({ currentConversationId: 2, messages: [], loading: false, error: null });
  fail(new Error('旧请求断网'));
  await pending;
  expect(useChat.getState().currentConversationId).toBe(2);
  expect(useChat.getState().error).toBeNull();
  expect(useChat.getState().messages).toEqual([]);
});

it('会话列表排除其他用户的会话，即使接口意外返回', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify([
    { id: 1, owner_id: 'alice', title: '自己的会话' },
    { id: 2, owner_id: 'bob', title: '其他用户会话' },
  ]))));
  await useChat.getState().loadConversations();
  expect(useChat.getState().conversations.map(conversation => conversation.id)).toEqual([1]);
});

it('服务端拒绝已归档会话时撤销临时消息并保留历史', async () => {
  useChat.setState({ messages: [{ id: 7, role: 'agent', content: '旧历史', status: 'done', created_at: '' }] });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(
    JSON.stringify({ detail: '会话已归档，不能发新消息' }), { status: 409 },
  )));
  await useChat.getState().sendMessage('误发');
  expect(useChat.getState().messages.map(message => message.content)).toEqual(['旧历史']);
  expect(useChat.getState().error).toContain('会话已归档');
  expect(useChat.getState().loading).toBe(false);
});

it('网络错误后撤销未落库的临时消息', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('断网')));
  await useChat.getState().sendMessage('未保存');
  expect(useChat.getState().messages).toEqual([]);
  expect(useChat.getState().error).toContain('断网');
});

it('停止本人排队消息时从本地历史移除并返回可恢复的输入', async () => {
  useChat.setState({ conversations: [{ id: 1, owner_id: 'alice', agent_id: 5, title: '私密',
    channel_type: 'web', created_at: '', updated_at: '' }],
  messages: [
    { id: 7, role: 'user', content: '未处理输入', status: 'done', created_at: '' },
    { id: 8, role: 'agent', content: '', status: 'pending', created_at: '' },
  ] });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
    status: 'cancelled', restore_to_input: true, content: '未处理输入', removed_message_ids: [7, 8],
  }))));
  const result = await useChat.getState().stopRun(8);
  expect(result).toEqual({ restore_to_input: true, content: '未处理输入' });
  expect(useChat.getState().messages).toEqual([]);
});

it('switching A → B → A cancels previous reads and rejects late history', async () => {
  const replies: Array<(r: Response) => void> = [];
  const read = vi.fn((_url: string, _init: RequestInit) =>
    new Promise<Response>(resolve => replies.push(resolve)));
  vi.stubGlobal('fetch', read);
  const select = (id: number) => useChat.getState().selectConversation({
    id, agent_id: 5, owner_id: 'alice', title: String(id), channel_type: 'web', created_at: '', updated_at: '',
  });
  select(1);
  useChat.getState().pollMessages();
  expect(read).toHaveBeenCalledTimes(1);
  select(2);
  select(1);
  expect(read.mock.calls.map(call => call[1].signal?.aborted)).toEqual([true, true, false]);
  replies.forEach((resolve, index) => resolve(Response.json([{ id: index + 1, status: 'done' }])));
  await vi.waitFor(() => expect(useChat.getState().historyStatus).toBe('ready'));
  expect(useChat.getState().messages.map(m => m.id)).toEqual([3]);
});

it('overlapping polls share one list request and apply its response', async () => {
  let finish!: (r: Response) => void;
  const read = vi.fn(() => new Promise<Response>(resolve => { finish = resolve; }));
  vi.stubGlobal('fetch', read);
  const first = useChat.getState().loadConversations();
  const second = useChat.getState().loadConversations();
  expect(read).toHaveBeenCalledTimes(1);
  finish(Response.json([{ id: 12, owner_id: 'alice' }]));
  await Promise.all([first, second]);
  expect(useChat.getState().conversations.map(c => c.id)).toEqual([12]);
});

it('a stalled history read times out, then the next poll can recover', async () => {
  vi.useFakeTimers();
  try {
    const read = vi.fn().mockImplementationOnce((_url, { signal }) =>
      new Promise((_resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason))))
      .mockResolvedValueOnce(Response.json([{ id: 42, status: 'done' }]));
    vi.stubGlobal('fetch', read);
    useChat.getState().selectConversation({
      id: 42, owner_id: 'alice', agent_id: 5, channel_type: 'web', title: 'slow', created_at: '', updated_at: '',
    });
    await vi.advanceTimersByTimeAsync(12001);
    expect(useChat.getState().historyStatus).toBe('failed');
    useChat.getState().pollMessages();
    await vi.advanceTimersByTimeAsync(1);
    expect(useChat.getState().historyStatus).toBe('ready');
    expect(useChat.getState().messages[0].id).toBe(42);
  } finally {
    vi.useRealTimers();
  }
});
