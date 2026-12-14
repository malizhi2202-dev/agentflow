import { useTaskLabels } from './useTaskLabels';
import { useTranslation } from '../../language';
/**
 * 看板卡片（原型 board.html 列内卡片）
 *
 * 每条卡片上按**两根轴分开**显示，不许混成一个标签：
 * - 状态（到哪一步）：七个独立状态之一；
 * - 受理（这算不算活）：`triage_state`（待受理 / 已受理）。
 *
 * 行为纪律：
 * - 状态标签不授予行为——`→ 进行中` 只是挪位置，不会启动任何 Agent；
 * - `→ 完成` 走「附证据」表单（变体 board__mark-done）：证据可空，空了后端回警告文案，
 *   界面记成「可疑完成」并给「补证据 + 请同伴复核」提示——**不硬拦**；
 * - 写操作失败一律把后端 detail 原样显示，不改写、不吞。
 */
import { useMemo, useState, type CSSProperties, type DragEvent } from 'react';

import { taskIdentifier, useCollab, type Task, type TaskPriorityLevel } from '../../stores/collab';
import { taskStatusAllowsDispatch, taskStatusLabel, useTaskStatusCatalog } from '../../stores/taskStatusCatalog';
import AssigneePicker, { type AssigneeKind } from './AssigneePicker';
import MarkDoneForm from './MarkDoneForm';
import {
  ASSIGNEE_KIND_LABEL, EVIDENCE_ADVISORY,
  evidenceLabel, isMissingEvidence, taskPriorityLevel,
} from './axis';

function AssigneeChip({ task }: { task: Task }) {
  const uiText = useTranslation();
  if (!task.assignee_kind || !task.assignee_id) {
    return <span className="chip">{uiText('未指派', 'Unassigned')}</span>;
  }
  return (
    <span className="chip">
      {ASSIGNEE_KIND_LABEL[task.assignee_kind]} · {task.assignee_id}
    </span>
  );
}

const PRIORITY_STYLE: Record<TaskPriorityLevel, CSSProperties> = {
  urgent: { color: 'var(--red)', borderColor: 'var(--red)', background: 'var(--red-bg)' },
  high: { color: 'var(--orange)', borderColor: 'var(--orange)', background: 'var(--orange-bg)' },
  medium: { color: 'var(--blue)', borderColor: 'var(--blue-border)', background: 'var(--blue-bg)' },
  low: { color: 'var(--text-secondary)', borderColor: 'var(--border)', background: 'var(--bg-card)' },
  none: { color: 'var(--text-muted)', borderColor: 'var(--border)', background: 'transparent' },
};

export default function TaskCard({ task, compact, ownerName, onOpen, selected = false, onSelect, onChange,
  draggable = false, onDragStart, onDragEnd, onDragOver, onDrop,
}: {
  task: Task; compact?: boolean; ownerName?: string; onOpen?: (task: Task) => void; selected?: boolean; onSelect?: (selected: boolean) => void; onChange?: () => void;
  draggable?: boolean;
  onDragStart?: (event: DragEvent<HTMLElement>) => void;
  onDragEnd?: (event: DragEvent<HTMLElement>) => void;
  onDragOver?: (event: DragEvent<HTMLElement>) => void;
  onDrop?: (event: DragEvent<HTMLElement>) => void;
}) {
  const uiText = useTranslation();
  const { priorityLabels, triageLabels } = useTaskLabels();
  const statusDefinitions = useTaskStatusCatalog((state) => state.statuses);
  const statusKeys = useMemo(() => statusDefinitions.map((status) => status.key), [statusDefinitions]);
  const currentStatus = statusDefinitions.find((status) => status.key === task.status);
  const currentStatusStyle = currentStatus && !currentStatus.is_system ? {
    color: currentStatus.color, borderColor: currentStatus.color,
    backgroundColor: `${currentStatus.color}22`,
  } : undefined;
  const [doneTargetStatus, setDoneTargetStatus] = useState('done');
  const moveStatus = useCollab((s) => s.moveStatus);
  const triage = useCollab((s) => s.triage);
  const assign = useCollab((s) => s.assign);

  const [err, setErr] = useState<string | null>(null);
  /** 后端回来的「缺证据完成」警告文案（警告式，不是拒绝） */
  const [warn, setWarn] = useState<string | null>(null);
  const [assigning, setAssigning] = useState(false);
  const [kind, setKind] = useState<AssigneeKind>('member');
  const [assigneeId, setAssigneeId] = useState('');
  const [doneOpen, setDoneOpen] = useState(false);

  const missingEvidence = isMissingEvidence(task);
  const evidenceChips = task.evidence || [];
  const priorityLevel = taskPriorityLevel(task);

  const move = async (next: Task['status']) => {
    setErr(null);
    const out = await moveStatus(task.id, next);
    if (!out.ok) {
      setErr(out.error || '操作失败');
      return;
    }
    const warning = (out.data?.evidence_warning as string | null) || null;
    setWarn(warning);
    onChange?.();
  };

  const submitDone = async (evidence?: { label: string; ref: string }[]) => {
    setErr(null);
    setWarn(null);
    const out = await moveStatus(task.id, doneTargetStatus, evidence);
    if (!out.ok) return { ok: false, error: out.error };
    const warning = (out.data?.evidence_warning as string | null) || null;
    setDoneOpen(false);
    setWarn(warning);
    onChange?.();
    return { ok: true, warning };
  };

  // v25 R25-8：确认层两个决定——start=true「开始」（当场建 run）/ false「先不开工」只登记
  const submitAssign = async (start = false) => {
    setErr(null);
    const out = await assign(task.id, kind, assigneeId.trim(), start);
    if (!out.ok) {
      setErr(out.error || (start ? '指派已入账，开跑被拒' : '指派失败'));
      return;
    }
    setAssigning(false);
    onChange?.();
  };

  return (
    <article className={compact ? "panel af-row" : "panel"} data-picked={selected} draggable={draggable}
      onDragStart={onDragStart} onDragEnd={onDragEnd} onDragOver={onDragOver} onDrop={onDrop}
      style={{ marginBottom: 8, padding: '8px 10px', ...(draggable ? { cursor: 'grab' } : {}) }}
      aria-label={`任务 ${task.title}`}>
      <div className="af-row-title" style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
        {onSelect && <label className="task-select-control"><input type="checkbox" aria-label={`选择任务 ${task.id}`} checked={selected} onChange={(event) => onSelect(event.target.checked)} /></label>}
        {compact && <code>{taskIdentifier(task)}</code>}
        <button type="button" title={task.title} onClick={() => onOpen?.(task)}
          style={{ fontWeight: 600, lineHeight: 1.35, padding: 0, textAlign: 'left', whiteSpace: 'normal', border: 0, background: 'transparent', color: 'var(--text)', cursor: 'pointer', font: 'inherit' }}
          aria-label={`${uiText('查看任务详情：', 'View task: ')}${task.title}`}>{task.title}</button>
        <span className={`chip priority-chip priority-${priorityLevel}`}
          style={{ flexShrink: 0, ...PRIORITY_STYLE[priorityLevel] }}>
          {priorityLabels[priorityLevel]}
        </span>
      </div>

      <div className="toolbar af-row-meta" style={{ marginTop: 6 }}>
        <span
          className="chip info"
          style={currentStatusStyle}
        >
          {taskStatusLabel(task.status, uiText)}
        </span>
        <span
          className={`chip ${task.triage_state === 'triaged' ? 'ok' : 'warn'}`}
        >
          {triageLabels[task.triage_state]}
        </span>
        {compact && ownerName ? <span className="af-owner" title={ownerName}><b>{ownerName.slice(0,1)}</b>{ownerName}</span> : <AssigneeChip task={task} />}
        {task.labels?.map((label) => <span key={label.id} className="chip" style={{ color: label.color, borderColor: label.color }}>{label.name}</span>)}
        {task.is_leader_task && (
          <span className="chip warn">
            {uiText('小队任务', 'Team task')}
          </span>
        )}
        {task.triage_state === 'needs_triage' && (
          <button
            className="btn btn-ghost btn-sm"
            style={{ cursor: 'pointer' }}
            onClick={async () => {
              setErr(null);
              const out = await triage(task.id);
              if (!out.ok) setErr(out.error || '操作失败');
              else onChange?.();
            }}
            title={uiText('确认受理', 'Accept task')}
          >
            {uiText('确认受理', 'Accept task')}
          </button>
        )}
      </div>

      {task.status === 'done' && (
        <div className="toolbar" style={{ marginTop: 6 }}>
          {evidenceChips.length > 0 && evidenceChips.map((e, i) => (
            <span key={i} className="chip ok">
              证据 · {evidenceLabel(e)}
            </span>
          ))}
          {missingEvidence && (
            <>
              <span className="chip warn">
                {uiText('缺少完成记录', 'Missing completion record')}
              </span>
              <span className="page-note">{EVIDENCE_ADVISORY}</span>
            </>
          )}
        </div>
      )}

      {warn && (
        <div role="alert" className="chip warn" style={{ marginTop: 6, height: 'auto' }}>
          {warn}
        </div>
      )}

      <div className="toolbar af-row-ops" style={{ marginTop: 8 }}>
        <select
          aria-label={`更改任务 ${task.id} 状态`}
          value={task.status}
          onChange={(event) => {
            const next = event.target.value as Task['status'];
            if (next === task.status) return;
            if (statusDefinitions.find((status) => status.key === next)?.category === 'done') {
              setDoneTargetStatus(next);
              setDoneOpen(true);
            }
            else void move(next);
          }}
        >
          {statusKeys.map((next) => <option key={next} value={next}>{taskStatusLabel(next, uiText)}</option>)}
        </select>
        <button
          className="btn btn-ghost btn-sm"
          onClick={() => setAssigning((v) => !v)}
          aria-expanded={assigning}
          title={uiText('指派负责人', 'Assign owner')}
        >
          {uiText('指派', 'Assign')}
        </button>
      </div>

      {assigning && (
        <AssigneePicker
          kind={kind}
          assigneeId={assigneeId}
          onKindChange={setKind}
          onIdChange={setAssigneeId}
          previewTaskId={task.id}
          onSubmit={submitAssign}
          onCancel={() => setAssigning(false)}
          // 停车闸 = backlog/未开始（原型「backlog / 未开始 = 唯一停车闸」）：「开始」灰置
          parked={!taskStatusAllowsDispatch(task.status) || task.triage_state !== 'triaged'}
        />
      )}

      {doneOpen && (
        <MarkDoneForm
          taskTitle={task.title}
          onSubmit={submitDone}
          onCancel={() => setDoneOpen(false)}
        />
      )}

      {err && (
        <div role="alert" style={{ marginTop: 6, color: 'var(--red)', fontSize: 11.5 }}>
          {err}
        </div>
      )}
    </article>
  );
}
