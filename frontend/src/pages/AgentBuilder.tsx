import { useTranslation } from '../language';
import { useEffect, useMemo, useState } from 'react';
import { Brain, Bot, Play, Search, Square, Trash2 } from 'lucide-react';
import { useAgents } from '../stores/agents';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface Props { onSelect?: (agent: any) => void; }

export default function AgentBuilder({ onSelect }: Props) {
  const uiText = useTranslation();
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
          <input aria-label={uiText('搜索 Agent', 'Search agents')} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="按名称、运行时或模型搜索" />
        </label>
        <span className="list-result-count">{filteredAgents.length} {uiText('个 Agent', 'agents')}</span>
        <span className="grow" />
        <button type="button" className="btn btn-primary" onClick={() => onSelect?.({ name: '', description: '' })}><Bot size={15} /> {uiText('创建 Agent', 'Create agent')}</button>
      </div>

      {loading && agents.length === 0 ? <p className="page-note" role="status">正在读取 Agent…</p> : filteredAgents.length === 0 ? (
        <div className="list-empty" role="status">
          {search ? <>没有匹配的 Agent。<button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearch('')}>{uiText('清除搜索', 'Clear search')}</button></> : <>还没有 Agent。<button type="button" className="btn btn-sm btn-primary" onClick={() => onSelect?.({ name: '', description: '' })}>创建第一个 Agent</button></>}
        </div>
      ) : (
        <>
          <div className="agent-card-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: 12 }}>
            {pagination.items.map((agent) => {
              const capabilities = agent.model_config_json?.capabilities || [];
              const memories = loadedMemories[agent.id] || [];
              const abbr = (agent.name || 'AG').trim().slice(0, 2);
              return (
                <article
                  key={agent.id}
                  className="card card-pad"
                  role="button"
                  tabIndex={0}
                  onClick={() => onSelect?.(agent)}
                  onKeyDown={(e) => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onSelect?.(agent); } }}
                  style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: 16, cursor: 'pointer' }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
                      <span
                        aria-hidden="true"
                        style={{
                          width: 36, height: 36, borderRadius: 10, flexShrink: 0, position: 'relative',
                          background: 'var(--ai-soft)', color: 'var(--ai-accent)', border: '1px solid var(--ai-border)',
                          display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 600,
                        }}
                      >
                        {abbr}
                        <span style={{
                          position: 'absolute', right: -2, bottom: -2, width: 8, height: 8, borderRadius: '50%',
                          background: agent.status === 'error' ? 'var(--danger)' : agent.status === 'running' ? 'var(--success)' : 'var(--text-subtle)', border: '1.5px solid #ffffff',
                        }} />
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <button
                          type="button"
                          className="resource-row-title-button line-clamp-1"
                          style={{ background: 'transparent', border: 'none', padding: 0, fontWeight: 600, fontSize: 14, color: 'var(--text-primary)', cursor: 'pointer', textAlign: 'left' }}
                          onClick={(e) => { e.stopPropagation(); onSelect?.(agent); }}
                        >
                          {agent.name}
                        </button>
                        <div className="mono line-clamp-1" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                          {agent.model_name || '使用运行时默认模型'}
                        </div>
                      </div>
                    </div>
                    <span className={`chip ${statusTone(agent.status)}`}>{statusLabel(agent.status)}</span>
                  </div>

                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <span className="chip ai">{agent.runtime || '未配置运行时'}</span>
                    <span className="chip">{agent.project_count ?? 0} 个项目</span>
                    <span className="chip mono">历史累计 {agent.total_tokens_used?.toLocaleString() || 0} tokens</span>
                  </div>

                  {capabilities.length > 0 && (
                    <div className="line-clamp-1" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                      {capabilities.slice(0, 4).join(' · ')}{capabilities.length > 4 ? ` · +${capabilities.length - 4}` : ''}
                    </div>
                  )}

                  {memories.length > 0 && (
                    <div className="agent-memory-preview" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                      <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>最近记忆</span>
                      {memories.slice(0, 3).map((memory: any, index: number) => <span className="chip" key={`${memory.key}-${index}`}>{memory.key}</span>)}
                    </div>
                  )}

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, paddingTop: 8, marginTop: 'auto', borderTop: '1px solid var(--border-subtle)' }}>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ color: 'var(--accent)', padding: '0 4px' }}
                      onClick={(e) => { e.stopPropagation(); onSelect?.(agent); }}
                    >
                      {uiText('查看详情 →', 'View details →')}
                    </button>
                    <div
                      className="resource-row-actions"
                      style={{ display: 'flex', gap: 4, alignItems: 'center' }}
                      onClick={(e) => e.stopPropagation()}
                      onKeyDown={(e) => e.stopPropagation()}
                    >
                      {capabilities.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => loadMemories(agent.id)} disabled={memoryLoading[agent.id]} title="加载近 7 天记忆"><Brain size={14} />{memoryLoading[agent.id] ? '读取中' : memories.length ? `${memories.length} 条记忆` : uiText('记忆', 'Memory')}</button>}
                      {agent.status === 'standby' && <button type="button" className="btn btn-soft btn-sm" aria-label={`运行 ${agent.name}`} title={uiText('运行', 'Run')} onClick={() => runAgent(agent.id)}><Play size={13} /> {uiText('运行', 'Run')}</button>}
                      {agent.status === 'running' && <button type="button" className="btn btn-ghost btn-sm" aria-label={`停止 ${agent.name}`} title={uiText('停止', 'Stop')} onClick={() => stopAgent(agent.id)}><Square size={13} /> {uiText('停止', 'Stop')}</button>}
                      {agent.status !== 'running' && <button type="button" className="btn btn-danger-soft btn-sm danger-action" aria-label={`删除 ${agent.name}`} title={uiText('删除', 'Delete')} onClick={() => { setDeleteError(''); setDeleteId(agent.id); }}><Trash2 size={13} /></button>}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
          <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
        </>
      )}

      {deleteError && <p role="alert" style={{ marginTop: 10, color: 'var(--red)', fontSize: 12 }}>{deleteError}</p>}
      {deleteId !== null && <ConfirmDialog open title={uiText('确认删除', 'Confirm deletion')} message="删除后，该 Agent 将无法继续运行。" onConfirm={async () => {
        setDeleteError('');
        try { await deleteAgent(deleteId); setDeleteId(null); }
        catch (error: any) { setDeleteId(null); setDeleteError(error?.message || '删除 Agent 失败'); }
      }} onCancel={() => setDeleteId(null)} />}
    </div>
  );
}
