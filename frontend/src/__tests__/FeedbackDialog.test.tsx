import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import FeedbackDialog from '../components/FeedbackDialog';

describe('FeedbackDialog', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('submits feedback with the active workspace and shows a receipt', async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      void url;
      void init;
      return new Response(JSON.stringify({ id: 17 }), { status: 201 });
    });
    vi.stubGlobal('fetch', fetchMock);
    const onClose = vi.fn();
    render(<FeedbackDialog workspaceId={12} onClose={onClose} />);
    fireEvent.change(screen.getByRole('textbox', { name: '反馈内容' }), {
      target: { value: '项目筛选条件没有保存' },
    });
    fireEvent.change(screen.getByRole('combobox', { name: '反馈类型' }), {
      target: { value: 'bug' },
    });
    fireEvent.click(screen.getByRole('button', { name: '提交反馈' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(fetchMock).toHaveBeenCalledWith('/api/feedback', expect.objectContaining({
      method: 'POST',
      body: expect.stringContaining('项目筛选条件没有保存'),
    }));
    const payload = JSON.parse(fetchMock.mock.calls[0]![1]!.body as string);
    expect(payload).toMatchObject({ message: '项目筛选条件没有保存', kind: 'bug', workspace_id: '12' });
    expect(await screen.findByRole('status')).toHaveTextContent('已收到反馈');
    fireEvent.click(screen.getByRole('button', { name: '关闭' }));
    expect(onClose).toHaveBeenCalled();
  });

  it('preserves the draft and explains rate limit failures', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'too many feedback submissions' }), { status: 429 },
    )));
    render(<FeedbackDialog workspaceId={null} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole('textbox', { name: '反馈内容' }), {
      target: { value: '还有一个建议' },
    });
    fireEvent.click(screen.getByRole('button', { name: '提交反馈' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('提交太频繁');
    expect(screen.getByRole('textbox', { name: '反馈内容' })).toHaveValue('还有一个建议');
  });
});
