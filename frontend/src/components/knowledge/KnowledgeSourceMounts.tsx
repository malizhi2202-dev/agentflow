import { useTranslation } from '../../language';
import { useCallback, useEffect, useState } from 'react';
import { BookOpen, Link2, Unlink } from 'lucide-react';

type TargetKind = 'project' | 'agent';

interface Props { target: TargetKind; targetId: number; canManage: boolean; }

export default function KnowledgeSourceMounts({ target, targetId, canManage }: Props) {
  const uiText = useTranslation();
  const [mounts, setMounts] = useState<any[]>([]);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [catalogTotal, setCatalogTotal] = useState(0);
  const [selected, setSelected] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const root = `/api/${target === 'project' ? 'projects' : 'agents'}/${targetId}/knowledge-source-mounts`;

  const load = useCallback(async (signal?: AbortSignal) => {
    const [mountResponse, catalogResponse] = await Promise.all([
      fetch(root, { signal }), fetch('/api/knowledge-source-catalog?limit=100', { signal }),
    ]);
    if (signal?.aborted) return;
    const mountData = await mountResponse.json();
    const catalogData = await catalogResponse.json();
    if (!mountResponse.ok) throw new Error(mountData?.detail || '已挂载资料读取失败');
    if (!catalogResponse.ok) throw new Error(catalogData?.detail || '可挂载资料读取失败');
    const nextMounts = Array.isArray(mountData.mounts) ? mountData.mounts : [];
    const nextCatalog = Array.isArray(catalogData.sources) ? catalogData.sources : [];
    setMounts(nextMounts);
    setCatalog(nextCatalog);
    setCatalogTotal(Number(catalogData.total) || 0);
    setSelected((current) => nextCatalog.some((source: any) => String(source.id) === current
      && !nextMounts.some((mount: any) => mount.knowledge_source_id === source.id))
      ? current
      : String(nextCatalog.find((source: any) => !nextMounts.some((mount: any) => mount.knowledge_source_id === source.id))?.id || ''));
  }, [root]);

  useEffect(() => {
    const controller = new AbortController();
    setMounts([]); setCatalog([]); setCatalogTotal(0); setError('');
    if (!canManage) return () => controller.abort();
    Promise.resolve().then(() => load(controller.signal)).catch((reason: any) => {
      if (!controller.signal.aborted) setError(reason?.message || '知识资料挂载读取失败');
    });
    return () => controller.abort();
  }, [canManage, load]);

  const add = async () => {
    if (!selected || busy) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(root, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ knowledge_source_id: Number(selected) }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '挂载失败');
      await load();
    } catch (reason: any) { setError(reason?.message || '挂载失败'); }
    finally { setBusy(false); }
  };

  const loadMore = async () => {
    if (busy || catalog.length >= catalogTotal) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/knowledge-source-catalog?limit=100&offset=${catalog.length}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '更多资料读取失败');
      setCatalog((current) => current.concat(Array.isArray(data.sources) ? data.sources : []));
      setCatalogTotal(Number(data.total) || catalogTotal);
    } catch (reason: any) { setError(reason?.message || '更多资料读取失败'); }
    finally { setBusy(false); }
  };

  const remove = async (sourceId: number) => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`${root}/${sourceId}`, { method: 'DELETE' });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || '卸载失败');
      await load();
    } catch (reason: any) { setError(reason?.message || '卸载失败'); }
    finally { setBusy(false); }
  };

  const choices = catalog.filter((source) => !mounts.some((mount) => mount.knowledge_source_id === source.id));
  return <section aria-label={uiText('挂载知识资料', 'Attach knowledge')} style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 14, marginBottom: 14, background: 'var(--bg-card)' }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
      <BookOpen size={16} color="var(--color-primary)" /><strong style={{ fontSize: 13 }}>{uiText('挂载知识资料', 'Attach knowledge')}</strong>
      <span className="chip">{mounts.length} 个引用</span>
    </div>
    {canManage && <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
      <select aria-label="选择要挂载的知识资料" className="input" value={selected} onChange={(event) => setSelected(event.target.value)} disabled={busy || choices.length === 0}>
        {choices.length === 0 && <option value="">没有可挂载的已索引资料</option>}
        {choices.map((source) => <option key={source.id} value={source.id}>{source.name} · {source.visibility === 'public' ? uiText('公开', 'Public') : '本人'}</option>)}
      </select>
      <button className="btn btn-primary btn-sm" onClick={add} disabled={busy || !selected}><Link2 size={13} />{uiText('挂载知识资料', 'Attach knowledge')}</button>
    </div>}
    {canManage && catalog.length < catalogTotal && <button className="btn btn-ghost btn-sm" onClick={loadMore} disabled={busy} style={{ marginBottom: 10 }}>
      加载更多资料（{catalog.length}/{catalogTotal}）
    </button>}
    {mounts.length > 0 ? <div style={{ display: 'grid', gap: 7 }}>
      {mounts.map((mount) => <div key={mount.id} style={{ display: 'flex', alignItems: 'center', gap: 8, border: '1px solid var(--border)', borderRadius: 8, padding: '8px 10px' }}>
        <BookOpen size={14} /><div style={{ flex: 1, minWidth: 0 }}><strong>{mount.source?.name || `资料源 #${mount.knowledge_source_id}`}</strong>
          <div style={{ fontSize: 11, color: 'var(--text-dim)' }}>{mount.available ? `实时引用 · ${mount.source?.visibility === 'public' ? '公开' : '本人资料'}` : '来源已撤权或不可用'}</div></div>
        {canManage && <button className="btn btn-ghost btn-sm" onClick={() => remove(mount.knowledge_source_id)} disabled={busy} aria-label={`卸载 ${mount.source?.name || mount.knowledge_source_id}`}><Unlink size={13} />卸载</button>}
      </div>)}
    </div> : <p style={{ fontSize: 12, color: 'var(--text-dim)', margin: 0 }}>尚未挂载资料。挂载只引用已索引内容，不共享连接凭据；来源撤回公开后会立即停止读取。</p>}
    {error && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, marginTop: 8 }}>{error}</div>}
  </section>;
}
