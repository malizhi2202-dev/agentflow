import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Onboarding from '../components/Onboarding';
import type { UserInfo } from '../stores/auth';

const user = { id: 'new-user', name: '新用户', role: 'member', project_ids: [], custom_permissions: [],
  created_at: '', active: true, onboarded_at: null } as UserInfo;
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status,
  headers: { 'Content-Type': 'application/json' } });

afterEach(() => vi.unstubAllGlobals());

describe('Onboarding', () => {
  it('saves the draft before completing a member workspace and resumes at the runtime step', async () => {
    const onFinished = vi.fn();
    const fetchMock = vi.fn(async (url: string, _options?: RequestInit) => {
      void _options;
      if (url === '/api/runtimes') return response({ runtimes: [] });
      if (url === '/api/me/onboarding') return response(user);
      if (url === '/api/me/onboarding/complete') return response({ ...user, onboarded_at: '2026-11-29T00:00:00Z' });
      throw new Error(`unexpected ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Onboarding user={user} workspaces={[{ id: 3, name: '研发' }]} workspaceId={3}
      creationDisabled={false} onFinished={onFinished} />);

    fireEvent.change(screen.getByPlaceholderText('例如：开发者、项目负责人'), { target: { value: '开发者' } });
    fireEvent.click(screen.getByRole('button', { name: /进入工作台/ }));
    await waitFor(() => expect(onFinished).toHaveBeenCalledWith(expect.objectContaining({ onboarded_at: '2026-11-29T00:00:00Z' })));
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(expect.arrayContaining([
      '/api/runtimes', '/api/me/onboarding', '/api/me/onboarding/complete',
    ]));
    const patch = fetchMock.mock.calls.find(([url]) => url === '/api/me/onboarding')?.[1] as RequestInit;
    expect(JSON.parse(String(patch.body)).questionnaire.role).toBe('开发者');
  });

  it('cannot finish before joining a workspace', () => {
    vi.stubGlobal('fetch', vi.fn());
    render(<Onboarding user={user} workspaces={[]} workspaceId={null}
      creationDisabled={true} onFinished={vi.fn()} />);
    expect(screen.queryByRole('button', { name: /进入工作台/ })).toBeNull();
    expect(screen.getByRole('button', { name: /查看邀请/ })).toBeTruthy();
  });

  it('opens a private Mika conversation with the selected DSh runtime', async () => {
    const onFinished = vi.fn();
    const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
      if (url === '/api/runtimes') return response({ runtimes: [
        { id: 8, display_name: '本机 DSh', cli: 'dsh', mine: true, status: 'online', chat_execution_ready: true },
        { id: 9, display_name: '本机 Codex', cli: 'codex', mine: true, status: 'online', chat_execution_ready: true },
      ] });
      if (url.startsWith('/api/me/onboarding/mika?')) return response({ available: false });
      if (url === '/api/me/onboarding' && options?.method === 'PATCH') return response(user);
      if (url === '/api/me/onboarding/mika') return response({ conversation_id: 42,
        user: { ...user, onboarded_at: '2026-11-29T00:00:00Z' } });
      throw new Error(`unexpected ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<Onboarding user={user} workspaces={[{ id: 3, name: '研发' }]} workspaceId={3}
      creationDisabled={false} onFinished={onFinished} />);
    const runtime = await screen.findByLabelText('选择用于 Mika 的运行时') as HTMLSelectElement;
    await waitFor(() => expect(runtime.value).toBe('8'));
    expect(Array.from(runtime.options).map(option => option.value)).toEqual(['8']);
    fireEvent.click(await screen.findByRole('button', { name: /与 Mika 开始对话/ }));
    await waitFor(() => expect(onFinished).toHaveBeenCalledWith(
      expect.objectContaining({ onboarded_at: '2026-11-29T00:00:00Z' }), undefined, 42));
    const call = fetchMock.mock.calls.find(([url, options]) => url === '/api/me/onboarding/mika' && options?.method === 'POST');
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({ workspace_id: 3, runtime_id: 8 });
  });
});
