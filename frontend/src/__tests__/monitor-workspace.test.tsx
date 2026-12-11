import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import MonitoringDashboard from '../pages/MonitoringDashboard';
import { safeFetch } from '../utils/requestDedup';
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn() }));
vi.mock('recharts', () => ({ ResponsiveContainer: () => <div>真实趋势图</div>, AreaChart: () => null, Area: () => null, LineChart: () => null, Line: () => null, XAxis: () => null, YAxis: () => null, CartesianGrid: () => null, Tooltip: () => null }));
describe('approved monitor workspace', () => {
  beforeEach(() => { vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ ok: true, status: 200, data:
    url === '/api/projects' ? { projects: [{ id: 5, name: '真实项目' }] } : url === '/api/agents' ? { agents: [{ id: 22, name: '测试工程师' }] }
      : url.includes('/summary') ? { total_tokens: null, model_calls: 0, run_aggregates: 2, unknown_usage: 2, tools: [], series: [], failure_rate: null }
      : url.includes('/sessions') ? { total: 21, sessions: [{ id: 1, timestamp: '2026-12-09T00:00:00Z', model_name: 'actual-model', entity_type: 'agent', entity_id: 22, status: 'success', total_tokens: null, duration_ms: 0, trace_id: 'abc' }] }
      : { items: [], tasks: [], total: 0 } })); });
  it('keeps sections separate, filters by names, and paginates audit on server', async () => {
    render(<MonitoringDashboard/>);
    await screen.findByText('另有 2 条运行汇总');
    expect(screen.queryByText('最近会话审计日志 · 21 条')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '项目筛选' }));
    fireEvent.change(screen.getByRole('textbox', { name: '搜索项目' }), { target: { value: '真实' } });
    fireEvent.click(screen.getByRole('option', { name: /真实项目/ }));
    await waitFor(() => expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('/summary?') && url.includes('project_id=5'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: 'Agent筛选' }));
    fireEvent.click(screen.getByRole('option', { name: /测试工程师/ }));
    await waitFor(() => expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('/summary?') && url.includes('agent_id=22'))).toBe(true));
    fireEvent.click(screen.getByRole('tab', { name: '会话审计' }));
    expect(await screen.findByText('actual-model')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await waitFor(() => expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('/sessions?limit=20&offset=20') && url.includes('project_id=5') && url.includes('agent_id=22'))).toBe(true));
    fireEvent.click(screen.getByRole('button', { name: '查看调用链' }));
    expect(screen.getByRole('tab', { name: '调用链' }).getAttribute('aria-selected')).toBe('true');
  });
});
