import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import TaskAttachments from '../components/task/TaskAttachments';

describe('TaskAttachments', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('lists task files, uploads a file, and refreshes the list', async () => {
    const uploaded = {
      id: 'file-1', task_id: 5, filename: 'notes.txt', content_type: 'text/plain',
      size_bytes: 17, uploader_id: 'alice', created_at: '2026-11-29T00:00:00',
      download_url: '/api/tasks/5/attachments/file-1/download',
    };
    let attachments: typeof uploaded[] = [];
    const calls: { url: string; method?: string; body?: BodyInit | null }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method, body: init?.body });
      if (init?.method === 'POST') {
        attachments = [uploaded];
        return { ok: true, status: 201, json: async () => uploaded } as Response;
      }
      return { ok: true, status: 200, json: async () => ({ attachments, total: attachments.length }) } as Response;
    }));

    render(<TaskAttachments taskId={5} userId="alice" isAdmin={false} />);
    expect(await screen.findByText('还没有附件')).toBeInTheDocument();
    const file = new File(['private task file'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(screen.getByLabelText('选择任务附件'), { target: { files: [file] } });

    expect(await screen.findByRole('link', { name: 'notes.txt' })).toHaveAttribute(
      'href', '/api/tasks/5/attachments/file-1/download',
    );
    await waitFor(() => expect(calls.some((call) => call.method === 'POST')).toBe(true));
    const uploadCall = calls.find((call) => call.method === 'POST');
    expect(uploadCall?.url).toBe('/api/tasks/5/attachments');
    expect(uploadCall?.body).toBeInstanceOf(FormData);
    expect((uploadCall?.body as FormData).get('file')).toBe(file);
  });

  it('only offers delete to the uploader or an administrator', async () => {
    const attachment = {
      id: 'file-2', task_id: 5, filename: 'owned.txt', content_type: 'text/plain',
      size_bytes: 5, uploader_id: 'alice', created_at: null,
      download_url: '/api/tasks/5/attachments/file-2/download',
    };
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true, status: 200, json: async () => ({ attachments: [attachment], total: 1 }),
    }) as Response));

    const { rerender } = render(<TaskAttachments taskId={5} userId="bob" isAdmin={false} />);
    await screen.findByRole('link', { name: 'owned.txt' });
    expect(screen.queryByRole('button', { name: '删除附件 owned.txt' })).not.toBeInTheDocument();
    rerender(<TaskAttachments taskId={5} userId="alice" isAdmin={false} />);
    expect(await screen.findByRole('button', { name: '删除附件 owned.txt' })).toBeInTheDocument();
  });
});
