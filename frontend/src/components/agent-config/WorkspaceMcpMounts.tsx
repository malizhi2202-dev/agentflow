import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Plus, X } from 'lucide-react';

type Server = { id: number; name: string; transport: string; enabled?: boolean };

export default function WorkspaceMcpMounts({ agentId, workspaceId }: {
  agentId?: number; workspaceId: number | null;
}) {
  const uiText = useTranslation();
  const [catalog, setCatalog] = useState<Server[]>([]);
  const [bound, setBound] = useState<Server[]>([]);
  const [pick, setPick] = useState('');
  const [error, setError] = useState('');
  const agentPath = `/api/agents/${agentId}/mcp-servers`;

  async function load() {
    if (!agentId || !workspaceId) return;
    try {
      const [catalogResponse, boundResponse] = await Promise.all([
        fetch(`/api/workspaces/${workspaceId}/mcp-servers`), fetch(agentPath),
      ]);
      const [catalogBody, boundBody] = await Promise.all([catalogResponse.json(), boundResponse.json()]);
      if (!catalogResponse.ok || !boundResponse.ok) throw new Error('工作区 MCP 授权读取失败');
      setCatalog(catalogBody); setBound(boundBody); setError('');
    } catch (cause) { setError(cause instanceof Error ? cause.message : '工作区 MCP 授权读取失败'); }
  }

  useEffect(() => { void load(); }, [agentId, workspaceId]);

  async function update(url: string, init?: RequestInit) {
    try {
      const response = await fetch(url, init);
      const body = response.status === 204 ? null : await response.json().catch(() => null);
      if (!response.ok) throw new Error(body?.detail || 'MCP 授权更新失败');
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'MCP 授权更新失败'); }
  }

  if (!workspaceId) return <section role="region" aria-label="工作区 MCP 授权">
    <p>请先选择工作区，再管理该工作区的 MCP 授权。</p>
  </section>;

  const boundIds = new Set(bound.map(server => server.id));
  const available = catalog.filter(server => !boundIds.has(server.id));
  return <section role="region" aria-label="工作区 MCP 授权" style={{ margin: '0 0 14px' }}>
    <p className="section-title" style={{ fontSize: 11.5 }}>当前工作区 MCP 服务</p>
    <p style={{ fontSize: 11, color: 'var(--text-muted)' }}>凭据由工作区管理；这里只决定该 Agent 在当前工作区是否可调用。</p>
    {error && <p role="alert">{error}</p>}
    <div className="toolbar" style={{ margin: '8px 0' }}>
      {bound.map(server => <span className="chip" key={server.id}>
        {server.name} · {server.transport}
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, marginLeft: 6 }}>
          <input type="checkbox" aria-label={`启用工作区 MCP ${server.name}`} checked={server.enabled !== false}
            onChange={event => void update(`${agentPath}/${server.id}/enabled`, {
              method: 'PUT', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ enabled: event.target.checked }),
            })} />{uiText('启用', 'Enable')}
        </label>
        <button type="button" aria-label={`撤销工作区 MCP ${server.name}`} onClick={() => void update(`${agentPath}/${server.id}`, { method: 'DELETE' })}
          style={{ background: 'none', border: 0, cursor: 'pointer', display: 'inline-flex' }}><X size={11} /></button>
      </span>)}
      {!bound.length && <span>当前工作区尚未授权 MCP 服务</span>}
    </div>
    {available.length > 0 ? <div style={{ display: 'flex', gap: 8 }}>
      <select aria-label="选择工作区 MCP 服务" value={pick} onChange={event => setPick(event.target.value)}>
        <option value="">选择一个工作区 MCP 服务</option>
        {available.map(server => <option key={server.id} value={server.id}>{server.name} · {server.transport}</option>)}
      </select>
      <button type="button" className="btn btn-primary btn-sm" disabled={!pick} onClick={() => {
        void update(agentPath, { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ server_id: Number(pick) }) }).then(() => setPick(''));
      }}><Plus size={12} />授权</button>
    </div> : <p>没有可授权的工作区 MCP 服务。</p>}
  </section>;
}
