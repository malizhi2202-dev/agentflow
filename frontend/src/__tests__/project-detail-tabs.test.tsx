import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectDetail from '../pages/ProjectDetail';

const spies = vi.hoisted(() => ({ fetchMetrics: vi.fn() }));

vi.mock('../stores/projects', () => ({
  useProjects: () => ({
    projects: [{ id: 1, name: '示例项目', status: 'pending', owner_id: 'alice', agent_id: 7,
      orchestration_id: null, parsed_summary: '需要完成一次发布验证', created_at: '2026-10-28T00:00:00' }],
    fetchProjects: vi.fn(), executeProject: vi.fn(), stopProject: vi.fn(),
  }),
}));
vi.mock('../stores/agents', () => ({
  useAgents: () => ({ agents: [{ id: 7, name: '发布 Agent', model_name: 'test', runtime: 'hermes', workflow_ids: [] }], fetchAgents: vi.fn() }),
}));
vi.mock('../stores/workflows', () => ({ useWorkflows: () => ({ workflows: [], fetchWorkflows: vi.fn() }) }));
vi.mock('../stores/metrics', () => ({
  useMetrics: () => ({ data: {}, fetchMetrics: spies.fetchMetrics }),
}));
vi.mock('../components/ChatWindow', () => ({ default: () => <div data-testid="project-chat-window" /> }));
vi.mock('../components/EntityBreakdownPanel', () => ({ default: () => <div data-testid="entity-breakdown" /> }));

afterEach(() => {
  vi.unstubAllGlobals();
  spies.fetchMetrics.mockClear();
});

describe('ProjectDetail tabs', () => {
  it('支持键盘切换，聊天面板保持挂载且分区切换不触发额外指标请求', () => {
    const fetchMock = vi.fn(async (url: string) => { void url; return { json: async () => ({ sessions: [] }) }; });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);

    const tabs = screen.getByRole('tablist', { name: '项目详情分区' });
    expect(tabs).toBeInTheDocument();
    const overview = screen.getByRole('tab', { name: '概览' });
    fireEvent.keyDown(overview, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: '对话' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('project-chat-window')).toBeInTheDocument();

    fireEvent.keyDown(screen.getByRole('tab', { name: '对话' }), { key: 'End' });
    expect(screen.getByRole('tab', { name: '历史' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByTestId('project-chat-window')).toBeInTheDocument();
    expect(spies.fetchMetrics).not.toHaveBeenCalled();
  });

  it('Agent 详情数据在离开后再进入时只读取一次', async () => {
    const fetchMock = vi.fn(async (url: string) => { void url; return { json: async () => ({ sessions: [] }) }; });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectDetail projectId={1} onBack={vi.fn()} />);

    fireEvent.click(screen.getByRole('tab', { name: 'Agent' }));
    fireEvent.click(screen.getByRole('tab', { name: '概览' }));
    fireEvent.click(screen.getByRole('tab', { name: 'Agent' }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/metrics/project/1/breakdown'))).toHaveLength(1);
      expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/metrics/sessions'))).toHaveLength(1);
    });
  });
});
