import { useTranslation } from '../../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Bot, Users, UserPlus } from 'lucide-react';
import { groupRequest, GroupRequestError } from '../../stores/chat';
import type { AgentLite, GroupAgentGrant, GroupConversation, GroupMember, GroupUserOption } from './types';
import GroupModelConnection from './GroupModelConnection';
import GroupSettings from './GroupSettings';
import './group-chat.css';

interface Props {
  group: GroupConversation;
  userId: string;
  agents: (AgentLite & { owner_id?: string })[];
  onChanged: () => void;
  onLeave: () => void;
  onBack: () => void;
  initialAgentInvite?: boolean;
  backLabel?: string;
}
interface Confirmation { label: string; path: string; method: string; body?: { user_id?: string; member_kind?: string; agent_id?: number; member_id?: number }; leave?: boolean }

/** 群成员身份和调用授权分别读取；群管理员不能替 Agent 拥有者授予权限。 */
export default function GroupMembers({ initialAgentInvite=false, group, userId, agents, onChanged, onLeave, onBack, backLabel = '返回会话列表' }: Props) {
  const uiText = useTranslation();
  const [members, setMembers] = useState<GroupMember[]>([]);
  const [grants, setGrants] = useState<GroupAgentGrant[]>([]);
  const [people, setPeople] = useState<GroupUserOption[]>([]);
  const [workspaceCandidates, setWorkspaceCandidates] = useState<GroupUserOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [directoryError, setDirectoryError] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const [picker,setPicker]=useState(initialAgentInvite);
  const [filter,setFilter]=useState('');
  const [inviteError,setInviteError]=useState('');
  const [inviteKind, setInviteKind] = useState<'user' | 'agent'>('user');
  const [inviteId, setInviteId] = useState('');
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const [showModelConfig, setShowModelConfig] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const requestVersion = useRef(0);
  const mounted = useRef(false);
  const actionTrigger = useRef<HTMLElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const base = `/api/chat/groups/${group.id}`;

  const refresh = useCallback(async () => {
    const version = ++requestVersion.current;
    try {
      const [nextMembers, nextGrants] = await Promise.all([
        groupRequest<GroupMember[]>(`${base}/members`),
        groupRequest<GroupAgentGrant[]>(`${base}/agent-grants`),
      ]);
      if (!Array.isArray(nextMembers) || !Array.isArray(nextGrants)) throw new Error('群成员数据格式不正确');
      if (!mounted.current || version !== requestVersion.current) return;
      setMembers(nextMembers); setGrants(nextGrants); setError(null);
    } catch (failure) {
      if (!mounted.current || version !== requestVersion.current) return;
      // 加载失败时不保留可操作的旧授权快照。
      setMembers([]); setGrants([]); setConfirmation(null);
      setError(failure instanceof Error ? failure.message : '加载成员失败');
    } finally {
      if (mounted.current && version === requestVersion.current) setLoading(false);
    }
  }, [base]);

  const loadPeople = useCallback(async () => {
    try {
      const directory = await groupRequest<{ members: GroupUserOption[] }>(`/api/workspaces/${group.workspace_id}/members`);
      if (!Array.isArray(directory.members)) throw new Error('工作区成员数据格式不正确');
      if (mounted.current) { setPeople(directory.members); setDirectoryError(null); }
      try {
        const candidates = await groupRequest<{ candidates: GroupUserOption[] }>(`/api/workspaces/${group.workspace_id}/member-candidates`);
        if (mounted.current) setWorkspaceCandidates(Array.isArray(candidates.candidates) ? candidates.candidates : []);
      } catch { if (mounted.current) setWorkspaceCandidates([]); }
    } catch {
      if (mounted.current) { setPeople([]); setDirectoryError('工作区成员目录加载失败，请重试'); }
    }
  }, [group.workspace_id]);

  useEffect(() => {
    mounted.current = true;
    heading.current?.focus();
    void refresh(); void loadPeople();
    const timer = setInterval(() => { void refresh(); }, 5000);
    return () => { mounted.current = false; ++requestVersion.current; clearInterval(timer); };
  }, [refresh, loadPeople]);

  const self = members.find(member => member.member_kind === 'user' && member.user_id === userId);
  const manages = self?.role === 'owner' || self?.role === 'admin';
  const owner = self?.role === 'owner';
  const personName = (id: string | null) => people.find(person => person.user_id === id)?.name || id || '成员';
  const memberName = (member: GroupMember) => member.member_kind === 'user' ? personName(member.user_id)
    : agents.find(agent => agent.id === member.agent_id)?.name || `Agent #${member.agent_id}`;
  const availablePeople = people.filter(person => !members.some(member => member.user_id === person.user_id));
  const availableCandidates = workspaceCandidates.filter(person => !members.some(member => member.user_id === person.user_id));
  const availableAgents = agents.filter(agent => !['disabled', 'archived'].includes(agent.status || '')
    && (agent.workspace_id == null || agent.workspace_id === group.workspace_id)
    && !members.some(member => member.agent_id === agent.id));

  const ownAgents=availableAgents.filter(agent=>agent.owner_id===userId &&
    !(agent as AgentLite & {system_key?:string}).system_key);
  const matches=ownAgents.filter(agent=>agent.name.toLowerCase().includes(filter.trim().toLowerCase()));
  const perform = async (action: Confirmation) => {
    if (busy) return;
    const adding=action.method==='POST'&&action.body?.member_kind==='agent';
    const addedName=agents.find(agent=>agent.id===action.body?.agent_id)?.name;
    setBusy(true); setError(null);setInviteError(''); setNotice('');
    try {
      if (action.method === 'POST' && action.path === `${base}/members`
          && action.body && 'user_id' in action.body
          && availableCandidates.some(person => person.user_id === action.body!.user_id)) {
        await groupRequest(`/api/workspaces/${group.workspace_id}/members`, {
          method: 'POST', body: JSON.stringify({ user_id: action.body.user_id }),
        });
        await loadPeople();
      }
      await groupRequest(action.path, { method: action.method,
        ...(action.body ? { body: JSON.stringify(action.body) } : {}) });
      if (!mounted.current) return;
      setConfirmation(null); setInviteId('');
      if (action.leave) { onLeave(); return; }
      await refresh();
      if (!mounted.current) return;
      setNotice(adding ? (addedName||'Agent')+' 已加入群聊' : '已保存'); onChanged();
      actionTrigger.current?.focus();
    } catch (failure) {
      if (!mounted.current) return;
      if (failure instanceof GroupRequestError && [401, 403, 404].includes(failure.status)) await refresh();
      if (mounted.current) {
        const reason=failure instanceof Error ? failure.message : '操作失败，请重试';
        if(adding)setInviteError(reason);else setError(reason);
      }
    } finally { if (mounted.current) setBusy(false); }
  };
  const ask = (action: Confirmation) => {
    actionTrigger.current = document.activeElement as HTMLElement;
    setConfirmation(action);
    requestAnimationFrame(() => document.querySelector('[aria-label="确认成员操作"]')?.scrollIntoView({ block: 'center' }));
  };
  const cancelConfirmation = () => { setConfirmation(null); actionTrigger.current?.focus(); };

  return <section className="group-members panel" aria-label="群成员管理" aria-busy={loading || busy}>
    <header className="group-heading">
      <div><span className="chip">协作群 · 成员可见</span><h2 tabIndex={-1} ref={heading}>{group.title}</h2>
        <p className="group-muted">{members.filter(member => member.member_kind === 'user').length} 位人类 · {' '}
          {members.filter(member => member.member_kind === 'agent').length} 位 Agent</p></div>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onBack}>{backLabel}</button>
    </header>
    <div className="group-section-heading"><h3>{uiText('群成员', 'Group members')}</h3>
      <button type="button" className="btn btn-ghost btn-sm" disabled={busy || loading}
        onClick={() => { void refresh(); void loadPeople(); }}>刷新成员</button></div>
    {loading && <p role="status">正在加载群成员…</p>}
    {error && <div className="group-error" role="alert">{error}<span> 可刷新成员重试。</span></div>}
    {notice && <p role="status" className="group-muted">{notice}</p>}
    {!loading && members.length === 0 && <p className="group-muted">暂时无法查看成员，群可能已不可访问。</p>}
    {manages&&<div className="af-agent-invites">
      <div className="group-section-heading">
        <strong>可添加的 Agent · {ownAgents.length}</strong>
        <button className="btn btn-sm" aria-expanded={picker} onClick={()=>setPicker(!picker)}>{picker?'收起列表':uiText('添加 Agent', 'Add agent')}</button>
      </div>
      {picker&&<>
        <p className="group-muted">添加后，群成员可在本群调用该 Agent。</p>
        <input className="input" type="search" aria-label="搜索可添加的 Agent" placeholder="搜索 Agent 名称" value={filter} onChange={e=>setFilter(e.target.value)}/>
        <div className="af-invite-grid">
          {matches.map(agent=><button type="button" className="btn" disabled={busy} key={agent.id}
            aria-label={'添加 '+agent.name+' 入群'} onClick={()=>void perform({label:'添加 Agent',method:'POST',
              path:base+'/members',body:{member_kind:'agent',agent_id:agent.id}})}>
            <Bot size={16}/><span>{agent.name}</span><b>＋ 添加</b>
          </button>)}
        </div>
        {!matches.length&&<p className="group-muted">{ownAgents.length?uiText('没有匹配的 Agent', 'No matching agents'):'当前没有你可添加的 Agent，请检查所属工作区和拥有者。'}</p>}
      </>}
      {inviteError&&<p role="alert" className="group-error">{inviteError}</p>}
    </div>}
    <ul className="group-member-list">
      {members.map(member => {
        const agent = agents.find(item => item.id === member.agent_id);
        const authorized = grants.some(grant => grant.agent_id === member.agent_id);
        const ownsAgent = agent?.owner_id === userId;
        const name = memberName(member);
        return <li key={member.id} className="group-member-row">
          <span className={`group-avatar ${member.member_kind}`} aria-hidden="true">
            {member.member_kind === 'agent' ? <Bot size={18} /> : <Users size={18} />}</span>
          <div className="group-member-identity"><strong>{name}</strong>
            <span className="group-muted">{member.member_kind === 'user' ? uiText('人类', 'Human') : 'Agent'}
              {member.user_id === userId ? ' · 我' : ''} · {' '}
              {{ owner: '群主', admin: '管理员', member: '成员' }[member.role]}</span></div>
          <div className="group-member-actions">
            {member.member_kind === 'agent' && <>
              <span className={`chip ${authorized ? 'ok' : 'warn'}`}>{authorized ? '已授权群调用' : '未授权群调用'}</span>
              {!authorized && ownsAgent && <button className="btn btn-sm" disabled={busy}
                onClick={() => ask({ label: `授权群调用 ${name}？仅开放对话能力，私有资源不会随之共享。`,
                  path: `${base}/agent-grants/${member.agent_id}`, method: 'PUT' })}>授权群调用</button>}
              {authorized && (ownsAgent || manages) && <button className="btn btn-ghost btn-sm" disabled={busy}
                onClick={() => ask({ label: `撤销 ${name} 的群调用授权？`, path: `${base}/agent-grants/${member.agent_id}`,
                  method: 'DELETE' })}>撤销授权</button>}
              {!authorized && !ownsAgent && <span className="group-muted">待 Agent 拥有者授权</span>}
            </>}
            {owner && member.member_kind === 'user' && member.user_id !== userId && <button
              className="btn btn-ghost btn-sm" disabled={busy}
              onClick={() => ask({ label: `将群主转让给 ${name}？你将成为普通成员。`, path: `${base}/owner`,
                method: 'PUT', body: { member_id: member.id } })}>转让群主</button>}
            {manages && member.role !== 'owner' && member.id !== self?.id && <button
              className="btn btn-ghost btn-sm" disabled={busy} aria-label={`移除 ${name}`}
              onClick={() => ask({ label: `从群中移除 ${name}？相关群调用授权也会撤销。`,
                path: `${base}/members/${member.id}`, method: 'DELETE' })}>{uiText('移除', 'Remove')}</button>}
          </div>
        </li>;
      })}
    </ul>
    {directoryError && <p role="alert" className="group-error">{directoryError}</p>}
    {manages && !picker && <form className="group-invite" onSubmit={event => {
      event.preventDefault();
      if (!inviteId) return;
      void perform({ label: '邀请成员', path: `${base}/members`, method: 'POST', body: inviteKind === 'user'
        ? { member_kind: 'user', user_id: inviteId } : { member_kind: 'agent', agent_id: Number(inviteId) } });
    }}>
      <h3><UserPlus size={18} /> {uiText('邀请成员', 'Invite members')}</h3>
      <div className="group-form-row">
        <label>成员类型<select className="input" value={inviteKind} disabled={busy}
          onChange={event => { setInviteKind(event.target.value as 'user' | 'agent'); setInviteId(''); }}>
          <option value="user">{uiText('人类', 'Human')}</option><option value="agent">Agent</option></select></label>
        <label className="grow">{inviteKind === 'user' ? uiText('工作区成员', 'Workspace members') : '可用 Agent'}
          <select className="input" required value={inviteId} disabled={busy}
            onChange={event => setInviteId(event.target.value)}>
            <option value="">请选择{inviteKind === 'user' ? uiText('工作区成员', 'Workspace members') : ' Agent'}</option>
            {inviteKind === 'user' ? availablePeople.map(person => <option key={person.user_id} value={person.user_id}>{person.name}</option>)
              : availableAgents.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
            {inviteKind === 'user' && availableCandidates.map(person =>
              <option key={`candidate:${person.user_id}`} value={person.user_id}>{person.name} · 同时加入工作区</option>)}
          </select></label>
        <button className="btn btn-primary" type="submit" disabled={busy || !inviteId}>邀请入群</button>
      </div>
      {inviteKind === 'user' && !directoryError && availablePeople.length + availableCandidates.length === 0 &&
        <p className="group-muted">没有可邀请的真人。可点击上方“添加 Agent”。</p>}
      {inviteKind === 'agent' && availableAgents.length === 0 &&
        <p className="group-muted">当前没有可邀请的 Agent。</p>}
      <p className="group-muted">由拥有者添加 Agent 时，会同时开启本群调用。</p>
    </form>}
    <div className="group-section-heading"><div><h3>{uiText('群协作设置', 'Collaboration settings')}</h3>
      <p className="group-muted">选择触发方式、路由 Agent 与分派规则。</p></div>
      <button type="button" className="btn btn-ghost btn-sm" disabled={loading || !self}
        onClick={() => setShowSettings(value => !value)}>{showSettings ? '收起群设置' : '打开群设置'}</button></div>
    {showSettings && self && <GroupSettings group={group} canManage={manages}
      permissionKey={`${self.role}:${grants.map(grant => `${grant.agent_id}:${grant.version}`).join(',')}`}
      agents={members.filter(member => member.member_kind === 'agent' && member.agent_id != null)
        .map(member => ({ id: member.agent_id!, name: memberName(member),
          available: grants.some(grant => grant.agent_id === member.agent_id) }))} />}
    <div className="group-section-heading"><div><h3>{uiText('群 Agent 模型', 'Group agent models')}</h3>
      <p className="group-muted">先由拥有者授予群调用，再配置应用自己的模型连接与预算。</p></div>
      <button className="btn btn-ghost btn-sm" disabled={loading || !self}
        onClick={() => setShowModelConfig(value => !value)}>
        {showModelConfig ? '收起模型设置' : '配置模型连接'}</button></div>
    {showModelConfig && self && <GroupModelConnection group={group} canManage={manages}
      chatGrantKey={grants.map(grant => `${grant.agent_id}:${grant.version}`).join(',')}
      grantableAgentIds={grants.map(grant => grant.agent_id)}
      ownedAgents={members
      .filter(member => member.member_kind === 'agent' && member.agent_id != null
        && agents.some(agent => agent.id === member.agent_id && agent.owner_id === userId))
      .map(member => ({ id: member.agent_id!, name: memberName(member) }))} />}
    {confirmation && <div className="group-confirm" role="group" aria-label="确认成员操作"
      onKeyDown={event => { if (event.key === 'Escape' && !busy) cancelConfirmation(); }}>
      <p>{confirmation.label}</p><div className="group-member-actions">
        <button type="button" className="btn" disabled={busy} onClick={cancelConfirmation}>{uiText('取消', 'Cancel')}</button>
        <button type="button" className="btn btn-primary" autoFocus disabled={busy}
          onClick={() => void perform(confirmation)}>{busy ? uiText('保存中…', 'Saving…') : '确认操作'}</button>
      </div></div>}
    {self && <footer className="group-footer">
      <p className="group-muted">{owner ? '群主须先把群转让给当前人类成员，才能退出。' : '退出后将无法继续访问群消息和资料。'}</p>
      <button type="button" className="btn btn-danger btn-sm" disabled={busy || owner}
        onClick={() => ask({ label: '确定退出此群？你授予的群调用权限也会撤销。', path: `${base}/leave`,
          method: 'POST', leave: true })}>退出群</button>
    </footer>}
  </section>;
}
