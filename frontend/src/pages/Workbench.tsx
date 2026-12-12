import FlowWave from '../components/ui/FlowWave';
/**
 * 工作台 · 变更总览（原型 `.specs/product-design/prototype/workbench.html` + 6 个变更详情变体）。
 *
 * 结构对齐原型：工具条 → 4 张统计卡（.grid.g4 > .stat）→ 五句主线 pill → 进行中的变更（.grid.g3 > .panel）
 *             → 全部变更（table.tbl.compact + 分页）→ 变更详情整页模式（.detail-top / .detail-body）。
 * 数据源：`GET /api/changes`（stores/changes）+ `GET /api/control-plane/probes`（Agent 在线）。
 * 后端未提供的字段显式标注，不留假数据：本周完成需要归档时间、新建变更需要创建端点。
 */
import { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, ArrowLeft, ArrowRight, Bot, FolderKanban, GitBranch, ListTodo, Pin, RefreshCw, ShieldCheck, Sparkles, CheckCircle2 } from 'lucide-react';
import { filteredChanges, useChanges, type ChangeItem } from '../stores/changes';
import { dedupedFetch, invalidateCache, safeFetch } from '../utils/requestDedup';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import { STATUS_LABEL as TASK_STATUS_LABEL, useCollab } from '../stores/collab';

interface RequirementSubtaskDraft {
  title: string;
  stage: number;
  priority_level: string;
}

interface RequirementSpecItem {
  id: number;
  title: string;
  raw_input: string;
  summary: string;
  subtasks: RequirementSubtaskDraft[];
  status: 'draft' | 'dispatched';
  project_id: number | null;
  root_work_item_id: number | null;
  created_at: string | null;
}

interface PendingApprovalSummary {
  id: number;
  agent_id: number;
  task_id: string | null;
  status: string;
  form_data: Record<string, any> | null;
  created_at: string;
}

interface PinnedTaskSummary {
  id: number;
  identifier: string;
  title: string;
  status: string;
}

const STATUS_LABEL: Record<string, string> = {
  all: '全部状态', active: '进行中', interrupted: '中断', blocked: '阻塞', done: '已完成',
};
const PILLS = ['任务 · 项目组织', '触发 · 产生一条运行', '运行 · 落在某台机器', '沉淀 · Skill 与小队', '通知 · 进收件箱'];
const PAGE_SIZE = 8;

function relTime(iso?: string): string {
  if (!iso) return '未知';
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return iso;
  const mins = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (mins < 1) return '刚刚';
  if (mins < 60) return `${mins} 分钟前`;
  if (mins < 1440) return `${Math.round(mins / 60)} 小时前`;
  return `${Math.round(mins / 1440)} 天前`;
}

function ChangeOverview() {
  const { changes, summary, loading, error, filter, fetchChanges, setFilter } = useChanges();
  const [selected, setSelected] = useState<ChangeItem | null>(null);
  const [page, setPage] = useState(0);
  const [agents, setAgents] = useState<{ total: number; healthy: number } | null>(null);

  useEffect(() => { fetchChanges(); }, [fetchChanges]);
  useEffect(() => {
    safeFetch('/api/control-plane/probes').then(r => {
      if (!r.ok || !Array.isArray(r.data)) { setAgents(null); return; }
      setAgents({ total: r.data.length, healthy: r.data.filter((a: any) => a.status === 'healthy').length });
    });
  }, []);

  const rows = useMemo(
    () => filteredChanges(changes, filter)
      .slice()
      .sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || ''))),
    [changes, filter],
  );
  const phases = useMemo(() => Array.from(new Set(changes.map(c => c.phase))), [changes]);
  const activeRows = useMemo(() => rows.filter(c => c.phase !== '7-integration' && c.status !== 'done'), [rows]);
  const pageRows = rows.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const weekUpdated = changes.filter(c => c.updated_at && Date.now() - Date.parse(c.updated_at) < 7 * 86400000).length;

  useEffect(() => { setPage(0); }, [filter.q, filter.status, filter.phase]);

  if (selected) return <ChangeDetail change={selected} onBack={() => setSelected(null)} />;

  return (
    <div className="page">
      {/* 工具条：项目切换 / 刷新 / 新建（后端未提供创建端点 → 置灰并说明） */}
      <div className="toolbar">
        <span className="chip mono">agentflow ▾</span>
        <span className="tiny dim">切项目</span>
        <button className="btn btn-sm" onClick={() => fetchChanges()} disabled={loading}>
          <RefreshCw size={13} /> {loading ? '刷新中…' : '刷新'}
        </button>
        <button className="btn btn-sm btn-primary" disabled title="暂不支持新建变更">+ 新建变更</button>
        <span className="chip mono" style={{ marginLeft: 'auto' }}>{rows.length} / {changes.length} 个变更</span>
      </div>

      {/* 4 张统计卡 */}
      <div className="grid g4" aria-label="工作台指标">
        <div className="stat">
          <div className="stat-label">进行中</div>
          <div className="stat-value">{summary?.active_changes ?? activeRows.length}</div>
          <div className="stat-sub">阶段 ≠ 7-integration 且未归档</div>
        </div>
        <div className="stat">
          <div className="stat-label">阻塞</div>
          <div className="stat-value" style={{ color: (summary?.blocked ?? 0) > 0 ? 'var(--orange)' : undefined }}>
            {summary?.blocked ?? changes.filter(c => c.status === 'blocked').length}
          </div>
          <div className="stat-sub">需人工介入</div>
        </div>
        <div className="stat">
          <div className="stat-label">近 7 天更新</div>
          <div className="stat-value">{weekUpdated}</div>
          <div className="stat-sub">本周完成暂不支持统计</div>
        </div>
        <div className="stat">
          <div className="stat-label">Agent 在线</div>
          <div className="stat-value">{agents ? `${agents.healthy}/${agents.total}` : '—'}</div>
          <div className="stat-sub">{agents ? `${agents.total - agents.healthy} 个非 healthy` : '暂无探针数据'}</div>
        </div>
      </div>

      {/* 五句主线（原型为纯导航 pill，不含数据） */}
      <div className="panel tight">
        <div className="panel-head">
          <span className="h2p" style={{ margin: 0 }}>五句主线</span>
          <span className="tiny dim">导航</span>
        </div>
        <div className="flow">
          {PILLS.map(p => <span key={p} className="pill">{p}</span>)}
        </div>
      </div>

      {/* 筛选 */}
      <div className="toolbar">
        <input aria-label="搜索变更" placeholder="搜索 Change ID" value={filter.q}
               onChange={e => setFilter({ q: e.target.value })} style={{ minWidth: 200 }} />
        <select aria-label="按状态筛选" value={filter.status} onChange={e => setFilter({ status: e.target.value })}>
          {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select aria-label="按阶段筛选" value={filter.phase} onChange={e => setFilter({ phase: e.target.value })}>
          <option value="all">全部阶段</option>
          {phases.map(ph => <option key={ph} value={ph}>{ph}</option>)}
        </select>
      </div>

      {loading && changes.length === 0 ? (
        <p className="tiny dim" aria-live="polite">加载中…</p>
      ) : error ? (
        <div className="callout bad" role="alert">
          <AlertTriangle size={14} /> 加载失败：{error}
          <button className="btn btn-ghost btn-sm" style={{ marginLeft: 10 }} onClick={() => fetchChanges()}>重试</button>
        </div>
      ) : rows.length === 0 ? (
        <div className="empty" role="status">
          暂无变更 · 在 <span className="mono">.specs/</span> 下新建一个 Change 即可开始（扫描有 5 秒缓存）
        </div>
      ) : (
        <>
          {/* 进行中的变更：3 列面板 */}
          <div className="section-title">
            进行中的变更 <span className="chip">{activeRows.length}</span>
            <span className="tiny dim" style={{ marginLeft: 'auto' }}>点击查看变更详情</span>
          </div>
          <div className="grid g3">
            {activeRows.slice(0, 3).map(c => (
              <div key={c.id} className="panel">
                <div className="panel-head">
                  <button className="mono" onClick={() => setSelected(c)}
                          style={{ background: 'none', border: 0, padding: 0, cursor: 'pointer', fontWeight: 600, color: 'var(--text)' }}>
                    {c.id}
                  </button>
                  <span className={`chip ${c.status === 'blocked' ? 'warn' : c.status === 'interrupted' ? 'bad' : 'info'}`}>
                    {c.phase_name}
                  </span>
                </div>
                <p className="small muted" style={{ margin: '0 0 8px', minHeight: 34 }}>{c.title}</p>
                <div className="progress"><div className="progress-fill" style={{ width: `${c.progress_pct}%`, background: c.status === 'blocked' ? 'var(--orange)' : 'var(--blue)' }} /></div>
                <p className="tiny dim" style={{ margin: '6px 0' }}>
                  <span className="mono">{c.progress}</span> 任务完成 · 更新于 {relTime(c.updated_at)}
                </p>
                <div className="toolbar">
                  <button className="btn btn-sm btn-primary" disabled title="暂不支持推进阶段">进入下一阶段 ▸</button>
                  <button className="btn btn-sm btn-ghost" onClick={() => setSelected(c)}>详情</button>
                </div>
                <p className="tiny" style={{ margin: '6px 0 0' }}>{c.next_action}</p>
              </div>
            ))}
          </div>

          {/* 全部变更：紧凑表格 + 分页 */}
          <div className="section-title">全部变更</div>
          <div className="panel tight" style={{ padding: 0, overflow: 'hidden' }}>
            <table className="tbl compact">
              <thead>
                <tr>
                  <th className="mono">Change ID</th><th>标题</th><th>阶段</th><th>任务进度</th><th>风险</th><th>更新时间</th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map(c => (
                  <tr key={c.id} onClick={() => setSelected(c)} style={{ cursor: 'pointer' }}>
                    <td className="mono">{c.id}</td>
                    <td>{c.title}</td>
                    <td><span className="chip">{c.phase_name}</span></td>
                    <td><span className="mono">{c.progress}</span></td>
                    <td>{c.risk_count > 0 ? <span className="chip warn">{c.risk_count}</span> : <span className="dim">—</span>}</td>
                    <td className="mono">{relTime(c.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="toolbar">
            <span className="tiny dim">
              另有 {Math.max(0, rows.length - (page + 1) * PAGE_SIZE)} 个变更（分页）· 第 {page + 1}/{pages} 页
            </span>
            <button className="btn btn-sm" style={{ marginLeft: 'auto' }} disabled={page === 0}
                    onClick={() => setPage(p => Math.max(0, p - 1))}>上一页</button>
            <button className="btn btn-sm" disabled={page >= pages - 1}
                    onClick={() => setPage(p => Math.min(pages - 1, p + 1))}>下一页</button>
          </div>
        </>
      )}
    </div>
  );
}

export default function Workbench({
  onNavigate,
  onOpenProject,
  canMonitor = false,
  onOpenTask,
}: {
  onNavigate?: (id: string) => void;
  onOpenProject?: (id: number) => void;
  canMonitor?: boolean;
  onOpenTask?: (taskId: number) => void;
}) {
  const { projects, fetchProjects, loading: projectsLoading, loadError: projectsError } = useProjects();
  const { agents, fetchAgents, loading: agentsLoading } = useAgents();
  const { tasks, fetchTasks, tasksLoading, tasksError } = useCollab();
  const [showChanges, setShowChanges] = useState(false);

  // 行动优先：待我审批 + 置顶任务 + 数据库需求拆解规格
  const [pendingApprovals, setPendingApprovals] = useState<PendingApprovalSummary[]>([]);
  const [pendingApprovalTotal, setPendingApprovalTotal] = useState(0);
  const [pinnedTasks, setPinnedTasks] = useState<PinnedTaskSummary[]>([]);
  const [specs, setSpecs] = useState<RequirementSpecItem[]>([]);
  const [specOpen, setSpecOpen] = useState(false);
  const [rawRequirement, setRawRequirement] = useState('');
  const [specTitle, setSpecTitle] = useState('');
  const [specProjectId, setSpecProjectId] = useState<string>('');
  const [specBusy, setSpecBusy] = useState(false);
  const [specNotice, setSpecNotice] = useState<string | null>(null);
  const [specError, setSpecError] = useState<string | null>(null);

  const loadActionExtras = async () => {
    const [approvalsRes, pinnedRes, specsRes] = await Promise.all([
      safeFetch('/api/approvals?status=pending&limit=5&offset=0', { cache: 'no-store' }),
      safeFetch('/api/tasks/pinned', { cache: 'no-store' }),
      safeFetch('/api/requirement-specs?limit=6', { cache: 'no-store' }),
    ]);
    if (approvalsRes.ok && Array.isArray(approvalsRes.data?.approvals)) {
      setPendingApprovals(approvalsRes.data.approvals);
      setPendingApprovalTotal(Number(approvalsRes.data.total) || approvalsRes.data.approvals.length);
    }
    if (pinnedRes.ok && Array.isArray(pinnedRes.data?.tasks)) {
      setPinnedTasks(pinnedRes.data.tasks);
    }
    if (specsRes.ok && Array.isArray(specsRes.data?.specs)) {
      setSpecs(specsRes.data.specs);
    }
  };

  useEffect(() => {
    fetchProjects();
    fetchAgents();
    fetchTasks();
    void loadActionExtras();
  }, [fetchProjects, fetchAgents, fetchTasks]);

  const handleCreateSpec = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!rawRequirement.trim()) return;
    setSpecBusy(true);
    setSpecError(null);
    setSpecNotice(null);
    try {
      const res = await dedupedFetch('/api/requirement-specs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: specTitle.trim() || undefined,
          raw_input: rawRequirement.trim(),
          project_id: specProjectId ? Number(specProjectId) : null,
        }),
      });
      invalidateCache();
      const body = await res.json().catch(() => ({}));
      if (!res.ok || !body.spec) {
        setSpecError(body.detail || '需求解析保存失败');
        return;
      }
      setSpecs((prev) => [body.spec as RequirementSpecItem, ...prev.filter((item) => item.id !== body.spec.id)]);
      setRawRequirement('');
      setSpecTitle('');
      setSpecNotice(`已拆解《${body.spec.title}》共 ${body.spec.subtasks?.length || 0} 个阶段子任务，可一键派发进入看板`);
    } catch (err: any) {
      setSpecError(err?.message || '网络请求失败');
    } finally {
      setSpecBusy(false);
    }
  };

  const handleDispatchSpec = async (spec: RequirementSpecItem) => {
    setSpecBusy(true);
    setSpecError(null);
    setSpecNotice(null);
    try {
      const res = await dedupedFetch(`/api/requirement-specs/${spec.id}/dispatch`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project_id: spec.project_id }),
      });
      invalidateCache();
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setSpecError(body.detail || '派发任务失败');
        return;
      }
      if (body.spec) {
        setSpecs((prev) => prev.map((item) => (item.id === spec.id ? (body.spec as RequirementSpecItem) : item)));
      }
      await fetchTasks();
      const rootId = Number(body.root_task?.id || body.spec?.root_work_item_id || 0);
      setSpecNotice(`已派发父任务及 ${(body.child_tasks || []).length} 个子任务`);
      if (rootId > 0 && onOpenTask) {
        onOpenTask(rootId);
      }
    } catch (err: any) {
      setSpecError(err?.message || '派发任务失败');
    } finally {
      setSpecBusy(false);
    }
  };

  const actionableTasks = tasks
    .filter((task) => task.status !== 'done' && task.status !== 'cancelled')
    .slice()
    .sort((a, b) => b.priority - a.priority || b.updated_at.localeCompare(a.updated_at));
  const runningAgents = agents.filter((agent) => agent.status === 'running').length;
  const busy = projectsLoading || agentsLoading || tasksLoading;

  if (showChanges) {
    return (
      <div className="change-overview-shell">
        <div className="toolbar">
          <button type="button" className="btn btn-ghost" onClick={() => setShowChanges(false)}>← 返回工作台</button>
          <span className="grow" />
          <span className="page-note">历史变更</span>
        </div>
        <ChangeOverview />
      </div>
    );
  }

  return (
    <div className="page workbench-page" style={{ gap: 16 }}>
      <div className="workbench-welcome">
        <FlowWave />
        <h2>工作概览</h2>
        <div className="workbench-actions">
          <button type="button" className="btn btn-primary" onClick={() => onNavigate?.('tasks')}>打开任务 <ArrowRight size={15} /></button>
          <button type="button" aria-expanded={specOpen} className="btn" onClick={() => setSpecOpen((v) => !v)}>
            <Sparkles size={14} /> {specOpen ? '收起需求拆解' : '需求拆解派发'}
          </button>
          <button type="button" className="btn" onClick={() => onNavigate?.('orchestration')}><GitBranch size={14} /> 场景</button>
          <button type="button" className="btn" onClick={() => setShowChanges(true)}>打开历史变更</button>
        </div>
      </div>

      {/* 4 张独立 KPI 卡片（严格对齐冻结原型 .grid-4 > .kpi-card） */}
      <div className="grid-4" aria-label="当前工作概况">
        <button type="button" className="kpi-card" onClick={() => onNavigate?.('projects')}>
          <div className="kpi-label"><span>活跃项目</span><FolderKanban /></div>
          <div className="kpi-value">{projectsError || projectsLoading ? '—' : projects.length}</div>
          <ArrowRight size={15} />
        </button>
        <button type="button" className="kpi-card" onClick={() => onNavigate?.('tasks')}>
          <div className="kpi-label"><span>待处理任务</span><ListTodo /></div>
          <div className="kpi-value">{tasksError || tasksLoading ? '—' : actionableTasks.length}</div>
          <ArrowRight size={15} />
        </button>
        <button type="button" className="kpi-card" onClick={() => onNavigate?.('approvals')}>
          <div className="kpi-label"><span>待我审批</span><ShieldCheck /></div>
          <div className="kpi-value" style={{ color: pendingApprovalTotal > 0 ? 'var(--warning)' : 'var(--success)' }}>{pendingApprovalTotal}</div>
          <ArrowRight size={15} />
        </button>
        <button type="button" className="kpi-card" onClick={() => onNavigate?.('agents')}>
          <div className="kpi-label"><span>运行中的 Agent</span><Bot /></div>
          <div className="kpi-value">{runningAgents}<span style={{ fontSize: 13, fontWeight: 500, color: 'var(--text-muted)' }}> / {agents.length}</span></div>
          <ArrowRight size={15} />
        </button>
      </div>

      {/* 主内容双栏（严格对齐冻结原型 .grid-main-side：左栏待我处理+任务，右栏需求拆解与队列） */}
      <div className="grid-main-side">
        {/* 左栏：待我处理（审批 + 置顶 + 待处理任务） */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
          {pendingApprovals.length > 0 && (
            <section className="card" aria-label="待我审批" style={{ overflow: 'hidden' }}>
              <div className="section-header" style={{ padding: '13px 16px 10px', margin: 0, borderBottom: '1px solid var(--border-subtle)' }}>
                <span className="section-title" style={{ margin: 0 }}><ShieldCheck size={14} /> 待我审批</span>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate?.('approvals')}>
                  审批中心 ({pendingApprovalTotal}) <ArrowRight size={13} />
                </button>
              </div>
              {pendingApprovals.slice(0, 4).map((ap) => (
                <div className="action-row" key={ap.id}>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <span className="pill pill-warning">待决 #{ap.id}</span>
                      <strong className="line-clamp-1" style={{ fontSize: 13 }}>
                        {String(ap.form_data?.title || ap.form_data?.action || `Agent #${ap.agent_id} 请求人工裁决`)}
                      </strong>
                    </div>
                  </div>
                  <button type="button" className="btn btn-sm btn-soft" onClick={() => onNavigate?.('approvals')}>去处理</button>
                </div>
              ))}
            </section>
          )}

          {pinnedTasks.length > 0 && (
            <section className="card" aria-label="已置顶任务" style={{ overflow: 'hidden' }}>
              <div className="section-header" style={{ padding: '13px 16px 10px', margin: 0, borderBottom: '1px solid var(--border-subtle)' }}>
                <span className="section-title" style={{ margin: 0 }}><Pin size={14} /> 已置顶任务</span>
                <span className="pill pill-neutral">{pinnedTasks.length}</span>
              </div>
              {pinnedTasks.slice(0, 4).map((t) => (
                <div className="action-row" key={t.id} style={{ cursor: 'pointer' }}
                  onClick={() => (onOpenTask ? onOpenTask(t.id) : onNavigate?.('tasks'))}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, flex: 1 }}>
                    <span className="pill pill-neutral mono">{t.identifier}</span>
                    <strong className="line-clamp-1" style={{ fontSize: 13 }}>{t.title}</strong>
                  </div>
                  <span className="pill pill-accent">{TASK_STATUS_LABEL[t.status as keyof typeof TASK_STATUS_LABEL] || t.status}</span>
                </div>
              ))}
            </section>
          )}

          <section className="card" aria-labelledby="workbench-tasks-title" style={{ overflow: 'hidden' }}>
            <div className="section-header" style={{ padding: '13px 16px 10px', margin: 0, borderBottom: '1px solid var(--border-subtle)' }}>
              <span className="section-title" id="workbench-tasks-title" style={{ margin: 0 }}><ListTodo /> 待处理任务</span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate?.('tasks')}>查看全部 <ArrowRight size={13} /></button>
            </div>
            {tasksError ? <div className="workbench-empty" role="alert">任务读取失败<button className="btn" onClick={() => void fetchTasks()}>重试</button></div> : busy && tasks.length === 0 ? <p className="page-note" style={{ padding: 16 }}>正在读取工作区…</p> : actionableTasks.length === 0 ? (
              <div className="workbench-empty"><ListTodo size={18} /><span>当前没有待处理任务</span><button type="button" className="btn btn-sm" onClick={() => onNavigate?.('tasks')}>进入任务看板</button></div>
            ) : (
              <div>
                {actionableTasks.slice(0, 8).map((task) => (
                  <button
                    type="button"
                    className="workbench-task-row" title={task.title}
                    key={task.id}
                    onClick={() => (onOpenTask ? onOpenTask(task.id) : onNavigate?.('tasks'))}
                  >
                    <span className={`task-priority priority-${task.priority >= 3 ? 'high' : task.priority === 2 ? 'normal' : 'low'}`} aria-hidden="true" />
                    <span className="task-row-title line-clamp-1">{task.title}</span>
                    <span className={`pill ${task.status === 'in_progress' ? 'pill-accent' : task.status === 'in_review' ? 'pill-warning' : 'pill-neutral'}`}>
                      {TASK_STATUS_LABEL[task.status]}
                    </span>
                    <span className="task-row-date">{task.due_date || <ArrowRight size={14} />}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* 右栏：需求队列 + 最近更新的项目 */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
          <section className="card card-pad" aria-label="需求解析与任务拆解" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="section-header" style={{ margin: 0 }}>
              <span className="section-title" style={{ margin: 0 }}>
                <Sparkles size={14} color="var(--ai-accent)" /> 需求队列
              </span>
              <button type="button" className="btn btn-sm btn-soft" onClick={() => setSpecOpen((v) => !v)}>
                {specOpen ? '收起' : '+ 解析新需求'}
              </button>
            </div>

            {specOpen && (
              <form onSubmit={handleCreateSpec} style={{ display: 'grid', gap: 8, padding: 10, borderRadius: 10, background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <input
                    autoFocus aria-label="需求规格标题"
                    onFocus={event => event.currentTarget.form?.scrollIntoView?.({ block: 'nearest' })}
                    value={specTitle}
                    onChange={(e) => setSpecTitle(e.target.value)}
                    placeholder="可选标题（留空自动提炼首行）"
                    style={{ flex: '1 1 160px' }}
                  />
                  <select
                    aria-label="归属项目"
                    value={specProjectId}
                    onChange={(e) => setSpecProjectId(e.target.value)}
                    style={{ minWidth: 130 }}
                  >
                    <option value="">不限定项目</option>
                    {projects.map((p) => (
                      <option key={p.id} value={String(p.id)}>{p.name}</option>
                    ))}
                  </select>
                </div>
                <textarea
                  aria-label="需求描述原文"
                  rows={3}
                  value={rawRequirement}
                  onChange={(e) => setRawRequirement(e.target.value)}
                  placeholder="输入需求，用换行或分号分隔要点"
                />
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <button type="submit" className="btn btn-primary btn-sm" disabled={specBusy || !rawRequirement.trim()}>
                    {specBusy ? '处理中…' : '解析并保存规格'}
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSpecOpen(false)}>收起</button>
                </div>
              </form>
            )}

            {specError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 12 }}>{specError}</div>}
            {specNotice && <div role="status" style={{ color: 'var(--success)', fontSize: 12 }}>{specNotice}</div>}

            {specs.length === 0 ? (
              !specOpen && <button type="button" className="flow-spec-start" onClick={() => setSpecOpen(true)}>
                <Sparkles size={20} /> 输入需求，拆解为任务 <ArrowRight size={15} />
              </button>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {specs.slice(0, 4).map((spec) => (
                  <div key={spec.id} style={{ padding: 10, border: '1px solid var(--border-subtle)', borderRadius: 10, background: 'var(--bg-subtle)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <span className="mono muted" style={{ fontSize: 11.5 }}>SPEC-{spec.id}</span>
                      <span className={`pill ${spec.status === 'dispatched' ? 'pill-success' : 'pill-accent'}`}>
                        {spec.status === 'dispatched' ? '已派发任务' : `草稿 · ${spec.subtasks?.length || 0} 子任务`}
                      </span>
                    </div>
                    <div style={{ fontWeight: 600, fontSize: 13, marginTop: 3 }} className="line-clamp-1">{spec.title}</div>
                    {spec.summary && <details className="spec-summary"><summary>需求摘要</summary>{spec.summary}</details>}
                    <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                      {spec.status === 'dispatched' && spec.root_work_item_id ? (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => (onOpenTask ? onOpenTask(spec.root_work_item_id!) : onNavigate?.('tasks'))}
                        >
                          <CheckCircle2 size={13} /> 查看父任务 #{spec.root_work_item_id}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={specBusy}
                          onClick={() => void handleDispatchSpec(spec)}
                        >
                          一键派发 ({spec.subtasks?.length || 0})
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="workbench-projects-title" style={{ overflow: 'hidden' }}>
            <div className="section-header" style={{ padding: '13px 16px 10px', margin: 0, borderBottom: '1px solid var(--border-subtle)' }}>
              <span className="section-title" id="workbench-projects-title" style={{ margin: 0 }}><FolderKanban /> 最近更新的项目</span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate?.('projects')}>查看全部 <ArrowRight size={13} /></button>
            </div>
            {projectsError ? <div className="workbench-empty" role="alert">项目读取失败<button className="btn" onClick={() => void fetchProjects()}>重试</button></div> : projects.length === 0 ? <p className="page-note" style={{ padding: 14 }}>{projectsLoading ? '正在读取项目…' : '暂无项目'}</p> : (
              <div>
                {[...projects].sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || '')).slice(0, 5).map((project) => {
                  const agent = agents.find((item) => item.id === project.agent_id);
                  return (
                    <button type="button" className="workbench-project-row" key={project.id} title={project.name} onClick={() => onOpenProject ? onOpenProject(project.id) : onNavigate?.('projects')}>
                      <span className="project-row-title line-clamp-1">{project.name}</span>
                      <span className="project-row-relations">
                        {agent ? <><Bot size={13} /> {agent.name}</> : <span className="page-note">未指定</span>}
                      </span>
                      <ArrowRight size={15} />
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </div>

      <section className="flow-path" aria-label="工作路径">
        <strong>工作路径</strong>
        <button type="button" onClick={() => onNavigate?.('agents')}><Bot />配置 Agent</button>
        <ArrowRight />
        <button type="button" onClick={() => onNavigate?.('orchestration')}><GitBranch />创建场景</button>
        <ArrowRight />
        <button type="button" onClick={() => setSpecOpen(true)}><Sparkles />解析并派发任务</button>
        <ArrowRight />
        {canMonitor
          ? <button type="button" onClick={() => onNavigate?.('monitor')}><Activity />查看监控</button>
          : <button type="button" onClick={() => onNavigate?.('tasks')}><ListTodo />跟踪任务</button>}
      </section>
    </div>
  );
}

/** 变更详情：原型 workbench__change-* 的整页只读形态（.detail-top + .detail-body）。 */
function ChangeDetail({ change, onBack }: { change: ChangeItem; onBack: () => void }) {
  return (
    <div className="detail-shell">
      <div className="detail-top">
        <button className="btn btn-sm btn-ghost" onClick={onBack}><ArrowLeft size={13} /> 返回工作台</button>
        <span className="crumb">{change.id} <span className="dim">· {change.title}</span></span>
        <span className="chip mono">{change.progress}</span>
        <span className={`chip ${change.status === 'blocked' ? 'warn' : change.status === 'interrupted' ? 'bad' : 'info'}`}>
          {change.phase_name}
        </span>
      </div>
      <div className="detail-body" aria-label="变更详情">
        <div className="grid g4">
          <div className="stat"><div className="stat-label">进度</div><div className="stat-value">{change.progress_pct}%</div><div className="stat-sub">{change.progress}</div></div>
          <div className="stat"><div className="stat-label">任务</div><div className="stat-value">{change.task_stats.done}/{change.task_stats.total}</div><div className="stat-sub">自动 {change.task_stats.auto} · 人工 {change.task_stats.manual}</div></div>
          <div className="stat"><div className="stat-label">门禁</div><div className="stat-value">{change.gate_stats.passed}/{change.gate_stats.total}</div><div className="stat-sub">待定 {change.gate_stats.pending}</div></div>
          <div className="stat"><div className="stat-label">风险</div><div className="stat-value">{change.risk_count}</div><div className="stat-sub">更新 {relTime(change.updated_at)}</div></div>
        </div>

        <h4 className="blk">下一步</h4>
        <p className="small">下一步：{change.next_action}</p>

        <h4 className="blk">阻塞</h4>
        {change.blockers.length > 0
          ? <ul className="small">{change.blockers.map(b => <li key={b}>{b}</li>)}</ul>
          : <p className="tiny dim">无阻塞项</p>}

        <h4 className="blk">任务构成</h4>
        <dl className="kv">
          <dt>总数</dt><dd>{change.task_stats.total}</dd>
          <dt>已完成 / 进行中 / 阻塞</dt><dd>{change.task_stats.done} / {change.task_stats.in_progress} / {change.task_stats.blocked}</dd>
          <dt>自动 / 人工</dt><dd>{change.task_stats.auto} / {change.task_stats.manual}</dd>
          <dt>阶段</dt><dd>{change.phase}（{change.phase_name}）</dd>
          <dt>优先级</dt><dd>{change.priority}</dd>
        </dl>

        <h4 className="blk">状态变更</h4>
        <p className="tiny dim">阶段推进与回退暂不支持，本页只读。</p>
      </div>
    </div>
  );
}
