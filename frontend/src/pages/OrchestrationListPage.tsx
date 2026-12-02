/** 编排列表页 — 展示所有已部署的编排实例. */
import { useCallback, useEffect, useState } from 'react';
import { Plus, Pencil, Trash2, Network } from 'lucide-react';
import { useOrchestration } from '../stores/orchestration';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { useAuth } from '../stores/auth';

export default function OrchestrationListPage() {
  const { orchestrations, fetchOrchestrations, setVisibility } = useOrchestration();
  const currentUser = useAuth((state) => state.currentUser);
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [visibilityBusyId, setVisibilityBusyId] = useState<number | null>(null);
  const [visibilityErrors, setVisibilityErrors] = useState<Record<number, string>>({});
  const [openRunsFor, setOpenRunsFor] = useState<number | null>(null);
  const [runsByScene, setRunsByScene] = useState<Record<number, any[]>>({});
  const [runTotals, setRunTotals] = useState<Record<number, number>>({});
  const [runLoading, setRunLoading] = useState<number | null>(null);
  const [runErrors, setRunErrors] = useState<Record<number, string>>({});
  const pagination = useClientPagination(orchestrations, 20, 'orchestrations');

  useEffect(() => { fetchOrchestrations(); }, []);

  const loadRunHistory = useCallback(async (sceneId: number, initial = false) => {
    if (initial) setRunLoading(sceneId);
    setRunErrors((previous) => ({ ...previous, [sceneId]: '' }));
    try {
      const response = await fetch(`/api/orchestration/${sceneId}/runs?limit=10&offset=0`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || '运行记录读取失败');
      setRunsByScene((previous) => ({ ...previous, [sceneId]: payload.runs || [] }));
      setRunTotals((previous) => ({ ...previous, [sceneId]: payload.total || 0 }));
    } catch (error: any) {
      setRunErrors((previous) => ({ ...previous, [sceneId]: error?.message || '运行记录读取失败' }));
    } finally {
      if (initial) setRunLoading((current) => current === sceneId ? null : current);
    }
  }, []);

  useEffect(() => {
    if (openRunsFor == null) return;
    const runs = runsByScene[openRunsFor] || [];
    if (!runs.some((run) => run.status === 'queued' || run.status === 'running')) return;
    const timer = window.setInterval(() => { void loadRunHistory(openRunsFor); }, 2000);
    return () => window.clearInterval(timer);
  }, [openRunsFor, runsByScene, loadRunHistory]);

  const handleDelete = async (id: number) => {
    await fetch(`/api/orchestration/${id}`, { method: 'DELETE' });
    setDeleteId(null);
    fetchOrchestrations();
  };

  const handleVisibilityChange = async (sceneId: number, visibility: 'private' | 'public') => {
    setVisibilityBusyId(sceneId);
    setVisibilityErrors((previous) => ({ ...previous, [sceneId]: '' }));
    const result = await setVisibility(sceneId, visibility);
    if (!result.ok) setVisibilityErrors((previous) => ({
      ...previous, [sceneId]: result.error || '场景公开范围更新失败',
    }));
    setVisibilityBusyId(null);
  };

  const toggleRunHistory = async (event: React.MouseEvent, sceneId: number) => {
    event.preventDefault();
    event.stopPropagation();
    if (openRunsFor === sceneId) { setOpenRunsFor(null); return; }
    setOpenRunsFor(sceneId);
    await loadRunHistory(sceneId, !runsByScene[sceneId]);
  };

  const triggerLabel = (source: string) => ({
    api: '手动调用', agent_tool: 'Agent 调用', automation: '自动化触发', agent_binding: 'Agent 绑定',
  }[source] || source || '未知来源');
  const formatValue = (value: any) => typeof value === 'string'
    ? value : value == null ? '—' : JSON.stringify(value, null, 2);

  const bg = 'var(--bg-card)';
  const bd = '1px solid var(--border)';

  return (
    <div style={{ padding: 24, height: '100%', overflow: 'auto' }}>
      <div className="toolbar" style={{ justifyContent: 'flex-end', marginBottom: 20 }}>
        <a href="/orchestration/new" style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 16px', background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 'var(--r-md)', cursor: 'pointer', fontSize: 13, textDecoration: 'none', fontWeight: 500 }}>
          <Plus size={14} /> 添加场景
        </a>
      </div>

      {orchestrations.length === 0 && (
        <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-muted)' }}>
          <p style={{ fontSize: 15, marginBottom: 12 }}>还没有场景</p>
          <a href="/orchestration/new" style={{ color: 'var(--blue)', fontSize: 13 }}>创建第一个场景 →</a>
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {pagination.items.map((orch) => (
          <div key={orch.id}>
            <div className="scene-list-item" role="link" tabIndex={0} onClick={() => { window.location.href = `/orchestration/${orch.id}/edit`; }} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') window.location.href = `/orchestration/${orch.id}/edit`; }} style={{ padding: '16px', background: bg, border: bd, borderRadius: openRunsFor === orch.id ? 'var(--r-md) var(--r-md) 0 0' : 'var(--r-md)', display: 'flex', alignItems: 'center', gap: 14, transition: 'background var(--fast)', color: 'inherit', cursor: 'pointer' }}>
              <Network size={20} color="var(--blue)" />
              <div style={{ width: 8, height: 8, borderRadius: '50%', backgroundColor: orch.status_color || '#5d6068', flexShrink: 0 }} title={orch.status} />
              <div className="scene-list-main" style={{ flex: 1 }}>
                <div style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 14, fontWeight: 600, marginBottom: 2 }}>{orch.name}</div>
                <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                  {orch.agent_count} 个 Agent · 最近保存 {orch.updated_at ? new Date(orch.updated_at).toLocaleString() : '-'}
                </div>
              </div>
              <div className="scene-list-actions" style={{ display: 'flex', gap: 6 }}>
                {currentUser?.id === orch.owner_id
                  ? <select aria-label={`场景 ${orch.name} 公开范围`} className="input"
                      value={orch.visibility || 'private'} disabled={visibilityBusyId === orch.id}
                      onClick={(event) => event.stopPropagation()}
                      onKeyDown={(event) => event.stopPropagation()}
                      onChange={(event) => void handleVisibilityChange(orch.id, event.target.value as 'private' | 'public')}>
                      <option value="private">私有</option><option value="public">公开</option>
                    </select>
                  : <span className="chip" aria-label={`场景 ${orch.name} 当前公开范围`}>
                      {orch.visibility === 'public' ? '公开' : '私有'}
                    </span>}
                <button type="button" onClick={(event) => toggleRunHistory(event, orch.id)} className="btn btn-ghost btn-xs">
                  {openRunsFor === orch.id ? '收起记录' : `运行记录${runTotals[orch.id] ? ` · ${runTotals[orch.id]}` : ''}`}
                </button>
                <span className="scene-list-open" style={{ padding: '4px 10px', background: 'none', border: '1px solid var(--blue)', borderRadius: 'var(--r-sm)', color: 'var(--blue)', fontSize: 11, display: 'flex', alignItems: 'center', gap: 3 }}><Pencil size={12} /> 打开画布</span>
                <button onClick={(event) => { event.preventDefault(); event.stopPropagation(); setDeleteId(orch.id); }} style={{ padding: '4px 6px', background: 'none', border: '1px solid transparent', borderRadius: 'var(--r-sm)', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 11 }}><Trash2 size={14} /></button>
              </div>
            </div>
            {visibilityErrors[orch.id] && <p role="alert" style={{ margin: '4px 0 0', color: 'var(--danger)', fontSize: 11 }}>{visibilityErrors[orch.id]}</p>}
            {openRunsFor === orch.id && (
              <section aria-label={`${orch.name}运行记录`} style={{ padding: 14, border: bd, borderTop: 0, borderRadius: '0 0 var(--r-md) var(--r-md)', background: 'var(--bg-subtle, var(--bg-card))' }}>
                <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 8 }}>
                  <button type="button" className="btn btn-ghost btn-xs" disabled={runLoading === orch.id}
                    onClick={() => void loadRunHistory(orch.id, !runsByScene[orch.id])}>刷新运行记录</button>
                </div>
                {runLoading === orch.id ? <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 12 }}>正在读取运行记录…</p>
                  : runErrors[orch.id] ? <p role="alert" style={{ margin: 0, color: 'var(--danger)', fontSize: 12 }}>{runErrors[orch.id]}</p>
                  : (runsByScene[orch.id] || []).length === 0 ? <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 12 }}>该场景还没有运行记录。</p>
                    : <div style={{ display: 'grid', gap: 10 }}>
                      {(runsByScene[orch.id] || []).map((run) => (
                        <article key={run.id} style={{ padding: 12, border: bd, borderRadius: 'var(--r-sm)', background: bg }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                            <strong style={{ fontSize: 12 }}>Run #{run.id}</strong>
                            <span className={`chip ${run.status === 'succeeded' ? 'ok' : run.status === 'failed' ? 'bad' : 'warn'}`}>{({ queued: '等待运行时上线', running: '运行中', succeeded: '已完成', failed: '失败', cancelled: '已取消' } as Record<string, string>)[run.status] || run.status}</span>
                            <span className="chip">{triggerLabel(run.trigger_source)}</span>
                            <time style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 11 }}>{run.started_at ? new Date(run.started_at).toLocaleString() : '—'}</time>
                          </div>
                          {run.status === 'queued' && <p style={{ color: 'var(--text-secondary)', fontSize: 11, margin: '0 0 8px' }}>
                            等待本机运行时恢复；已完成节点会保留，恢复后自动继续{run.pending_node ? `「${run.pending_node}」` : ''}。
                          </p>}
                          {run.error && <p style={{ color: 'var(--danger)', fontSize: 12, margin: '0 0 8px', whiteSpace: 'pre-wrap' }}>{run.error}</p>}
                          <details>
                            <summary style={{ cursor: 'pointer', fontSize: 12, color: 'var(--text-secondary)' }}>输入、节点结果与最终输出</summary>
                            <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
                              <RunData label="输入" value={formatValue(run.input)} />
                              {Object.entries(run.node_outputs || {}).map(([node, output]) => <RunData key={node} label={node} value={formatValue(output)} />)}
                              {run.output != null && <RunData label="最终输出" value={formatValue(run.output)} />}
                            </div>
                          </details>
                        </article>
                      ))}
                      {runTotals[orch.id] > (runsByScene[orch.id] || []).length && <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 11 }}>仅显示最近 10 条，共 {runTotals[orch.id]} 条。</p>}
                    </div>}
              </section>
            )}
          </div>
        ))}
      </div>
      <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />

      {deleteId && <ConfirmDialog open={true} title="删除场景" message="删除后不可恢复，确定继续？" onConfirm={() => handleDelete(deleteId)} onCancel={() => setDeleteId(null)} />}
    </div>
  );
}

function RunData({ label, value }: { label: string; value: string }) {
  return <div style={{ minWidth: 0 }}>
    <div style={{ color: 'var(--text-muted)', fontSize: 10, marginBottom: 3 }}>{label}</div>
    <pre style={{ margin: 0, padding: 8, borderRadius: 4, background: 'var(--bg-subtle, var(--bg))', fontSize: 11, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 180, overflow: 'auto' }}>{value}</pre>
  </div>;
}
