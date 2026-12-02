import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import GroupWorkPanel from '../components/chat/GroupWorkPanel';
import { useAuth } from '../stores/auth';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { invalidateCache } from '../utils/requestDedup';
const group = { id: 41, kind: 'group' as const, workspace_id: 7, owner_id: 'alice', agent_id: null, channel_type: 'web', title: '群', created_at: '', updated_at: '' };
const request = { id: 8, source_message_id: 27, requester_user_id: 'alice', revision: 1, status: 'awaiting_confirmation', nodes: [{ id: 3, agent_id: 9, status: 'blocked', reason_code: 'confirmation_required' }] };
const job = { id: 8, source_message_id: 28, requester_user_id: 'alice', policy_revision: 4, status: 'awaiting_confirmation', candidate_ids: [9], reason_code: 'suggested', needs_confirmation: true };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const fetchMock = vi.fn(); let items: typeof request[]; let jobs: typeof job[];
const mount = () => render(<GroupWorkPanel group={group} agents={[{ id: 9, name: '研究 Agent' }]} onLocate={vi.fn()} />);
const posts = () => fetchMock.mock.calls.filter(([, options]) => options?.method === 'POST');
beforeEach(() => {
  invalidateCache(); setActiveWorkspaceId(7); useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'admin' } as never }); items = [{ ...request }]; jobs = []; fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, options?: RequestInit) => options?.method === 'POST' ? json({ ...request, status: 'queued', revision: 2 }) : json({ items: url.includes('routing-jobs') ? jobs : items, next_before_id: null })); vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setActiveWorkspaceId(null); useAuth.setState({ currentUser: null }); });
describe('群工作确认和取消', () => {
  it('响应丢失但服务端已提交时回读对账，不再保留重试入口', async () => {
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => { if (options?.method === 'POST') { items = [{ ...request, status: 'queued', revision: 2 }]; throw new TypeError('lost response'); } return json({ items: url.includes('routing-jobs') ? [] : items }); });
    mount(); fireEvent.click(await screen.findByRole('button', { name: '确认交办' }));
    expect(await screen.findByText('已同步最新状态，请以当前工作记录为准')).toBeInTheDocument(); expect(posts()).toHaveLength(1); expect(screen.queryByRole('button', { name: '重试同一操作' })).not.toBeInTheDocument();
  });
  it('动作开始前的迟到列表不能覆盖已取消记录', async () => {
    let finishRead!: (r: Response) => void; let requestReads = 0;
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => {
      if (options?.method === 'POST') { items = [{ ...request, status: 'cancelled', revision: 2 }]; return json(items[0]); }
      if (url.includes('routing-jobs')) return json({ items: [] });
      if (++requestReads === 2) return new Promise<Response>(r => { finishRead = r; });
      return json({ items });
    });
    mount(); await screen.findByText('工作 #8'); fireEvent.click(screen.getByRole('button', { name: '刷新' }));
    fireEvent.click(screen.getByRole('button', { name: '取消工作' })); fireEvent.click(screen.getByRole('button', { name: '确认取消发布' }));
    await screen.findByText('已取消发布，调用结果可能不明'); await act(async () => finishRead(json({ items: [request] })));
    expect(screen.getByText('已取消发布，调用结果可能不明')).toBeInTheDocument(); expect(screen.queryByRole('button', { name: '确认交办' })).not.toBeInTheDocument();
  });
  it('建议独立分页且可以返回最新页', async () => {
    items = []; fetchMock.mockImplementation(async (url: string) => json({ items: url.includes('routing-jobs') ? [{ ...job, id: url.includes('before_id=8') ? 7 : 8 }] : [], next_before_id: url.includes('routing-jobs') && !url.includes('before_id') ? 8 : null }));
    mount(); fireEvent.click(await screen.findByRole('button', { name: '更早建议' })); await screen.findByText('建议 #7');
    fireEvent.click(screen.getByRole('button', { name: '返回最新建议' })); expect(await screen.findByText('建议 #8')).toBeInTheDocument();
  });
  it('作者确认携带CAS和单次操作ID，连点只发一次；旧列表不覆盖新版本', async () => {
    let finish!: (r: Response) => void;
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => options?.method === 'POST' ? new Promise<Response>(r => { finish = r; }) : json({ items: url.includes('routing-jobs') ? [] : items }));
    mount(); const button = await screen.findByRole('button', { name: '确认交办' }); fireEvent.click(button); fireEvent.click(button);
    expect(posts()).toHaveLength(1); const body = JSON.parse(posts()[0][1].body); expect(body.revision).toBe(1); expect(body.operation_id).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
    await act(async () => finish(json({ ...request, revision: 2, status: 'queued' })));
    expect(await screen.findByText('已接单 · 排队中')).toBeInTheDocument(); expect(screen.queryByRole('button', { name: '确认交办' })).not.toBeInTheDocument();
  });
  it('群管理员也不能确认或取消其他作者请求', async () => {
    items = [{ ...request, requester_user_id: 'bob' }]; jobs = [{ ...job, requester_user_id: 'bob' }]; mount(); await screen.findByText('工作 #8');
    expect(screen.queryByRole('button', { name: '确认交办' })).not.toBeInTheDocument(); expect(screen.queryByRole('button', { name: '取消工作' })).not.toBeInTheDocument(); expect(screen.queryByRole('button', { name: '确认建议' })).not.toBeInTheDocument();
  });
  it('取消需行内确认，保留已完成节点并说明外部调用结果可能不明', async () => {
    items = [{ ...request, status: 'running', nodes: [{ ...request.nodes[0], status: 'done' }] }];
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => { if (options?.method === 'POST') { items = [{ ...items[0], status: 'cancelled', revision: 2 }]; return json(items[0]); } return json({ items: url.includes('routing-jobs') ? [] : items }); });
    mount(); fireEvent.click(await screen.findByRole('button', { name: '取消工作' })); expect(posts()).toHaveLength(0); fireEvent.click(screen.getByRole('button', { name: '确认取消发布' }));
    expect(await screen.findByText('已取消发布，调用结果可能不明')).toBeInTheDocument(); expect(screen.getByText('已回复')).toBeInTheDocument(); expect(posts()[0][0]).toContain('/requests/8/cancel');
  });
  it('409刷新新版本且不自动重新提交', async () => {
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => { if (options?.method === 'POST') { items = [{ ...request, revision: 3, status: 'cancelled' }]; return json({ detail: 'stale' }, 409); } return json({ items: url.includes('routing-jobs') ? [] : items }); });
    mount(); fireEvent.click(await screen.findByRole('button', { name: '确认交办' })); expect(await screen.findByText(/工作已变化/)).toBeInTheDocument(); expect(await screen.findByText(/修订 3/)).toBeInTheDocument(); expect(posts()).toHaveLength(1);
  });
  it('响应丢失先回读，同版本只允许同operation_id显式重试', async () => {
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => { if (options?.method === 'POST') throw new TypeError('network'); return json({ items: url.includes('routing-jobs') ? [] : items }); });
    mount(); fireEvent.click(await screen.findByRole('button', { name: '确认交办' })); const retry = await screen.findByRole('button', { name: '重试同一操作' });
    expect(posts()).toHaveLength(1); fireEvent.click(retry); await waitFor(() => expect(posts()).toHaveLength(2)); expect(posts()[0][1].body).toBe(posts()[1][1].body);
  });
  it('无@建议从列表恢复，固定候选并按policy_revision确认', async () => {
    items = []; jobs = [{ ...job }]; fetchMock.mockImplementation(async (url: string, options?: RequestInit) => { if (options?.method === 'POST') { jobs = [{ ...job, status: 'dispatched', needs_confirmation: false }]; return json({ route_job_id: 8, request: { ...request, revision: 1, status: 'queued' } }); } return json({ items: url.includes('routing-jobs') ? jobs : items }); });
    mount(); const card = (await screen.findByText('建议 #8')).closest('article')!; expect(within(card).getByText('研究 Agent')).toBeInTheDocument(); fireEvent.click(within(card).getByRole('button', { name: '确认建议' }));
    await waitFor(() => expect(posts()).toHaveLength(1)); expect(posts()[0][0]).toContain('/routing-jobs/8/confirm'); expect(JSON.parse(posts()[0][1].body)).toEqual({ policy_revision: 4 }); expect(await screen.findByText('已交办')).toBeInTheDocument();
  });
  it('切账号后丢弃前账号迟到响应及可操作卡片', async () => {
    let finish!: (r: Response) => void;
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => options?.method === 'POST' ? new Promise<Response>(r => { finish = r; }) : json({ items: url.includes('routing-jobs') ? [] : items }));
    mount(); fireEvent.click(await screen.findByRole('button', { name: '确认交办' })); await act(async () => useAuth.setState({ currentUser: { id: 'bob', name: 'Bob', role: 'user' } as never }));
    await act(async () => finish(json({ ...request, status: 'queued', revision: 2 })));
    expect(screen.queryByText('已接单 · 排队中')).not.toBeInTheDocument(); expect(screen.queryByRole('button', { name: '确认交办' })).not.toBeInTheDocument();
  });
});
