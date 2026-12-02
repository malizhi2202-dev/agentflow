import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ConversationCenter from '../pages/ConversationCenter';
import { useChat } from '../stores/chat';
import { useAuth } from '../stores/auth';
import { useAgents } from '../stores/agents';
import { useRuntimes } from '../stores/runtimes';

const conversation = { id: 31, owner_id: 'alice', agent_id: 5, title: '私密对话',
  channel_type: 'web', archived_at: null, created_at: '2026-01-01T00:00:00', updated_at: '2026-01-01T00:00:00' };
const agent = { id: 5, name: '公开助手', runtime: 'langgraph', status: 'active' };
const readPayload = (url: string) => url === '/api/chat/conversations' ? [conversation]
  : url === '/api/agents' ? { agents: [agent] }
  : url === '/api/runtimes' ? { runtimes: [] }
  : url.endsWith('/messages?limit=100') ? [{ id: 7, role: 'agent', content: '保留的历史', status: 'done', created_at: '' }]
  : {};

beforeEach(() => {
  useAuth.setState({ currentUser: { id: 'alice', role: 'member' } as any, isAdmin: false });
  useChat.setState({ userId: 'alice', conversations: [conversation], currentConversationId: 31,
    currentAgentId: 5, messages: [{ id: 7, role: 'agent', content: '保留的历史', status: 'done', created_at: '' }],
    loading: false, error: null });
  useAgents.setState({ agents: [agent as any], loading: false });
  useRuntimes.setState({ registry: [], registryLoading: false, registryError: null });
});
afterEach(() => vi.unstubAllGlobals());

it('归档后历史可读、输入禁用，恢复后继续输入', async () => {
  const writes: any[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).endsWith('/archive')) {
      const archived = JSON.parse(String(init?.body)).archived;
      writes.push(archived);
      return new Response(JSON.stringify({ ...conversation, archived_at: archived ? '2026-01-02T00:00:00' : null }));
    }
    return new Response(JSON.stringify(readPayload(String(url))));
  }));
  render(<ConversationCenter />);
  fireEvent.click(screen.getByRole('button', { name: '归档会话' }));
  await waitFor(() => expect(screen.getByRole('textbox', { name: '消息输入' })).toBeDisabled());
  expect(screen.getByText('保留的历史')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '恢复会话' }));
  await waitFor(() => expect(screen.getByRole('textbox', { name: '消息输入' })).toBeEnabled());
  expect(writes).toEqual([true, false]);
});

it('归档失败保持可发并展示后端原因', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => String(url).endsWith('/archive')
    ? new Response(JSON.stringify({ detail: '会话已不存在' }), { status: 404 })
    : new Response(JSON.stringify(readPayload(String(url))))));
  render(<ConversationCenter />);
  fireEvent.click(screen.getByRole('button', { name: '归档会话' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('会话已不存在');
  expect(screen.getByRole('textbox', { name: '消息输入' })).toBeEnabled();
});

it('归档等待运行停止超时时仍立即进入只读状态', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => String(url).endsWith('/archive')
    ? new Response(JSON.stringify({ detail: { message: '运行仍在停止中', conversation_archived: true } }), { status: 409 })
    : new Response(JSON.stringify(readPayload(String(url))))));
  render(<ConversationCenter />);
  fireEvent.click(screen.getByRole('button', { name: '归档会话' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('运行仍在停止中');
  expect(useChat.getState().conversations[0].archived_at).toBeTruthy();
  expect(screen.getByRole('textbox', { name: '消息输入' })).toBeDisabled();
});

it('task channel 会话只读且不暴露 Web 会话删除操作', async () => {
  useChat.setState({ conversations: [{ ...conversation, channel_type: 'task' }] });
  render(<ConversationCenter />);
  expect(screen.queryByRole('button', { name: '归档会话' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '删除会话' })).not.toBeInTheDocument();
  expect(screen.getByRole('textbox', { name: '消息输入' })).toBeDisabled();
});

it('外部渠道会话可归档，归档后才提供永久删除', async () => {
  const external = { ...conversation, channel_type: 'slack' };
  useChat.setState({ conversations: [external] });
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).endsWith('/archive')) {
      const archived = JSON.parse(String(init?.body)).archived;
      return new Response(JSON.stringify({ ...external,
        archived_at: archived ? '2026-01-02T00:00:00' : null,
        channel_conversation_id: archived ? null : null,
      }));
    }
    return new Response(JSON.stringify(readPayload(String(url))));
  }));
  render(<ConversationCenter />);

  expect(screen.getByText('外部渠道会话 · 只读')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '归档会话' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '删除会话' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '归档会话' }));
  await waitFor(() => expect(screen.getByRole('button', { name: '删除会话' })).toBeInTheDocument());
});

it('归档后忽略归档前发出的旧列表响应', async () => {
  let releaseList!: (response: Response) => void;
  const oldList = new Promise<Response>(resolve => { releaseList = resolve; });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => String(url) === '/api/chat/conversations'
    ? oldList
    : new Response(JSON.stringify({ ...conversation, archived_at: '2026-01-02T00:00:00' }))));
  const loading = useChat.getState().loadConversations();
  expect(await useChat.getState().setConversationArchived(31, true)).toBe(true);
  releaseList(new Response(JSON.stringify([conversation])));
  await loading;
  expect(useChat.getState().conversations[0].archived_at).toBe('2026-01-02T00:00:00');
});

it('确认后永久删除当前会话并清空本地私密历史', async () => {
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url) === '/api/chat/conversations/31') {
      expect(init?.method).toBe('DELETE');
      return new Response(null, { status: 204 });
    }
    return new Response(JSON.stringify(readPayload(String(url))));
  });
  vi.stubGlobal('fetch', fetcher);
  render(<ConversationCenter />);

  fireEvent.click(screen.getByRole('button', { name: '删除会话' }));
  expect(screen.getByRole('dialog', { name: '永久删除会话' })).toHaveTextContent('不可恢复');
  fireEvent.click(screen.getByRole('button', { name: '确定' }));

  await waitFor(() => expect(useChat.getState().currentConversationId).toBeNull());
  expect(useChat.getState().conversations).toEqual([]);
  expect(useChat.getState().messages).toEqual([]);
  expect(useChat.getState().currentAgentId).toBeNull();
});

it('删除被服务端拒绝时保留归档会话并展示可重试原因', async () => {
  useChat.setState({ conversations: [{ ...conversation, archived_at: '2026-01-02T00:00:00' }] });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => String(url) === '/api/chat/conversations/31'
    ? new Response(JSON.stringify({ detail: { message: '运行仍在停止中，请稍后重试', conversation_archived: true } }), { status: 409 })
    : new Response(JSON.stringify(readPayload(String(url))))));
  render(<ConversationCenter />);

  fireEvent.click(screen.getByRole('button', { name: '删除会话' }));
  fireEvent.click(screen.getByRole('button', { name: '确定' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('运行仍在停止中，请稍后重试');
  expect(useChat.getState().currentConversationId).toBe(31);
  expect(useChat.getState().conversations).toHaveLength(1);
  expect(useChat.getState().conversations[0].archived_at).toBeTruthy();
  expect(useChat.getState().messages[0].content).toBe('保留的历史');
});
