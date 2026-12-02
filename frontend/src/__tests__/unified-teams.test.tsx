import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import Teams from '../pages/Teams';
import { useTeams } from '../stores/teams';

const fetchAgents = vi.hoisted(() => vi.fn());
const authState = vi.hoisted(() => ({ currentUser: { id: 'admin' }, isAdmin: true }));
vi.mock('../stores/auth', () => ({ useAuth: (selector: any) => selector(authState) }));
vi.mock('../stores/agents', () => ({ useAgents: () => ({ agents: [
  { id: 6, name: '交付总调度', owner_id: 'admin', visibility: 'private', status: 'active' },
  { id: 22, name: '代码评审', owner_id: 'admin', visibility: 'private', status: 'active' },
], fetchAgents }) }));
vi.mock('../utils/requestDedup', () => ({
  safeFetch: vi.fn(async () => ({ ok: true, data: { users: [], tasks: [] } })),
  dedupedFetch: (url: string, init?: RequestInit) => globalThis.fetch(url, init),
  invalidateCache: vi.fn(),
}));

const team = {
  id: 21, slug: 'delivery', name: '研发交付团队', description: '', owner_user_id: 'admin',
  status: 'active' as const, visibility: 'private' as const, leader_agent_id: 6, leader_name: '交付总调度', instructions: '交付与评审',
  member_count: 1, agent_count: 2,
  quota: { max_members: 20, max_agents: 10, max_workflows: 5, token_soft_limit: 80000, token_hard_limit: 100000 },
  created_at: '', updated_at: '',
};

beforeEach(() => {
  authState.currentUser = { id: 'admin' };
  authState.isAdmin = true;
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

afterEach(() => vi.unstubAllGlobals());

describe('统一团队页', () => {
  it('从团队卡片进入成员分区并展示领导者、Agent 与评审角色', async () => {
    render(<Teams />);
    expect(screen.getByRole('button', { name: '打开团队 研发交付团队' })).toBeInTheDocument();
    expect(screen.getByText('交付与评审')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '打开团队 研发交付团队' }));
    fireEvent.click(await screen.findByRole('button', { name: '成员与 Agent' }));
    await waitFor(() => expect(screen.getByRole('region', { name: '团队 Agent' })).toBeInTheDocument());
    expect(screen.queryByRole('combobox', { name: '成员角色' })).not.toBeInTheDocument();
    expect(screen.getByText('加入后身份为成员；拥有者通过转让产生，领导者从 Agent 中指定。')).toBeInTheDocument();
    expect(screen.getByText('代码评审')).toBeInTheDocument();
    expect(screen.getByText('评审')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: '选择 Agent 加入团队' })).toBeInTheDocument();
  });

  it('团队拥有者可以切换公开范围，公开查看者只能看到范围', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ team }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    const ownerView = render(<Teams />);
    fireEvent.click(screen.getByRole('button', { name: '打开团队 研发交付团队' }));
    const scope = await screen.findByRole('combobox', { name: '团队公开范围' });
    fireEvent.change(scope, { target: { value: 'public' } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/teams/delivery/visibility', expect.objectContaining({ method: 'PUT' }),
    ));

    ownerView.unmount();
    authState.currentUser = { id: 'bob' };
    authState.isAdmin = false;
    useTeams.setState({
      teams: [{ ...team, visibility: 'public' }], detail: null,
      fetchTeamDetail: async () => useTeams.setState({ detail: {
        team: { ...team, visibility: 'public' }, members: [], agent_members: [],
        assets: { agents: [], tools: [], knowledge_sources: [], domains: [] },
      } }),
    });
    render(<Teams />);
    fireEvent.click(screen.getByRole('button', { name: '打开团队 研发交付团队' }));
    expect(await screen.findByText('公开')).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: '团队公开范围' })).not.toBeInTheDocument();
  });
});
