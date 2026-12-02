import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import PersonalAccessTokens from '../components/PersonalAccessTokens';

const token = {
  id: 7, name: 'build runner', token_prefix: 'af_pat_abc', scopes: ['project:read'],
  created_at: '2026-11-20T10:00:00', expires_at: '2027-02-18T10:00:00', last_used_at: null,
};

beforeEach(() => vi.stubGlobal('fetch', vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe('PersonalAccessTokens', () => {
  it('lists only redacted token metadata', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [token], total: 1 })));
    render(<PersonalAccessTokens permissions={['project:read']} />);
    expect(await screen.findByText('build runner')).toBeInTheDocument();
    expect(screen.getByText(/af_pat_abc/)).toBeInTheDocument();
    expect(screen.queryByText(/af_pat_abc.*[A-Za-z0-9_-]{24}/)).not.toBeInTheDocument();
  });

  it('creates a least-privilege token and keeps the secret visible until confirmed stored', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [], total: 0 })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true, token: { ...token, token: 'af_pat_once_only' } })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [token], total: 1 })));
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    render(<PersonalAccessTokens permissions={['project:read', 'project:write']} />);
    fireEvent.change(await screen.findByLabelText('令牌名称'), { target: { value: 'build runner' } });
    fireEvent.click(screen.getByRole('button', { name: '创建令牌' }));

    expect(await screen.findByText('af_pat_once_only')).toBeInTheDocument();
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/auth/tokens', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ name: 'build runner', scopes: ['project:read'], expires_days: 90 }),
    }));
    fireEvent.click(screen.getByRole('button', { name: '复制令牌' }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('af_pat_once_only'));
    expect(await screen.findByText('已复制')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '我已安全保存' })).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: /我已安全保存这个令牌/ }));
    fireEvent.click(screen.getByRole('button', { name: '我已安全保存' }));
    await waitFor(() => expect(screen.queryByText('af_pat_once_only')).not.toBeInTheDocument());
  });

  it('requires confirmation before revoking a listed token', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [token], total: 1 })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [], total: 0 })));
    render(<PersonalAccessTokens permissions={['project:read']} />);
    fireEvent.click(await screen.findByRole('button', { name: '吊销令牌 build runner' }));
    expect(screen.getByRole('dialog', { name: '确认吊销令牌' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '确定' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/auth/tokens/7', expect.objectContaining({ method: 'DELETE' })));
  });

  it('lets a member without global permissions create an identity-only token', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [], total: 0 })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true, token: { ...token, scopes: [], token: 'af_pat_member' } })))
      .mockResolvedValueOnce(new Response(JSON.stringify({ tokens: [{ ...token, scopes: [] }], total: 1 })));
    render(<PersonalAccessTokens permissions={[]} />);
    fireEvent.change(await screen.findByLabelText('令牌名称'), { target: { value: 'member-cli' } });
    expect(screen.getByText(/仅身份访问：不授予全局权限/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '创建令牌' }));
    expect(await screen.findByText('af_pat_member')).toBeInTheDocument();
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/auth/tokens', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ name: 'member-cli', scopes: [], expires_days: 90 }),
    }));
  });
});
