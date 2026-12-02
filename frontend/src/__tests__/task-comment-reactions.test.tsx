import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import CommentReactions from '../components/task/CommentReactions';

afterEach(() => vi.unstubAllGlobals());

describe('task comment reactions', () => {
  it('adds a reaction and refreshes the task discussion', async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, status: 201, json: async () => ({}) }));
    vi.stubGlobal('fetch', fetchMock);
    const onChanged = vi.fn();
    render(<CommentReactions taskId={7} commentId={9} reactions={[]} onChanged={onChanged} />);

    fireEvent.click(screen.getByText('＋'));
    fireEvent.click(screen.getByRole('button', { name: '添加回应 👍' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/tasks/7/comments/9/reactions', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ emoji: '👍' }),
    })));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  });

  it('removes only the current member reaction', async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ok: true }) }));
    vi.stubGlobal('fetch', fetchMock);
    render(<CommentReactions taskId={7} commentId={9} reactions={[
      { emoji: '🎉', count: 2, reacted_by_me: true, actors: ['alice', 'bob'] },
    ]} onChanged={() => {}} />);

    fireEvent.click(screen.getByRole('button', { name: '🎉 2' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/tasks/7/comments/9/reactions', expect.objectContaining({
      method: 'DELETE', body: JSON.stringify({ emoji: '🎉' }),
    })));
  });
});
