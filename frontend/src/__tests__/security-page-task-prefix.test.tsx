import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import SecurityPage from '../pages/SecurityPage';

const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  const method = (init?.method || 'GET').toUpperCase();
  const body = init?.body ? JSON.parse(String(init.body)) : undefined;
  if (url === '/api/admin/security-config') {
    return { ok: true, json: async () => ({ config: { gate_pre_check: null, gate_post_check: null,
      token_soft_limit: 80000, token_hard_limit: 100000, io_filter: 'none', audit_enabled: true } }) } as Response;
  }
  if (url === '/api/admin/task-identifier-config' && method === 'GET') {
    return { ok: true, json: async () => ({ prefix: 'TASK', can_edit: true }) } as Response;
  }
  if (url === '/api/admin/task-identifier-config' && method === 'PUT') {
    return { ok: true, json: async () => ({ prefix: body.prefix, can_edit: true }) } as Response;
  }
  return { ok: false, json: async () => ({ detail: 'not found' }) } as Response;
});

beforeEach(() => {
  fetchMock.mockClear();
  vi.stubGlobal('fetch', fetchMock);
});

describe('SecurityPage task identifier prefix', () => {
  it('loads and saves the shared prefix as uppercase', async () => {
    render(<SecurityPage />);
    const input = await screen.findByRole('textbox', { name: '任务编号前缀' });
    expect(input).toHaveValue('TASK');
    fireEvent.change(input, { target: { value: 'abc9' } });
    fireEvent.click(screen.getByRole('button', { name: '保存任务编号前缀' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/admin/task-identifier-config', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ prefix: 'ABC9' }),
    })));
  });

  it('locks editing for non-admin users', async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === '/api/admin/security-config') return { ok: true, json: async () => ({ config: { gate_pre_check: null,
        gate_post_check: null, token_soft_limit: 80000, token_hard_limit: 100000, io_filter: 'none', audit_enabled: true } }) } as Response;
      return { ok: true, json: async () => ({ prefix: 'TASK', can_edit: false }) } as Response;
    });
    render(<SecurityPage />);
    const input = await screen.findByRole('textbox', { name: '任务编号前缀' });
    expect(input).toBeDisabled();
    expect(screen.getByRole('button', { name: '保存任务编号前缀' })).toBeDisabled();
  });
});
