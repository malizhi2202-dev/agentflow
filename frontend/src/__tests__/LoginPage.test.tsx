import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import LoginPage from '../pages/LoginPage';

function jsonResponse(body: unknown, ok = true) {
  return Promise.resolve({ ok, json: async () => body });
}

describe('LoginPage public deployment config', () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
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
