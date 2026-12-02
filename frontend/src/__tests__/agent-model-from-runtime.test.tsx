/**
 * AG：创建 Agent 不再选「模型 Provider / API Key」——运行时决定模型通道，模型目录由运行时上报。
 *
 * 口径（RULINGS 2026-10-15「Provider / Base URL / Agent 级 API Key 旧宇宙已裁撤」）：
 * - 表单里没有 Provider / API Key 字段，也没有任何密码框；
 * - 运行时可选项 = `GET /api/runtimes` 发现的运行时（离线置灰）；
 * - 模型可选项 = 该运行时上报的 `models`；`models_error` 非空要显式说「不可读」；
 * - 保存时请求体不带 model_provider / api_key（服务端按运行时推导）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import AgentDetail from '../pages/AgentDetail';
import { useRuntimes } from '../stores/runtimes';
import { invalidateCache } from '../utils/requestDedup';

const RT = (over: Partial<any> = {}) => ({
  id: 1, machine_id: 'ubntu#39f1c6c6', machine_name: 'ubntu', cli: 'dsh',
  protocol_family: 'stdio', binary_path: 'node dsh', source_file: 'known',
  version: '0.1.3-alpha.2', models: ['local-anthropic/deepseek-flash'],
  models_error: '', capabilities: ['model_list'], status: 'online',
  last_seen: '2026-10-24T23:00:00Z', visibility: 'private', bound_agents: 0, mine: true,
  ...over,
});

function mockApi(routes: Record<string, { status?: number; body: any }>) {
  const calls: { url: string; method: string; body?: any }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: String(url), method, body });
    const exact = `${method} ${String(url)}`;
    const pathed = `${method} ${String(url).split('?')[0]}`;
    const hit = routes[exact] ?? routes[pathed] ?? { status: 404, body: { detail: `no mock ${pathed}` } };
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

const BASE_ROUTES = {
  'GET /api/workflows': { body: { workflows: [] } },
};

beforeEach(() => {
  invalidateCache();
  vi.clearAllMocks();
  useRuntimes.setState({ registry: [], registryLoading: false, registryError: null, agentOptions: [], agentOptionsLoaded: false });
});

describe('创建 Agent：模型相关字段的形态', () => {
  it('按精确远程运行时发现模型，强制刷新且不可用模型不进入下拉', async () => {
    const calls = mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': { body: { runtimes: [RT({ id: 31, cli: 'dsh', models: ['passive'], executor_id: 'exec-1' })] } },
      'GET /api/agent-runtime-options': { body: { runtimes: [RT({ id: 31, cli: 'dsh', models: ['passive'], executor_id: 'exec-1' })] } },
      'POST /api/runtimes/31/models': { body: {
        id: 'req-1', runtime_id: 31, status: 'completed', supported: true,
        models: [{ id: 'live', label: 'Live', default: true }],
        unavailable_models: [{ id: 'future', label: 'Future', reason: '升级 CLI' }],
      } },
    });
    render(<AgentDetail agent={{ id: 7, name: 'A', runtime: 'dsh', runtime_registry_id: 31 }}
      onBack={() => {}} onSave={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '设置' }));
    const select = await screen.findByLabelText('模型') as HTMLSelectElement;
    await waitFor(() => expect(Array.from(select.options).map((option) => option.value)).toContain('live'));
    expect(Array.from(select.options).map((option) => option.value)).not.toContain('future');
    expect(screen.getByText(/升级 CLI/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /刷新模型列表/ }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST' &&
      call.url === '/api/runtimes/31/models?force=true')).toBe(true));
  });

  it('DSh 模型选定后使用目录中的思考与服务档位', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': { body: { runtimes: [RT({ id: 31, cli: 'dsh', executor_id: 'exec-1' })] } },
      'GET /api/agent-runtime-options': { body: { runtimes: [RT({ id: 31, cli: 'dsh', executor_id: 'exec-1' })] } },
      'POST /api/runtimes/31/models': { body: {
        id: 'req-1', runtime_id: 31, status: 'completed', supported: true,
        models: [{ id: 'gpt-live', label: 'GPT Live', default: true,
          thinking: { supported: ['low', 'high', 'ultra'], default: 'low' },
          service_tiers: ['priority'] }], unavailable_models: [],
      } },
    });
    render(<AgentDetail agent={{ id: 7, name: 'A', runtime: 'dsh', runtime_registry_id: 31 }}
      onBack={() => {}} onSave={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '设置' }));
    const model = await screen.findByLabelText('模型') as HTMLSelectElement;
    await waitFor(() => expect(Array.from(model.options).map((option) => option.value)).toContain('gpt-live'));
    fireEvent.change(model, { target: { value: 'gpt-live' } });
    const thinking = screen.getByLabelText('thinking 档') as HTMLSelectElement;
    const tier = screen.getByLabelText('服务档') as HTMLSelectElement;
    await waitFor(() => expect(Array.from(thinking.options).map((option) => option.value)).toContain('ultra'));
    expect(Array.from(thinking.options).map((option) => option.value)).not.toContain('medium');
    expect(Array.from(tier.options).map((option) => option.value)).toContain('priority');
    expect(Array.from(tier.options).map((option) => option.value)).not.toContain('normal');
  });

  it('同一 DSh 有多台远程机器时不把第一台的被动目录当作当前模型', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': { body: { runtimes: [
        RT({ id: 31, cli: 'dsh', models: ['first-only'], executor_id: 'exec-1' }),
        RT({ id: 32, cli: 'dsh', models: ['second-only'], executor_id: 'exec-2' }),
      ] } },
      'GET /api/agent-runtime-options': { body: { runtimes: [
        RT({ id: 31, cli: 'dsh', models: ['first-only'], executor_id: 'exec-1' }),
        RT({ id: 32, cli: 'dsh', models: ['second-only'], executor_id: 'exec-2' }),
      ] } },
    });
    render(<AgentDetail agent={{ id: 7, name: 'A', runtime: 'dsh' }} onBack={() => {}} onSave={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '设置' }));
    const select = await screen.findByLabelText('模型') as HTMLSelectElement;
    await waitFor(() => expect(screen.getByText(/选择具体任务执行器或工作区运行时配置/)).toBeTruthy());
    expect(Array.from(select.options).map((option) => option.value)).not.toContain('first-only');
    expect(Array.from(select.options).map((option) => option.value)).not.toContain('second-only');
  });

  it('新建 Agent 只提供 Hermes/DSh 并优先选择 DSh', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': {
        body: { runtimes: [
          RT({ id: 3, cli: 'ollama', machine_name: '本机 Ollama', models: ['qwen3'] }),
          RT({ id: 4, cli: 'codex', machine_name: '平台本机', models: [], source: 'local_provider' }),
          RT({ id: 5, cli: 'dsh', machine_name: '平台本机', models: [], source: 'local_provider' }),
          RT({ id: 6, cli: 'hermes', machine_name: '平台本机', models: [], source: 'local_provider' }),
        ] },
      },
      'GET /api/agent-runtime-options': { body: { runtimes: [] } },
    });
    render(<AgentDetail agent={{ name: '', description: '', runtime: 'codex', model_name: 'gpt-6-luna' }} onBack={() => {}} onSave={() => {}} />);
    fireEvent.click(await screen.findByRole('button', { name: '设置' }));
    const runtimeSelect = await screen.findByLabelText('运行时') as HTMLSelectElement;
    await waitFor(() => expect(runtimeSelect.value).toBe('dsh'));
    expect(Array.from(runtimeSelect.options).map((option) => option.value)).toContain('hermes');
    expect(Array.from(runtimeSelect.options).map((option) => option.value)).not.toContain('codex');
    expect(Array.from(runtimeSelect.options).map((option) => option.value)).not.toContain('ollama');
  });

  it('本机已安装但没有 daemon 注册的 DSh 仍可在 Agent 表单选择', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': { body: { runtimes: [] } },
      'GET /api/agent-runtime-options': {
        body: { runtimes: [RT({ source: 'local_provider', machine_name: '平台本机', models: [] })] },
      },
    });
    render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    const select = await screen.findByLabelText('运行时') as HTMLSelectElement;
    await waitFor(() => expect(Array.from(select.options).some((option) => option.value === 'dsh')).toBe(true));
    const local = Array.from(select.options).find((option) => option.value === 'dsh');
    expect(local?.disabled).toBe(false);
    expect(local?.textContent).toContain('本机 CLI');
    expect(local?.textContent).toContain('登录态未检测');
  });

  it('已有 Agent 只能保留 Hermes/DSh 运行时', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': { body: { runtimes: [] } },
      'GET /api/agent-runtime-options': {
        body: { runtimes: [RT({ cli: 'hermes', machine_name: '平台本机', models: [],
          source: 'local_provider', display_name: 'Hermes' })] },
      },
    });
    render(<AgentDetail agent={{ id: 8, name: 'Legacy', runtime: 'hermes' }} onBack={() => {}} onSave={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: '设置' }));
    const select = await screen.findByLabelText('运行时') as HTMLSelectElement;
    const hermes = await waitFor(() => Array.from(select.options).find((option) => option.value === 'hermes'));
    expect(hermes?.disabled).toBe(false);
    expect(hermes?.textContent).toContain('Hermes');
    expect(Array.from(select.options).map(option => option.value)).not.toContain('codex');
  });

  // AG-01：Provider / API Key 两个字段彻底消失，且没有任何密码输入框
  it('AG-01 表单不再出现「模型 Provider」「API Key」，也没有密码框', async () => {
    mockApi({ ...BASE_ROUTES, 'GET /api/runtimes': { body: { runtimes: [RT()] } } });
    const { container } = render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    await waitFor(() => expect(screen.getByRole('region', { name: /运行时 \+ 模型/ })).toBeTruthy());
    expect(screen.queryByText('模型 Provider')).toBeNull();
    expect(screen.queryByText('API Key')).toBeNull();
    expect(container.querySelectorAll('input[type="password"]').length).toBe(0);
  });

  // AG-02：运行时可选项来自 /api/runtimes；离线运行时置灰不可选
  it('AG-02 运行时选项来自运行时发现，离线项禁用', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': {
        body: { runtimes: [RT(), RT({ id: 2, cli: 'hermes', status: 'offline', models: [] })] },
      },
    });
    render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    const select = await screen.findByLabelText('运行时') as HTMLSelectElement;
    await waitFor(() => expect(select.querySelectorAll('option').length).toBeGreaterThanOrEqual(2));
    const dsh = Array.from(select.options).find((o) => o.value === 'dsh');
    const hermes = Array.from(select.options).find((o) => o.value === 'hermes');
    expect(dsh?.disabled).toBe(false);
    expect(hermes?.disabled).toBe(true);
    expect(hermes?.textContent).toContain('离线');
  });

  // AG-03：模型可选项 = 该运行时上报的 models（不再手填模型名）
  it('AG-03 模型下拉选项来自运行时上报的模型目录', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': {
        body: { runtimes: [RT({ models: ['local-anthropic/deepseek-flash', 'local-anthropic/deepseek-reasoner'] })] },
      },
    });
    render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    const modelSelect = await screen.findByLabelText('模型') as HTMLSelectElement;
    await waitFor(() => expect(modelSelect.disabled).toBe(false));
    const values = Array.from(modelSelect.options).map((o) => o.value);
    expect(values).toContain('local-anthropic/deepseek-flash');
    expect(values).toContain('local-anthropic/deepseek-reasoner');
    expect(values).toContain('');   // 留空 = 用运行时自身默认
  });

  // AG-04：目录不可读 ≠ 没有模型 —— 必须显式说不可读，并把选择器降级为「留空」
  it('AG-04 目录不可读时显式提示，且模型选择器不可选', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': {
        body: { runtimes: [RT({ models: [], models_error: "error: --profile <name> is required" })] },
      },
    });
    render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    await waitFor(() => expect(screen.getByText(/模型目录不可读/)).toBeTruthy());
    expect(screen.getByText(/--profile/)).toBeTruthy();
    expect((screen.getByLabelText('模型') as HTMLSelectElement).disabled).toBe(true);
  });

  // AG-05：一个运行时都没发现 → 空态要给出可执行的下一步
  it('AG-05 没有发现任何运行时给出空态提示', async () => {
    mockApi({ ...BASE_ROUTES, 'GET /api/runtimes': { body: { runtimes: [] } } });
    render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    await waitFor(() => expect(screen.getByText(/没有发现可用的 DSh 或 Hermes/)).toBeTruthy());
  });

  // AG-06：切换运行时 → 旧模型不在新目录里就清空（不存一个跑不动的模型）
  it('AG-06 切换运行时后旧模型失效需重选', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': {
        body: {
          runtimes: [
            RT({ id: 1, cli: 'dsh', models: ['local-anthropic/deepseek-flash'] }),
            RT({ id: 2, cli: 'hermes', models: ['deepseek/deepseek-chat'] }),
          ],
        },
      },
    });
    render(<AgentDetail agent={{ id: 7, name: 'a', runtime: 'dsh', model_name: 'local-anthropic/deepseek-flash' }} onBack={() => {}} onSave={() => {}} />);
    // v26：既有 Agent 默认落「概览」，运行时/模型住在 设置→通用——先切过去
    fireEvent.click(screen.getByRole('button', { name: '设置' }));
    const runtimeSelect = await screen.findByLabelText('运行时') as HTMLSelectElement;
    await waitFor(() => expect(runtimeSelect.value).toBe('dsh'));
    expect((screen.getByLabelText('模型') as HTMLSelectElement).value).toBe('local-anthropic/deepseek-flash');
    fireEvent.change(runtimeSelect, { target: { value: 'hermes' } });
    await waitFor(() => expect((screen.getByLabelText('模型') as HTMLSelectElement).value).toBe(''));
  });

  // AG-07：保存的请求体里没有 model_provider / api_key，运行时 = 所选项，模型 = 所选项
  it('AG-07 保存载荷不带 model_provider / api_key', async () => {
    mockApi({
      ...BASE_ROUTES,
      'GET /api/runtimes': { body: { runtimes: [RT({ models: ['local-anthropic/deepseek-flash'] })] } },
    });
    const onSave = vi.fn();
    render(<AgentDetail agent={{ name: '审查助手', description: '' }} onBack={() => {}} onSave={onSave} />);
    const modelSelect = await screen.findByLabelText('模型') as HTMLSelectElement;
    await waitFor(() => expect(modelSelect.disabled).toBe(false));
    fireEvent.change(modelSelect, { target: { value: 'local-anthropic/deepseek-flash' } });
    fireEvent.click(screen.getByRole('button', { name: /保存/ }));
    await waitFor(() => expect(onSave).toHaveBeenCalled());
    const payload = onSave.mock.calls[0][0];
    expect(payload.runtime).toBe('dsh');
    expect(payload.model_name).toBe('local-anthropic/deepseek-flash');
    expect('model_provider' in payload).toBe(false);
    expect('api_key' in payload).toBe(false);
  });
});
