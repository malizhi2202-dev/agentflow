import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import LoginPage from '../pages/LoginPage';

function jsonResponse(body: unknown, ok = true) {
  return Promise.resolve({ ok, json: async () => body });
}

describe('LoginPage public deployment config', () => {
  it('switches languages without clearing the form or reloading users', async () => {
    const fetchMock = vi.fn().mockReturnValue(jsonResponse({}));
    vi.stubGlobal('fetch', fetchMock);
    render(<LoginPage />);
    fireEvent.change(await screen.findByLabelText('用户 ID'), { target: { value: 'alice' } });
    fireEvent.change(screen.getByLabelText('界面语言'), { target: { value: 'en' } });
    expect(screen.getByText('Welcome back')).toBeTruthy();
    expect((screen.getByLabelText('User ID') as HTMLInputElement).value).toBe('alice');
    expect(document.documentElement.lang).toBe('en');
    expect(localStorage.getItem('agentflow.language')).toBe('en');
    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'zh-CN' } });
    expect(screen.getByText('欢迎回来')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  afterEach(() => {
    cleanup();
    window.history.replaceState(null, '', '/');
    vi.unstubAllGlobals();
  });

  it('distinguishes a proxy outage from rejected credentials without retrying login', async () => {
    const fetchMock = vi.fn().mockReturnValueOnce(jsonResponse({}))
      .mockResolvedValueOnce(new Response('', { status: 502 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail:'用户名或口令错误' }), { status: 401 }));
    vi.stubGlobal('fetch', fetchMock);
    render(<LoginPage />);
    fireEvent.change(await screen.findByLabelText('用户 ID'), { target: { value:'alice' } });
    fireEvent.click(screen.getByText('继续'));
    fireEvent.change(screen.getByLabelText('密码'), { target: { value:'test' } });
    fireEvent.click(screen.getByText('登录'));
    expect(await screen.findByText(/登录服务暂时不可用/)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByText('登录'));
    expect(await screen.findByText('用户名或口令错误')).toBeTruthy();
  });

  it('uses a standalone login URL while preserving the original page on refresh', async () => {
    window.history.replaceState(null, '', '/tasks?mine=true');
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(jsonResponse({})));
    const page = render(<LoginPage />);
    await screen.findByLabelText('用户 ID');
    expect(window.location.pathname).toBe('/login');
    page.unmount();
    render(<LoginPage />);
    await screen.findByLabelText('用户 ID');
    expect(window.history.state.returnTo).toBe('/tasks?mine=true');
  });

  it('does not request the user directory when deployment keeps it private', async () => {
    const fetchMock = vi.fn().mockReturnValue(jsonResponse({
      feature_flags: { anonymous_user_directory: false },
    }));
    vi.stubGlobal('fetch', fetchMock);

    render(<LoginPage />);

    expect(await screen.findByText('当前部署不公开用户列表，请输入用户 ID')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith('/api/config', { cache: 'no-store' });
  });

  it('loads directory only when public config enables it', async () => {
    const fetchMock = vi.fn()
      .mockReturnValueOnce(jsonResponse({
        feature_flags: { anonymous_user_directory: true },
      }))
      .mockReturnValueOnce(jsonResponse({ users: [{ id: 'alice', name: 'Alice', role: 'member' }] }));
    vi.stubGlobal('fetch', fetchMock);

    render(<LoginPage />);

    expect(await screen.findByText('Alice')).toBeTruthy();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(fetchMock.mock.calls[1][0]).toBe('/api/auth/list');
  });
});
