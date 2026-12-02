import { beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ConversationList from '../components/chat/ConversationList';
import { useChat } from '../stores/chat';
import { useAuth } from '../stores/auth';

const conversation = {
  id: 7, agent_id: 3, owner_id: 'alice', channel_type: 'web', title: '原会话标题',
  created_at: '2026-11-17T10:00:00', updated_at: '2026-11-17T10:00:00',
};

describe('ConversationList inline rename', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any });
    useChat.setState({
      userId: 'alice', conversations: [conversation], currentConversationId: 7,
      currentAgentId: 3, messages: [], loading: false, error: null,
    });
  });

  it('saves a title through the owner API and updates the conversation row', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true, json: async () => ({ ...conversation, title: '更新标题' }),
    } as Response);
    render(<ConversationList conversations={[conversation]} agents={[{ id: 3, name: '助手' }]}
      currentConversationId={7} onSelect={() => {}} />);

    fireEvent.click(screen.getByRole('button', { name: '重命名会话 原会话标题' }));
    fireEvent.change(screen.getByRole('textbox', { name: '会话标题' }), { target: { value: '更新标题' } });
    fireEvent.click(screen.getByRole('button', { name: '保存' }));

    await waitFor(() => expect(useChat.getState().conversations[0].title).toBe('更新标题'));
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/conversations/7/title', expect.objectContaining({ method: 'PUT' }));
    expect(screen.getByText('更新标题')).toBeInTheDocument();
  });

  it('cancels editing without calling the API or changing the title', () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch');
    render(<ConversationList conversations={[conversation]} agents={[]} currentConversationId={7} onSelect={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '重命名会话 原会话标题' }));
    fireEvent.change(screen.getByRole('textbox', { name: '会话标题' }), { target: { value: '不保存' } });
    fireEvent.click(screen.getByRole('button', { name: '取消' }));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(useChat.getState().conversations[0].title).toBe('原会话标题');
  });

  it('keeps local title unchanged and reports a server error', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: false, json: async () => ({ detail: '无权修改' }) } as Response);
    render(<ConversationList conversations={[conversation]} agents={[]} currentConversationId={7} onSelect={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '重命名会话 原会话标题' }));
    fireEvent.change(screen.getByRole('textbox', { name: '会话标题' }), { target: { value: '非法更新' } });
    fireEvent.click(screen.getByRole('button', { name: '保存' }));
    expect(await screen.findByText('无权修改')).toBeInTheDocument();
    expect(useChat.getState().conversations[0].title).toBe('原会话标题');
  });

  it('does not accept a title response belonging to another user', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true, json: async () => ({ ...conversation, owner_id: 'bob', title: 'Bob 的标题' }),
    } as Response);
    render(<ConversationList conversations={[conversation]} agents={[]} currentConversationId={7} onSelect={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '重命名会话 原会话标题' }));
    fireEvent.change(screen.getByRole('textbox', { name: '会话标题' }), { target: { value: '新标题' } });
    fireEvent.click(screen.getByRole('button', { name: '保存' }));
    expect(await screen.findByText(/响应不匹配/)).toBeInTheDocument();
    expect(useChat.getState().conversations[0].title).toBe('原会话标题');
  });

  it('pins a conversation through the owner API without breaking Agent grouping', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/pin')) {
        return { ok: true, json: async () => ({ ...conversation, pinned: true,
          pinned_at: '2026-11-17T10:01:00', owner_id: 'alice' }) } as Response;
      }
      return { ok: true, json: async () => [{ ...conversation, pinned: true,
        pinned_at: '2026-11-17T10:01:00', owner_id: 'alice' }] } as Response;
    });
    render(<ConversationList conversations={[conversation]} agents={[{ id: 3, name: '助手' }]} currentConversationId={7} onSelect={() => {}} />);

    fireEvent.click(screen.getByRole('button', { name: '置顶会话 原会话标题' }));

    await waitFor(() => expect(useChat.getState().conversations[0].pinned).toBe(true));
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/conversations/7/pin', expect.objectContaining({ method: 'PUT' }));
    expect(screen.getByRole('group', { name: '会话分组：助手' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '取消置顶会话 原会话标题' })).toBeInTheDocument();
  });

  it('groups by Agent, keeps unassigned conversations together, and persists collapse per user/workspace', () => {
    const other = { ...conversation, id: 8, agent_id: 4, title: '另一个 Agent 的会话' };
    const unassigned = { ...conversation, id: 9, agent_id: null, title: '未分组的会话' };
    useChat.setState({ conversations: [conversation, other, unassigned] });
    const props = {
      conversations: [conversation, other, unassigned],
      agents: [{ id: 3, name: '助手' }, { id: 4, name: '分析员' }],
      currentConversationId: 7,
      onSelect: () => {},
      preferenceScope: 'alice:workspace-12',
    };

    const first = render(<ConversationList {...props} />);
    expect(screen.getByRole('group', { name: '会话分组：助手' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: '会话分组：分析员' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: '会话分组：未分组' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '折叠 Agent 助手' }));
    expect(screen.queryByRole('button', { name: '打开会话 原会话标题' })).not.toBeInTheDocument();
    expect(localStorage.getItem('agentflow:chat:collapsed-agent-groups:alice:workspace-12')).toContain('agent:3');

    first.unmount();
    render(<ConversationList {...props} />);
    expect(screen.getByRole('button', { name: '展开 Agent 助手' })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: '打开会话 原会话标题' })).not.toBeInTheDocument();

    first.unmount();
    render(<ConversationList {...props} preferenceScope="alice:workspace-13" />);
    expect(screen.getByRole('button', { name: '折叠 Agent 助手' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: '打开会话 原会话标题' })).toBeInTheDocument();

    cleanup();
    render(<ConversationList {...props} preferenceScope="bob:workspace-12" />);
    expect(screen.getByRole('button', { name: '折叠 Agent 助手' })).toHaveAttribute('aria-expanded', 'true');
  });

  it('shows the count of unread assistant replies on a conversation row', () => {
    const unread = { ...conversation, unread_count: 3, has_unread: true };
    useChat.setState({ conversations: [unread] });
    render(<ConversationList conversations={[unread]} agents={[]} currentConversationId={null} onSelect={() => {}} />);
    expect(screen.getByLabelText('3 条未读回复')).toHaveTextContent('3');
  });

  it('marks only the signed-in owner conversation read and clears its badge optimistically', async () => {
    useChat.setState({ conversations: [{ ...conversation, unread_count: 2, has_unread: true }] });
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, status: 204 } as Response);
    const ok = await useChat.getState().markConversationRead(7);
    expect(ok).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/conversations/7/read', { method: 'POST' });
    expect(useChat.getState().conversations[0].unread_count).toBe(0);
    expect(useChat.getState().conversations[0].has_unread).toBe(false);
  });
});
