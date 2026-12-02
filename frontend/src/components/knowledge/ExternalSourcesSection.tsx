/**
 * §3 外部源：可发布为公开引用，并挂载到项目或 Agent；凭据只写不读。
 *
 * 这一节使用真实资料源端点，并提供 owner-only 可见性管理。
 *
 * 凭据纪律：页面**任何地方都不渲染 config_json**。后端 `to_dict(mask_secrets=True)` 只打码
 * password / api_key 两键，其他自定义键仍会原样返回 —— 这个缺口写在 CREDENTIAL_GAP_NOTE 里。
 */
import { Loader2, RefreshCw, Trash2, Upload } from 'lucide-react';
import type { KnowledgeSource, KnowledgeTag } from '../../stores/knowledge';
import { Section } from '../agent-config/Section';
import Pagination from '../ui/Pagination';
import { useClientPagination } from '../ui/useClientPagination';
import {
  CREDENTIAL_WRITE_ONLY_NOTE,
  EXTERNAL_READONLY_NOTE,
} from './policy';

const SOURCE_TYPE_LABEL: Record<string, string> = {
  rag_api: 'RAG API',
  mysql: 'MySQL',
  postgres: 'PostgreSQL',
  redis: 'Redis',
  http_api: 'HTTP API',
  url_crawl: 'URL 抓取',
  local_file: '本地文件',
};

const STATUS_LABEL: Record<string, string> = {
  uploading: '上传中',
  processing: '解析中',
  indexing: '索引中',
  indexed: '已索引',
  stale: '索引已过期',
  failed: '处理失败',
};

function statusChip(src: KnowledgeSource) {
  if (src.status && STATUS_LABEL[src.status]) {
    const tone = src.status === 'failed' ? 'bad' : src.status === 'stale' ? 'warn' : 'info';
    return <span className={`chip ${tone}`}>{STATUS_LABEL[src.status]}</span>;
  }
  if (!src.enabled) return <span className="chip warn">已禁用</span>;
  if (src.last_test_ok === true) return <span className="chip ok">测试通过</span>;
  if (src.last_test_ok === false) return <span className="chip bad">测试失败</span>;
  return <span className="chip ok">已启用</span>;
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
  /** 上传（真实 POST multipart）：由页面提供，Section 只负责入口与文案 */
  uploading: boolean;
  dragOver: boolean;
  onDragOver: (e: React.DragEvent) => void;
  onDragLeave: (e: React.DragEvent) => void;
  onDrop: (e: React.DragEvent) => void;
  onPickFile: () => void;
  onAddSource: () => void;
  onRemoveTag: (sourceId: number, tagId: number) => void;
  onAddTag: (sourceId: number, tagId: number) => void;
  uploadError: string;
}

export default function ExternalSourcesSection(props: ExternalSourcesSectionProps) {
  const {
    agentId, agentName, sources, loading, search, tags, selectedTag, onSelectTag,
    testingId, testResults, onTest, onRefresh, onReplace, refreshingId, onDelete, onVisibilityChange, uploading, dragOver,
    onDragOver, onDragLeave, onDrop, onPickFile, onAddSource, onRemoveTag, onAddTag, uploadError,
  } = props;

  const q = search.trim().toLowerCase();
  const rows = sources.filter((s) => !q || s.name.toLowerCase().includes(q));
  const pagination = useClientPagination(rows, 20, search);

  return (
    <Section
      id="sec3"
      no={3}
      title="外部知识源"
      extra={<span className="chip">{agentName ? `当前 Agent：${agentName}` : '未选 Agent'}</span>}
      note={EXTERNAL_READONLY_NOTE}
    >
      <div className="toolbar" style={{ marginBottom: 6 }}>
          <span className="page-note" style={{ margin: 0 }}>{CREDENTIAL_WRITE_ONLY_NOTE}</span>
        <span className="grow" />
        <button className="btn btn-ghost btn-sm" onClick={onPickFile} disabled={!agentId || uploading}>
          {uploading ? <Loader2 size={13} style={{ animation: 'spin 1s linear infinite' }} /> : <Upload size={13} />} 上传文件
        </button>
        <button className="btn btn-primary btn-sm" onClick={onAddSource} disabled={!agentId}>
          添加外部源
        </button>
      </div>

      {tags.length > 0 && (
        <div className="toolbar" style={{ marginBottom: 6 }}>
          <span className="section-title" style={{ margin: 0 }}>标签</span>
          <button className="btn btn-ghost btn-sm" aria-pressed={selectedTag === null} onClick={() => onSelectTag(null)}>
            全部
          </button>
          {tags.map((t) => (
            <button
              key={t.id}
              className="btn btn-ghost btn-sm"
              aria-pressed={selectedTag === t.name}
              onClick={() => onSelectTag(selectedTag === t.name ? null : t.name)}
            >
              {t.name}
            </button>
          ))}
        </div>
      )}

      {/* 拖拽上传（真端点：POST /knowledge-sources/upload） */}
      <div
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        onClick={onPickFile}
        style={{
          border: `2px dashed ${dragOver ? 'var(--color-primary)' : 'var(--border)'}`,
          borderRadius: 8, padding: '14px 12px', textAlign: 'center', marginBottom: 8,
          background: dragOver ? 'var(--blue-bg)' : 'transparent', cursor: 'pointer',
        }}
      >
        <p className="page-note" style={{ margin: 0 }}>
          拖拽文件到此处上传 · 支持 PDF、DOCX、TXT、MD、PY、JS、JSON · 单文件不超过 10 MB
        </p>
      </div>

      {uploadError && (
        <div role="alert" className="panel" style={{ borderColor: 'var(--red)', color: 'var(--red)', padding: '6px 10px', marginBottom: 8 }}>
          {uploadError}
        </div>
      )}

      <div style={{ overflowX: 'auto' }}>
        <table className="tbl compact" aria-label="外部源清单">
          <thead>
            <tr>
              <th scope="col">源名称</th>
              <th scope="col">来源类型</th>
              <th scope="col">状态</th>
              <th scope="col">可见范围</th>
              <th scope="col">凭据</th>
              <th scope="col">标签</th>
              <th scope="col">最近测试</th>
              <th scope="col" style={{ textAlign: 'right' }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {!agentId && (
              <tr><td colSpan={8} style={{ color: 'var(--text-muted)' }}>先选择 Agent 查看它的知识源。</td></tr>
            )}
            {agentId && loading && (
              <tr><td colSpan={8} style={{ color: 'var(--text-muted)' }}>正在读取知识源…</td></tr>
            )}
            {agentId && !loading && rows.length === 0 && (
              <tr>
                <td colSpan={8} style={{ color: 'var(--text-muted)' }}>
                  {sources.length === 0 ? '该 Agent 还没有知识源。' : '没有匹配的知识源。'}
                </td>
              </tr>
            )}
            {agentId && !loading && pagination.items.map((src) => {
              const tr = testResults[src.id];
              return (
                <tr key={src.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{src.name}</div>
                    {src.status === 'stale' && (
                      <div className="page-note" style={{ margin: '3px 0 0', color: 'var(--orange)' }}>
                        旧索引已停用 · {src.refreshable ? '可从保留文件刷新索引' : '请上传替换文件'}
                      </div>
                    )}
                    {src.url && (
                      <div style={{ fontSize: 10.5, color: 'var(--text-muted)', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {src.url}
                      </div>
                    )}
                  </td>
                  <td>{SOURCE_TYPE_LABEL[src.source_type] || src.source_type}</td>
                  <td>{statusChip(src)}</td>
                  <td>
                    <select aria-label={`${src.name}可见范围`} className="input" value={src.visibility || 'private'}
                      disabled={src.status !== 'indexed' || !src.enabled}
                      onChange={(event) => onVisibilityChange(src.id, event.target.value as 'private' | 'public')}>
                      <option value="private">仅自己</option><option value="public">公开可挂载</option>
                    </select>
                  </td>
                  <td>
                    <span className="chip mono">{src.config_json && Object.keys(src.config_json).length > 0 ? '已配置（只写不读）' : '未配置'}</span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                      {(src.tags || []).map((t) => (
                        <span key={t.id} className="chip">
                          {t.name}
                          <button
                            className="btn btn-ghost btn-sm"
                            style={{ padding: 0, height: 14, fontSize: 10 }}
                            aria-label={`移除标签 ${t.name}`}
                            onClick={() => onRemoveTag(src.id, t.id)}
                          >
                            ×
                          </button>
                        </span>
                      ))}
                      {tags.length > 0 && (
                        <select
                          aria-label={`给 ${src.name} 添加标签`}
                          value=""
                          onChange={(e) => {
                            const tagId = parseInt(e.target.value, 10);
                            if (tagId) onAddTag(src.id, tagId);
                          }}
                          style={{
                            padding: '1px 4px', fontSize: 10.5, borderRadius: 4,
                            border: '1px solid var(--border)', background: 'var(--bg-input)', color: 'var(--text-secondary)',
                          }}
                        >
                          <option value="">+ 标签</option>
                          {tags.filter((t) => !(src.tags || []).find((st) => st.id === t.id)).map((t) => (
                            <option key={t.id} value={t.id}>{t.name}</option>
                          ))}
                        </select>
                      )}
                    </div>
                  </td>
                  <td>
                    {tr ? (
                      <span className={tr.ok ? 'chip ok' : 'chip bad'}>{tr.detail}</span>
                    ) : src.last_test_at ? (
                      <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{src.last_test_at.slice(0, 16).replace('T', ' ')}</span>
                    ) : (
                      <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>未测试</span>
                    )}
                  </td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    {src.status === 'stale' && src.refreshable && (
                      <button
                        className="btn btn-ghost btn-sm"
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
                      <label className="btn btn-ghost btn-sm" style={{ cursor: uploading ? 'wait' : 'pointer' }}>
                        <Upload size={12} /> 上传替换文件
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
                    <button
                      className="btn btn-ghost btn-sm"
                      onClick={() => onTest(src.id)}
                      disabled={testingId === src.id}
                    >
                      {testingId === src.id
                        ? <Loader2 size={12} style={{ animation: 'spin 1s linear infinite' }} />
                        : <RefreshCw size={12} />} 测试连接
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => onDelete(src.id)} aria-label={`删除外部源 ${src.name}`}>
                      <Trash2 size={12} /> 删除
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {agentId && !loading && <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />}
    </Section>
  );
}
