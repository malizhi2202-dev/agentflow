import { useTranslation } from '../../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Briefcase, RefreshCw } from 'lucide-react';
import { GroupRequestError, groupRequest } from '../../stores/chat';
import { useAuth } from '../../stores/auth';
import type { GroupConversation } from './types';

interface RunNode { id: number; agent_id: number; status: string; reason_code: string | null }
interface WorkRequest { id: number; source_message_id: number; requester_user_id: string;
  status: string; revision: number; nodes: RunNode[] }
interface RouteJob { id: number; source_message_id: number; requester_user_id: string;
  policy_revision: number; status: string; candidate_ids: number[]; reason_code: string; needs_confirmation: boolean }
interface Page<T> { items: T[]; next_before_id?: number | null }
interface Operation { action: 'confirm' | 'cancel'; revision: number; operationId: string; uncertain: boolean }
interface Props { group: GroupConversation; agents: { id: number; name: string }[]; onLocate: (id: number) => void }
const STATUS: Record<string, string> = {
  awaiting_runtime: '等待模型连接', awaiting_material: '等待附件解析', preprocessing: '正在解析附件',
  awaiting_confirmation: '待原作者确认', queued: '已接单 · 排队中', running: 'Agent 正在处理',
  completed: '已回复', done: '已回复', partial: '部分完成', failed: '处理失败', cancelled: '已取消', needs_attention: '需要人工处理',
};
const ROUTE_STATUS: Record<string, string> = {
  queued: '等待路由判断', running: '正在判断意图', awaiting_config: '等待路由配置',
  awaiting_confirmation: '待原作者确认', dispatched: '已交办', no_action: '无需交办', clarify: '需要澄清需求',
  authorization_changed: '授权或配置已变化', interrupted_no_replay: '判断中断，请重新发送', routing_unavailable: '路由服务不可用',
};
const REASON: Record<string, string> = {
  model_connection_required: 'Agent 拥有者还需配置模型连接与群授权',
  runtime_unavailable: 'Agent 当前没有可用的 Hermes 运行时',
  runtime_qualification_required: '运行服务尚未通过资格检查', confirmation_required: '确认后才会交办给以上 Agent',
  attachment_parse_required: '附件已保存，等待受控解析', visual_understanding_required: '图片已保存，视觉理解尚未就绪',
  speech_unqualified: '音频已保存，转写服务尚未就绪', video_understanding_required: '视频已保存，内容分析尚未就绪',
  document_has_no_text: '文档未提取到可用文本', source_or_permission_changed: '来源或权限已变化，请检查后重新发送',
  document_parse_failed: '文档解析失败，请检查文件后重新发送',
};
const CANCELLABLE = new Set(['queued', 'running', 'awaiting_confirmation', 'awaiting_runtime', 'awaiting_material', 'preprocessing', 'needs_attention']);

export default function GroupWorkPanel(props: Props) {
  const userId = useAuth(state => state.currentUser?.id);
  return <WorkPanel key={`${userId}:${props.group.workspace_id}:${props.group.id}`} {...props} userId={userId} />;
}
function WorkPanel({ group, agents, onLocate, userId }: Props & { userId: string | undefined }) {
  const uiText = useTranslation();
  const [items, setItems] = useState<WorkRequest[]>([]);
  const [jobs, setJobs] = useState<RouteJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notices, setNotices] = useState<Record<string, string>>({});
  const [operations, setOperations] = useState<Record<string, Operation>>({});
  const [cancelId, setCancelId] = useState<number | null>(null);
  const [before, setBefore] = useState<{ requests?: number; jobs?: number }>({});
  const [next, setNext] = useState<{ requests?: number | null; jobs?: number | null }>({});
  const pending = useRef<Record<string, Operation>>({});
  const busy = useRef(new Set<string>());
  const generation = useRef(0);
  const lifetime = useRef(0);
  const base = `/api/chat/groups/${group.id}`;
  const publishOperations = () => setOperations({ ...pending.current });
  const mergeRequests = (previous: WorkRequest[], incoming: WorkRequest[]) => incoming.map(item => {
    const old = previous.find(row => row.id === item.id);
    return old && old.revision > item.revision ? old : item;
  });
  const refresh = useCallback(async () => {
    if (busy.current.size) return;
    const current = ++generation.current;
    try {
      const [requests, routes] = await Promise.all([
        groupRequest<Page<WorkRequest>>(`${base}/requests${before.requests ? `?before_id=${before.requests}` : ''}`),
        groupRequest<Page<RouteJob>>(`${base}/routing-jobs${before.jobs ? `?before_id=${before.jobs}` : ''}`),
      ]);
      if (!Array.isArray(requests.items) || !Array.isArray(routes.items)) throw new Error();
      if (current !== generation.current) return;
      setItems(previous => mergeRequests(previous, requests.items)); setJobs(routes.items);
      setNext({ requests: requests.next_before_id, jobs: routes.next_before_id }); setError('');
      for (const [key, operation] of Object.entries(pending.current)) {
        if (!operation.uncertain) continue;
        const [kind, id] = key.split(':');
        const resolved = kind === 'request' ? requests.items.some(row => row.id === Number(id) && row.revision > operation.revision)
          : routes.items.some(row => row.id === Number(id) && row.status !== 'awaiting_confirmation');
        if (resolved) { delete pending.current[key]; setNotices(old => ({ ...old, [key]: '已同步最新状态，请以当前工作记录为准' })); }
      }
      publishOperations();
    } catch {
      if (current !== generation.current) return;
      setItems([]); setJobs([]); setError('工作记录加载失败，请刷新重试');
    } finally { if (current === generation.current) setLoading(false); }
  }, [base, before.requests, before.jobs]);
  useEffect(() => {
    ++lifetime.current; void refresh();
    const timer = setInterval(() => { void refresh(); }, 5000);
    return () => { ++lifetime.current; ++generation.current; clearInterval(timer); };
  }, [refresh]);
  const operate = async (kind: 'request' | 'job', item: WorkRequest | RouteJob, action: 'confirm' | 'cancel', retry = false) => {
    const key = `${kind}:${item.id}`;
    if (item.requester_user_id !== userId || busy.current.has(key) || (pending.current[key] && !retry)) return;
    const operation = retry ? pending.current[key] : { action, revision: 'revision' in item ? item.revision : item.policy_revision,
      operationId: crypto.randomUUID(), uncertain: false };
    if (!operation) return;
    pending.current[key] = { ...operation, uncertain: false }; busy.current.add(key); publishOperations();
    ++generation.current; const activeLifetime = lifetime.current;
    setCancelId(null); setNotices(old => ({ ...old, [key]: '' }));
    try {
      const payload = kind === 'request' ? { revision: operation.revision, operation_id: operation.operationId }
        : { policy_revision: operation.revision };
      const result = await groupRequest<WorkRequest | { request: WorkRequest }>(`${base}/${kind === 'request' ? 'requests' : 'routing-jobs'}/${item.id}/${operation.action}`,
        { method: 'POST', body: JSON.stringify(payload), signal: AbortSignal.timeout(15000) });
      if (activeLifetime !== lifetime.current) return;
      const updated = 'request' in result ? result.request : result;
      setItems(previous => { const found = previous.find(row => row.id === updated.id);
        return found ? previous.map(row => row.id === updated.id && row.revision <= updated.revision ? updated : row) : [updated, ...previous]; });
      if (kind === 'job') setJobs(previous => previous.map(row => row.id === item.id ? { ...row, status: 'dispatched', needs_confirmation: false } : row));
      delete pending.current[key];
    } catch (failure) {
      if (activeLifetime !== lifetime.current) return;
      const status = failure instanceof GroupRequestError ? failure.status : 0;
      if ([401, 403, 404].includes(status)) { setItems([]); setJobs([]); setError('权限或成员资格已变化，请刷新'); delete pending.current[key]; }
      else if (status === 409) { delete pending.current[key]; setNotices(old => ({ ...old, [key]: '工作已变化，请查看最新状态后重新确认' })); }
      else if (status >= 400 && status < 500) { delete pending.current[key]; setNotices(old => ({ ...old, [key]: '操作未被接受，请刷新后检查当前状态' })); }
      else { pending.current[key] = { ...operation, uncertain: true }; setNotices(old => ({ ...old, [key]: '结果未确认，正在同步；重试将沿用同一次操作' })); }
    } finally {
      busy.current.delete(key);
      if (activeLifetime === lifetime.current) { publishOperations(); void refresh(); }
    }
  };
  const agentName = (id: number) => agents.find(agent => agent.id === id)?.name || `Agent #${id}`;
  const controls = (kind: 'request' | 'job', item: WorkRequest | RouteJob) => {
    const key = `${kind}:${item.id}`, operation = operations[key];
    return <>
      {notices[key] && <p role="status" className="group-muted">{notices[key]}</p>}
      <div className="group-work-actions">
        <button className="btn btn-ghost btn-sm" onClick={() => onLocate(item.source_message_id)}>查看原消息</button>
        {item.requester_user_id === userId && (operation ? operation.uncertain
          ? <button className="btn btn-secondary btn-sm" onClick={() => void operate(kind, item, operation.action, true)}>重试同一操作</button>
          : <span role="status" className="group-muted">{uiText('正在提交…', 'Submitting…')}</span>
          : <>
            {item.status === 'awaiting_confirmation' && <button className="btn btn-primary btn-sm" onClick={() => void operate(kind, item, 'confirm')}>{kind === 'job' ? '确认建议' : '确认交办'}</button>}
            {kind === 'request' && CANCELLABLE.has(item.status) && <button className="btn btn-ghost btn-sm" onClick={() => setCancelId(item.id)}>取消工作</button>}
          </>)}
      </div>
      {kind === 'request' && cancelId === item.id && !operation && <div className="group-work-cancel" role="group" aria-label="确认取消工作">
        <p>取消后不再发布后续结果。已完成的工作不会回滚，已发出的模型调用可能仍计费。</p>
        <button className="btn btn-secondary btn-sm" onClick={() => void operate(kind, item, 'cancel')}>确认取消发布</button>
        <button className="btn btn-ghost btn-sm" onClick={() => setCancelId(null)}>继续保留</button>
      </div>}
    </>;
  };
  const pagination = (kind: 'requests' | 'jobs') => <div className="group-work-actions">
    {next[kind] && <button className="btn btn-ghost btn-sm" disabled={Object.values(operations).some(op => !op.uncertain)} onClick={() => { setLoading(true); setBefore(old => ({ ...old, [kind]: next[kind]! })); }}>更早{kind === 'requests' ? uiText('工作', 'Work') : '建议'}</button>}
    {before[kind] && <button className="btn btn-ghost btn-sm" disabled={Object.values(operations).some(op => !op.uncertain)} onClick={() => { setLoading(true); setBefore(old => ({ ...old, [kind]: undefined })); }}>返回最新{kind === 'requests' ? uiText('工作', 'Work') : '建议'}</button>}
  </div>;
  return <section className="group-work-panel" aria-label={uiText('群工作', 'Group tasks')} aria-busy={loading}>
    <div className="group-section-heading"><div><h3><Briefcase size={18} /> {uiText('群工作', 'Group tasks')}</h3>
      <p className="group-muted">查看 Agent 工作与路由建议；待确认项目由原消息作者交办。</p></div>
      <button className="btn btn-ghost btn-sm" onClick={() => void refresh()}><RefreshCw size={14} /> {uiText('刷新', 'Refresh')}</button></div>
    {loading && <p role="status">正在加载群工作…</p>}
    {error && <p role="alert" className="group-error">{error}</p>}
    {!loading && !error && items.length === 0 && jobs.length === 0 && <div className="group-chat-empty"><Briefcase size={30} />
      <h3>{uiText('暂无群工作', 'No group tasks')}</h3><p className="group-muted">点名 Agent 的需求和自动路由建议会显示在这里。</p></div>}
    <div className="group-work-list">{items.map(item => <article key={item.id} className="group-work-card">
      <div className="group-work-card-head"><strong>工作 #{item.id}</strong><span className={`chip ${['done', 'completed'].includes(item.status) ? 'ok' : ['failed', 'needs_attention'].includes(item.status) ? 'warn' : ''}`}>{STATUS[item.status] || '状态待同步'}</span></div>
      <p className="group-muted">发起人 {item.requester_user_id} · 来源消息 #{item.source_message_id} · 修订 {item.revision}</p>
      {item.status === 'cancelled' && <p className="group-muted">已取消发布，调用结果可能不明</p>}
      <ul>{item.nodes.map(node => <li key={node.id}><span>{agentName(node.agent_id)}</span><span className="group-muted">{node.status === 'blocked' ? '等待条件' : STATUS[node.status] || '状态待同步'}</span>
        {node.reason_code && <small className="group-muted">{REASON[node.reason_code] || '运行条件尚未满足'}</small>}</li>)}</ul>
      {controls('request', item)}
    </article>)}</div>{pagination('requests')}
    {jobs.length > 0 && <h3>{uiText('路由建议', 'Routing suggestions')}</h3>}
    <div className="group-work-list">{jobs.map(job => <article key={job.id} className="group-work-card">
      <div className="group-work-card-head"><strong>建议 #{job.id}</strong><span className="chip">{ROUTE_STATUS[job.status] || '状态待同步'}</span></div>
      <p className="group-muted">发起人 {job.requester_user_id} · 来源消息 #{job.source_message_id} · 策略修订 {job.policy_revision}</p>
      <p>{job.candidate_ids.length ? job.candidate_ids.map(agentName).join('、') : '尚无可交办候选'}</p>
      {job.needs_confirmation && <p className="group-muted">确认后交办给以上 Agent；不会自动更换目标。</p>}
      {controls('job', job)}
    </article>)}</div>{pagination('jobs')}
  </section>;
}
