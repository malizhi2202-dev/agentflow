import { useEffect, useMemo, useState } from 'react';
import { Brain, Bot, Play, Search, Square, Trash2 } from 'lucide-react';
import { useAgents } from '../stores/agents';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface Props { onSelect?: (agent: any) => void; }

export default function AgentBuilder({ onSelect }: Props) {
  const { agents, fetchAgents, deleteAgent, runAgent, stopAgent, loading } = useAgents();
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [deleteError, setDeleteError] = useState('');
  const [memoryLoading, setMemoryLoading] = useState<Record<number, boolean>>({});
  const [loadedMemories, setLoadedMemories] = useState<Record<number, any[]>>({});
  const [search, setSearch] = useState('');

  useEffect(() => { fetchAgents(); }, [fetchAgents]);

  const loadMemories = async (agentId: number) => {
    setMemoryLoading((prev) => ({ ...prev, [agentId]: true }));
    try {
      const res = await fetch(`/api/agents/${agentId}/load-memory`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ limit: 20, days: 7 }),
      });
      const data = await res.json();
      setLoadedMemories((prev) => ({ ...prev, [agentId]: data.memories || [] }));
    } catch (error) {
      console.error('加载记忆失败:', error);
    } finally {
      setMemoryLoading((prev) => ({ ...prev, [agentId]: false }));
    }
  };

  const filteredAgents = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    if (!term) return agents;
    return agents.filter((agent) => [agent.name, agent.runtime, agent.model_name]
      .some((value) => String(value || '').toLocaleLowerCase().includes(term)));
  }, [agents, search]);
  const pagination = useClientPagination(filteredAgents, 20, search);

  const statusTone = (status: string) => status === 'standby' || status === 'completed' ? 'ok' : status === 'running' ? 'info' : status === 'error' ? 'bad' : '';
  const statusLabel = (status: string) => ({ standby: '待命', running: '运行中', completed: '已完成', error: '错误', disabled: '已禁用' } as Record<string, string>)[status] || status;

  return (
    <div className="page">
      <div className="list-toolbar">
        <label className="list-search">
          <Search size={15} aria-hidden="true" />
          <input aria-label="搜索 Agent" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="按名称、运行时或模型搜索" />
        </label>
        <span className="list-result-count">{filteredAgents.length} 个 Agent</span>
        <span className="grow" />
        <button type="button" className="btn btn-primary" onClick={() => onSelect?.({ name: '', description: '' })}><Bot size={15} /> 创建 Agent</button>
      </div>

      {loading && agents.length === 0 ? <p className="page-note" role="status">正在读取 Agent…</p> : filteredAgents.length === 0 ? (
        <div className="list-empty" role="status">
          {search ? <>没有匹配的 Agent。<button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearch('')}>清除搜索</button></> : <>还没有 Agent。<button type="button" className="btn btn-sm btn-primary" onClick={() => onSelect?.({ name: '', description: '' })}>创建第一个 Agent</button></>}
        </div>
      ) : (
        <>
          <div className="resource-list agent-resource-list">
            {pagination.items.map((agent) => {
              const capabilities = agent.model_config_json?.capabilities || [];
              const memories = loadedMemories[agent.id] || [];
              return (
                <div key={agent.id}>
                  <div className="resource-row agent-resource-row">
                    <div className="resource-row-main">
                      <div className="agent-name-line">
                        <Bot size={16} aria-hidden="true" />
                        <button type="button" className="resource-row-title-button" onClick={() => onSelect?.(agent)}>{agent.name}</button>
                        <span className={`chip ${statusTone(agent.status)}`}>{statusLabel(agent.status)}</span>
                      </div>
                      {capabilities.length > 0 && <div className="resource-row-detail">{capabilities.slice(0, 4).join(' · ')}{capabilities.length > 4 ? ` · +${capabilities.length - 4}` : ''}</div>}
                    </div>
                    <div className="resource-row-secondary agent-resource-runtime">
                      <span>{agent.runtime || '未配置运行时'}</span>
                      <span className="resource-row-detail">{agent.model_name || '使用运行时默认模型'}</span>
                    </div>
                    <div className="resource-row-secondary agent-resource-usage">
                      <span>{agent.project_count} 个项目</span>
                      <span className="resource-row-detail">已用 {agent.total_tokens_used?.toLocaleString() || 0} tokens</span>
                    </div>
                    <div className="resource-row-actions">
                      {capabilities.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => loadMemories(agent.id)} disabled={memoryLoading[agent.id]} title="加载近 7 天记忆"><Brain size={14} />{memoryLoading[agent.id] ? '读取中' : memories.length ? `${memories.length} 条记忆` : '记忆'}</button>}
                      {agent.status === 'standby' && <button type="button" className="btn btn-ghost btn-sm" aria-label={`运行 ${agent.name}`} title="运行" onClick={() => runAgent(agent.id)}><Play size={14} /></button>}
                      {agent.status === 'running' && <button type="button" className="btn btn-ghost btn-sm" aria-label={`停止 ${agent.name}`} title="停止" onClick={() => stopAgent(agent.id)}><Square size={14} /></button>}
                      {agent.status !== 'running' && <button type="button" className="btn btn-ghost btn-sm danger-action" aria-label={`删除 ${agent.name}`} title="删除" onClick={() => { setDeleteError(''); setDeleteId(agent.id); }}><Trash2 size={14} /></button>}
                    </div>
                  </div>
                  {memories.length > 0 && <div className="agent-memory-preview"><span>最近记忆</span>{memories.slice(0, 3).map((memory: any, index: number) => <span className="chip" key={`${memory.key}-${index}`}>{memory.key}</span>)}</div>}
                </div>
              );
            })}
          </div>
          <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
        </>
      )}

      {deleteError && <p role="alert" style={{ marginTop: 10, color: 'var(--red)', fontSize: 12 }}>{deleteError}</p>}
      {deleteId !== null && <ConfirmDialog open title="确认删除" message="删除后，该 Agent 将无法继续运行。" onConfirm={async () => {
        setDeleteError('');
        try { await deleteAgent(deleteId); setDeleteId(null); }
        catch (error: any) { setDeleteId(null); setDeleteError(error?.message || '删除 Agent 失败'); }
      }} onCancel={() => setDeleteId(null)} />}
    </div>
  );
}
