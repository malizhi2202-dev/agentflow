import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { useChat } from '../stores/chat';
import { useAuth } from '../stores/auth';

// Mock fetch
globalThis.fetch = vi.fn();
const mockFetch = globalThis.fetch as any;

describe('chat store', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuth.setState({ currentUser: null });
    useAuth.setState({ currentUser: { id: 'admin', name: 'admin', role: 'admin' } as any });
    useChat.setState({
      conversations: [],
      currentConversationId: null,
      currentAgentId: null,
      messages: [],
      loading: false,
      error: null,
    });
  });

  afterEach(() => {
    localStorage.clear();
  });

  // FS-01: loadConversations
  it('loadConversations populates list', async () => {
    mockFetch.mockResolvedValueOnce({
      json: async () => [
        { id: 1, agent_id: 15, owner_id: 'admin', channel_type: 'web', title: '测试会话', created_at: '2026-01-01', updated_at: '2026-01-01' },
      ],
    });
    useChat.getState().loadConversations();
    await vi.waitFor(() => {
      expect(useChat.getState().conversations.length).toBe(1);
    });
    expect(useChat.getState().conversations[0].title).toBe('测试会话');
  });

  // FS-02: selectConversation
  it('selectConversation sets current state', () => {
    mockFetch.mockResolvedValueOnce({ json: async () => [] });
    const conv = { id: 1, agent_id: 15, owner_id: 'admin', channel_type: 'web', title: '测试', created_at: '', updated_at: '' };
    useChat.getState().selectConversation(conv);
    expect(useChat.getState().currentConversationId).toBe(1);
    expect(useChat.getState().currentAgentId).toBe(15);
  });

  // FS-03: sendMessage optimistic UI
  it('sendMessage adds user message optimistically', async () => {
    useChat.setState({ currentAgentId: 15 });
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        ok: true,
        conversation_id: 1,
        user_message: { id: 1, role: 'user', content: 'hello', status: 'done', created_at: '' },
        agent_message: { id: 2, role: 'agent', content: 'hi there', status: 'done', created_at: '' },
      }),
    });
    await useChat.getState().sendMessage('hello');
    const msgs = useChat.getState().messages;
    expect(msgs.length).toBe(2);
    expect(msgs[0].role).toBe('user');
    expect(msgs[1].role).toBe('agent');
    expect(useChat.getState().loading).toBe(false);
    expect(JSON.parse(mockFetch.mock.calls[0][1].body)).toMatchObject({ async: true });
  });

  it('keeps the queued assistant placeholder while the background run is pending', async () => {
    useChat.setState({ currentAgentId: 15 });
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        ok: true, conversation_id: 1, queued: true,
        user_message: { id: 11, role: 'user', content: '排队消息', status: 'done', created_at: '' },
        agent_message: { id: 12, role: 'agent', content: '', status: 'pending', created_at: '' },
      }),
    });
    mockFetch.mockResolvedValueOnce({ json: async () => [] });
    await useChat.getState().sendMessage('排队消息');
    expect(useChat.getState().messages.map(message => message.status)).toEqual(['done', 'pending']);
    expect(useChat.getState().loading).toBe(false);
  });

  // FS-04: sendMessage error handling
  it('sendMessage sets error on failure', async () => {
    useChat.setState({ currentAgentId: 15 });
    mockFetch.mockRejectedValueOnce(new Error('Network error'));
    await useChat.getState().sendMessage('hello');
    expect(useChat.getState().error).toContain('网络错误');
    expect(useChat.getState().loading).toBe(false);
  });

  // FS-05: clearError
  it('clearError resets error', () => {
    useChat.setState({ error: 'some error' });
    useChat.getState().clearError();
    expect(useChat.getState().error).toBeNull();
  });

  // FS-06: createConversation
  it('createConversation adds to list', async () => {
    mockFetch.mockResolvedValueOnce({
      json: async () => ({ id: 99, agent_id: 15, owner_id: 'admin', channel_type: 'web', title: '新对话', created_at: '', updated_at: '' }),
    });
    mockFetch.mockResolvedValueOnce({ json: async () => [] });
    await useChat.getState().createConversation(15);
    expect(useChat.getState().conversations.length).toBe(1);
    expect(useChat.getState().currentConversationId).toBe(99);
  });

  // FS-07: pollMessages 不崩溃
  it('pollMessages does not throw when no conversation', () => {
    expect(() => useChat.getState().pollMessages()).not.toThrow();
  });

  it('refreshes a processing reply so its completed status replaces running', async () => {
    useChat.setState({ currentConversationId: 14, currentAgentId: 1,
      messages: [
        { id: 37, role: 'user', content: '创建一个team-memory项目', status: 'done', created_at: '' },
        { id: 38, role: 'agent', content: '', status: 'processing', created_at: '' },
      ] });
    mockFetch.mockResolvedValueOnce({ json: async () => [
      { id: 38, role: 'agent', content: '项目已创建', status: 'done', created_at: '' },
    ] });
    useChat.getState().pollMessages();
    expect(mockFetch).toHaveBeenCalledWith('/api/chat/14/messages?limit=100&since_id=37', { signal: expect.any(AbortSignal) });
    await vi.waitFor(() => expect(useChat.getState().messages[1].status).toBe('done'));
    expect(useChat.getState().messages[1].content).toBe('项目已创建');
    expect(useChat.getState().messages).toHaveLength(2);
  });

  it('clears old account messages and discards its delayed response', async () => {
    let finish!: (value: any) => void;
    mockFetch.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    const pending = useChat.getState().loadConversations();
    useChat.setState({ messages: [{ id: 1, role: 'user', content: '旧用户私密消息', status: 'done', created_at: '' }] });
    useAuth.setState({ currentUser: { id: 'bob', name: 'bob', role: 'member' } as any });
    expect(useChat.getState().messages).toEqual([]);
    expect(useChat.getState().conversations).toEqual([]);
    finish({ json: async () => [{ id: 9, owner_id: 'admin', agent_id: 1 }] });
    await pending;
    expect(useChat.getState().conversations).toEqual([]);
    expect(useChat.getState().userId).toBe('bob');
  });

  it('deletes only an owned conversation and clears its local history after 204', async () => {
    const conversation = { id: 22, agent_id: 15, owner_id: 'admin', channel_type: 'web', title: 'private' } as any;
    useChat.setState({ userId: 'admin', conversations: [conversation], currentConversationId: 22,
      currentAgentId: 15, messages: [{ id: 8, role: 'user', content: 'private', status: 'done', created_at: '' }] as any });
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));

    expect(await useChat.getState().deleteConversation(22)).toBe(true);

    expect(mockFetch).toHaveBeenCalledWith('/api/chat/conversations/22', { method: 'DELETE' });
    expect(useChat.getState()).toMatchObject({ conversations: [], currentConversationId: null,
      currentAgentId: null, messages: [], loading: false, error: null });
  });

  it('drops an in-flight delete response after the authenticated user changes', async () => {
    const conversation = { id: 23, agent_id: 15, owner_id: 'admin', channel_type: 'web', title: 'private' } as any;
    useChat.setState({ userId: 'admin', conversations: [conversation], currentConversationId: 23,
      currentAgentId: 15, messages: [{ id: 9, role: 'user', content: 'private', status: 'done', created_at: '' }] as any });
    let finish!: (value: Response) => void;
    mockFetch.mockReturnValueOnce(new Promise<Response>(resolve => { finish = resolve; }));

    const pending = useChat.getState().deleteConversation(23);
    useAuth.setState({ currentUser: { id: 'bob', name: 'bob', role: 'member' } as any });
    finish(new Response(null, { status: 204 }));

    expect(await pending).toBe(false);
    expect(useChat.getState()).toMatchObject({ userId: 'bob', conversations: [], currentConversationId: null,
      currentAgentId: null, messages: [] });
  });
});
