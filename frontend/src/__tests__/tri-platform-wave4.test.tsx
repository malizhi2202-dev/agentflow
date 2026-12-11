import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ApprovalPage from '../pages/ApprovalPage';
import SecurityPage from '../pages/SecurityPage';
import OrchestrationPage from '../pages/OrchestrationPage';
import { invalidateCache } from '../utils/requestDedup';

function jsonResponse(body: unknown, ok = true, status = 200) {
  return {
    ok,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

function setViewportWidth(width: number) {
  Object.defineProperty(window, 'innerWidth', {
    configurable: true,
    writable: true,
    value: width,
  });
  window.dispatchEvent(new Event('resize'));
}

describe('Tri-Platform Wave 4: Approval Split View, Security Isolation & Mobile Topology', () => {
  const originalFetch = globalThis.fetch;
  const originalWidth = window.innerWidth;

  beforeEach(() => {
    invalidateCache();
    setViewportWidth(1440);
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    setViewportWidth(originalWidth);
    vi.restoreAllMocks();
  });

  it('ApprovalPage renders Feishu-style 2-column split view on Web and approves inline', async () => {
    const responded: Array<{ url: string; body: any }> = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.startsWith('/api/approvals/101/respond')) {
        responded.push({ url, body: JSON.parse(String(init?.body || '{}')) });
        return jsonResponse({ ok: true }) as any;
      }
      if (url.startsWith('/api/approvals?')) {
        return jsonResponse({
          approvals: [
            {
              id: 101,
              agent_id: 7,
              owner_id: 'alice',
              task_id: 'TASK-42',
              status: 'pending',
              form_data: { action: 'deploy_prod', target: 'payments-api' },
              response_data: null,
              created_at: '2026-12-07T10:00:00Z',
              resolved_at: null,
            },
          ],
          total: 1,
        }) as any;
      }
      return jsonResponse({}) as any;
    }) as any;

    render(<ApprovalPage />);

    expect(await screen.findByLabelText('审批详情与处理面板')).toBeInTheDocument();
    expect(screen.getByText('审批请求 #101')).toBeInTheDocument();
    expect(screen.getAllByText(/payments-api/).length).toBeGreaterThanOrEqual(2);

    fireEvent.change(screen.getByLabelText('审批备注'), {
      target: { value: '风险可控，批准发布' },
    });
    fireEvent.click(screen.getByRole('button', { name: '确认提交' }));

    await waitFor(() => {
      expect(responded).toHaveLength(1);
    });
    expect(responded[0].body.status).toBe('approved');
    expect(responded[0].body.response_data.comment).toBe('风险可控，批准发布');
  });

  it('ApprovalPage opens Mobile Bottom Sheet drawer on narrow viewport', async () => {
    setViewportWidth(390);
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith('/api/approvals?')) {
        return jsonResponse({
          approvals: [
            {
              id: 202,
              agent_id: 9,
              owner_id: 'bob',
              task_id: 'TASK-88',
              status: 'pending',
              form_data: { command: 'rm -rf tmp' },
              response_data: null,
              created_at: '2026-12-07T11:00:00Z',
              resolved_at: null,
            },
          ],
          total: 1,
        }) as any;
      }
      return jsonResponse({}) as any;
    }) as any;

    render(<ApprovalPage />);

    const card = await screen.findByText('审批 #202');
    expect(screen.queryByLabelText('审批详情与处理面板')).not.toBeInTheDocument();

    fireEvent.click(card);
    expect(await screen.findByLabelText('移动端审批详情抽屉')).toBeInTheDocument();
    expect(screen.getByText('审批请求 #202')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '关闭审批抽屉' }));
    await waitFor(() => {
      expect(screen.queryByLabelText('移动端审批详情抽屉')).not.toBeInTheDocument();
    });
  });

  it('SecurityPage uses light theme and lazily mounts Isolation inside collapsible section', async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/admin/security-config') {
        return jsonResponse({
          config: {
            gate_pre_check: null,
            gate_post_check: null,
            token_soft_limit: 80000,
            token_hard_limit: 100000,
            io_filter: 'none',
            audit_enabled: true,
          },
        }) as any;
      }
      if (url === '/api/admin/task-identifier-config') {
        return jsonResponse({ prefix: 'TASK', can_edit: true }) as any;
      }
      if (url === '/api/v1/isolation/tiers') {
        return jsonResponse({
          tiers: [
            {
              tier: 'T0',
              name: '进程内直跑',
              implemented: true,
              description: '默认轻量沙箱',
              capabilities: ['workspace'],
            },
          ],
        }) as any;
      }
      return jsonResponse({}) as any;
    }) as any;

    render(<SecurityPage />);

    const toggleBtn = await screen.findByRole('button', { name: /展开高级运行隔离契约/ });
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('进程内直跑')).not.toBeInTheDocument();

    fireEvent.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true');
    expect(await screen.findByText(/T0/)).toBeInTheDocument();
  });

  it('OrchestrationPage degrades to read-only topology mode on Mobile viewport', async () => {
    setViewportWidth(390);
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/orchestration/node-pool')) {
        return jsonResponse({ agents: [] }) as any;
      }
      if (url.includes('/api/orchestration/')) {
        return jsonResponse({
          name: '支付发布编排',
          yaml_content: 'name: 支付发布编排\nagents:\n  - name: planner\n  - name: reviewer\nroutes:\n  - from: START\n    to: planner\n  - from: planner\n    to: reviewer\n',
        }) as any;
      }
      return jsonResponse({}) as any;
    }) as any;

    render(<OrchestrationPage />);

    expect(await screen.findByLabelText('移动端只读拓扑模式')).toBeInTheDocument();
    expect(screen.getByLabelText('场景节点状态清单')).toBeInTheDocument();
    expect(screen.getByLabelText('路由连线摘要')).toBeInTheDocument();

    const yamlToggle = screen.getByRole('button', { name: '查看 YAML' });
    fireEvent.click(yamlToggle);
    expect(screen.getByRole('button', { name: '收起 YAML' })).toBeInTheDocument();
  });
});
