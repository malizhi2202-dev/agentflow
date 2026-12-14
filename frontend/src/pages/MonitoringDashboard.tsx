import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { RefreshCw, Database, Box, Wrench, CircleAlert, Info } from 'lucide-react';
import { ResponsiveContainer, AreaChart, Area, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts';
import MonitorFilters, { type MonitorFilterValue } from '../components/monitor/MonitorFilters';
import { safeFetch } from '../utils/requestDedup';
import TraceExplorer from '../components/TraceExplorer';
import TokenBudgetPanel from '../components/monitor/TokenBudgetPanel';
import DecisionMonitorPanel from '../components/monitor/DecisionMonitorPanel';
import { modelSourceLabel } from '../utils/modelSourceLabel';

interface EntityItem { name: string; tokens: number | null; total_tokens?: number | null; input_tokens?: number | null; output_tokens?: number | null; cache_read_tokens?: number | null; cache_write_tokens?: number | null; calls: number; total_ms: number; sample_count?: number; run_aggregates?: number; unknown_usage?: number; unconfirmed_run_usage?: number; }

const nameMap = (n: string) => {
  const m = n.match(/^[a-z0-9-]+:(角色|模板|参考):(.+)$/i);
  if (m) return `${m[1]}·${m[2]}`;
  return n;
};

export function EntityTable({
  title,
  items,
  color,
  col2 = 'Token 消耗',
  col3 = '调用次数',
  col4 = '平均耗时',
  isHitTable = false,
  serverTotal,
  serverPage,
  onPageChange,
  overallTokens,
  usageColumns = false,
  compact = false,
}: {
  title: string;
  items?: EntityItem[];
  color: string;
  col2?: string;
  col3?: string;
  col4?: string;
  isHitTable?: boolean;
  serverTotal?: number;
  serverPage?: number;
  onPageChange?: (page: number) => void;
  overallTokens?: number | null;
  usageColumns?: boolean;
  compact?: boolean;
}) {
  const uiText = useTranslation();
  const list = items || [];
  const [page, setPage] = useState(0);
  const itemCount = serverTotal ?? list.length;
  const pageCount = Math.max(1, Math.ceil(itemCount / 10));
  const currentPage = Math.min(serverPage ?? page, pageCount - 1);
  const totalTokens = overallTokens === undefined ? (list.some(i => i.tokens != null) ? list.reduce((s, i) => s + (i.tokens || 0), 0) : null) : overallTokens;
  const changePage = onPageChange || setPage;
  return (
    <div className="card card-pad">
      <div className="section-header" style={{ marginBottom: 8 }}>
        <span className="section-title" style={{ color }}>{title}</span>
        <span className="pill pill-neutral mono">{itemCount} 项 · {amount(totalTokens)}</span>
      </div>
      <div className="table-wrap">
        <table className="clean-table">
          <thead>
            <tr>
              <th style={{ minWidth: 150 }}>{uiText('名称', 'Name')}</th>
              {usageColumns && <><th style={{ textAlign: 'right' }}>{uiText('输入 Token', 'Input tokens')}</th><th style={{ textAlign: 'right' }}>{uiText('输出 Token', 'Output tokens')}</th>{!compact && <th style={{ textAlign: 'right' }}>{uiText('缓存读 / 写 Token', 'Cache read / write tokens')}</th>}</>}
              <th style={{ textAlign: 'right' }}>{col2}</th>
              {!compact && <><th style={{ textAlign: 'right' }}>{col3}</th><th style={{ textAlign: 'right' }}>{col4}</th></>}
            </tr>
          </thead>
          <tbody>
            {list.length === 0 && (
              <tr><td colSpan={usageColumns ? 7 : 4} className="muted" style={{ textAlign: 'center', padding: 18 }}>{uiText('暂无数据', 'No data')}</td></tr>
            )}
            {(onPageChange ? list : list.slice(currentPage * 10, currentPage * 10 + 10)).map((item, i) => {
              const pct = Math.min(100, Math.round(((item.tokens || 0) / Math.max(1, totalTokens ?? 0)) * 100));
              const col4Val = isHitTable
                ? `${Math.round((item.calls / Math.max(1, item.tokens || 0)) * 1000) / 10}%`
                : `${(item.total_ms / Math.max(1, item.sample_count ?? item.calls) / 1000).toFixed(2)}s`;
              return (
                <tr key={`${item.name}-${i}`}>
                  <td style={{ fontWeight: 500, minWidth: 150 }}>{nameMap(item.name)}
                    {!compact && !!item.run_aggregates && <div className="muted" style={{ fontSize: 11 }}>含 {item.run_aggregates} 次运行汇总</div>}
                    {!compact && !!item.unknown_usage && <div className="muted" style={{ fontSize: 11 }}>{item.unknown_usage} 条用量未上报</div>}
                    {!compact && !!item.unconfirmed_run_usage && <div className="muted" style={{ fontSize: 11 }}>{item.unconfirmed_run_usage} 条历史运行上报范围未确认</div>}
                  </td>
                  {usageColumns && <><td className="mono" style={{ textAlign: 'right' }}>{amount(item.input_tokens)}</td><td className="mono" style={{ textAlign: 'right' }}>{amount(item.output_tokens)}</td>{!compact && <td className="mono" style={{ textAlign: 'right' }}>{amount(item.cache_read_tokens)} / {amount(item.cache_write_tokens)}</td>}</>}
                  <td className="mono" style={{ textAlign: 'right', minWidth: 120 }}>
                    <div className="progress-track" style={{ height: 4, marginBottom: 3 }}>
                      <div className="progress-fill" style={{ width: `${pct}%`, background: color }} />
                    </div>
                    {amount(item.tokens)}
                  </td>
                  {!compact && <><td className="mono" style={{ textAlign: 'right' }}>{item.calls}</td><td className="mono muted" style={{ textAlign: 'right' }}>{col4Val}</td></>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="monitor-pagination">
        <button aria-label={`${title} 上一页`} disabled={currentPage === 0} onClick={() => changePage(currentPage - 1)}>{uiText('上一页', 'Previous')}</button>
        <span>{uiText('共', 'Total')} {itemCount} 项 · {currentPage + 1} / {pageCount}</span>
        <button aria-label={`${title} 下一页`} disabled={currentPage + 1 >= pageCount} onClick={() => changePage(currentPage + 1)}>{uiText('下一页', 'Next')}</button>
      </div>
    </div>
  );
}

export function ServerRanking(props: { dimension: string; title: string; color: string; rows?: any[]; filters?: string; refresh?: number; hits?: boolean; compact?: boolean }) {
  return <ScopedServerRanking key={`${props.dimension}:${props.filters || ''}`} {...props} />;
}

function ScopedServerRanking({ dimension, title, color, rows, filters = '', refresh = 0, hits = false, compact = false }:
  { dimension: string; title: string; color: string; rows?: any[]; filters?: string; refresh?: number; hits?: boolean; compact?: boolean }) {
  const [page, setPage] = useState(0);
  const [remote, setData] = useState<any>(null);
  const [error, setError] = useState('');
  useEffect(() => { setPage(0); }, [filters, dimension]);
  useEffect(() => {
    if (rows) return;
    let active = true; setError(''); setData(null);
    safeFetch(`/api/observability/rankings?dimension=${dimension}&limit=10&offset=${page * 10}${filters}`).then(result => {
      if (!active) return;
      if (!result.ok) throw new Error(result.error || '读取排行失败');
      setData(result.data);
    }).catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [dimension, page, filters, refresh, rows]);
  const data = rows ? {
    items: rows.slice(page * 10, page * 10 + 10), total: rows.length,
    total_tokens: rows.length && rows.every(row => row.total_tokens == null) ? null :
      rows.reduce((sum, row) => sum + (row.total_tokens ?? 0), 0),
    total_calls: rows.reduce((sum, row) => sum + row.calls, 0),
  } : remote;
  const items = (data?.items || []).map((item: any) => dimension !== 'tools' ? { ...item, tokens: 'total_tokens' in item ? item.total_tokens : item.tokens } : {
    ...item, sample_count: item.calls, tokens: item.calls, calls: hits ? item.successes : item.errors,
  });
  return <div>{error && <div role="alert">{error}</div>}<EntityTable title={title} color={color} items={items}
    serverTotal={data?.total || 0} serverPage={page} onPageChange={setPage}
    overallTokens={dimension === 'tools' ? data?.total_calls || 0 : data?.total_tokens ?? null}
    usageColumns={dimension !== 'tools'}
    compact={compact}
    col2={dimension === 'tools' ? '调用次数' : compact ? '总 Token' : 'Token 消耗'} col3={dimension === 'tools' ? hits ? '成功数' : '失败数' : '计量记录'}
    col4={hits ? '成功率' : '平均耗时'} isHitTable={hits} />
    {dimension === 'tools' && !hits && <p className="muted" style={{ fontSize: 12 }}>工具 Token 未单独计量；此处按真实调用次数和失败次数统计。</p>}
    {dimension === 'models' && <p className="muted" style={{ fontSize: 12 }}>模型来源区分请求配置与运行时上报；请求值不代表运行时确认，可在审计和调用链中核对。</p>}</div>;
}

type MonitorTab = 'overview' | 'usage' | 'traces' | 'audit' | 'budgets' | 'decisions';
const amount = (value: number | null | undefined) => value == null ? '未上报' : value.toLocaleString();
const shortTime = (value: string) => new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
const entityLabels: Record<string, string> = { agent: 'Agent', project: '项目', task: '任务', conversation: '会话', group: '群聊', runtime: '运行时', system: '系统' };

function useMonitorRead(url: string, refresh: number) {
  const [result, setResult] = useState<{ url: string; data?: any; loading: boolean; error?: string }>();
  useEffect(() => {
    let active = true;
    let pending: AbortController | undefined;
    const load = async () => {
      if (pending || document.hidden) return;
      const ctrl = new AbortController();
      pending = ctrl;
      setResult(old => ({ url, data: old?.url === url ? old.data : undefined, loading: true }));
      const timer = window.setTimeout(() => ctrl.abort(), 15000);
      try {
        const response = await safeFetch(url, { signal: ctrl.signal, cache: 'no-store' });
        if (!response.ok) throw new Error(response.error || '读取监控失败');
        if (active) setResult({ url, data: response.data, loading: false });
      } catch (e) {
        if (active) setResult({ url, loading: false, error: e instanceof Error ? e.message : '监控读取失败' });
      } finally {
        clearTimeout(timer);
        pending = undefined;
      }
    };
    queueMicrotask(() => { if (active) void load(); });
    const timer = window.setInterval(load, 30000);
    document.addEventListener('visibilitychange', load);
    return () => {
      active = false;
      pending?.abort();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', load);
    };
  }, [url, refresh]);
  return result?.url === url ? result : { loading: true, data: undefined, error: '' };
}

export default function MonitoringDashboard({ onOpenTask, onOpenConversation }:
  { onOpenTask?: (id: number) => void; onOpenConversation?: (id: number) => void } = {}) {
  const uiText = useTranslation();
  const [tab, setTab] = useState<MonitorTab>('overview');
  const [dimension, setDimension] = useState('agents');
  const [filters, setFilters] = useState<MonitorFilterValue>({ minutes: 1440 });
  const [sessionPage, setSessionPage] = useState(0);
  const [status, setStatus] = useState('all');
  const [refresh, setRefresh] = useState(0);
  const [selectedTrace, setSelectedTrace] = useState<string | null>(null);
  const query = `&minutes=${filters.minutes}${filters.projectId ? `&project_id=${filters.projectId}` : ''}${filters.agentId ? `&agent_id=${filters.agentId}` : ''}${filters.taskId ? `&task_id=${filters.taskId}` : ''}`;
  useEffect(() => { setSessionPage(0); }, [query, status]);
  const summary = useMonitorRead(`/api/observability/summary?${query.slice(1)}`, refresh);
  const audit = useMonitorRead(`/api/observability/sessions?limit=20&offset=${sessionPage * 20}${query}${status !== 'all' ? '&status=' + status : ''}`, refresh);
  const live = summary.data;
  const sessions: any[] = audit.data?.sessions || [];
  const sessionTotal = audit.data?.total || 0;
  const loading = summary.loading || audit.loading;
  const error = summary.error || audit.error;
  const series = (live?.series || []).map((row: any) => ({ ...row, time: shortTime(row.timestamp), success_rate: row.records ? +(row.successes / row.records * 100).toFixed(1) : null }));
  const tools = live?.tools || [];
  const toolCalls = live ? tools.reduce((sum: number, item: any) => sum + item.calls, 0) : null;
  const failureRate = live?.failure_rate == null ? '—' : `${(live.failure_rate * 100).toFixed(1)}`;
  const metrics = [
    { label: '已记录 Token', value: amount(live?.total_tokens), unit: 'tokens', icon: Database, sub: `${live?.unknown_usage ?? '—'} 条记录未上报总用量` },
    { label: '模型调用', value: amount(live?.model_calls), unit: '次', icon: Box, sub: `另有 ${live?.run_aggregates ?? '—'} 条运行汇总` },
    { label: '工具调用', value: amount(toolCalls), unit: '次', icon: Wrench, sub: '按真实工具调用记录统计' },
    { label: '失败率', value: failureRate, unit: '%', icon: CircleAlert, sub: `模型 / 运行计量记录 · ${live?.failure_count ?? '—'} 次失败` },
  ];
  const openTrace = (id: string) => { setSelectedTrace(id); setTab('traces'); };
  const auditTable = (compact = false) => <div className="table-wrap"><table className="clean-table"><thead><tr>
    <th>{uiText('发生时间', 'Timestamp')}</th><th>{compact ? '项目 / 任务' : '模型 / 记录类型'}</th><th>{compact ? '异常原因' : '归属对象'}</th>
    {!compact && <><th>{uiText('原会话 / 链路', 'Original session / trace')}</th><th style={{ textAlign: 'right' }}>{uiText('总 Token', 'Total tokens')}</th><th style={{ textAlign: 'right' }}>{uiText('耗时 (ms)', 'Duration (ms)')}</th></>}<th>{uiText('状态', 'Status')}</th>
  </tr></thead><tbody>{sessions.filter(item => !compact || item.status === 'error' || item.attempt > 0).slice(0, compact ? 5 : 20).map(item => <tr key={item.id}>
    <td className="mono muted">{item.timestamp ? shortTime(item.timestamp) : uiText('未上报', 'Not reported')}</td>
    <td>{compact ? (item.task_id ? <button className="btn btn-ghost btn-sm" onClick={() => onOpenTask?.(item.task_id)}>{uiText('任务 #', 'Task #')}{item.task_id}</button> : item.project_id ? `项目 #${item.project_id}` : '未关联项目') : <>{item.model_name || '未上报模型'}<div className="muted">{item.event_kind === 'run' ? '运行汇总' : '模型调用'}{item.model_name ? ' · ' + modelSourceLabel(item.model_source) : ''}</div></>}</td>
    <td>{compact ? item.error_code || (item.attempt ? `第 ${item.attempt + 1} 次尝试` : '未上报错误分类') : `${entityLabels[item.entity_type] || item.entity_type || '未关联'} ${item.entity_id != null ? `#${item.entity_id}` : ''}`}</td>
    {!compact && <><td><div className="monitor-audit-links">{item.conversation_id && <button className="btn btn-ghost btn-sm" onClick={() => onOpenConversation?.(item.conversation_id)}>{uiText('会话 #', 'Session #')}{item.conversation_id}</button>}{item.task_id && <button className="btn btn-ghost btn-sm" onClick={() => onOpenTask?.(item.task_id)}>{uiText('任务 #', 'Task #')}{item.task_id}</button>}{item.trace_id && <button className="btn btn-ghost btn-sm" onClick={() => openTrace(item.trace_id)}>查看调用链</button>}</div></td>
      <td className="mono" style={{ textAlign: 'right' }}>{amount(item.total_tokens)}</td><td className="mono" style={{ textAlign: 'right' }}>{amount(item.duration_ms)}</td></>}
    <td><span className={`pill ${item.status === 'success' ? 'pill-success' : item.status === 'error' ? 'pill-danger' : 'pill-neutral'}`}>{({ success: '成功', error: '失败', cancelled: '已取消' } as Record<string, string>)[item.status] || item.status}</span></td>
  </tr>)}{!sessions.some(item => !compact || item.status === 'error' || item.attempt > 0) && <tr><td colSpan={compact ? 4 : 7} className="muted" style={{ padding: 28, textAlign: 'center' }}>{audit.loading ? '正在读取…' : compact ? '最近20条记录中暂无异常或重试' : '当前筛选范围暂无会话计量'}</td></tr>}</tbody></table></div>;
  return <div className="monitor-workspace">
    <div className="section-header"><div className="monitor-tabs" role="tablist" aria-label="监控页面">
      {([['overview', '总览'], ['usage', '用量分析'], ['traces', '调用链'], ['decisions', '决策模型'], ['audit', '会话审计'], ['budgets', '执行预算']] as const).map(([key, title]) => <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{title}</button>)}
    </div><button className="btn btn-ghost btn-sm" disabled={loading} onClick={() => setRefresh(value => value + 1)}>{loading ? <span className="af-busy-label" role="status">{live || sessions.length ? uiText('刷新中…', 'Refreshing…') : uiText('加载中…', 'Loading…')}</span> : <><RefreshCw size={14}/>刷新指标</>}</button></div>
    {tab !== 'budgets' && <MonitorFilters value={filters} onChange={next => { setFilters(next); setSelectedTrace(null); }}/>}
    {tab === 'budgets' && <TokenBudgetPanel refresh={refresh}/>}
    {tab === 'decisions' && <DecisionMonitorPanel filters={query} refresh={refresh} onOpenTrace={openTrace} onOpenTask={onOpenTask} onOpenConversation={onOpenConversation}/>}
    {error && <div role="alert">{error}</div>}
    {tab === 'overview' && <>
      <div className="monitor-metrics">{metrics.map(({ icon: Icon, ...metric }) => <div className="monitor-metric" key={metric.label}><span>{metric.label}</span><Icon size={32}/><strong>{metric.value}<small>{metric.unit}</small></strong><p>{metric.sub}</p></div>)}</div>
      <div className="monitor-chart-grid"><section className="monitor-panel"><h3>{uiText('Token 用量（tokens）', 'Token usage')}</h3><div className="monitor-legend"><span><i/>{uiText('输入 Token', 'Input tokens')}</span><span><i className="light"/>{uiText('输出 Token', 'Output tokens')}</span></div>
        {series.length ? <ResponsiveContainer width="100%" height={190}><AreaChart data={series} margin={{ left: 0, right: 12, top: 8, bottom: 0 }}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="time" tick={{ fontSize: 12 }} minTickGap={40}/><YAxis tick={{ fontSize: 12 }}/><Tooltip formatter={(value: any, name: any) => [`${amount(value)} tokens`, name === 'input_tokens' ? '输入 Token' : '输出 Token']}/><Area type="monotone" dataKey="input_tokens" stroke="#315cfd" fill="#315cfd" fillOpacity={.09} connectNulls={false}/><Area type="monotone" dataKey="output_tokens" stroke="#8faaff" fill="#8faaff" fillOpacity={.04} connectNulls={false}/></AreaChart></ResponsiveContainer> : <div className="monitor-empty">{summary.loading ? '正在读取趋势…' : '当前范围暂无可绘制的真实用量'}</div>}
        <p className="muted" style={{ fontSize: 11 }}>按 {live?.bucket_minutes ?? '—'} 分钟聚合；缺失上报不填零，缓存不重复累加。</p></section>
        <section className="monitor-panel"><h3>{uiText('调用成功率（%）', 'Success rate (%)')}</h3>{series.length ? <ResponsiveContainer width="100%" height={190}><LineChart data={series} margin={{ left: 0, right: 15, top: 8, bottom: 0 }}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="time" tick={{ fontSize: 12 }} minTickGap={55}/><YAxis domain={[0, 100]} tick={{ fontSize: 12 }}/><Tooltip formatter={(value: any) => [`${value}%`, '成功率']}/><Line type="monotone" dataKey="success_rate" stroke="#315cfd" dot={{ r: 2 }} connectNulls={false}/></LineChart></ResponsiveContainer> : <div className="monitor-empty">暂无可绘制记录</div>}<p className="muted" style={{ fontSize: 11 }}>模型调用与运行汇总记录；取消不计作成功。</p></section></div>
      <div className="monitor-bottom-grid"><section className="monitor-panel"><ServerRanking rows={live?.projects ?? []} dimension="projects" title="按项目用量" compact color="#315cfd" filters={query} refresh={refresh}/></section>
        <section className="monitor-panel"><div className="section-header"><h3>{uiText('异常与重试', 'Errors and retries')}</h3><button className="btn btn-ghost btn-sm" onClick={() => { setStatus('error'); setTab('audit'); }}>查看失败记录</button></div>{auditTable(true)}</section></div>
    </>}
    {tab === 'usage' && <><div className="monitor-usage-tabs" role="tablist" aria-label="用量维度">{[['agents', 'Agent 消耗排行'], ['projects', '项目消耗排行'], ['models', '模型消耗统计'], ['tools', '工具调用统计']].map(([key, title]) => <button key={key} role="tab" aria-selected={dimension === key} onClick={() => setDimension(key)}>{title}</button>)}</div><section className="monitor-panel"><ServerRanking rows={live?.[dimension] ?? []} dimension={dimension} title={{ agents: 'Agent 消耗排行', projects: '项目消耗排行', models: '模型消耗统计', tools: '工具调用统计' }[dimension] || ''} color="#315cfd" filters={query} refresh={refresh}/></section></>}
    {tab === 'traces' && <TraceExplorer {...filters} hideFilters initialTraceId={selectedTrace} onOpenTask={onOpenTask} onOpenConversation={onOpenConversation}/>}
    {tab === 'audit' && <section className="monitor-panel"><div className="section-header"><h3>{uiText('最近会话审计日志 ·', 'Recent session audit log ·')} {sessionTotal} {uiText('条', 'records')}</h3><select className="input" aria-label="会话状态筛选" value={status} onChange={event => setStatus(event.target.value)}><option value="all">{uiText('全部状态', 'All statuses')}</option><option value="success">成功</option><option value="error">{uiText('失败', 'Failed')}</option><option value="cancelled">已取消</option></select></div>{auditTable()}<div className="monitor-pagination"><span>{uiText('共', 'Total')} {sessionTotal} 条 · 第 {sessionPage + 1} / {Math.max(1, Math.ceil(sessionTotal / 20))} {uiText('页', 'pages')}</span><div><button disabled={!sessionPage} onClick={() => setSessionPage(page => page - 1)}>{uiText('上一页', 'Previous')}</button> <button disabled={(sessionPage + 1) * 20 >= sessionTotal} onClick={() => setSessionPage(page => page + 1)}>{uiText('下一页', 'Next')}</button></div></div></section>}
    <div className="monitor-coverage"><Info size={15}/><span>仅统计当前有权访问的真实回执。Token、调用次数、耗时分别计量；{live?.unknown_usage ?? '—'} 条总用量未上报，{live?.unconfirmed_run_usage ?? '—'} 条历史运行上报范围未确认，不能据此认定完整消耗；缓存不重复累加。每30秒刷新。</span></div>
  </div>;
}


