import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Link2, Plus, RotateCcw, Trash2 } from 'lucide-react';

type McpServer = { id: number; name: string; transport: string };

export default function WorkspaceMcpLibrary({ workspaceId, canManage }: {
  workspaceId: number; canManage: boolean;
}) {
  const uiText = useTranslation();
  const [servers, setServers] = useState<McpServer[]>([]);
  const [name, setName] = useState('');
  const [config, setConfig] = useState('');
  const [editing, setEditing] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const path = `/api/workspaces/${workspaceId}/mcp-servers`;

  async function load() {
    setLoading(true);
    try {
      const response = await fetch(path);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || 'MCP 服务读取失败');
      setServers(body);
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'MCP 服务读取失败');
    } finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, [workspaceId]);

  const save = async () => {
    setError('');
    let parsed: unknown;
    if (config.trim()) {
      try { parsed = JSON.parse(config); }
      catch { setError('MCP 配置必须是有效的 JSON 对象'); return; }
      if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') {
        setError('MCP 配置必须是有效的 JSON 对象'); return;
      }
    }
    if (!name.trim()) { setError('请输入服务名称'); return; }
    const body: Record<string, unknown> = { name: name.trim() };
    if (parsed) body.config = parsed;
    if (editing === null && !parsed) { setError('新服务需要填写连接 JSON 配置'); return; }
    try {
      const response = await fetch(editing === null ? path : `${path}/${editing}`, {
        method: editing === null ? 'POST' : 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'MCP 服务保存失败');
      setName(''); setConfig(''); setEditing(null);
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'MCP 服务保存失败'); }
  };

  const remove = async (server: McpServer) => {
    if (!window.confirm(`删除工作区 MCP 服务“${server.name}”？它将从所有 Agent 上解绑。`)) return;
    try {
      const response = await fetch(`${path}/${server.id}`, { method: 'DELETE' });
      if (!response.ok) throw new Error('MCP 服务删除失败');
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'MCP 服务删除失败'); }
  };

  return <section className="workspace-settings-block" aria-label="工作区 MCP 服务">
    <div className="workspace-settings-section-heading">
      <strong><Link2 size={14} /> MCP 服务库</strong>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()} aria-label="刷新 MCP 服务">
        <RotateCcw size={13} />{uiText('刷新', 'Refresh')}
      </button>
    </div>
    <p className="workspace-member-dialog__empty">连接凭据只写入、不回显；服务加入工作区后，还需在 Agent 能力页单独授权。</p>
    {error && <p role="alert" className="workspace-member-dialog__error">{error}</p>}
    {loading ? <p className="workspace-member-dialog__empty">正在读取 MCP 服务…</p> : servers.length === 0
      ? <p className="workspace-member-dialog__empty">工作区还没有 MCP 服务</p>
      : <div className="workspace-settings-mcp-list">{servers.map(server => <div className="workspace-settings-mcp-row" key={server.id}>
        <span><strong>{server.name}</strong><small>{server.transport}</small></span>
        {canManage && <div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => {
            setEditing(server.id); setName(server.name); setConfig('');
          }}>改名 / 更新凭据</button>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={`删除 MCP 服务 ${server.name}`}
            onClick={() => void remove(server)}><Trash2 size={13} /></button>
        </div>}
      </div>)}</div>}
    {canManage && <div className="workspace-settings-mcp-form">
      <label className="workspace-settings-field">{editing === null ? '服务名称' : '服务名称（留空时不允许保存）'}
        <input className="input" aria-label="工作区 MCP 服务名称" value={name} maxLength={128}
          onChange={event => setName(event.target.value)} placeholder="例如：docs_search" />
      </label>
      <label className="workspace-settings-field">连接 JSON{editing !== null && '（留空则保留现有凭据）'}
        <textarea className="input" aria-label="工作区 MCP 连接 JSON" rows={4} value={config}
          onChange={event => setConfig(event.target.value)} placeholder={'{\n  "type": "http",\n  "url": "https://…",\n  "headers": {"Authorization": "Bearer …"}\n}'} />
      </label>
      <div className="workspace-settings-section-heading">
        {editing !== null && <button type="button" className="btn btn-ghost btn-sm" onClick={() => {
          setEditing(null); setName(''); setConfig('');
        }}>{uiText('取消编辑', 'Cancel edit')}</button>}
        <button type="button" className="btn btn-primary btn-sm" onClick={() => void save()}>
          <Plus size={13} />{editing === null ? '添加 MCP 服务' : '保存 MCP 服务'}
        </button>
      </div>
    </div>}
    {!canManage && <p className="workspace-member-dialog__empty">只有工作区拥有者和管理员可以修改 MCP 服务。</p>}
  </section>;
}
