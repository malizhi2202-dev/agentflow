import { useTranslation } from '../language';
import { useEffect, useMemo, useState } from 'react';
import { BarChart3, Download, Link, Plus, Search, Trash2, Upload, Wrench, Zap } from 'lucide-react';
import { useTools, type Tool } from '../stores/tools';
import ConfirmDialog from '../components/ConfirmDialog';
import EntityBreakdownPanel from '../components/EntityBreakdownPanel';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

const TYPE_ICONS: Record<string, React.ReactNode> = { plugin: <Wrench size={15} />, skill: <Zap size={15} />, mcp: <Link size={15} /> };
const TYPE_LABELS: Record<string, string> = { plugin: '插件', skill: '技能', mcp: 'MCP 服务' };

interface Props { onSelect?: (tool: any) => void; }

export default function ToolMarket({ onSelect }: Props) {
  const uiText = useTranslation();
  const { tools, fetchTools, deleteTool, loading } = useTools();
  const [typeFilter, setTypeFilter] = useState('');
  const [search, setSearch] = useState('');
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [monitorTool, setMonitorTool] = useState<Tool | null>(null);
  const [toolStats, setToolStats] = useState<Record<string, { tokens: number; calls: number }>>({});

  useEffect(() => { fetchTools(typeFilter || undefined); }, [fetchTools, typeFilter]);
  useEffect(() => {
    fetch('/api/metrics/rankings?dimension=tool&top=50&minutes=1440')
      .then((response) => response.json())
      .then((data) => {
        const map: Record<string, { tokens: number; calls: number }> = {};
        (Array.isArray(data) ? data : []).forEach((item: any) => { map[item.name] = item; });
        setToolStats(map);
      }).catch(() => {});
  }, []);

  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    return tools.filter((tool) => !term || [tool.name, tool.description]
      .some((value) => String(value || '').toLocaleLowerCase().includes(term)));
  }, [tools, search]);
  const pagination = useClientPagination(filtered, 20, `${typeFilter}:${search}`);

  const openNewTool = (data: any) => onSelect?.(data);
  const uploadMarkdown = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => openNewTool({
      name: file.name.replace(/\.md$/i, ''), type: 'plugin', description: '', content_md: reader.result as string,
      token_soft_limit: 80000, token_hard_limit: 100000, permissions: ['read'], gate_pre: '', gate_post: '', io_filter: 'none',
    });
    reader.readAsText(file);
    event.target.value = '';
  };

  return (
    <div className="page">
      <div className="list-toolbar">
        <div className="type-filter" role="group" aria-label="按工具类型筛选">
          {['', 'plugin', 'skill', 'mcp'].map((type) => <button key={type || 'all'} type="button" className={`btn btn-sm ${typeFilter === type ? 'btn-primary' : 'btn-ghost'}`} aria-pressed={typeFilter === type} onClick={() => setTypeFilter(type)}>{type ? TYPE_LABELS[type] : uiText('全部', 'All')}</button>)}
        </div>
        <label className="list-search"><Search size={15} aria-hidden="true" /><input aria-label="搜索工具" placeholder="搜索名称或说明" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
        <span className="list-result-count">{filtered.length} 个工具</span>
        <span className="grow" />
        <label className="btn btn-ghost upload-tool-button"><Upload size={14} /> 上传 Markdown<input type="file" accept=".md,.markdown" onChange={uploadMarkdown} /></label>
        <button type="button" className="btn btn-primary" onClick={() => openNewTool({ name: '', type: 'plugin', description: '', content_md: '', token_soft_limit: 80000, token_hard_limit: 100000, permissions: ['read'], gate_pre: '', gate_post: '', io_filter: 'none' })}><Plus size={15} /> 创建工具</button>
      </div>

      {loading && tools.length === 0 ? <p className="page-note" role="status">正在读取工具…</p> : filtered.length === 0 ? (
        <div className="list-empty" role="status">{search ? <>没有匹配的工具。<button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearch('')}>{uiText('清除搜索', 'Clear search')}</button></> : <>还没有工具。<button type="button" className="btn btn-sm btn-primary" onClick={() => openNewTool({ name: '', type: 'plugin', description: '', content_md: '', token_soft_limit: 80000, token_hard_limit: 100000, permissions: ['read'], gate_pre: '', gate_post: '', io_filter: 'none' })}>创建第一个工具</button></>}</div>
      ) : (
        <>
          <div className="tool-card-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: 12 }}>
            {pagination.items.map((tool) => (
              <article className="card" key={tool.id} style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: 16 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                  <button
                    type="button"
                    className="resource-row-title-button line-clamp-1"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: 7, background: 'transparent', border: 'none', padding: 0, fontWeight: 600, fontSize: 14, color: 'var(--text-primary)', cursor: 'pointer', textAlign: 'left', minWidth: 0 }}
                    onClick={() => onSelect?.(tool)}
                  >
                    {TYPE_ICONS[tool.type]} <span className="line-clamp-1">{tool.name}</span>
                  </button>
                  <span className={`chip ${tool.status === 'active' ? 'ok' : ''}`}>{tool.status === 'active' ? uiText('已启用', 'Enabled') : uiText('已停用', 'Inactive')}</span>
                </div>

                <div className="line-clamp-2" style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.5, minHeight: 36 }}>
                  {tool.description || '未填写说明'}
                </div>

                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                  <span className="chip">{TYPE_LABELS[tool.type] || tool.type}</span>
                  {(tool.files_count || 0) > 0 && <span className="chip">{tool.files_count} 文件</span>}
                  <span className="chip mono">{toolStats[tool.name] ? `近 24 小时 ${toolStats[tool.name].calls} 次调用` : '暂无调用记录'}</span>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, paddingTop: 8, marginTop: 'auto', borderTop: '1px solid var(--border-subtle)' }}>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ color: 'var(--accent)', padding: '0 4px' }}
                    onClick={() => onSelect?.(tool)}
                  >
                    {uiText('查看详情 →', 'View details →')}
                  </button>
                  <div className="resource-row-actions" style={{ display: 'flex', gap: 4 }}>
                    <button type="button" className="btn btn-ghost btn-sm" aria-label={`查看 ${tool.name} 使用情况`} title={uiText('使用情况', 'Usage')} onClick={() => setMonitorTool(tool)}><BarChart3 size={14} /></button>
                    <button type="button" className="btn btn-ghost btn-sm" aria-label={`下载 ${tool.name} 示例`} title="下载示例" onClick={() => window.open(`/api/tools/${tool.id}/demo`, '_blank', 'noopener,noreferrer')}><Download size={14} /></button>
                    <button type="button" className="btn btn-ghost btn-sm danger-action" aria-label={`删除 ${tool.name}`} title={uiText('删除', 'Delete')} onClick={() => setDeleteId(tool.id)}><Trash2 size={14} /></button>
                  </div>
                </div>
              </article>
            ))}
          </div>
          <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
        </>
      )}

      {deleteId !== null && <ConfirmDialog open title={uiText('确认删除', 'Confirm deletion')} message="删除后，使用该工具的 Agent 将无法调用它。" onConfirm={async () => { await deleteTool(deleteId); setDeleteId(null); }} onCancel={() => setDeleteId(null)} />}
      {monitorTool && (
        <div className="modal-backdrop">
          <div className="modal-surface tool-monitor-modal">
            <div className="workbench-section-heading"><h2>{monitorTool.name} {uiText('使用情况', 'Usage')}</h2><button type="button" className="btn btn-ghost btn-sm" onClick={() => setMonitorTool(null)}>{uiText('关闭', 'Close')}</button></div>
            <EntityBreakdownPanel entityType="tool" entityId={monitorTool.id} entityName={monitorTool.name} toolName={monitorTool.name} />
          </div>
        </div>
      )}
    </div>
  );
}
