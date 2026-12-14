import { useTranslation } from '../../language';
/**
 * 新建任务表单（原型变体 `board__task-new`）
 *
 * 要落的口径：
 * - **必填 / 可空**逐字段标明：标题 = 必填；其余可空（负责人空 = 未指派）；
 * - **负责人三轨**：人 / Agent / 小队，选小队时写明「给 leader 入队，成员不抢单」；
 * - **创建 ≠ 派单**：保存只写 work_item 行（状态 = 未开始 unstarted / 受理 = 待受理 untriaged），
 *   要跑 Agent 需另外产生运行请求（受理门 + 四道门）；停在「未开始」= 停车闸，闸内不入队；
 * - v25 R25-8（原型 board__task-new:19-23）：创建成功且负责人 = Agent/小队 → **紧接弹
 *   「即将开跑谁」确认层**（复用 `AssignConfirm`，确认层只做一份、本页不复制第二套弹层）；
 *   新任务必停 backlog = 停车闸内，「开始」灰置、只登记；
 * - 校验失败与后端拒绝都显示 detail（写操作失败透传）。
 */
import { useState } from 'react';

import type { TaskPriorityLevel } from '../../stores/collab';
import AssigneePicker, { AssignConfirm, type AssigneeKind } from './AssigneePicker';
import { TASK_PRIORITY_LABEL, TASK_PRIORITY_OPTIONS } from './axis';

export default function NewTaskForm({
  onCreate,
  onAssign,
  onCancel,
}: {
  onCreate: (payload: {
    title: string; priority_level: TaskPriorityLevel;
    assignee_kind?: AssigneeKind; assignee_id?: string;
  }) => Promise<{ ok: boolean; error?: string; data?: any }>;
  /** 确认层「开始」用（新建流里被停车闸灰置；签名沿卡片 assign）。 */
  onAssign?: (taskId: number, kind: AssigneeKind, assigneeId: string, start: boolean) =>
    Promise<{ ok: boolean; error?: string }>;
  onCancel: () => void;
}) {
  const uiText = useTranslation();
  const [title, setTitle] = useState('');
  const [priorityLevel, setPriorityLevel] = useState<TaskPriorityLevel>('none');
  const [kind, setKind] = useState<AssigneeKind>('member');
  const [assigneeId, setAssigneeId] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // v25 R25-8：创建成功 → 待确认开跑的任务 id（Agent/小队轨才有；人轨不弹）
  const [confirmTaskId, setConfirmTaskId] = useState<number | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const submit = async () => {
    setErr(null);
    setNote(null);
    if (!title.trim()) {
      setErr('标题不能为空（必填）');
      return;
    }
    setBusy(true);
    const payload: {
      title: string; priority_level: TaskPriorityLevel;
      assignee_kind?: AssigneeKind; assignee_id?: string;
    } = { title: title.trim(), priority_level: priorityLevel };
    if (assigneeId.trim()) {
      payload.assignee_kind = kind;
      payload.assignee_id = assigneeId.trim();
    }
    const out = await onCreate(payload);
    setBusy(false);
    if (!out.ok) {
      setErr(out.error || '创建失败');
      return;
    }
    const createdId = (out.data?.task?.id ?? out.data?.id) as number | undefined;
    setTitle(''); setPriorityLevel('none');
    if (assigneeId.trim() && kind !== 'member' && createdId) {
      // 负责人 = Agent/小队：保留选择器状态给确认层用，弹「即将开跑谁」
      setConfirmTaskId(createdId);
      setNote(`已创建任务 #${createdId}，负责人=${kind}:${assigneeId.trim()} → 紧接确认「开跑谁」`);
    } else {
      setAssigneeId('');
      setNote('已创建（负责人只登记，不产生 run）。');
    }
  };

  const closeConfirm = () => { setConfirmTaskId(null); setAssigneeId(''); };

  return (
    <section className="panel" aria-label={uiText('新建任务', 'New task')}>
      <p className="section-title">{uiText('新建任务', 'New task')}</p>
      <p className="page-note" style={{ marginBottom: 8 }}>
        新任务默认为待开始；创建后可在任务详情里修改状态和负责人。
      </p>

      <div className="toolbar">
        <span className="chip mono">标题 · 必填</span>
        <input
          aria-label={uiText('任务标题', 'Task title')}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="任务标题（必填）"
          style={{ flex: '1 1 220px', fontSize: 13, padding: '5px 8px' }}
        />
        <label className="chip" htmlFor="new-task-priority"
          title="优先级只影响派单池排序与通知，不授予任何行为">{uiText('优先级', 'Priority')}</label>
        <select id="new-task-priority" aria-label="任务优先级" value={priorityLevel}
          onChange={(e) => setPriorityLevel(e.target.value as TaskPriorityLevel)}>
          {TASK_PRIORITY_OPTIONS.map((level) => <option key={level} value={level}>{TASK_PRIORITY_LABEL[level]}</option>)}
        </select>
      </div>

      <AssigneePicker
        kind={kind}
        assigneeId={assigneeId}
        onKindChange={setKind}
        onIdChange={setAssigneeId}
      />

      <p className="page-note">
        负责人可空（空 = 未指派）。创建后若负责人 = Agent / 团队，弹「即将开跑谁」确认层——
        本项停在停车闸内，「开始」灰置、只登记（深链复用 board.html#md-assign-confirm，不复制第二套弹层）。
        完成任务时请提供成果证据；如需同伴复核，请在任务讨论中指定复核人。
      </p>

      <div className="toolbar" style={{ marginTop: 8 }}>
        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={submit}>
          {uiText('创建', 'Create')}
        </button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>
          {uiText('取消', 'Cancel')}
        </button>
        <span className="grow" />
        <span className="chip mono">状态 未开始 / 受理 待受理（服务端写入）</span>
      </div>

      {confirmTaskId !== null && (
        <AssignConfirm
          parked
          busy={busy}
          note="负责人已设置。请选择是否立即开始执行。"
          onStart={() => {
            // 停车闸内「开始」恒灰置不可达；留接线防复用场景静默
            if (onAssign) void onAssign(confirmTaskId, kind, assigneeId.trim(), true);
          }}
          onRegister={() => { setNote('负责人已登记 · 不建 run（移出停车态时会再问一次）'); closeConfirm(); }}
          onCancel={closeConfirm}
        />
      )}

      {note && <div role="status" style={{ marginTop: 8, color: 'var(--text-secondary)', fontSize: 12 }}>{note}</div>}
      {err && (
        <div role="alert" style={{ marginTop: 8, color: 'var(--red)', fontSize: 12 }}>{err}</div>
      )}
    </section>
  );
}
