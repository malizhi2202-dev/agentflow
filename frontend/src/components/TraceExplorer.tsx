import { useTranslation } from '../language';
import { useEffect, useMemo, useState } from 'react';
import MonitorFilters from './monitor/MonitorFilters';
import './TraceExplorer.css';
import { safeFetch } from '../utils/requestDedup';
import { modelSourceLabel } from '../utils/modelSourceLabel';

type Trace = { trace_id: string; task_ids: number[]; agent_ids: number[]; project_ids?: number[]; conversation_ids?: number[]; span_count: number; latest_at?: string };
type Node = { id: number; parent_span_id?: number | null; name: string; span_type: string; status: string;
  duration_ms: number; started_at?: string; finished_at?: string; task_id?: number; project_id?: number;
  agent_id?: number; conversation_id?: number; run_id?: string; error_code?: string; attempt?: number;
  links?: { trace_id: string; span_id: number }[]; usage?: {
    model_name?: string; model_source?: string; total_tokens: number | null; prompt_tokens?: number | null;
    completion_tokens?: number | null; cache_read_tokens?: number | null; cache_write_tokens?: number | null;
    event_kind?: string; usage_source?: string; cost_usd_ticks?: number | null;
  } | null };
type Detail = { trace_id: string; nodes: Node[]; total: number; time_range?: { start?: string; end?: string } };
type Filters = { projectId?: number; taskId?: number; agentId?: number; minutes?: number };
type Props = Filters & { hideFilters?: boolean; conversationId?: number; initialTraceId?: string | null; onOpenTask?: (id: number) => void;
  onOpenConversation?: (id: number) => void; onFiltersChange?: (filters: Filters) => void };
const labels: Record<string, string> = { ok: '成功', error: '失败', cancelled: '已取消', running: '执行中', queued: '排队中' };
const kinds: Record<string, string> = { model_call: '模型', tool_call: '工具', agent_call: 'Agent', dispatch: '派发', run: '运行汇总', retry: '重试', http: '请求', queue_wait: '排队等待' };
const number = (value?: number | null) => value == null ? '未上报' : value.toLocaleString();
const traceLabel = (trace: Trace) => trace.task_ids.length ? trace.task_ids.map(id => `任务 #${id}`).join(' · ')
  : trace.conversation_ids?.length ? trace.conversation_ids.map(id => `会话 #${id}`).join(' · ')
  : trace.project_ids?.length ? trace.project_ids.map(id => `项目 #${id} 调用`).join(' · ') : '平台调用';

export default function TraceExplorer({ projectId, taskId, agentId, minutes = 43200, hideFilters, conversationId, initialTraceId, onOpenTask, onOpenConversation, onFiltersChange }: Props) {
  const uiText = useTranslation();
  const [filters, setFilters] = useState<Filters>({ projectId, taskId, agentId, minutes });
  const [view, setView] = useState('瀑布时间线');
  const [page, setPage] = useState(0);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [nodePage, setNodePage] = useState(0);
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    setFilters({ projectId, taskId, agentId, minutes }); setPage(0); setSelected(null); setDetail(null);
  }, [projectId, taskId, agentId, minutes, conversationId]);

  useEffect(() => { if (initialTraceId) { setSelected(initialTraceId); setNodePage(0); } }, [initialTraceId]);

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({ limit: '20', offset: String(page * 20), minutes: String(filters.minutes ?? minutes) });
    if (filters.projectId) query.set('project_id', String(filters.projectId));
    if (filters.agentId) query.set('agent_id', String(filters.agentId));
    if (filters.taskId) query.set('task_id', String(filters.taskId));
    if (conversationId) query.set('conversation_id', String(conversationId));
    setLoading(true); setError(''); setTraces([]);
    safeFetch(`/api/observability/traces?${query}`).then(result => {
      if (!active) return;
      if (!result.ok) throw new Error(result.error || '读取调用链失败');
      setTraces(result.data?.items || []); setTotal(result.data?.total || 0);
      setSelected(current => current || result.data?.items?.[0]?.trace_id || null);
    }).catch(reason => { if (active) { setError(reason.message); setTotal(0); setDetail(null); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [filters.projectId, filters.taskId, filters.agentId, filters.minutes, minutes, conversationId, page, refresh]);

  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    let active = true;
    setDetail(null); setError(''); setExpanded(new Set());
    safeFetch(`/api/observability/traces/${encodeURIComponent(selected)}?limit=100&offset=${nodePage * 100}`).then(result => {
      if (!active) return;
      if (!result.ok) throw new Error(result.error || '读取调用链失败');
      setDetail(result.data);
      if (nodePage === 0) { const first = result.data?.nodes?.find((node: Node) => node.span_type === 'model_call' || node.span_type === 'run') || result.data?.nodes?.[0]; if (first) setExpanded(new Set([first.id])); }
    }).catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [selected, nodePage, refresh]);

  const nodes = detail?.nodes || [];
  const timeline = useMemo(() => {
    const starts = nodes.map(node => Date.parse(node.started_at || '')).filter(Number.isFinite);
    const ends = nodes.map(node => Date.parse(node.finished_at || '')).filter(Number.isFinite);
    const start = Date.parse(detail?.time_range?.start || '') || Math.min(...starts);
    const end = Date.parse(detail?.time_range?.end || '') || Math.max(...ends);
    return { start: Number.isFinite(start) ? start : 0, range: Number.isFinite(end - start) ? Math.max(1, end - start) : Math.max(1, ...nodes.map(node => node.duration_ms)) };
  }, [detail]);

  return <section aria-label="任务调用链" className="card card-pad trace-explorer">
    {!taskId && !hideFilters && <MonitorFilters value={{ ...filters, minutes: filters.minutes ?? minutes }} onChange={next => { setFilters(next); setPage(0); setSelected(null); setDetail(null); onFiltersChange?.(next); }} />}
    <p className="muted trace-footnote" style={{ fontSize: 12 }}>仅展示已接入且当前有权查看的记录。CLI 仅上报总量时按运行汇总；未上报数据保留未知。</p>
    {error && <div role="alert">{error}</div>}
    {loading && <p role="status">正在读取调用链…</p>}
    {!loading && !error && traces.length === 0 && <p className="muted">当前范围暂无调用链。</p>}
<div className="trace-workspace"><aside className="trace-list"><div className="trace-list-heading"><strong>调用链列表（{total}）</strong><button type="button" className="btn btn-sm" aria-label="刷新调用链" onClick={() => setRefresh(value => value + 1)}>↻</button></div><div style={{ display: 'grid', gap: 6 }}>{traces.map(trace => <button key={trace.trace_id} className="btn" type="button"
      aria-label={`查看调用链 ${trace.trace_id}`} aria-pressed={selected === trace.trace_id}
      style={{ justifyContent: 'space-between', whiteSpace: 'normal', textAlign: 'left' }}
      onClick={() => { setSelected(trace.trace_id); setNodePage(0); }}>
      <strong>{traceLabel(trace)}</strong><span className="mono">Trace ID: {trace.trace_id.slice(0, 18)}</span><span>{traceLabel(trace)} · {trace.span_count} {uiText('个节点', 'nodes')}</span>
      <span className="muted">{trace.latest_at ? new Date(trace.latest_at).toLocaleString() : ''}</span>
    </button>)}</div>
    {total > 20 && <nav aria-label="调用链分页" className="section-header" style={{ marginTop: 10 }}>
      <button type="button" aria-label="调用链上一页" disabled={page === 0} onClick={() => { setPage(page - 1); setSelected(null); }}>{uiText('上一页', 'Previous')}</button>
      <span>{page + 1} / {Math.ceil(total / 20)} · 共 {total} {uiText('条', 'records')}</span>
      <button type="button" aria-label="调用链下一页" disabled={(page + 1) * 20 >= total} onClick={() => { setPage(page + 1); setSelected(null); }}>{uiText('下一页', 'Next')}</button>
    </nav>}
    </aside>{detail && <div className="trace-center"><div role="tablist" aria-label="调用链视图">{['树形', '瀑布时间线', 'Agent关系'].map(tab => <button type="button" role="tab" aria-selected={view === tab} key={tab} onClick={() => setView(tab)}>{tab}</button>)}</div>
      <div className="section-header trace-summary"><strong>{view === '瀑布时间线' ? '调用链瀑布图' : view === '树形' ? '调用层级' : 'Agent 关联'}</strong><span className="muted">Trace ID: {detail.trace_id} · {detail.total} 个可见节点</span></div>
      {view === '瀑布时间线' && <div className="trace-axis"><span>调用节点 / 耗时</span><div>{[0, 1, 2, 3, 4].map(tick => <span key={tick}>{(timeline.range * tick / 4000).toFixed(1)}s</span>)}</div></div>}
      {view === 'Agent关系' && <div><p>仅显示真实父节点和关联记录</p>{nodes.map(node => <div className="trace-relation" key={node.id}><button type="button" onClick={() => setExpanded(new Set([node.id]))}>选择节点 {node.name}</button>Agent #{node.agent_id ?? '未关联'} · {node.name}{node.parent_span_id != null && <span> · 父节点 #{node.parent_span_id} → 节点 #{node.id}</span>}{node.links?.map(link => <button key={link.trace_id + ':' + link.span_id} onClick={() => { setSelected(link.trace_id); setNodePage(0); }}>关联 {link.trace_id} / #{link.span_id} → 节点 #{node.id}</button>)}</div>)}</div>}
      {view !== 'Agent关系' && nodes.map(node => {
        const seen = new Set<number>(); let parent = node.parent_span_id; let depth = 0;
        while (parent && !seen.has(parent) && depth < 8) { seen.add(parent); const ancestor = nodes.find(item => item.id === parent); if (!ancestor) break; depth++; parent = ancestor.parent_span_id; }
        const start = Date.parse(node.started_at || '');
        const left = Number.isFinite(start) ? Math.max(0, Math.min(100, (start - timeline.start) / timeline.range * 100)) : 0;
        const width = Math.max(0.5, Math.min(100 - left, node.duration_ms / timeline.range * 100));
        return <div key={node.id} className={`trace-node-row ${view === '瀑布时间线' ? 'trace-waterfall-row' : ''} ${expanded.has(node.id) ? 'is-selected' : ''}`} style={{ '--trace-depth': Math.min(depth, 6) } as React.CSSProperties}>
          <button type="button" className="btn btn-sm" aria-label={`${expanded.has(node.id) ? '收起' : '展开'}节点 ${node.name}`}
            aria-expanded={expanded.has(node.id)} onClick={() => setExpanded(old => { const next = new Set(old); next.has(node.id) ? next.delete(node.id) : (next.clear(), next.add(node.id)); return next; })}>
            <span className="trace-node-title">{depth > 0 ? '└ ' : '⌄ '}{node.name}</span><span className="trace-node-duration">{(node.duration_ms / 1000).toFixed(2)}s</span>
          </button>
          {view === '瀑布时间线' && <div aria-label={`${node.name} 时间区间`} className="trace-timing-track">
            <div style={{ position: 'absolute', left: `${left}%`, width: `${width}%`, height: '100%', background: node.status === 'error' ? '#fca5a5' : node.span_type === 'tool_call' ? '#c4b5fd' : node.span_type === 'agent_call' ? '#b3e9bc' : '#94b5ff' }}>{(node.duration_ms / 1000).toFixed(2)}s</div>
          </div>}

        </div>;
      })}
      <section className="trace-node-table"><h3>{uiText('节点明细（共', 'Node details (')} {detail.total} {uiText('节点）', ' nodes)')}</h3><div><table><thead><tr><th>{uiText('节点名称', 'Node name')}</th><th>{uiText('类型', 'Type')}</th><th>Agent</th><th>{uiText('状态', 'Status')}</th><th>{uiText('耗时', 'Duration')}</th><th>{uiText('输出 Token', 'Output tokens')}</th></tr></thead><tbody>{nodes.map(node => <tr key={node.id} className={expanded.has(node.id) ? 'is-selected' : ''}><td><button onClick={() => setExpanded(new Set([node.id]))}>{node.name}</button></td><td><span className="trace-kind">{kinds[node.span_type] || node.span_type}</span></td><td>{node.agent_id != null ? '#' + node.agent_id : uiText('未关联', 'Unlinked')}</td><td>{labels[node.status] || node.status}</td><td>{(node.duration_ms / 1000).toFixed(2)}s</td><td>{number(node.usage?.completion_tokens)}</td></tr>)}</tbody></table></div></section>
      {detail.total > 100 && <nav aria-label="节点分页" className="section-header">
        <button disabled={nodePage === 0} onClick={() => setNodePage(nodePage - 1)}>上一批节点</button>
        <span>{nodePage + 1} / {Math.ceil(detail.total / 100)}</span>
        <button disabled={(nodePage + 1) * 100 >= detail.total} onClick={() => setNodePage(nodePage + 1)}>下一批节点</button>
      </nav>}
    </div>}
    {!detail && <div className="trace-center muted">选择调用链以查看节点</div>}
          {nodes.filter(node => expanded.has(node.id)).map(node => <div key={node.id} role="complementary" aria-label={uiText('节点详情', 'Node details')} className="trace-inspector"><h3>{uiText('节点详情', 'Node details')}</h3><dl className="trace-properties"><dt>{uiText('节点名称', 'Node name')}</dt><dd>{node.name}</dd><dt>{uiText('类型', 'Type')}</dt><dd>{kinds[node.span_type] || node.span_type}</dd><dt>{uiText('状态', 'Status')}</dt><dd>{labels[node.status] || node.status}</dd><dt>{uiText('耗时', 'Duration')}</dt><dd>{node.duration_ms.toLocaleString()} ms</dd></dl>
            <dl className="trace-properties"><dt>Agent</dt><dd>{node.agent_id != null ? '#' + node.agent_id : uiText('未关联', 'Unlinked')}</dd><dt>{uiText('模型', 'Model')}</dt><dd>{node.usage?.model_name || '未上报模型'}</dd><dt>{uiText('输入', 'Input')}</dt><dd>{number(node.usage?.prompt_tokens)} tokens</dd><dt>{uiText('输出', 'Output')}</dt><dd>{number(node.usage?.completion_tokens)} tokens</dd><dt>{uiText('合计', 'Total')}</dt><dd>{node.usage?.total_tokens == null ? '未上报用量' : number(node.usage.total_tokens) + ' Token'}</dd><dt>{uiText('缓存读取', 'Cache reads')}</dt><dd>{number(node.usage?.cache_read_tokens)} tokens</dd><dt>{uiText('缓存写入', 'Cache writes')}</dt><dd>{number(node.usage?.cache_write_tokens)} tokens</dd><dt>{uiText('尝试次数', 'Attempts')}</dt><dd>{(node.attempt ?? 0) + 1}</dd></dl>
            <p className="muted">缓存独立展示，不重复计入合计</p><strong>关联链接</strong>
            {node.links?.map(link => <button key={`${link.trace_id}:${link.span_id}`} className="btn btn-sm"
              onClick={() => { setSelected(link.trace_id); setNodePage(0); }}>关联调用节点 #{link.span_id}</button>)}
            {node.task_id && (onOpenTask ? <button className="btn btn-sm" onClick={() => onOpenTask(node.task_id!)}>{uiText('打开任务 #', 'Open task #')}{node.task_id}</button> : <span>{uiText('任务 #', 'Task #')}{node.task_id}</span>)}
            {node.conversation_id && (onOpenConversation ? <button className="btn btn-sm" onClick={() => onOpenConversation(node.conversation_id!)}>打开原会话 #{node.conversation_id}</button> : <span>原会话 #{node.conversation_id}</span>)}
            {node.error_code && <span role="status">错误分类：{node.error_code}</span>}
            {node.usage && <><strong>模型来源</strong><span>{modelSourceLabel(node.usage.model_source)}</span><strong>用量来源</strong><span>{node.usage.usage_source || '未上报'}</span>{node.usage.event_kind === 'run' && <span>运行汇总：未提供逐调用明细</span>}</>}
            {!node.usage && node.span_type === 'tool_call' && <span>工具 Token 未单独计量</span>}
          </div>)}

    {!nodes.some(node => expanded.has(node.id)) && <aside className="trace-inspector trace-inspector-empty"><h3>{uiText('节点详情', 'Node details')}</h3><p>选择一个节点以查看用量与关联记录</p></aside>}
    </div>
  </section>;
}
