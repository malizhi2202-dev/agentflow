import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import OrchestrationListPage from '../pages/OrchestrationListPage';
import { useOrchestration } from '../stores/orchestration';
import { useAuth } from '../stores/auth';
import { invalidateCache } from '../utils/requestDedup';

describe('场景运行记录', () => {
  beforeEach(() => {
    invalidateCache();
    useAuth.setState({ currentUser: { id: 'alice' } as any, isAdmin: false });
    useOrchestration.setState({ orchestrations: [], loading: false });
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const body = String(url).includes('/runs?') ? {
        runs: [{ id: 17, status: 'succeeded', trigger_source: 'agent_tool',
          started_at: '2026-11-16T02:00:00Z', finished_at: '2026-11-16T02:00:02Z',
          input: { request: '检查发布' }, output: '检查完成', node_outputs: { 检查员: '检查完成' }, error: '' }],
        total: 1, limit: 20, offset: 0,
      } : [{ id: 3, name: '发布检查', status: 'running', status_color: '#5cb878',
        owner_id: 'alice', visibility: 'private', agent_count: 1, priority: 50,
        created_at: '2026-11-16T01:00:00Z', updated_at: '2026-11-16T01:30:00Z' }];
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }));
  });

  afterEach(() => vi.unstubAllGlobals());

  it('在场景列表按需加载运行记录并展示触发来源和输出', async () => {
    render(<OrchestrationListPage />);
    await screen.findByText('发布检查');
    fireEvent.click(screen.getByRole('button', { name: '运行记录' }));

    expect(await screen.findByText('Agent 调用')).toBeTruthy();
    expect(await screen.findAllByText('检查完成')).toHaveLength(2);
    expect(screen.getByText('检查员')).toBeTruthy();
  });

  it('场景离线排队后显示等待状态，并可刷新到最终输出', async () => {
    let refreshCount = 0;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (String(url).includes('/runs?')) {
        refreshCount += 1;
        const active = refreshCount === 1;
        return new Response(JSON.stringify({
          runs: [{ id: 23, status: active ? 'queued' : 'succeeded', trigger_source: 'api',
            started_at: '2026-11-16T02:00:00Z', finished_at: active ? null : '2026-11-16T02:03:00Z',
            input: { request: '等本机运行时上线后执行' },
            output: active ? null : '执行完成', node_outputs: {}, error: '' }],
          total: 1, limit: 10, offset: 0,
        }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      return new Response(JSON.stringify([{ id: 3, name: '发布检查', status: 'running',
        status_color: '#5cb878', agent_count: 1, priority: 50 }]),
      { status: 200, headers: { 'Content-Type': 'application/json' } });
    }));
    render(<OrchestrationListPage />);
    await screen.findByText('发布检查');
    fireEvent.click(screen.getByRole('button', { name: /运行记录/ }));
    expect(await screen.findByText('等待运行时上线')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '刷新运行记录' }));
    expect(await screen.findByText('已完成')).toBeTruthy();
    expect(screen.getByText('执行完成')).toBeTruthy();
  });

  it('场景拥有者可以切换公开范围，查看者只读显示范围', async () => {
    let visibility = 'private';
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('/visibility') && init?.method === 'PUT') {
        visibility = JSON.parse(String(init.body)).visibility;
        return new Response(JSON.stringify({ id: 3, visibility }), { status: 200 });
      }
      if (String(url) === '/api/orchestration') {
        return new Response(JSON.stringify([{
          id: 3, name: '发布检查', status: 'running', status_color: '#5cb878',
          owner_id: 'alice', visibility, agent_count: 1, priority: 50,
        }]), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    useAuth.setState({ currentUser: { id: 'alice' } as any, isAdmin: false });
    const ownerView = render(<OrchestrationListPage />);
    const scope = await screen.findByRole('combobox', { name: '场景 发布检查 公开范围' });
    fireEvent.change(scope, { target: { value: 'public' } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/orchestration/3/visibility', expect.objectContaining({ method: 'PUT' }),
    ));
    await waitFor(() => expect(screen.getByRole('combobox', { name: '场景 发布检查 公开范围' })).toHaveValue('public'));

    ownerView.unmount();
    useAuth.setState({ currentUser: { id: 'bob' } as any, isAdmin: false });
    render(<OrchestrationListPage />);
    expect(await screen.findByText('公开')).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: '场景 发布检查 公开范围' })).not.toBeInTheDocument();
  });
});
