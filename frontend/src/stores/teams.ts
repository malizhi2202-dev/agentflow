/** 统一团队状态：成员、Agent 编组、Leader 派发与资产；Squad 方法只兼容旧入口。 */
import { create } from 'zustand';
import { safeFetch, dedupedFetch, invalidateCache } from '../utils/requestDedup';

export type TeamStatus = 'active' | 'paused' | 'archived';
export const MEMBER_ROLES = ['owner', 'member'] as const;
export type MemberRole = (typeof MEMBER_ROLES)[number];
export const ASSET_KINDS = ['agents', 'tools', 'knowledge_sources', 'domains'] as const;
export type AssetKind = (typeof ASSET_KINDS)[number];

export const ASSET_LABEL: Record<AssetKind, string> = {
  agents: 'Agent', tools: '工具',
  knowledge_sources: '知识源', domains: '域',
};

export interface TeamQuota {
  token_soft_limit: number; token_hard_limit: number;
  max_agents: number; max_workflows: number; max_members: number;
}

export interface TeamSummary {
  id: number; slug: string; name: string; description: string;
  owner_user_id: string; status: TeamStatus; quota: TeamQuota;
  visibility?: 'private' | 'public';
  leader_agent_id?: number | null; leader_name?: string | null; leader_status?: string | null; instructions?: string;
  member_count?: number; asset_counts?: Record<string, number>;
  agent_count?: number;
  role?: MemberRole | null;
  created_at: string; updated_at: string;
}

export interface TeamMember { id: number; team_id: number; user_id: string; role: MemberRole; created_at: string }
export interface AssetRow { id: number; name: string; owner_id: string | null; owner_kind: string; team_id: number | null }
export type AssetMap = Record<AssetKind, AssetRow[]>;
export interface TeamAgentMember { id: number; team_id: number; agent_id: number; role: string; name: string; status: string; runtime: string; model_name: string }
export interface TeamDetail { team: TeamSummary; members: TeamMember[]; agent_members: TeamAgentMember[]; assets: AssetMap }

export interface SquadMember { id: number; squad_id: number; member_kind: 'agent' | 'member'; member_id: string }
export interface Squad {
  id: number; slug: string; name: string; leader_agent_id: number;
  instructions: string; status: string; created_by: string;
  archive_reason: string; archived_at: string | null;
  leader_name?: string | null; leader_archived?: boolean;
  members?: SquadMember[];
  created_at: string; updated_at: string;
}

type WriteResult = { ok: boolean; data?: any; error?: string };

async function writeJson(url: string, body?: unknown, method: 'POST' | 'PUT' | 'DELETE' = 'POST'): Promise<WriteResult> {
  try {
    const res = await dedupedFetch(url, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    invalidateCache();
    const data = await res.json().catch(() => ({}));
    if (!res.ok) return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
    return { ok: true, data };
  } catch (err: any) {
    return { ok: false, error: err?.message || '网络错误' };
  }
}

interface TeamsState {
  teams: TeamSummary[];
  teamsError: string | null;
  teamsLoading: boolean;
  detail: TeamDetail | null;
  detailError: string | null;
  detailLoading: boolean;
  squads: Squad[];
  squadsError: string | null;
  squadsLoading: boolean;

  fetchTeams: () => Promise<void>;
  createTeam: (payload: {
    slug: string; name: string; description?: string; owner_user_id?: string;
    quotas?: Partial<Pick<TeamQuota, 'max_agents' | 'max_workflows' | 'max_members'>>;
  }) => Promise<WriteResult>;
  fetchTeamDetail: (ref: string) => Promise<void>;
  clearDetail: () => void;
  setTeamVisibility: (ref: string, visibility: 'private' | 'public') => Promise<WriteResult>;
  setTeamStatus: (ref: string, status: TeamStatus) => Promise<WriteResult>;
  updateExecutionProfile: (ref: string, leaderAgentId: number | null, instructions: string) => Promise<WriteResult>;
  addMember: (ref: string, userId: string, role: MemberRole) => Promise<WriteResult>;
  removeMember: (ref: string, userId: string) => Promise<WriteResult>;
  addAgentMember: (ref: string, agentId: number) => Promise<WriteResult>;
  removeAgentMember: (ref: string, agentId: number) => Promise<WriteResult>;
  assignTeam: (ref: string, taskId: number) => Promise<WriteResult>;
  transferOwner: (ref: string, newOwner: string, confirm: boolean) => Promise<WriteResult>;
  claimAsset: (ref: string, kind: AssetKind, assetId: number) => Promise<WriteResult>;
  releaseAsset: (ref: string, kind: AssetKind, assetId: number) => Promise<WriteResult>;

  fetchSquads: () => Promise<void>;
  createSquad: (payload: { slug: string; name: string; leader_agent_id: number; instructions?: string }) => Promise<WriteResult>;
  addSquadMember: (ref: string, kind: 'agent' | 'member', memberId: string) => Promise<WriteResult>;
  removeSquadMember: (ref: string, kind: 'agent' | 'member', memberId: string) => Promise<WriteResult>;
  archiveSquad: (ref: string, reason: string) => Promise<WriteResult>;
}

export const useTeams = create<TeamsState>((set, get) => ({
  teams: [], teamsError: null, teamsLoading: false,
  detail: null, detailError: null, detailLoading: false,
  squads: [], squadsError: null, squadsLoading: false,

  fetchTeams: async () => {
    set({ teamsLoading: true, teamsError: null });
    const result = await safeFetch('/api/teams');
    if (!result.ok) {
      set({ teamsLoading: false, teamsError: result.error || '团队读取失败' });
      return;
    }
    set({ teams: result.data?.teams || [], teamsLoading: false, teamsError: null });
  },

  createTeam: async (payload) => {
    const out = await writeJson('/api/teams', payload);
    if (out.ok) {
      await get().fetchTeams();
      const slug = out.data?.team?.slug;
      if (slug) await get().fetchTeamDetail(slug);
    }
    return out;
  },

  fetchTeamDetail: async (ref) => {
    set({ detailLoading: true, detailError: null });
    const result = await safeFetch(`/api/teams/${encodeURIComponent(ref)}`);
    if (!result.ok) {
      set({ detailLoading: false, detailError: result.error || '团队详情读取失败' });
      return;
    }
    set({
      detail: {
        team: result.data?.team,
        members: result.data?.members || [],
        agent_members: result.data?.agent_members || [],
        assets: result.data?.assets || {},
      },
      detailLoading: false, detailError: null,
    });
  },

  clearDetail: () => set({ detail: null, detailError: null }),

  setTeamVisibility: async (ref, visibility) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/visibility`, { visibility }, 'PUT');
    if (out.ok) { await get().fetchTeams(); await get().fetchTeamDetail(ref); }
    return out;
  },

  setTeamStatus: async (ref, status) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/status`, { status });
    if (out.ok) { await get().fetchTeams(); await get().fetchTeamDetail(ref); }
    return out;
  },

  updateExecutionProfile: async (ref, leaderAgentId, instructions) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/execution`, {
      leader_agent_id: leaderAgentId, instructions,
    }, 'PUT');
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  addMember: async (ref, userId, role) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/members`, { user_id: userId, role });
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  removeMember: async (ref, userId) => {
    const out = await writeJson(
      `/api/teams/${encodeURIComponent(ref)}/members/${encodeURIComponent(userId)}`, undefined, 'DELETE',
    );
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  addAgentMember: async (ref, agentId) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/agents`, { agent_id: agentId });
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  removeAgentMember: async (ref, agentId) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/agents/${agentId}`, undefined, 'DELETE');
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  assignTeam: async (ref, taskId) => writeJson(`/api/teams/${encodeURIComponent(ref)}/assign`, { task_id: taskId }),

  transferOwner: async (ref, newOwner, confirm) => {
    const out = await writeJson(`/api/teams/${encodeURIComponent(ref)}/transfer-owner`, {
      new_owner: newOwner, confirm,
    });
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  claimAsset: async (ref, kind, assetId) => {
    const out = await writeJson(
      `/api/teams/${encodeURIComponent(ref)}/assets/${kind}/${assetId}/claim`, {},
    );
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  releaseAsset: async (ref, kind, assetId) => {
    const out = await writeJson(
      `/api/teams/${encodeURIComponent(ref)}/assets/${kind}/${assetId}/release`, {},
    );
    if (out.ok) { await get().fetchTeamDetail(ref); await get().fetchTeams(); }
    return out;
  },

  fetchSquads: async () => {
    set({ squadsLoading: true, squadsError: null });
    const result = await safeFetch('/api/squads');
    if (!result.ok) {
      set({ squadsLoading: false, squadsError: result.error || '小队读取失败' });
      return;
    }
    set({ squads: result.data?.squads || [], squadsLoading: false, squadsError: null });
  },

  createSquad: async (payload) => {
    const out = await writeJson('/api/squads', payload);
    if (out.ok) await get().fetchSquads();
    return out;
  },

  addSquadMember: async (ref, kind, memberId) => {
    const out = await writeJson(`/api/squads/${encodeURIComponent(ref)}/members`, {
      member_kind: kind, member_id: memberId,
    });
    if (out.ok) await get().fetchSquads();
    return out;
  },

  removeSquadMember: async (ref, kind, memberId) => {
    const out = await writeJson(
      `/api/squads/${encodeURIComponent(ref)}/members/${kind}/${encodeURIComponent(memberId)}`,
      undefined, 'DELETE',
    );
    if (out.ok) await get().fetchSquads();
    return out;
  },

  archiveSquad: async (ref) => {
    // 后端 archive_squad(squad) 不收 reason（归档原因由审计侧记），这里保持无 body
    const out = await writeJson(`/api/squads/${encodeURIComponent(ref)}/archive`);
    if (out.ok) await get().fetchSquads();
    return out;
  },
}));
