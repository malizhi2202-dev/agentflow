/**
 * 知识库（原型 6.9 `knowledge.html`，change ui-parity · P3-4）
 *
 * 四节 + 一屏权限矩阵，全部落在语义类上（panel / tbl / chip / toolbar / page-note / section-title），
 * 页名由壳层 `.crumb` 承担 —— 本页不写 h1/h2。
 *
 * 数据诚实性（本轮的关键）：
 *   §0 权限矩阵 = 产品口径（无权限端点）→ 标「口径」+ 说明按钮可用性以后端 403/404 为准
 *   §1 公共知识 = 只有四分类口径（无公共知识表/端点）→ 不摆示例文档
 *   §2 知识空间 = 用**真实项目列表**做 1:1 归属映射；成员 / 文档数 / 最近写入标未接入
 *   §3 外部源   = 真端点（/api/agents/<id>/knowledge-sources + upload + test + delete），
 *                 但「源 ↔ 空间关联」与源级授权没有端点 → 标未接入
 * 写操作失败一律把后端 `detail` 原样显示（stores/knowledge.ts 的 WriteResult 负责带回来）。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Plus, Tag } from 'lucide-react';
import ConfirmDialog from '../components/ConfirmDialog';
import PublicKnowledgeSection from '../components/knowledge/PublicKnowledgeSection';
import KnowledgeSpacesSection from '../components/knowledge/KnowledgeSpacesSection';
import ExternalSourcesSection from '../components/knowledge/ExternalSourcesSection';
import { useKnowledge, type KnowledgeSource } from '../stores/knowledge';
import { useAgents } from '../stores/agents';
import { useProjects } from '../stores/projects';

type Scope = 'public' | 'spaces' | 'external';

const SUPPORTED_EXT = ['.pdf', '.docx', '.txt', '.md', '.py', '.js', '.json'];

export default function KnowledgeBase() {
  const { agents, fetchAgents } = useAgents();
  const { projects, loading: projectsLoading, fetchProjects } = useProjects();
  const {
    sources, loading, fetchKnowledgeSources, createSource, updateSource, deleteSource, testSource, refreshSource,
    uploadFile, getSourceStatus, tags, fetchTags, createTag, addSourceTag, removeSourceTag,
  } = useKnowledge();

  const [selectedAgentId, setSelectedAgentId] = useState<number | null>(null);
  const [scope, setScope] = useState<Scope>('external');
  const [search, setSearch] = useState('');
  const [selectedTag, setSelectedTag] = useState<string | null>(null);

  // 外部源（§3）的临时态
  const [testingId, setTestingId] = useState<number | null>(null);
  const [refreshingId, setRefreshingId] = useState<number | null>(null);
  const [testResults, setTestResults] = useState<Record<number, { ok: boolean; detail: string }>>({});
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [actionError, setActionError] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);

  // 添加外部源表单
  const [showModal, setShowModal] = useState(false);
  const [formName, setFormName] = useState('');
  const [formType, setFormType] = useState('http_api');
  const [formUrl, setFormUrl] = useState('');
  const [formConfigJson, setFormConfigJson] = useState('');
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [deleteId, setDeleteId] = useState<number | null>(null);

  // 标签创建
  const [showTagModal, setShowTagModal] = useState(false);
  const [newTagName, setNewTagName] = useState('');
  const [tagError, setTagError] = useState('');

  useEffect(() => {
    fetchAgents();
    fetchProjects();
    fetchTags();

  }, []);

  useEffect(() => {
    if (selectedAgentId) fetchKnowledgeSources(selectedAgentId, selectedTag || undefined);

  }, [selectedAgentId, selectedTag]);

  // 处理中的本地文件：3s 轮询状态（真端点 /knowledge-sources/<id>/status）
  useEffect(() => {
    if (!selectedAgentId) return;
    const processing = sources.filter((s) => s.status && ['uploading', 'processing', 'indexing'].includes(s.status));
    if (processing.length === 0) return;
    const timer = setInterval(async () => {
      // 逐个探状态（真端点）+ 整表刷新：进度只看后端，不在前端推测
      for (const src of processing) {
        await getSourceStatus(selectedAgentId, src.id);
      }
      fetchKnowledgeSources(selectedAgentId);
    }, 3000);
    return () => clearInterval(timer);

  }, [selectedAgentId, sources]);

  const selectedAgent = agents.find((a) => a.id === selectedAgentId) || null;

  const changeSourceVisibility = async (sourceId: number, visibility: 'private' | 'public') => {
    if (!selectedAgentId) return;
    const result = await updateSource(selectedAgentId, sourceId, { visibility });
    if (!result.ok) setActionError(result.error || '修改公开范围失败');
    else setActionError('');
  };

  // ── 写操作：失败 detail 原样透传 ───────────────────────────────
  const handleAddSource = async () => {
    setFormError('');
    if (!selectedAgentId) { setFormError('请先选择 Agent'); return; }
    if (!formName.trim()) { setFormError('请输入外部源名称'); return; }
    if (!formUrl.trim()) { setFormError('请输入 URL'); return; }
    let configJson: Record<string, any> = {};
    if (formConfigJson.trim()) {
      try {
        configJson = JSON.parse(formConfigJson);
      } catch {
        setFormError('config_json 格式错误，请输入有效的 JSON');
        return;
      }
    }
    setSubmitting(true);
    try {
      const res = await createSource(selectedAgentId!, {
        name: formName.trim(),
        source_type: formType as KnowledgeSource['source_type'],
        url: formUrl.trim(),
        config_json: configJson,
        enabled: true,
      });
      if (res.ok) {
        setShowModal(false);
        setFormName(''); setFormType('http_api'); setFormUrl(''); setFormConfigJson('');
      } else {
        setFormError(res.error || '创建失败');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleFileUpload = useCallback(async (file: File, replaceSourceId?: number) => {
    if (!selectedAgentId) return;
    setUploadError('');
    setUploading(true);
    try {
      const res = await uploadFile(selectedAgentId, file, file.name, '', replaceSourceId);
      if (!res.ok) {
        // 后端 detail 原样显示（原型口径：400「不支持的文件类型: .exe」/「文件过大: …」）
        setUploadError(res.error || '上传失败');
      }
    } finally {
      setUploading(false);
    }
  }, [selectedAgentId, uploadFile]);

  const handleRefreshSource = async (sourceId: number) => {
    if (!selectedAgentId) return;
    setActionError('');
    setRefreshingId(sourceId);
    try {
      const res = await refreshSource(selectedAgentId, sourceId);
      if (!res.ok) setActionError(res.error || '刷新索引失败');
    } finally {
      setRefreshingId(null);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files[0];
    if (!file) return;
    const ext = '.' + (file.name.split('.').pop() || '').toLowerCase();
    if (!SUPPORTED_EXT.includes(ext)) {
      setUploadError(`不支持的文件类型: ${ext}`);
      return;
    }
    handleFileUpload(file);
  };

  const handleTest = async (sourceId: number) => {
    if (!selectedAgentId) return;
    setTestingId(sourceId);
    try {
      const res = await testSource(selectedAgentId, sourceId);
      if (res.ok && res.data) {
        setTestResults((prev) => ({ ...prev, [sourceId]: res.data as { ok: boolean; detail: string } }));
      } else {
        setTestResults((prev) => ({ ...prev, [sourceId]: { ok: false, detail: res.error || '测试失败' } }));
      }
    } finally {
      setTestingId(null);
    }
  };

  const handleDelete = async () => {
    if (!selectedAgentId || deleteId === null) return;
    const res = await deleteSource(selectedAgentId, deleteId);
    if (!res.ok) setActionError(res.error || '删除失败');
    setDeleteId(null);
  };

  const handleCreateTag = async () => {
    setTagError('');
    if (!newTagName.trim()) { setTagError('请输入标签名称'); return; }
    const res = await createTag(newTagName.trim());
    if (res.ok) {
      setShowTagModal(false);
      setNewTagName('');
    } else {
      setTagError(res.error || '创建标签失败');
    }
  };

  const showPublic = scope === 'public';
  const showSpaces = scope === 'spaces';
  const showExternal = scope === 'external';

  return (
    <div className="app-body">
      {/* ── 页级工具栏（页名在壳层 .crumb） ── */}
      <div className="panel">
        <div className="toolbar">
          <span className="section-title" style={{ margin: 0 }}>知识库</span>
          <span className="chip mono">{scope === 'external' ? `${sources.length} 个外部源` : scope === 'spaces' ? `${projects.length} 个项目` : '公共知识分类'}</span>
          <span className="grow" />
          {showExternal && <>
            <button className="btn btn-primary btn-sm" disabled={!selectedAgentId} onClick={() => { setShowModal(true); setFormError(''); }}><Plus size={13} /> 添加外部源</button>
            <button className="btn btn-ghost btn-sm" onClick={() => { setShowTagModal(true); setTagError(''); }}><Tag size={13} /> 新建标签</button>
          </>}
        </div>

        <div className="toolbar" style={{ marginTop: 6 }}>
          <div className="type-filter" role="tablist" aria-label="知识类别">
            {([
              ['external', '外部知识源'], ['spaces', '项目空间'], ['public', '公共分类'],
            ] as [Scope, string][]).map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={scope === key} className={`btn btn-sm ${scope === key ? 'btn-primary' : 'btn-ghost'}`} onClick={() => { setScope(key); setSearch(''); }}>
                {label}
              </button>
            ))}
          </div>
          <label className="list-search"><input value={search} onChange={(e) => setSearch(e.target.value)} aria-label="搜索知识" placeholder={scope === 'spaces' ? '搜索项目' : '搜索名称'} /></label>
          <span className="grow" />
          {showExternal && <>
            <label style={{ fontSize: 11.5, color: 'var(--text-muted)' }} htmlFor="kb-agent">Agent</label>
            <select id="kb-agent" value={selectedAgentId ?? ''} onChange={(e) => {
              const id = e.target.value ? Number(e.target.value) : null;
              setSelectedAgentId(id); setTestResults({}); setActionError('');
            }} style={{ padding: '5px 8px', background: 'var(--bg-input)', color: 'var(--text-color)', border: '1px solid var(--border)', borderRadius: 4, fontSize: 12, minWidth: 180 }}>
              <option value="">选择 Agent</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          </>}
        </div>

      </div>

      {actionError && (
        <div role="alert" className="panel" style={{ borderColor: 'var(--red)', color: 'var(--red)' }}>
          {actionError}
        </div>
      )}

      {showPublic && <PublicKnowledgeSection />}
      {showSpaces && (
        <KnowledgeSpacesSection projects={projects} loading={projectsLoading} search={search} />
      )}
      {showExternal && (
        <ExternalSourcesSection
          agentId={selectedAgentId}
          agentName={selectedAgent?.name || null}
          sources={sources}
          loading={loading}
          search={search}
          tags={tags}
          selectedTag={selectedTag}
          onSelectTag={setSelectedTag}
          testingId={testingId}
          testResults={testResults}
          onTest={handleTest}
          onRefresh={handleRefreshSource}
          onReplace={(sourceId, file) => handleFileUpload(file, sourceId)}
          refreshingId={refreshingId}
          onDelete={(id) => setDeleteId(id)}
          onVisibilityChange={changeSourceVisibility}
          uploading={uploading}
          dragOver={dragOver}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={(e) => { e.preventDefault(); setDragOver(false); }}
          onDrop={handleDrop}
          onPickFile={() => fileInputRef.current?.click()}
          onAddSource={() => { setShowModal(true); setFormError(''); }}
          onRemoveTag={(sourceId, tagId) => { removeSourceTag(sourceId, tagId).then(() => { if (selectedAgentId) fetchKnowledgeSources(selectedAgentId, selectedTag || undefined); }); }}
          onAddTag={(sourceId, tagId) => { addSourceTag(sourceId, tagId).then(() => { if (selectedAgentId) fetchKnowledgeSources(selectedAgentId, selectedTag || undefined); }); }}
          uploadError={uploadError}
        />
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept={SUPPORTED_EXT.join(',')}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) handleFileUpload(file);
          if (fileInputRef.current) fileInputRef.current.value = '';
        }}
        style={{ display: 'none' }}
      />

      {/* ── 添加外部源（真端点 POST /knowledge-sources） ── */}
      {showModal && (
        <div
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(0,0,0,0.5)' }}
          onClick={() => setShowModal(false)}
          role="dialog" aria-modal="true" aria-label="添加外部源"
        >
          <div
            className="panel"
            style={{ maxWidth: 520, width: '90%', padding: '20px 22px' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="toolbar" style={{ marginBottom: 8 }}>
              <span className="section-title" style={{ margin: 0 }}>添加外部源</span>
              <span className="grow" />
              <span className="chip">凭据只写不读</span>
            </div>
            <div style={{ display: 'grid', gap: 10 }}>
              <label style={{ fontSize: 12 }}>
                名称 <span style={{ color: 'var(--red)' }}>*</span>
                <input
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="例如：Confluence · 架构决策记录"
                  aria-label="外部源名称"
                  style={{ width: '100%', marginTop: 4, padding: '6px 10px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 4, color: 'var(--text-color)', fontSize: 12, boxSizing: 'border-box' }}
                />
              </label>
              <label style={{ fontSize: 12 }}>
                类型
                <select
                  value={formType}
                  onChange={(e) => setFormType(e.target.value)}
                  aria-label="外部源类型"
                  style={{ width: '100%', marginTop: 4, padding: '6px 10px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 4, color: 'var(--text-color)', fontSize: 12 }}
                >
                  <option value="http_api">HTTP API</option>
                  <option value="rag_api">RAG API</option>
                  <option value="mysql">MySQL</option>
                  <option value="postgres">PostgreSQL</option>
                  <option value="redis">Redis</option>
                  <option value="url_crawl">URL 抓取</option>
                  <option value="local_file">本地文件</option>
                </select>
              </label>
              <label style={{ fontSize: 12 }}>
                URL <span style={{ color: 'var(--red)' }}>*</span>
                <input
                  value={formUrl}
                  onChange={(e) => setFormUrl(e.target.value)}
                  placeholder="https://…"
                  aria-label="外部源 URL"
                  style={{ width: '100%', marginTop: 4, padding: '6px 10px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 4, color: 'var(--text-color)', fontSize: 12, boxSizing: 'border-box' }}
                />
              </label>
              <label style={{ fontSize: 12 }}>
                config_json（选填 · 凭据只写不读，页面不回显）
                <textarea
                  value={formConfigJson}
                  onChange={(e) => setFormConfigJson(e.target.value)}
                  placeholder='{"api_key": "…"}'
                  rows={3}
                  aria-label="外部源连接配置"
                  style={{ width: '100%', marginTop: 4, padding: '6px 10px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 4, color: 'var(--text-color)', fontSize: 12, fontFamily: 'var(--font-mono)', boxSizing: 'border-box' }}
                />
              </label>
              {formError && <div role="alert" style={{ color: 'var(--red)', fontSize: 12 }}>{formError}</div>}
            </div>
            <div className="toolbar" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
              <button className="btn" onClick={() => setShowModal(false)}>取消</button>
              <button className="btn btn-primary" onClick={handleAddSource} disabled={submitting}>
                {submitting ? '提交中…' : '确认添加'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── 新建标签（真端点 POST /knowledge/tags） ── */}
      {showTagModal && (
        <div
          style={{ position: 'fixed', inset: 0, zIndex: 1100, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(0,0,0,0.5)' }}
          onClick={() => setShowTagModal(false)}
          role="dialog" aria-modal="true" aria-label="新建标签"
        >
          <div className="panel" style={{ maxWidth: 380, width: '90%' }} onClick={(e) => e.stopPropagation()}>
            <div className="toolbar" style={{ marginBottom: 8 }}>
              <span className="section-title" style={{ margin: 0 }}>新建标签</span>
            </div>
            <input
              value={newTagName}
              onChange={(e) => setNewTagName(e.target.value)}
              placeholder="例如：规范、接口、安全"
              aria-label="标签名称"
              style={{ width: '100%', padding: '6px 10px', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 4, color: 'var(--text-color)', fontSize: 12, boxSizing: 'border-box' }}
            />
            {tagError && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, marginTop: 6 }}>{tagError}</div>}
            <div className="toolbar" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
              <button className="btn" onClick={() => setShowTagModal(false)}>取消</button>
              <button className="btn btn-primary" onClick={handleCreateTag}>创建标签</button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={deleteId !== null}
        title="确认删除外部源"
        message="删除只影响该 Agent 的检索范围：已索引内容一并移除，历史会话引用保持快照（破坏性操作需二次确认）。"
        danger
        onConfirm={handleDelete}
        onCancel={() => setDeleteId(null)}
      />
    </div>
  );
}
