/**
 * v22 §6.28 运行时发现（前端）：注册表区块的渲染与可见性动作。
 *
 * 覆盖：在线/离线状态、模型目录「不可读」与「有模型」两态、私有不给外人看到按钮、
 * 置为公开打对端点并刷新、空态给下一步动作。
 */
import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';
import { act, cleanup, render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import Runtimes from '../pages/Runtimes';
import { useAuth } from '../stores/auth';
import { useRuntimes } from '../stores/runtimes';
import { invalidateCache } from '../utils/requestDedup';

const ROW = (over: Partial<any> = {}) => ({
  id: 1, machine_id: 'ws#abc', machine_name: 'ws', cli: 'hermes',
  protocol_family: 'stdio', binary_path: '/x/hermes', source_file: 'known',
  version: 'v0.18.0', models: [], models_error: '', capabilities: [],
  status: 'online', last_seen: new Date().toISOString(),
  visibility: 'private', bound_agents: 2, mine: true, ...over,
});

function mockApi(routes: Record<string, { status?: number; body: any }>, calls: any[] = []) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    calls.push({ url: String(url), method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const key = `${method} ${String(url).split('?')[0]}`;
    const hit = routes[key] ?? routes[`${method} ${String(url)}`] ?? { status: 404, body: { detail: `no mock ${key}` } };
    const res: any = {
      ok: (hit.status ?? 200) < 400, status: hit.status ?? 200, headers: new Map(),
      json: async () => hit.body, text: async () => JSON.stringify(hit.body),
    };
    res.clone = () => res;
    return res as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

const BASE = {
  'GET /api/runtime/summary': { body: { sessions: 0, total_output_tokens: 0 } },
  'GET /api/runtime/stats': { body: { total: 0 } },
  'GET /api/runtime/sessions': { body: { sessions: [] } },
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  invalidateCache();
  useAuth.setState({ isAdmin: true });
});

beforeEach(() => {
  useAuth.setState({ isAdmin: true });
});

describe('运行时发现区块', () => {
  it('同步刷新运行时注册表和执行器时读取服务端最新值', async () => {
    let version = 0;
    const fetchMock = vi.fn(async (url: string) => {
      version += 1;
      const body = String(url) === '/api/runtimes'
        ? { runtimes: [ROW({ custom_name: `节点 ${version}` })] }
        : { executors: [{ id: `executor-${version}` }] };
      return new Response(JSON.stringify(body), {
        headers: { 'Content-Type': 'application/json' },
      });
    });
    vi.stubGlobal('fetch', fetchMock);
    await useRuntimes.getState().fetchRegistry();
    await useRuntimes.getState().fetchRegistry();
    await useRuntimes.getState().fetchExecutors();
    await useRuntimes.getState().fetchExecutors();
    expect(fetchMock).toHaveBeenCalledTimes(4);
    expect(fetchMock).toHaveBeenCalledWith('/api/runtimes', { cache: 'no-store' });
    expect(fetchMock).toHaveBeenCalledWith('/api/runtimes/executors', { cache: 'no-store' });
    expect(useRuntimes.getState().registry[0].custom_name).toBe('节点 2');
    expect(useRuntimes.getState().executors[0].id).toBe('executor-4');
  });

  it('单个运行时用量按日、Agent、小时读取，成本与未计价用量分开', async () => {
    const tokenFields = { input_tokens: 12, output_tokens: 4, cache_read_tokens: 3,
      cache_write_tokens: 0, cost_usd_ticks: 0, uncosted_input_tokens: 12,
      uncosted_output_tokens: 4, uncosted_cache_read_tokens: 3,
      uncosted_cache_write_tokens: 0 };
    const calls = mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW()] } },
      'GET /api/runtimes/1/usage': { body: [{ runtime_id: '1', date: '2026-11-28',
        provider: 'cli', model: 'headless', ...tokenFields }] },
      'GET /api/runtimes/1/usage/by-agent': { body: [{ agent_id: '23', provider: 'cli',
        model: 'headless', task_count: 1, ...tokenFields }] },
      'GET /api/runtimes/1/usage/by-hour': { body: [{ hour: 8, model: 'headless',
        task_count: 1, ...tokenFields }] },
    });
    render(<Runtimes />);
    fireEvent.click(await screen.findByRole('button', { name: '查看ws hermes用量' }));
    const detail = await screen.findByRole('region', { name: '运行时用量详情' });
    await waitFor(() => expect(within(detail).getByText('2026-11-28')).toBeInTheDocument());
    expect(within(detail).getAllByText('未计价 token').length).toBeGreaterThan(0);
    expect(calls.filter((call) => call.url.startsWith('/api/runtimes/1/usage')).length).toBe(3);
    fireEvent.click(within(detail).getByRole('tab', { name: '按 Agent' }));
    expect(within(detail).getByText('Agent #23')).toBeInTheDocument();
    fireEvent.click(within(detail).getByRole('tab', { name: '按小时' }));
    expect(within(detail).getByText('08:00')).toBeInTheDocument();
    fireEvent.change(within(detail).getByLabelText('用量时间范围'), { target: { value: '7' } });
    await waitFor(() => expect(calls.some((call) => call.url.includes('days=7'))).toBe(true));
  });

  it('普通成员只请求运行时注册表，不加载全局会话观测', async () => {
    const calls: string[] = [];
    const pending: Array<{ url: string; resolve: (response: Response) => void }> = [];
    vi.stubGlobal('fetch', vi.fn((url: string) => new Promise<Response>((resolve) => {
      calls.push(url);
      pending.push({ url, resolve });
    })));
    useAuth.setState({ isAdmin: false });
    invalidateCache();
    render(<Runtimes />);
    await waitFor(() => expect(pending).toHaveLength(2));
    await act(async () => {
      for (const request of pending) {
        const body = request.url === '/api/runtimes'
          ? { runtimes: [ROW()] }
          : { executors: [] };
        const response: any = {
          ok: true, status: 200, headers: new Map(), json: async () => body,
          text: async () => JSON.stringify(body),
        };
        response.clone = () => response;
        request.resolve(response as Response);
      }
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(await screen.findByText(/ws · hermes/)).toBeInTheDocument();
    expect(calls.some((url) => url.startsWith('/api/runtimes'))).toBe(true);
    expect(screen.getByRole('region', { name: '执行环境 · 自动发现' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: '运行时会话' })).toBeNull();
    expect(useRuntimes.getState().registryLoading).toBe(false);
    expect(useRuntimes.getState().executorsLoading).toBe(false);
    expect(calls.some((url) => url.startsWith('/api/runtime/'))).toBe(false);
  });

  it('创建本机执行器后只在创建结果中展示一次性凭据', async () => {
    const calls = mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [] } },
      'GET /api/runtimes/executors': { body: { executors: [] } },
      'POST /api/runtimes/executors': { status: 201, body: {
        executor: { id: 'exec-1', name: '我的工作站', machine_id: 'afx-1', revoked: false },
        token: 'afex-once-secret',
      } },
    });
    invalidateCache();
    render(<Runtimes />);
    fireEvent.change(await screen.findByLabelText('执行器名称'), { target: { value: '我的工作站' } });
    fireEvent.click(screen.getByRole('button', { name: '注册本机执行器' }));
    await screen.findByText(/afex-once-secret/);
    expect(calls.find((c) => c.method === 'POST' && c.url === '/api/runtimes/executors')?.body)
      .toEqual({ name: '我的工作站' });
    expect(screen.getByText(/远程任务执行尚未就绪/)).toBeInTheDocument();
  });

  it('无记录 → 空态给出启动 daemon 的下一步', async () => {
    mockApi({ ...BASE, 'GET /api/runtimes': { body: { runtimes: [] } } });
    invalidateCache();
    render(<Runtimes />);
    await waitFor(() => expect(screen.getByText(/还没有运行时上报/)).toBeInTheDocument());
    expect(screen.getByRole('region', { name: '执行环境 · 自动发现' })).toBeInTheDocument();
  });

  it('daemon 上报 DSh/Codex 执行协议后显示任务派发已就绪', async () => {
    mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW({ cli: 'codex', task_execution_ready: true,
        executor_id: 'exec-1', executor_active: true, capabilities: ['task_execute_v1'] })] } },
    });
    invalidateCache();
    render(<Runtimes />);
    expect(await screen.findByText('远程任务执行已就绪')).toBeInTheDocument();
    expect(screen.getByText(/项目仓库隔离检出与 diff 审阅仍未接通/)).toBeInTheDocument();
  });

  it('在线行：机器·CLI / 协议族 / 状态 / 模型不可读 / 私有 / 绑定数', async () => {
    mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW({ models_error: '--list-models 不支持' })] } },
    });
    invalidateCache();
    render(<Runtimes />);
    await waitFor(() => expect(screen.getByText(/ws · hermes/)).toBeInTheDocument());
    expect(screen.getByText('stdio')).toBeInTheDocument();
    expect(screen.getByText(/● 在线/)).toBeInTheDocument();
    expect(screen.getByText(/不可读：--list-models 不支持/)).toBeInTheDocument();
    expect(screen.getByText(/私有 · 仅我/)).toBeInTheDocument();
    expect(screen.queryByText('公开 · 只共享路由权')).toBeNull();
  });

  it('模型目录可读时显示前两个并折叠 +N', async () => {
    mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW({ models: ['a', 'b', 'c'] })] } },
    });
    invalidateCache();
    render(<Runtimes />);
    await waitFor(() => expect(screen.getByText(/a · b \+1/)).toBeInTheDocument());
  });

  it('离线行显示绝对时间且不隐藏记录', async () => {
    const old = new Date(Date.now() - 600_000).toISOString();
    mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW({ status: 'offline', last_seen: old })] } },
    });
    invalidateCache();
    render(<Runtimes />);
    await waitFor(() => expect(screen.getByText(/○ 离线/)).toBeInTheDocument());
    expect(screen.getByText(/ws · hermes/)).toBeInTheDocument();
  });

  it('非 owner 只读：不渲染可见性按钮', async () => {
    mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW({ mine: false, visibility: 'public' })] } },
    });
    invalidateCache();
    render(<Runtimes />);
    await waitFor(() => expect(screen.getByText(/ws · hermes/)).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: '置为公开' })).toBeNull();
    expect(screen.queryByRole('button', { name: '收回私有' })).toBeNull();
  });

  it('owner 点「置为公开」→ PUT {public:true} 并刷新注册表', async () => {
    const calls = mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW()] } },
      'PUT /api/runtimes/1/visibility': { body: { ok: true, visibility: 'public' } },
    });
    invalidateCache();
    render(<Runtimes />);
    const btn = await screen.findByRole('button', { name: '置为公开' });
    fireEvent.click(btn);
    await waitFor(() => {
      const put = calls.find(c => c.method === 'PUT');
      expect(put?.url).toBe('/api/runtimes/1/visibility');
      expect(put?.body).toEqual({ public: true });
    });
    // 写后重读：GET 至少两次（初次 + 写后）
    await waitFor(() => expect(calls.filter(c => c.method === 'GET' && c.url === '/api/runtimes').length).toBeGreaterThanOrEqual(2));
  });

  it('owner 可在运行时列表重命名并选择整机范围', async () => {
    const calls = mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW()] } },
      'PATCH /api/runtimes/1': { body: { ok: true, custom_name: '开发机', updated: 1 } },
    });
    render(<Runtimes />);
    fireEvent.click(await screen.findByRole('button', { name: '重命名ws hermes' }));
    fireEvent.change(screen.getByLabelText('运行时新名称'), { target: { value: '开发机' } });
    fireEvent.click(screen.getByLabelText('应用到此机器的所有运行时'));
    fireEvent.click(screen.getByRole('button', { name: '保存名称' }));
    await waitFor(() => expect(calls.find((call) => call.method === 'PATCH')?.body)
      .toEqual({ custom_name: '开发机', apply_to_machine: true }));
    await waitFor(() => expect(calls.filter((call) => call.url === '/api/runtimes').length)
      .toBeGreaterThanOrEqual(2));
  });

  it('可见性失败时原样透传后端 detail', async () => {
    mockApi({
      ...BASE,
      'GET /api/runtimes': { body: { runtimes: [ROW()] } },
      'PUT /api/runtimes/1/visibility': { status: 404, body: { detail: '运行时不存在' } },
    });
    invalidateCache();
    render(<Runtimes />);
    fireEvent.click(await screen.findByRole('button', { name: '置为公开' }));
    await waitFor(() => expect(screen.getAllByRole('alert').some(e => e.textContent?.includes('运行时不存在'))).toBe(true));
  });
});

it('区分注册环境与导入日志，不把日志running当作实时执行', async () => {
  mockApi({ ...BASE,
    'GET /api/runtimes': {body:{runtimes:[ROW({cli:'claude'}),ROW({id:2,cli:'claude_code'})]}},
    'GET /api/runtimes/executors': {body:{executors:[]}},
    'GET /api/runtime/summary': {body:{sessions:2,total_output_tokens:12,has_instrumented:false}},
    'GET /api/runtime/sessions': {body:{sessions:[{session_id:'unknown',status:'running',runtime:'unknown'}]}},
  });
  render(<Runtimes />);
  expect(await screen.findByText('已注册环境 2 个 · 在线 2 个 · CLI 类型 1 种')).toBeTruthy();
  expect(screen.getByText('每条环境按机器 × CLI × 协议 × profile 注册；在线表示接入可用，不代表正在执行。')).toBeTruthy();
  expect(screen.getByText('日志标记：进行中（实时状态未知）')).toBeTruthy();
  expect(screen.getByText('导入日志 Token 合计')).toBeTruthy();
  expect(screen.queryByText('total_output_tokens')).toBeNull();
  expect(screen.queryByText('has_instrumented')).toBeNull();
  expect(screen.queryByText(/^running$/)).toBeNull();
});
