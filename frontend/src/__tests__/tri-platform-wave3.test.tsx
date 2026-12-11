import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import ResourceAclDrawer from '../components/acl/ResourceAclDrawer';
import KnowledgeBase from '../pages/KnowledgeBase';
import DecisionModels from '../pages/DecisionModels';
import Finetune from '../pages/Finetune';
import AgentDetail from '../pages/AgentDetail';
import { invalidateCache } from '../utils/requestDedup';
import { useAuth } from '../stores/auth';
import { useRuntimes } from '../stores/runtimes';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import { useTeams } from '../stores/teams';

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
      ok: (hit.status ?? 200) < 400,
      status: hit.status ?? 200,
      headers: new Map(),
      json: async () => hit.body,
      text: async () => JSON.stringify(hit.body),
    };
    res.clone = () => res;
    return res as Response;
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

beforeEach(() => {
  invalidateCache();
  vi.clearAllMocks();
  useAuth.setState({ currentUser: { id: 'alice', name: 'Alice', role: 'member' } as any });
  useRuntimes.setState({ registry: [], registryLoading: false, registryError: null, agentOptions: [], agentOptionsLoaded: false });
  useProjects.setState({ projects: [{ id: 11, name: '核心平台项目' } as any], loading: false });
  useAgents.setState({ agents: [{ id: 21, name: '代码审查 Agent' } as any] });
  useTeams.setState({ teams: [{ id: 31, name: '架构团队' } as any] });
});

describe('Wave 3 — 四主体权限、工作区资料池、决策调度 Agent、三源微调与分组运行时', () => {
  it('四主体权限抽屉支持新增与撤销主体授权', async () => {
    const calls = mockApi({
      'GET /api/acl/knowledge_source/99': {
        body: {
          resource_type: 'knowledge_source',
          resource_id: 99,
          owner_id: 'alice',
          visibility: 'private',
          can_manage: true,
          grants: [
            { id: 501, subject_type: 'team', subject_id: '31', permission: 'mount', display_name: '架构团队 (#31)', origin: 'grant' },
          ],
          mounts: [
            { subject_type: 'agent', subject_id: '21', display_name: '代码审查 Agent', origin: 'mount' },
          ],
          summary: { users: 1, projects: 0, teams: 1, agents: 1 },
        },
      },
      'POST /api/acl/knowledge_source/99/grants': {
        status: 201,
        body: { ok: true, grant: { id: 502 } },
      },
      'DELETE /api/acl/knowledge_source/99/grants/501': {
        status: 200,
        body: { ok: true },
      },
    });

    render(
      <ResourceAclDrawer
        open={true}
        resourceType="knowledge_source"
        resourceId={99}
        resourceName="架构知识规范"
        onClose={() => {}}
      />
    );

    const dialog = await screen.findByRole('dialog', { name: '四主体访问与挂载权限' });
    expect(within(dialog).getByText('架构团队 (#31)')).toBeInTheDocument();
    expect(within(dialog).getByText('代码审查 Agent')).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText('选择授权目标'), { target: { value: '11' } });
    fireEvent.change(within(dialog).getByLabelText('授权级别'), { target: { value: 'mount' } });
    fireEvent.click(within(dialog).getByRole('button', { name: '添加授权' }));

    await waitFor(() => {
      const post = calls.find((c) => c.method === 'POST' && c.url === '/api/acl/knowledge_source/99/grants');
      expect(post?.body).toEqual({ subject_type: 'project', subject_id: '11', permission: 'mount' });
    });

    fireEvent.click(within(dialog).getByRole('button', { name: /撤销 架构团队/ }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'DELETE' && c.url === '/api/acl/knowledge_source/99/grants/501')).toBe(true);
    });
  });

  it('知识库支持独立工作区资料池登记与权限视角', async () => {
    const calls = mockApi({
      'GET /api/agents': { body: { agents: [{ id: 21, name: '代码审查 Agent' }] } },
      'GET /api/projects': { body: { projects: [] } },
      'GET /api/knowledge/tags': { body: { tags: [] } },
      'GET /api/knowledge-sources': {
        body: {
          sources: [
            { id: 88, name: '研发公共文档库', source_type: 'http_api', url: 'https://kb.example.com', visibility: 'private', enabled: true },
          ],
        },
      },
      'POST /api/knowledge-sources': {
        status: 201,
        body: { source: { id: 89, name: 'API 规范池', source_type: 'http_api', url: 'https://api-docs.example.com', visibility: 'public' } },
      },
    });

    render(<KnowledgeBase />);
    fireEvent.click(await screen.findByRole('tab', { name: '工作区资料池' }));
    expect(await screen.findByText('研发公共文档库')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /登记共享资料源/ }));
    fireEvent.change(screen.getByLabelText('共享资料源名称'), { target: { value: 'API 规范池' } });
    fireEvent.change(screen.getByLabelText('共享资料源地址'), { target: { value: 'https://api-docs.example.com' } });
    fireEvent.click(screen.getByRole('button', { name: '保存共享资料源' }));

    await waitFor(() => {
      const post = calls.find((c) => c.method === 'POST' && c.url === '/api/knowledge-sources');
      expect(post?.body).toMatchObject({ name: 'API 规范池', url: 'https://api-docs.example.com' });
    });
  });

  it('决策模型页支持内置决策调度 Agent 配置试算、审计抽屉、环境参谋抽屉与单模型用途更新', async () => {
    const MODEL = {
      id: 1, owner_id: 'alice', name: 'Router-Qwen-1.5B', track: 'local', kind: 'Q4_K_M',
      base_url: 'http://127.0.0.1:8080/v1', domain_id: null, api_key_configured: false,
      health: 'healthy', latency_p95_ms: 35, probe_latency_ms: 18,
      threshold: 0.65, escalated: 0, fallback: 0,
      bindings: ['route'], enabled: true, purpose: '代码审查任务路由', auto_selectable: true,
    };
    const calls = mockApi({
      'GET /api/decision-models': { body: { models: [MODEL] } },
      'GET /api/domains': { body: { domains: [] } },
      'GET /api/decision-models/1/versions': { body: { versions: [] } },
      'PATCH /api/decision-models/1': { body: { ok: true, model: { ...MODEL, purpose: '代码与架构分流' } } },
      'GET /api/decision-models/orchestrator': {
        body: {
          orchestrator: {
            agent_id: 77,
            name: '决策调度 Agent',
            enabled: false,
            default_strategy: 'local_first',
            sop: '优先健康本地小模型',
            zero_call_when_disabled: true,
          },
        },
      },
      'PUT /api/decision-models/orchestrator': {
        body: {
          ok: true,
          orchestrator: {
            agent_id: 77,
            name: '决策调度 Agent',
            enabled: true,
            default_strategy: 'local_first',
            sop: '优先健康本地小模型',
            zero_call_when_disabled: true,
          },
        },
      },
      'POST /api/decision-models/orchestrator/preview': {
        body: {
          selected_model: MODEL,
          zero_call: false,
          reason: '选中 Router-Qwen-1.5B（得分 73：健康探测通过 · 命中用途/场景标签）',
          candidates: [{ model_id: 1, name: 'Router-Qwen-1.5B', track: 'local', score: 73, reason: '健康' }],
        },
      },
      'GET /api/decision-models/audit-logs': {
        body: {
          logs: [
            {
              id: 10, model_name: 'Router-Qwen-1.5B', binding: 'route', outcome: 'selected',
              fallback_reason: '', selected_id: 'agent-21', confidence: 0.92, latency_ms: 21,
              escalated: false, input_sha256: 'abc123', created_at: '2026-12-07T08:00:00Z',
            },
          ],
        },
      },
      'GET /api/decision-models/advisor': {
        body: {
          profile: {
            platform: 'Windows 11', arch: 'x86_64', cpu_count: 16, mem_total_gb: 32, disk_free_gb: 200,
            accelerator: { cuda: true, metal: false, vulkan: false },
            note: '画像只读本机信息，默认不上传',
          },
          plans: [],
        },
      },
    });

    render(<DecisionModels />);
    expect(await screen.findByText('Router-Qwen-1.5B')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Router-Qwen-1.5B 用途说明'), { target: { value: '代码与架构分流' } });
    fireEvent.click(screen.getByLabelText('Router-Qwen-1.5B 保存用途'));
    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH' && c.url === '/api/decision-models/1');
      expect(patch?.body).toEqual({ purpose: '代码与架构分流', auto_selectable: true });
    });

    fireEvent.click(screen.getByRole('button', { name: '配置调度与查看审计' }));
    const orchDialog = await screen.findByRole('dialog', { name: '决策调度 Agent 配置与审计' });
    await waitFor(() => expect(within(orchDialog).getByText(/置信 92%/)).toBeInTheDocument());

    fireEvent.click(within(orchDialog).getByLabelText('启用内置决策调度 Agent'));
    fireEvent.click(within(orchDialog).getByRole('button', { name: '保存调度配置' }));
    await waitFor(() => {
      const put = calls.find((c) => c.method === 'PUT' && c.url === '/api/decision-models/orchestrator');
      expect(put?.body?.enabled).toBe(true);
    });

    fireEvent.change(within(orchDialog).getByLabelText('试算场景提示'), { target: { value: '代码审查' } });
    fireEvent.click(within(orchDialog).getByRole('button', { name: '试算匹配模型' }));
    expect(await within(orchDialog).findByText(/选中 Router-Qwen-1.5B/)).toBeInTheDocument();

    fireEvent.click(within(orchDialog).getByLabelText('关闭决策调度抽屉'));

    fireEvent.click(screen.getByRole('button', { name: /环境参谋（硬件与量化建议）/ }));
    const advisorDialog = await screen.findByRole('dialog', { name: '环境参谋硬件与量化建议' });
    expect(await within(advisorDialog).findByText(/Windows 11/)).toBeInTheDocument();
  });

  it('微调工厂支持三步向导选择基座、微调方式与功能×知识库×记忆三源配方', async () => {
    const calls = mockApi({
      'GET /api/decision-models/finetune/batches': { body: { batches: [] } },
      'GET /api/domains': { body: { domains: [{ id: 3, name: '研发域', owner_id: 'alice', finetune_enabled: true }] } },
      'GET /api/decision-models/finetune/preflight': { body: { preflight: null } },
      'GET /api/decision-models': { body: { models: [] } },
      'GET /api/decision-models/finetune/evaluation-sets': { body: { evaluation_sets: [] } },
      'GET /api/decision-models/finetune/sources': {
        body: {
          conversations: [],
          memories: [{ source_type: 'memory', source_id: 66, key: '发布清单', agent_name: '助手', allowed: true }],
        },
      },
      'GET /api/decision-models/finetune/base-models': {
        body: {
          base_models: [{ id: 'Qwen/Qwen2.5-1.5B-Instruct', label: 'Qwen2.5 1.5B Instruct', vram_gb: 4, recommended: true }],
          train_methods: [
            { id: 'lora', label: 'LoRA 轻量适配器', desc: '低显存' },
            { id: 'qlora', label: 'QLoRA 4-bit 量化微调', desc: '4-bit' },
          ],
          capabilities: [{ id: 101, name: 'git_diff_review' }],
          knowledge_sources: [{ id: 202, name: '研发架构白皮书' }],
        },
      },
      'POST /api/decision-models/finetune/batches': {
        body: { ok: true, batch: { id: 12 } },
      },
    });

    render(<Finetune />);
    await screen.findByLabelText('任务名');
    fireEvent.click(screen.getByRole('button', { name: '展开基座目录与三源配方' }));

    fireEvent.click(await screen.findByRole('button', { name: /Qwen2.5 1.5B Instruct/ }));
    fireEvent.change(screen.getByLabelText('微调方式'), { target: { value: 'qlora' } });
    fireEvent.click(screen.getByLabelText('选择功能源：git_diff_review'));
    fireEvent.click(screen.getByLabelText('选择知识源：研发架构白皮书'));
    fireEvent.change(screen.getByLabelText('任务名'), { target: { value: 'tri-source-router-ft' } });
    fireEvent.click(screen.getByRole('button', { name: '登记批次' }));

    await waitFor(() => {
      const post = calls.find((c) => c.method === 'POST' && c.url === '/api/decision-models/finetune/batches');
      expect(post?.body).toEqual({
        task_name: 'tri-source-router-ft',
        domain_id: 3,
        base_model: 'Qwen/Qwen2.5-1.5B-Instruct',
        train_method: 'qlora',
        recipe: {
          capability_ids: [101],
          knowledge_source_ids: [202],
          memory_ids: [66],
          weights: { capabilities: 30, knowledge: 35, memories: 35 },
        },
      });
    });
  });

  it('Agent 运行时与任务执行器分组展示远端服务端共享运行时与本机桥接运行时', async () => {
    const sharedRt = {
      id: 41, machine_id: 'srv#1', machine_name: '云端共享执行集群', cli: 'dsh',
      protocol_family: 'stdio', binary_path: 'dsh', source_file: 'known',
      version: '0.2.0', models: ['gpt-5'], models_error: '', capabilities: ['model_list'],
      status: 'online', visibility: 'public', bound_agents: 2, mine: false,
      host_kind: 'server_shared', accepting: true, task_execution_ready: true, executor_id: 'exec-shared-1',
    };
    const localRt = {
      id: 42, machine_id: 'dev#2', machine_name: '我的开发笔记本', cli: 'dsh',
      protocol_family: 'stdio', binary_path: 'dsh', source_file: 'known',
      version: '0.2.0', models: ['gpt-5'], models_error: '', capabilities: ['model_list'],
      status: 'online', visibility: 'private', bound_agents: 0, mine: true,
      host_kind: 'local_cli', accepting: false, task_execution_ready: true, executor_id: 'exec-local-2',
    };

    mockApi({
      'GET /api/workflows': { body: { workflows: [] } },
      'GET /api/runtimes': { body: { runtimes: [sharedRt, localRt] } },
      'GET /api/agent-runtime-options': { body: { runtimes: [sharedRt, localRt] } },
    });

    render(<AgentDetail agent={{ name: '', description: '' }} onBack={() => {}} onSave={() => {}} />);
    const executorSelect = await screen.findByLabelText('任务执行器') as HTMLSelectElement;
    await waitFor(() => {
      const optgroups = Array.from(executorSelect.querySelectorAll('optgroup')).map((g) => g.label);
      expect(optgroups).toContain('远端服务端共享运行时（三端可用）');
      expect(optgroups).toContain('本机 / 桌面桥接运行时');
    });
    const pausedOpt = Array.from(executorSelect.options).find((o) => o.value === '42');
    expect(pausedOpt?.disabled).toBe(true);
    expect(pausedOpt?.textContent).toContain('暂停接单');
  });
});
