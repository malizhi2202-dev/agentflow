import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Plus, Settings2, Trash2, X } from 'lucide-react';
import WorkspaceMcpLibrary from './WorkspaceMcpLibrary';
import WorkspaceRuntimeProfileLibrary from './WorkspaceRuntimeProfileLibrary';
import WorkspaceQuickActionLibrary from './WorkspaceQuickActionLibrary';
import WorkspacePluginPackageLibrary from './WorkspacePluginPackageLibrary';

type WorkspaceDetails = {
  id: number;
  role: string;
  name: string;
  description: string;
  context: string;
  issue_prefix: string;
  settings: Record<string, unknown>;
  repos: Array<{ url: string; description?: string }>;
  avatar_url: string | null;
};

export default function WorkspaceSettingsDialog({
  workspaceId, onClose, onSaved,
}: { workspaceId: number; onClose: () => void; onSaved: () => void }) {
  const uiText = useTranslation();
  const [details, setDetails] = useState<WorkspaceDetails | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    let active = true;
    fetch(`/api/workspaces/${workspaceId}`).then(async response => {
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || '工作区资料读取失败');
      return body.workspace as WorkspaceDetails;
    }).then(value => { if (active) setDetails(value); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : '工作区资料读取失败'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [workspaceId]);

  const update = (changes: Partial<WorkspaceDetails>) => setDetails(current => current
    ? { ...current, ...changes } : current);

  const save = async () => {
    if (!details) return;
    if (!details.name.trim()) { setError('工作区名称不能为空'); return; }
    if (!/^[A-Z0-9]{1,10}$/.test(details.issue_prefix.trim().toUpperCase())) {
      setError('任务编号前缀须为 1 到 10 位英文字母或数字'); return;
    }
    const original = await fetch(`/api/workspaces/${workspaceId}`).then(response => response.json());
    const originalPrefix = original.workspace?.issue_prefix;
    if (originalPrefix && originalPrefix !== details.issue_prefix.trim().toUpperCase()
        && !window.confirm(`修改编号前缀会改变此工作区任务编号的显示（${originalPrefix} → ${details.issue_prefix.trim().toUpperCase()}）。继续吗？`)) return;
    setSaving(true); setError('');
    try {
      const response = await fetch(`/api/workspaces/${workspaceId}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: details.name, description: details.description, context: details.context,
          issue_prefix: details.issue_prefix, settings: details.settings, repos: details.repos,
          avatar_url: details.avatar_url,
        }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || '工作区资料保存失败');
      onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '工作区资料保存失败');
    } finally { setSaving(false); }
  };

  const removeWorkspace = async () => {
    if (!details || details.role !== 'owner') return;
    if (!window.confirm(`永久删除工作区“${details.name}”及其项目、任务、对话和工作区设置？共享 Agent 与知识源会保留。此操作无法撤销。`)) return;
    setDeleting(true); setError('');
    try {
      const response = await fetch(`/api/workspaces/${workspaceId}`, { method: 'DELETE' });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || '工作区删除失败');
      }
      onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '工作区删除失败');
    } finally { setDeleting(false); }
  };

  const setSetting = (key: string, value: boolean) => {
    if (!details) return;
    update({ settings: { ...details.settings, [key]: value } });
  };

  return <div className="modal-backdrop" onMouseDown={event => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <section className="modal-surface workspace-member-dialog" role="dialog" aria-modal="true"
      aria-labelledby="workspace-settings-title" style={{ maxWidth: 680 }}>
      <header className="workspace-member-dialog__header">
        <div className="workspace-member-dialog__title-icon"><Settings2 size={18} /></div>
        <div className="workspace-member-dialog__heading">
          <h2 id="workspace-settings-title">{uiText('工作区设置', 'Workspace settings')}</h2>
          <p>名称、任务编号、约定、仓库和运行选项</p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭工作区设置" onClick={onClose}><X size={17} /></button>
      </header>
      {error && <p className="workspace-member-dialog__error" role="alert">{error}</p>}
      {loading ? <p className="workspace-member-dialog__empty">正在读取工作区资料…</p> : details && <div style={{ padding: 18, display: 'grid', gap: 13, maxHeight: '65vh', overflowY: 'auto' }}>
        <label className="workspace-settings-field">{uiText('名称', 'Name')}
          <input className="input" maxLength={128} value={details.name} onChange={event => update({ name: event.target.value })} />
        </label>
        <div className="workspace-settings-grid">
          <label className="workspace-settings-field">任务编号前缀
            <input className="input" maxLength={10} value={details.issue_prefix}
              onChange={event => update({ issue_prefix: event.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 10) })} />
          </label>
          <label className="workspace-settings-field">头像 URL
            <input className="input" placeholder="https://… 或 emoji:🧪" value={details.avatar_url || ''}
              onChange={event => update({ avatar_url: event.target.value || null })} />
          </label>
        </div>
        <label className="workspace-settings-field">简介
          <textarea className="input" rows={2} value={details.description}
            onChange={event => update({ description: event.target.value })} />
        </label>
        <label className="workspace-settings-field">团队约定与 Agent 上下文
          <textarea className="input" rows={4} value={details.context}
            onChange={event => update({ context: event.target.value })} />
        </label>
        <section className="workspace-settings-block" aria-label="GitHub 行为">
          <strong>GitHub 行为</strong>
          {[["github_enabled", "启用 GitHub 集成"], ["github_pr_sidebar_enabled", "显示 PR 关联"],
            ["co_authored_by_enabled", "Agent 提交添加 Co-authored-by"],
            ["github_auto_link_prs_enabled", "自动关联任务与 PR"]].map(([key, label]) =>
              <label key={key} className="workspace-settings-toggle"><span>{label}</span>
                <input type="checkbox" checked={details.settings[key] !== false}
                  disabled={key !== 'github_enabled' && details.settings.github_enabled === false}
                  onChange={event => setSetting(key, event.target.checked)} />
              </label>)}
        </section>
        <section className="workspace-settings-block" aria-label={uiText('关联仓库', 'Linked repository')}>
          <div className="workspace-settings-section-heading"><strong>{uiText('关联仓库', 'Linked repository')}</strong>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => update({ repos: [...details.repos, { url: '', description: '' }] })}><Plus size={13} />添加仓库</button>
          </div>
          {details.repos.length === 0 && <p className="workspace-member-dialog__empty">还没有关联仓库</p>}
          {details.repos.map((repo, index) => <div className="workspace-settings-repo" key={index}>
            <input className="input" aria-label={`仓库地址 ${index + 1}`} placeholder="https://host/org/repo.git 或 git@host:org/repo.git"
              value={repo.url} onChange={event => update({ repos: details.repos.map((row, i) => i === index ? { ...row, url: event.target.value } : row) })} />
            <input className="input" aria-label={`仓库说明 ${index + 1}`} placeholder="用途说明（可选）" value={repo.description || ''}
              onChange={event => update({ repos: details.repos.map((row, i) => i === index ? { ...row, description: event.target.value } : row) })} />
            <button className="btn btn-ghost btn-sm" aria-label={`移除仓库 ${index + 1}`} onClick={() => update({ repos: details.repos.filter((_row, i) => i !== index) })}><Trash2 size={14} /></button>
          </div>)}
        </section>
        <WorkspaceMcpLibrary workspaceId={workspaceId}
          canManage={details.role === 'owner' || details.role === 'admin'} />
        <WorkspaceRuntimeProfileLibrary workspaceId={workspaceId}
          canManage={details.role === 'owner' || details.role === 'admin'} />
        <WorkspacePluginPackageLibrary workspaceId={workspaceId}
          canManage={details.role === 'owner' || details.role === 'admin'} />
        <WorkspaceQuickActionLibrary workspaceId={workspaceId}
          canManagePublic={details.role === 'owner' || details.role === 'admin'} />
      </div>}
      <footer className="workspace-member-dialog__footer">
        <span>仅工作区拥有者和管理员可以保存设置。删除仅限拥有者。</span>
        {details?.role === 'owner' && <button type="button" className="btn btn-danger btn-sm"
          disabled={loading || deleting || saving} onClick={() => void removeWorkspace()}>
          {deleting ? uiText('删除中…', 'Deleting…') : '删除工作区'}
        </button>}
        <button type="button" className="btn btn-primary btn-sm" disabled={!details || loading || saving || deleting} onClick={() => void save()}>
          {saving ? uiText('保存中…', 'Saving…') : '保存设置'}
        </button>
      </footer>
    </section>
  </div>;
}
