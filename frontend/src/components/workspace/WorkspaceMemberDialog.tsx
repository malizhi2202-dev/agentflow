import { useTranslation } from '../../language';
import { useCallback, useEffect, useState } from 'react';
import { X, UserPlus, Users, LogOut, Shield, Trash2, Send, Link2, Copy } from 'lucide-react';

export interface WorkspaceMemberDialogWorkspace {
  id: number;
  name: string;
  role: string;
}

interface WorkspaceMember {
  id: number;
  user_id: string;
  name: string;
  role: 'owner' | 'admin' | 'member';
}

interface MemberCandidate {
  user_id: string;
  name: string;
}

interface WorkspaceInvitation {
  id: string;
  invitee_email: string;
  role: 'admin' | 'member';
  expires_at: string;
}

interface WorkspaceShareLink {
  id: number;
  code: string;
  role: 'admin' | 'member';
  expires_at: string | null;
  max_uses: number | null;
  use_count: number;
}

interface Props {
  workspace: WorkspaceMemberDialogWorkspace;
  currentUserId: string;
  onClose: () => void;
  onLeave: (workspaceId: number) => void;
  onWorkspaceChanged?: () => void;
}

const ROLE_LABEL: Record<WorkspaceMember['role'], string> = {
  owner: '拥有者', admin: '管理员', member: '成员',
};

export default function WorkspaceMemberDialog({
  workspace, currentUserId, onClose, onLeave, onWorkspaceChanged,
}: Props) {
  const uiText = useTranslation();
  const canManage = workspace.role === 'owner' || workspace.role === 'admin';
  const [members, setMembers] = useState<WorkspaceMember[]>([]);
  const [candidates, setCandidates] = useState<MemberCandidate[]>([]);
  const [invitations, setInvitations] = useState<WorkspaceInvitation[]>([]);
  const [shareLinks, setShareLinks] = useState<WorkspaceShareLink[]>([]);
  const [selectedUserId, setSelectedUserId] = useState('');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<'admin' | 'member'>('member');
  const [shareRole, setShareRole] = useState<'admin' | 'member'>('member');
  const [shareExpiresIn, setShareExpiresIn] = useState('168');
  const [shareMaxUses, setShareMaxUses] = useState('');
  const [shareCopied, setShareCopied] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const memberRequest = fetch(`/api/workspaces/${workspace.id}/members`);
      const candidatesRequest = canManage
        ? fetch(`/api/workspaces/${workspace.id}/member-candidates`)
        : Promise.resolve(null);
      const invitationsRequest = canManage
        ? fetch(`/api/workspaces/${workspace.id}/invitations`)
        : Promise.resolve(null);
      const shareLinksRequest = canManage
        ? fetch(`/api/workspaces/${workspace.id}/share-links`)
        : Promise.resolve(null);
      const [memberResponse, candidateResponse, invitationResponse, shareLinksResponse] = await Promise.all([
        memberRequest, candidatesRequest, invitationsRequest, shareLinksRequest,
      ]);
      const memberBody = await memberResponse.json().catch(() => ({}));
      if (!memberResponse.ok) throw new Error(memberBody.detail || '成员列表加载失败');
      setMembers(Array.isArray(memberBody.members) ? memberBody.members : []);
      if (candidateResponse) {
        const candidateBody = await candidateResponse.json().catch(() => ({}));
        if (!candidateResponse.ok) throw new Error(candidateBody.detail || '可添加用户加载失败');
        setCandidates(Array.isArray(candidateBody.candidates) ? candidateBody.candidates : []);
      } else {
        setCandidates([]);
      }
      if (invitationResponse) {
        const invitationBody = await invitationResponse.json().catch(() => ({}));
        if (!invitationResponse.ok) throw new Error(invitationBody.detail || '邀请列表加载失败');
        setInvitations(Array.isArray(invitationBody.invitations) ? invitationBody.invitations : []);
      } else {
        setInvitations([]);
      }
      if (shareLinksResponse) {
        const shareLinksBody = await shareLinksResponse.json().catch(() => ({}));
        if (!shareLinksResponse.ok) throw new Error(shareLinksBody.detail || '分享链接加载失败');
        setShareLinks(Array.isArray(shareLinksBody.share_links) ? shareLinksBody.share_links : []);
      } else {
        setShareLinks([]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '工作区成员读取失败');
    } finally {
      setLoading(false);
    }
  }, [workspace.id, canManage]);

  useEffect(() => { void refresh(); }, [refresh]);

  const mutate = async (key: number | string, url: string, method: string,
                       body?: Record<string, unknown>) => {
    setBusyId(key);
    setError(null);
    try {
      const response = await fetch(url, {
        method,
        ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
      });
      const result = response.status === 204 ? {} : await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || '成员操作失败');
      await refresh();
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '成员操作失败');
      return false;
    } finally {
      setBusyId(null);
    }
  };

  const ownerCount = members.filter((member) => member.role === 'owner').length;
  const currentIsSoleOwner = workspace.role === 'owner' && ownerCount <= 1;

  const addMember = async () => {
    if (!selectedUserId) return;
    const added = await mutate('add', `/api/workspaces/${workspace.id}/members`, 'POST', {
      user_id: selectedUserId,
    });
    if (added) setSelectedUserId('');
  };

  const inviteByEmail = async () => {
    const email = inviteEmail.trim();
    if (!email) return;
    const sent = await mutate('invite', `/api/workspaces/${workspace.id}/members`, 'POST', {
      email, role: inviteRole,
    });
    if (sent) setInviteEmail('');
  };

  const revokeInvitation = async (invitation: WorkspaceInvitation) => {
    if (!window.confirm(`撤销发给 ${invitation.invitee_email} 的邀请？`)) return;
    await mutate(invitation.id, `/api/workspaces/${workspace.id}/invitations/${invitation.id}`, 'DELETE');
  };

  const createShareLink = async () => {
    const body: Record<string, unknown> = { role: shareRole };
    if (shareExpiresIn.trim()) body.expires_in = Number(shareExpiresIn);
    if (shareMaxUses.trim()) body.max_uses = Number(shareMaxUses);
    await mutate('share-link-create', `/api/workspaces/${workspace.id}/share-links`, 'POST', body);
  };

  const copyShareLink = async (link: WorkspaceShareLink) => {
    const url = `${window.location.origin}/join?code=${link.code}`;
    try {
      await navigator.clipboard.writeText(url);
      setShareCopied(true);
      window.setTimeout(() => setShareCopied(false), 1800);
    } catch {
      setError('浏览器未允许复制，请手动复制下方链接');
    }
  };

  const revokeShareLink = async (link: WorkspaceShareLink) => {
    if (!window.confirm('撤销此链接后，已分享的地址将立即失效。继续吗？')) return;
    await mutate(link.id, `/api/workspaces/${workspace.id}/share-links/${link.id}`, 'DELETE');
  };

  const changeRole = async (member: WorkspaceMember, role: WorkspaceMember['role']) => {
    if (role === member.role) return;
    const changed = await mutate(member.id, `/api/workspaces/${workspace.id}/members/${member.id}`,
      'PATCH', { role });
    if (changed && member.user_id === currentUserId) onWorkspaceChanged?.();
  };

  const removeMember = async (member: WorkspaceMember) => {
    if (!window.confirm(`从「${workspace.name}」移除 ${member.name}？工作区历史记录会保留。`)) return;
    await mutate(member.id, `/api/workspaces/${workspace.id}/members/${member.id}`, 'DELETE');
  };

  const leave = async () => {
    if (!window.confirm(`退出「${workspace.name}」？你将无法继续访问该工作区。`)) return;
    const left = await mutate('leave', `/api/workspaces/${workspace.id}/leave`, 'POST');
    if (left) onLeave(workspace.id);
  };

  return (
    <div className="modal-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section className="modal-surface workspace-member-dialog" role="dialog" aria-modal="true"
        aria-labelledby="workspace-member-dialog-title">
        <header className="workspace-member-dialog__header">
          <div className="workspace-member-dialog__title-icon"><Users size={19} /></div>
          <div className="workspace-member-dialog__heading">
            <h2 id="workspace-member-dialog-title">{uiText('工作区成员', 'Workspace members')}</h2>
            <p>{workspace.name} · {ROLE_LABEL[workspace.role as WorkspaceMember['role']] || '成员'}</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭工作区管理" onClick={onClose}>
            <X size={17} />
          </button>
        </header>

        {error && <p className="workspace-member-dialog__error" role="alert">{error}</p>}

        {canManage && <section className="workspace-member-dialog__add" aria-label={uiText('添加成员', 'Add member')}>
          <label htmlFor="workspace-member-candidate">直接添加已有用户</label>
          <div className="workspace-member-dialog__add-row">
            <select id="workspace-member-candidate" aria-label="选择要添加的用户"
              value={selectedUserId} onChange={(event) => setSelectedUserId(event.target.value)}
              disabled={loading || candidates.length === 0}>
              <option value="">{candidates.length ? '选择用户…' : '没有可添加的用户'}</option>
              {candidates.map((candidate) => <option key={candidate.user_id} value={candidate.user_id}>
                {candidate.name} · {candidate.user_id}
              </option>)}
            </select>
            <button type="button" className="btn btn-primary btn-sm" aria-label={uiText('添加成员', 'Add member')}
              disabled={!selectedUserId || busyId !== null} onClick={() => void addMember()}>
              <UserPlus size={14} /> 添加
            </button>
          </div>
          <label htmlFor="workspace-invitation-email" style={{ marginTop: 14 }}>按邮箱邀请</label>
          <div className="workspace-member-dialog__add-row">
            <input id="workspace-invitation-email" type="email" aria-label="邀请用户邮箱"
              placeholder="name@example.com" value={inviteEmail}
              onChange={(event) => setInviteEmail(event.target.value)} disabled={busyId !== null} />
            <select aria-label="邀请角色" value={inviteRole}
              onChange={(event) => setInviteRole(event.target.value as 'admin' | 'member')}
              disabled={busyId !== null}>
              <option value="member">{uiText('成员', 'Members')}</option><option value="admin">{uiText('管理员', 'Admin')}</option>
            </select>
            <button type="button" className="btn btn-primary btn-sm" aria-label="发送工作区邀请"
              disabled={!inviteEmail.trim() || busyId !== null} onClick={() => void inviteByEmail()}>
              <Send size={14} /> 邀请
            </button>
          </div>
        </section>}

        {canManage && <section className="workspace-member-dialog__roster" aria-label="待处理邀请">
          <div className="workspace-member-dialog__roster-heading">
            <strong>待处理邀请</strong><span>{invitations.length} {uiText('项', 'items')}</span>
          </div>
          {invitations.length === 0 ? <p className="workspace-member-dialog__empty">暂无待处理邀请</p>
            : invitations.map((invitation) => <div className="workspace-member-dialog__member" key={invitation.id}>
              <div className="workspace-member-dialog__avatar"><Send size={13} /></div>
              <div className="workspace-member-dialog__identity">
                <strong>{invitation.invitee_email}</strong>
                <span>{invitation.role === 'admin' ? uiText('管理员', 'Admin') : uiText('成员', 'Members')} · 到期 {new Date(invitation.expires_at).toLocaleDateString()}</span>
              </div>
              <button type="button" className="btn btn-ghost btn-sm workspace-member-dialog__remove"
                aria-label={`撤销 ${invitation.invitee_email} 的邀请`} disabled={busyId === invitation.id}
                onClick={() => void revokeInvitation(invitation)}><Trash2 size={14} /></button>
            </div>)}
        </section>}

        {canManage && <section className="workspace-member-dialog__add workspace-share-links" aria-label="分享链接">
          <div className="workspace-member-dialog__roster-heading">
            <strong><Link2 size={14} /> 分享链接</strong>
            <span>创建后旧链接会自动失效</span>
          </div>
          <div className="workspace-member-dialog__add-row">
            <select aria-label="链接加入角色" value={shareRole} onChange={(event) =>
              setShareRole(event.target.value as 'admin' | 'member')} disabled={busyId !== null}>
              <option value="member">加入为成员</option><option value="admin">加入为管理员</option>
            </select>
            <input aria-label="链接有效小时" type="number" min="1" placeholder="有效小时（空为不限期）"
              value={shareExpiresIn} onChange={(event) => setShareExpiresIn(event.target.value)} />
            <input aria-label="链接最大使用次数" type="number" min="1" placeholder="限次（空为不限次）"
              value={shareMaxUses} onChange={(event) => setShareMaxUses(event.target.value)} />
            <button type="button" className="btn btn-primary btn-sm" disabled={busyId !== null}
              onClick={() => void createShareLink()}><Link2 size={14} /> 创建链接</button>
          </div>
          {shareLinks.map((link) => <div className="workspace-share-links__item" key={link.id}>
            <div className="workspace-share-links__url">
              <strong>{link.role === 'admin' ? '管理员链接' : '成员链接'}</strong>
              <input readOnly aria-label="工作区分享链接" value={`${window.location.origin}/join?code=${link.code}`} />
              <span>{link.use_count}{link.max_uses ? ` / ${link.max_uses}` : ''} 次使用
                {link.expires_at ? ` · 到期 ${new Date(link.expires_at).toLocaleString()}` : ' · 不限期'}</span>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" aria-label="复制分享链接"
              onClick={() => void copyShareLink(link)}><Copy size={14} />{shareCopied ? uiText('已复制', 'Copied') : uiText('复制', 'Copy')}</button>
            <button type="button" className="btn btn-ghost btn-sm workspace-member-dialog__remove"
              aria-label="撤销分享链接" disabled={busyId !== null}
              onClick={() => void revokeShareLink(link)}><Trash2 size={14} /> {uiText('撤销', 'Undo')}</button>
          </div>)}
          {shareLinks.length === 0 && <p className="workspace-member-dialog__empty">还没有有效分享链接</p>}
        </section>}

        <section className="workspace-member-dialog__roster" aria-label="成员列表">
          <div className="workspace-member-dialog__roster-heading">
            <strong>{uiText('成员', 'Members')}</strong><span>{loading ? uiText('加载中…', 'Loading…') : `${members.length} 人`}</span>
          </div>
          {loading ? <p className="workspace-member-dialog__empty">正在加载成员…</p>
            : members.length === 0 ? <p className="workspace-member-dialog__empty">当前没有成员</p>
              : members.map((member) => {
                const isSelf = member.user_id === currentUserId;
                const mayEdit = canManage && !(workspace.role === 'admin' && member.role === 'owner');
                const mayRemove = canManage && !isSelf && !(workspace.role === 'admin' && member.role === 'owner')
                  && !(member.role === 'owner' && ownerCount <= 1);
                return <div className="workspace-member-dialog__member" key={member.id}>
                  <div className="workspace-member-dialog__avatar">{(member.name || member.user_id).slice(0, 1).toUpperCase()}</div>
                  <div className="workspace-member-dialog__identity">
                    <strong>{member.name}{isSelf ? '（你）' : ''}</strong>
                    <span>{member.user_id}</span>
                  </div>
                  {mayEdit && !(member.role === 'owner' && ownerCount <= 1) ?
                    <select aria-label={`更改 ${member.name} 的角色`} value={member.role}
                      disabled={busyId === member.id}
                      onChange={(event) => void changeRole(member, event.target.value as WorkspaceMember['role'])}>
                      {workspace.role === 'owner' && <option value="owner">{uiText('拥有者', 'Owner')}</option>}
                      <option value="admin">{uiText('管理员', 'Admin')}</option>
                      <option value="member">{uiText('成员', 'Members')}</option>
                    </select>
                    : <span className={`workspace-member-dialog__role workspace-member-dialog__role--${member.role}`}>
                      {member.role === 'owner' && <Shield size={12} />}{ROLE_LABEL[member.role]}
                    </span>}
                  {mayRemove && <button type="button" className="btn btn-ghost btn-sm workspace-member-dialog__remove"
                    aria-label={`移除 ${member.name}`} disabled={busyId === member.id}
                    onClick={() => void removeMember(member)}><Trash2 size={14} /></button>}
                </div>;
              })}
        </section>

        <footer className="workspace-member-dialog__footer">
          <span>退出后，工作区历史记录仍保留。</span>
          <button type="button" className="btn btn-ghost btn-sm" disabled={currentIsSoleOwner || busyId !== null}
            title={currentIsSoleOwner ? '需先转移拥有者角色' : undefined}
            onClick={() => void leave()}><LogOut size={14} /> 退出工作区</button>
        </footer>
      </section>
    </div>
  );
}
