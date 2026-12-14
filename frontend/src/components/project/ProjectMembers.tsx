import { useTranslation } from '../../language';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { UserPlus, Users, X } from 'lucide-react';
import Pagination from '../ui/Pagination';

type ProjectMemberRow = { id: number; user_id: string; name: string; created_at?: string };
type UserRow = { id: string; name: string; role?: string; active?: boolean };
type Props = {
  projectId: number;
  workspaceId?: number;
  canManage: boolean;
  projectName?: string;
  onOwnershipChanged?: () => void | Promise<void>;
};

export default function ProjectMembers({ projectId, workspaceId, canManage, projectName, onOwnershipChanged }: Props) {
  const uiText = useTranslation();
  const [members, setMembers] = useState<ProjectMemberRow[]>([]);
  const [owner, setOwner] = useState<{ id: string; name: string } | null>(null);
  const [ownerCandidates, setOwnerCandidates] = useState<UserRow[]>([]);
  const [workspaceCandidates, setWorkspaceCandidates] = useState<UserRow[]>([]);
  const [selected, setSelected] = useState('');
  const [transferOpen, setTransferOpen] = useState(false);
  const [transferTarget, setTransferTarget] = useState('');
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pageSize = 10;

  const load = useCallback(async (nextPage = 1) => {
    setError('');
    const response = await fetch(`/api/projects/${projectId}/members?limit=${pageSize}&offset=${(nextPage - 1) * pageSize}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '项目成员读取失败');
    setMembers(data.members || []); setOwner(data.owner || null); setTotal(data.total || 0);
  }, [projectId]);

  const loadOwnerCandidates = useCallback(async () => {
    if (!canManage) { setOwnerCandidates([]); return; }
    const response = await fetch(`/api/projects/${projectId}/owner-transfer-options`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '工作区成员读取失败');
    setOwnerCandidates(Array.isArray(data.owners) ? data.owners : []);
  }, [canManage, projectId]);

  useEffect(() => {
    let active = true;
    void load().catch((e) => setError(e.message || '项目成员读取失败'));
    if (canManage) {
      void loadOwnerCandidates().catch((e) => { if (active) setError(e.message || '工作区成员读取失败'); });
      if (workspaceId) void fetch(`/api/workspaces/${workspaceId}/member-candidates`)
        .then(async response => { if (!response.ok) throw new Error('工作区候选成员读取失败'); return response.json(); })
        .then(data => { if (active) setWorkspaceCandidates((data.candidates || []).map((row: { user_id: string; name: string }) =>
          ({ id: row.user_id, name: row.name }))); })
        .catch(() => { if (active) setWorkspaceCandidates([]); });
    }
    return () => { active = false; };
  }, [canManage, load, loadOwnerCandidates, workspaceId]);

  const known = new Set([owner?.id, ...members.map((member) => member.user_id)].filter(Boolean));
  const candidates = [...ownerCandidates, ...workspaceCandidates].filter((user) => !known.has(user.id));
  const selectedOwner = ownerCandidates.find((user) => user.id === transferTarget);
  const add = async () => {
    if (!selected || busy) return;
    setBusy(true); setError('');
    try {
      if (workspaceId && workspaceCandidates.some(user => user.id === selected)) {
        const membership = await fetch(`/api/workspaces/${workspaceId}/members`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_id: selected }),
        });
        if (!membership.ok) throw new Error((await membership.json()).detail || '加入工作区失败');
      }
      const response = await fetch(`/api/projects/${projectId}/members`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_id: selected }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '添加成员失败');
      setSelected(''); await load(page);
    } catch (e: any) { setError(e.message || '添加成员失败'); }
    finally { setBusy(false); }
  };
  const remove = async (userId: string) => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/members/${encodeURIComponent(userId)}`, { method: 'DELETE' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '移除成员失败');
      const nextPage = page > 1 && members.length === 1 ? page - 1 : page;
      setPage(nextPage); await load(nextPage);
    } catch (e: any) { setError(e.message || '移除成员失败'); }
    finally { setBusy(false); }
  };

  const transferOwner = async () => {
    if (!selectedOwner || busy) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/transfer-owner`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_owner_id: selectedOwner.id }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = data?.detail;
        const blockers = Array.isArray(detail?.blockers)
          ? detail.blockers.map((item: { message?: string }) => item.message).filter(Boolean).join('；')
          : '';
        throw new Error(blockers || (typeof detail === 'string' ? detail : '项目拥有者转移失败'));
      }
      setTransferOpen(false); setTransferTarget('');
      await load(page);
      await loadOwnerCandidates();
      await onOwnershipChanged?.();
    } catch (e: any) { setError(e.message || '项目拥有者转移失败'); }
    finally { setBusy(false); }
  };

  return <section style={{ display: 'grid', gap: 16, maxWidth: 900 }}>
    <header style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
      <div style={{ flex: 1, minWidth: 220 }}>
        <h2 style={{ margin: 0, fontSize: 18, display: 'flex', alignItems: 'center', gap: 8 }}><Users size={18} /> {uiText('项目成员', 'Project members')}</h2>
        <p style={{ margin: '6px 0 0', color: 'var(--text-secondary)', fontSize: 13 }}>成员可以查看项目、参与项目任务和评论，并读取项目记忆。项目设置与记忆编辑由拥有者管理。</p>
      </div>
      <span className="chip">{total + (owner ? 1 : 0)} {uiText('人', 'people')}</span>
    </header>
    {canManage && <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', padding: 14, border: '1px solid var(--border)', borderRadius: 10, background: 'var(--bg-card)' }}>
      <select aria-label="选择项目成员" className="input" value={selected} onChange={(event) => setSelected(event.target.value)} style={{ flex: '1 1 240px' }}>
        <option value="">选择用户添加到项目</option>
        {candidates.map((user) => <option key={user.id} value={user.id}>{user.name} · {user.id}</option>)}
      </select>
      <button type="button" className="btn btn-primary" disabled={!selected || busy} onClick={() => void add()}><UserPlus size={15} /> {uiText('添加成员', 'Add member')}</button>
    </div>}
    {error && <div role="alert" style={{ color: 'var(--color-danger)', fontSize: 13 }}>{error}</div>}
    <div style={{ display: 'grid', gap: 8 }}>
      {owner && <MemberCard name={owner.name} userId={owner.id} role="项目拥有者">
        {canManage && <div style={{ display: 'grid', gap: 8, justifyItems: 'end' }}>
          {!transferOpen && <button type="button" className="btn btn-ghost btn-sm"
            disabled={busy || ownerCandidates.length === 0}
            onClick={() => { setError(''); setTransferOpen(true); }}>
            转移项目所有权
          </button>}
          {transferOpen && <div style={{ display: 'grid', gap: 8, justifyItems: 'end' }}>
            <select aria-label="新项目拥有者" className="input" value={transferTarget}
              onChange={(event) => setTransferTarget(event.target.value)}>
              <option value="">选择工作区成员</option>
              {ownerCandidates.map((candidate) => <option key={candidate.id} value={candidate.id}>
                {candidate.name} · {candidate.id}
              </option>)}
            </select>
            {selectedOwner && <span role="status" style={{ color: 'var(--text-secondary)', fontSize: 12 }}>
              确认将“{projectName || '此项目'}”的所有权转给 {selectedOwner.name}？
            </span>}
            <div style={{ display: 'flex', gap: 6 }}>
              <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
                onClick={() => { setTransferOpen(false); setTransferTarget(''); }}>{uiText('取消', 'Cancel')}</button>
              <button type="button" className="btn btn-danger btn-sm"
                disabled={!selectedOwner || busy} onClick={() => void transferOwner()}>
                {selectedOwner ? `确认转移给 ${selectedOwner.name}` : '确认转移'}
              </button>
            </div>
          </div>}
        </div>}
      </MemberCard>}
      {members.map((member) => <MemberCard key={member.user_id} name={member.name} userId={member.user_id} role="项目成员">
        {canManage && <button type="button" className="btn btn-ghost btn-sm" disabled={busy} aria-label={`移除 ${member.name}`} onClick={() => void remove(member.user_id)}><X size={15} /> {uiText('移除', 'Remove')}</button>}
      </MemberCard>)}
      {!members.length && <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-secondary)', border: '1px dashed var(--border)', borderRadius: 10 }}>还没有添加协作者。添加后可共同处理项目任务。</div>}
    </div>
    <Pagination page={page} pageCount={Math.max(1, Math.ceil(total / pageSize))} total={total} pageSize={pageSize} onPageChange={(next) => { setPage(next); void load(next).catch((e) => setError(e.message)); }} />
  </section>;
}

function MemberCard({ name, userId, role, children }: { name: string; userId: string; role: string; children?: ReactNode }) {
  return <article style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 14px', background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 10 }}>
    <span aria-hidden="true" style={{ width: 36, height: 36, display: 'grid', placeItems: 'center', borderRadius: '50%', background: 'var(--blue-soft, rgba(59,130,246,.14))', color: 'var(--blue)', fontWeight: 700 }}>{name.slice(0, 1).toUpperCase()}</span>
    <span style={{ flex: 1, minWidth: 0 }}><strong style={{ display: 'block' }}>{name}</strong><small style={{ color: 'var(--text-secondary)' }}>{userId}</small></span>
    <span className="chip">{role}</span>{children}
  </article>;
}
