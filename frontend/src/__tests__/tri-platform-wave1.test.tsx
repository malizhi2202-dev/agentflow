import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, act, within } from '@testing-library/react';
import Runtimes from '../pages/Runtimes';
import App from '../App';
import { useAuth } from '../stores/auth';
import { invalidateCache } from '../utils/requestDedup';

describe('Wave 1 · 三端同步壳层与共享运行时契约', () => {
  const originalInnerWidth = window.innerWidth;

  beforeEach(() => {
    useAuth.setState({ isAdmin: true });
    Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: 1440 });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    invalidateCache();
    Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: originalInnerWidth });
    window.localStorage.clear();
  });

  it('运行时页展示远端共享运行时标签，并支持暂停与恢复接单', async () => {
    const calls: Array<{ method: string; url: string; body?: unknown }> = [];
    let accepting = true;

    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, url: String(url), body });

      if (method === 'POST' && String(url) === '/api/runtimes/101/accepting') {
        accepting = Boolean((body as any)?.accepting);
        const resBody = { ok: true, id: 101, accepting };
        const r: any = { ok: true, status: 200, headers: new Map(), json: async () => resBody, text: async () => JSON.stringify(resBody) };
        r.clone = () => r;
        return r as Response;
      }

      const payload = String(url) === '/api/runtimes'
        ? {
            runtimes: [{
              id: 101,
              machine_id: 'agentflow-server',
              machine_name: 'AgentFlow Server',
              cli: 'codex',
              protocol_family: 'stdio',
              binary_path: '/usr/bin/codex',
              source_file: 'server_shared',
              version: 'v1.1.0',
              models: ['gpt-5-codex'],
              models_error: '',
              capabilities: ['task_execute_v1'],
              status: 'online',
              last_seen: new Date().toISOString(),
              visibility: 'public',
              bound_agents: 3,
              mine: false,
              host_kind: 'server_shared',
              shared_scope: 'public',
              accepting,
              task_execution_ready: accepting,
            }],
          }
        : String(url) === '/api/runtimes/executors'
        ? { executors: [] }
        : { sessions: [] };

      const r: any = { ok: true, status: 200, headers: new Map(), json: async () => payload, text: async () => JSON.stringify(payload) };
      r.clone = () => r;
      return r as Response;
    }));

    render(<Runtimes />);

    expect(await screen.findByText(/远端共享运行时 · 三端共享可用/)).toBeInTheDocument();
    const pauseBtn = screen.getByRole('button', { name: '暂停AgentFlow Server codex接单' });
    fireEvent.click(pauseBtn);

    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST' && c.url === '/api/runtimes/101/accepting')?.body)
        .toEqual({ accepting: false });
    });
    expect(await screen.findByText('已暂停接单')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '恢复AgentFlow Server codex接单' })).toBeInTheDocument();
  });

  it('手机端视口 (390px) 隐藏本机 CLI 注册表单并展示远程控制模式横幅', async () => {
    Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: 390 });
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const payload = String(url) === '/api/runtimes' ? { runtimes: [] } : { executors: [], sessions: [] };
      const r: any = { ok: true, status: 200, headers: new Map(), json: async () => payload, text: async () => JSON.stringify(payload) };
      r.clone = () => r;
      return r as Response;
    }));

    render(<Runtimes />);
    expect(await screen.findByRole('region', { name: '移动端运行时说明' })).toBeInTheDocument();
    expect(screen.getByText(/手机端不连接本机 CLI/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '注册本机执行器' })).toBeNull();
  });

  it('手机端视口 (390px) 挂载底部 5 Tab 栏与「全部」上拉抽屉，且支持打开同步服务端弹窗', async () => {
    Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: 390 });
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const path = String(url).split('?')[0];
      const body =
        path.endsWith('/api/auth/me') ? {
          user: { id: 'admin', name: '管理员', role: 'admin', must_change_password: false, onboarded_at: '2026-10-24T00:00:00' },
          permissions: {},
          role_permissions: ['project:read', 'project:write', 'user:manage', 'audit:view'],
          must_change_password: false,
        }
        : path.endsWith('/api/workspaces') ? { workspaces: [{ id: 1, name: '默认工作区', slug: 'default', issue_prefix: 'AF', role: 'owner' }] }
        : path.endsWith('/api/sync/status') ? {
          ok: true, instance_id: 'af-sync-1', version: '1.1.0', deploy_mode: 'standalone',
          watch_cursor: 42, server_shared_enabled: true, server_shared_runtimes: 2,
          online_executors: 1, client_platform: 'mobile', mobile_cli_blocked: true,
        }
        : path.endsWith('/api/alerts/count') ? { unacknowledged: 2 }
        : {};
      const r: any = { ok: true, status: 200, headers: new Map(), json: async () => body, text: async () => JSON.stringify(body) };
      r.clone = () => r;
      return r as Response;
    }));

    render(<App />);
    const bottomNav = await screen.findByRole('navigation', { name: '移动端主导航' });
    expect(bottomNav).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: '协同交付' })).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /全部/ }));
    const moreDialog = await screen.findByRole('dialog', { name: '全部功能与工作区' });
    expect(moreDialog).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(within(moreDialog).getByRole('button', { name: /同步服务端/ }));
    });
    expect(await screen.findByRole('dialog', { name: '同步服务端与运行时连接配置' })).toBeInTheDocument();
  });
});
