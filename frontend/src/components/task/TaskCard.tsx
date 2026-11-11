/**
 * 看板卡片（原型 board.html 列内卡片）
 *
 * 每条卡片上按**两根轴分开**显示，不许混成一个标签：
 * - 状态（到哪一步）：四类生命周期之一，`status_category` 直属；
 * - 受理（这算不算活）：`triage_state`（待受理 / 已受理）。
 *
 * 行为纪律：
 * - 状态标签不授予行为——`→ 进行中` 只是挪位置，不会启动任何 Agent；
 * - `→ 完成` 走「附证据」表单（变体 board__mark-done）：证据可空，空了后端回警告文案，
 *   界面记成「可疑完成」并给「补证据 + 请同伴复核」提示——**不硬拦**；
 * - 写操作失败一律把后端 detail 原样显示，不改写、不吞。
 */
import { useState } from 'react';

import { NEXT_STATUS, STATUS_LABEL, useCollab, type Task } from '../../stores/collab';
import AssigneePicker, { type AssigneeKind } from './AssigneePicker';
import MarkDoneForm from './MarkDoneForm';
import {
  ASSIGNEE_KIND_LABEL, EVIDENCE_ADVISORY, TRIAGE_LABEL, evidenceLabel,
  isMissingEvidence,
} from './axis';

function AssigneeChip({ task }: { task: Task }) {
  if (!task.assignee_kind || !task.assignee_id) {
    return <span className="chip">未指派</span>;
  }
  return (
    <span className="chip">
      {ASSIGNEE_KIND_LABEL[task.assignee_kind]} · {task.assignee_id}
    </span>
  );
}

export default function TaskCard({ task, onOpen }: { task: Task; onOpen?: (task: Task) => void }) {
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

  const move = async (next: Task['status']) => {
    setErr(null);
    const out = await moveStatus(task.id, next);
    if (!out.ok) {
      setErr(out.error || '操作失败');
      return;
    }
    const warning = (out.data?.evidence_warning as string | null) || null;
    setWarn(warning);
  };

  const submitDone = async (evidence?: { label: string; ref: string }[]) => {
    setErr(null);
    setWarn(null);
    const out = await moveStatus(task.id, 'done', evidence);
    if (!out.ok) return { ok: false, error: out.error };
    const warning = (out.data?.evidence_warning as string | null) || null;
    setDoneOpen(false);
    setWarn(warning);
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
  };

  return (
    <article className="panel" style={{ marginBottom: 8, padding: '8px 10px' }} aria-label={`任务 ${task.title}`}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
        <button type="button" onClick={() => onOpen?.(task)}
          style={{ fontWeight: 600, lineHeight: 1.35, padding: 0, textAlign: 'left', whiteSpace: 'normal', border: 0, background: 'transparent', color: 'var(--text)', cursor: 'pointer', font: 'inherit' }}
          aria-label={`查看任务详情：${task.title}`}>{task.title}</button>
        <span className={`chip priority-chip priority-${task.priority >= 70 ? 'high' : task.priority >= 30 ? 'normal' : 'low'}`} style={{ flexShrink: 0 }}>
          {task.priority >= 70 ? '高' : task.priority >= 30 ? '普通' : '低'}
        </span>
      </div>

      <div className="toolbar" style={{ marginTop: 6 }}>
        <span
          className="chip info"
        >
          {STATUS_LABEL[task.status]}
        </span>
        <span
          className={`chip ${task.triage_state === 'triaged' ? 'ok' : 'warn'}`}
        >
          {TRIAGE_LABEL[task.triage_state]}
        </span>
        <AssigneeChip task={task} />
        {task.is_leader_task && (
          <span className="chip warn">
            小队任务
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
            }}
            title="确认受理"
          >
            确认受理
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
                缺少完成记录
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

      <div className="toolbar" style={{ marginTop: 8 }}>
        {NEXT_STATUS[task.status].map((next) => (
          next === 'done' ? (
            <button
              key={next}
              className="btn btn-ghost btn-sm"
              onClick={() => setDoneOpen(true)}
              title="添加完成记录（可选）"
            >
              完成
            </button>
          ) : (
            <button
              key={next}
              className="btn btn-ghost btn-sm"
              onClick={() => move(next)}
              title={`改为${STATUS_LABEL[next]}`}
            >
              {STATUS_LABEL[next]}
            </button>
          )
        ))}
        <button
          className="btn btn-ghost btn-sm"
          onClick={() => setAssigning((v) => !v)}
          aria-expanded={assigning}
          title="指派负责人"
        >
          指派
        </button>
      </div>

      {assigning && (
        <AssigneePicker
          kind={kind}
          assigneeId={assigneeId}
          onKindChange={setKind}
          onIdChange={setAssigneeId}
          onSubmit={submitAssign}
          onCancel={() => setAssigning(false)}
          // 停车闸 = backlog/未开始（原型「backlog / 未开始 = 唯一停车闸」）：「开始」灰置
          parked={task.status === 'backlog' || task.status === 'todo'}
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
