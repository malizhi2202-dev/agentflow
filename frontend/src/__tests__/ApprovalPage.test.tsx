import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ApprovalPage from '../pages/ApprovalPage';
import { invalidateCache } from '../utils/requestDedup';

function jsonResponse(body: unknown) {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  invalidateCache();
});

describe('ApprovalPage', () => {
  it('requests the selected status and uses server pagination for search results', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), window.location.origin);
      const status = url.searchParams.get('status');
      const offset = Number(url.searchParams.get('offset') || 0);
      if (status === 'pending') {
        return jsonResponse({ approvals: [], total: 0, limit: 1, offset: 0 });
      }
      const rows = Array.from({ length: Math.min(20, Math.max(0, 21 - offset)) }, (_, index) => ({
        id: offset + index + 1, agent_id: 42, owner_id: 'alice', task_id: null,
        status: 'approved', form_data: null, response_data: null,
        created_at: '2026-11-27T10:00:00', resolved_at: '2026-11-27T10:01:00',
      }));
      return jsonResponse({ approvals: rows, total: 21, limit: 20, offset });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<ApprovalPage />);
    await screen.findByText('暂无审批请求');
    fireEvent.change(screen.getByRole('combobox', { name: '审批状态' }), { target: { value: 'approved' } });
    expect(await screen.findByText('审批 #1')).toBeInTheDocument();

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/approvals?status=approved&q=&limit=20&offset=0', { cache: 'no-store' },
    ));
    expect(screen.getByText('21 条请求')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('textbox', { name: '搜索审批请求' }), { target: { value: '42' } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/approvals?status=approved&q=42&limit=20&offset=0', { cache: 'no-store' },
    ));
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/approvals?status=approved&q=42&limit=20&offset=20', { cache: 'no-store' },
    ));
    expect(await screen.findByText('审批 #21')).toBeInTheDocument();
  });

  it('列表读取失败时显示错误，重试重新请求服务端', async () => {
    let fail = true;
    const fetchMock = vi.fn(async () => fail
      ? new Response(JSON.stringify({ detail: '数据库暂不可用' }), { status: 503, headers: { 'Content-Type': 'application/json' } })
      : jsonResponse({ approvals: [], total: 0, limit: 20, offset: 0 }));
    vi.stubGlobal('fetch', fetchMock);

    render(<ApprovalPage />);
    expect(await screen.findByRole('alert')).toHaveTextContent('数据库暂不可用');
    expect(screen.queryByText('暂无审批请求')).not.toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: '重试' }));
    expect(await screen.findByText('暂无审批请求')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });
});
