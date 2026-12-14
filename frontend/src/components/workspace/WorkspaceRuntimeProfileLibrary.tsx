import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Cpu, Plus, RotateCcw, Trash2 } from 'lucide-react';

type RuntimeProfile = {
  id: string;
  display_name: string;
  runtime_type: 'dsh' | 'codex';
  command_name: string;
  fixed_args: string[];
  description: string;
  enabled: boolean;
};

export default function WorkspaceRuntimeProfileLibrary({ workspaceId, canManage }: {
  workspaceId: number; canManage: boolean;
}) {
  const uiText = useTranslation();
  const [profiles, setProfiles] = useState<RuntimeProfile[]>([]);
  const [name, setName] = useState('');
  const [runtimeType, setRuntimeType] = useState<'dsh' | 'codex'>('dsh');
  const [commandName, setCommandName] = useState('');
  const [fixedArgsText, setFixedArgsText] = useState('');
  const [description, setDescription] = useState('');
  const [enabled, setEnabled] = useState(true);
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const path = `/api/workspaces/${workspaceId}/runtime-profiles`;

  async function load() {
    setLoading(true);
    try {
      const response = await fetch(path);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || '运行时配置读取失败');
      setProfiles(body);
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '运行时配置读取失败');
    } finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, [workspaceId]);

  function resetForm() {
    setName(''); setCommandName(''); setFixedArgsText(''); setDescription('');
    setRuntimeType('dsh'); setEnabled(true); setEditing(null);
  }

  async function save() {
    setError('');
    if (!name.trim() || !commandName.trim()) { setError('显示名称和命令必填'); return; }
    const body: Record<string, unknown> = editing === null ? {
      display_name: name.trim(), runtime_type: runtimeType,
      command_name: commandName.trim(),
      fixed_args: fixedArgsText.split('\n').map(value => value.trim()).filter(Boolean),
      description: description.trim(), enabled,
    } : {
      display_name: name.trim(), command_name: commandName.trim(),
      fixed_args: fixedArgsText.split('\n').map(value => value.trim()).filter(Boolean),
      description: description.trim(), enabled,
    };
    try {
      const response = await fetch(editing === null ? path : `${path}/${editing}`, {
        method: editing === null ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail || '保存失败'));
      resetForm(); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '运行时配置保存失败'); }
  }

  async function remove(profile: RuntimeProfile) {
    if (!window.confirm(`删除运行时配置“${profile.display_name}”？可运行 Agent 仍绑定时会阻止删除。`)) return;
    try {
      const response = await fetch(`${path}/${profile.id}`, { method: 'DELETE' });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail || '删除失败'));
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '运行时配置删除失败'); }
  }

  return <section className="workspace-settings-block" aria-label={uiText('工作区运行时配置', 'Workspace runtime settings')}>
    <div className="workspace-settings-section-heading">
      <strong><Cpu size={14} /> 外部运行时配置</strong>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()} aria-label="刷新运行时配置">
        <RotateCcw size={13} />{uiText('刷新', 'Refresh')}
      </button>
    </div>
    <p className="workspace-member-dialog__empty">配置在工作区内共享。命令和固定参数会由已授权 daemon 在本机 PATH 中解析；账号凭据仍保留在执行机器。</p>
    {error && <p role="alert" className="workspace-member-dialog__error">{error}</p>}
    {loading ? <p className="workspace-member-dialog__empty">正在读取运行时配置…</p> : profiles.length === 0
      ? <p className="workspace-member-dialog__empty">当前工作区尚未配置 DSh / Codex 运行时</p>
      : <div className="workspace-settings-mcp-list">{profiles.map(profile => <div className="workspace-settings-mcp-row" key={profile.id}>
        <span><strong>{profile.display_name}</strong><small>{profile.runtime_type.toUpperCase()} · {profile.command_name} · {profile.fixed_args.length} 个固定参数 · {profile.enabled ? uiText('已启用', 'Enabled') : uiText('已停用', 'Inactive')}</small>
          {profile.description && <small>{profile.description}</small>}</span>
        {canManage && <div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => {
            setEditing(profile.id); setName(profile.display_name); setRuntimeType(profile.runtime_type);
            setCommandName(profile.command_name); setFixedArgsText(profile.fixed_args.join('\n'));
            setDescription(profile.description); setEnabled(profile.enabled);
          }}>{uiText('编辑', 'Edit')}</button>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={`删除运行时配置 ${profile.display_name}`}
            onClick={() => void remove(profile)}><Trash2 size={13} /></button>
        </div>}
      </div>)}</div>}
    {canManage && <div className="workspace-settings-mcp-form">
      <label className="workspace-settings-field">{uiText('显示名称', 'Display name')}
        <input className="input" aria-label="运行时配置名称" maxLength={128} value={name} onChange={event => setName(event.target.value)} />
      </label>
      <div className="workspace-settings-grid">
        <label className="workspace-settings-field">协议运行时
          <select className="input" aria-label="运行时协议" value={runtimeType} disabled={editing !== null}
            onChange={event => setRuntimeType(event.target.value as 'dsh' | 'codex')}>
            <option value="dsh">DSh</option><option value="codex">Codex</option>
          </select>
        </label>
        <label className="workspace-settings-field">命令 token
          <input className="input" aria-label="运行时命令" maxLength={256} placeholder="codex-team" value={commandName} onChange={event => setCommandName(event.target.value)} />
        </label>
      </div>
      <label className="workspace-settings-field">固定参数（每行一个 argv 参数）
        <textarea className="input" aria-label="运行时固定参数" rows={3} value={fixedArgsText} onChange={event => setFixedArgsText(event.target.value)} />
      </label>
      <label className="workspace-settings-field">用途说明
        <input className="input" aria-label="运行时用途说明" maxLength={2000} value={description} onChange={event => setDescription(event.target.value)} />
      </label>
      {editing !== null && <label className="workspace-settings-toggle"><span>{uiText('启用', 'Enable')}</span>
        <input type="checkbox" checked={enabled} onChange={event => setEnabled(event.target.checked)} />
      </label>}
      <div className="toolbar">
        <button type="button" className="btn btn-primary btn-sm" onClick={() => void save()}>
          <Plus size={12} />{editing === null ? '添加运行时配置' : uiText('保存配置', 'Save settings')}
        </button>
        {editing !== null && <button type="button" className="btn btn-ghost btn-sm" onClick={resetForm}>{uiText('取消编辑', 'Cancel edit')}</button>}
      </div>
    </div>}
  </section>;
}
