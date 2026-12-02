import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import CliAuthorization, { cliCallbackDestination, validCliCallback } from '../components/CliAuthorization';

const state = 'a'.repeat(32);
const callback = 'http://127.0.0.1:45678/callback';

beforeEach(() => vi.stubGlobal('fetch', vi.fn()));
afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState({}, '', '/');
});

describe('CLI browser authorization', () => {
  it('accepts local or RFC1918 callback and rejects public or malformed targets', () => {
    expect(validCliCallback(callback)).toBe(true);
    expect(validCliCallback('http://192.168.36.129:45678/callback')).toBe(true);
    for (const invalid of [
      'http://evil.com:45678/callback', 'https://127.0.0.1:45678/callback',
      'http://127.0.0.1:45678/callback?x=1', 'http://999.999.999.999:45678/callback',
      'http://127.0.0.1:45678/other',
    ]) expect(validCliCallback(invalid)).toBe(false);
    expect(cliCallbackDestination(callback, 'one-time-code', state)).toBe(
      `${callback}?code=one-time-code&state=${state}`,
    );
  });

  it('requires explicit confirmation before requesting a grant', async () => {
    window.history.replaceState({}, '', `/auth/cli?callback_url=${encodeURIComponent(callback)}&state=${state}`);
    vi.mocked(fetch).mockRejectedValueOnce(new Error('network unavailable'));
    render(<CliAuthorization user={{ id: 'alice', name: 'Alice' }} />);
    expect(screen.getByText('Alice')).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '确认授权' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/auth/cli-grants', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ callback_url: callback, state }),
    })));
  });

  it('blocks malformed callback before an API request', () => {
    window.history.replaceState({}, '', `/auth/cli?callback_url=${encodeURIComponent('http://evil.com:1234/callback')}&state=${state}`);
    render(<CliAuthorization user={{ id: 'alice', name: 'Alice' }} />);
    expect(screen.getByRole('alert')).toHaveTextContent('回调地址或随机校验值无效');
    expect(screen.getByRole('button', { name: '确认授权' })).toBeDisabled();
    expect(fetch).not.toHaveBeenCalled();
  });
});
