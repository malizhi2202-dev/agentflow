import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import TaskReactions from '../components/task/TaskReactions';

afterEach(() => vi.unstubAllGlobals());

describe('task-level reactions', () => {
  it('loads the task reaction row, adds the current member, and removes only their reaction', async () => {
    let reactions = [{ id: 1, work_item_id: 7, actor_type: 'member', actor_id: 'bob', emoji: '👍' }];
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const method = init?.method || 'GET';
      if (method === 'POST') reactions = [...reactions, { id: 2, work_item_id: 7,
        actor_type: 'member', actor_id: 'alice', emoji: '👍' }];
      if (method === 'DELETE') reactions = reactions.filter((row) => row.actor_id !== 'alice');
      return { ok: true, status: 200, json: async () => ({ reactions }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<TaskReactions taskId={7} userId="alice" />);

    await screen.findByRole('button', { name: '👍 1' });
    fireEvent.click(screen.getByRole('button', { name: '👍 1' }));
    await screen.findByRole('button', { name: '👍 2' });
    fireEvent.click(screen.getByRole('button', { name: '👍 2' }));
    await waitFor(() => expect(screen.getByRole('button', { name: '👍 1' })).toHaveAttribute('aria-pressed', 'false'));

    expect(fetchMock).toHaveBeenCalledWith('/api/tasks/7/reactions', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ emoji: '👍' }),
    }));
    expect(fetchMock).toHaveBeenCalledWith('/api/tasks/7/reactions', expect.objectContaining({
      method: 'DELETE', body: JSON.stringify({ emoji: '👍' }),
    }));
  });

  it('offers quick emoji reactions when the task has no current reactions', async () => {
    let reactions: Array<{ id: number; work_item_id: number; actor_type: string; actor_id: string; emoji: string }> = [];
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') reactions = [{ id: 1, work_item_id: 7,
        actor_type: 'member', actor_id: 'alice', emoji: '🚀' }];
      return { ok: true, status: 200, json: async () => ({ reactions }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<TaskReactions taskId={7} userId="alice" />);
    fireEvent.click(screen.getByText('＋'));
    fireEvent.click(screen.getByRole('button', { name: '添加任务回应 🚀' }));
    await screen.findByRole('button', { name: '🚀 1' });
  });
});
