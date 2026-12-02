/**
 * 自动化中心九节（P3-1）用例：每节至少一条断言，含空态与写失败文案透传。
 *
 * 纪律：断言打的是「页面上真有的节与文案」，不是组件结构；写操作必须打对端点，
 * 失败时后端 `detail` 要原样出现在 role=alert 里（不许改写成「保存成功」）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import Automations from '../pages/Automations';
import { useAutomations } from '../stores/automations';
import { useProjects } from '../stores/projects';
import { invalidateCache } from '../utils/requestDedup';

// ── 夹具 ────────────────────────────────────────────────
const RUNBOOK = {
  goal: '部署完成后跑冒烟集并产出 pass/fail 摘要',
  background: 'v14 之后冒烟靠人手动点，夜间发布常漏',
  constraints: '只读环境；禁改代码、禁碰 prod 域',
  steps: '1) 取部署回执 2) 跑 12 项冒烟 3) 写摘要',
};

const FAILURE = {
  window_days: 7, completed: 4, failed: 47, skipped: 0, cancelled: 0,
  sample: 51, rate: 47 / 51, breaker_gate: true,
  breaker_rule: '近 7 天 ≥50 次完结且失败率 ≥90% → 自动暂停并通知创建者（止损非自愈）',
};

const SCHED_TRIGGER = {
  id: 22, kind: 'schedule', enabled: true, cron: '0 2 * * *', timezone: 'Asia/Shanghai',
  secret_preview: '', payload_limit: 65536, payload_limit_human: '65536 字节（64 KiB）',
  event_filter: [], created_at: null,
  next_runs: ['2026-09-24T02:00:00+08:00', '2026-09-25T02:00:00+08:00', '2026-09-26T02:00:00+08:00'],
  next_runs_note: null,
};

const HOOK_TRIGGER = {
  id: 21, kind: 'webhook', enabled: false, cron: '', timezone: 'Asia/Shanghai',
  secret_preview: 'af_wh_9f4c…e21', payload_limit: 65536,
  payload_limit_human: '65536 字节（64 KiB）',
  event_filter: [{ event: 'push', actions: ['opened'] }],
  webhook_path: '/api/webhooks/automations/af_wh_9f4c…e21', created_at: null,
};

const AUTO = (over: Record<string, any> = {}) => ({
  id: 1, name: '发布冒烟', runbook: RUNBOOK,
  owner_track: 'agent', owner_id_ref: 'agent-5', owner_ref_name: '汇总 Agent',
  exec_mode: 'run_only', status: 'enabled', enabled: true,
  breaker_open: false, breaker_reason: '', paused_reason: '', spec_version: 4,
  owner_id: 'alice', created_at: '2026-10-24T00:00:00', updated_at: '2026-10-24T00:00:00',
  permissions: {
    manage: { allowed: true, reason: null, detail: '创建者 + 平台管理员可编辑 / 启停 / 归档 / Rotate 触发器' },
    manage_access: { allowed: true, reason: null, detail: '只有拥有者或管理员可授权和撤销协作者' },
    run: { allowed: false, reason: 'breaker_open', detail: '失败率熔断已打开：修好后必须人点恢复（止损非自愈）' },
  },
  collaborators: [],
  failure_7d: FAILURE,
  trigger_summary: 'schedule 0 2 * * * Asia/Shanghai · webhook',
  trigger_count: 2, triggers: [],
  next_runs: SCHED_TRIGGER.next_runs, next_runs_trigger_id: 22,
  ...over,
});

const DETAIL = (over: Record<string, any> = {}) =>
  AUTO({ triggers: [HOOK_TRIGGER, SCHED_TRIGGER], ...over });

const RUN = {
  id: 130, trigger_id: 22, trigger_label: 'schedule#22', status: 'failed',
  summary: '12 项冒烟 3 项失败', error: 'exit 1', error_kind: 'work',
  spec_version: 4, task_id: 77, started_at: '2026-09-23T02:00:00', finished_at: '2026-09-23T02:03:00',
};

const DELIVERY = {
  id: 88, trigger_id: 21, external_id: 'gh-1', event: 'push.opened',
  payload_bytes: 812, status: 'accepted', response_code: 202, dedup_key: 'k-1',
  error: '', replayed_from: null, run_id: 131, replayable: true, replay_block_reason: null,
  received_at: '2026-09-23T02:00:00',
};

const META = { total: 1, enabled: 1, paused: 0, archived: 0, breaker_open: 0 };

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

/** v25 R25-4：规则版本账夹具（GET /api/automations/1/rule-versions 的真实形状） */
const RV = (v: number, over: Record<string, any> = {}) => ({
  id: 100 + v, automation_id: 1, version: v,
  spec: { exec_mode: 'run_only', runbook: { goal: `目标 v${v}` }, triggers: [`t${v}`] },
  reason: v === 1 ? '新增 run_only 触发器' : `第 ${v} 次改动`,
  created_by: 'alice', created_at: `2026-09-2${v}T00:00:00`, ...over,
});
const RULE_VERSIONS = [RV(1), RV(2), RV(3), RV(4)];

/** 常用 GET 路由：清单 + 详情 + 两级账本 + 规则版本账 */
function baseRoutes(over: Record<string, { status?: number; body: any }> = {}) {
  return {
    'GET /api/projects': { body: { projects: [
      { id: 31, name: 'Usable project', can_use: true },
      { id: 32, name: 'Public read only', can_use: false },
    ], total: 2 } },
    'GET /api/automations': {
      body: {
        automations: [AUTO()], meta: META,
        breaker_rule: FAILURE.breaker_rule, webhook_payload_limit: 65536,
      },
    },
    'GET /api/automations/1': { body: { automation: DETAIL() } },
    'GET /api/automations/1/runs': { body: { runs: [RUN], note: '第一级账本' } },
    'GET /api/automations/1/deliveries': { body: { deliveries: [DELIVERY], note: '第二级账本' } },
    'GET /api/automations/1/rule-versions': { body: { rule_versions: RULE_VERSIONS } },
    ...over,
  };
}

/** 打开页面并选中第一行（右侧分节全部依赖选中态） */
async function openAndSelect(tab: string = '配置', onOpenTask?: (id: number) => void) {
  render(<Automations onOpenTask={onOpenTask} />);
  await waitFor(() => expect(screen.getByText('发布冒烟')).toBeInTheDocument());
  fireEvent.click(screen.getByLabelText('选中 发布冒烟'));
  await waitFor(() => expect(screen.getByText(/② 三段构成/)).toBeInTheDocument());
  if (tab !== '配置') fireEvent.click(screen.getByRole('tab', { name: tab }));
}

beforeEach(() => {
  invalidateCache();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  useAutomations.setState({
    items: [], meta: { total: 0, enabled: 0, paused: 0, archived: 0, breaker_open: 0 },
    breakerRule: '', payloadLimit: 65536, selectedId: null, detail: null, triggers: [],
    runs: [], runsTotal: 0, runsPage: 1, deliveries: [], deliveriesTotal: 0, deliveriesPage: 1,
    ruleVersions: [], ruleVersionsError: null,
    error: null, loading: false, notice: null, secretOnce: null,
  });
  useProjects.setState({ projects: [], loading: false });
});

describe('自动化中心 ① 清单', () => {
  it('七列齐全：名称 / 负责人轨 / 触发器摘要 / 执行模式 / 状态 / 近 7d 失败率 / 操作', async () => {
    mockApi(baseRoutes());
    render(<Automations />);
    const table = await screen.findByRole('table', { name: '自动化规则清单' });
    const heads = within(table).getAllByRole('columnheader').map((th) => th.textContent);
    expect(heads).toEqual(['名称', '负责人轨', '触发器摘要', '执行模式', '状态', '近 7d 失败率', '操作']);
    expect(within(table).getByText('发布冒烟')).toBeInTheDocument();
    expect(within(table).getByText('92.2%')).toBeInTheDocument();   // 47/51 的真实派生
    expect(within(table).getByText(/47 败 \/ 51 完结/)).toBeInTheDocument();
    expect(within(table).getByText(/下次触发：/)).toBeInTheDocument();
    expect(within(table).getByText('派发执行任务')).toBeInTheDocument();
  });

  it('空态：没有自动化时给引导，且不渲染假数据', async () => {
    mockApi(baseRoutes({
      'GET /api/automations': { body: { automations: [], meta: META, breaker_rule: 'x', webhook_payload_limit: 65536 } },
    }));
    render(<Automations />);
    await waitFor(() => expect(screen.getByText(/还没有规则，选择「新建自动化」/)).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /新建自动化/ })).toBeInTheDocument();
  });
});

describe('自动化中心 ② 三段构成', () => {
  it('新建自动化可选择项目且只列出当前用户可使用的项目', async () => {
    const calls = mockApi(baseRoutes({
      'POST /api/automations': { body: { ok: true, automation: DETAIL({ project_id: 31 }) } },
    }));
    render(<Automations />);
    await screen.findByText('发布冒烟');
    fireEvent.click(screen.getByRole('button', { name: /新建自动化/ }));
    const project = await screen.findByLabelText('新建自动化项目');
    expect(within(project).getByRole('option', { name: 'Usable project' })).toBeInTheDocument();
    expect(within(project).queryByRole('option', { name: 'Public read only' })).not.toBeInTheDocument();
    fireEvent.change(project, { target: { value: '31' } });
    fireEvent.change(screen.getByLabelText('自动化名称'), { target: { value: '项目自动化' } });
    fireEvent.change(screen.getByLabelText('负责人引用'), { target: { value: '5' } });
    fireEvent.change(screen.getByLabelText('新建 Runbook 目标（做成什么 · 可判成败）'),
      { target: { value: '检查项目发布' } });
    fireEvent.click(screen.getByRole('button', { name: '创建自动化' }));

    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url === '/api/automations')).toBe(true));
    expect(calls.find((call) => call.method === 'POST' && call.url === '/api/automations')?.body.project_id)
      .toBe(31);
  });

  it('现有自动化单独保存项目关联，允许清除', async () => {
    const calls = mockApi(baseRoutes({
      'PUT /api/automations/1': { body: { ok: true, automation: DETAIL({ project_id: null }) } },
    }));
    await openAndSelect();
    const project = await screen.findByLabelText('自动化项目（编辑）');
    fireEvent.change(project, { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: '保存项目关联' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT'
      && call.url === '/api/automations/1')).toBe(true));
    const update = calls.find((call) => call.method === 'PUT' && call.url === '/api/automations/1');
    expect(update?.body).toEqual({ project_id: null });
  });

  it('Runbook 段只提交 runbook（不覆盖负责人与触发器）', async () => {
    const calls = mockApi(baseRoutes({
      'PUT /api/automations/1': { body: { ok: true, automation: DETAIL() } },
    }));
    await openAndSelect();
    const goal = screen.getByLabelText('Runbook 目标（做成什么 · 可判成败）');
    fireEvent.change(goal, { target: { value: '换成新目标' } });
    fireEvent.click(screen.getByText('保存 Runbook'));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const put = calls.find((c) => c.method === 'PUT')!;
    expect(Object.keys(put.body)).toEqual(['runbook']);
    expect(put.body.runbook.goal).toBe('换成新目标');
  });

  it('负责人段只提交负责人两字段', async () => {
    const calls = mockApi(baseRoutes({
      'PUT /api/automations/1': { body: { ok: true, automation: DETAIL() } },
    }));
    await openAndSelect();
    fireEvent.change(screen.getByLabelText('负责人引用（编辑）'), { target: { value: 'sq-1' } });
    fireEvent.click(screen.getByText('保存负责人'));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const put = calls.find((c) => c.method === 'PUT')!;
    expect(Object.keys(put.body).sort()).toEqual(['owner_id_ref', 'owner_track']);
    expect(put.body.owner_id_ref).toBe('sq-1');
  });

  it('写失败时后端 detail 原样出现在 alert 里', async () => {
    mockApi(baseRoutes({
      'PUT /api/automations/1': {
        status: 400, body: { detail: 'Runbook 目标不能为空：一句话说清要达成什么（可判成败）' },
      },
    }));
    await openAndSelect();
    fireEvent.click(screen.getByText('保存 Runbook'));
    await waitFor(() => expect(screen.getByRole('alert'))
      .toHaveTextContent('Runbook 目标不能为空：一句话说清要达成什么（可判成败）'));
  });
});

describe('自动化中心 ③ schedule 触发器', () => {
  it('Next runs 必显：未预览不给保存，预览后才可提交', async () => {
    const calls = mockApi(baseRoutes({
      'GET /api/automations/1/triggers/preview': {
        body: { cron: '30 8 * * 1-5', timezone: 'Asia/Shanghai',
                next_runs: ['2026-09-28T08:30:00+08:00', '2026-09-29T08:30:00+08:00', '2026-09-30T08:30:00+08:00'] },
      },
      'POST /api/automations/1/triggers': {
        body: { ok: true, trigger: SCHED_TRIGGER, secret: null, automation: DETAIL() },
      },
    }));
    await openAndSelect('触发器');

    const save = screen.getByText('保存 schedule');
    expect(save).toBeDisabled();                       // 不预览不给保存
    expect(screen.getByText(/Next runs 预览（必显）/)).toBeInTheDocument();

    fireEvent.click(screen.getByText('预览 Next runs'));
    await waitFor(() => expect(screen.getByText(/接下来 3 次：09-28 08:30/)).toBeInTheDocument());
    expect(save).not.toBeDisabled();

    fireEvent.click(save);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    const post = calls.find((c) => c.method === 'POST')!;
    expect(post.url).toBe('/api/automations/1/triggers');
    expect(post.body.kind).toBe('schedule');
    expect(post.body.cron).toBe('30 8 * * 1-5');
    expect(post.body.timezone).toBe('Asia/Shanghai');
  });

  it('展示既有 schedule 的 cron/时区/Next runs/token 遮蔽，且非法 cron 的 422 透传', async () => {
    mockApi(baseRoutes({
      'GET /api/automations/1/triggers/preview': {
        status: 422, body: { detail: 'cron 只能是 5 段（分 时 日 月 周）：本仓不支持秒位，最小粒度 1 分钟' },
      },
    }));
    await openAndSelect('触发器');
    const table = screen.getByRole('table', { name: 'schedule 触发器列表' });
    expect(within(table).getByText('0 2 * * *')).toBeInTheDocument();
    expect(within(table).getByText('Asia/Shanghai')).toBeInTheDocument();
    expect(within(table).getByText('09-24 02:00 · 09-25 02:00 · 09-26 02:00')).toBeInTheDocument();

    fireEvent.click(screen.getByText('预览 Next runs'));
    await waitFor(() => expect(screen.getAllByRole('alert').some((el) => /秒位/.test(el.textContent || ''))).toBe(true));
  });
});

describe('自动化中心 ④ webhook 触发器', () => {
  it('遮蔽 token / 载荷字节 / 六步推断 / 响应语义 都在页面上', async () => {
    mockApi(baseRoutes());
    await openAndSelect('触发器');
    const table = screen.getByRole('table', { name: 'webhook 触发器列表' });
    expect(within(table).getByText('af_wh_9f4c…e21')).toBeInTheDocument();
    expect(within(table).getByText('65536 字节（64 KiB）')).toBeInTheDocument();
    expect(within(table).getByText('push:opened')).toBeInTheDocument();

    expect(screen.getByText('X-GitHub-Event', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('X-Gitlab-Event', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('webhook.received', { exact: false })).toBeInTheDocument();

    const semantics = screen.getByRole('table', { name: 'webhook 响应语义' });
    expect(within(semantics).getByText(/ignored/)).toBeInTheDocument();
    expect(within(semantics).getByText(/duplicate/)).toBeInTheDocument();
    expect(within(semantics).getByText(/400 \/ 401 \/ 404 \/ 413/)).toBeInTheDocument();
  });

  it('Rotate 打端点并把一次性 URL 显示出来', async () => {
    const calls = mockApi(baseRoutes({
      'POST /api/automations/1/triggers/21/rotate': {
        body: {
          ok: true, trigger: { ...HOOK_TRIGGER, secret_preview: 'af_wh_1111…999' },
          secret: { token: 'af_wh_new', webhook_url: '/api/webhooks/automations/af_wh_new', note: 'token 写-only：明文只在本响应出现一次' },
          automation: DETAIL(),
        },
      },
    }));
    await openAndSelect('触发器');
    fireEvent.click(screen.getByLabelText('Rotate webhook af_wh_9f4c…e21'));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/automations/1/triggers/21/rotate')).toBe(true));
    await waitFor(() => expect(screen.getByText(/webhook URL（写-only · 只此一次）/, { exact: false }))
      .toBeInTheDocument());
  });
});

describe('自动化中心 ⑤ 执行模式', () => {
  it('两档取舍句写在选择器旁边，切换后提交 exec_mode', async () => {
    const calls = mockApi(baseRoutes({
      'PUT /api/automations/1': { body: { ok: true, automation: DETAIL({ exec_mode: 'create_issue' }) } },
    }));
    await openAndSelect('执行方式');
    expect(screen.getByText(/需要人持续跟进/)).toBeInTheDocument();
    expect(screen.getByText(/创建并派发一条 Agent 任务/)).toBeInTheDocument();
    expect(screen.getByText(/离线时任务保留在队列/)).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText('执行模式 create_issue'));
    fireEvent.click(screen.getByText('保存执行模式'));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ exec_mode: 'create_issue' });
  });

  it('手动运行写入真实队列并跳到运行记录', async () => {
    const detail = DETAIL();
    detail.permissions.run = { allowed: true, reason: '', detail: '允许执行' };
    const calls = mockApi(baseRoutes({
      'GET /api/automations/1': { body: { automation: detail } },
      'POST /api/automations/1/run': { status: 202, body: { ok: true, run: { id: 142, status: 'queued' } } },
      'GET /api/automations/1/runs': { body: { runs: [{ ...RUN, id: 142, trigger_id: null,
        trigger_label: 'Run now', status: 'queued', summary: '已手动触发，等待 Agent 执行', error: '' }], note: '' } },
    }));
    await openAndSelect('执行方式');
    fireEvent.click(screen.getByRole('button', { name: '立即运行' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/run'))).toBe(true));
    await waitFor(() => expect(screen.getByRole('tab', { name: '运行与投递' })).toHaveAttribute('aria-selected', 'true'));
    expect(screen.getByText('已手动触发，等待 Agent 执行')).toBeInTheDocument();
  });
});

describe('自动化中心 ⑥ 两级账本 + Replay', () => {
  it('运行史和投递史独立请求服务端分页，能翻到第 201 条之后', async () => {
    const routes: Record<string, { body: any }> = {};
    for (let offset = 0; offset <= 200; offset += 20) {
      const runRows = Array.from({ length: 20 }, (_, index) => ({
        ...RUN, id: 1000 - offset - index, summary: `run-${offset + index}`,
      }));
      const deliveryRows = Array.from({ length: 20 }, (_, index) => ({
        ...DELIVERY, id: 2000 - offset - index, event: `delivery-${offset + index}`,
      }));
      const hasMore = offset + 20 < 220;
      routes[`GET /api/automations/1/runs?limit=20&offset=${offset}`] = {
        body: { runs: runRows, total: 220, has_more: hasMore },
      };
      routes[`GET /api/automations/1/deliveries?limit=20&offset=${offset}`] = {
        body: { deliveries: deliveryRows, total: 220, has_more: hasMore },
      };
    }
    const calls = mockApi(baseRoutes(routes));
    await openAndSelect('运行与投递');
    expect(screen.getByText('运行 220')).toBeInTheDocument();
    expect(screen.getByText('投递 220')).toBeInTheDocument();

    for (let offset = 20; offset <= 200; offset += 20) {
      fireEvent.click(screen.getAllByRole('button', { name: '下一页' })[0]);
      await screen.findByText(`run-${offset}`);
    }
    expect(calls.some((call) => call.url === '/api/automations/1/runs?limit=20&offset=200'))
      .toBe(true);
    expect(screen.getByText('run-200')).toBeInTheDocument();

    for (let offset = 20; offset <= 200; offset += 20) {
      fireEvent.click(screen.getAllByRole('button', { name: '下一页' })[1]);
      await screen.findByText(`delivery-${offset}`);
    }
    expect(calls.some((call) => call.url === '/api/automations/1/deliveries?limit=20&offset=200'))
      .toBe(true);
    expect(screen.getByText('delivery-200')).toBeInTheDocument();
  }, 20000);

  it('把有下次重试时间的崩溃恢复 run 标成等待恢复并显示时间', async () => {
    const retryRun = {
      ...RUN,
      status: 'failed',
      summary: '运行进程中断；将复用同一运行和幂等任务关联重试',
      error: '运行进程中断；将复用同一运行和幂等任务关联重试',
      error_kind: 'stale_timeout',
      attempt_count: 1,
      next_retry_at: '2026-11-18T08:16:00',
    };
    mockApi(baseRoutes({
      'GET /api/automations/1/runs': { body: { runs: [retryRun], note: '第一级账本' } },
    }));
    await openAndSelect('运行与投递');

    const runs = screen.getByRole('table', { name: '自动化运行史' });
    expect(within(runs).getByText('等待恢复重试')).toBeInTheDocument();
    expect(within(runs).getByText('已排第 1 次恢复重试 · 下次重试：2026-11-18 08:16'))
      .toBeInTheDocument();
  });

  it('运行史与投递记录两个表 + 选中运行的只读回放', async () => {
    const onOpenTask = vi.fn();
    mockApi(baseRoutes());
    await openAndSelect('运行与投递', onOpenTask);

    const runs = screen.getByRole('table', { name: '自动化运行史' });
    expect(within(runs).getByText('schedule#22')).toBeInTheDocument();
    expect(within(runs).getByText('[活] exit 1')).toBeInTheDocument();
    expect(within(runs).getByText('v4')).toBeInTheDocument();

    const delivs = screen.getByRole('table', { name: 'webhook 投递记录' });
    expect(within(delivs).getByText('d-88')).toBeInTheDocument();
    expect(within(delivs).getByText('202 accepted')).toBeInTheDocument();
    expect(within(delivs).getByText('812 B')).toBeInTheDocument();
    expect(within(delivs).getByText('run #131')).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText('查看运行详情 130'));
    await waitFor(() => expect(screen.getByText(/run #130/)).toBeInTheDocument());
    expect(screen.getByText(/失败原因：exit 1/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '打开任务 #77' }));
    expect(onOpenTask).toHaveBeenCalledWith(77);
  });

  it('对可重放 webhook 显示按钮并调用人工重放接口', async () => {
    const calls = mockApi(baseRoutes({
      'POST /api/automations/1/deliveries/88/replay': {
        status: 202, body: { semantics: 'accepted', delivery_id: 89, run_id: 132, replayed_from: 88 },
      },
    }));
    await openAndSelect('运行与投递');
    fireEvent.click(screen.getByRole('button', { name: '重放投递 d-88' }));
    await waitFor(() => expect(calls.some((call) =>
      call.url === '/api/automations/1/deliveries/88/replay' && call.method === 'POST')).toBe(true));
    expect(await screen.findByText(/已重放投递 #88/)).toBeInTheDocument();
  });

  it('当前不可重放的投递显示后端原因而不出现按钮', async () => {
    mockApi(baseRoutes({
      'GET /api/automations/1/deliveries': {
        body: { deliveries: [{ ...DELIVERY, replayable: false,
          replay_block_reason: '关联运行仍在运行，结束后才能重放' }] },
      },
    }));
    await openAndSelect('运行与投递');
    expect(screen.queryByRole('button', { name: '重放投递 d-88' })).not.toBeInTheDocument();
    expect(screen.getByText('关联运行仍在运行，结束后才能重放')).toBeInTheDocument();
  });

  it('两级账本空态：各自写清「空」而不是放 0 条假数据', async () => {
    mockApi(baseRoutes({
      'GET /api/automations/1/runs': { body: { runs: [], note: '' } },
      'GET /api/automations/1/deliveries': { body: { deliveries: [], note: '' } },
    }));
    await openAndSelect('运行与投递');
    expect(screen.getByText(/这条规则还没有运行记录/)).toBeInTheDocument();
    expect(screen.getByText(/没有投递记录/)).toBeInTheDocument();
    expect(screen.getByText(/选择一条运行记录查看详情/)).toBeInTheDocument();
  });

  it('触发器空态：③④ 各自说明「不会被定时触发 / 外部没有入口」', async () => {
    mockApi(baseRoutes({
      'GET /api/automations/1': { body: { automation: AUTO({ triggers: [], trigger_summary: '无触发器（只能 Run now）', trigger_count: 0 }) } },
    }));
    await openAndSelect('触发器');
    expect(screen.getByText(/还没有定时触发器/)).toBeInTheDocument();
    expect(screen.getByText(/还没有 webhook 触发器/)).toBeInTheDocument();
  });
});

describe('自动化中心 ⑦ 失败治理', () => {
  it('三态三种后果各写一句，归档要二次确认并落端点', async () => {
    const calls = mockApi(baseRoutes({
      'POST /api/automations/1/archive': { body: { ok: true, automation: DETAIL({ status: 'archived', enabled: false }) } },
    }));
    await openAndSelect('治理与权限');
    expect(screen.getByText('运行控制')).toBeInTheDocument();
    expect(screen.getByText(/问题处理后需人工恢复/)).toBeInTheDocument();
    expect(screen.getByText(/历史运行与投递记录仍可查看/)).toBeInTheDocument();

    fireEvent.click(screen.getByText('归档…'));
    fireEvent.click(screen.getByText('确认归档'));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/automations/1/archive')).toBe(true));
    expect(calls.find((c) => c.url.endsWith('/archive'))!.method).toBe('POST');
  });

  it('暂停 / 熔断分别打自己的端点', async () => {
    const calls = mockApi(baseRoutes({
      'POST /api/automations/1/pause': { body: { ok: true, automation: DETAIL({ enabled: false, status: 'paused' }) } },
      'POST /api/automations/1/breaker': { body: { ok: true, automation: DETAIL({ breaker_open: true }) } },
    }));
    await openAndSelect('治理与权限');
    fireEvent.click(screen.getAllByText('暂停')[0]);
    await waitFor(() => expect(calls.some((c) => c.url === '/api/automations/1/pause')).toBe(true));
    fireEvent.click(screen.getByText('打开熔断'));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/automations/1/breaker')).toBe(true));
    expect(calls.find((c) => c.url.endsWith('/breaker'))!.body).toEqual({ open: true, reason: '人工演练熔断门' });
  });
});

describe('自动化中心 ⑧ 权限两本账', () => {
  it('能管（allowed）与能真跑（breaker_open）分开显示', async () => {
    mockApi(baseRoutes());
    await openAndSelect('治理与权限');
    expect(screen.getByText('规则管理')).toBeInTheDocument();
    expect(screen.getByText('协作者授权')).toBeInTheDocument();
    expect(screen.getByText('运行状态')).toBeInTheDocument();
    expect(screen.getByText('allowed')).toBeInTheDocument();
    expect(screen.getByText('暂不可运行 · breaker_open')).toBeInTheDocument();
    expect(screen.getByText(/管理权限控制规则编辑/)).toBeInTheDocument();
  });

  it('拥有者能从有效用户列表添加协作者', async () => {
    const calls = mockApi(baseRoutes({
      'GET /api/automations/1/collaborator-candidates': {
        body: { users: [{ id: 'bob', name: 'Bob', role: 'member' }] },
      },
      'POST /api/automations/1/collaborators': {
        status: 201, body: { collaborators: [{ user_id: 'bob', name: 'Bob' }] },
      },
    }));
    await openAndSelect('治理与权限');
    const picker = await screen.findByLabelText('选择自动化协作者');
    fireEvent.change(picker, { target: { value: 'bob' } });
    fireEvent.click(screen.getByRole('button', { name: '添加协作者' }));
    await waitFor(() => expect(calls.some((call) =>
      call.method === 'POST' && call.url === '/api/automations/1/collaborators'
      && call.body.user_id === 'bob')).toBe(true));
  });
});

describe('自动化中心 ⑨ 基线对照', () => {
  it('治理页展示操作与权限，不展示产品基线对照表', async () => {
    mockApi(baseRoutes());
    await openAndSelect('治理与权限');
    expect(screen.getByRole('table', { name: '失败治理三态' })).toBeInTheDocument();
    expect(screen.getByText('规则管理')).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: '基线对照表' })).toBeNull();
  });
});

describe('自动化中心 页名纪律', () => {
  it('页内不写 h1/h2（页名由壳层 crumb 承担）', async () => {
    mockApi(baseRoutes());
    await openAndSelect();
    expect(document.querySelectorAll('h1, h2').length).toBe(0);
  });

  it('分区键盘导航可用，切换后配置草稿保留', async () => {
    mockApi(baseRoutes());
    await openAndSelect();
    const config = screen.getByRole('tab', { name: '配置' });
    const goal = screen.getByLabelText('Runbook 目标（做成什么 · 可判成败）');
    fireEvent.change(goal, { target: { value: '跨分区仍保留的草稿' } });

    fireEvent.keyDown(config, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '触发器' })).toHaveAttribute('aria-selected', 'true');
    fireEvent.keyDown(screen.getByRole('tab', { name: '触发器' }), { key: 'Home' });
    expect(screen.getByRole('tab', { name: '清单' })).toHaveAttribute('aria-selected', 'true');
    fireEvent.click(screen.getByRole('tab', { name: '配置' }));
    expect(screen.getByLabelText('Runbook 目标（做成什么 · 可判成败）')).toHaveValue('跨分区仍保留的草稿');
  });
});
