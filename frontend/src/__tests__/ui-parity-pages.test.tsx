/**
 * ui-parity 新增页族用例：执行隔离 / 对外集成 + 3 个规划原型页。
 *
 * 纪律：
 * - 有后端的页（isolation / integration）断言「真打端点 + 读真字段 + 错误文案透传」；
 * - 决策模型登记与路由绑定使用真实后端端点；微调和环境参谋按实际后端能力验证。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import Isolation from '../pages/Isolation';
import Integration from '../pages/Integration';
import DecisionModels from '../pages/DecisionModels';
import Finetune from '../pages/Finetune';
import EnvAdvisor from '../pages/EnvAdvisor';
import { invalidateCache } from '../utils/requestDedup';
import { useAuth } from '../stores/auth';

function mockApi(routes: Record<string, { status?: number; body: any; headers?: Record<string, string> }>) {
  const calls: { url: string; method: string; body?: any }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: String(url), method, body });
    const pathed = `${method} ${String(url).split('?')[0]}`;
    const hit = routes[pathed] ?? { status: 404, body: { detail: `no mock ${pathed}` } };
    const res: any = {
      ok: (hit.status ?? 200) < 400, status: hit.status ?? 200,
      headers: new Map(Object.entries(hit.headers || {})),
      json: async () => hit.body, text: async () => JSON.stringify(hit.body),
    };
    res.clone = () => res;
    return res as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

beforeEach(() => {
  invalidateCache(); vi.clearAllMocks();
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any });
});

describe('执行隔离（真数据）', () => {
  const CONTRACT = {
    tiers: ['inproc', 'process', 'container', 'microvm', 'remote'],
    available: ['inproc'],
    egress_enforced_tiers: [],
    defaults: { tier: 'inproc', ttl_seconds: 300, retain: false, egress_allowlist: [] },
    notes: ['inproc = 同进程调用，没有网络围栏'],
  };

  it('渲染档位：只有 inproc 可用，其余标「未实现（选即失败）」', async () => {
    mockApi({ 'GET /api/runtime/execution-contract': { body: CONTRACT } });
    render(<Isolation />);
    await waitFor(() => expect(screen.getByLabelText('隔离档位')).toBeInTheDocument());
    expect(screen.getAllByText(/T0 · 平台进程内/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/未实现（选即失败）/).length).toBe(4);
    expect(screen.getByText('TTL 300s')).toBeInTheDocument();
    expect(screen.getByText(/没有网络围栏/)).toBeInTheDocument();
  });

  it('预检契约打 POST /validate，失败显示拒绝原因', async () => {
    const calls = mockApi({
      'GET /api/runtime/execution-contract': { body: CONTRACT },
      'POST /api/runtime/execution-contract/validate': { body: { ok: true, spec: { tier: 'inproc' } } },
    });
    render(<Isolation />);
    // 每个档位一行按钮：只有可用档可点（inproc 在第一行），未实现档 disabled
    await waitFor(() => expect(screen.getAllByText('预检契约').length).toBe(5));
    const btns = screen.getAllByText('预检契约').map((el) => el.closest('button') as HTMLButtonElement);
    expect(btns[0].disabled).toBe(false);
    expect(btns.slice(1).every((b) => b.disabled)).toBe(true);
    fireEvent.click(btns[0]);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/validate'))).toBe(true));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(/契约校验通过/));
  });
});

describe('对外集成（真数据）', () => {
  it('列出六通道；无配置显示「未启用」', async () => {
    mockApi({
      'GET /api/agents': { body: { agents: [{ id: 7, name: '巡检助手' }] } },
      'GET /api/agents/7/channels': { body: [{ id: 1, channel_type: 'feishu', status: 'bound', webhook_uuid: 'wh-1' }] },
      'GET /api/a2a/agents/7/card': { body: { name: '巡检助手', version: '0.1', skills: ['check'] } },
    });
    render(<Integration />);
    await waitFor(() => expect(screen.getByLabelText('消息渠道')).toBeInTheDocument());
    expect(screen.getByText('飞书')).toBeInTheDocument();
    expect(screen.getByText('钉钉')).toBeInTheDocument();
    expect(screen.getAllByText('未启用').length).toBe(5);   // 6 通道里 5 个没配
    expect(screen.getByText('wh-1')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('0.1')).toBeInTheDocument());
  });
});

describe('决策模型目录（P4 真后端）', () => {
  const MODEL = {
    id: 1, owner_id: 'alice', name: 'Jev-Style-Qwen3.5-2B', track: 'local', kind: 'Q4_K_M · 1.3GB',
    base_url: null, domain_id: null, api_key_configured: false,
    health: 'unprobed', latency_p95_ms: null, probe_latency_ms: 42,
    threshold: 0.6, escalated: 0, fallback: 0,
    bindings: [], enabled: true,
  };

  it('渲染模型并显示「未探测」；绑定默认全关', async () => {
    mockApi({
      'GET /api/decision-models': { body: { models: [MODEL] } },
      'GET /api/domains': { body: { domains: [{ id: 7, name: '研发域' }] } },
    });
    render(<DecisionModels />);
    await waitFor(() => expect(screen.getByText('Jev-Style-Qwen3.5-2B')).toBeInTheDocument());
    expect(screen.getByText('未探测')).toBeInTheDocument();
    expect(screen.getByText('最近探测耗时')).toBeInTheDocument();
    expect(screen.getByText('42ms')).toBeInTheDocument();
    expect(screen.getByText('基准 P95')).toBeInTheDocument();
    expect(screen.getByText('未测')).toBeInTheDocument();
    const box = screen.getByLabelText('Jev-Style-Qwen3.5-2B 路由决策') as HTMLInputElement;
    expect(box.checked).toBe(false);
    expect((screen.getByLabelText('Jev-Style-Qwen3.5-2B 置信阈值') as HTMLInputElement).value).toBe('0.6');
    expect(screen.getByLabelText('模型作用域')).toBeInTheDocument();
  });

  it('可编辑路由置信阈值并保存到服务端', async () => {
    const calls = mockApi({
      'GET /api/decision-models': { body: { models: [MODEL] } },
      'POST /api/decision-models/1/threshold': {
        body: { ok: true, model: { ...MODEL, threshold: 0.8 } },
      },
    });
    render(<DecisionModels />);
    const input = await screen.findByLabelText('Jev-Style-Qwen3.5-2B 置信阈值') as HTMLInputElement;
    fireEvent.change(input, { target: { value: '0.8' } });
    fireEvent.click(screen.getByLabelText('Jev-Style-Qwen3.5-2B 保存阈值'));
    await waitFor(() => {
      const post = calls.find((call) => call.method === 'POST'
        && call.url === '/api/decision-models/1/threshold');
      expect(post?.body).toEqual({ threshold: 0.8 });
    });
  });

  it('登记时提交域范围和模型密钥', async () => {
    const calls = mockApi({
      'GET /api/decision-models': { body: { models: [] } },
      'GET /api/domains': { body: { domains: [{ id: 7, name: '研发域' }] } },
      'POST /api/decision-models': { body: { ok: true, model: MODEL } },
    });
    render(<DecisionModels />);
    await screen.findByRole('option', { name: '研发域' });
    fireEvent.change(screen.getByLabelText('模型名称'), { target: { value: 'route-mini' } });
    fireEvent.change(screen.getByLabelText('模型 API 密钥'), { target: { value: 'secret-input' } });
    fireEvent.change(screen.getByLabelText('模型作用域'), { target: { value: '7' } });
    fireEvent.click(screen.getByText('登记模型'));
    await waitFor(() => {
      const post = calls.find((call) => call.method === 'POST' && call.url === '/api/decision-models');
      expect(post?.body).toMatchObject({ name: 'route-mini', domain_id: 7, api_key: 'secret-input' });
    });
  });

  it('打开绑定开关 → POST /bindings（真实端点）', async () => {
    const calls = mockApi({
      'GET /api/decision-models': { body: { models: [MODEL] } },
      'POST /api/decision-models/1/bindings': { body: { ok: true, model: MODEL } },
    });
    render(<DecisionModels />);
    await waitFor(() => expect(screen.getByLabelText('Jev-Style-Qwen3.5-2B 路由决策')).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText('Jev-Style-Qwen3.5-2B 路由决策'));
    await waitFor(() => {
      const post = calls.find((c) => c.url === '/api/decision-models/1/bindings');
      expect(post?.body).toEqual({ binding: 'route', enabled: true });
    });
  });

  it('重探缺少地址时显示模型不可用原因', async () => {
    mockApi({
      'GET /api/decision-models': { body: { models: [MODEL] } },
      'POST /api/decision-models/1/reprobe': {
        body: { ok: true, model: MODEL, health: 'degraded', detail: '请先配置模型调用地址' },
      },
    });
    render(<DecisionModels />);
    await waitFor(() => expect(screen.getByText('重探')).toBeInTheDocument());
    fireEvent.click(screen.getByText('重探'));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(/请先配置模型调用地址/));
  });

  it('在决策模型目录中展示版本并执行切产与回滚', async () => {
    const calls = mockApi({
      'GET /api/decision-models': { body: { models: [MODEL] } },
      'GET /api/decision-models/1/versions': { body: { versions: [
        { id: 31, source_batch_id: 9, kind: 'finetuned', model_name: 'router-v2', base_model: 'Qwen',
          fingerprint: 'abc123456789', metrics: { accuracy: 91, ece: 0.02 }, state: 'candidate' },
        { id: 30, source_batch_id: null, kind: 'baseline', model_name: 'router-v1', base_model: '',
          fingerprint: '', metrics: null, state: 'retired' },
      ] } },
      'POST /api/decision-models/1/versions/31/promote': { body: { ok: true } },
      'POST /api/decision-models/1/versions/30/rollback': { body: { ok: true } },
    });
    render(<DecisionModels />);
    expect(await screen.findByText(/router-v2/)).toBeInTheDocument();
    expect(screen.getByText(/数据 abc123456789/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '切为生产' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url.endsWith('/versions/31/promote'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '回滚到此版' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url.endsWith('/versions/30/rollback'))).toBe(true));
  });

  it('空列表给出「登记 ≠ 在用」的引导', async () => {
    mockApi({ 'GET /api/decision-models': { body: { models: [] } } });
    render(<DecisionModels />);
    await waitFor(() => expect(screen.getByText(/还没有登记模型/)).toBeInTheDocument());
    expect(screen.getByText(/绑定开关决定它是否真的参与路由/)).toBeInTheDocument();
    expect(screen.getByText(/低置信时尝试同域或用户级已绑定的云模型/)).toBeInTheDocument();
  });
});

describe('微调工厂（P4 真后端 · 门禁由服务端判定）', () => {
  const BATCH = (over: any = {}) => ({
    id: 1, domain_id: 3, task_name: 'dept-router-v3-ft', base_model: 'Qwen3.5-2B · LoRA r16',
    data_sessions: 412, data_memories: 88, fingerprint: 'a91f', engine: 'llama-factory',
    hw_ok: true, status: 'done', acc: 79.4, ece: 0.061, agree: 91,
    training_artifact_ready: true, evaluation_status: 'none', evaluation_error: null,
    evaluation_report: null, evaluated_at: null,
    gate_verdict: 'blocked', gate_reason: 'ECE 0.061 > 门槛 0.050 · 服务端拒绝（AC-C2）', ...over,
  });

  it('显示服务端真实微调预检，并在训练引擎缺失时说明阻塞原因', async () => {
    mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/domains': { body: { domains: [] } },
      'GET /api/decision-models/finetune/preflight': { body: { preflight: {
        platform: 'Linux', gpu_vram_gb: null, unified_memory_gb: null,
        hardware_ok: false, engine_available: false,
        prerequisites_met: false,
        reasons: [
          '本机训练需要 NVIDIA GPU 显存至少 8GB；当前未达到或无法读取',
          '未找到可执行的 LLaMA-Factory CLI；请自行安装并配置 PATH 或 AGENTFLOW_LLAMFACTORY_CLI',
        ],
        probe_timeout_seconds: 1,
      } } },
    });
    render(<Finetune />);

    expect(await screen.findByRole('region', { name: '本机训练预检' })).toBeInTheDocument();
    expect(screen.getByText(/需要 NVIDIA GPU 显存至少 8GB/)).toBeInTheDocument();
    expect(screen.getByText(/未找到可执行的 LLaMA-Factory CLI/)).toBeInTheDocument();
    expect(screen.getByText('当前不可启动本机训练')).toBeInTheDocument();
    expect(screen.getByText(/训练由本机 LLaMA-Factory 执行/)).toBeInTheDocument();
    expect(screen.getByText(/BoolQ 公开验证样例/)).toBeInTheDocument();
  });

  it('训练完成后排队真实基座与 LoRA 评测，不向浏览器暴露模型路径或指标输入', async () => {
    const calls = mockApi({
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/evaluation-sets': { body: { evaluation_sets: [
        { id: 17, domain_id: 3, name: '路由回放', cases_count: 2, frozen: true },
      ] } },
      'GET /api/decision-models/finetune/batches': { body: { batches: [BATCH({ status: 'trained', acc: null, ece: null, agree: null })] } },
      'POST /api/decision-models/finetune/batches/1/evaluate': {
        status: 202, body: { ok: true, batch: BATCH({ status: 'trained', evaluation_status: 'queued' }) },
      },
    });
    render(<Finetune />);
    fireEvent.click(await screen.findByLabelText(/路由回放/));
    const evaluate = await screen.findByRole('button', { name: '运行三指标评测' });
    fireEvent.click(evaluate);
    await waitFor(() => {
      const request = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/finetune/batches/1/evaluate'));
      expect(request).toBeTruthy();
      expect(request?.body).toEqual({ evaluation_set_ids: [17] });
    });
    expect(screen.queryByLabelText(/adapter|训练产物路径/i)).not.toBeInTheDocument();
  });

  it('只允许通过评测门槛的批次登记同域已部署版本', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [BATCH({
        status: 'evaluated', evaluation_status: 'completed', acc: 91, ece: 0.02, agree: 88,
        gate_verdict: 'promote', evaluation_report: { accuracy: 91, ece: 0.02 },
      })] } },
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models': { body: { models: [{
        id: 7, owner_id: 'alice', domain_id: 3, name: 'router-v1', health: 'healthy',
        base_url: 'http://127.0.0.1:9000/v1', enabled: true, bindings: ['route'],
      }] } },
      'GET /api/decision-models/7/versions': { body: { versions: [] } },
      'POST /api/decision-models/7/versions': { status: 201, body: { version: { id: 31 } } },
    });
    render(<Finetune />);
    fireEvent.change(await screen.findByLabelText('版本目标模型 1'), { target: { value: '7' } });
    expect(screen.getByLabelText('已部署模型名称 1')).toHaveValue('router-v1-ft-1');
    fireEvent.click(screen.getByRole('button', { name: '登记候选版本' }));
    await waitFor(() => {
      const request = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/decision-models/7/versions'));
      expect(request?.body).toEqual({ batch_id: 1, served_model_name: 'router-v1-ft-1' });
    });
  });

  it('候选版本切产与历史版本回滚调用服务端状态转换', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/decision-models': { body: { models: [{
        id: 7, owner_id: 'alice', domain_id: 3, name: 'router-v1', health: 'healthy',
        base_url: 'http://127.0.0.1:9000/v1', enabled: true, bindings: ['route'],
      }] } },
      'GET /api/decision-models/7/versions': { body: { versions: [
        { id: 31, decision_model_id: 7, source_batch_id: 1, kind: 'finetuned', model_name: 'router-v2',
          base_model: 'Qwen', recipe: {}, fingerprint: 'abc', metrics: { accuracy: 91, ece: 0.02 }, state: 'candidate' },
        { id: 30, decision_model_id: 7, source_batch_id: null, kind: 'baseline', model_name: 'router-v1',
          base_model: '', recipe: {}, fingerprint: '', metrics: null, state: 'retired' },
      ] } },
      'POST /api/decision-models/7/versions/31/promote': { body: { ok: true } },
      'POST /api/decision-models/7/versions/30/rollback': { body: { ok: true } },
    });
    render(<Finetune />);
    fireEvent.click(await screen.findByRole('button', { name: '切为生产' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url.endsWith('/versions/31/promote'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '回滚到此版' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url.endsWith('/versions/30/rollback'))).toBe(true));
  });

  it('创建个人补充评测集时发送结构化样例并刷新个人列表', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/preflight': { body: { preflight: null } },
      'GET /api/decision-models/finetune/evaluation-sets': { body: { evaluation_sets: [] } },
      'POST /api/decision-models/finetune/evaluation-sets': {
        status: 201, body: { evaluation_set: { id: 24, frozen: true } },
      },
    });
    render(<Finetune />);
    fireEvent.change(await screen.findByLabelText('评测集名称'), { target: { value: '自测样例' } });
    fireEvent.click(screen.getByRole('button', { name: '创建并冻结' }));
    await waitFor(() => {
      const request = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/finetune/evaluation-sets'));
      expect(request?.body.name).toBe('自测样例');
      expect(request?.body.domain_id).toBe(3);
      expect(request?.body.cases).toEqual([{
        id: 'case-1', prompt: 'Classify this review: excellent and thoughtful',
        options: { positive: 'Positive', negative: 'Negative' }, expected: 'positive',
      }]);
    });
  });

  it('从脱敏历史运行挑选样例并要求人工标注，旧模型预测不会自动成为金标', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/preflight': { body: { preflight: null } },
      'GET /api/decision-models/finetune/evaluation-sets': { body: { evaluation_sets: [] } },
      'GET /api/decision-models/finetune/evaluation-candidates': { body: { candidates: [{
        id: 'chat-42', source_message_id: 42, created_at: null, agent_name: '路由 Agent',
        prompt: '请帮我创建一个文件 [EMAIL]',
        options: { direct_answer: '直接回答', workspace_action: '工作区操作', scene_invocation: '场景调用' },
        model_label_hint: 'workspace_action', model_confidence_hint: 0.91,
      }], next_before_id: null, has_more: false } },
      'POST /api/decision-models/finetune/evaluation-sets': {
        status: 201, body: { evaluation_set: { id: 25, frozen: true } },
      },
      'POST /api/decision-models/finetune/training-labels': {
        status: 200, body: { ok: true, training_label: { id: 88 } },
      },
    });
    render(<Finetune />);
    fireEvent.click(await screen.findByRole('button', { name: '读取历史运行' }));
    expect(await screen.findByText('请帮我创建一个文件 [EMAIL]')).toBeInTheDocument();
    expect(screen.getByText(/旧模型提示：工作区操作/)).toBeInTheDocument();
    expect(screen.getByLabelText('历史样例 42 人工金标')).toHaveValue('');
    fireEvent.click(screen.getByLabelText('选择历史样例 42'));
    fireEvent.click(screen.getByRole('button', { name: '将已标注样例加入 JSON 草稿' }));
    expect(await screen.findByText(/每条历史样例都需要人工选择正确类别/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('历史样例 42 人工金标'), { target: { value: 'direct_answer' } });
    fireEvent.click(screen.getByRole('button', { name: '将已标注样例加入 JSON 草稿' }));
    expect((screen.getByLabelText('补充样例 JSON') as HTMLTextAreaElement).value)
      .toContain('history-message-42');
    fireEvent.change(screen.getByLabelText('评测集名称'), { target: { value: '历史回放' } });
    fireEvent.click(screen.getByRole('button', { name: '创建并冻结' }));
    await waitFor(() => {
      const request = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/finetune/evaluation-sets'));
      expect(request?.body.domain_id).toBe(3);
      expect(request?.body.cases).toContainEqual({
        id: 'history-message-42', prompt: '请帮我创建一个文件 [EMAIL]',
        options: { direct_answer: '直接回答', workspace_action: '工作区操作', scene_invocation: '场景调用' },
        expected: 'direct_answer',
      });
    });
    fireEvent.click(screen.getByLabelText('选择历史样例 42'));
    fireEvent.click(screen.getByRole('button', { name: '保存为决策训练标签' }));
    await waitFor(() => {
      const request = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/finetune/training-labels'));
      expect(request?.body).toEqual({ domain_id: 3, source_message_id: 42,
        intent_label: 'direct_answer' });
    });
  });

  it('让域拥有者显式绑定旧版未分域回放集，并把它纳入当前域评测', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/preflight': { body: { preflight: null } },
      'GET /api/decision-models/finetune/evaluation-sets': { body: { evaluation_sets: [
        { id: 27, domain_id: null, unbound: true, name: '旧版回放', cases_count: 4, frozen: true },
      ] } },
      'POST /api/decision-models/finetune/evaluation-sets/27/assign-domain': {
        body: { ok: true, evaluation_set: { id: 27, domain_id: 3, frozen: true } },
      },
    });
    render(<Finetune />);
    fireEvent.click(await screen.findByRole('button', { name: '绑定到当前域' }));
    await waitFor(() => {
      const request = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/finetune/evaluation-sets/27/assign-domain'));
      expect(request?.body).toEqual({ domain_id: 3 });
    });
  });

  it('仅在域授权和本机前置项满足时允许启动批次', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [BATCH({
        status: 'registered', acc: null, ece: null, agree: null, fingerprint: '',
      })] } },
      'GET /api/domains': { body: { domains: [{
        id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true,
      }] } },
      'GET /api/decision-models/finetune/preflight': { body: { preflight: {
        platform: 'Linux', gpu_vram_gb: 8, unified_memory_gb: null,
        hardware_ok: true, engine_available: true, prerequisites_met: true,
        reasons: [], probe_timeout_seconds: 1,
      } } },
      'POST /api/decision-models/finetune/batches/1/train': {
        status: 202, body: { ok: true, batch: BATCH({ status: 'queued' }) },
      },
    });
    render(<Finetune />);
    const start = await screen.findByRole('button', { name: '启动微调' });
    expect((start as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(start);
    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url.endsWith('/finetune/batches/1/train'))).toBe(true));
  });

  it('如实展示「禁止切产」与原因', async () => {
    mockApi({ 'GET /api/decision-models/finetune/batches': { body: { batches: [BATCH()] } } });
    render(<Finetune />);
    await waitFor(() => expect(screen.getByText('dept-router-v3-ft')).toBeInTheDocument());
    expect(screen.getByText('禁止晋级')).toBeInTheDocument();
    expect(screen.getByText(/ECE 0.061 > 门槛 0.050/)).toBeInTheDocument();
  });

  it('过评测门槛时不误报已接入生产切换', async () => {
    mockApi({ 'GET /api/decision-models/finetune/batches': { body: { batches: [BATCH({ id: 2, task_name: 'v4', acc: 83.1, ece: 0.023, gate_verdict: 'promote', gate_reason: '过门槛 · 血缘可回滚' })] } } });
    render(<Finetune />);
    await waitFor(() => expect(screen.getByText('评测门槛通过')).toBeInTheDocument());
    expect(screen.getByText(/过门槛/)).toBeInTheDocument();
  });

  it('评测报告分别展示公开 BoolQ 子集得分与固定集样本数', async () => {
    mockApi({ 'GET /api/decision-models/finetune/batches': { body: { batches: [BATCH({
      status: 'evaluated', acc: 86.8, ece: 0.04, agree: 83.2, gate_verdict: 'promote',
      evaluation_status: 'completed',
      evaluation_report: {
        public_benchmark_version: 'boolq-validation-64-v1', public_benchmark_sample_count: 64,
        public_benchmark_metrics: { accuracy: 87.5, ece: 0.03 }, sample_count: 76,
        smoke_sample_count: 12, dataset_fingerprint: 'abc123',
      },
    })] } } });
    render(<Finetune />);
    expect(await screen.findByText(/BoolQ 64 条（准确率 87.5%）/)).toBeInTheDocument();
    expect(screen.getByText(/固定集共 76 条/)).toBeInTheDocument();
  });

  it('登记批次不暴露可伪造的硬件/指标输入，只提交批次字段', async () => {
    const calls = mockApi({
      'GET /api/domains': { body: { domains: [{ id: 5, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'POST /api/decision-models/finetune/batches': { body: { ok: true, batch: BATCH({ acc: null, ece: null, gate_reason: '缺三指标自测' }) } },
    });
    render(<Finetune />);
    await waitFor(() => expect(screen.getByLabelText('任务名')).toBeInTheDocument());
    expect(screen.queryByLabelText('准确率')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('ECE')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('一致率')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('硬件预检通过')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('任务名'), { target: { value: 'new-ft' } });
    fireEvent.click(screen.getByText('登记批次'));
    await waitFor(() => {
      const post = calls.find((c) => c.method === 'POST');
      expect(post?.body?.task_name).toBe('new-ft');
      expect(post?.body?.hw_ok).toBeUndefined();
      expect(post?.body?.acc).toBeUndefined();
      expect(post?.body?.fingerprint).toBeUndefined();
      expect(post?.body?.domain_id).toBe(5);
    });
  });

  it('默认关闭域微调并要求域 Owner 显式开启后才允许登记', async () => {
    const calls = mockApi({
      'GET /api/domains': { body: { domains: [{ id: 9, name: '敏感域', owner_id: 'alice', finetune_enabled: false }] } },
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'PUT /api/domains/9/finetune-policy': { body: { domain_id: 9, enabled: true } },
      'POST /api/decision-models/finetune/batches': { body: { ok: true, batch: BATCH({ domain_id: 9 }) } },
    });
    render(<Finetune />);
    await waitFor(() => expect(screen.getByLabelText('训练数据域')).toBeInTheDocument());
    expect(screen.getAllByText(/默认关闭/).length).toBeGreaterThan(0);
    expect((screen.getByText('登记批次').closest('button') as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByText('开启该域微调'));
    await waitFor(() => expect(screen.getByText('该域微调已开启')).toBeInTheDocument());
    expect((screen.getByText('登记批次').closest('button') as HTMLButtonElement).disabled).toBe(false);
    fireEvent.change(screen.getByLabelText('任务名'), { target: { value: 'private-domain-ft' } });
    fireEvent.click(screen.getByText('登记批次'));
    await waitFor(() => expect(calls.find((call) => call.method === 'POST')?.body?.domain_id).toBe(9));
  });

  it('管理员查看他人域时不能替域 Owner 开关微调', async () => {
    useAuth.setState({ currentUser: { id: 'root', name: 'root', role: 'admin' } as any });
    mockApi({
      'GET /api/domains': { body: { domains: [{ id: 10, name: '他人域', owner_id: 'alice', finetune_enabled: false }] } },
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
    });
    render(<Finetune />);
    await waitFor(() => expect(screen.getByText('仅域拥有者可管理与登记')).toBeInTheDocument());
    expect(screen.queryByText('开启该域微调')).not.toBeInTheDocument();
    expect((screen.getByText('登记批次').closest('button') as HTMLButtonElement).disabled).toBe(true);
  });

  it('会话和记忆训练授权逐来源默认关闭，用户可单独授权', async () => {
    const calls = mockApi({
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/decision-models/finetune/sources': { body: {
        conversations: [{ source_type: 'conversation', source_id: 17, title: '部署脚本讨论',
          agent_name: '构建助手', sample_count: 2, allowed: false }],
        memories: [{ source_type: 'memory', source_id: 29, key: '部署规范',
          agent_name: '构建助手', memory_type: 'fact', allowed: false }],
      } },
      'POST /api/decision-models/finetune/consents': { body: { ok: true } },
    });
    render(<Finetune />);
    const conversationConsent = await screen.findByLabelText('允许用于训练：部署脚本讨论');
    const memoryConsent = screen.getByLabelText('允许用于训练：部署规范');
    expect((conversationConsent as HTMLInputElement).checked).toBe(false);
    expect((memoryConsent as HTMLInputElement).checked).toBe(false);
    fireEvent.click(conversationConsent);
    await waitFor(() => {
      const post = calls.find((call) => call.method === 'POST'
        && call.url.endsWith('/finetune/consents'));
      expect(post?.body).toEqual({ source_type: 'conversation', source_id: 17, allowed: true });
    });
  });
});

describe('环境参谋（P4 真后端）', () => {
  const ADVISOR = {
    profile: {
      platform: 'Linux 6.8', arch: 'x86_64', cpu_count: 8, mem_total_gb: 31.2, disk_free_gb: 120.5,
      accelerator: { cuda: false, metal: false, vulkan: false },
      note: '画像只读本机信息，默认不上传；平台零执行（命令可复制，不代跑）',
    },
    plans: [{
      layer: 'L2 · 跨平台稳妥', engine: 'llama.cpp', model: 'Qwen3.5-2B · Q8_0',
      ability: { inference: true, finetune: false }, disk_gb: 2.1,
      latency_hint: '~110ms', why: 'CPU 也能跑', steps: ['安装 llama.cpp'],
    }],
  };

  it('渲染画像与方案；「为什么」与「不代执行」都可见', async () => {
    mockApi({ 'GET /api/decision-models/advisor': { body: ADVISOR } });
    render(<EnvAdvisor />);
    await waitFor(() => expect(screen.getByText(/Linux 6.8/)).toBeInTheDocument());
    expect(screen.getAllByText(/默认不上传/).length).toBeGreaterThan(0);
    expect(screen.getByText('L2 · 跨平台稳妥')).toBeInTheDocument();
    expect(screen.getByText('CPU 也能跑')).toBeInTheDocument();
    expect(screen.getByLabelText('已确认 安装 llama.cpp')).toBeInTheDocument();
  });
});
