import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Bot, FolderKanban, Shield, Trash2, UserRound, Users, X } from 'lucide-react';
import { useProjects } from '../../stores/projects';
import { useAgents } from '../../stores/agents';
import { useTeams } from '../../stores/teams';

export type AclResourceType = 'knowledge_source' | 'memory_space' | 'memory';
export type AclSubjectType = 'user' | 'project' | 'team' | 'agent';

interface AclGrantRow {
  id?: number;
  subject_type: AclSubjectType;
  subject_id: string;
  permission?: string;
  display_name: string;
  origin: 'grant' | 'mount';
}

interface AclPayload {
  resource_type: AclResourceType;
  resource_id: number;
  owner_id: string;
  visibility: string;
  can_manage: boolean;
  grants: AclGrantRow[];
  mounts: AclGrantRow[];
  summary: { users: number; projects: number; teams: number; agents: number };
}

interface Props {
  open: boolean;
  resourceType: AclResourceType;
  resourceId: number | null;
  resourceName: string;
  onClose: () => void;
}

export default function ResourceAclDrawer({ open, resourceType, resourceId, resourceName, onClose }: Props) {
  const uiText = useTranslation();
  const { projects } = useProjects();
  const { agents } = useAgents();
  const { teams, fetchTeams } = useTeams();

  const [acl, setAcl] = useState<AclPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [subjectType, setSubjectType] = useState<AclSubjectType>('project');
  const [subjectId, setSubjectId] = useState('');
  const [permission, setPermission] = useState('read');
  const [busy, setBusy] = useState(false);

  const loadAcl = async () => {
    if (!resourceId) return;
    setLoading(true);
    setError('');
    try {
      const res = await fetch(`/api/acl/${resourceType}/${resourceId}`, { cache: 'no-store' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || '读取权限信息失败');
      setAcl(data as AclPayload);
    } catch (err: any) {
      setError(err?.message || '读取权限信息失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && resourceId) {
      void loadAcl();
      if (teams.length === 0) void fetchTeams();
    }
  }, [open, resourceType, resourceId]);

  if (!open || !resourceId) return null;

  const handleGrant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!subjectId.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await fetch(`/api/acl/${resourceType}/${resourceId}/grants`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          subject_type: subjectType,
          subject_id: subjectId.trim(),
          permission,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || '新增授权失败');
      setSubjectId('');
      await loadAcl();
    } catch (err: any) {
      setError(err?.message || '新增授权失败');
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (grantId: number) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await fetch(`/api/acl/${resourceType}/${resourceId}/grants/${grantId}`, { method: 'DELETE' });
      if (!res.ok && res.status !== 204) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || '撤销授权失败');
      }
      await loadAcl();
    } catch (err: any) {
      setError(err?.message || '撤销授权失败');
    } finally {
      setBusy(false);
    }
  };

  const subjectIcon = (kind: AclSubjectType) => {
    if (kind === 'user') return <UserRound size={13} />;
    if (kind === 'project') return <FolderKanban size={13} />;
    if (kind === 'team') return <Users size={13} />;
    return <Bot size={13} />;
  };

  return (
    <div className="af-drawer-overlay" role="dialog" aria-modal="true" aria-label="四主体访问与挂载权限" onClick={onClose}>
      <div className="af-drawer" onClick={(e) => e.stopPropagation()}>
        <div className="af-modal-head" style={{ padding: '12px 16px', marginBottom: 0 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 15, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Shield size={15} color="var(--accent)" /> {uiText('四主体权限视角', 'Permissions by actor')}
            </h3>
            <div className="line-clamp-1" style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
              {resourceName}
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭权限抽屉" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="af-drawer-body" style={{ display: 'grid', gap: 12 }}>
          {loading && !acl ? (
            <p className="page-note">正在读取用户、项目、团队与 Agent 授权范围…</p>
          ) : acl ? (
            <>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 6 }}>
                <div className="stat" style={{ padding: 8 }}>
                  <div className="stat-label">👤 用户</div>
                  <div className="stat-value mono" style={{ fontSize: 16 }}>{acl.summary.users}</div>
                </div>
                <div className="stat" style={{ padding: 8 }}>
                  <div className="stat-label">📁 项目</div>
                  <div className="stat-value mono" style={{ fontSize: 16 }}>{acl.summary.projects}</div>
                </div>
                <div className="stat" style={{ padding: 8 }}>
                  <div className="stat-label">👥 团队</div>
                  <div className="stat-value mono" style={{ fontSize: 16 }}>{acl.summary.teams}</div>
                </div>
                <div className="stat" style={{ padding: 8 }}>
                  <div className="stat-label">🤖 Agent</div>
                  <div className="stat-value mono" style={{ fontSize: 16 }}>{acl.summary.agents}</div>
                </div>
              </div>

              <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                拥有者：<strong className="mono">{acl.owner_id || '—'}</strong> · 公开范围：
                <span className="chip" style={{ marginLeft: 4 }}>{acl.visibility === 'public' ? '公开可读' : uiText('受限授权', 'Restricted access')}</span>
              </div>

              {acl.can_manage && (
                <form onSubmit={handleGrant} style={{ display: 'grid', gap: 8, padding: 10, border: '1px solid var(--border)', borderRadius: 8, background: 'var(--bg-sidebar, #f9f8f5)' }}>
                  <strong style={{ fontSize: 12 }}>新增主体授权（撤销后下一次调用立即失效）</strong>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <select
                      aria-label="授权主体类型"
                      value={subjectType}
                      onChange={(e) => {
                        setSubjectType(e.target.value as AclSubjectType);
                        setSubjectId('');
                      }}
                    >
                      <option value="project">{uiText('项目', 'Project')}</option>
                      <option value="team">{uiText('团队', 'Team')}</option>
                      <option value="agent">Agent</option>
                      <option value="user">{uiText('用户', 'User')}</option>
                    </select>

                    {subjectType === 'project' && projects.length > 0 ? (
                      <select aria-label={uiText('选择授权目标', 'Select access target')} value={subjectId} onChange={(e) => setSubjectId(e.target.value)} style={{ flex: 1 }}>
                        <option value="">选择项目…</option>
                        {projects.map((p) => <option key={p.id} value={String(p.id)}>{p.name} (#{p.id})</option>)}
                      </select>
                    ) : subjectType === 'team' && teams.length > 0 ? (
                      <select aria-label={uiText('选择授权目标', 'Select access target')} value={subjectId} onChange={(e) => setSubjectId(e.target.value)} style={{ flex: 1 }}>
                        <option value="">选择团队…</option>
                        {teams.map((t) => <option key={t.id} value={String(t.id)}>{t.name} (#{t.id})</option>)}
                      </select>
                    ) : subjectType === 'agent' && agents.length > 0 ? (
                      <select aria-label={uiText('选择授权目标', 'Select access target')} value={subjectId} onChange={(e) => setSubjectId(e.target.value)} style={{ flex: 1 }}>
                        <option value="">选择 Agent…</option>
                        {agents.map((a) => <option key={a.id} value={String(a.id)}>{a.name} (#{a.id})</option>)}
                      </select>
                    ) : (
                      <input
                        aria-label="授权目标标识"
                        value={subjectId}
                        onChange={(e) => setSubjectId(e.target.value)}
                        placeholder={subjectType === 'user' ? '输入用户账号 ID' : '输入目标编号'}
                        style={{ flex: 1 }}
                      />
                    )}

                    <select aria-label="授权级别" value={permission} onChange={(e) => setPermission(e.target.value)}>
                      <option value="read">只读引用</option>
                      <option value="mount">允许挂载</option>
                    </select>
                  </div>
                  <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !subjectId.trim()}>
                    添加授权
                  </button>
                </form>
              )}

              {error && <div role="alert" style={{ color: 'var(--danger, #b91c1c)', fontSize: 12 }}>{error}</div>}

              <div>
                <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>显式授权记录 ({acl.grants.length})</div>
                {acl.grants.length === 0 ? (
                  <p className="page-note" style={{ margin: 0 }}>尚无额外主体显式授权。</p>
                ) : (
                  <div style={{ display: 'grid', gap: 6 }}>
                    {acl.grants.map((g) => (
                      <div key={g.id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--bg-surface, #fff)' }}>
                        {subjectIcon(g.subject_type)}
                        <span style={{ fontSize: 12.5, flex: 1 }} className="line-clamp-1">{g.display_name}</span>
                        <span className="chip">{g.permission === 'mount' ? '可挂载' : uiText('只读', 'Read-only')}</span>
                        {acl.can_manage && g.id && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            aria-label={`撤销 ${g.display_name}`}
                            disabled={busy}
                            onClick={() => void handleRevoke(g.id!)}
                          >
                            <Trash2 size={12} /> {uiText('撤销', 'Undo')}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {acl.mounts.length > 0 && (
                <div>
                  <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>实时挂载来源 ({acl.mounts.length})</div>
                  <div style={{ display: 'grid', gap: 6 }}>
                    {acl.mounts.map((m, idx) => (
                      <div key={`${m.subject_type}:${m.subject_id}:${idx}`} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 8 }}>
                        {subjectIcon(m.subject_type)}
                        <span style={{ fontSize: 12.5, flex: 1 }}>{m.display_name}</span>
                        <span className="chip info">实时挂载</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : error ? (
            <div role="alert" style={{ color: 'var(--danger, #b91c1c)', fontSize: 12 }}>{error}</div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
