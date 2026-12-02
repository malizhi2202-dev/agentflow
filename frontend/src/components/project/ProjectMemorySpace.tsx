import { useEffect, useState } from 'react';
import { BookOpen, ChevronLeft, ChevronRight, LockKeyhole, Pencil, Plus, Globe2, Trash2, FileText, Upload, Eye } from 'lucide-react';
import KnowledgeSourceMounts from '../knowledge/KnowledgeSourceMounts';

interface MemoryEntry { id: number; title: string; content: string; updated_at?: string; }
interface MemoryDocument { id: number; name: string; filename: string; extension: string; size_bytes: number; status: string; chunk_count: number; description?: string; }
interface MemoryChunk { id: number; chunk_index: number; content: string; }
interface Props {
  projectId: number;
  canManage: boolean;
  canMountKnowledge?: boolean;
  visibility?: 'private' | 'public';
  onVisibilityChange?: (visibility: 'private' | 'public') => void | Promise<void>;
}

const PAGE_SIZE = 20;
const card: React.CSSProperties = { border: '1px solid var(--border)', borderRadius: 10, padding: 16, background: 'var(--bg-card)', minWidth: 0 };
const field: React.CSSProperties = { width: '100%', boxSizing: 'border-box', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 12px', color: 'var(--color-text)', background: 'var(--bg-input)', font: 'inherit' };

export default function ProjectMemorySpace({ projectId, canManage, canMountKnowledge = canManage, visibility = 'private', onVisibilityChange }: Props) {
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
  const [tab, setTab] = useState<'entries' | 'documents'>('entries');
  const [documents, setDocuments] = useState<MemoryDocument[]>([]);
  const [documentTotal, setDocumentTotal] = useState(0);
  const [documentPage, setDocumentPage] = useState(0);
  const [documentBusy, setDocumentBusy] = useState(false);
  const [preview, setPreview] = useState<{ document: MemoryDocument; chunks: MemoryChunk[]; total: number; page: number } | null>(null);

  const loadEntries = async (requestedPage = page) => {
    setLoading(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space/entries?limit=${PAGE_SIZE}&offset=${requestedPage * PAGE_SIZE}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '记忆空间资料读取失败');
      setEntries(Array.isArray(data.entries) ? data.entries : []);
      setTotal(Number(data.total) || 0);
    } catch (err: any) { setError(err.message || '记忆空间资料读取失败'); }
    finally { setLoading(false); }
  };

  const loadDocuments = async (requestedPage = documentPage) => {
    setLoading(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space/documents?limit=${PAGE_SIZE}&offset=${requestedPage * PAGE_SIZE}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '文件资料读取失败');
      setDocuments(Array.isArray(data.documents) ? data.documents : []);
      setDocumentTotal(Number(data.total) || 0);
    } catch (err: any) { setError(err.message || '文件资料读取失败'); }
    finally { setLoading(false); }
  };

  const uploadDocument = async (file?: File) => {
    if (!file || documentBusy) return;
    setDocumentBusy(true); setError('');
    try {
      const body = new FormData(); body.append('file', file);
      const response = await fetch(`/api/projects/${projectId}/memory-space/documents/upload`, { method: 'POST', body });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '文件上传失败');
      setDocumentPage(0); await loadDocuments(0);
    } catch (err: any) { setError(err.message || '文件上传失败'); }
    finally { setDocumentBusy(false); }
  };

  const showDocumentPreview = async (document: MemoryDocument, requestedPage = 0) => {
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space/documents/${document.id}/chunks?limit=5&offset=${requestedPage * 5}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '文件内容读取失败');
      setPreview({ document, chunks: Array.isArray(data.chunks) ? data.chunks : [], total: Number(data.total) || 0, page: requestedPage });
    } catch (err: any) { setError(err.message || '文件内容读取失败'); }
  };

  const deleteDocument = async (document: MemoryDocument) => {
    if (documentBusy || !window.confirm(`确定删除“${document.name}”吗？`)) return;
    setDocumentBusy(true); setError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/memory-space/documents/${document.id}`, { method: 'DELETE' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '文件删除失败');
      if (preview?.document.id === document.id) setPreview(null);
      const next = documents.length === 1 && documentPage > 0 ? documentPage - 1 : documentPage;
      setDocumentPage(next); await loadDocuments(next);
    } catch (err: any) { setError(err.message || '文件删除失败'); }
    finally { setDocumentBusy(false); }
  };

  useEffect(() => {
    let cancelled = false;
    setPage(0); setCurrentVisibility(visibility); setEntries([]); setLoading(true); setError('');
    fetch(`/api/projects/${projectId}/memory-space/entries?limit=${PAGE_SIZE}&offset=0`)
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || '记忆空间资料读取失败');
        if (!cancelled) { setEntries(Array.isArray(data.entries) ? data.entries : []); setTotal(Number(data.total) || 0); }
      }).catch((err: any) => { if (!cancelled) setError(err.message || '记忆空间资料读取失败'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [projectId, visibility]);

  const openCreate = () => { setEditing(null); setTitle(''); setContent(''); setShowForm(true); };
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
      await loadEntries(editing ? page : 0);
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

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  return <section aria-label="项目记忆空间" style={{ display: 'grid', gap: 16, maxWidth: 1040 }}>
    <header style={{ ...card, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', background: 'linear-gradient(120deg, var(--bg-card), color-mix(in srgb, var(--blue) 9%, var(--bg-card)))' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <span style={{ width: 44, height: 44, display: 'grid', placeItems: 'center', borderRadius: 12, color: 'var(--blue)', background: 'color-mix(in srgb, var(--blue) 14%, transparent)' }}><BookOpen size={22} /></span>
        <div><h2 style={{ fontSize: 18, margin: 0 }}>项目记忆空间</h2><p style={{ color: 'var(--text-secondary)', fontSize: 12, margin: '4px 0 0' }}>项目资料集中存放；已挂载的 Agent 会按当前权限检索相关条目。</p></div>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <span className="chip" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>{currentVisibility === 'public' ? <><Globe2 size={13} />公开可读</> : <><LockKeyhole size={13} />仅授权可读</>}</span>
        {canManage && <select aria-label="记忆空间公开范围" className="input" value={currentVisibility} disabled={busy} onChange={(event) => void changeVisibility(event.target.value as 'private' | 'public')}><option value="private">仅授权可读</option><option value="public">登录用户可查看</option></select>}
        {canManage && <button type="button" className="btn btn-primary" onClick={openCreate}><Plus size={15} />添加资料</button>}
      </div>
    </header>
    <KnowledgeSourceMounts target="project" targetId={projectId} canManage={canMountKnowledge} />

    <nav aria-label="记忆空间资料类型" style={{ display: 'flex', gap: 8, borderBottom: '1px solid var(--border)', paddingBottom: 10 }}>
      <button type="button" className={`btn ${tab === 'entries' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => { setTab('entries'); void loadEntries(0); setPage(0); }}><BookOpen size={14} />文本资料</button>
      <button type="button" className={`btn ${tab === 'documents' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => { setTab('documents'); void loadDocuments(0); setDocumentPage(0); }}><FileText size={14} />文件资料</button>
    </nav>
    {error && <div role="alert" style={{ ...card, color: 'var(--color-danger, #e56b6f)', padding: 12 }}>{error}</div>}
    {tab === 'entries' && <>
    {showForm && <section aria-label={editing ? '编辑资料' : '新增资料'} style={{ ...card, display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><strong>{editing ? '编辑资料条目' : '新增资料条目'}</strong><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>最多 50,000 字</span></div>
      <input aria-label="资料标题" style={field} maxLength={160} placeholder="例如：发布流程 / 预算规则" value={title} onChange={(event) => setTitle(event.target.value)} />
      <textarea aria-label="资料内容" style={{ ...field, resize: 'vertical', minHeight: 150, lineHeight: 1.6 }} maxLength={50000} placeholder="添加可供项目成员和已授权 Agent 查阅的资料" value={content} onChange={(event) => setContent(event.target.value)} />
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}><button type="button" className="btn btn-ghost" onClick={() => setShowForm(false)}>取消</button><button type="button" className="btn btn-primary" disabled={busy || !title.trim() || !content.trim()} onClick={() => void saveEntry()}>{busy ? '保存中…' : '保存资料'}</button></div>
    </section>}

    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}><div><h3 style={{ margin: 0, fontSize: 15 }}>资料条目</h3><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>共 {total} 条 · 每页 {PAGE_SIZE} 条</span></div></div>
    {loading ? <div style={{ ...card, padding: 32, textAlign: 'center', color: 'var(--text-secondary)' }}>正在读取记忆空间…</div>
      : entries.length === 0 ? <div style={{ ...card, padding: 36, textAlign: 'center' }}><BookOpen size={28} color="var(--text-dim)" /><p style={{ margin: '10px 0 4px', fontWeight: 600 }}>这里还没有资料</p><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>{canManage ? '添加项目规则、背景资料或常用说明。' : '空间拥有者尚未添加可查看的资料。'}</span></div>
      : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 360px), 1fr))', gap: 12 }}>
        {entries.map((entry) => <article key={entry.id} style={{ ...card, display: 'flex', flexDirection: 'column', minHeight: 150 }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}><div style={{ minWidth: 0 }}><h4 style={{ margin: 0, fontSize: 14, overflowWrap: 'anywhere' }}>{entry.title}</h4><span style={{ color: 'var(--text-dim)', fontSize: 10 }}>{entry.updated_at ? `更新于 ${new Date(entry.updated_at).toLocaleDateString()}` : '项目资料'}</span></div>
            {canManage && <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}><button type="button" className="btn btn-ghost btn-sm" aria-label={`编辑 ${entry.title}`} onClick={() => openEdit(entry)}><Pencil size={13} /></button><button type="button" className="btn btn-ghost btn-sm" aria-label={`删除 ${entry.title}`} disabled={busy} onClick={() => void deleteEntry(entry)}><Trash2 size={13} /></button></div>}
          </div><p style={{ color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.65, margin: '12px 0 0', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 170, overflow: 'auto' }}>{entry.content}</p>
        </article>)}
      </div>}
    <footer style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, color: 'var(--text-secondary)', fontSize: 12 }}>
      <button type="button" aria-label="上一页" className="btn btn-ghost btn-sm" disabled={page === 0 || loading} onClick={() => { const next = page - 1; setPage(next); void loadEntries(next); }}><ChevronLeft size={15} />上一页</button>
      <span>第 {page + 1} / {pages} 页</span>
      <button type="button" aria-label="下一页" className="btn btn-ghost btn-sm" disabled={page + 1 >= pages || loading} onClick={() => { const next = page + 1; setPage(next); void loadEntries(next); }}>下一页<ChevronRight size={15} /></button>
    </footer>
    </>}
    {tab === 'documents' && <>
      <div style={{ ...card, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div><strong>项目文件</strong><div style={{ color: 'var(--text-dim)', fontSize: 12, marginTop: 4 }}>PDF、DOCX、TXT、MD、PY、JS、JSON · 单个文件最大 10 MB</div></div>
        {canManage && <label className="btn btn-primary" style={{ cursor: documentBusy ? 'wait' : 'pointer' }}><Upload size={14} />{documentBusy ? '处理中…' : '上传文件'}<input aria-label="上传文件" type="file" accept=".pdf,.docx,.txt,.md,.py,.js,.json" disabled={documentBusy} hidden onChange={(event) => { void uploadDocument(event.target.files?.[0]); event.currentTarget.value = ''; }} /></label>}
      </div>
      {loading ? <div style={{ ...card, padding: 32, textAlign: 'center', color: 'var(--text-secondary)' }}>正在读取文件资料…</div>
        : documents.length === 0 ? <div style={{ ...card, padding: 36, textAlign: 'center' }}><FileText size={28} color="var(--text-dim)" /><p style={{ margin: '10px 0 4px', fontWeight: 600 }}>还没有上传文件</p><span style={{ color: 'var(--text-dim)', fontSize: 12 }}>{canManage ? '上传项目资料后，已挂载该空间的 Agent 可以检索相关内容。' : '空间拥有者尚未添加可查看的文件。'}</span></div>
        : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 300px), 1fr))', gap: 12 }}>
          {documents.map((document) => <article key={document.id} style={{ ...card, display: 'grid', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10 }}><div style={{ minWidth: 0 }}><strong style={{ overflowWrap: 'anywhere' }}>{document.name}</strong><div style={{ color: 'var(--text-dim)', fontSize: 11, marginTop: 5, overflowWrap: 'anywhere' }}>{document.filename} · {(document.size_bytes / 1024).toFixed(1)} KB · {document.chunk_count} 个索引片段</div></div><span className="chip">{document.status === 'indexed' ? '已索引' : document.status}</span></div>
            {document.description && <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: 12 }}>{document.description}</p>}
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><button type="button" className="btn btn-ghost btn-sm" onClick={() => void showDocumentPreview(document)}><Eye size={13} />查看内容</button>{canManage && <button type="button" aria-label={`删除文件 ${document.name}`} className="btn btn-ghost btn-sm" disabled={documentBusy} onClick={() => void deleteDocument(document)}><Trash2 size={13} />删除</button>}</div>
          </article>)}
        </div>}
      {preview && <section aria-label="文件内容预览" style={{ ...card, display: 'grid', gap: 10 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><strong>{preview.document.name} · 内容预览</strong><button type="button" className="btn btn-ghost btn-sm" onClick={() => setPreview(null)}>关闭</button></div>{preview.chunks.map((chunk) => <pre key={chunk.id} style={{ margin: 0, padding: 12, background: 'var(--bg-input)', borderRadius: 8, color: 'var(--text-secondary)', font: 'inherit', fontSize: 12, lineHeight: 1.6, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{chunk.content}</pre>)}<footer style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 12, fontSize: 12 }}><button type="button" className="btn btn-ghost btn-sm" disabled={preview.page === 0} onClick={() => void showDocumentPreview(preview.document, preview.page - 1)}>上一页</button><span>第 {preview.page + 1} / {Math.max(1, Math.ceil(preview.total / 5))} 页</span><button type="button" className="btn btn-ghost btn-sm" disabled={(preview.page + 1) * 5 >= preview.total} onClick={() => void showDocumentPreview(preview.document, preview.page + 1)}>下一页</button></footer></section>}
      <footer style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 12, color: 'var(--text-secondary)', fontSize: 12 }}><button type="button" aria-label="文件上一页" className="btn btn-ghost btn-sm" disabled={documentPage === 0 || loading} onClick={() => { const next = documentPage - 1; setDocumentPage(next); void loadDocuments(next); }}><ChevronLeft size={15} />上一页</button><span>第 {documentPage + 1} / {Math.max(1, Math.ceil(documentTotal / PAGE_SIZE))} 页 · 共 {documentTotal} 个文件</span><button type="button" aria-label="文件下一页" className="btn btn-ghost btn-sm" disabled={(documentPage + 1) * PAGE_SIZE >= documentTotal || loading} onClick={() => { const next = documentPage + 1; setDocumentPage(next); void loadDocuments(next); }}>下一页<ChevronRight size={15} /></button></footer>
    </>}
  </section>;
}
