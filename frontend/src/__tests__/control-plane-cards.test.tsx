/**
 * Agent 管控面 · 另挂三块卡区（P3-4，原型 `control-plane.html` 6.3）
 *
 * 纪律：
 * - 断言打「页面上真有的文案与字段」，不锁组件结构；
 * - 数据必须来自接口（`/api/rsi/switches|surfaces`、`/api/control-plane/cluster`）——
 *   把接口返回值改掉、页面跟着变才算真接线；
 * - 后端没有的字段一律「未接入 / 该字段后端未提供」，**用例盯住这句话还在**，
 *   防后人偷偷塞演示数值；
 * - 写操作必须打对端点，失败时后端 `detail` 原样进 role=alert；
 * - 既有三层树（域 → 能力组 → Agent）与多标签归属不许退化。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import AgentControlPlane from '../pages/AgentControlPlane';
import { useControlPlane } from '../stores/controlPlane';
import { useAuth } from '../stores/auth';
import { useDomains } from '../stores/domains';
import { invalidateCache } from '../utils/requestDedup';
import { flushImmediateEffects } from './flush-immediate-effects';

// ── 夹具：全部照后端真实返回形状 ──────────────────────────

const CLUSTER = {
  instance_id: 'i-abc123',
  deploy_mode: 'localhost',
  lease_ttl_seconds: 90,
  leases: {
    'reconcile-loop': {
      name: 'reconcile-loop', owner: 'i-abc123:4242', active: true,
      expires_at: '2026-10-24T12:00:00', heartbeat_at: '2026-10-24T11:58:30',
    },
  },
  queue: { total: 4, leased: 1, by_label: { 'code-review': 3, python: 1 } },
  reconcile_backoff_rows: 2,
  process_local: ['OAuth 授权 state 与非重放缓存'],
  checked_at: '2026-10-24T11:58:40',
};

/** /api/rsi/switches 的真实形状（后端按 RSI_CATEGORIES 生成四行） */
const SWITCHES = {
  switches: [
    { category: 'memory', enabled: true, state: 'running', label: '自动体运行中', updated_by: 'admin', updated_at: '2026-10-24T08:00:00' },
    { category: 'skill', enabled: true, state: 'running', label: '自动体运行中', updated_by: 'admin', updated_at: '2026-10-24T08:00:00' },
    { category: 'orchestration', enabled: false, state: 'paused', label: '自动体已暂停', updated_by: 'li', updated_at: '2026-10-24T09:10:00' },
    { category: 'model', enabled: false, state: 'paused', label: '自动体已暂停', updated_by: 'li', updated_at: '2026-10-24T09:10:00' },
  ],
  categories: ['memory', 'skill', 'orchestration', 'model'],
};

/** /api/rsi/surfaces 的真实形状：v25 R25-2 起含 path_pattern / cap_bytes /
 *  structure_rules / exclusions（后端已落库并被 assert_editable 消费）；
 *  第二条留空以测「未配置」如实呈现。*/
const SURFACES = {
  surfaces: [
    { id: 1, name: 'skill', allow_edit: ['workspace/skills', 'agents/skills'], immutable: ['scripts/', 'hooks/'],
      path_pattern: 'workspace/skills/*', cap_bytes: 65536,
      structure_rules: ['*.md', { type: 'prefix', value: 'workspace/skills/' }], exclusions: ['drafts/*'],
      owner_id: 'admin', created_at: '2026-10-20T00:00:00' },
    { id: 2, name: 'memory', allow_edit: [], immutable: ['scripts/'], owner_id: 'admin', created_at: '2026-10-20T00:00:00' },
  ],
  immutable_prefixes: ['scripts/', 'plugins/', 'hooks/'],
};

const PROBES = [
  {
    agent_id: 1, agent_name: '审查 Agent · 标准', status: 'running', health: 'healthy',
    last_heartbeat: '2026-10-24T11:58:30', runtime: 'dsh', model_name: 'deepseek-chat',
    tokens_used: 1200, token_soft_limit: 1000, token_hard_limit: 4000, probes: [],
  },
];

const QUEUE = [
  {
    id: 1, task_id: 'task-3', label: 'code-review', domain_id: null, agent_id: null,
    status: 'queued', priority: 200, attempts: 0, enqueued_at: '2026-10-24T14:31:02',
    started_at: null, lease_owner: null, lease_expires_at: null, heartbeat_at: null,
  },
];

/** /api/control-plane/reconcile 返回的是 audit 行（不是 ReconcileEntry） */
const RECONCILE = [
  {
    timestamp: '2026-10-24T14:30:00', user_id: 'system', user_name: '调和循环',
    action: 'reconcile', target: 'agent-2', target_type: 'agent',
    detail: '探针连续 3 次失败 → 退避后自动重启 → 复探通过', ip: '127.0.0.1', result: 'success',
  },
];

const DOMAIN_AGENTS = [
  {
    id: 1, name: '审查 Agent · 标准', status: 'running', runtime: 'dsh',
    model_name: 'deepseek-chat', domain_id: null,
    model_config_json: { capabilities: ['code-review', 'python'] },
  },
  {
    id: 2, name: '汇总 Agent', status: 'running', runtime: 'claude',
    model_name: 'claude-opus-4.5', domain_id: null,
    model_config_json: {},
  },
];

function mockApi(routes: Record<string, { status?: number; body: any }>) {
  const calls: { url: string; method: string; body?: any }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: String(url), method, body });
    const raw = String(url);
    const pathed = `${method} ${raw.split('?')[0]}`;
    const hit = routes[`${method} ${raw}`] ?? routes[pathed]
      ?? { status: 404, body: { detail: `no mock ${pathed}` } };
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

/** 页面首屏要的全部 GET */
function baseRoutes(over: Record<string, { status?: number; body: any }> = {}) {
  return {
    'GET /api/control-plane/probes': { body: PROBES },
    'GET /api/control-plane/queue': { body: QUEUE },
    'GET /api/control-plane/reconcile': { body: RECONCILE },
    'GET /api/control-plane/cluster': { body: CLUSTER },
    'GET /api/rsi/switches': { body: SWITCHES },
    'GET /api/rsi/surfaces': { body: SURFACES },
    'GET /api/rsi/golden-sets': { body: { golden_sets: [] } },
    'GET /api/domains': { body: { domains: [{ id: 7, name: '生产域', agent_count: 1 }] } },
    'GET /api/agents': { body: { agents: DOMAIN_AGENTS } },
    'GET /api/domains/7/attribution-policy': { body: { policy: { accountable: 'originator' } } },
    ...over,
  };
}

/** RSI 卡（用 aria-label 定位到这一块，避免和别处的「未接入」串门） */
function rsiCard(): HTMLElement {
  fireEvent.click(screen.getByRole('tab', { name: '改进开关' }));
  return screen.getByLabelText('自动化改进（RSI 开关）');
}

beforeEach(() => {
  invalidateCache();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  useControlPlane.setState({
    probes: [], queue: [], reconcile: [], cluster: null, selectedAgent: null, loading: false,
    rsiSwitches: [], rsiSurfaces: [], rsiImmutablePrefixes: [],
    rsiError: null, rsiNotice: null, rsiLoading: false,
  });
  useDomains.setState({ domains: [], loading: false, autoRoute: {}, queueCounts: {} });
  useAuth.setState({ isAdmin: true });
});

// ── ① RSI 开关卡组 ────────────────────────────────────────
describe('① RSI 开关卡组', () => {
  it('普通成员只请求并展示自己 Agent 的状态，不加载全局控制面数据', async () => {
    useAuth.setState({ isAdmin: false });
    const calls = mockApi(baseRoutes());
    render(<AgentControlPlane />);

    expect(await screen.findByRole('tab', { name: 'Agent 状态' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: '调度队列' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: '隔离域' })).not.toBeInTheDocument();
    await waitFor(() => expect(calls.some((call) => call.url.includes('/api/control-plane/probes'))).toBe(true));
    expect(calls.some((call) => /\/api\/control-plane\/(queue|cluster|reconcile)|\/api\/domains/.test(call.url))).toBe(false);
  });

  it('四类目开关与总闸可见，类目标签随接口返回（不是写死的常量）', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByRole('table', { name: 'RSI 四类产物开关' })).toBeInTheDocument());

    const table = within(card).getByRole('table', { name: 'RSI 四类产物开关' });
    const heads = within(table).getAllByRole('columnheader').map((th) => (th.textContent || '').trim());
    expect(heads).toEqual(['产物类', '开关', '状态', '最近更新']);

    // 四类产物 = 白名单本体，名字来自接口
    for (const label of ['知识记忆', '技能', '编排配置', '决策微模型权重']) {
      expect(within(table).getByText(label)).toBeInTheDocument();
    }
    expect(card).not.toHaveTextContent(/禁改区成文|永久出白名单|R16|状态转换层|规划态|演示数值|surface_manifests|IMMUTABLE_PREFIXES/);
    expect(within(card).getByText('自动改进')).toBeVisible();
    expect(within(card).getByText(/部分停用（2 关 \/ 2 开）/)).toBeInTheDocument();   // 总闸态由接口派生
  });

  it('全局停用时类目保留开关设置，但不得显示仍在运行', async () => {
    mockApi(baseRoutes({ 'GET /api/rsi/switches': { body: {
      switches: [{ category: 'global', enabled: false }, { category: 'skill', enabled: true, label: '自动体运行中' }],
      categories: ['skill'],
    } } }));
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByText('全局已暂停')).toBeVisible());
    expect(within(card).getByLabelText('停用「技能」自动改进')).toBeVisible();
    expect(within(card).queryByText('运行中')).toBeNull();
    expect(card).not.toHaveTextContent('自动体运行中');
  });

  it('SurfaceSpec 四列齐全：v25 R25-2 起声明结构真值来自接口，未配置项如实标「—（未配置）」', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByRole('table', { name: '可改面声明（SurfaceSpec 四列）' })).toBeInTheDocument());

    const table = within(card).getByRole('table', { name: '可改面声明（SurfaceSpec 四列）' });
    const heads = within(table).getAllByRole('columnheader').map((th) => (th.textContent || '').trim());
    expect(heads).toEqual(['产物类', '可写路径模式', '体量上限', '结构规则', '显式排除']);

    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(2);
    // ① 可写路径模式：声明了 path_pattern 优先画声明
    expect(rows[0].children[1].textContent).toContain('workspace/skills/*');
    // ② 体量上限 / ③ 结构规则：v25 已落真值（不再是「后端未提供」）
    expect(rows[0].children[2].textContent).toContain('65536');
    expect(rows[0].children[3].textContent).toContain('prefix');
    // ④ 显式排除：画 exclusions（不是永久禁改前缀）
    expect(rows[0].children[4].textContent).toContain('drafts/*');
    // 空白名单不等于「后端没提供」——如实说「空」
    expect(rows[1].children[1].textContent).toContain('空');
    // 未配置的声明项 = 「—（未配置）」（声明可选，不是后端缺列）
    expect(rows[1].children[2].textContent).toContain('未配置');
    expect(rows[1].children[3].textContent).toContain('未配置');
    // v25 页注口径翻案：不得再出现「该字段后端未提供」（结构列已接入）
    expect(table.textContent).not.toContain('该字段后端未提供');
  });

  it('停用类目：先二次确认，确认后 POST /api/rsi/switches/{category} 并落提示', async () => {
    const calls = mockApi(baseRoutes({
      'POST /api/rsi/switches/skill': { body: { ok: true, switch: { category: 'skill', enabled: false } } },
    }));
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByLabelText('停用「技能」自动改进')).toBeInTheDocument());

    fireEvent.click(within(card).getByLabelText('停用「技能」自动改进'));
    // 未确认前不许发写请求
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0);
    // D11：无原因不给提交（必填原因 = 人批动作留痕，状态转换层纪律）
    const confirmBtn = within(card).getByText('确认停用');
    expect(confirmBtn).toBeDisabled();
    fireEvent.change(within(card).getByLabelText('停用原因（必填）'),
                     { target: { value: '评测回流疑似污染' } });
    fireEvent.click(within(card).getByText('确认停用'));

    await waitFor(() => expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1));
    const post = calls.filter((c) => c.method === 'POST')[0];
    expect(post.url).toBe('/api/rsi/switches/skill');
    expect(post.body).toEqual({ enabled: false, reason: '评测回流疑似污染' });
    await waitFor(() => expect(within(card).getByRole('status'))
      .toHaveTextContent(/已暂停「技能」自动改进/));
    expect(within(card).getByRole('status')).not.toHaveTextContent(/审计记|转换层|存量在途/);
  });

  it('总闸 = global 真行：一键全停单发 /api/rsi/switches/global（v25 R25-7 落表）', async () => {
    // 带 global 行（enabled=true）→ 真行模式，全停只打一个端点，不再逐个类目
    const withGlobal = {
      'GET /api/rsi/switches': {
        body: {
          switches: [
            { category: 'global', enabled: true, state: 'running', label: '全局总闸：开（短路一切类目）', updated_by: 'root', updated_at: null },
            { category: 'memory', enabled: true, state: 'running', label: '自动体运行中', updated_by: 'admin', updated_at: '2026-10-24T08:00:00' },
            { category: 'skill', enabled: true, state: 'running', label: '自动体运行中', updated_by: 'admin', updated_at: '2026-10-24T08:00:00' },
            { category: 'orchestration', enabled: true, state: 'running', label: '自动体运行中', updated_by: 'admin', updated_at: '2026-10-24T08:00:00' },
            { category: 'model', enabled: true, state: 'running', label: '自动体运行中', updated_by: 'admin', updated_at: '2026-10-24T08:00:00' },
          ],
          categories: ['memory', 'skill', 'orchestration', 'model'],
        },
      },
    };
    const calls = mockApi({
      ...baseRoutes(), ...withGlobal,
      'POST /api/rsi/switches/global': { body: { ok: true, switch: { category: 'global', enabled: false } } },
    });
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByLabelText('总闸 · 一键全停')).toBeInTheDocument());

    fireEvent.click(within(card).getByLabelText('总闸 · 一键全停'));
    fireEvent.change(within(card).getByLabelText('停用原因（必填）'),
                     { target: { value: '发布窗口冻结自动体' } });
    fireEvent.click(within(card).getByText('确认停用'));

    await waitFor(() => expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1));
    const post = calls.filter((c) => c.method === 'POST')[0];
    expect(post.url).toBe('/api/rsi/switches/global');   // 真行：一个端点，不逐个类目
    expect(post.body).toEqual({ enabled: false, reason: '发布窗口冻结自动体' });
    await waitFor(() => expect(within(card).getByRole('status')).toHaveTextContent(/总闸已停用/));
  });

  it('旧后端无 global 行时总闸如实回退为逐类目聚合（不假装是新后端）', async () => {
    // baseRoutes 的 SWITCHES 无 global 行 → 派生总闸；全停按四类逐个打既有端点
    const calls = mockApi(baseRoutes({
      'POST /api/rsi/switches/memory': { body: { ok: true } },
      'POST /api/rsi/switches/skill': { body: { ok: true } },
      'POST /api/rsi/switches/orchestration': { body: { ok: true } },
      'POST /api/rsi/switches/model': { body: { ok: true } },
    }));
    render(<AgentControlPlane />);
    const card = rsiCard();
    // 无 global 行、部分停用 → 派生总闸文案含「派生 ·」前缀，且无「短路一切类目」
    await waitFor(() => expect(within(card).getByText(/部分停用/)).toBeInTheDocument());
    // 恢复按钮（部分停用态下 masterOn=false → 只显「总闸 · 恢复」）
    const restore = within(card).getByText('总闸 · 恢复');
    expect(restore).toBeInTheDocument();
    fireEvent.click(restore);
    // 恢复不需要原因；派生模式逐个类目打既有端点（enabled=true）
    await waitFor(() => expect(calls.filter((c) => c.method === 'POST').length).toBeGreaterThanOrEqual(1));
    const urls = calls.filter((c) => c.method === 'POST').map((c) => c.url);
    expect(urls.every((u) => /\/api\/rsi\/switches\/(memory|skill|orchestration|model)$/.test(u))).toBe(true);
    expect(urls).not.toContain('/api/rsi/switches/global');
  });

  it('写失败：后端 detail 原样出现在 role=alert 里（不改写成成功）', async () => {
    mockApi(baseRoutes({
      'POST /api/rsi/switches/skill': { status: 403, body: { detail: '只有管理员可以暂停/恢复自动体' } },
    }));
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByLabelText('停用「技能」自动改进')).toBeInTheDocument());

    fireEvent.click(within(card).getByLabelText('停用「技能」自动改进'));
    // D11：先证实「无原因不给提交」，填因后再提交
    expect(within(card).getByText('确认停用')).toBeDisabled();
    fireEvent.change(within(card).getByLabelText('停用原因（必填）'),
                     { target: { value: '权限演练' } });
    fireEvent.click(within(card).getByText('确认停用'));

    await waitFor(() => expect(within(card).getByRole('alert'))
      .toHaveTextContent('只有管理员可以暂停/恢复自动体'));
  });

  it('可改面读取失败时 detail 透传，且两列仍如实标未接入', async () => {
    mockApi(baseRoutes({
      'GET /api/rsi/surfaces': { status: 403, body: { detail: '需要管理员查看可改面声明' } },
    }));
    render(<AgentControlPlane />);
    const card = rsiCard();
    await waitFor(() => expect(within(card).getByRole('alert'))
      .toHaveTextContent(/可改面读取失败：需要管理员查看可改面声明/));
    expect(within(card).getByText('暂无修改范围，自动改进不会写入。')).toBeVisible();
  });
});

// ── ② 调度底座卡组 ────────────────────────────────────────
describe('② 调度底座卡组', () => {
  it('展示接口调度事实，不展示研发说明或未实施政策承诺', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByRole('tab', { name: '调度配置' }));
    const card = screen.getByLabelText('调度底座');
    await waitFor(() => expect(within(card).getByText('i-abc123')).toBeVisible());
    expect(card).not.toHaveTextContent(/双通道坦白句|人话版|政策口径|R25|run_only|该字段后端未提供/);
    expect(within(card).getByText('调度概况')).toBeVisible();
  });

  it('副本事实是真数据：instance_id / 部署模式 / 队列深度 / 租约 TTL / 租约行', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByRole('tab', { name: '调度配置' }));
    const card = screen.getByLabelText('调度底座');
    await waitFor(() => expect(within(card).getByText('i-abc123')).toBeInTheDocument());
    expect(within(card).getByText('localhost')).toBeInTheDocument();
    expect(within(card).getByText(/4 条（执行中 1）/)).toBeInTheDocument();
    expect(within(card).getByText(/90 秒/)).toBeInTheDocument();
    const leaseTable = within(card).getByRole('table', { name: '循环租约' });
    expect(within(leaseTable).getByText('调和循环')).toBeInTheDocument();
    expect(within(leaseTable).getByText('i-abc123:4242')).toBeInTheDocument();
  });

  it('零队列和空租约是有效空态，不提供未接线的配置控件', async () => {
    mockApi(baseRoutes({ 'GET /api/control-plane/cluster': { body: {
      ...CLUSTER, leases: {}, queue: { total: 0, leased: 0, by_label: {} },
    } } }));
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByRole('tab', { name: '调度配置' }));
    const card = screen.getByLabelText('调度底座');
    await waitFor(() => expect(within(card).getByText('i-abc123')).toBeVisible());
    expect(within(card).getByText('0 条（执行中 0）')).toBeVisible();
    expect(within(card).getByText('暂无循环租约。')).toBeVisible();
    expect(within(card).queryByRole('alert')).toBeNull();
    expect(within(card).queryByRole('spinbutton')).toBeNull();
  });

  it('读不到 /cluster 时整块标未接入，不静默显示空数据', async () => {
    mockApi(baseRoutes({ 'GET /api/control-plane/cluster': { status: 500, body: { detail: '内部错误' } } }));
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByRole('tab', { name: '调度配置' }));
    const card = screen.getByLabelText('调度底座');
    await waitFor(() => expect(within(card).getByRole('alert'))
      .toHaveTextContent(/暂无调度信息/));
  });
});

// ── ③ 维护作业区 ──────────────────────────────────────────
describe('③ 管控页不展示未实现的维护作业占位页', () => {
  it('维护作业未实现时不显示入口，调和历史留在调和记录页', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    await flushImmediateEffects(globalThis.fetch as any);
    expect(screen.queryByRole('tab', { name: '维护作业' })).toBeNull();
    fireEvent.click(screen.getByRole('tab', { name: /调和记录/ }));
    expect(screen.getByRole('tabpanel', { name: /调和记录/ })).toBeVisible();
  });

  it('最近一次调和结果读真端点（/api/control-plane/reconcile）', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByRole('tab', { name: /调和记录/ }));
    const card = screen.getByRole('tabpanel', { name: /调和记录/ });
    await waitFor(() => expect(within(card).getByText(/探针连续 3 次失败 → 退避后自动重启 → 复探通过/)).toBeInTheDocument());
    expect(within(card).getByText('调和循环')).toBeInTheDocument();
  });

  it('没有调和记录时显示空态，不制造成功记录', async () => {
    mockApi(baseRoutes({ 'GET /api/control-plane/reconcile': { body: [] } }));
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByRole('tab', { name: /调和记录/ }));
    const card = screen.getByRole('tabpanel', { name: /调和记录/ });
    await waitFor(() => expect(within(card).getByText('暂无 Reconcile 日志')).toBeInTheDocument());
  });
});

// ── ④ 既有行为不退化 ──────────────────────────────────────
describe('④ 既有三层树不退化', () => {
  it('分页签支持方向键、Home和End，焦点与选中页保持一致', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    await flushImmediateEffects(globalThis.fetch as any);
    const tabs = screen.getAllByRole('tab');
    expect(tabs.filter((tab) => tab.tabIndex === 0)).toHaveLength(1);
    tabs[0].focus();
    fireEvent.keyDown(tabs[0], { key: 'ArrowRight' });
    expect(tabs[1]).toHaveFocus();
    expect(tabs[1]).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel', { name: /调度队列/ })).toBeVisible();
    fireEvent.keyDown(tabs[1], { key: 'End' });
    expect(tabs[tabs.length - 1]).toHaveFocus();
    fireEvent.keyDown(tabs[tabs.length - 1], { key: 'ArrowRight' });
    expect(tabs[0]).toHaveFocus();
    fireEvent.keyDown(tabs[0], { key: 'ArrowLeft' });
    expect(tabs[tabs.length - 1]).toHaveFocus();
    fireEvent.keyDown(tabs[tabs.length - 1], { key: 'Home' });
    expect(tabs[0]).toHaveFocus();
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
    expect(screen.getAllByRole('tabpanel')).toHaveLength(1);
  });

  it('域 → 能力组 → Agent：同一 Agent 多标签会同时出现在两个能力组里', async () => {
    mockApi(baseRoutes());
    render(<AgentControlPlane />);
    fireEvent.click(screen.getByText('隔离域'));
    const defaultDomain = await screen.findByText('默认域');
    fireEvent.click(defaultDomain);

    await waitFor(() => expect(screen.getByText('📦 code-review')).toBeInTheDocument());
    expect(screen.getByText('📦 python')).toBeInTheDocument();     // 多标签 = 多层归属，不是重复渲染
    expect(screen.getByText('📦 未分类')).toBeInTheDocument();      // 无能力标签的 Agent 落此组
    // 展开两个能力组：同一 Agent 在两组里各出现一次（多层归属，不是重复渲染）
    fireEvent.click(screen.getByText('📦 code-review'));
    fireEvent.click(screen.getByText('📦 python'));
    await waitFor(() => expect(within(screen.getByRole('tabpanel', { name: '隔离域' })).getAllByText('审查 Agent · 标准')).toHaveLength(2));
    expect(within(screen.getByRole('tabpanel', { name: '隔离域' })).getAllByText('审查 Agent · 标准')[0]).toBeInTheDocument();
  });

  it('页面内不写页级 h1/h2（页名由壳层 .crumb 承担）', async () => {
    mockApi(baseRoutes());
    const { container } = render(<AgentControlPlane />);
    await waitFor(() => expect(screen.getByRole('tab', { name: '调和记录' })).toBeVisible());
    expect(container.querySelectorAll('h1, h2')).toHaveLength(0);
  });
});

it('探针守护如实说明HTTP条件与未接入的自动重启', async () => {
  mockApi(baseRoutes());
  render(<AgentControlPlane />);
  await flushImmediateEffects();
  expect(screen.getByText('仅探测已配置的 HTTP 健康端点；自动重启尚未接入')).toBeTruthy();
  expect(screen.queryByText('自动探测 Agent 存活并在超时后重启恢复')).toBeNull();
});

it('未接入的重启与重新调度操作禁用且不发请求', async () => {
  const calls=mockApi(baseRoutes());
  render(<AgentControlPlane />);
  fireEvent.click(await screen.findByText('审查 Agent · 标准'));
  const restart=await screen.findByRole('button',{name:'重启未接入'});
  const reschedule=screen.getByRole('button',{name:'重新调度未接入'});
  expect((restart as HTMLButtonElement).disabled).toBe(true);
  expect((reschedule as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(restart);fireEvent.click(reschedule);
  expect(calls.some(call=>call.method==='POST')).toBe(false);
});
