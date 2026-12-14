import { useTranslation } from '../../language';
/**
 * 外部知识源（对齐原型 renderKnowledge · 外部知识源区）
 * 凭据纪律：页面任何地方都不渲染 config_json 的值。
 */
import { Loader2, RefreshCw, Shield, Trash2, Upload } from 'lucide-react';
import type { KnowledgeSource, KnowledgeTag } from '../../stores/knowledge';
import { evalKnowledgeSourceAcl, type AclSubjectKind } from '../acl/AclPerspectiveBar';
import Pagination from '../ui/Pagination';
import { useClientPagination } from '../ui/useClientPagination';

const SOURCE_TYPE_LABEL: Record<string, string> = {
  rag_api: 'RAG API',
  mysql: 'MySQL',
  postgres: 'PostgreSQL',
  redis: 'Redis',
  http_api: 'HTTP API',
  url_crawl: 'URL 抓取',
  local_file: '本地文件',
};

const STATUS_LABEL: Record<string, [string, string]> = {
  uploading: ['上传中', 'pill-accent'],
  processing: ['解析中', 'pill-accent'],
  indexing: ['索引中', 'pill-accent'],
  indexed: ['已索引', 'pill-success'],
  stale: ['索引已过期', 'pill-warning'],
  failed: ['处理失败', 'pill-danger'],
};

function statusPill(src: KnowledgeSource) {
  if (src.status && STATUS_LABEL[src.status]) {
    const [label, cls] = STATUS_LABEL[src.status];
    return <span className={`pill ${cls}`}>{label}</span>;
  }
  if (!src.enabled) return <span className="pill pill-warning">已禁用</span>;
  if (src.last_test_ok === true) return <span className="pill pill-success">测试通过</span>;
  if (src.last_test_ok === false) return <span className="pill pill-danger">测试失败</span>;
  return <span className="pill pill-success">已启用</span>;
}

export interface ExternalSourcesSectionProps {
  agentId: number | null;
  agentName: string | null;
  sources: KnowledgeSource[];
  loading: boolean;
  search: string;
  tags: KnowledgeTag[];
  selectedTag: string | null;
  onSelectTag: (tag: string | null) => void;
  testingId: number | null;
  testResults: Record<number, { ok: boolean; detail: string }>;
  onTest: (sourceId: number) => void;
  onRefresh: (sourceId: number) => void;
  onReplace: (sourceId: number, file: File) => void;
  refreshingId: number | null;
  onDelete: (sourceId: number) => void;
  onVisibilityChange: (sourceId: number, visibility: 'private' | 'public') => void;
  uploading: boolean;
  dragOver: boolean;
  onDragOver: (e: React.DragEvent) => void;
  onDragLeave: (e: React.DragEvent) => void;
  onDrop: (e: React.DragEvent) => void;
  onPickFile: () => void;
  onAddSource: () => void;
  onRemoveTag: (sourceId: number, tagId: number) => void;
  onAddTag: (sourceId: number, tagId: number) => void;
  onOpenAcl?: (source: KnowledgeSource) => void;
  aclKind?: AclSubjectKind;
  aclEntityId?: string;
  uploadError: string;
}

export default function ExternalSourcesSection(props: ExternalSourcesSectionProps) {
  const uiText = useTranslation();
  const {
    agentId, agentName, sources, loading, search, tags, selectedTag, onSelectTag,
    testingId, testResults, onTest, onRefresh, onReplace, refreshingId, onDelete, onVisibilityChange, uploading, dragOver,
    onDragOver, onDragLeave, onDrop, onPickFile, onRemoveTag, onAddTag, onOpenAcl,
    aclKind = 'user', aclEntityId = 'admin', uploadError,
  } = props;

  const q = search.trim().toLowerCase();
  const rows = sources.filter((s) => !q || s.name.toLowerCase().includes(q));
  const pagination = useClientPagination(rows, 20, search);

  return (
    <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <span className="section-title">{uiText('外部知识源', 'External knowledge sources')}</span>
          <span className="pill pill-ai">Agent：{agentName || '未选'}</span>
          <span className="pill pill-neutral">凭据只写不读</span>
        </div>
        <button className="btn btn-sm btn-soft" onClick={onPickFile} disabled={!agentId || uploading}>
          {uploading ? <Loader2 size={13} style={{ animation: 'spin 1s linear infinite' }} /> : <Upload size={13} />} 上传本地文件
        </button>
      </div>

      {/* 标签筛选 Chips */}
      <div style={{ display: 'flex', gap: 5, alignItems: 'center', flexWrap: 'wrap' }}>
        <span className="muted" style={{ fontSize: 11.5 }}>标签筛选：</span>
        <button
          className={`btn btn-sm ${selectedTag === null ? 'btn-soft' : ''}`}
          style={{ height: 23, fontSize: 11.5 }}
          aria-pressed={selectedTag === null}
          onClick={() => onSelectTag(null)}
        >
          {uiText('全部', 'All')}
        </button>
        {tags.map((t) => (
          <button
            key={t.id}
            className={`btn btn-sm ${selectedTag === t.name ? 'btn-soft' : ''}`}
            style={{ height: 23, fontSize: 11.5 }}
            aria-pressed={selectedTag === t.name}
            onClick={() => onSelectTag(selectedTag === t.name ? null : t.name)}
          >
            {t.name}
          </button>
        ))}
      </div>

      {/* 拖拽上传区 */}
      <div
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        onClick={onPickFile}
        style={{
          border: `1.5px dashed ${dragOver ? 'var(--accent)' : 'var(--border-strong)'}`,
          borderRadius: 8,
          padding: 12,
          textAlign: 'center',
          background: dragOver ? 'var(--accent-soft)' : 'var(--bg-subtle)',
          cursor: 'pointer',
          fontSize: 12,
          color: 'var(--text-secondary)',
        }}
      >
        拖拽或点击上传文件 · 支持 PDF、DOCX、TXT、MD、PY、JS、JSON · 单文件不超过 10 MB
      </div>

      {uploadError && (
        <div role="alert" style={{ border: '1px solid var(--danger)', color: 'var(--danger)', borderRadius: 8, padding: '6px 10px', fontSize: 12 }}>
          {uploadError}
        </div>
      )}

      {/* 8 列外部知识源表 */}
      <div className="table-wrap">
        <table className="clean-table" aria-label="外部源清单">
          <thead>
            <tr>
              <th scope="col">{uiText('源名称', 'Source name')}</th>
              <th scope="col">{uiText('来源类型', 'Source type')}</th>
              <th scope="col">{uiText('状态', 'Status')}</th>
              <th scope="col">{uiText('可见范围（可挂载）', 'Visibility and access')}</th>
              <th scope="col">{uiText('凭据', 'Credentials')}</th>
              <th scope="col">{uiText('标签', 'Labels')}</th>
              <th scope="col">{uiText('最近测试', 'Last test')}</th>
              <th scope="col">{uiText('操作', 'Actions')}</th>
            </tr>
          </thead>
          <tbody>
            {!agentId && (
              <tr><td colSpan={8} className="muted" style={{ textAlign: 'center', padding: 18 }}>先选择 Agent 查看它的知识源。</td></tr>
            )}
            {agentId && loading && (
              <tr><td colSpan={8} className="muted" style={{ textAlign: 'center', padding: 18 }}><span className="af-busy-label">知识源加载中…</span></td></tr>
            )}
            {agentId && !loading && rows.length === 0 && (
              <tr>
                <td colSpan={8} className="muted" style={{ textAlign: 'center', padding: 18 }}>
                  {sources.length === 0 ? '该 Agent 当前筛选下暂无外部知识源。' : '没有匹配的知识源。'}
                </td>
              </tr>
            )}
            {agentId && !loading && pagination.items.map((src) => {
              const tr = testResults[src.id];
              const acl = evalKnowledgeSourceAcl(aclKind, aclEntityId, src);
              const addableTags = tags.filter((t) => !(src.tags || []).find((st) => st.id === t.id));
              return (
                <tr key={src.id} style={acl.allow ? undefined : { opacity: 0.62 }}>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <span style={{ fontWeight: 600 }}>{src.name}</span>
                      <span className={`pill ${acl.cls}`} style={{ fontSize: 10.5 }}>{acl.text}</span>
                    </div>
                    {src.url && (
                      <div className="mono muted" style={{ fontSize: 11, maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {src.url}
                      </div>
                    )}
                    {src.status === 'stale' && (
                      <div style={{ fontSize: 11, color: 'var(--warning)' }}>
                        旧索引已停用 · {src.refreshable ? '可刷新索引' : '请上传替换文件'}
                      </div>
                    )}
                  </td>
                  <td><span className="pill pill-neutral">{SOURCE_TYPE_LABEL[src.source_type] || src.source_type}</span></td>
                  <td>{statusPill(src)}</td>
                  <td>
                    <select
                      aria-label={`${src.name}可见范围`}
                      className="input"
                      style={{ height: 25, fontSize: 11.5 }}
                      value={src.visibility || 'private'}
                      disabled={src.status !== 'indexed' || !src.enabled}
                      onChange={(event) => onVisibilityChange(src.id, event.target.value as 'private' | 'public')}
                    >
                      <option value="private">{uiText('仅自己', 'Only me')}</option>
                      <option value="public">{uiText('公开可挂载', 'Publicly available')}</option>
                    </select>
                  </td>
                  <td>
                    <span className="pill pill-neutral mono" style={{ fontSize: 11 }}>
                      {src.config_json && Object.keys(src.config_json).length > 0 ? '已配置（只写不读）' : '未配置'}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 3, flexWrap: 'wrap', alignItems: 'center' }}>
                      {(src.tags || []).map((t) => (
                        <span key={t.id} className="pill pill-neutral" style={{ fontSize: 10.5 }}>
                          {t.name}
                          <button
                            style={{ border: 'none', background: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: '0 2px' }}
                            aria-label={`移除标签 ${t.name}`}
                            onClick={() => onRemoveTag(src.id, t.id)}
                          >
                            ×
                          </button>
                        </span>
                      ))}
                      {addableTags.length > 0 && (
                        <select
                          aria-label={`给 ${src.name} 添加标签`}
                          className="input"
                          value=""
                          onChange={(e) => {
                            const tagId = parseInt(e.target.value, 10);
                            if (tagId) onAddTag(src.id, tagId);
                          }}
                          style={{ height: 22, fontSize: 10.5, padding: '0 4px', width: 66 }}
                        >
                          <option value="">+ 标签</option>
                          {addableTags.map((t) => (
                            <option key={t.id} value={t.id}>{t.name}</option>
                          ))}
                        </select>
                      )}
                    </div>
                  </td>
                  <td className="mono muted" style={{ fontSize: 11 }}>
                    {tr ? (
                      <span className={`pill ${tr.ok ? 'pill-success' : 'pill-danger'}`}>{tr.detail}</span>
                    ) : src.last_test_at ? (
                      src.last_test_at.slice(0, 16).replace('T', ' ')
                    ) : (
                      '未测试'
                    )}
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                      {src.status === 'stale' && src.refreshable && (
                        <button
                          className="btn btn-sm btn-soft"
                          onClick={() => onRefresh(src.id)}
                          disabled={refreshingId === src.id}
                          aria-label={`刷新索引 ${src.name}`}
                        >
                          {refreshingId === src.id
                            ? <Loader2 size={12} style={{ animation: 'spin 1s linear infinite' }} />
                            : <RefreshCw size={12} />} 刷新索引
                        </button>
                      )}
                      {src.status === 'stale' && !src.refreshable && (
                        <label className="btn btn-sm btn-soft" style={{ cursor: uploading ? 'wait' : 'pointer' }}>
                          <Upload size={12} /> 替换文件
                          <input
                            type="file"
                            accept=".pdf,.docx,.txt,.md,.py,.js,.json"
                            aria-label={`上传替换文件 ${src.name}`}
                            disabled={uploading}
                            onChange={(event) => {
                              const file = event.target.files?.[0];
                              if (file) onReplace(src.id, file);
                              event.currentTarget.value = '';
                            }}
                            style={{ display: 'none' }}
                          />
                        </label>
                      )}
                      {onOpenAcl && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => onOpenAcl(src)}
                          aria-label={`四主体权限 ${src.name}`}
                        >
                          <Shield size={12} /> {uiText('权限', 'Permissions')}
                        </button>
                      )}
                      <button
                        className="btn btn-sm"
                        onClick={() => onTest(src.id)}
                        disabled={testingId === src.id}
                      >
                        {testingId === src.id
                          ? <Loader2 size={12} style={{ animation: 'spin 1s linear infinite' }} />
                          : null} 测试连接
                      </button>
                      <button className="btn btn-sm btn-danger-soft" onClick={() => onDelete(src.id)} aria-label={`删除外部源 ${src.name}`}>
                        <Trash2 size={12} /> {uiText('删除', 'Delete')}
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {agentId && !loading && <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />}
    </div>
  );
}
