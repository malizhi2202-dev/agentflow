import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Teams from '../pages/Teams';
import { useTeams } from '../stores/teams';

const fetchAgents = vi.hoisted(() => vi.fn());
vi.mock('../stores/auth', () => ({ useAuth: (selector: any) => selector({ currentUser: { id: 'admin' }, isAdmin: true }) }));
vi.mock('../stores/agents', () => ({ useAgents: () => ({ agents: [
  { id: 6, name: '交付总调度', owner_id: 'admin', visibility: 'private', status: 'active' },
  { id: 22, name: '代码评审', owner_id: 'admin', visibility: 'private', status: 'active' },
], fetchAgents }) }));
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn(async () => ({ ok: true, data: { users: [], tasks: [] } })) }));

const team = {
  id: 21, slug: 'delivery', name: '研发交付小队', description: '', owner_user_id: 'admin',
  status: 'active' as const, leader_agent_id: 6, leader_name: '交付总调度', instructions: '交付与评审',
  member_count: 1, agent_count: 2,
  quota: { max_members: 20, max_agents: 10, max_workflows: 5, token_soft_limit: 80000, token_hard_limit: 100000 },
  created_at: '', updated_at: '',
};

beforeEach(() => {
  useTeams.setState({
    teams: [team], teamsLoading: false, teamsError: null, detail: null, detailLoading: false, detailError: null,
    fetchTeams: async () => {}, fetchTeamDetail: async () => useTeams.setState({ detail: {
      team, members: [{ id: 1, team_id: 21, user_id: 'admin', role: 'owner', created_at: '' }],
      agent_members: [
        { id: 1, team_id: 21, agent_id: 6, name: '交付总调度', role: 'leader', status: 'active', runtime: 'hermes', model_name: 'default' },
        { id: 2, team_id: 21, agent_id: 22, name: '代码评审', role: 'expert-reviewer', status: 'active', runtime: 'hermes', model_name: 'default' },
      ],
      assets: { agents: [], tools: [], knowledge_sources: [], domains: [] },
    } }),
  });
});

describe('统一团队页', () => {
  it('从统一卡片进入详情并展示原小队的 Leader、Agent 与评审角色', async () => {
    render(<Teams />);
    expect(screen.getByRole('button', { name: '打开团队 研发交付小队' })).toBeInTheDocument();
    expect(screen.getByText('交付与评审')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '打开团队 研发交付小队' }));
    await waitFor(() => expect(screen.getByRole('region', { name: '团队 Agent' })).toBeInTheDocument());
    expect(screen.getByText('代码评审')).toBeInTheDocument();
    expect(screen.getByText('评审')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: '选择 Agent 加入团队' })).toBeInTheDocument();
  });
});
