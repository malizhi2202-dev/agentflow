import { useTranslation } from '../../language';
/**
 * 工作栏（v26-agent-ui · 原型 agent-detail.html `v-work` 的实现落点）
 *
 * 「指派给本 Agent」任务表（GET /api/tasks?assignee_kind=agent&assignee_id=）+ 定时任务（附区，
 * 从原「编辑」标签的尾部迁到此处——它本就是「工作」语义，不进 16 分区也不进草稿）。
 *
 * v1 差异登记（RULINGS §五点六 R26-4）：
 * - 权限口径：非 admin 看他人 Agent 的任务表可能为空（后端 tasks_api 只放行 我建/指派给我的 member）——
 *   如实注明「仅显示与你有关的任务」，不假装全量；
 * - 改状态弹层 / run 回放深链 / 入队并发槽位提示：本栏 v1 只做只读列表 + 定时任务 CRUD，
 *   看板同款操作集留在 看板 页，不复制一份可写 UI（编辑口唯一纪律）。
 */
import { useEffect, useState } from 'react';
import { STATUS_LABEL, useCollab, type Task } from '../../stores/collab';
import Pagination from '../ui/Pagination';
import { ScheduledTasksSection } from '../agent-config/ExtraSections';

var mono: React.CSSProperties = { fontSize: 11, fontFamily: 'var(--font-mono)' };
const TASK_PAGE_SIZE = 10;

export default function WorkPane({ agent, onOpenBoard }: {
  agent: any;
  /** 跳看板（任务全量 + 同款操作集）；壳层注入，本栏不自己 navigate */
  onOpenBoard?: () => void;
}) {
  const uiText = useTranslation();
  const fetchTasksForAgent = useCollab(function (s) { return s.fetchTasksForAgent; });
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [taskTotal, setTaskTotal] = useState(0);
  const [taskPage, setTaskPage] = useState(1);
  const [err, setErr] = useState<string | null>(null);

  useEffect(function () {
    if (!agent?.id) return;
    let alive = true;
    setTasks(null);
    setErr(null);
    fetchTasksForAgent(agent.id, TASK_PAGE_SIZE, (taskPage - 1) * TASK_PAGE_SIZE).then(function (r) {
      if (!alive) return;
      if (r.error) { setErr(r.error); setTasks([]); }
      else if (taskPage > 1 && (taskPage - 1) * TASK_PAGE_SIZE >= r.total) {
        setTaskTotal(r.total);
        setTaskPage(Math.max(1, Math.ceil(r.total / TASK_PAGE_SIZE)));
      } else { setErr(null); setTasks(r.tasks); setTaskTotal(r.total); }
    });
    return function () { alive = false; };
  }, [agent?.id, fetchTasksForAgent, taskPage]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} aria-label={uiText('工作', 'Work')}>
      <div className="panel">
        <div className="toolbar" style={{ marginBottom: 6 }}>
          <span className="section-title" style={{ fontSize: 13 }}>指派给本 Agent 的任务</span>
          <span className="chip mono">{tasks === null ? uiText('读取中…', 'Loading…') : taskTotal + ' 条'}</span>
          <span className="grow" />
          {onOpenBoard && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={onOpenBoard}>打开看板 →</button>
          )}
        </div>
        <p className="page-note" style={{ margin: '0 0 8px' }}>
          仅显示与你有关的任务（后端按 owner 轨过滤 · 非 admin 可能为空，非「Agent 无任务」）。
          改状态/标 done/取消的操作集在看板同款抽屉完成，本栏不重复一份可写 UI。
        </p>
        {err ? <p role="alert" style={{ color: 'var(--red)', fontSize: 12, margin: '0 0 8px' }}>任务读取失败：{err}</p> : null}
        <table className="tbl compact">
          <thead><tr><th>{uiText('任务', 'Task')}</th><th>{uiText('状态', 'Status')}</th><th>{uiText('负责人', 'Assignee')}</th><th>{uiText('更新', 'Updated')}</th></tr></thead>
          <tbody>
            {(tasks || []).map(function (t) {
              return (
                <tr key={t.id}>
                  <td style={{ fontSize: 12 }}>{t.title}</td>
                  <td><span className={'chip ' + (t.status === 'done' ? 'ok' : t.status === 'blocked' || t.status === 'cancelled' ? 'warn' : t.status === 'in_progress' || t.status === 'in_review' ? 'info' : '')}>{STATUS_LABEL[t.status]}</span></td>
                  <td style={mono}>{t.assignee_kind === 'agent' ? '本 Agent' : t.assignee_kind || '—'}</td>
                  <td style={mono}>{t.updated_at ? new Date(t.updated_at).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '—'}</td>
                </tr>
              );
            })}
            {tasks !== null && tasks.length === 0 && !err && (
              <tr><td colSpan={4} style={{ color: 'var(--text-muted)' }}>{taskTotal ? '当前页没有任务。' : '没有与你相关的、指派给本 Agent 的任务。'}</td></tr>
            )}
            {tasks === null && !err && <tr><td colSpan={4} style={{ color: 'var(--text-muted)' }}>{uiText('正在读取任务…', 'Loading tasks…')}</td></tr>}
          </tbody>
        </table>
        {!err && tasks !== null && <Pagination page={taskPage} pageCount={Math.max(1, Math.ceil(taskTotal / TASK_PAGE_SIZE))}
          total={taskTotal} pageSize={TASK_PAGE_SIZE} onPageChange={setTaskPage} />}
      </div>

      <ScheduledTasksSection agentId={agent?.id} isNew={!agent?.id} />
    </div>
  );
}
