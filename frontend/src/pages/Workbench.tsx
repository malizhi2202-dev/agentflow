/**
 * 工作台 · 变更总览（原型 `.specs/product-design/prototype/workbench.html` + 6 个变更详情变体）。
 *
 * 结构对齐原型：工具条 → 4 张统计卡（.grid.g4 > .stat）→ 五句主线 pill → 进行中的变更（.grid.g3 > .panel）
 *             → 全部变更（table.tbl.compact + 分页）→ 变更详情整页模式（.detail-top / .detail-body）。
 * 数据源：`GET /api/changes`（stores/changes）+ `GET /api/control-plane/probes`（Agent 在线）。
 * 后端未提供的字段显式标注，不留假数据：本周完成需要归档时间、新建变更需要创建端点。
 */
import { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, ArrowLeft, ArrowRight, Bot, FolderKanban, GitBranch, ListTodo, RefreshCw } from 'lucide-react';
import { filteredChanges, useChanges, type ChangeItem } from '../stores/changes';
import { safeFetch } from '../utils/requestDedup';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import { useWorkflows } from '../stores/workflows';
import { STATUS_LABEL as TASK_STATUS_LABEL, useCollab } from '../stores/collab';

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

export default function Workbench({ onNavigate }: { onNavigate?: (id: string) => void }) {
  const { projects, fetchProjects, loading: projectsLoading } = useProjects();
  const { agents, fetchAgents, loading: agentsLoading } = useAgents();
  const { workflows, fetchWorkflows, loading: workflowsLoading } = useWorkflows();
  const { tasks, fetchTasks, tasksLoading } = useCollab();
  const [showChanges, setShowChanges] = useState(false);

  useEffect(() => {
    fetchProjects();
    fetchAgents();
    fetchWorkflows();
    fetchTasks();
  }, [fetchProjects, fetchAgents, fetchWorkflows, fetchTasks]);

  const actionableTasks = tasks
    .filter((task) => task.status !== 'done' && task.status !== 'cancelled')
    .slice()
    .sort((a, b) => b.priority - a.priority || b.updated_at.localeCompare(a.updated_at));
  const runningAgents = agents.filter((agent) => agent.status === 'running').length;
  const runningWorkflows = workflows.filter((workflow) => workflow.status === 'running').length;
  const busy = projectsLoading || agentsLoading || workflowsLoading || tasksLoading;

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
    <div className="page workbench-page">
      <div className="workbench-welcome">
        <div>
          <h2>工作台</h2>
          <p>从待处理任务继续，或进入项目、Agent 和工作流。</p>
        </div>
        <div className="workbench-actions">
          <button type="button" className="btn" onClick={() => onNavigate?.('projects')}><FolderKanban size={15} /> 项目</button>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate?.('tasks')}><ListTodo size={15} /> 打开任务</button>
        </div>
      </div>

      <div className="workbench-metrics" aria-label="当前工作概况">
        <button type="button" onClick={() => onNavigate?.('projects')}><span>项目</span><strong>{projects.length}</strong></button>
        <button type="button" onClick={() => onNavigate?.('tasks')}><span>待处理任务</span><strong>{actionableTasks.length}</strong></button>
        <button type="button" onClick={() => onNavigate?.('agents')}><span>运行中的 Agent</span><strong>{runningAgents}</strong></button>
        <button type="button" onClick={() => onNavigate?.('workflows')}><span>运行中的工作流</span><strong>{runningWorkflows}</strong></button>
      </div>

      <div className="workbench-columns">
        <section className="workbench-section" aria-labelledby="workbench-tasks-title">
          <div className="workbench-section-heading">
            <h3 id="workbench-tasks-title">待处理任务</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate?.('tasks')}>查看全部 <ArrowRight size={13} /></button>
          </div>
          {busy && tasks.length === 0 ? <p className="page-note">正在读取工作区…</p> : actionableTasks.length === 0 ? (
            <div className="workbench-empty"><ListTodo size={18} /><span>当前没有待处理任务</span><button type="button" className="btn btn-sm" onClick={() => onNavigate?.('tasks')}>进入任务看板</button></div>
          ) : (
            <div className="workbench-list">
              {actionableTasks.slice(0, 8).map((task) => (
                <button type="button" className="workbench-task-row" key={task.id} onClick={() => onNavigate?.('tasks')}>
                  <span className={`task-priority priority-${task.priority >= 3 ? 'high' : task.priority === 2 ? 'normal' : 'low'}`} aria-hidden="true" />
                  <span className="task-row-title">{task.title}</span>
                  <span className="chip">{TASK_STATUS_LABEL[task.status]}</span>
                  <span className="task-row-date">{task.due_date || ''}</span>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="workbench-section" aria-labelledby="workbench-projects-title">
          <div className="workbench-section-heading">
            <h3 id="workbench-projects-title">最近更新的项目</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate?.('projects')}>查看全部 <ArrowRight size={13} /></button>
          </div>
          {projects.length === 0 ? <p className="page-note">还没有项目。创建项目后，关联的 Agent 和工作流会显示在这里。</p> : (
            <div className="workbench-list">
              {projects.slice(0, 5).map((project) => {
                const agent = agents.find((item) => item.id === project.agent_id);
                const workflow = workflows.find((item) => item.id === project.workflow_id);
                return (
                  <button type="button" className="workbench-project-row" key={project.id} onClick={() => onNavigate?.('projects')}>
                    <span className="project-row-title">{project.name}</span>
                    <span className="project-row-relations">
                      {agent ? <><Bot size={13} /> {agent.name}</> : <span className="page-note">未关联 Agent</span>}
                      <span className="relation-arrow">→</span>
                      {workflow ? <><GitBranch size={13} /> {workflow.name}</> : <span className="page-note">未关联工作流</span>}
                    </span>
                    <span className="chip">{project.status}</span>
                  </button>
                );
              })}
            </div>
          )}
        </section>
      </div>

      <section className="workbench-flow" aria-label="工作路径">
        <div className="workbench-section-heading"><h3>工作路径</h3><span className="page-note">从资源配置到运行观察</span></div>
        <div className="workbench-flow-steps">
          {[
            { id: 'agents', label: '配置 Agent', icon: <Bot size={16} /> },
            { id: 'workflows', label: '组装工作流', icon: <GitBranch size={16} /> },
            { id: 'orchestration', label: '编排运行', icon: <Activity size={16} /> },
            { id: 'monitor', label: '查看运行', icon: <ArrowRight size={16} /> },
          ].map((step, index) => (
            <div className="workbench-flow-item" key={step.id}>
              <button type="button" onClick={() => onNavigate?.(step.id)}>{step.icon}<span>{step.label}</span></button>
              {index < 3 && <ArrowRight className="workbench-flow-arrow" size={15} aria-hidden="true" />}
            </div>
          ))}
        </div>
      </section>

      <button type="button" className="workbench-secondary-link" onClick={() => setShowChanges(true)}>打开历史变更</button>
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
