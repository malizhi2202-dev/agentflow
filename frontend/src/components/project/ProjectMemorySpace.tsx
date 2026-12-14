import { useTranslation } from '../../language';
import '../knowledge/approved-knowledge.css';
import { useEffect, useRef, useState } from 'react';
import { BookOpen, ChevronLeft, ChevronRight, LockKeyhole, Pencil, Plus, Globe2, Trash2, FileText, Upload, Eye } from 'lucide-react';
import KnowledgeSourceMounts from '../knowledge/KnowledgeSourceMounts';

interface MemoryEntry { id: number; title: string; content: string; updated_at?: string; }
interface MemoryDocument { entry_id?: number; material_type?: string; content?: string; id: number; name: string; filename: string; extension: string; size_bytes: number; status: string; chunk_count: number; description?: string; category?: string; source_kind?: string; source_id?: number; version?: string; }
interface MemoryChunk { id: number; chunk_index: number; content: string; }
interface Props {
  projectId: number;
  initialTab?: 'entries' | 'documents';
  knowledgeView?: boolean;
  canManage: boolean;
  canMountKnowledge?: boolean;
  visibility?: 'private' | 'public';
  onVisibilityChange?: (visibility: 'private' | 'public') => void | Promise<void>;
}

const PAGE_SIZE = 20;
const card: React.CSSProperties = { border: '1px solid var(--border)', borderRadius: 10, padding: 16, background: 'var(--bg-card)', minWidth: 0 };
const field: React.CSSProperties = { width: '100%', boxSizing: 'border-box', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 12px', color: 'var(--color-text)', background: 'var(--bg-input)', font: 'inherit' };

export default function ProjectMemorySpace({ projectId, initialTab = 'entries', knowledgeView = false, canManage, canMountKnowledge = canManage, visibility = 'private', onVisibilityChange }: Props) {
  const uiText = useTranslation();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [entries, setEntries] = useState<MemoryEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [currentVisibility, setCurrentVisibility] = useState(visibility);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState<MemoryEntry | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [tab, setTab] = useState<'entries' | 'documents'>(initialTab);
  const [category, setCategory] = useState('');
  const [documentSearch, setDocumentSearch] = useState('');
  const [documentQuery, setDocumentQuery] = useState('');
  const [documentStatus, setDocumentStatus] = useState('');
  const [documentSource, setDocumentSource] = useState('');
  const [materialType, setMaterialType] = useState('');
  useEffect(() => { const timer = window.setTimeout(() => setDocumentQuery(documentSearch.trim()), 250); return () => window.clearTimeout(timer); }, [documentSearch]);
  const [documents, setDocuments] = useState<MemoryDocument[]>([]);
  const [documentTotal, setDocumentTotal] = useState(0);
  const [documentPage, setDocumentPage] = useState(0);
  const [documentBusy, setDocumentBusy] = useState(false);
  const [preview, setPreview] = useState<{ document: MemoryDocument; chunks: MemoryChunk[]; total: number; page: number } | null>(null);

  const entryRequest = useRef(0);
  const documentRequest = useRef(0);
  const previewRequest = useRef(0);
  const listRead = useRef<AbortController | null>(null);
  function readList(url: string) {
    listRead.current?.abort();
    const ctrl = new AbortController();
    listRead.current = ctrl;
    return fetch(url, { signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(15000)]) });
  }
  useEffect(() => () => { listRead.current?.abort(); entryRequest.current++; documentRequest.current++; previewRequest.current++; }, []);

  const loadEntries = async (requestedPage = page) => {
    const request = ++entryRequest.current; setEntries([]);
    setLoading(true); setError('');
    try {
      const response = await readList(`/api/projects/${projectId}/memory-space/entries?limit=${PAGE_SIZE}&offset=${requestedPage * PAGE_SIZE}`);
      const data = await response.json();
      if (request !== entryRequest.current) return;
      if (!response.ok) throw new Error(data.detail || '记忆空间资料读取失败');
      setEntries(Array.isArray(data.entries) ? data.entries : []);
      setTotal(Number(data.total) || 0);
    } catch (err: any) { if (request === entryRequest.current) setError(err.message || '记忆空间资料读取失败'); }
    finally { if (request === entryRequest.current) setLoading(false); }
  };

  const loadDocuments = async (requestedPage = documentPage) => {
    const request = ++documentRequest.current; previewRequest.current++; setPreview(null); setDocuments([]);
    setLoading(true); setError('');
    try {
      const response = await readList(`/api/projects/${projectId}/memory-space/documents?limit=${PAGE_SIZE}&offset=${requestedPage * PAGE_SIZE}${knowledgeView ? `&include_entries=true${materialType ? `&material_type=${materialType}` : ''}` : ''}${category ? `&category=${category}` : ''}${documentQuery ? `&q=${encodeURIComponent(documentQuery)}` : ''}${documentStatus ? `&status=${documentStatus}` : ''}${documentSource ? `&source=${documentSource}` : ''}`);
      const data = await response.json();
      if (request !== documentRequest.current) return;
      if (!response.ok) throw new Error(data.detail || '文件资料读取失败');
      setDocuments(Array.isArray(data.documents) ? data.documents : []);
      setDocumentTotal(Number(data.total) || 0);
    } catch (err: any) { if (request === documentRequest.current) setError(err.message || '文件资料读取失败'); }
    finally { if (request === documentRequest.current) setLoading(false); }
  };

  useEffect(() => {
    if (tab !== 'documents') return;
    const generation = ++documentRequest.current;
    setDocumentPage(0);
    setPreview(null);
    setLoading(true);
    queueMicrotask(() => { if (generation === documentRequest.current) void loadDocuments(0); });
    return () => { documentRequest.current++; previewRequest.current++; };
  }, [projectId, category, documentQuery, documentStatus, documentSource, materialType, tab]);

  const uploadDocument = async (file?: File) => {
    if (!file || documentBusy) return;
    setDocumentBusy(true); setError('');
    try {
      const body = new FormData(); body.append('file', file);
      const response = await fetch(`/api/projects/${projectId}/memory-space/documents/upload`, { method: 'POST', body });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '文件上传失败');
      setTab('documents'); setDocumentPage(0); await loadDocuments(0);
    } catch (err: any) { setError(err.message || '文件上传失败'); }
    finally { setDocumentBusy(false); }
  };

  const showDocumentPreview = async (document: MemoryDocument, requestedPage = 0) => {
    const request = ++previewRequest.current; setPreview(null);
    if (document.entry_id) { setPreview({ document, chunks: [{ id: document.id, chunk_index: 0, content: document.content || '' }], total: 1, page: 0 }); return; }
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space/documents/${document.id}/chunks?limit=5&offset=${requestedPage * 5}`);
      const data = await response.json();
      if (request !== previewRequest.current) return;
      if (!response.ok) throw new Error(data.detail || '文件内容读取失败');
      setPreview({ document, chunks: Array.isArray(data.chunks) ? data.chunks : [], total: Number(data.total) || 0, page: requestedPage });
    } catch (err: any) { if (request === previewRequest.current) setError(err.message || '文件内容读取失败'); }
  };



  const deleteDocument = async (document: MemoryDocument) => {
    if (documentBusy || !window.confirm(`确定删除“${document.name}”吗？`)) return;
    setDocumentBusy(true); setError('');
    try {
      const response = await fetch(document.entry_id ? `/api/projects/${projectId}/memory-space/entries/${document.entry_id}` : `/api/projects/${projectId}/memory-space/documents/${document.id}`, { method: 'DELETE' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '文件删除失败');
      if (preview?.document.id === document.id) setPreview(null);
      const next = documents.length === 1 && documentPage > 0 ? documentPage - 1 : documentPage;
      setDocumentPage(next); await loadDocuments(next);
    } catch (err: any) { setError(err.message || '文件删除失败'); }
    finally { setDocumentBusy(false); }
  };

  useEffect(() => { setCurrentVisibility(visibility); }, [projectId, visibility]);
  useEffect(() => {
    if (tab !== 'entries') return;
    setPage(0);
    const generation = ++entryRequest.current;
    setLoading(true);
    queueMicrotask(() => { if (generation === entryRequest.current) void loadEntries(0); });
    return () => { entryRequest.current++; };
  }, [projectId, tab]);

  const openCreate = () => { if (!knowledgeView) setTab('entries'); setEditing(null); setTitle(''); setContent(''); setShowForm(true); };
  const openEdit = (entry: MemoryEntry) => { setEditing(entry); setTitle(entry.title); setContent(entry.content); setShowForm(true); };
  const saveEntry = async () => {
    if (!title.trim() || !content.trim() || busy) return;
    setBusy(true); setError('');
    try {
      const url = editing ? `/api/projects/${projectId}/memory-space/entries/${editing.id}` : `/api/projects/${projectId}/memory-space/entries`;
      const response = await fetch(url, { method: editing ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: title.trim(), content: content.trim() }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '资料保存失败');
      setShowForm(false); setEditing(null); setTitle(''); setContent('');
      if (knowledgeView) await loadDocuments(0); else await loadEntries(editing ? page : 0);
      if (!editing) setPage(0);
    } catch (err: any) { setError(err.message || '资料保存失败'); }
    finally { setBusy(false); }
  };
  const deleteEntry = async (entry: MemoryEntry) => {
    if (busy || !window.confirm(`确定删除“${entry.title}”吗？`)) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space/entries/${entry.id}`, { method: 'DELETE' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '资料删除失败');
      const nextPage = entries.length === 1 && page > 0 ? page - 1 : page;
      setPage(nextPage); await loadEntries(nextPage);
    } catch (err: any) { setError(err.message || '资料删除失败'); }
    finally { setBusy(false); }
  };
  const changeVisibility = async (next: 'private' | 'public') => {
    if (busy || next === currentVisibility) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ visibility: next }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '公开范围修改失败');
      const savedVisibility = data.visibility || next;
      setCurrentVisibility(savedVisibility);
      await onVisibilityChange?.(savedVisibility);
    } catch (err: any) { setError(err.message || '公开范围修改失败'); }
    finally { setBusy(false); }
  };

  const SettingsPanel = knowledgeView ? 'dialog' : 'details';
  const PreviewPanel = knowledgeView ? 'dialog' : 'section';
  const DocumentActions = knowledgeView ? 'details' : 'div';
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  return <section aria-label={knowledgeView ? '项目知识资料' : '项目记忆空间'} className={knowledgeView ? 'approved-project-browser' : undefined} style={{ display: 'grid', gap: 16, maxWidth: knowledgeView ? undefined : 1040 }}>
    {knowledgeView && <strong className="project-materials-heading">{uiText('项目资料', 'Project resources')}</strong>}
    {knowledgeView && <div className="project-library-actions"><button type="button" className="btn" onClick={() => setSettingsOpen(true)}>{uiText('空间设置', 'Space settings')}</button>{canManage && <><button type="button" className="btn" onClick={openCreate}><Plus size={15} />添加文本</button><label className="btn btn-primary">{uiText('上传文件', 'Upload file')}<input aria-label={uiText('上传文件', 'Upload file')} type="file" hidden disabled={documentBusy} accept=".pdf,.docx,.txt,.md,.py,.js,.json" onChange={event => { void uploadDocument(event.target.files?.[0]); event.currentTarget.value = ''; }} /></label></>}</div>}
    {(!knowledgeView || settingsOpen) && <SettingsPanel className={knowledgeView ? 'project-space-settings' : undefined} ref={(node: HTMLElement | null) => { if (knowledgeView && node && 'showModal' in node && !(node as HTMLDialogElement).open) (node as HTMLDialogElement).showModal(); }} onCancel={() => setSettingsOpen(false)} open={knowledgeView ? undefined : true}>{knowledgeView ? <div className="section-header"><h2>{uiText('空间设置', 'Space settings')}</h2><button type="button" className="btn" onClick={() => setSettingsOpen(false)}>关闭设置</button></div> : <summary>空间管理与知识挂载</summary>}<header style={{ ...card, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', background: 'linear-gradient(120deg, var(--bg-card), color-mix(in srgb, var(--blue) 9%, var(--bg-card)))' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <span style={{ width: 44, height: 44, display: 'grid', placeItems: 'center', borderRadius: 12, color: 'var(--blue)', background: 'color-mix(in srgb, var(--blue) 14%, transparent)' }}><BookOpen size={22} /></span>
        <div><h2 style={{ fontSize: 18, margin: 0 }}>{uiText('项目知识空间', 'Project knowledge space')}</h2><p style={{ color: 'var(--text-secondary)', fontSize: 12, margin: '4px 0 0' }}>项目资料集中存放；已挂载的 Agent 会按当前权限检索相关条目。</p></div>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <span className="chip" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>{currentVisibility === 'public' ? <><Globe2 size={13} />公开可读</> : <><LockKeyhole size={13} />仅授权可读</>}</span>
        {canManage && <select aria-label="记忆空间公开范围" className="input" value={currentVisibility} disabled={busy} onChange={(event) => void changeVisibility(event.target.value as 'private' | 'public')}><option value="private">仅授权可读</option><option value="public">{uiText('登录用户可查看', 'Visible to signed-in users')}</option></select>}
        {canManage && !knowledgeView && <button type="button" className="btn btn-primary" onClick={openCreate}><Plus size={15} />添加资料</button>}
      </div>
    </header>
    <KnowledgeSourceMounts target="project" targetId={projectId} canManage={canMountKnowledge} /></SettingsPanel>}

    {!knowledgeView && <nav aria-label="记忆空间资料类型" style={{ display: 'flex', gap: 8, borderBottom: '1px solid var(--border)', paddingBottom: 10 }}>
      <button type="button" className={`btn ${tab === 'entries' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => { if (tab !== 'entries') setTab('entries'); }}><BookOpen size={14} />文本资料</button>
      <button type="button" className={`btn ${tab === 'documents' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => { if (tab !== 'documents') setTab('documents'); }}><FileText size={14} />文件资料</button>
    </nav>}
    {error && <div role="alert" style={{ ...card, color: 'var(--color-danger, #e56b6f)', padding: 12 }}>{error}</div>}
    {showForm && <section aria-label={editing ? '编辑资料' : '新增资料'} style={{ ...card, display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><strong>{editing ? '编辑资料条目' : '新增资料条目'}</strong><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>最多 50,000 字</span></div>
      <input aria-label="资料标题" style={field} maxLength={160} placeholder="例如：发布流程 / 预算规则" value={title} onChange={(event) => setTitle(event.target.value)} />
      <textarea aria-label="资料内容" style={{ ...field, resize: 'vertical', minHeight: 150, lineHeight: 1.6 }} maxLength={50000} placeholder="添加可供项目成员和已授权 Agent 查阅的资料" value={content} onChange={(event) => setContent(event.target.value)} />
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}><button type="button" className="btn btn-ghost" onClick={() => setShowForm(false)}>{uiText('取消', 'Cancel')}</button><button type="button" className="btn btn-primary" disabled={busy || !title.trim() || !content.trim()} onClick={() => void saveEntry()}>{busy ? uiText('保存中…', 'Saving…') : '保存资料'}</button></div>
    </section>}

    {tab === 'entries' && <>
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}><div><h3 style={{ margin: 0, fontSize: 15 }}>{uiText('资料条目', 'Resources')}</h3><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>{uiText('共', 'Total')} {total} {uiText('条 · 每页', ' records · Per page')} {PAGE_SIZE} {uiText('条', 'records')}</span></div></div>
    {loading ? <div role="status" style={{ ...card, padding: 32, textAlign: 'center', color: 'var(--text-secondary)' }}><span className="af-busy-label">记忆空间加载中…</span></div>
      : entries.length === 0 ? <div style={{ ...card, padding: 36, textAlign: 'center' }}><BookOpen size={28} color="var(--text-dim)" /><p style={{ margin: '10px 0 4px', fontWeight: 600 }}>这里还没有资料</p><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>{canManage ? '添加项目规则、背景资料或常用说明。' : '空间拥有者尚未添加可查看的资料。'}</span></div>
      : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 360px), 1fr))', gap: 12 }}>
        {entries.map((entry) => <article key={entry.id} style={{ ...card, display: 'flex', flexDirection: 'column', minHeight: 150 }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}><div style={{ minWidth: 0 }}><h4 style={{ margin: 0, fontSize: 14, overflowWrap: 'anywhere' }}>{entry.title}</h4><span style={{ color: 'var(--text-dim)', fontSize: 10 }}>{entry.updated_at ? `更新于 ${new Date(entry.updated_at).toLocaleDateString()}` : uiText('项目资料', 'Project resources')}</span></div>
            {canManage && <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}><button type="button" className="btn btn-ghost btn-sm" aria-label={`编辑 ${entry.title}`} onClick={() => openEdit(entry)}><Pencil size={13} /></button><button type="button" className="btn btn-ghost btn-sm" aria-label={`删除 ${entry.title}`} disabled={busy} onClick={() => void deleteEntry(entry)}><Trash2 size={13} /></button></div>}
          </div><p style={{ color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.65, margin: '12px 0 0', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 170, overflow: 'auto' }}>{entry.content}</p>
        </article>)}
      </div>}
    <footer style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, color: 'var(--text-secondary)', fontSize: 12 }}>
      <button type="button" aria-label={uiText('上一页', 'Previous')} className="btn btn-ghost btn-sm" disabled={page === 0 || loading} onClick={() => { const next = page - 1; setPage(next); void loadEntries(next); }}><ChevronLeft size={15} />{uiText('上一页', 'Previous')}</button>
      <span>{uiText('第', 'Page')} {page + 1} / {pages} {uiText('页', 'pages')}</span>
      <button type="button" aria-label={uiText('下一页', 'Next')} className="btn btn-ghost btn-sm" disabled={page + 1 >= pages || loading} onClick={() => { const next = page + 1; setPage(next); void loadEntries(next); }}>{uiText('下一页', 'Next')}<ChevronRight size={15} /></button>
    </footer>
    </>}
    {tab === 'documents' && <>
      <div className="approved-document-filters" style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', fontSize: 14 }}>
        <input aria-label="搜索项目文件" placeholder="搜索文件名或资料名称" value={documentSearch} maxLength={200} onChange={event => setDocumentSearch(event.target.value)} style={{ ...field, width: 260 }} />
        {knowledgeView && <label>{uiText('类型', 'Type')} <select aria-label="资料类型" value={materialType} onChange={event => setMaterialType(event.target.value)} style={{ ...field, width: 130 }}><option value="">全部资料</option><option value="text">文本条目</option><option value="file">文件文档</option></select></label>}
        <label>{uiText('来源', 'Source')} <select aria-label="项目文件来源" value={documentSource} onChange={event => setDocumentSource(event.target.value)} style={{ ...field, width: 140 }}><option value="">全部来源</option><option value="project">项目资料</option><option value="run">任务运行</option><option value="file">项目文件</option><option value="upload">上传资料</option></select></label>
        <label>{uiText('状态', 'Status')} <select aria-label="项目文件状态" value={documentStatus} onChange={event => setDocumentStatus(event.target.value)} style={{ ...field, width: 140 }}><option value="">{uiText('全部状态', 'All statuses')}</option><option value="indexed">已索引</option><option value="pending">待索引</option><option value="indexing">索引中</option><option value="failed">索引失败</option>{knowledgeView && <option value="available">可读取（文本）</option>}</select></label>
      </div>
      <nav aria-label="项目资料类别" className="tabs">{[['', '全部资料'], ['summary', '项目总结'], ['code', '代码与接口'], ['external', '外部资料']].map(([value, label]) => <button type="button" key={value} className={category === value ? 'tab-btn active' : 'tab-btn'} aria-pressed={category === value} onClick={() => setCategory(value)}>{label}</button>)}</nav>
      <div className="approved-document-upload" hidden={knowledgeView && !canManage} style={knowledgeView ? { display: canManage ? 'flex' : 'none', justifyContent: 'flex-end' } : { ...card, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div hidden={knowledgeView}><strong>{uiText('项目文件', 'Project files')}</strong><div style={{ color: 'var(--text-dim)', fontSize: 12, marginTop: 4 }}>PDF、DOCX、TXT、MD、PY、JS、JSON · 单个文件最大 10 MB</div></div>
        {canManage && !knowledgeView && <label className="btn btn-primary" style={{ cursor: documentBusy ? 'wait' : 'pointer' }}><Upload size={14} />{documentBusy ? uiText('处理中…', 'Processing…') : uiText('上传文件', 'Upload file')}<input aria-label={uiText('上传文件', 'Upload file')} type="file" accept=".pdf,.docx,.txt,.md,.py,.js,.json" disabled={documentBusy} hidden onChange={(event) => { void uploadDocument(event.target.files?.[0]); event.currentTarget.value = ''; }} /></label>}
      </div>
      <div className={`approved-document-body ${preview ? 'approved-documents-with-preview' : ''}`}>
      {loading ? <div role="status" style={{ ...card, padding: 32, textAlign: 'center', color: 'var(--text-secondary)' }}><span className="af-busy-label">资料加载中…</span></div>
        : documents.length === 0 ? <div style={{ ...card, padding: 36, textAlign: 'center' }}><FileText size={28} color="var(--text-dim)" /><p style={{ margin: '10px 0 4px', fontWeight: 600 }}>当前类别暂无资料</p><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>{canManage ? '可添加文本或上传文件；已挂载该空间的 Agent 可按权限检索。' : '空间拥有者尚未添加可查看的文件。'}</span></div>
        : <div className="approved-project-documents"><table className="approved-memory-table"><thead><tr><th>{uiText('文档', 'Documents')}</th><th>{uiText('资料类别 / 来源', 'Resource category / source')}</th><th>{uiText('索引状态', 'Index status')}</th><th>{uiText('操作', 'Actions')}</th></tr></thead><tbody>
{documents.map(document => <tr key={document.id} aria-selected={preview?.document.id === document.id}><td><button type="button" className="approved-memory-cue" onClick={() => void showDocumentPreview(document)}><FileText size={16} /> {document.name}</button><small>{document.filename !== document.name ? `${document.filename} · ` : ""}{(document.size_bytes / 1024).toFixed(1)} KB</small></td><td>{document.category === 'summary' ? '项目总结' : document.category === 'code' ? '代码与接口' : '外部资料'}<small>{document.source_kind === 'run' ? uiText('运行', 'Run') : document.source_kind === 'project' ? uiText('项目', 'Project') : document.source_kind === 'file' ? uiText('项目文件', 'Project files') : '用户上传'} {document.source_id ?? ''}</small></td><td><span className="pill pill-success">{document.status === 'indexed' ? uiText('已索引', 'Indexed') : document.status === 'available' ? '可读取' : document.status}</span><small>{document.entry_id ? '文本条目' : `${document.chunk_count} 个索引片段`}</small></td><td><button type="button" className="btn btn-ghost btn-sm" onClick={() => void showDocumentPreview(document)}>查看内容</button>{canManage && <DocumentActions className="project-document-actions">{knowledgeView && <summary aria-label={'更多操作 ' + document.name}>{uiText('更多', 'More')}</summary>}{document.entry_id && <button type="button" className="btn btn-ghost btn-sm" onClick={() => openEdit({ id: document.entry_id!, title: document.name, content: document.content || '' })}>编辑文本</button>}<button type="button" aria-label={'删除文件 ' + document.name} className="btn btn-ghost btn-sm" disabled={documentBusy} onClick={() => void deleteDocument(document)}>{uiText('删除', 'Delete')}</button></DocumentActions>}</td></tr>)}
</tbody></table></div>
}
      {preview && <PreviewPanel ref={(node: HTMLElement | null) => { if (knowledgeView && node && 'showModal' in node && !(node as HTMLDialogElement).open) (node as HTMLDialogElement).showModal(); }} onCancel={() => { previewRequest.current++; setPreview(null); }} className={knowledgeView ? 'project-document-reader' : undefined} aria-label="文件内容预览" style={{ ...card, display: 'grid', gap: 10 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><strong>{preview.document.name} · 内容预览</strong><button type="button" className="btn btn-ghost btn-sm" onClick={() => { previewRequest.current++; setPreview(null); }}>{uiText('关闭', 'Close')}</button></div>{preview.chunks.map((chunk) => <pre key={chunk.id} style={{ margin: 0, padding: 12, background: 'var(--bg-input)', borderRadius: 8, color: 'var(--text-secondary)', font: 'inherit', fontSize: 12, lineHeight: 1.6, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{chunk.content}</pre>)}<footer style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 12, fontSize: 12 }}><button type="button" className="btn btn-ghost btn-sm" disabled={preview.page === 0} onClick={() => void showDocumentPreview(preview.document, preview.page - 1)}>{uiText('上一页', 'Previous')}</button><span>{uiText('第', 'Page')} {preview.page + 1} / {Math.max(1, Math.ceil(preview.total / 5))} {uiText('页', 'pages')}</span><button type="button" className="btn btn-ghost btn-sm" disabled={(preview.page + 1) * 5 >= preview.total} onClick={() => void showDocumentPreview(preview.document, preview.page + 1)}>{uiText('下一页', 'Next')}</button></footer></PreviewPanel>}
      </div>
      <footer style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 12, color: 'var(--text-secondary)', fontSize: 12 }}><button type="button" aria-label="文件上一页" className="btn btn-ghost btn-sm" disabled={documentPage === 0 || loading} onClick={() => { const next = documentPage - 1; setDocumentPage(next); void loadDocuments(next); }}><ChevronLeft size={15} />{uiText('上一页', 'Previous')}</button><span>{uiText('第', 'Page')} {documentPage + 1} / {Math.max(1, Math.ceil(documentTotal / PAGE_SIZE))} 页 · 共 {documentTotal} {knowledgeView ? '份资料' : '个文件'}</span><button type="button" aria-label="文件下一页" className="btn btn-ghost btn-sm" disabled={(documentPage + 1) * PAGE_SIZE >= documentTotal || loading} onClick={() => { const next = documentPage + 1; setDocumentPage(next); void loadDocuments(next); }}>{uiText('下一页', 'Next')}<ChevronRight size={15} /></button></footer>
    </>}
  </section>;
}


