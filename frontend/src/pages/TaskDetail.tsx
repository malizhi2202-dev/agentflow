import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, CalendarDays, CheckCircle2, CircleDot, Clock3, ExternalLink, Flag, History, RefreshCw, UserRound } from 'lucide-react';
import { STATUS_LABEL, type TaskStatus } from '../stores/collab';
import { useAgents } from '../stores/agents';

type Task = {
  id: number; title: string; description?: string; project_id?: number | null; status: TaskStatus;
  triage_state?: string; assignee_kind?: string | null; assignee_id?: string | null; priority?: number;
  due_date?: string | null; creator_id?: string; parent_id?: number | null; evidence?: { label?: string; ref?: string }[];
  created_at?: string | null; updated_at?: string | null;
};
type Run = {
  id: number; run_id?: string; agent_id?: number | null; status?: string; summary?: string;
  evidence?: { label?: string; ref?: string }[]; started_at?: string | null; finished_at?: string | null; created_at?: string | null;
};

const dateTime = (value?: string | null) => value ? new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) : '—';
const priorityLabel = (value = 50) => value >= 70 ? '高' : value < 30 ? '低' : '普通';
const runLabels: Record<string, string> = { queued: '排队中', running: '运行中', succeeded: '成功', failed: '失败', success: '成功', error: '失败' };

export default function TaskDetail({ taskId, onBack, onContinueChat }: { taskId: number; onBack: () => void; onContinueChat?: (agentId: number) => void }) {
  const { agents, fetchAgents } = useAgents();
  const [task, setTask] = useState<Task | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [taskResponse, runsResponse] = await Promise.all([
        fetch(`/api/tasks/${taskId}`), fetch(`/api/tasks/${taskId}/runs`),
      ]);
      const taskData = await taskResponse.json();
      const runsData = await runsResponse.json();
      if (!taskResponse.ok) throw new Error(taskData.detail || '任务详情读取失败');
      if (!runsResponse.ok) throw new Error(runsData.detail || '运行记录读取失败');
      setTask(taskData.task || null); setRuns(runsData.runs || []);
    } catch (e: any) { setError(e.message || '任务详情读取失败'); }
    finally { setLoading(false); }
  }, [taskId]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => { if (!agents.length) void fetchAgents(); }, [agents.length, fetchAgents]);

  const chatAgentId = useMemo(() => {
    const fromRun = runs.find((run) => run.agent_id)?.agent_id;
    const assigned = task?.assignee_kind === 'agent' ? Number(task.assignee_id) : null;
    const candidate = assigned || fromRun;
    return candidate && Number.isFinite(candidate) ? Number(candidate) : null;
  }, [runs, task]);

  const status = task ? (STATUS_LABEL[task.status] || task.status) : '';
  return <main className="task-detail-page">
    <header className="task-detail-topbar">
      <button type="button" className="btn task-detail-back" onClick={onBack}><ArrowLeft size={15} />返回</button>
      <span className="task-detail-breadcrumb">任务 <span>/</span> TASK-{taskId}</span>
      <div className="task-detail-top-actions">
        <button type="button" className="btn" onClick={() => void refresh()} disabled={loading}><RefreshCw size={14} />刷新</button>
        {chatAgentId && onContinueChat && <button type="button" className="btn btn-primary" onClick={() => onContinueChat(chatAgentId)}><ExternalLink size={14} />继续对话</button>}
      </div>
    </header>

    {error && <div className="task-detail-error" role="alert">{error}<button className="btn btn-sm" onClick={() => void refresh()}>重试</button></div>}
    {loading && !task ? <div className="task-detail-state"><span className="spinner" />正在加载任务…</div> : task && <div className="task-detail-layout">
      <section className="task-detail-main">
        <div className="task-detail-title-card">
          <div className="task-detail-eyebrow"><span>TASK-{task.id}</span><span className={`project-task-status status-${task.status}`}>{status}</span></div>
          <h1>{task.title}</h1>
          {task.description ? <p className="task-detail-description">{task.description}</p> : <p className="task-detail-description is-empty">暂无任务说明</p>}
          <div className="task-detail-meta"><span><Clock3 size={14} />创建于 {dateTime(task.created_at)}</span><span><Clock3 size={14} />更新于 {dateTime(task.updated_at)}</span></div>
        </div>

        <section className="task-detail-section" aria-labelledby="task-activity-heading">
          <div className="task-detail-section-heading"><div><h2 id="task-activity-heading">执行记录</h2><p>此任务的 Agent 运行历史</p></div><span className="task-run-count">{runs.length}</span></div>
          {loading && task && <div className="task-detail-inline-state"><span className="spinner" />更新记录中…</div>}
          {!loading && runs.length === 0 ? <div className="task-run-empty"><History size={19} /><div><strong>还没有运行记录</strong><span>任务开始执行后，运行状态和结果会显示在这里。</span></div></div> : <ol className="task-run-list">{runs.map((run) => <li className="task-run-item" key={run.id}>
            <span className={`task-run-marker run-${run.status || 'unknown'}`}>{run.status === 'succeeded' || run.status === 'success' ? <CheckCircle2 size={14} /> : run.status === 'running' ? <span className="task-run-pulse" /> : <CircleDot size={14} />}</span>
            <article className="task-run-card">
              <div className="task-run-card-heading"><strong>{runLabels[run.status || ''] || run.status || '运行记录'}</strong><span>#{run.id}{run.run_id ? ` · ${run.run_id}` : ''}</span></div>
              <div className="task-run-time">{dateTime(run.started_at || run.created_at)}{run.finished_at ? ` — ${dateTime(run.finished_at)}` : ''}{run.agent_id ? ` · ${agents.find((agent) => agent.id === run.agent_id)?.name || `Agent ${run.agent_id}`}` : ''}</div>
              {run.summary && <p className="task-run-summary">{run.summary}</p>}
              {!!run.evidence?.length && <div className="task-run-evidence">{run.evidence.map((item, index) => <span key={`${item.ref || item.label}-${index}`}>{item.label || item.ref}</span>)}</div>}
            </article>
          </li>)}</ol>}
        </section>
      </section>

      <aside className="task-detail-sidebar">
        <section className="task-properties-card"><h2>属性</h2>
          <dl className="task-properties-list">
            <div><dt>状态</dt><dd><span className={`project-task-status status-${task.status}`}>{status}</span></dd></div>
            <div><dt>受理</dt><dd><span className={`task-triage-chip ${task.triage_state === 'triaged' ? 'is-triaged' : ''}`}>{task.triage_state === 'triaged' ? '已受理' : '待受理'}</span></dd></div>
            <div><dt>负责人</dt><dd>{task.assignee_id ? <><UserRound size={14} />{task.assignee_kind === 'agent' ? agents.find((agent) => String(agent.id) === String(task.assignee_id))?.name || `Agent ${task.assignee_id}` : `${task.assignee_kind === 'team' ? '团队' : task.assignee_kind === 'squad' ? '小队' : '成员'} ${task.assignee_id}`}</> : <span className="task-property-muted">未指派</span>}</dd></div>
            <div><dt>优先级</dt><dd><Flag size={14} className={`priority-icon priority-${priorityLabel(task.priority).toLowerCase()}`} />{priorityLabel(task.priority)}</dd></div>
            <div><dt>截止日期</dt><dd><CalendarDays size={14} />{task.due_date || '未设置'}</dd></div>
            {task.project_id && <div><dt>项目</dt><dd>项目 #{task.project_id}</dd></div>}
            {task.parent_id && <div><dt>父任务</dt><dd>TASK-{task.parent_id}</dd></div>}
            {task.creator_id && <div><dt>创建人</dt><dd>{task.creator_id}</dd></div>}
          </dl>
        </section>
        {!!task.evidence?.length && <section className="task-properties-card task-evidence-card"><h2>验收依据</h2><ul>{task.evidence.map((item, index) => <li key={`${item.ref || item.label}-${index}`}>{item.label || item.ref}</li>)}</ul></section>}
      </aside>
    </div>}
  </main>;
}
