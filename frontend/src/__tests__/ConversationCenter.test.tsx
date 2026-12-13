import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, fireEvent } from '@testing-library/react';
import ConversationCenter from '../pages/ConversationCenter';
import { useChat } from '../stores/chat';
import { useAuth } from '../stores/auth';
import { flushImmediateEffects } from './flush-immediate-effects';
import { invalidateCache } from '../utils/requestDedup';
import { setActiveWorkspaceId } from '../lib/workspaceContext';

// Mock fetch
globalThis.fetch = vi.fn();
const mockFetch = globalThis.fetch as any;
const jsonResponse = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json' },
});

// Mock ChatWindow to simplify testing
vi.mock('../components/ChatWindow', () => ({
  default: ({ agentName, error, onSend }: any) => (
    <div data-testid="chat-window">
      <span>{agentName}</span>
      {error && <span data-testid="chat-error">{error}</span>}
      <button onClick={() => onSend('test-msg')}>Send</button>
    </div>
  ),
}));

describe('ConversationCenter', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    invalidateCache();
    setActiveWorkspaceId(null);
    // Reset store
    useChat.setState({
      conversations: [],
      currentConversationId: null,
      currentAgentId: null,
      messages: [],
      loading: false,
      error: null,
    });
    // Default mock responses
    mockFetch.mockImplementation((url: string) => {
      if (url==='/api/chat/contacts') return Promise.resolve(jsonResponse({items:[
        {key:'user:u',kind:'user',ref:'u',name:'王明',category:'工作区成员',alias:'小明',favorite:false,remark:''}
      ]}));
      if (url.startsWith('/api/chat/peer-')) return Promise.resolve(jsonResponse({items:[]}));
      if (url.includes('/api/agents')) {
        return Promise.resolve({
          json: async () => ({ agents: [{ id: 1, name: '测试Agent' }, { id: 2, name: '审查助手' }] }),
        });
      }
      if (url.includes('/api/chat/conversations')) {
        return Promise.resolve({ json: async () => [] });
      }
      if (url === '/api/chat/pinned-agents') return Promise.resolve(jsonResponse({ agents: [] }));
      return Promise.resolve({ json: async () => [] });
    });
  });

  it('通讯录搜索别名并打开独立成员私聊',async()=>{
    render(<ConversationCenter/>);
    await flushImmediateEffects();
    fireEvent.click(screen.getByText('通讯录'));
    fireEvent.change(screen.getByPlaceholderText('搜索联系人、备注或别名'),{target:{value:'小明'}});
    fireEvent.click(await screen.findByLabelText('打开王明'));
    expect(await screen.findByLabelText('输入私信')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('返回通讯录'));
    expect(screen.queryByLabelText('输入私信')).toBeNull();
  });

  it.each(['协作群', '通讯录'])('从%s返回单聊可直接选择 Agent，旧会话不再占用面板', async (source) => {
    const previous = useAuth.getState().currentUser;
    const previousChat = useChat.getState();
    useAuth.setState({currentUser: {id:'alice', name:'Alice', role:'member'} as any});
    useChat.setState({userId:'alice', currentGroupId:null});
    const fallback = mockFetch.getMockImplementation();
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/api/agents') return Promise.resolve(jsonResponse({agents:[
        {id:2, name:'审查助手', runtime:'custom', status:'running'},
      ]}));
      if (url === '/api/chat/groups') return Promise.resolve(jsonResponse([
        {id:42, kind:'group', workspace_id:1, title:'项目群'},
      ]));
      if (url === '/api/chat/conversations' && init?.method === 'POST') {
        return Promise.resolve(jsonResponse({id:77, agent_id:2, owner_id:'alice', channel_type:'web'}));
      }
      return fallback(url, init);
    });
    const view = render(<ConversationCenter/>);
    try {
      await flushImmediateEffects();
      fireEvent.click(screen.getByRole('button',{name:source}));
      if (source === '协作群') {
        fireEvent.click(await screen.findByRole('button',{name:'项目群'}));
        expect(screen.getByLabelText('群聊')).toBeInTheDocument();
      } else {
        fireEvent.click(await screen.findByLabelText('打开王明'));
        expect(await screen.findByLabelText('输入私信')).toBeInTheDocument();
      }
      fireEvent.click(screen.getByRole('button',{name:'单聊'}));
      expect(screen.queryByLabelText('群聊')).toBeNull();
      expect(screen.queryByLabelText('输入私信')).toBeNull();
      expect(screen.getByLabelText('搜索 Agent')).toBeInTheDocument();
      fireEvent.click(await screen.findByRole('button',{name:'审查助手'}));
      expect(await screen.findByTestId('chat-window')).toBeInTheDocument();
      expect(useChat.getState().currentConversationId).toBe(77);
      expect(useChat.getState().currentAgentId).toBe(2);
    } finally {
      view.unmount();
      useAuth.setState({currentUser:previous});
      useChat.setState(previousChat);
    }
  });

  // FT-12: 渲染标题
  it('renders labelled conversation sidebar', async () => {
    render(<ConversationCenter />);
    await flushImmediateEffects();
    expect(screen.getByRole('complementary', { name: '会话列表' })).toBeInTheDocument();
  });

  // FT-13: 新对话按钮（有多个"新对话"按钮，用 getAllByText）
  it('has new conversation button', async () => {
    render(<ConversationCenter />);
    await flushImmediateEffects();
    const buttons = screen.getAllByText('新对话');
    expect(buttons.length).toBeGreaterThanOrEqual(1);
  });

  // FT-14: 空状态引导
  it('shows empty state guidance when no agent selected', async () => {
    render(<ConversationCenter />);
    await flushImmediateEffects();
    expect(screen.getByText('选择一个 Agent 开始对话')).toBeInTheDocument();
    expect(screen.getByText(/也可以打开最近的对话或协作群/)).toBeInTheDocument();
  });

  // FT-15: 点击新对话 → 展开 Agent 选择器
  it('opens agent picker when clicking new conversation', async () => {
    render(<ConversationCenter />);
    await flushImmediateEffects();
    const newBtn = screen.getAllByText('新对话')[0];
    fireEvent.click(newBtn);
    // Agent picker should be visible
    expect(screen.getByPlaceholderText('搜索 Agent...')).toBeInTheDocument();
  });

  it('shows pinned Agents first and lets the user unpin one', async () => {
    const calls: Array<{ url: string; method: string }> = [];
    mockFetch.mockImplementation((input: string, init: RequestInit = {}) => {
      const url = String(input);
      const method = init.method || 'GET';
      calls.push({ url, method });
      if (url === '/api/agents') return Promise.resolve(jsonResponse({ agents: [
        { id: 1, name: '测试Agent', runtime: 'custom', status: 'running' },
        { id: 2, name: '审查助手', runtime: 'custom', status: 'running' },
      ] }));
      if (url === '/api/chat/pinned-agents' && method === 'GET') return Promise.resolve(
        jsonResponse({ agents: [{ id: 2, name: '审查助手' }] }));
      if (url === '/api/chat/pinned-agents/2' && method === 'DELETE') return Promise.resolve({ ok: true, status: 204 });
      if (url.includes('/api/chat/conversations')) return Promise.resolve({ json: async () => [] });
      return Promise.resolve({ json: async () => [] });
    });
    render(<ConversationCenter />);
    await flushImmediateEffects();
    fireEvent.click(screen.getAllByText('新对话')[0]);
    await vi.waitFor(() => expect(screen.getByRole('group', { name: '固定 Agent' })).toHaveTextContent('审查助手'));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: '取消固定 Agent 审查助手' }));
      await Promise.resolve();
      await Promise.resolve();
    });
    await vi.waitFor(() => expect(calls).toContainEqual({ url: '/api/chat/pinned-agents/2', method: 'DELETE' }));
    await vi.waitFor(() => expect(screen.queryByRole('group', { name: '固定 Agent' })).not.toBeInTheDocument());
  });

  it('pins an Agent from the conversation-center picker', async () => {
    const calls: Array<{ url: string; method: string }> = [];
    mockFetch.mockImplementation((input: string, init: RequestInit = {}) => {
      const url = String(input);
      const method = init.method || 'GET';
      calls.push({ url, method });
      if (url === '/api/agents') return Promise.resolve(jsonResponse({ agents: [
        { id: 1, name: '测试Agent', runtime: 'custom', status: 'running' },
      ] }));
      if (url === '/api/chat/pinned-agents' && method === 'GET') return Promise.resolve(jsonResponse({ agents: [] }));
      if (url === '/api/chat/pinned-agents/1' && method === 'PUT') return Promise.resolve({ ok: true, status: 201 });
      if (url.includes('/api/chat/conversations')) return Promise.resolve({ json: async () => [] });
      return Promise.resolve({ json: async () => [] });
    });
    render(<ConversationCenter />);
    await flushImmediateEffects();
    fireEvent.click(screen.getAllByText('新对话')[0]);
    await vi.waitFor(() => expect(screen.getByRole('button', { name: '固定 Agent 测试Agent' })).toBeInTheDocument());
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: '固定 Agent 测试Agent' }));
      await Promise.resolve();
      await Promise.resolve();
    });
    await vi.waitFor(() => expect(calls).toContainEqual({ url: '/api/chat/pinned-agents/1', method: 'PUT' }));
    await vi.waitFor(() => expect(screen.getByRole('button', { name: '取消固定 Agent 测试Agent' })).toBeInTheDocument());
  });

  it('renders fixed Agents in the persisted pin order', async () => {
    mockFetch.mockImplementation((input: string) => {
      const url = String(input);
      if (url === '/api/agents') return Promise.resolve(jsonResponse({ agents: [
        { id: 1, name: 'Alpha Agent', runtime: 'custom', status: 'running' },
        { id: 2, name: 'Zulu Agent', runtime: 'custom', status: 'running' },
      ] }));
      if (url === '/api/chat/pinned-agents') return Promise.resolve(jsonResponse({ agents: [
        { id: 2, name: 'Zulu Agent' }, { id: 1, name: 'Alpha Agent' },
      ] }));
      if (url.includes('/api/chat/conversations')) return Promise.resolve(jsonResponse([]));
      return Promise.resolve(jsonResponse([]));
    });

    render(<ConversationCenter />);
    await flushImmediateEffects();
    fireEvent.click(screen.getAllByText('新对话')[0]);
    const group = await screen.findByRole('group', { name: '固定 Agent' });
    expect(group.textContent!.indexOf('Zulu Agent')).toBeLessThan(group.textContent!.indexOf('Alpha Agent'));
  });

  it('reloads fixed Agents when the active workspace changes', async () => {
    let pinReads = 0;
    mockFetch.mockImplementation((input: string) => {
      const url = String(input);
      if (url === '/api/agents') return Promise.resolve(jsonResponse({ agents: [] }));
      if (url === '/api/chat/pinned-agents') {
        pinReads += 1;
        return Promise.resolve(jsonResponse({ agents: [] }));
      }
      if (url.includes('/api/chat/conversations')) return Promise.resolve(jsonResponse([]));
      return Promise.resolve(jsonResponse([]));
    });
    setActiveWorkspaceId(11);
    const view = render(<ConversationCenter />);
    await vi.waitFor(() => expect(pinReads).toBe(1));

    setActiveWorkspaceId(12);
    view.rerender(<ConversationCenter />);
    await vi.waitFor(() => expect(pinReads).toBe(2));
  });

  // FT-16: 空 Agent 列表时的提示
  it('shows no agents message when search has no results', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url==='/api/chat/contacts') return Promise.resolve(jsonResponse({items:[
        {key:'user:u',kind:'user',ref:'u',name:'王明',category:'工作区成员',alias:'小明',favorite:false,remark:''}
      ]}));
      if (url.startsWith('/api/chat/peer-')) return Promise.resolve(jsonResponse({items:[]}));
      if (url.includes('/api/agents')) {
        return Promise.resolve({ json: async () => ({ agents: [] }) });
      }
      if (url.includes('/api/chat/conversations')) {
        return Promise.resolve({ json: async () => [] });
      }
      return Promise.resolve({ json: async () => [] });
    });
    render(<ConversationCenter />);
    await flushImmediateEffects();
    const newBtn = screen.getAllByText('新对话')[0];
    fireEvent.click(newBtn);
    // Wait for render
    await vi.waitFor(() => {
      expect(screen.getByText('没有匹配的 Agent')).toBeInTheDocument();
    });
  });

  it('marks the selected unread conversation read while the page is in the foreground', async () => {
    const conversation = {
      id: 7, agent_id: 3, owner_id: 'alice', channel_type: 'web', title: '未读会话',
      created_at: '2026-11-25T10:00:00', updated_at: '2026-11-25T10:00:00',
      unread_count: 2, has_unread: true,
    };
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any });
    useChat.setState({
      userId: 'alice', conversations: [conversation], currentConversationId: 7,
      currentAgentId: null, messages: [], loading: false, error: null,
    });
    mockFetch.mockImplementation((url: string) => {
      if (url.endsWith('/7/read')) {
        return Promise.resolve({ ok: true, status: 204 } as Response);
      }
      if (url === '/api/chat/conversations') {
        return Promise.resolve({ json: async () => [conversation] } as Response);
      }
      return Promise.resolve({ json: async () => [] } as Response);
    });

    render(<ConversationCenter />);
    await flushImmediateEffects(mockFetch);
    await vi.waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/api/chat/conversations/7/read', { method: 'POST' });
    });
    expect(useChat.getState().conversations[0].unread_count).toBe(0);
  });

  it('allows choosing the Agent for the next turn in a web conversation', async () => {
    const conversation = {
      id: 7, agent_id: 1, owner_id: 'alice', channel_type: 'web', title: '接力会话',
      created_at: '2026-11-25T10:00:00', updated_at: '2026-11-25T10:00:00',
    };
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any });
    useChat.setState({ userId: 'alice', conversations: [conversation], currentConversationId: 7,
      currentAgentId: 1, messages: [], loading: false, error: null });
    mockFetch.mockImplementation((url: string) => {
      if (url === '/api/agents') return Promise.resolve(jsonResponse({ agents: [
        { id: 1, name: '测试Agent', status: 'running' }, { id: 2, name: '审查助手', status: 'running' },
      ] }));
      if (url === '/api/chat/conversations') return Promise.resolve(jsonResponse([conversation]));
      if (url === '/api/chat/pinned-agents') return Promise.resolve(jsonResponse({ agents: [] }));
      return Promise.resolve(jsonResponse([]));
    });
    render(<ConversationCenter />);
    await flushImmediateEffects();
    const selector = await screen.findByRole('combobox', { name: '选择本轮对话 Agent' });
    expect(selector).toBeInTheDocument();
    expect(selector).toHaveValue('1');
    fireEvent.change(selector, { target: { value: '2' } });
    expect(useChat.getState().currentAgentId).toBe(2);
  });
});
