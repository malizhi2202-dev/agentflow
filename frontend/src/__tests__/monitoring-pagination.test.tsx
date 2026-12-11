import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { EntityTable, ServerRanking } from '../pages/MonitoringDashboard';
import { safeFetch } from '../utils/requestDedup';
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn() }));

describe('monitor rankings', () => {
  it('requests the next server ranking page using the filtered total', async () => {
    vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ ok: true, status: 200, data: {
      total: 12, total_tokens: 12, items: [{ name: url.includes('offset=10') ? 'second-page' : 'first-page', tokens: 1, calls: 1, total_ms: 10 }],
    } }));
    render(<ServerRanking dimension="agents" title="Agent 消耗排行" color="blue" />);
    await screen.findByText('first-page');
    fireEvent.click(screen.getByRole('button', { name: 'Agent 消耗排行 下一页' }));
    await screen.findByText('second-page');
    expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('offset=10'))).toBe(true);
  });
  it('paginates without hiding totals or stripping model namespaces', () => {
    const items = Array.from({ length: 12 }, (_, i) => ({ name: `provider:model-${i}`, tokens: 1, calls: 1, total_ms: 10 }));
    render(<EntityTable title="模型消耗统计" items={items} color="blue" />);
    expect(screen.getByText('provider:model-0')).toBeTruthy();
    expect(screen.queryByText('provider:model-11')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '模型消耗统计 下一页' }));
    expect(screen.getByText('provider:model-11')).toBeTruthy();
    expect(screen.queryByText('provider:model-0')).toBeNull();
    expect(screen.getByText('12 项 · 12')).toBeTruthy();
  });
});
