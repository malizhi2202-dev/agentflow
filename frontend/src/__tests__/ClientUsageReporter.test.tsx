import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import ClientUsageReporter, { setClientUsageDisabled } from '../components/ClientUsageReporter';

describe('ClientUsageReporter', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
    vi.stubGlobal('crypto', { randomUUID: () => '7d444840-9dc0-11d1-b245-5ffdce74fad2' });
  });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it('reports only after login and stores a successful daily marker', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true } as Response);
    const { rerender } = render(<ClientUsageReporter userId={null} />);
    expect(fetchMock).not.toHaveBeenCalled();
    rerender(<ClientUsageReporter userId="alice" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock).toHaveBeenCalledWith('/api/client-usage', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ install_id: '7d444840-9dc0-11d1-b245-5ffdce74fad2' }),
    }));
    rerender(<ClientUsageReporter userId="alice" />);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('honors the local opt-out and best-effort failure does not persist a daily marker', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('offline'));
    setClientUsageDisabled(true);
    const { rerender } = render(<ClientUsageReporter userId="alice" />);
    expect(fetchMock).not.toHaveBeenCalled();
    setClientUsageDisabled(false);
    rerender(<ClientUsageReporter userId={null} />);
    rerender(<ClientUsageReporter userId="alice" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(localStorage.getItem('agentflow:client-usage-reported:v1:alice:7d444840-9dc0-11d1-b245-5ffdce74fad2')).toBeNull();
  });
});
