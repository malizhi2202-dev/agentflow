/**
 * 任务看板（原型 6.20 `board.html` + 5 个变体）— change ui-parity · P3-3
 *
 * 两轴正交（状态 = 到哪一步 / 受理 = 这算不算活）分开显示；状态标签不授予行为；
 * done 的「需证据 + 同伴复核」是**警告式**建议，不是硬拦。
 *
 * 变体落点：
 * - `board__task-new`   → `components/task/NewTaskForm.tsx`（必填/可空 + 三轨 + 创建≠派单）
 * - `board__mark-done`  → `components/task/MarkDoneForm.tsx`（证据 label + ref，空证据仍可完成）
 * - `board__af-109` / `board__af-116`（本页可读的部分）→ `BoardFilters` 的「需我处理」与
 *   「负责人含 Agent」两个过滤（真打端点、状态可见可清）
 * - `board__assign-*`（原型里是 board.html 的 `pp-assignee` pop，没有单独文件）
 *   → `components/task/AssigneePicker.tsx`（三轨切换 + 失败文案透传）
 *
 * 页面内不写 h1/h2（页面名在壳层 `.crumb`），分区标题用 `.section-title`；
 * 列头保留 h3（既有用例按 heading 断言列名）。
 */
import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, Circle, Clock, Plus, RefreshCw } from 'lucide-react';

import { COLUMNS, useCollab, type Task } from '../stores/collab';
import BoardFilters, {
  EMPTY_FILTERS, activeFilters, type BoardFiltersState,
} from '../components/task/BoardFilters';
import NewTaskForm from '../components/task/NewTaskForm';
import TaskCard from '../components/task/TaskCard';

export default function Tasks({ onOpenTask = () => {} }: { onOpenTask?: (id: number) => void } = {}) {
  const { tasks, tasksLoading, tasksError, fetchTasks, createTask, assign } = useCollab();
  const [filters, setFilters] = useState<BoardFiltersState>({ ...EMPTY_FILTERS });
  const [showCreate, setShowCreate] = useState(false);
  const [pageByColumn, setPageByColumn] = useState<Record<string, number>>({});

  // 过滤真打端点：需我处理 = 与我有关 + 已受理；负责人含 Agent = assignee_kind=agent
  const query = {
    mine: filters.urgent || undefined,
    triageState: filters.urgent ? ('triaged' as const) : undefined,
    assigneeKind: filters.agentAssignee ? ('agent' as const) : undefined,
  };
  const { mine: queryMine, triageState: queryTriage, assigneeKind: queryKind } = query;
  useEffect(() => {
    fetchTasks({ mine: queryMine, triageState: queryTriage, assigneeKind: queryKind });
  }, [queryMine, queryTriage, queryKind, fetchTasks]);

  const filteredTasks = useMemo(() => tasks.filter((task) => {
    const queryText = filters.search.trim().toLowerCase();
    if (queryText && ![task.title, task.description, task.assignee_id, task.originator_id].some((value) => String(value || '').toLowerCase().includes(queryText))) return false;
    if (filters.status && task.status !== filters.status) return false;
    if (filters.triage && task.triage_state !== filters.triage) return false;
    if (filters.priority === 'high' && task.priority < 70) return false;
    if (filters.priority === 'normal' && (task.priority < 30 || task.priority >= 70)) return false;
    if (filters.priority === 'low' && task.priority >= 30) return false;
    if (filters.due === 'none' && task.due_date) return false;
    if (filters.due === 'overdue' && (!task.due_date || new Date(task.due_date).getTime() >= Date.now())) return false;
    if (filters.due === 'upcoming' && (!task.due_date || new Date(task.due_date).getTime() < Date.now())) return false;
    return true;
  }), [tasks, filters]);

  const grouped = useMemo(() => {
    const map: Record<string, Task[]> = {};
    for (const col of COLUMNS) map[col.key] = [];
    for (const task of filteredTasks) {
      const col = COLUMNS.find((c) => c.statuses.includes(task.status));
      (map[col ? col.key : 'unstarted'] ||= []).push(task);
    }
    return map;
  }, [filteredTasks]);

  useEffect(() => { setPageByColumn({}); }, [filters]);

  const active = activeFilters(filters);
  return (
    <div style={{ padding: 16 }}>
      <header className="toolbar" style={{ marginBottom: 8 }}>
        <span className="section-title">任务看板</span>
        <div className="grow" />
        <button
          className="btn btn-ghost btn-sm"
          onClick={() => fetchTasks(query)}
          disabled={tasksLoading}
        >
          <RefreshCw size={13} style={{ marginRight: 4 }} />刷新
        </button>
        <button
          className="btn btn-primary btn-sm"
          onClick={() => setShowCreate((v) => !v)}
          aria-expanded={showCreate}
        >
          <Plus size={13} style={{ marginRight: 4 }} />新建任务
        </button>
      </header>

      <BoardFilters value={filters} onChange={setFilters} total={filteredTasks.length} />

      {showCreate && (
        <NewTaskForm onCreate={createTask}
                     onAssign={(id, k, who, start) => assign(id, k, who, start)}
                     onCancel={() => setShowCreate(false)} />
      )}

      {tasksError && (
        <div role="alert" style={{ marginBottom: 10, color: 'var(--red)', fontSize: 12.5, display: 'flex', gap: 6, alignItems: 'center' }}>
          <AlertCircle size={14} /> {tasksError}
        </div>
      )}

      {!tasksLoading && filteredTasks.length === 0 && !tasksError && (
        active.length > 0
          ? (
            <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>
              当前视图下没有任务；可逐条清除过滤或「清除全部过滤」看全量。
            </p>
          )
          : <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>还没有任务。点「新建任务」开始。</p>
      )}

      <div className="task-board-grid">
        {COLUMNS.map((col) => (
          <section key={col.key} aria-label={col.label} style={{ minWidth: 0 }}>
            <h3 style={{ fontSize: 12, color: 'var(--text-secondary)', margin: '0 0 2px', display: 'flex', alignItems: 'center', gap: 4 }}>
              {col.key === 'done' ? <CheckCircle2 size={13} /> : col.key === 'started' ? <Clock size={13} /> : <Circle size={13} />}
              {col.label}
              <span style={{ color: 'var(--text-muted)' }}>({(grouped[col.key] || []).length})</span>
            </h3>
            <div className="task-column-list">
              {(grouped[col.key] || []).slice((pageByColumn[col.key] || 0) * 8, ((pageByColumn[col.key] || 0) + 1) * 8).map((task) => <TaskCard key={task.id} task={task} onOpen={(selected) => onOpenTask(selected.id)} />)}
            </div>
            {(grouped[col.key] || []).length > 8 && <div className="toolbar" style={{ justifyContent: 'space-between', marginTop: 6 }}>
              <button type="button" className="btn btn-ghost btn-sm" disabled={!pageByColumn[col.key]} onClick={() => setPageByColumn((current) => ({ ...current, [col.key]: Math.max(0, (current[col.key] || 0) - 1) }))}>上一页</button>
              <span className="chip">第 {(pageByColumn[col.key] || 0) + 1} / {Math.ceil((grouped[col.key] || []).length / 8)} 页</span>
              <button type="button" className="btn btn-ghost btn-sm" disabled={(pageByColumn[col.key] || 0) >= Math.ceil((grouped[col.key] || []).length / 8) - 1} onClick={() => setPageByColumn((current) => ({ ...current, [col.key]: (current[col.key] || 0) + 1 }))}>下一页</button>
            </div>}
          </section>
        ))}
      </div>
    </div>
  );
}
