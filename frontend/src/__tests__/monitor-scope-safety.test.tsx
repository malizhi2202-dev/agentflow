import { describe, it, expect, vi, afterEach } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import MonitoringDashboard, { EntityTable } from '../pages/MonitoringDashboard';
import MonitorFilters from '../components/monitor/MonitorFilters';
import { safeFetch } from '../utils/requestDedup';
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn() }));
vi.mock('recharts', () => ({ ResponsiveContainer: () => null, AreaChart: () => null, Area: () => null, LineChart: () => null, Line: () => null, XAxis: () => null, YAxis: () => null, CartesianGrid: () => null, Tooltip: () => null }));
afterEach(() => { cleanup(); vi.useRealTimers(); });
it('shows unknown aggregate usage as unreported rather than zero', () => {
  render(<EntityTable title="Usage" color="blue" overallTokens={null} items={[]} />);
  expect(screen.getByText('0 项 · 未上报')).toBeTruthy();
});
it('hides old-scope metrics while new-filter requests are unresolved', async () => {
  vi.mocked(safeFetch).mockImplementation(async (url: string) => url.includes('minutes=60') ? new Promise(() => {}) : ({ ok: true, data: url.includes('/summary') ? { total_tokens: 98765, tools: [], series: [] } : {} } as any));
  render(<MonitoringDashboard />);
  await screen.findByText('98,765');
  fireEvent.change(screen.getByLabelText('监控时间范围'), { target: { value: '60' } });
  expect(screen.queryByText('98,765')).toBeNull();
});
it('hides tasks from previous project before the debounce resolves', async () => {
  vi.useFakeTimers();
  vi.mocked(safeFetch).mockResolvedValue({ ok: true, data: { tasks: [{ id: 8, title: 'Old project task' }] } } as any);
  const { rerender } = render(<MonitorFilters value={{ minutes: 60, projectId: 1 }} onChange={vi.fn()} />);
  await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  fireEvent.click(screen.getByRole('button', { name: '任务筛选' }));
  expect(screen.getByRole('option', { name: /Old project task/ })).toBeTruthy();
  rerender(<MonitorFilters value={{ minutes: 60, projectId: 2 }} onChange={vi.fn()} />);
  expect(screen.queryByRole('option', { name: /Old project task/ })).toBeNull();
});
