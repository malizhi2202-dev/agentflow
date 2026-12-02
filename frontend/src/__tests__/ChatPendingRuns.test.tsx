import { act, render, screen, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ChatPendingRuns, { ConversationPendingRuns } from '../components/chat/ChatPendingRuns';

const response = (body: unknown) => new Response(JSON.stringify(body), {
  status: 200, headers: { 'Content-Type': 'application/json' },
});

describe('ChatPendingRuns', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('renders only redacted summary fields and paginates server results', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({
        items: [{ run_id: 11, conversation_id: 4, status: 'queued', created_at: '2026-11-27T10:00:00' }],
        offset: 0, limit: 20, total: 21,
      }))
      .mockResolvedValueOnce(response({
        items: [{ run_id: 12, conversation_id: 5, status: 'running', created_at: '2026-11-27T10:01:00' }],
        offset: 20, limit: 20, total: 21,
      }));
    vi.stubGlobal('fetch', fetchMock);

    render(<ChatPendingRuns scopeKey="alice:1" />);
    expect(await screen.findByText(/运行 #11/)).toBeInTheDocument();
    expect(screen.queryByText(/私密正文/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    expect(await screen.findByText(/运行 #12/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenLastCalledWith('/api/chat/pending-runs?offset=20&limit=20');
  });

  it('shows an empty state when there are no pending runs', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ items: [], offset: 0, limit: 20, total: 0 })));
    render(<ChatPendingRuns scopeKey="alice:1" />);
    expect(await screen.findByText('当前没有待处理的对话运行')).toBeInTheDocument();
  });

  it('ignores a stale response after the workspace scope changes', async () => {
    let resolveFirst!: (value: Response) => void;
    const fetchMock = vi.fn()
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveFirst = resolve; }))
      .mockResolvedValueOnce(response({
        items: [{ run_id: 22, conversation_id: 8, status: 'queued' }], offset: 0, limit: 20, total: 1,
      }));
    vi.stubGlobal('fetch', fetchMock);
    const view = render(<ChatPendingRuns scopeKey="alice:1" />);
    view.rerender(<ChatPendingRuns scopeKey="bob:2" />);
    expect(await screen.findByText(/运行 #22/)).toBeInTheDocument();
    await act(async () => {
      resolveFirst(response({
        items: [{ run_id: 21, conversation_id: 7, status: 'queued' }], offset: 0, limit: 20, total: 1,
      }));
      await Promise.resolve();
    });
    expect(screen.queryByText(/运行 #21/)).not.toBeInTheDocument();
    expect(screen.getByText(/运行 #22/)).toBeInTheDocument();
  });

  it('shows queued inputs and offers next-run action while a run is active', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
      head: { run_id: 31, status: 'running', user_message_id: 301, content: '已经显示的消息', wait_reason: null },
      queued: [
        { run_id: 32, status: 'queued', user_message_id: 302, content: '已显示的后续输入' },
        { run_id: 33, status: 'queued', user_message_id: 303, content: '尚未加载的后续输入' },
      ], total: 3,
    })));
    render(<ConversationPendingRuns conversationId={9} messages={[
      { id: 301, role: 'user', status: 'processing', content: '已经显示的消息', created_at: '' },
      { id: 302, role: 'user', status: 'pending', content: '已显示的后续输入', created_at: '' },
    ]} refreshKey={0} />);
    expect(await screen.findByRole('region', { name: '当前会话队列' })).toHaveTextContent('队首 · 运行中');
    expect(screen.queryByText(/已经显示的消息/)).not.toBeInTheDocument();
    expect(screen.getByText(/已显示的后续输入/)).toBeInTheDocument();
    expect(screen.getByText(/尚未加载的后续输入/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /优先执行运行/ })).toHaveLength(2);
  });

  it('prioritizes a queued run and refreshes the conversation queue', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({
        head: { run_id: 41, status: 'running', user_message_id: 401, content: '当前', wait_reason: null },
        queued: [{ run_id: 42, status: 'queued', user_message_id: 402, content: '下一条' }], total: 2,
      }))
      .mockResolvedValueOnce(response({ run_id: 42, status: 'stopping', priority: 1 }))
      .mockResolvedValueOnce(response({
        head: { run_id: 41, status: 'running', user_message_id: 401, content: '当前', wait_reason: null },
        queued: [{ run_id: 42, status: 'queued', user_message_id: 402, content: '下一条' }], total: 2,
      }));
    vi.stubGlobal('fetch', fetchMock);
    render(<ConversationPendingRuns conversationId={9} messages={[]} refreshKey={0} />);
    fireEvent.click(await screen.findByRole('button', { name: '优先执行运行 #42' }));
    expect(await screen.findByRole('button', { name: '优先执行运行 #42' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/chat/runs/42/prioritize', { method: 'POST' });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it('confirms and clears queued follow-ups while preserving the head', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({
        head: { run_id: 51, status: 'queued', user_message_id: 501, content: '保留队首', wait_reason: 'queued' },
        queued: [{ run_id: 52, status: 'queued', user_message_id: 502, content: '删除后续' }], total: 2,
      }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(response({
        head: { run_id: 51, status: 'queued', user_message_id: 501, content: '保留队首', wait_reason: 'queued' },
        queued: [], total: 1,
      }));
    vi.stubGlobal('fetch', fetchMock);
    render(<ConversationPendingRuns conversationId={9} messages={[]} refreshKey={0} />);
    fireEvent.click(await screen.findByRole('button', { name: '清空后续 (1)' }));
    expect(await screen.findByText('等待执行')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/chat/conversations/9/pending-runs', { method: 'DELETE' });
    expect(screen.queryByRole('button', { name: /清空后续/ })).not.toBeInTheDocument();
  });

  it('does not claim that a queued head is waiting for a previous run', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({
      head: { run_id: 41, status: 'queued', user_message_id: 401, content: '队首', wait_reason: 'queued' },
      queued: [], total: 1,
    })));
    render(<ConversationPendingRuns conversationId={10} messages={[]} refreshKey={0} />);
    expect(await screen.findByText('等待执行')).toBeInTheDocument();
    expect(screen.queryByText('等待前序运行完成')).not.toBeInTheDocument();
  });
});
