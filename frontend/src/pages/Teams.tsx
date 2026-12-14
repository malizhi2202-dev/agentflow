import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, Bot, Crown, Plus, RefreshCw, Search, Users, UserRound, X, Save } from 'lucide-react';
import {
  useTeams, ASSET_KINDS, ASSET_LABEL,
  type AssetKind, type MemberRole, type TeamStatus,
} from '../stores/teams';
import { useAuth } from '../stores/auth';
import { useAgents, type Agent } from '../stores/agents';
import { invalidateCache, safeFetch } from '../utils/requestDedup';
import Pagination from '../components/ui/Pagination';
import TeamActivity from '../components/team/TeamActivity';
import { useClientPagination } from '../components/ui/useClientPagination';
import { taskIdentifier } from '../stores/collab';

const panel: React.CSSProperties = {
  background: 'var(--bg-panel)', border: '1px solid var(--border)',
  borderRadius: 'var(--r-sm)', padding: 10,
};
const chip: React.CSSProperties = {
  display: 'inline-block', padding: '1px 6px', borderRadius: 10,
  fontSize: 10.5, border: '1px solid var(--border)', marginRight: 4,
};
const labelStyle: React.CSSProperties = { fontSize: 11, color: 'var(--text-secondary)', display: 'block', marginBottom: 2 };
const inputStyle: React.CSSProperties = { fontSize: 12, padding: '4px 7px', width: '100%' };

const STATUS_LABEL: Record<TeamStatus, string> = {
  active: '运行中', paused: '已暂停', archived: '已归档',
};

interface DirectoryUser { id: string; name: string; role: string }
type AgentTarget = { kind: 'team' | 'squad'; ref: string };

function userLabel(users: DirectoryUser[], userId: string) {
  const user = users.find((item) => item.id === userId);
  return user ? `${user.name}（${user.id}）` : userId;
}

function roleLabel(role: MemberRole) {
  return role === 'owner' ? '拥有者' : '成员';
}

function TeamMemberCard({ member, users, archived, disabledReason, onRemove }: {
  member: { id: number; user_id: string; role: MemberRole }; users: DirectoryUser[];
  archived: boolean; disabledReason?: string; onRemove: () => void;
}) {
  const owner = member.role === 'owner';
  return (
    <article className={`team-member-card ${owner ? 'is-owner' : ''}`}>
      <span className={`member-avatar ${owner ? 'owner-avatar' : ''}`}><UserRound size={19} /></span>
      <div className="member-card-copy"><strong>{userLabel(users, member.user_id)}</strong><span>{owner ? '团队拥有者' : '团队成员 · 可查看资料和参与评论'}</span></div>
      <span className={`member-role ${member.role}`}>{roleLabel(member.role)}</span>
      <button className="icon-action danger-action" aria-label={`移除 ${userLabel(users, member.user_id)}`} disabled={archived || owner}
              title={owner ? '拥有者只能通过转让产生' : disabledReason} onClick={onRemove}><X size={15} /></button>
    </article>
  );
}

function useWrite() {
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<{ ok: boolean; error?: string }>) => {
    setErr(null);
    const out = await fn();
    if (!out.ok) setErr(out.error || '操作失败');
    return out;
  };
  return { err, setErr, run };
}

/* ────────────────────────── 团队 tab ────────────────────────── */

function TeamCreateForm({ onDone, users, currentUserId }: {
  onDone: () => void; users: DirectoryUser[]; currentUserId: string;
}) {
  const uiText = useTranslation();
  const createTeam = useTeams((s) => s.createTeam);
  const { err, run } = useWrite();
  const [slug, setSlug] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [maxMembers, setMaxMembers] = useState('');
  const [ownerId, setOwnerId] = useState(currentUserId);
  const [slugError, setSlugError] = useState<string | null>(null);

  const submit = async () => {
    const re = /^[a-z][a-z0-9-]{1,31}$/;
    if (!re.test(slug)) {
      setSlugError('slug 必须匹配 ^[a-z][a-z0-9-]{1,31}$（小写字母开头，可含数字与短横线）');
      return; // 前端先拦，不发请求（AC-3）
    }
    setSlugError(null);
    const quotas: any = {};
    if (maxMembers.trim()) quotas.max_members = Number(maxMembers);
    const out = await run(() => createTeam({
      slug, name, description, owner_user_id: ownerId,
      quotas: Object.keys(quotas).length ? quotas : undefined,
    }));
    if (out.ok) onDone();
  };

  return (
    <section aria-label={uiText('新建团队', 'New team')} className="teams-form-panel">
      <div className="teams-form-grid">
        <div>
          <label htmlFor="team-slug" style={labelStyle}>slug（唯一，创建后不改）</label>
          <input id="team-slug" aria-label="团队 slug" style={inputStyle} value={slug}
                 onChange={(e) => setSlug(e.target.value)} placeholder="agentflow-core" />
          {slugError && <div role="alert" style={{ color: 'var(--red)', fontSize: 11, marginTop: 2 }}>{slugError}</div>}
        </div>
        <div>
          <label htmlFor="team-name" style={labelStyle}>团队名称</label>
          <input id="team-name" aria-label="团队名称" style={inputStyle} value={name}
                 onChange={(e) => setName(e.target.value)} />
        </div>
        <div>
          <label htmlFor="team-desc" style={labelStyle}>描述（可空）</label>
          <textarea id="team-desc" aria-label="团队描述" style={inputStyle} value={description} rows={3}
                 onChange={(e) => setDescription(e.target.value)} />
        </div>
        <div>
          <label htmlFor="team-owner" style={labelStyle}>团队 Owner</label>
          <select id="team-owner" aria-label="团队 Owner" style={inputStyle} value={ownerId}
                  onChange={(e) => setOwnerId(e.target.value)}>
            {users.map((user) => <option key={user.id} value={user.id}>{user.name} · {user.id}</option>)}
            {users.length === 0 && <option value={currentUserId}>{currentUserId}</option>}
          </select>
        </div>
        <div>
          <label htmlFor="team-max-members" style={labelStyle}>成员上限（可选）</label>
          <input id="team-max-members" aria-label="成员上限" type="number" min={1} style={inputStyle}
                 value={maxMembers} onChange={(e) => setMaxMembers(e.target.value)} />
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          <button className="btn btn-primary btn-sm" onClick={submit}>{uiText('创建团队', 'Create team')}</button>
          <button className="btn btn-ghost btn-sm" onClick={onDone}>{uiText('取消', 'Cancel')}</button>
        </div>
        {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 11.5 }}>{err}</div>}
      </div>
    </section>
  );
}

function TeamDetail({ onBack, users, agents, onCreateAgent, onOpenTask }: {
  onBack: () => void; users: DirectoryUser[]; agents: Agent[];
  onCreateAgent: (target: AgentTarget) => void; onOpenTask: (id: number) => void;
}) {
  const uiText = useTranslation();
  const { detail, detailError, detailLoading, addMember, removeMember, transferOwner,
    claimAsset, releaseAsset, setTeamStatus, updateExecutionProfile, clearDetail,
    addAgentMember, removeAgentMember, assignTeam, setTeamVisibility } = useTeams();
  const currentUser = useAuth((s) => s.currentUser);
  const isAdmin = useAuth((s) => s.isAdmin);
  const add = useWrite();
  const danger = useWrite();

  const [userId, setUserId] = useState('');
  const [kind, setKind] = useState<AssetKind>('agents');
  const [assetId, setAssetId] = useState('');
  const [memberAgentId, setMemberAgentId] = useState('');
  const [newOwner, setNewOwner] = useState('');
  const [confirmTransfer, setConfirmTransfer] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [leaderAgentId, setLeaderAgentId] = useState('');
  const [instructions, setInstructions] = useState('');
  const [visibilityDraft, setVisibilityDraft] = useState<'private' | 'public'>('private');
  const [visibilitySaving, setVisibilitySaving] = useState(false);
  const [visibilityError, setVisibilityError] = useState('');
  const [executionSaving, setExecutionSaving] = useState(false);
  const [section, setSection] = useState<'tasks' | 'members' | 'execution' | 'assets' | 'settings'>('tasks');
  const [assignTaskId, setAssignTaskId] = useState('');
  const [tasks, setTasks] = useState<{ id: number; title: string }[]>([]);
  const [teamTasks, setTeamTasks] = useState<{ id: number; title: string; status: string; assignee_kind?: string; assignee_id?: string; project_id?: number | null }[]>([]);
  const [teamTaskTotal, setTeamTaskTotal] = useState(0);
  const [teamTasksLoading, setTeamTasksLoading] = useState(false);
  const [teamTasksError, setTeamTasksError] = useState('');
  const [teamTaskPage, setTeamTaskPage] = useState(1);
  const [teamTaskStatus, setTeamTaskStatus] = useState('');
  const [teamTaskProject, setTeamTaskProject] = useState('');
  const [teamTaskAssignee, setTeamTaskAssignee] = useState('');
  const [newTaskTitle, setNewTaskTitle] = useState('');
  const [teamTaskRevision, setTeamTaskRevision] = useState(0);

  useEffect(() => {
    safeFetch('/api/tasks').then((out) => { if (out.ok) setTasks(out.data?.tasks || []); });
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') clearDetail(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [clearDetail]);

  useEffect(() => {
    if (!detail) return;
    setLeaderAgentId(detail.team.leader_agent_id ? String(detail.team.leader_agent_id) : '');
    setInstructions(detail.team.instructions || '');
    setVisibilityDraft(detail.team.visibility === 'public' ? 'public' : 'private');
  }, [detail?.team.id, detail?.team.leader_agent_id, detail?.team.instructions, detail?.team.visibility]);

  useEffect(() => {
    if (section !== 'tasks' || !detail?.team.slug) return;
    let current = true;
    setTeamTasksLoading(true);
    setTeamTasksError('');
    setTeamTasks([]);
    setTeamTaskTotal(0);
    const params = new URLSearchParams({ limit: '20', offset: String((teamTaskPage - 1) * 20) });
    if (teamTaskStatus) params.set('status', teamTaskStatus);
    if (teamTaskProject) params.set('project_id', teamTaskProject);
    if (teamTaskAssignee) params.set('assignee_kind', teamTaskAssignee);
    safeFetch(`/api/teams/${encodeURIComponent(detail.team.slug)}/tasks?${params}`).then((out) => {
      if (!current) return;
      setTeamTasksLoading(false);
      if (out.ok) { setTeamTasks(out.data?.tasks || []); setTeamTaskTotal(out.data?.total || 0); }
      else setTeamTasksError(out.error || '团队任务读取失败');
    });
    return () => { current = false; };
  }, [detail?.team.slug, section, teamTaskPage, teamTaskStatus, teamTaskProject, teamTaskAssignee, teamTaskRevision]);

  if (detailLoading && !detail) return <aside style={panel}>{uiText('加载中…', 'Loading…')}</aside>;
  if (detailError) return <aside style={panel} role="alert">{detailError}</aside>;
  if (!detail) return null;

  const { team, members, agent_members: agentMembers, assets } = detail;
  const myRole = members.find((m) => m.user_id === currentUser?.id)?.role;
  const canManage = isAdmin || myRole === 'owner';
  const canManageVisibility = isAdmin || team.owner_user_id === currentUser?.id;
  const canDispatch = isAdmin || myRole === 'owner';
  const archived = team.status === 'archived';
  // 团队资产合并为统一清单，释放时保留各自类型。
  const assetRows = ASSET_KINDS.flatMap(
    (k) => (assets?.[k] || []).map((a) => ({ ...a, kind: k })),
  );
  const disabledReason = team.status === 'active' ? undefined : team.status === 'archived' ? '团队已归档：不能变更成员和资产' : '团队已暂停：暂不能新增成员和资产';
  const ownerMember = members.find((member) => member.role === 'owner');
  const otherMembers = members.filter((member) => member.role !== 'owner');
  const changeVisibility = async (visibility: 'private' | 'public') => {
    setVisibilityDraft(visibility);
    setVisibilityError('');
    setVisibilitySaving(true);
    const result = await setTeamVisibility(team.slug, visibility);
    if (!result.ok) {
      setVisibilityDraft(team.visibility === 'public' ? 'public' : 'private');
      setVisibilityError(result.error || '团队公开范围更新失败');
    }
    setVisibilitySaving(false);
  };

  return (
    <div className="team-detail-page" aria-label="团队详情">
      <button className="btn btn-ghost btn-sm teams-back" onClick={onBack} aria-label="返回团队列表"><ArrowLeft size={14} /> 返回团队</button>

      <header className="team-detail-hero">
        <div className="team-detail-identity">
          <span className="teams-eyebrow">团队详情</span>
          <h2>{team.name}</h2>
          <span className="team-slug">{team.slug}</span>
          {team.description && <p>{team.description}</p>}
        </div>
        <div className="team-detail-meta">
          <span className={`team-status-badge ${team.status}`}>{STATUS_LABEL[team.status]}</span>
          <div className="team-owner-summary"><Crown size={15} /><span>{uiText('拥有者', 'Owner')}</span><strong>{userLabel(users, team.owner_user_id)}</strong></div>
          {myRole && <span className="team-role-note">我的角色 · {roleLabel(myRole)}</span>}
          <div className="team-visibility-control">
            <span className="teams-eyebrow">公开范围</span>
            {canManageVisibility
              ? <select aria-label="团队公开范围" className="input" value={visibilityDraft} disabled={visibilitySaving}
                  onChange={(event) => void changeVisibility(event.target.value as 'private' | 'public')}>
                  <option value="private">仅成员可查看</option><option value="public">{uiText('登录用户可查看', 'Visible to signed-in users')}</option>
                </select>
              : <span aria-label="团队当前公开范围">{team.visibility === 'public' ? uiText('公开', 'Public') : uiText('私有', 'Private')}</span>}
            {visibilityError && <span role="alert" className="teams-action-error">{visibilityError}</span>}
          </div>
        </div>
      </header>

      <nav className="team-detail-tabs" aria-label="团队详情分区">
        {([
          ['tasks', '团队任务'], ['members', '成员与 Agent'], ['execution', '任务执行'],
          ['assets', '资源与配额'], ['settings', '团队设置'],
        ] as const).map(([key, label]) => <button key={key} type="button" className={section === key ? 'active' : ''} aria-current={section === key ? 'page' : undefined} onClick={() => setSection(key)}>{label}</button>)}
      </nav>
      <div className="team-detail-grid">
      {section === 'tasks' && <section aria-label={uiText('团队任务', 'Team tasks')} className="teams-section-card">
        <div className="teams-section-heading"><div><span className="teams-eyebrow">协作工作台</span><h3>{uiText('团队任务', 'Team tasks')}</h3></div><span className="teams-count">{teamTaskTotal} {uiText('项', 'items')}</span></div>
        {canDispatch && team.status === 'active' && <form className="teams-add-row" onSubmit={async (event) => { event.preventDefault(); if (!newTaskTitle.trim()) return; const out = await safeFetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: newTaskTitle.trim(), team_id: String(team.id) }) }); if (out.ok) { invalidateCache(); setNewTaskTitle(''); setTeamTaskPage(1); setTeamTaskRevision((value) => value + 1); } else add.setErr(out.error || '创建团队任务失败'); }}><input aria-label="新任务标题" style={{ ...inputStyle, maxWidth: 420 }} value={newTaskTitle} onChange={(event) => setNewTaskTitle(event.target.value)} placeholder="为团队创建任务" /><button className="btn btn-primary" type="submit" disabled={!newTaskTitle.trim()}><Plus size={14} />{uiText('创建任务', 'Create task')}</button></form>}
        <div className="teams-add-row"><label htmlFor="team-task-status" style={labelStyle}>{uiText('状态', 'Status')}</label><select id="team-task-status" style={{ ...inputStyle, width: 160 }} value={teamTaskStatus} onChange={(e) => { setTeamTaskStatus(e.target.value); setTeamTaskPage(1); }}><option value="">{uiText('全部状态', 'All statuses')}</option>{['backlog', 'todo', 'in_progress', 'blocked', 'in_review', 'done', 'cancelled'].map((status) => <option key={status} value={status}>{status}</option>)}</select><label htmlFor="team-task-project" style={labelStyle}>项目编号</label><input id="team-task-project" type="number" min="1" style={{ ...inputStyle, width: 105 }} value={teamTaskProject} onChange={(e) => { setTeamTaskProject(e.target.value); setTeamTaskPage(1); }} placeholder={uiText('全部', 'All')} /><label htmlFor="team-task-assignee" style={labelStyle}>执行者</label><select id="team-task-assignee" style={{ ...inputStyle, width: 110 }} value={teamTaskAssignee} onChange={(e) => { setTeamTaskAssignee(e.target.value); setTeamTaskPage(1); }}><option value="">{uiText('全部', 'All')}</option><option value="agent">Agent</option><option value="member">{uiText('人', 'people')}</option><option value="team">{uiText('团队', 'Team')}</option></select></div>
        {add.err && <div role="alert" className="teams-action-error">{add.err}</div>}
        {teamTasksError && <div role="alert" className="teams-action-error">{teamTasksError}</div>}
        {teamTasksLoading ? <p role="status" className="page-note">正在读取团队任务…</p> : teamTasks.length ? <div className="team-task-list">{teamTasks.map((task) => <button type="button" key={task.id} className="team-task-row" onClick={() => onOpenTask(task.id)}><span className="team-task-number">{taskIdentifier(task)}</span><strong>{task.title}</strong><span>{task.project_id ? `项目 #${task.project_id}` : uiText('无项目', 'No project')}</span><span>{task.status}</span><ArrowRight size={15} /></button>)}</div> : !teamTasksError && <p className="page-note">当前筛选下没有团队任务。</p>}
        <Pagination page={teamTaskPage} pageCount={Math.ceil(teamTaskTotal / 20)} total={teamTaskTotal} onPageChange={setTeamTaskPage} />
      </section>}
      {section === 'members' && <>
      <section aria-label={uiText('团队成员', 'Team members')} className="teams-section-card">
        <div className="teams-section-heading"><div><span className="teams-eyebrow">人员与角色</span><h3>{uiText('团队成员', 'Team members')}</h3></div><span className="teams-count">{members.length} / {team.quota?.max_members ?? 20}</span></div>
        <div className="team-roster-layout">
          {ownerMember && <div className="team-owner-feature"><span className="team-owner-orbit"><Crown size={17} /></span><div><span className="teams-eyebrow">团队拥有者</span><strong>{userLabel(users, ownerMember.user_id)}</strong><small>管理团队、成员与任务</small></div><span className="member-role owner">{uiText('拥有者', 'Owner')}</span></div>}
          <div className="team-role-groups">
            {otherMembers.length > 0 && <section className="team-role-group"><header><strong>{uiText('协作者', 'Collaborators')}</strong><span>{otherMembers.length}</span></header><div>{otherMembers.map((m) => <TeamMemberCard key={m.id} member={m} users={users} archived={archived || !canManage} disabledReason={disabledReason} onRemove={() => add.run(() => removeMember(team.slug, m.user_id))} />)}</div></section>}
            {members.length === 0 && <div className="teams-empty-inline"><Users size={22} /><strong>团队还没有成员</strong><span>选择一位成员加入团队，明确角色后即可协作。</span></div>}
          </div>
        </div>
        <div className="teams-add-row">
          <div className="teams-field teams-field-grow">
            <label htmlFor="add-member" style={labelStyle}>选择用户</label>
            <select id="add-member" aria-label="选择团队成员" style={inputStyle} value={userId} onChange={(e) => setUserId(e.target.value)}>
              <option value="">选择用户…</option>
              {users.filter((u) => !members.some((m) => m.user_id === u.id)).map((u) => <option key={u.id} value={u.id}>{u.name} · {u.id}</option>)}
            </select>
          </div>
          <span className="field-hint">加入后身份为成员；拥有者通过转让产生，领导者从 Agent 中指定。</span>
          <button className="btn btn-primary" disabled={!canManage || !userId || team.status !== 'active'} title={disabledReason}
                  onClick={async () => { const out = await add.run(() => addMember(team.slug, userId, 'member')); if (out.ok) setUserId(''); }}><Plus size={15} /> {uiText('添加成员', 'Add member')}</button>
        </div>
        {add.err && <div role="alert" style={{ color: 'var(--red)', fontSize: 11.5, marginTop: 4 }}>{add.err}</div>}
      </section>

      <section aria-label="团队 Agent" className="teams-section-card">
        <div className="teams-section-heading"><div><span className="teams-eyebrow">执行成员</span><h3>{uiText('Agent 成员', 'Agents')}</h3></div><button type="button" className="btn btn-primary btn-sm" disabled={!canManage || team.status !== 'active'} onClick={() => onCreateAgent({ kind: 'team', ref: team.slug })}><Plus size={14} />创建 Agent 并加入团队</button></div>
        <div className="team-member-grid agent-member-grid">
          {agentMembers.map((agent) => {
            return <article key={agent.id} className="team-member-card agent-member-card"><span className="member-avatar agent-avatar"><Bot size={19} /></span><div className="member-card-copy"><strong>{agent.name || `Agent #${agent.agent_id}`}</strong><span>{agent.runtime || '运行时待配置'} · {agent.model_name || '默认模型'}</span></div><span className="member-role">{agent.agent_id === team.leader_agent_id ? '领导者' : agent.role === 'expert-reviewer' ? '评审' : uiText('成员', 'Members')}</span><button className="icon-action danger-action" aria-label={`移出团队 ${agent.name}`} disabled={!canManage || archived || agent.agent_id === team.leader_agent_id} onClick={() => danger.run(() => removeAgentMember(team.slug, agent.agent_id))}><X size={15} /></button></article>;
          })}
          {agentMembers.length === 0 && <div className="teams-empty-inline"><Bot size={22} /><strong>团队还没有 Agent</strong><span>创建 Agent，或从下方选择已有 Agent 加入。</span></div>}
        </div>
        <div className="teams-add-row">
          <div className="teams-field teams-field-grow"><label htmlFor="team-agent-select" style={labelStyle}>添加已有 Agent</label><select id="team-agent-select" aria-label="选择 Agent 加入团队" style={inputStyle} value={memberAgentId} onChange={(e) => setMemberAgentId(e.target.value)}><option value="">选择 Agent…</option>{agents.filter((a) => !agentMembers.some((item) => item.agent_id === a.id) && (a.owner_id === currentUser?.id || a.visibility === 'public')).map((a) => <option key={a.id} value={a.id}>{a.name} · #{a.id}</option>)}</select></div>
          <button type="button" className="btn btn-ghost" disabled={!canManage || !memberAgentId || archived} onClick={async () => { const out = await danger.run(() => addAgentMember(team.slug, Number(memberAgentId))); if (out.ok) setMemberAgentId(''); }}><Plus size={15} />{uiText('加入', 'Join')}</button>
        </div>
      </section>
      </>}

      {section === 'execution' && <>
      <TeamActivity key={team.id} teamRef={team.slug} names={Object.fromEntries([
        ...members.map(member => [`member:${member.user_id}`, userLabel(users, member.user_id)]),
        ...agentMembers.map(agent => [`agent:${agent.agent_id}`, agent.name || `Agent #${agent.agent_id}`]),
      ])} onOpenTask={onOpenTask} />
      <section aria-label="团队执行配置" className="teams-section-card">
        <div className="teams-section-heading"><div><span className="teams-eyebrow">执行规则</span><h3>{uiText('领导者与工作规约', 'Leadership and working agreements')}</h3></div></div>
        <div className="teams-add-row">
          <div className="teams-field teams-field-grow">
            <label htmlFor="team-leader-agent" style={labelStyle}>领导者 Agent（负责拆解、派发与汇总）</label>
            <select id="team-leader-agent" style={inputStyle} value={leaderAgentId} onChange={(e) => setLeaderAgentId(e.target.value)} disabled={!canManage || archived}>
              <option value="">不设置领导者</option>
              {agentMembers.filter((agent) => !['archived', 'disabled'].includes(agent.status)).map((agent) => <option key={agent.agent_id} value={agent.agent_id}>{agent.name || `Agent #${agent.agent_id}`} · #{agent.agent_id}</option>)}
            </select>
          </div>
          <div className="teams-field teams-field-grow">
            <label htmlFor="team-instructions" style={labelStyle}>团队职责与协作规约</label>
            <textarea id="team-instructions" style={inputStyle} value={instructions} rows={3} onChange={(e) => setInstructions(e.target.value)} disabled={!canManage || archived} placeholder="说明团队负责的工作、任务边界和交付要求" />
          </div>
          <button className="btn btn-primary" disabled={!canManage || archived || executionSaving || (leaderAgentId !== '' && !agentMembers.some((agent) => String(agent.agent_id) === leaderAgentId))} onClick={async () => {
            setExecutionSaving(true);
            await add.run(() => updateExecutionProfile(team.slug, leaderAgentId ? Number(leaderAgentId) : null, instructions));
            setExecutionSaving(false);
          }}><Save size={14} />{executionSaving ? uiText('保存中…', 'Saving…') : '保存执行配置'}</button>
        </div>
        <p className="field-hint">指定领导者后即可接收任务。Agent 归属不变。</p>
        <div className="squad-task-assignment"><div><strong>交给领导者协调</strong><span>选定任务后生成领导者子任务，结果留在原任务树。</span></div><select aria-label="选择任务指派给团队" style={inputStyle} value={assignTaskId} disabled={!canDispatch || !team.leader_agent_id || archived} onChange={async (event) => { const id = event.target.value; setAssignTaskId(id); if (id) { await danger.run(() => assignTeam(team.slug, Number(id))); setAssignTaskId(''); } }}><option value="">选择任务…</option>{tasks.map((task) => <option key={task.id} value={task.id}>#{task.id} {task.title}</option>)}</select></div>
      </section>
      </>}

      {section === 'assets' && <>
      <section aria-label={uiText('资产与配额', 'Assets and quotas')} className="teams-section-card">
        <div className="teams-section-heading"><div><span className="teams-eyebrow">资源与限制</span><h3>{uiText('资产与配额', 'Assets and quotas')}</h3></div></div>
        <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', lineHeight: 1.6 }}>
          {ASSET_KINDS.map((k) => (
            <span key={k} style={chip}>{ASSET_LABEL[k]} {(assets?.[k] || []).length}</span>
          ))}
          <div style={{ marginTop: 4 }}>
            配额：Agent {team.quota?.max_agents ?? 10} · 成员 {team.quota?.max_members ?? 20}
          </div>
        </div>
        {assetRows.length > 0 && (
          <ul style={{ margin: '6px 0', paddingLeft: 16, fontSize: 11.5 }}>
            {assetRows.map((a) => (
              <li key={`${a.kind}-${a.id}`}>
                <span style={{ color: 'var(--text-muted)' }}>{ASSET_LABEL[a.kind]} · </span>
                {a.name || `#${a.id}`}
                <button className="btn btn-ghost btn-sm" style={{ marginLeft: 6 }} disabled={!canManage || archived}
                        title={disabledReason}
                        onClick={() => releaseAsset(team.slug, a.kind, a.id)}>
                  释放
                </button>
              </li>
            ))}
          </ul>
        )}
        <div style={{ display: 'flex', gap: 6, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ width: 140 }}>
            <label htmlFor="asset-kind" style={labelStyle}>资产类型</label>
            <select id="asset-kind" aria-label="资产类型" style={inputStyle} value={kind}
                    onChange={(e) => setKind(e.target.value as AssetKind)}>
              {ASSET_KINDS.map((k) => <option key={k} value={k}>{ASSET_LABEL[k]}</option>)}
            </select>
          </div>
          {kind === 'agents' && agents.length > 0 && (
            <div style={{ minWidth: 160 }}>
              <label htmlFor="asset-quick-agent" style={labelStyle}>按名称选择</label>
              <select
                id="asset-quick-agent"
                aria-label="按名称选择 Agent 资产"
                style={inputStyle}
                value={assetId}
                onChange={(e) => setAssetId(e.target.value)}
              >
                <option value="">选择已有 Agent…</option>
                {agents.map((ag) => (
                  <option key={ag.id} value={String(ag.id)}>{ag.name}（#{ag.id}）</option>
                ))}
              </select>
            </div>
          )}
          <div style={{ flex: 1, minWidth: 110 }}>
            <label htmlFor="asset-id" style={labelStyle}>资产 ID</label>
            <input id="asset-id" aria-label="资产 ID" type="number" style={inputStyle} value={assetId}
                   onChange={(e) => setAssetId(e.target.value)} />
          </div>
          <button className="btn btn-ghost btn-sm" disabled={!canManage || !assetId || archived} title={disabledReason}
                  onClick={() => danger.run(() => claimAsset(team.slug, kind, Number(assetId)))}>
            挂载
          </button>
        </div>
        <p style={{ fontSize: 10.5, color: 'var(--text-muted)', margin: '4px 0 0' }}>
          输入对应类型的资产 ID。
        </p>
      </section>
      </>}

      {section === 'settings' && <>
      <section aria-label={uiText('危险区', 'Danger zone')} className="teams-section-card teams-danger-zone">
        <h4 style={{ fontSize: 12, margin: '0 0 6px', color: 'var(--orange)' }}>{uiText('危险区', 'Danger zone')}</h4>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
          {(['active', 'paused', 'archived'] as TeamStatus[]).filter((s) => s !== team.status).map((s) => (
            <button key={s} className="btn btn-ghost btn-sm" disabled={!canManage}
                    onClick={async () => {
                      if (s === 'archived' && !confirmArchive) { setConfirmArchive(true); return; }
                      await danger.run(() => setTeamStatus(team.slug, s));
                      setConfirmArchive(false);
                    }}>
              {s === 'archived' && confirmArchive ? uiText('确认归档', 'Confirm archive') : `切换到 ${STATUS_LABEL[s]}`}
            </button>
          ))}
        </div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 140 }}>
            <label htmlFor="new-owner" style={labelStyle}>转让 Owner 给团队成员</label>
            <select id="new-owner" aria-label="选择新 Owner" style={inputStyle} value={newOwner}
                    onChange={(e) => setNewOwner(e.target.value)}>
              <option value="">选择新 Owner…</option>
              {members.filter((m) => m.user_id !== team.owner_user_id).map((m) => <option key={m.id} value={m.user_id}>{userLabel(users, m.user_id)}</option>)}
            </select>
          </div>
          <label style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 11.5 }}>
            <input type="checkbox" checked={confirmTransfer}
                   onChange={(e) => setConfirmTransfer(e.target.checked)} />
            我确认转让后自己降为成员
          </label>
          <button className="btn btn-ghost btn-sm" disabled={!(isAdmin || myRole === 'owner') || !newOwner.trim() || !confirmTransfer}
                  title={!confirmTransfer ? '需要先勾选确认' : undefined}
                  onClick={() => danger.run(() => transferOwner(team.slug, newOwner.trim(), true))}>
            转让 owner
          </button>
        </div>
      </section>
      </>}
      </div>
      {danger.err && <div role="alert" className="teams-action-error">{danger.err}</div>}
    </div>
  );
}

export default function Teams({
  onCreateAgent = () => {}, initialFocus, onOpenTask = () => {},
}: {
  onCreateAgent?: (target: AgentTarget | null) => void;
  initialFocus?: AgentTarget | null;
  onOpenTask?: (id: number) => void;
}) {
  const uiText = useTranslation();
  const {
    teams, teamsLoading, teamsError, fetchTeams,
    detail, detailLoading, detailError,
  } = useTeams();
  const fetchTeamDetail = useTeams((s) => s.fetchTeamDetail);
  const currentUser = useAuth((s) => s.currentUser);
  const isAdmin = useAuth((s) => s.isAdmin);
  const { agents, fetchAgents } = useAgents();
  const [showCreate, setShowCreate] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [directoryUsers, setDirectoryUsers] = useState<DirectoryUser[]>([]);

  useEffect(() => {
    fetchTeams(); fetchAgents();
    // 部署可关闭公开用户目录；此时 401 表示目录不可用，不代表当前会话失效。
    // 禁止 safeFetch 因此刷新整页，否则 /teams 会回到根路径并被初始化成工作台。
    const directoryPath = isAdmin ? '/api/auth/users' : '/api/auth/list';
    safeFetch(directoryPath, { credentials: 'same-origin' }, { redirectOn401: false }).then((out) => {
      if (out.ok) {
        setDirectoryUsers((out.data?.users || []).map((user: DirectoryUser) => ({
          id: user.id, name: user.name, role: user.role,
        })));
      }
    });
  }, [fetchTeams, fetchAgents, isAdmin]);

  useEffect(() => {
    if (!initialFocus) return;
    if (initialFocus.kind === 'team') {
      setSelected(initialFocus.ref);
      fetchTeamDetail(initialFocus.ref);
    } else if (initialFocus.ref) {
      // 兼容旧的小队深链：迁移后的团队通常沿用原 slug。
      const migrated = teams.find((team) => team.slug === initialFocus.ref || team.slug.startsWith(`exec-${initialFocus.ref}`));
      if (migrated) { setSelected(migrated.slug); fetchTeamDetail(migrated.slug); }
    }
  }, [initialFocus?.kind, initialFocus?.ref, fetchTeamDetail, teams]);

  const openTeam = async (slug: string) => {
    useTeams.getState().clearDetail();
    setSelected(slug);
    await fetchTeamDetail(slug);
  };

  const filteredTeams = teams.filter((team) =>
    [team.name, team.slug, team.status, team.owner_user_id, userLabel(directoryUsers, team.owner_user_id)]
      .some((value) => String(value || '').toLowerCase().includes(search.trim().toLowerCase())),
  );
  const teamPagination = useClientPagination(filteredTeams, 20, `teams:${search}`);

  const body = (
      <div className="teams-content">
        {selected ? detail?.team?.slug === selected ? <TeamDetail users={directoryUsers} agents={agents} onCreateAgent={onCreateAgent} onOpenTask={onOpenTask} onBack={() => { useTeams.getState().clearDetail(); setSelected(null); }} /> : <p role={detailError ? 'alert' : undefined} className="page-note">{detailError || (detailLoading ? '正在加载团队…' : '团队已不存在或不可见')}</p> : <div>
          {teamsError && <div role="alert" className="teams-error-banner">{teamsError}</div>}
          {!teamsLoading && teams.length === 0 && !teamsError && !search && <div className="teams-zero-state"><span className="teams-zero-icon"><Users size={24} /></span><div><h2>{uiText('从团队开始组织协作', 'Start collaborating with a team')}</h2><p>明确负责人、协作者与 Agent 资产归属，团队空间会在这里集中管理。</p></div><button className="btn btn-primary" onClick={() => setShowCreate(true)}><Plus size={15} />创建第一个团队</button></div>}
          {showCreate && <TeamCreateForm users={directoryUsers} currentUserId={currentUser?.id || ''} onDone={() => setShowCreate(false)} />}
          {filteredTeams.length === 0 && search && <p className="page-note">没有匹配的团队。</p>}
          <div className="squad-list-grid">
            {teamPagination.items.map((team) => <button key={team.id} type="button" onClick={() => openTeam(team.slug)} aria-label={`打开团队 ${team.name}`} className="squad-list-card">
              <span className={`squad-list-accent ${team.status === 'archived' ? 'archived' : ''}`} />
              <div className="squad-list-top"><span className="teams-eyebrow">协作团队</span><span className={`team-status-badge ${team.status}`}>{STATUS_LABEL[team.status]}</span><span className="team-visibility-badge">{team.visibility === 'public' ? uiText('公开', 'Public') : uiText('私有', 'Private')}</span></div>
              <h3>{team.name}</h3><span className="team-slug">{team.slug}</span>
              <div className="squad-card-leader"><span className="leader-mini-avatar"><Crown size={14} /></span><div><small>领导者</small><strong>{team.leader_name || '未设置'}</strong></div><span className="squad-list-count">{(team.member_count || 0) + (team.agent_count || 0)}<small>{uiText('成员', 'Members')}</small></span></div>
              <p className="squad-card-instructions">{team.instructions?.trim() || team.description?.trim() || '尚未填写团队职责与协作规约'}</p>
              <span className="squad-card-link">打开团队详情 <ArrowRight size={14} aria-hidden="true" /></span>
            </button>)}
          </div>
          <Pagination {...teamPagination} pageSize={20} onPageChange={teamPagination.setPage} />
        </div>}
      </div>
    );

  return (
    <div className="teams-page">
      <header className="teams-page-header">
        <div className="teams-heading-copy"><span className="teams-eyebrow">协作空间</span><h2>{uiText('团队空间', 'Team space')}</h2><p>管理成员、Agent 和执行规则。</p></div>
        <div className="teams-header-actions">
        <label className="teams-search">
          <Search size={15} aria-hidden="true" /><input aria-label="搜索团队" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索团队" />
        </label>
        <button className="btn btn-ghost btn-sm" aria-label="刷新团队" onClick={() => { fetchTeams(); fetchAgents(); }}
                disabled={teamsLoading}>
          <RefreshCw size={14} />
        </button>
        <button className="btn btn-primary" onClick={() => setShowCreate((v) => !v)} aria-expanded={showCreate}>
          <Plus size={15} />{uiText('新建团队', 'New team')}
        </button>
        </div>
      </header>

      {body}
    </div>
  );
}
