import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { Plus, Shield } from 'lucide-react';
import PersonalChannels from '../components/PersonalChannels';
import { useAuth, UserInfo, authHeaders } from '../stores/auth';
import { invalidateCache } from '../utils/requestDedup';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface Project { name: string; root?: string; has_specs?: boolean; is_current?: boolean; }

const ALL_PERMISSIONS = [
  { key: 'project:read', label: '查看项目', desc: '查看项目列表、变更、文档内容', dangerous: false },
  { key: 'project:write', label: '编辑项目', desc: '修改配置、文件、门禁、工作流', dangerous: false },
  { key: 'project:delete', label: '删除产物/角色', desc: '允许删除变更、产物文件和专家角色', dangerous: true },
  { key: 'workflow:stop', label: '停止流程', desc: '允许中断正在执行的工作流', dangerous: true },
  { key: 'user:manage', label: '管理用户', desc: '允许创建、编辑、删除其他用户', dangerous: true },
  { key: 'audit:view', label: '查看审计日志', desc: '允许查看所有操作的审计记录', dangerous: true },
];

export default function UserManagement() {
  const uiText = useTranslation();
  const { userList, fetchUsers, isAdmin } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [editingUser, setEditingUser] = useState<UserInfo | null>(null);
  const [editForm, setEditForm] = useState<any>({});
  const [editError, setEditError] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  const [showAdd, setShowAdd] = useState(false);
  const [addError, setAddError] = useState('');
  const [savingAdd, setSavingAdd] = useState(false);
  const [newUser, setNewUser] = useState({
    id: '', name: '', email: '', role: 'user', password: '123456',
    project_ids: [] as string[],
    custom_permissions: [] as string[],
  });
  const [deleteTarget, setDeleteTarget] = useState<UserInfo | null>(null);
  const userPagination = useClientPagination(userList, 20, 'users');

  useEffect(() => {
    fetchUsers();
    fetch('/api/admin/projects', { headers: authHeaders() })
      .then((r) => r.json())
      .then((d) => setProjects(d.projects || []))
      .catch(() => {});
  }, []);

  const jsonHeaders = () => ({ 'Content-Type': 'application/json', ...authHeaders() });

  const startEdit = (u: UserInfo) => {
    setEditError('');
    setEditingUser(u);
    setEditForm({
      name: u.name,
      email: u.email || '',
      role: u.role,
      password: '',
      project_ids: [...(u.project_ids || [])],
      custom_permissions: [...((u as any).custom_permissions || [])],
      active: u.active !== false,
    });
  };

  const saveEdit = async () => {
    if (!editingUser) return;
    setEditError('');
    setSavingEdit(true);
    try {
      const payload = { ...editForm };
      if (!payload.password) delete payload.password;
      const res = await fetch(`/api/auth/users/${editingUser.id}`, {
        method: 'PUT',
        headers: jsonHeaders(),
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.ok === false) {
        setEditError(data.detail || '保存失败');
        return;
      }
      invalidateCache('/api/auth/users');
      await fetchUsers();
      setEditingUser(null);
    } catch (e: any) {
      setEditError(e?.message || '保存失败');
    } finally {
      setSavingEdit(false);
    }
  };

  const toggleActive = async (u: UserInfo) => {
    const nextActive = u.active === false;
    await fetch(`/api/auth/users/${u.id}`, {
      method: 'PUT',
      headers: jsonHeaders(),
      body: JSON.stringify({
        name: u.name,
        email: u.email || '',
        role: u.role,
        project_ids: u.project_ids || [],
        custom_permissions: (u as any).custom_permissions || [],
        active: nextActive,
      }),
    });
    invalidateCache('/api/auth/users');
    await fetchUsers();
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    await fetch(`/api/auth/users/${deleteTarget.id}`, { method: 'DELETE', headers: authHeaders() });
    setDeleteTarget(null);
    invalidateCache('/api/auth/users');
    await fetchUsers();
  };

  const addUser = async () => {
    setAddError('');
    const trimmedId = newUser.id.trim();
    const trimmedName = newUser.name.trim();
    if (!trimmedId || !trimmedName) {
      setAddError('请填写用户 ID 与显示名称');
      return;
    }
    setSavingAdd(true);
    try {
      const res = await fetch('/api/auth/users', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify({ ...newUser, id: trimmedId, name: trimmedName, email: newUser.email.trim(), active: true }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok !== false) {
        setShowAdd(false);
        setNewUser({ id: '', name: '', email: '', role: 'user', password: '123456', project_ids: [], custom_permissions: [] });
        invalidateCache('/api/auth/users');
        await fetchUsers();
      } else {
        setAddError(data.detail || '创建失败');
      }
    } catch (e: any) {
      setAddError(e?.message || '创建失败');
    } finally {
      setSavingAdd(false);
    }
  };

  const toggleProject = (ids: string[], name: string) =>
    ids.includes(name) ? ids.filter((p) => p !== name) : [...ids, name];

  const togglePerm = (perms: string[], key: string) =>
    perms.includes(key) ? perms.filter((p) => p !== key) : [...perms, key];

  if (!isAdmin) {
    return (
      <div className="card card-pad muted" style={{ padding: 60, textAlign: 'center' }}>
        <Shield size={40} style={{ marginBottom: 12, opacity: 0.2 }} />
        <p style={{ fontSize: 14 }}>{uiText('需要管理员权限', 'Admin access required')}</p>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* 顶部栏（对齐原型 renderUsersPage） */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <span className="pill pill-neutral mono">
          {userList.length} 个平台用户（含显式 6 项权限、归属项目与启停状态）
        </span>
        <button onClick={() => { setShowAdd(true); setAddError(''); }} className="btn btn-sm btn-primary">
          <Plus size={13} /> {uiText('新增用户', 'Add user')}
        </button>
      </div>

      {/* 7 列用户表（对齐原型 clean-table） */}
      <div className="card table-wrap">
        <table className="clean-table" aria-label="平台用户清单">
          <thead>
            <tr>
              <th>{uiText('用户 ID / 名称', 'User ID / name')}</th>
              <th>{uiText('邮箱（工作区邀请）', 'Email for workspace invites')}</th>
              <th>{uiText('角色', 'Role')}</th>
              <th>{uiText('状态', 'Status')}</th>
              <th>{uiText('归属项目', 'Project')}</th>
              <th>{uiText('显式权限', 'Explicit permissions')}</th>
              <th>{uiText('操作', 'Actions')}</th>
            </tr>
          </thead>
          <tbody>
            {userPagination.items.length === 0 && (
              <tr><td colSpan={7} className="muted" style={{ textAlign: 'center', padding: 24 }}>暂无用户记录</td></tr>
            )}
            {userPagination.items.map((u) => {
              const customPerms: string[] = (u as any).custom_permissions || [];
              const projIds: string[] = u.project_ids || [];
              const isActive = u.active !== false;
              return (
                <tr key={u.id} style={{ opacity: isActive ? 1 : 0.65 }}>
                  <td>
                    <strong>{u.name}</strong> <span className="mono muted">{u.id}</span>
                  </td>
                  <td className="mono muted">{u.email || '—'}</td>
                  <td>
                    <span className={`pill ${u.role === 'admin' ? 'pill-accent' : 'pill-neutral'}`}>
                      {u.role === 'admin' ? uiText('管理员', 'Admin') : uiText('普通用户', 'Standard user')}
                    </span>
                  </td>
                  <td>
                    <span className={`pill ${isActive ? 'pill-success' : 'pill-neutral'}`}>
                      {isActive ? uiText('已启用', 'Enabled') : uiText('已禁用', 'Disabled')}
                    </span>
                  </td>
                  <td style={{ fontSize: 12 }}>
                    {projIds.length > 0 ? projIds.join('、') : <span className="muted">未分配</span>}
                  </td>
                  <td style={{ fontSize: 11.5 }}>
                    {u.role === 'admin' ? (
                      <span className="pill pill-success">全权限豁免</span>
                    ) : customPerms.length > 0 ? (
                      <div style={{ display: 'flex', gap: 3, flexWrap: 'wrap' }}>
                        {customPerms.map((pk) => (
                          <span key={pk} className="pill pill-neutral mono" style={{ fontSize: 10.5 }}>{pk}</span>
                        ))}
                      </div>
                    ) : (
                      <span className="muted">无显式权限</span>
                    )}
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                      <button className="btn btn-sm" onClick={() => startEdit(u)}>{uiText('编辑', 'Edit')}</button>
                      {u.id !== 'admin' && (
                        <>
                          <button className="btn btn-sm" onClick={() => void toggleActive(u)}>
                            {isActive ? uiText('禁用', 'Disable') : uiText('启用', 'Enable')}
                          </button>
                          <button className="btn btn-sm btn-danger-soft" onClick={() => setDeleteTarget(u)}>
                            {uiText('删除', 'Delete')}
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Pagination {...userPagination} pageSize={20} onPageChange={userPagination.setPage} />

      {/* ── 新增用户模态框 ── */}
      {showAdd && (
        <div
          className="modal-mask open"
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(15,23,42,0.42)' }}
          onClick={() => setShowAdd(false)}
          role="dialog" aria-modal="true" aria-label={uiText('新增用户', 'Add user')}
        >
          <div className="modal" style={{ maxWidth: 560, width: '92%' }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <span className="modal-title">{uiText('新增用户', 'Add user')}</span>
              <button className="icon-btn" onClick={() => setShowAdd(false)} aria-label={uiText('关闭', 'Close')}>×</button>
            </div>
            <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: '72vh', overflowY: 'auto' }}>
              <div className="grid-2">
                <div className="field">
                  <label className="field-label">用户 ID（英文） *</label>
                  <input className="input mono" placeholder="例如：alice" value={newUser.id} onChange={(e) => setNewUser({ ...newUser, id: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">显示名称 *</label>
                  <input className="input" placeholder="例如：Alice" value={newUser.name} onChange={(e) => setNewUser({ ...newUser, name: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">账号邮箱（工作区邀请）</label>
                  <input className="input mono" type="email" placeholder="alice@example.com" value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">{uiText('角色', 'Role')}</label>
                  <select className="input" value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}>
                    <option value="user">普通用户</option>
                    <option value="admin">{uiText('管理员', 'Admin')}</option>
                  </select>
                </div>
              </div>
              <div className="field">
                <label className="field-label">初始密码</label>
                <input className="input" type="password" value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} />
              </div>

              <div>
                <div className="field-label" style={{ marginBottom: 6 }}>{uiText('归属项目', 'Project')}</div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                  {projects.map((p) => (
                    <button
                      key={p.name}
                      type="button"
                      onClick={() => setNewUser({ ...newUser, project_ids: toggleProject(newUser.project_ids, p.name) })}
                      className={`btn btn-sm ${newUser.project_ids.includes(p.name) ? 'btn-primary' : ''}`}
                    >
                      {p.name}
                    </button>
                  ))}
                  {projects.length === 0 && <span className="muted" style={{ fontSize: 12 }}>暂无可选项目</span>}
                  {newUser.role === 'admin' && <span className="muted" style={{ fontSize: 11.5 }}>管理员默认可见全部项目</span>}
                </div>
              </div>

              {newUser.role !== 'admin' && (
                <div style={{ padding: 10, background: 'var(--bg-canvas)', borderRadius: 8, border: '1px solid var(--border-subtle)' }}>
                  <div className="field-label" style={{ marginBottom: 6 }}>显式权限分配（无默认权限）</div>
                  {ALL_PERMISSIONS.map((perm) => (
                    <label
                      key={perm.key}
                      style={{ display: 'flex', alignItems: 'flex-start', gap: 8, padding: '6px 0', cursor: 'pointer', borderBottom: '1px solid var(--border-subtle)' }}
                    >
                      <input
                        type="checkbox"
                        checked={newUser.custom_permissions.includes(perm.key)}
                        onChange={() => setNewUser({ ...newUser, custom_permissions: togglePerm(newUser.custom_permissions, perm.key) })}
                        style={{ marginTop: 2 }}
                      />
                      <div>
                        <div style={{ fontSize: 12, fontWeight: 600 }}>
                          {perm.label} <span className="mono muted" style={{ fontSize: 10.5 }}>{perm.key}</span>
                          {perm.dangerous && <span className="pill pill-danger" style={{ marginLeft: 6, fontSize: 10 }}>高危</span>}
                        </div>
                        <div className="muted" style={{ fontSize: 11 }}>{perm.desc}</div>
                      </div>
                    </label>
                  ))}
                </div>
              )}
              {addError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{addError}</div>}
            </div>
            <div className="modal-footer">
              <button className="btn btn-sm" onClick={() => setShowAdd(false)}>{uiText('取消', 'Cancel')}</button>
              <button className="btn btn-sm btn-primary" disabled={savingAdd} onClick={() => void addUser()}>
                {savingAdd ? uiText('创建中…', 'Creating…') : '创建用户'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── 编辑用户模态框 ── */}
      {editingUser && (
        <div
          className="modal-mask open"
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(15,23,42,0.42)' }}
          onClick={() => setEditingUser(null)}
          role="dialog" aria-modal="true" aria-label={`编辑用户 ${editingUser.name}`}
        >
          <div className="modal" style={{ maxWidth: 560, width: '92%' }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <span className="modal-title">编辑用户 · {editingUser.name} <span className="mono muted">({editingUser.id})</span></span>
              <button className="icon-btn" onClick={() => setEditingUser(null)} aria-label={uiText('关闭', 'Close')}>×</button>
            </div>
            <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: '72vh', overflowY: 'auto' }}>
              <div className="grid-2">
                <div className="field">
                  <label className="field-label">{uiText('显示名称', 'Display name')}</label>
                  <input className="input" value={editForm.name || ''} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">账号邮箱</label>
                  <input className="input mono" type="email" value={editForm.email || ''} onChange={(e) => setEditForm({ ...editForm, email: e.target.value })} />
                </div>
                <div className="field">
                  <label className="field-label">{uiText('角色', 'Role')}</label>
                  <select className="input" value={editForm.role || 'user'} onChange={(e) => setEditForm({ ...editForm, role: e.target.value })}>
                    <option value="user">普通用户</option>
                    <option value="admin">{uiText('管理员', 'Admin')}</option>
                  </select>
                </div>
                <div className="field">
                  <label className="field-label">重置密码（留空不修改）</label>
                  <input className="input" type="password" value={editForm.password || ''} onChange={(e) => setEditForm({ ...editForm, password: e.target.value })} />
                </div>
              </div>

              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                <input
                  type="checkbox"
                  checked={editForm.active !== false}
                  disabled={editingUser.id === 'admin'}
                  onChange={(e) => setEditForm({ ...editForm, active: e.target.checked })}
                />
                账号处于启用状态
              </label>

              <div>
                <div className="field-label" style={{ marginBottom: 6 }}>{uiText('归属项目', 'Project')}</div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {projects.map((p) => (
                    <button
                      key={p.name}
                      type="button"
                      onClick={() => setEditForm({ ...editForm, project_ids: toggleProject(editForm.project_ids || [], p.name) })}
                      className={`btn btn-sm ${(editForm.project_ids || []).includes(p.name) ? 'btn-primary' : ''}`}
                    >
                      {p.name}
                    </button>
                  ))}
                </div>
              </div>

              {editForm.role !== 'admin' && (
                <div style={{ padding: 10, background: 'var(--bg-canvas)', borderRadius: 8, border: '1px solid var(--border-subtle)' }}>
                  <div className="field-label" style={{ marginBottom: 6 }}>显式权限分配</div>
                  {ALL_PERMISSIONS.map((perm) => (
                    <label
                      key={perm.key}
                      style={{ display: 'flex', alignItems: 'flex-start', gap: 8, padding: '6px 0', cursor: 'pointer', borderBottom: '1px solid var(--border-subtle)' }}
                    >
                      <input
                        type="checkbox"
                        checked={(editForm.custom_permissions || []).includes(perm.key)}
                        onChange={() => setEditForm({ ...editForm, custom_permissions: togglePerm(editForm.custom_permissions || [], perm.key) })}
                        style={{ marginTop: 2 }}
                      />
                      <div>
                        <div style={{ fontSize: 12, fontWeight: 600 }}>
                          {perm.label} <span className="mono muted" style={{ fontSize: 10.5 }}>{perm.key}</span>
                          {perm.dangerous && <span className="pill pill-danger" style={{ marginLeft: 6, fontSize: 10 }}>高危</span>}
                        </div>
                        <div className="muted" style={{ fontSize: 11 }}>{perm.desc}</div>
                      </div>
                    </label>
                  ))}
                </div>
              )}
              <PersonalChannels key={editingUser.id} uid={editingUser.id} admin={isAdmin} />
              {editError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{editError}</div>}
            </div>
            <div className="modal-footer">
              <button className="btn btn-sm" onClick={() => setEditingUser(null)}>{uiText('取消', 'Cancel')}</button>
              <button className="btn btn-sm btn-primary" disabled={savingEdit} onClick={() => void saveEdit()}>
                {savingEdit ? uiText('保存中…', 'Saving…') : '保存变更'}
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        title="删除用户"
        message={`确认删除用户「${deleteTarget?.name}」(${deleteTarget?.id})？删除后该用户将无法登录。`}
        danger
        onConfirm={confirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
