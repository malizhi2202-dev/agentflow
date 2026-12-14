import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Archive, Plus, RotateCcw, Trash2 } from 'lucide-react';

type QuickAction = {
  id: number; name: string; prompt: string; target_agent_id: number;
  visibility: 'private' | 'public'; archived: boolean; usage_count: number;
};
type Agent = { id: number; name: string; workspace_id?: number | null; status?: string; visibility?: string };

export default function WorkspaceQuickActionLibrary({
  workspaceId, canManagePublic,
}: { workspaceId: number; canManagePublic: boolean }) {
  const uiText = useTranslation();
  const [actions, setActions] = useState<QuickAction[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [name, setName] = useState('');
  const [prompt, setPrompt] = useState('');
  const [agentId, setAgentId] = useState('');
  const [visibility, setVisibility] = useState<'private' | 'public'>('private');
  const [editing, setEditing] = useState<number | null>(null);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const path = `/api/workspaces/${workspaceId}/quick-actions`;

  async function load() {
    setLoading(true);
    try {
      const [actionsResponse, agentsResponse] = await Promise.all([
        fetch(`${path}?include_archived=true`),
        fetch('/api/agents', { headers: { 'X-Workspace-ID': String(workspaceId) } }),
      ]);
      const [actionBody, agentBody] = await Promise.all([
        actionsResponse.json(), agentsResponse.json(),
      ]);
      if (!actionsResponse.ok) throw new Error(actionBody.detail || '快捷操作读取失败');
      if (!agentsResponse.ok) throw new Error(agentBody.detail || 'Agent 目录读取失败');
      setActions(Array.isArray(actionBody) ? actionBody : []);
      setAgents((Array.isArray(agentBody.agents) ? agentBody.agents : []).filter(
        (agent: Agent) => agent.workspace_id === workspaceId && agent.status !== 'archived' && agent.status !== 'disabled',
      ));
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '快捷操作读取失败');
    } finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, [workspaceId]);

  const reset = () => {
    setName(''); setPrompt(''); setAgentId(''); setVisibility('private'); setEditing(null);
  };

  async function save() {
    if (!name.trim() || !prompt.trim() || !agentId) {
      setError('名称、提示词和目标 Agent 都必填'); return;
    }
    setSaving(true); setError('');
    try {
      const response = await fetch(editing === null ? path : `${path}/${editing}`, {
        method: editing === null ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), prompt: prompt.trim(),
          target_agent_id: Number(agentId), visibility }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || '保存失败'));
      reset(); await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '快捷操作保存失败');
    } finally { setSaving(false); }
  }

  async function setArchived(action: QuickAction, archived: boolean) {
    setError('');
    try {
      const response = await fetch(`${path}/${action.id}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ archived }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || '归档失败'));
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '归档快捷操作失败'); }
  }

  async function remove(action: QuickAction) {
    if (!window.confirm(`永久删除快捷操作“${action.name}”？已有评论和运行记录会保留。`)) return;
    setError('');
    try {
      const response = await fetch(`${path}/${action.id}`, { method: 'DELETE' });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || '删除失败'));
      }
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '删除快捷操作失败'); }
  }

  const availableAgents = agents.filter(agent => visibility !== 'public' || agent.visibility === 'public');
  const visibleActions = actions.filter(action => includeArchived || !action.archived);

  return <section className="workspace-settings-block" aria-label={uiText('任务快捷操作', 'Task shortcuts')}>
    <div className="workspace-settings-section-heading">
      <strong>{uiText('任务快捷操作', 'Task shortcuts')}</strong>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()} aria-label="刷新快捷操作">
        <RotateCcw size={13} />{uiText('刷新', 'Refresh')}
      </button>
    </div>
    <p className="workspace-member-dialog__empty">把常用任务指令保存成操作，在任务详情中预览后运行。运行会写入一条可追溯的评论并按目标 Agent 权限派发。</p>
    {error && <p role="alert" className="workspace-member-dialog__error">{error}</p>}
    {loading ? <p className="workspace-member-dialog__empty">正在读取快捷操作…</p> : visibleActions.length === 0
      ? <p className="workspace-member-dialog__empty">{includeArchived ? '还没有可见的快捷操作' : '没有可用操作；可以在下面新建一个'}</p>
      : <div className="workspace-settings-mcp-list">{visibleActions.map(action => <div className="workspace-settings-mcp-row" key={action.id}>
        <span><strong>{action.name}</strong><small>{agents.find(agent => agent.id === action.target_agent_id)?.name || `Agent #${action.target_agent_id}`} · {action.visibility === 'public' ? '工作区共享' : uiText('仅自己', 'Only me')} · 使用 {action.usage_count} {uiText('次', 'times')}{action.archived ? ' · 已归档' : ''}</small>
          <small>{action.prompt}</small></span>
        <div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => {
            setEditing(action.id); setName(action.name); setPrompt(action.prompt);
            setAgentId(String(action.target_agent_id)); setVisibility(action.visibility);
          }}>{uiText('编辑', 'Edit')}</button>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={`${action.archived ? '恢复' : '归档'}快捷操作 ${action.name}`}
            onClick={() => void setArchived(action, !action.archived)}>
            {action.archived ? <RotateCcw size={13} /> : <Archive size={13} />}
          </button>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={`删除快捷操作 ${action.name}`}
            onClick={() => void remove(action)}><Trash2 size={13} /></button>
        </div>
      </div>)}</div>}
    <label className="workspace-settings-field">{uiText('名称', 'Name')}
      <input className="input" aria-label="快捷操作名称" maxLength={128} value={name} onChange={event => setName(event.target.value)} />
    </label>
    <label className="workspace-settings-field">发给 Agent 的指令
      <textarea className="input" aria-label="快捷操作指令" rows={3} maxLength={12000} value={prompt} onChange={event => setPrompt(event.target.value)} />
    </label>
    <div className="workspace-settings-grid">
      <label className="workspace-settings-field">目标 Agent
        <select className="input" aria-label="快捷操作目标 Agent" value={agentId} onChange={event => setAgentId(event.target.value)}>
          <option value="">{uiText('选择 Agent', 'Select agent')}</option>{availableAgents.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
        </select>
      </label>
      <label className="workspace-settings-field">可见范围
        <select className="input" aria-label="快捷操作可见范围" value={visibility} onChange={event => setVisibility(event.target.value as 'private' | 'public')}>
          <option value="private">{uiText('仅自己', 'Only me')}</option>{canManagePublic && <option value="public">工作区共享</option>}
        </select>
      </label>
    </div>
    {visibility === 'public' && <p className="workspace-member-dialog__empty">共享操作只能指向工作区公开 Agent。</p>}
    <label className="workspace-settings-toggle"><span>显示已归档操作</span>
      <input type="checkbox" checked={includeArchived} onChange={event => setIncludeArchived(event.target.checked)} />
    </label>
    <div className="toolbar">
      <button type="button" className="btn btn-primary btn-sm" disabled={saving} onClick={() => void save()}>
        <Plus size={12} />{saving ? uiText('保存中…', 'Saving…') : editing === null ? '添加快捷操作' : '保存快捷操作'}
      </button>
      {editing !== null && <button type="button" className="btn btn-ghost btn-sm" onClick={reset}>{uiText('取消编辑', 'Cancel edit')}</button>}
    </div>
  </section>;
}
