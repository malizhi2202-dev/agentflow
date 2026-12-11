/**
 * 知识库当前交互契约：分类分页、真实项目映射、资料源操作与错误反馈。
 * 不恢复研发权限矩阵，不伪造公共文档或空间统计；配置内容不进入页面。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import KnowledgeBase from '../pages/KnowledgeBase';
import { useKnowledge } from '../stores/knowledge';
import { useAgents } from '../stores/agents';
import { useProjects } from '../stores/projects';
import { invalidateCache } from '../utils/requestDedup';
import { flushImmediateEffects } from './flush-immediate-effects';
// ── 夹具 ────────────────────────────────────────────────
const TAG = { id: 1, name: '规范', color: '#3b82f6', owner_id: 'alice', created_at: '' };

const SOURCE = {
  id: 1, agent_id: 5, owner_id: 'alice', name: 'Confluence · 架构决策记录',
  source_type: 'http_api', url: 'https://confluence.example/adr',
  // 防御性夹具：即使收到未脱敏数据，界面也不得渲染任意配置内容
  config_json: { api_key: '***', workspace: 'super-secret-workspace-token' },
  enabled: true, description: '', status: 'indexed', file_path: null,
  last_test_at: null, last_test_ok: null, created_at: '', updated_at: '', tags: [TAG],
};

const PROJECTS = { projects: [
  { id: 1, name: 'agentflow', owner_id: 'alice', status: 'active', description: '' },
  { id: 2, name: 'infra-scripts', owner_id: 'alice', status: 'active', description: '' },
] };

function mockApi(routes: Record<string, { status?: number; body: any }>) {
  const calls: { url: string; method: string; body?: any }[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    let body: any;
    if (init?.body) {
      try { body = JSON.parse(String(init.body)); } catch { body = init.body; }
    }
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

function baseRoutes(over: Record<string, { status?: number; body: any }> = {}) {
  return {
    'GET /api/agents': { body: { agents: [{ id: 5, name: '审查 Agent' }] } },
    'GET /api/projects': { body: PROJECTS },
    'GET /api/agents/knowledge/tags': { body: [TAG] },
    'GET /api/agents/5/knowledge-sources': { body: [SOURCE] },
    ...over,
  };
}

/** 选 Agent（§3 外部源按 Agent 绑定）+ 等表出来 */
async function pickAgent() {
  // 必须先等 /api/agents 回来把 <option> 渲染出来，否则 change 到不存在的 option 会被丢弃（select 值留在 ''）
  await screen.findByRole('option', { name: 'Agent：审查 Agent' });
  const select = screen.getByLabelText('Agent');
  fireEvent.change(select, { target: { value: '5' } });
  await waitFor(() => expect(screen.getByText('Confluence · 架构决策记录')).toBeInTheDocument());
}

beforeEach(() => {
  invalidateCache();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  useKnowledge.setState({ sources: [], loading: false, tags: [], tagsLoading: false });
  useAgents.setState({ agents: [], loading: false });
  useProjects.setState({ projects: [], loading: false });
});

describe('知识库分类与项目空间', () => {
  it('默认仅显示外部源，研发权限矩阵与未接入说明不进入产品', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    await flushImmediateEffects(globalThis.fetch as any);
    expect(screen.getByRole('tab', { name: '外部知识源' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('table', { name: '外部源清单' })).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: '知识库权限矩阵' })).toBeNull();
    expect(screen.queryByText(/产品口径|权限矩阵端点|未接入|PRODUCT-DESIGN/)).toBeNull();
  });

  it('公共分类展示分类而非伪造文档', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    await flushImmediateEffects(globalThis.fetch as any);
    fireEvent.click(screen.getByRole('tab', { name: '公共分类' }));
    const table = screen.getByRole('table', { name: '公共知识四分类' });
    for (const name of ['公司规范', 'API 契约', '安全基线', '入职引导']) {
      expect(within(table).getByText(name)).toBeInTheDocument();
    }
    expect(within(table).getAllByText('平台管理员')).toHaveLength(4);
    for (const fake of ['规范.pdf', 'api-schema.json', '安全基线.md', 'onboarding.md']) {
      expect(screen.queryByText(fake)).toBeNull();
    }
    expect(screen.queryByRole('table', { name: '外部源清单' })).toBeNull();
  });

  it('项目空间来自可见项目，没有伪造文档数或成员数', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    fireEvent.click(screen.getByRole('tab', { name: '项目空间' }));
    const list = await screen.findByLabelText('选择项目空间');
    expect(within(list).getByText('agentflow')).toBeInTheDocument();
    expect(within(list).getByText('infra-scripts')).toBeInTheDocument();
    expect(list).toHaveValue('1');
    expect(screen.queryByText(/未接入|文档数|成员数/)).toBeNull();
  });
});

describe('外部资料源操作', () => {
  it('展示真实类型、状态和凭据配置状态', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    await pickAgent();
    const table = screen.getByRole('table', { name: '外部源清单' });
    expect(within(table).getByText('HTTP API')).toBeInTheDocument();
    expect(within(table).getByText('已索引')).toBeInTheDocument();
    expect(within(table).getByText('已配置（只写不读）')).toBeInTheDocument();
    expect(screen.queryByText(/未接入|后端只打码/)).toBeNull();
  });

  it('可将已索引知识源设为公开挂载或恢复私有', async () => {
    const calls = mockApi(baseRoutes({
      'PUT /api/agents/5/knowledge-sources/1': { body: { source: { ...SOURCE, visibility: 'public' } } },
    }));
    render(<KnowledgeBase />);
    await pickAgent();
    const control = screen.getByRole('combobox', { name: 'Confluence · 架构决策记录可见范围' });
    expect(control).toHaveValue('private');
    fireEvent.change(control, { target: { value: 'public' } });
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT'
      && call.url === '/api/agents/5/knowledge-sources/1'
      && call.body?.visibility === 'public')).toBe(true));
  });

  it('stale 的已上传文件显示刷新动作并复用原资料源', async () => {
    const stale = { ...SOURCE, status: 'stale', refreshable: true };
    const calls = mockApi(baseRoutes({
      'GET /api/agents/5/knowledge-sources': { body: [stale] },
      'POST /api/agents/5/knowledge-sources/1/refresh': {
        body: { ok: true, source: { ...stale, status: 'uploading' } },
      },
    }));
    render(<KnowledgeBase />);
    await pickAgent();

    const table = screen.getByRole('table', { name: '外部源清单' });
    expect(within(table).getByText('索引已过期')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '刷新索引 Confluence · 架构决策记录' }));

    expect(await within(table).findByText('上传中')).toBeInTheDocument();
    expect(calls.some((call) => call.method === 'POST'
      && call.url === '/api/agents/5/knowledge-sources/1/refresh')).toBe(true);
  });

  it('无法安全重建的 stale 源提示上传替换，上传沿用原资料源 id', async () => {
    const stale = { ...SOURCE, status: 'stale', refreshable: false };
    const calls = mockApi(baseRoutes({
      'GET /api/agents/5/knowledge-sources': { body: [stale] },
      'POST /api/agents/5/knowledge-sources/upload': {
        body: { ok: true, source: { ...stale, source_type: 'local_file', status: 'uploading', refreshable: true } },
      },
    }));
    render(<KnowledgeBase />);
    await pickAgent();
    expect(screen.getByText(/旧索引已停用.*上传替换文件/)).toBeInTheDocument();

    const replacement = screen.getByLabelText('上传替换文件 Confluence · 架构决策记录');
    fireEvent.change(replacement, { target: { files: [new File(['updated'], 'adr.md', { type: 'text/markdown' })] } });

    expect(await screen.findByText('上传中')).toBeInTheDocument();
    const uploadCall = calls.find((call) => call.method === 'POST'
      && call.url === '/api/agents/5/knowledge-sources/upload');
    expect(uploadCall).toBeDefined();
    expect((uploadCall?.body as FormData).get('replace_source_id')).toBe('1');
  });

  it('凭据只写不读：config_json 的值（含未被打码的键）在页面上一处都不渲染', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    await pickAgent();
    expect(screen.queryByText(/super-secret-workspace-token/)).toBeNull();
    expect(screen.queryByText(/"api_key"/)).toBeNull();
  });

  it('测试连接成功 → 显示后端返回的结论', async () => {
    mockApi(baseRoutes({
      'POST /api/agents/5/knowledge-sources/1/test': { body: { ok: true, detail: '连接成功 · 214 chunks' } },
    }));
    render(<KnowledgeBase />);
    await pickAgent();
    fireEvent.click(screen.getByRole('button', { name: /测试连接/ }));
    expect(await screen.findByText('连接成功 · 214 chunks')).toBeInTheDocument();
  });

  it('测试连接失败 → 后端 detail 原样显示（不压成「测试失败」）', async () => {
    mockApi(baseRoutes({
      'POST /api/agents/5/knowledge-sources/1/test': { status: 400, body: { detail: 'Notion 401 · 令牌过期' } },
    }));
    render(<KnowledgeBase />);
    await pickAgent();
    fireEvent.click(screen.getByRole('button', { name: /测试连接/ }));
    expect(await screen.findByText('Notion 401 · 令牌过期')).toBeInTheDocument();
  });

  it('上传被拒 → 400 的 detail 原样显示（含后端的具体原因）', async () => {
    mockApi(baseRoutes({
      'POST /api/agents/5/knowledge-sources/upload': {
        status: 400, body: { detail: '文件过大: 11534336 bytes，最大允许 10485760 bytes (10MB)' },
      },
    }));
    const { container } = render(<KnowledgeBase />);
    await pickAgent();

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['x'.repeat(16)], 'big.pdf', { type: 'application/pdf' });
    fireEvent.change(fileInput, { target: { files: [file] } });

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '文件过大: 11534336 bytes，最大允许 10485760 bytes (10MB)',
    );
  });

  it('创建外部源失败 → detail 原样显示在弹层里', async () => {
    mockApi(baseRoutes({
      'POST /api/agents/5/knowledge-sources': { status: 400, body: { detail: 'source_type 不支持: ftp' } },
    }));
    render(<KnowledgeBase />);
    await pickAgent();

    fireEvent.click(screen.getAllByRole('button', { name: /添加外部源/ })[0]);
    fireEvent.change(screen.getByLabelText('外部源名称'), { target: { value: '内部 FTP' } });
    fireEvent.change(screen.getByLabelText('外部源 URL'), { target: { value: 'ftp://x/y' } });
    fireEvent.click(screen.getByRole('button', { name: '确认添加' }));

    expect(await screen.findByText('source_type 不支持: ftp')).toBeInTheDocument();
  });
});

// ── 顶部筛选 / 空态 ─────────────────────────────────────
describe('筛选与空态：搜索 / 范围跨节生效，空就是空', () => {
  it('搜索命中才留下，未命中说没命中（不补假行）', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    const search = screen.getByLabelText('搜索知识');

    fireEvent.click(screen.getByRole('tab', { name: '项目空间' }));
    await screen.findByText('infra-scripts');
    fireEvent.change(search, { target: { value: 'agentflow' } });
    expect(within(screen.getByLabelText('选择项目空间')).getByText('agentflow')).toBeInTheDocument();
    expect(screen.queryByText('infra-scripts')).toBeNull();

    fireEvent.change(search, { target: { value: 'zzz-nothing' } });
    expect(screen.getByText('没有匹配的项目。')).toBeInTheDocument();
  });

  it('范围 = 仅公共知识时，空间与外部源两节不渲染', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    await flushImmediateEffects(globalThis.fetch as any);
    fireEvent.click(screen.getByRole('tab', { name: '公共分类' }));
    expect(screen.queryByRole('table', { name: '知识空间清单' })).toBeNull();
    expect(screen.queryByRole('table', { name: '外部源清单' })).toBeNull();
    expect(screen.getByRole('table', { name: '公共知识四分类' })).toBeInTheDocument();
    // 不重新引入研发权限矩阵
    expect(screen.queryByRole('table', { name: '知识库权限矩阵' })).toBeNull();
  });

  it('没选 Agent 时外部源给指引而不是假数据', async () => {
    mockApi(baseRoutes());
    render(<KnowledgeBase />);
    const table = await screen.findByRole('table', { name: '外部源清单' });
    expect(within(table).getByText(/先选择 Agent/)).toBeInTheDocument();
    expect(within(table).queryByText('Confluence · 架构决策记录')).toBeNull();
  });
});


describe('资料源创建门禁', () => {
  it('未选择 Agent 时所有添加入口禁用，选定后启用', async () => {
    const calls = mockApi(baseRoutes());
    render(<KnowledgeBase />);
    for (const button of screen.getAllByRole('button', { name: /添加外部源/ })) {
      expect(button).toBeDisabled();
    }
    expect(calls.some((call) => call.method === 'POST')).toBe(false);
    await pickAgent();
    for (const button of screen.getAllByRole('button', { name: /添加外部源/ })) {
      expect(button).toBeEnabled();
    }
  });
});


