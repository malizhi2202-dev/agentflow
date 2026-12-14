import { useTranslation } from '../language';
/** 编排列表页 — 展示所有已部署的编排实例. */
import { useCallback, useEffect, useState } from 'react';
import { Plus, Pencil, Trash2, Network } from 'lucide-react';
import { useOrchestration } from '../stores/orchestration';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { useAuth } from '../stores/auth';

export default function OrchestrationListPage() {
  const uiText = useTranslation();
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
  const activeRunOrch = openRunsFor != null ? orchestrations.find((o) => o.id === openRunsFor) : null;

  return (
    <div className="page" style={{ gap: 12, height: '100%', overflow: 'auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <span className="muted" style={{ fontSize: 12.5 }}>
          选择场景，编辑流程图或 YAML。
        </span>
        <a
          href="/orchestration/new"
          className="btn btn-sm btn-primary"
          style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 5 }}
        >
          <Plus size={14} /> 添加场景
        </a>
      </div>

      {orchestrations.length === 0 && (
        <div className="card card-pad" style={{ textAlign: 'center', padding: 48, color: 'var(--text-muted)' }}>
          <p style={{ fontSize: 15, marginBottom: 12 }}>还没有场景</p>
          <a href="/orchestration/new" className="btn btn-sm btn-primary" style={{ textDecoration: 'none' }}>创建第一个场景 →</a>
        </div>
      )}

      {orchestrations.length > 0 && (
        <div className="grid-3">
          {pagination.items.map((orch) => {
            const isDeployed = orch.status === 'deployed' || orch.status === 'active' || orch.status === 'running';
            return (
              <div
                key={orch.id}
                className="card card-pad scene-list-item"
                role="link"
                tabIndex={0}
                onClick={() => { window.location.href = `/orchestration/${orch.id}/edit`; }}
                onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') window.location.href = `/orchestration/${orch.id}/edit`; }}
                style={{ cursor: 'pointer', display: 'flex', flexDirection: 'column', gap: 9 }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                    <Network size={16} color="var(--accent, #1D4ED8)" style={{ flexShrink: 0 }} />
                    <strong className="line-clamp-1" style={{ fontSize: 14 }}>{orch.name}</strong>
                  </div>
                  <span className={`pill ${isDeployed ? 'pill-success' : 'pill-neutral'}`}>
                    {isDeployed ? '已部署' : uiText('草稿', 'Draft')}
                  </span>
                </div>

                <div className="secondary line-clamp-2" style={{ fontSize: 12.5 }}>
                  {(orch as any).description || `可视化多 Agent 编排场景 · 支持 YAML ↔ DAG 双向同步与连线策略`}
                </div>

                <div className="muted" style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  <span>{orch.agent_count} {uiText('节点', 'Node')}</span>
                  <span>·</span>
                  <span>最近保存 {orch.updated_at ? new Date(orch.updated_at).toLocaleString() : '-'}</span>
                </div>

                {visibilityErrors[orch.id] && (
                  <p role="alert" style={{ margin: 0, color: 'var(--danger)', fontSize: 11 }}>{visibilityErrors[orch.id]}</p>
                )}

                <div
                  className="scene-list-actions"
                  style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, marginTop: 'auto', paddingTop: 8, borderTop: '1px solid var(--border-subtle)', flexWrap: 'wrap' }}
                  onClick={(event) => event.stopPropagation()}
                  onKeyDown={(event) => event.stopPropagation()}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    {currentUser?.id === orch.owner_id ? (
                      <select
                        aria-label={`场景 ${orch.name} 公开范围`}
                        className="input"
                        style={{ height: 26, fontSize: 11.5, padding: '0 6px' }}
                        value={orch.visibility || 'private'}
                        disabled={visibilityBusyId === orch.id}
                        onChange={(event) => void handleVisibilityChange(orch.id, event.target.value as 'private' | 'public')}
                      >
                        <option value="private">{uiText('私有', 'Private')}</option>
                        <option value="public">{uiText('公开', 'Public')}</option>
                      </select>
                    ) : (
                      <span className="pill pill-neutral" aria-label={`场景 ${orch.name} 当前公开范围`}>
                        {orch.visibility === 'public' ? uiText('公开', 'Public') : uiText('私有', 'Private')}
                      </span>
                    )}
                    <button type="button" onClick={(event) => toggleRunHistory(event, orch.id)} className="btn btn-sm">
                      {openRunsFor === orch.id ? '收起记录' : `运行记录${runTotals[orch.id] ? ` · ${runTotals[orch.id]}` : ''}`}
                    </button>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-soft scene-list-open"
                      onClick={() => { window.location.href = `/orchestration/${orch.id}/edit`; }}
                    >
                      <Pencil size={12} /> 打开画布
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      aria-label={`删除场景 ${orch.name}`}
                      onClick={(event) => { event.preventDefault(); event.stopPropagation(); setDeleteId(orch.id); }}
                      style={{ color: 'var(--text-muted)', padding: '4px 6px' }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {activeRunOrch && (
        <section aria-label={`${activeRunOrch.name}运行记录`} className="card card-pad" style={{ background: '#FCFCFA' }}>
          <div className="section-header" style={{ marginBottom: 10 }}>
            <span className="section-title">{activeRunOrch.name} · 运行记录</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <button
                type="button"
                className="btn btn-sm"
                disabled={runLoading === activeRunOrch.id}
                onClick={() => void loadRunHistory(activeRunOrch.id, !runsByScene[activeRunOrch.id])}
              >
                刷新运行记录
              </button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpenRunsFor(null)}>{uiText('收起', 'Collapse')}</button>
            </div>
          </div>
          {runLoading === activeRunOrch.id ? <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 12 }}>正在读取运行记录…</p>
            : runErrors[activeRunOrch.id] ? <p role="alert" style={{ margin: 0, color: 'var(--danger)', fontSize: 12 }}>{runErrors[activeRunOrch.id]}</p>
            : (runsByScene[activeRunOrch.id] || []).length === 0 ? <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 12 }}>该场景还没有运行记录。</p>
              : <div style={{ display: 'grid', gap: 10 }}>
                {(runsByScene[activeRunOrch.id] || []).map((run) => (
                  <article key={run.id} style={{ padding: 12, border: bd, borderRadius: 'var(--r-sm)', background: bg }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                      <strong style={{ fontSize: 12 }}>Run #{run.id}</strong>
                      <span className={`pill ${run.status === 'succeeded' ? 'pill-success' : run.status === 'failed' ? 'pill-danger' : 'pill-warning'}`}>{({ queued: '等待运行时上线', running: '运行中', succeeded: '已完成', failed: '失败', cancelled: '已取消' } as Record<string, string>)[run.status] || run.status}</span>
                      <span className="pill pill-neutral">{triggerLabel(run.trigger_source)}</span>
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
                {runTotals[activeRunOrch.id] > (runsByScene[activeRunOrch.id] || []).length && <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 11 }}>仅显示最近 10 条，共 {runTotals[activeRunOrch.id]} 条。</p>}
              </div>}
        </section>
      )}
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
