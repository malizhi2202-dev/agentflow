import { LanguageSelect } from '../language';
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
  it('switches language inside an open request without losing notes', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({
      approvals: [{ id: 42, agent_id: 9, owner_id: 'alice', status: 'pending',
        created_at: '2026-12-13T10:00:00Z', form_data: { summary: '原始申请' } }], total: 1,
    })));
    render(<><LanguageSelect /><ApprovalPage /></>);
    fireEvent.click(await screen.findByText('查看表单详情'));
    fireEvent.change(screen.getByLabelText('审批备注'), { target: { value: '测试' } });
    fireEvent.change(screen.getByLabelText('界面语言'), { target: { value: 'en' } });
    expect(screen.getByLabelText('Review notes')).toHaveValue('测试');
    expect(screen.getByText('Submit decision')).toBeInTheDocument();
    expect(screen.getByLabelText('Approval status')).toHaveValue('pending');
    expect(screen.getByText('原始申请')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'zh-CN' } });
    expect(screen.getByLabelText('审批备注')).toHaveValue('测试');
  });
  it('opens a scoped delivery request before granting a single run', async () => {
    const submitted: unknown[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') {
        submitted.push(JSON.parse(String(init.body)));
        return jsonResponse({approval:{response_data:{run_id:901}}});
      }
      return jsonResponse({approvals:[{id:4,agent_id:17,owner_id:'alice',task_id:'63',
        created_at:'2026-12-13T10:00:00',status:'pending',form_data:{delivery_run:900,
          mode:'memory',resource:'本项目记忆 #7',action:'读取摘要',summary:'验证计划',project:10}}],total:1});
    }));
    render(<ApprovalPage />);
    fireEvent.click(await screen.findByText('核对申请'));
    expect(submitted).toHaveLength(0);
    expect(screen.getByText(/本项目记忆 #7/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('授权读取并恢复一次'));
    await waitFor(() => expect(submitted).toEqual([expect.objectContaining({status:'approved',confirm_run:900})]));
  });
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
