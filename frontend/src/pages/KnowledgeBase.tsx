import { useTranslation } from '../language';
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
import { Plus, Shield, Tag } from 'lucide-react';
import ConfirmDialog from '../components/ConfirmDialog';
import PublicKnowledgeSection from '../components/knowledge/PublicKnowledgeSection';
import KnowledgeSpacesSection from '../components/knowledge/KnowledgeSpacesSection';
import ExternalSourcesSection from '../components/knowledge/ExternalSourcesSection';
import ResourceAclDrawer from '../components/acl/ResourceAclDrawer';
import AclPerspectiveBar, { type AclSubjectKind } from '../components/acl/AclPerspectiveBar';
import { useKnowledge, type KnowledgeSource } from '../stores/knowledge';
import { useAgents } from '../stores/agents';
import { useProjects } from '../stores/projects';

type Scope = 'public' | 'spaces' | 'external' | 'workspace';

const SUPPORTED_EXT = ['.pdf', '.docx', '.txt', '.md', '.py', '.js', '.json'];

export default function KnowledgeBase({ onOpenProject }: { onOpenProject?: (projectId: number) => void } = {}) {
  const uiText = useTranslation();
  const { agents, fetchAgents } = useAgents();
  const { projects, loading: projectsLoading, fetchProjects } = useProjects();
  const {
    sources, loading, fetchKnowledgeSources, createSource, updateSource, deleteSource, testSource, refreshSource,
    uploadFile, getSourceStatus, tags, fetchTags, createTag, addSourceTag, removeSourceTag,
  } = useKnowledge();

  const [selectedAgentId, setSelectedAgentId] = useState<number | null>(null);
  const [scope, setScope] = useState<Scope>(() => new URLSearchParams(window.location.search).get('scope') === 'spaces' ? 'spaces' : 'external');
  const [search, setSearch] = useState('');
  const [selectedTag, setSelectedTag] = useState<string | null>(null);
  const [aclKind, setAclKind] = useState<AclSubjectKind>('user');
  const [aclEntityId, setAclEntityId] = useState<string>('admin');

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

  // 工作区资料池 + 四主体权限抽屉
  const [workspaceSources, setWorkspaceSources] = useState<KnowledgeSource[]>([]);
  const [wsLoading, setWsLoading] = useState(false);
  const [showWsCreate, setShowWsCreate] = useState(false);
  const [wsName, setWsName] = useState('');
  const [wsType, setWsType] = useState('http_api');
  const [wsUrl, setWsUrl] = useState('');
  const [wsVisibility, setWsVisibility] = useState<'private' | 'public'>('private');
  const [wsError, setWsError] = useState('');
  const [aclTarget, setAclTarget] = useState<{ id: number; name: string } | null>(null);

  const loadWorkspaceSources = useCallback(async () => {
    setWsLoading(true);
    try {
      const res = await fetch('/api/knowledge-sources', { cache: 'no-store' });
      const data = await res.json().catch(() => ({}));
      if (res.ok && Array.isArray(data.sources)) {
        setWorkspaceSources(data.sources);
      }
    } catch {
      /* ignore */
    } finally {
      setWsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (scope === 'workspace') {
      void loadWorkspaceSources();
    }
  }, [scope, loadWorkspaceSources]);

  const handleCreateWorkspaceSource = async (e: React.FormEvent) => {
    e.preventDefault();
    setWsError('');
    if (!wsName.trim() || !wsUrl.trim()) {
      setWsError('请填写资料源名称与连接地址');
      return;
    }
    try {
      const res = await fetch('/api/knowledge-sources', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: wsName.trim(),
          source_type: wsType,
          url: wsUrl.trim(),
          visibility: wsVisibility,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setWsError(data.detail || '登记共享资料源失败');
        return;
      }
      setWsName('');
      setWsUrl('');
      setShowWsCreate(false);
      await loadWorkspaceSources();
    } catch (err: any) {
      setWsError(err?.message || '登记共享资料源失败');
    }
  };

  useEffect(() => {
    fetchAgents();
    fetchProjects();
    fetchTags();

  }, []);

  useEffect(() => {
    if (selectedAgentId === null && agents.length > 0) {
      setSelectedAgentId(agents[0].id);
    }
  }, [agents, selectedAgentId]);

  useEffect(() => {
    if (!selectedAgentId || scope !== 'external') return;
    let active = true;
    queueMicrotask(() => {
      if (active) void fetchKnowledgeSources(selectedAgentId, selectedTag || undefined);
    });
    return () => { active = false; };
  }, [selectedAgentId, selectedTag, scope]);

  // 处理中的本地文件：3s 轮询状态（真端点 /knowledge-sources/<id>/status）
  useEffect(() => {
    if (!selectedAgentId || scope !== 'external') return;
    const processing = sources.filter((s) => s.status && ['uploading', 'processing', 'indexing'].includes(s.status));
    if (processing.length === 0) return;
    let active = true;
    let pending = false;
    const timer = setInterval(async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        for (const src of processing) {
          if (!active) return;
          await getSourceStatus(selectedAgentId, src.id);
        }
        if (active) await fetchKnowledgeSources(selectedAgentId, selectedTag || undefined);
      } finally { pending = false; }
    }, 3000);
    return () => { active = false; clearInterval(timer); };
  }, [selectedAgentId, sources, scope, selectedTag]);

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
    <div className="approved-knowledge-page" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <section className="approved-knowledge-permissions" aria-label="权限与访问设置"><AclPerspectiveBar
        scopeTitle="知识库"
        kind={aclKind}
        entityId={aclEntityId}
        onKindChange={setAclKind}
        onEntityChange={setAclEntityId}
      /></section>

      {/* ── 页级工具栏（对齐原型 renderKnowledge） ── */}
      <div className={`card card-pad approved-knowledge-toolbar ${showSpaces ? 'knowledge-project-mode' : ''}`} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: 14.5 }}>知识库</strong>
            <span className="pill pill-neutral mono">
              {scope === 'external'
                ? `${sources.length} 个外部源`
                : scope === 'spaces'
                  ? `${projects.length} 个项目空间（1:1 映射）`
                  : '4 项公共知识分类'}
            </span>
          </div>
          <div className="knowledge-scope-actions" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {showExternal && <>
              <button className="btn btn-sm" onClick={() => { setShowTagModal(true); setTagError(''); }}><Tag size={13} /> {uiText('新建标签', 'New label')}</button>
              <button className="btn btn-sm btn-primary" disabled={!selectedAgentId} onClick={() => { setShowModal(true); setFormError(''); }}><Plus size={13} /> {uiText('添加外部源', 'Add external source')}</button>
            </>}
          </div>
        </div>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <div className="tabs" role="tablist" aria-label="知识类别">
            {([
              ['external', '外部知识源'], ['spaces', '项目空间'], ['public', '公共分类'],
            ] as [Scope, string][]).map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={scope === key} className={`tab-btn ${scope === key ? 'active' : ''}`} onClick={() => { setScope(key); setSearch(''); }}>
                {label}
              </button>
            ))}
          </div>
          <div className="knowledge-scope-filters" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              className="input"
              style={{ width: 180, height: 28, fontSize: 12 }}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="搜索知识"
              placeholder={scope === 'spaces' ? '搜索项目空间…' : '搜索外部源名称…'}
            />
            {showExternal && (
              <select
                id="kb-agent"
                aria-label="Agent"
                className="input"
                value={selectedAgentId ?? ''}
                onChange={(e) => {
                  const id = e.target.value ? Number(e.target.value) : null;
                  setSelectedAgentId(id); setTestResults({}); setActionError('');
                }}
                style={{ height: 28, fontSize: 12, minWidth: 165 }}
              >
                <option value="">{uiText('选择 Agent', 'Select agent')}</option>
                {agents.map((a) => <option key={a.id} value={a.id}>Agent：{a.name}</option>)}
              </select>
            )}
          </div>
        </div>
      </div>

      {actionError && (
        <div role="alert" className="card card-pad" style={{ borderColor: 'var(--danger)', color: 'var(--danger)', fontSize: 12.5 }}>
          {actionError}
        </div>
      )}

      {showPublic && <PublicKnowledgeSection />}
      {showSpaces && (
        <KnowledgeSpacesSection projects={projects} loading={projectsLoading} search={search} onOpenProject={onOpenProject} />
      )}
      {scope === 'workspace' && (
        <section className="card card-pad" aria-label="工作区资料池" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div className="section-header" style={{ margin: 0 }}>
            <span className="section-title">工作区共享资料池</span>
            <span className="muted" style={{ fontSize: 12 }}>无需绑定单个 Agent，按四主体权限（用户/项目/团队/Agent）授权</span>
          </div>
          {showWsCreate && (
            <form onSubmit={handleCreateWorkspaceSource} style={{ display: 'grid', gap: 8, padding: 12, border: '1px solid var(--border-default)', borderRadius: 8, background: 'var(--bg-subtle)' }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <input className="input" aria-label="共享资料源名称" value={wsName} onChange={(e) => setWsName(e.target.value)} placeholder="资料源名称" style={{ flex: '1 1 180px' }} />
                <select className="input" aria-label="共享资料源类型" value={wsType} onChange={(e) => setWsType(e.target.value)}>
                  <option value="http_api">HTTP API</option>
                  <option value="rag_api">RAG API</option>
                  <option value="url_crawl">URL 抓取</option>
                  <option value="mysql">MySQL</option>
                  <option value="postgres">PostgreSQL</option>
                </select>
                <select className="input" aria-label="共享资料源可见性" value={wsVisibility} onChange={(e) => setWsVisibility(e.target.value as 'private' | 'public')}>
                  <option value="private">{uiText('受限授权', 'Restricted access')}</option>
                  <option value="public">{uiText('公开可挂载', 'Publicly available')}</option>
                </select>
              </div>
              <input className="input" aria-label="共享资料源地址" value={wsUrl} onChange={(e) => setWsUrl(e.target.value)} placeholder="https://..." />
              {wsError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{wsError}</div>}
              <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}>
                <button type="button" className="btn btn-sm" onClick={() => setShowWsCreate(false)}>{uiText('取消', 'Cancel')}</button>
                <button type="submit" className="btn btn-primary btn-sm">保存共享资料源</button>
              </div>
            </form>
          )}
          {wsLoading ? (
            <p className="muted" style={{ fontSize: 12 }}><span className="af-busy-label">资料源加载中…</span></p>
          ) : workspaceSources.length === 0 ? (
            <p className="muted" style={{ fontSize: 12 }}>暂无共享资料源。添加后可按用户、项目、团队或 Agent 授权。</p>
          ) : (
            <div className="table-wrap">
              <table className="clean-table" aria-label="工作区资料源清单">
                <thead>
                  <tr>
                    <th>{uiText('名称', 'Name')}</th>
                    <th>{uiText('类型', 'Type')}</th>
                    <th>{uiText('可见性', 'Visibility')}</th>
                    <th>{uiText('拥有者', 'Owner')}</th>
                    <th style={{ textAlign: 'right' }}>{uiText('四主体权限', 'Permissions by actor')}</th>
                  </tr>
                </thead>
                <tbody>
                  {workspaceSources
                    .filter((s) => !search.trim() || s.name.toLowerCase().includes(search.trim().toLowerCase()))
                    .map((src) => (
                      <tr key={src.id}>
                        <td style={{ fontWeight: 600 }}>{src.name}</td>
                        <td><span className="pill pill-neutral">{src.source_type}</span></td>
                        <td><span className={`pill ${src.visibility === 'public' ? 'pill-success' : 'pill-neutral'}`}>{src.visibility === 'public' ? uiText('公开可挂载', 'Publicly available') : uiText('受限授权', 'Restricted access')}</span></td>
                        <td className="mono muted">{src.owner_id}</td>
                        <td style={{ textAlign: 'right' }}>
                          <button
                            type="button"
                            className="btn btn-sm btn-soft"
                            aria-label={`配置 ${src.name} 四主体权限`}
                            onClick={() => setAclTarget({ id: src.id, name: src.name })}
                          >
                            <Shield size={12} /> 用户/项目/团队/Agent
                          </button>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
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
          onOpenAcl={(src) => setAclTarget({ id: src.id, name: src.name })}
          aclKind={aclKind}
          aclEntityId={aclEntityId}
          uploadError={uploadError}
        />
      )}
      <ResourceAclDrawer
        open={aclTarget !== null}
        resourceType="knowledge_source"
        resourceId={aclTarget?.id ?? null}
        resourceName={aclTarget?.name ?? ''}
        onClose={() => setAclTarget(null)}
      />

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
          className="modal-mask open"
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(15,23,42,0.42)' }}
          onClick={() => setShowModal(false)}
          role="dialog" aria-modal="true" aria-label={uiText('添加外部源', 'Add external source')}
        >
          <div
            className="modal"
            style={{ maxWidth: 520, width: '92%' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="modal-title">{uiText('添加外部源', 'Add external source')}</span>
                <span className="pill pill-neutral">凭据只写不读</span>
              </div>
              <button className="icon-btn" onClick={() => setShowModal(false)} aria-label={uiText('关闭', 'Close')}>×</button>
            </div>
            <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="field">
                <label className="field-label">{uiText('名称', 'Name')} <span style={{ color: 'var(--danger)' }}>*</span></label>
                <input
                  className="input"
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="例如：Confluence · 架构决策记录"
                  aria-label="外部源名称"
                />
              </div>
              <div className="field">
                <label className="field-label">{uiText('类型', 'Type')}</label>
                <select
                  className="input"
                  value={formType}
                  onChange={(e) => setFormType(e.target.value)}
                  aria-label="外部源类型"
                >
                  <option value="http_api">HTTP API</option>
                  <option value="rag_api">RAG API</option>
                  <option value="mysql">MySQL</option>
                  <option value="postgres">PostgreSQL</option>
                  <option value="redis">Redis</option>
                  <option value="url_crawl">URL 抓取</option>
                  <option value="local_file">本地文件</option>
                </select>
              </div>
              <div className="field">
                <label className="field-label">URL <span style={{ color: 'var(--danger)' }}>*</span></label>
                <input
                  className="input mono"
                  value={formUrl}
                  onChange={(e) => setFormUrl(e.target.value)}
                  placeholder="https://…"
                  aria-label="外部源 URL"
                />
              </div>
              <div className="field">
                <label className="field-label">config_json（选填 · 凭据只写不读，页面不回显）</label>
                <textarea
                  className="textarea mono"
                  value={formConfigJson}
                  onChange={(e) => setFormConfigJson(e.target.value)}
                  placeholder='{"api_key": "…"}'
                  rows={3}
                  aria-label="外部源连接配置"
                />
              </div>
              {formError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{formError}</div>}
            </div>
            <div className="modal-footer">
              <button className="btn btn-sm" onClick={() => setShowModal(false)}>{uiText('取消', 'Cancel')}</button>
              <button className="btn btn-sm btn-primary" onClick={handleAddSource} disabled={submitting}>
                {submitting ? uiText('提交中…', 'Submitting…') : '确认添加'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── 新建标签（真端点 POST /knowledge/tags） ── */}
      {showTagModal && (
        <div
          className="modal-mask open"
          style={{ position: 'fixed', inset: 0, zIndex: 1100, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(15,23,42,0.42)' }}
          onClick={() => setShowTagModal(false)}
          role="dialog" aria-modal="true" aria-label={uiText('新建标签', 'New label')}
        >
          <div className="modal" style={{ maxWidth: 380, width: '92%' }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <span className="modal-title">{uiText('新建标签', 'New label')}</span>
              <button className="icon-btn" onClick={() => setShowTagModal(false)} aria-label={uiText('关闭', 'Close')}>×</button>
            </div>
            <div className="modal-body">
              <div className="field">
                <label className="field-label">{uiText('标签名称', 'Label name')}</label>
                <input
                  className="input"
                  value={newTagName}
                  onChange={(e) => setNewTagName(e.target.value)}
                  placeholder="例如：规范、接口、安全"
                  aria-label={uiText('标签名称', 'Label name')}
                />
              </div>
              {tagError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12, marginTop: 6 }}>{tagError}</div>}
            </div>
            <div className="modal-footer">
              <button className="btn btn-sm" onClick={() => setShowTagModal(false)}>{uiText('取消', 'Cancel')}</button>
              <button className="btn btn-sm btn-primary" onClick={handleCreateTag}>{uiText('创建标签', 'Create label')}</button>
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

