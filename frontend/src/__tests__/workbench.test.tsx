/**
 * 工作台 · 变更总览（原型 workbench.html 结构）：
 * ① 4 张统计卡 + 五句主线 + 进行中卡 + 全部变更表；按最近活动排序；
 * ② 点行/详情进只读「变更详情」；
 * ③ 无变更显示空态（不伪造卡片/表格）；
 * ④ 请求失败显示失败原因 + 重试。
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import Workbench from '../pages/Workbench';
import { useChanges, type ChangeItem } from '../stores/changes';
import { invalidateCache } from '../utils/requestDedup';
import { flushImmediateEffects } from './flush-immediate-effects';

function change(id: string, updated_at: string, extra: Partial<ChangeItem> = {}): ChangeItem {
  return {
    id, title: `${id} 标题`, phase: '4-dev', phase_name: '4-dev', progress: '1/2', progress_pct: 50,
    status: 'active', priority: 'P1', interrupted: false, updated_at,
    task_stats: { total: 2, done: 1, in_progress: 1, blocked: 0, auto: 1, manual: 1 },
    gate_stats: { total: 3, passed: 2, rejected: 0, conditional: 0, pending: 1 },
    next_action: '进入下一阶段', blockers: [], v1_count: 0, v2_count: 0, risk_count: 0, ...extra,
  };
}

function stubFetch(payload: unknown) {
  vi.stubGlobal('fetch', vi.fn(async () => {
    const res: any = {
      ok: true, status: 200, headers: new Map(),
      json: async () => payload, text: async () => JSON.stringify(payload),
    };
    res.clone = () => res;
    return res as Response;
  }));
}

describe('工作台 · 变更总览', () => {
  beforeEach(() => {
    invalidateCache();
    useChanges.setState({ changes: [], summary: null, loading: false, error: null, filter: { q: '', status: 'all', phase: 'all' } });
  });
  afterEach(() => { vi.unstubAllGlobals(); invalidateCache(); });

  it('工作台场景入口使用当前导航，项目不要求绑定 Agent 或工作流', async () => {
    stubFetch({ projects: [], changes: [], summary: null });
    const onNavigate = vi.fn();
    render(<Workbench onNavigate={onNavigate} />);
    await flushImmediateEffects(globalThis.fetch as any);
    expect(screen.getByText(/项目、Agent 和场景/)).toBeInTheDocument();
    expect(screen.getByText(/创建项目后，可以在项目里组织任务和成员/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('场景').closest('button')!);
    expect(onNavigate).toHaveBeenCalledWith('orchestration');
    fireEvent.click(screen.getByRole('button', { name: /创建场景/ }));
    expect(onNavigate).toHaveBeenLastCalledWith('orchestration');
  });

  it('渲染统计卡/五句主线/进行中卡/全部变更表，并按最近活动排序', async () => {
    stubFetch({ changes: [change('old', '2026-11-01'), change('new', '2026-11-09')], summary: null });
    render(<Workbench />);
    fireEvent.click(screen.getByRole('button', { name: '打开历史变更' }));
    await waitFor(() => expect(screen.getByText('全部变更')).toBeInTheDocument());
    // 4 张统计卡
    const stats = within(screen.getByLabelText('工作台指标'));
    for (const label of ['进行中', '阻塞', '近 7 天更新', 'Agent 在线']) {
      expect(stats.getByText(label)).toBeInTheDocument();
    }
    // 五句主线
    expect(screen.getByText('任务 · 项目组织')).toBeInTheDocument();
    // 表格按最近活动排序
    const table = screen.getByRole('table');
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows.map(r => within(r).getAllByRole('cell')[0].textContent)).toEqual(['new', 'old']);
    // 进行中卡（阶段 ≠ 7-integration）×2
    expect(screen.getAllByText(/任务完成 · 更新于/)).toHaveLength(2);
  });

  it('点表格行打开只读变更详情', async () => {
    stubFetch({ changes: [change('new', '2026-11-09')], summary: null });
    render(<Workbench />);
    fireEvent.click(screen.getByRole('button', { name: '打开历史变更' }));
    const table = await screen.findByRole('table');
    fireEvent.click(within(table).getAllByRole('row')[1]);
    expect(screen.getByLabelText('变更详情')).toBeInTheDocument();
    expect(screen.getByText('下一步：进入下一阶段')).toBeInTheDocument();
  });

  it('无变更时显示空态而非伪造卡片或表格', async () => {
    stubFetch({ changes: [], summary: null });
    render(<Workbench />);
    fireEvent.click(screen.getByRole('button', { name: '打开历史变更' }));
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('暂无变更'));
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('请求失败时显示失败原因并可重试', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 500, headers: new Map(), json: async () => ({}), text: async () => '' } as any)));
    render(<Workbench />);
    fireEvent.click(screen.getByRole('button', { name: '打开历史变更' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('加载失败'));
    expect(screen.getByRole('button', { name: '重试' })).toBeInTheDocument();
  });
});
