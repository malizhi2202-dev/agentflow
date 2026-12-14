import { useTranslation } from '../../language';
/**
 * 指派三轨选择器（原型 board.html「指派 ▾」pop = `pp-assignee` · v14 扩三轨）
 *
 * 三轨 = 人 / Agent / 小队（同一「负责人」列，三种轨）：
 * - 人轨：只登记负责人，**不产生 run**（人不产生 run）；**不弹确认层**；
 * - Agent 轨：移交所有权；要真开跑走确认层「开始」（v25 R25-8：指派 ≠ 开工）；
 * - 小队轨：平台给 **leader 入队一条 leader 任务**，成员不抢单。
 *
 * v25 R25-8（原型 board.html#md-assign-confirm 硬口径）：选 Agent/小队后提交**不直接开跑**——
 * 弹「指派确认」层，两个决定：
 * - 「开始」= 显式运行请求（onSubmit(true) → 后端 `assign?start=true` 当场建 run 回时间线）；
 * - 「先不开工」= 只登记负责人（onSubmit(false)，行为与旧版一致）；
 * - 「取消」= 收回确认层，什么都不提交。
 * 七个任务状态分别判定能否立即开始运行；无权或不可用目标由后端拒绝；
 * 已受理且处于任意非终态的任务可开始运行；待开始和终态由调用方传 `parked`。
 *
 * 受控组件：选择状态由调用方持有。失败文案不在本组件内消化——`onSubmit` 把后端 detail
 * 交回调用方一处 display。确认层本体只做这一份（`board__task-new` 深链复用 AssignConfirm，
 * 不复制第二套弹层）。
 */
import { useEffect, useState } from 'react';
import { ASSIGNEE_KIND_LABEL, SQUAD_ASSIGN_NOTE } from './axis';

export type AssigneeKind = 'member' | 'agent' | 'team';
const PICKER_KINDS: AssigneeKind[] = ['member', 'agent', 'team'];

const KIND_HINT: Record<AssigneeKind, string> = {
  member: '人轨：只登记负责人，不产生 run（人不产生 run）',
  agent: 'Agent 轨：移交所有权；要跑走确认层「开始」（指派 ≠ 开工）',
  team: '团队轨：由团队 Leader 执行，结果回到原任务',
};

const KIND_NOTE: Record<AssigneeKind, string> = {
  member: '人轨：只登记负责人，不产生 run，也不弹确认层。',
  agent: 'Agent 轨：这里只移交所有权；要它真开跑走「指派确认」层的『开始』（指派 ≠ 开工）。',
  team: SQUAD_ASSIGN_NOTE,
};

/** 确认层（原型 #md-assign-confirm）：只做一份，卡片与新建流共用。 */
export function AssignConfirm({ parked = false, busy = false, onStart, onRegister, onCancel,
  note, preview, previewLoading = false }: {
  parked?: boolean; busy?: boolean;
  onStart: () => void; onRegister: () => void; onCancel: () => void;
  note?: string;
  preview?: { would_enqueue: boolean; reason?: string; agent_id?: number | null } | null;
  previewLoading?: boolean;
}) {
  const uiText = useTranslation();
  const previewReason: Record<string, string> = {
    write_event_does_not_start_dispatch: '本次只登记负责人，不会触发运行。',
    task_not_accepted_or_active: '任务尚未同时满足「已受理」和「待做/进行中」条件。',
    no_runnable_agent_assignee: '当前负责人没有可运行的 Agent。',
    agent_unavailable: '目标 Agent 已停用或归档。',
    leader_task_terminal: '团队领导者任务已结束，不能再次派发。',
    run_already_active: '该 Agent 已有此任务的排队或运行中的 run。',
    preview_unavailable: '派发预览暂不可用，请以服务端实际响应为准。',
  };
  const previewBlocksStart = Boolean(preview && !preview.would_enqueue &&
    preview.reason !== 'preview_unavailable' && preview.reason !== 'write_event_does_not_start_dispatch');
  return (
    <div className="panel" aria-label={uiText('指派确认', 'Confirm assignment')}
         style={{ marginTop: 6, padding: '8px 10px', border: '1px solid var(--border)' }}>
      <div style={{ fontWeight: 600, fontSize: 12.5 }}>指派确认 · 这次真的开跑谁？</div>
      <p className="page-note" style={{ margin: '4px 0' }}>
        两个决定：「开始」= 当场建 run；「先不开工」= 只登记负责人。本层不改状态、不改优先级——它只回答「要不要现在起跑」。
        {parked && <b> 任务需已受理、离开待开始且尚未完成或取消，才能立即开始运行。</b>}
        {note && <span> {note}</span>}
      </p>
      {previewLoading && <p className="page-note" role="status">{uiText('正在检查派发条件…', 'Checking dispatch requirements…')}</p>}
      {!previewLoading && preview && (
        <p className="page-note" role="status">
          {preview.reason === 'preview_unavailable'
            ? previewReason.preview_unavailable
            : preview.would_enqueue
            ? `确认后将为 Agent #${preview.agent_id} 建立排队 run；运行时离线时会保留排队。`
            : `本次不会建立 run：${previewReason[preview.reason || ''] || '当前派发条件不满足。'}`}
        </p>
      )}
      <div style={{ display: 'flex', gap: 6 }}>
        <button type="button" className="btn btn-primary btn-sm" disabled={parked || busy || previewBlocksStart}
                title={parked ? '请先受理任务并将其移出待开始或终态' : '当场建 run（这一次就是「显式运行请求」）'}
                onClick={onStart}>
          {uiText('开始', 'Start')}
        </button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onRegister}>
          {uiText('先不开工', 'Assign without starting')}
        </button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onCancel}>
          {uiText('取消', 'Cancel')}
        </button>
      </div>
    </div>
  );
}

export default function AssigneePicker({
  kind,
  assigneeId,
  onKindChange,
  onIdChange,
  onSubmit,
  submitLabel = '确定指派',
  busy = false,
  onCancel,
  parked = false,
  previewTaskId,
}: {
  kind: AssigneeKind;
  assigneeId: string;
  onKindChange: (kind: AssigneeKind) => void;
  onIdChange: (assigneeId: string) => void;
  /** 给了才渲染提交按钮；`start=true` = 确认层「开始」，`false` = 「先不开工」/人轨登记。 */
  onSubmit?: (start: boolean) => void;
  submitLabel?: string;
  busy?: boolean;
  onCancel?: () => void;
  /** 当前任务状态不可运行时，确认层里「开始」灰置。 */
  parked?: boolean;
  previewTaskId?: number;
}) {
  const uiText = useTranslation();
  const [confirming, setConfirming] = useState(false);
  const [teams, setTeams] = useState<{ id: number; name: string; leader_name?: string }[]>([]);
  const [preview, setPreview] = useState<any>(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  useEffect(() => {
    fetch('/api/teams').then((response) => response.ok ? response.json() : Promise.reject())
      .then((data) => setTeams((data.teams || []).filter((team: any) => team.status === 'active' && team.leader_agent_id)))
      .catch(() => setTeams([]));
  }, []);

  useEffect(() => {
    if (!confirming || !previewTaskId || kind === 'member' || !assigneeId.trim()) {
      setPreview(null);
      setPreviewLoading(false);
      return;
    }
    let current = true;
    setPreviewLoading(true);
    fetch('/api/tasks/dispatch-preview', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ event: 'assign', task_id: previewTaskId,
        assignee_kind: kind, assignee_id: assigneeId, start: !parked }),
    }).then((response) => response.ok ? response.json() : Promise.reject())
      .then((data) => { if (current) setPreview(data); })
      .catch(() => { if (current) setPreview({ would_enqueue: false, reason: 'preview_unavailable' }); })
      .finally(() => { if (current) setPreviewLoading(false); });
    return () => { current = false; };
  }, [confirming, previewTaskId, kind, assigneeId, parked]);

  const activate = () => {
    if (!onSubmit) return;
    if (kind === 'member') { onSubmit(false); return; } // 人轨不弹确认、不产生 run
    setConfirming(true);
  };

  return (
    <div
      className="panel"
      style={{ marginTop: 8, padding: '8px 10px', display: 'flex', flexDirection: 'column', gap: 6 }}
      aria-label={uiText('指派负责人', 'Assign owner')}
    >
      <div className="toolbar">
        <span className="section-title" style={{ margin: 0 }}>{uiText('指派（三轨）', 'Assign task')}</span>
        {PICKER_KINDS.map((k) => (
          <button
            key={k}
            type="button"
            className={`chip${kind === k ? ' info' : ''}`}
            style={{ cursor: 'pointer' }}
            aria-pressed={kind === k}
            onClick={() => { setConfirming(false); onKindChange(k); }}
            title={KIND_HINT[k]}
          >
            {ASSIGNEE_KIND_LABEL[k]}
          </button>
        ))}
        {kind === 'team' ? <select aria-label={uiText('选择团队负责人', 'Choose team lead')} value={assigneeId} onChange={(e) => onIdChange(e.target.value)} style={{ fontSize: 12, padding: '3px 6px', width: 200 }}>
          <option value="">{uiText('选择可执行团队…', 'Choose an available team…')}</option>
          {teams.map((team) => <option key={team.id} value={team.id}>{team.name} · {team.leader_name || 'Leader'}</option>)}
        </select> : <input
          aria-label={uiText('负责人 ID', 'Assignee ID')}
          value={assigneeId}
          onChange={(e) => onIdChange(e.target.value)}
          placeholder={uiText('负责人 ID', 'Assignee ID')}
          style={{ fontSize: 12, padding: '3px 6px', width: 160 }}
        />}
        {onSubmit && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            disabled={busy || !assigneeId.trim()}
            onClick={activate}
          >
            {submitLabel}
          </button>
        )}
        {onCancel && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>
            {uiText('取消', 'Cancel')}
          </button>
        )}
      </div>
      {confirming && onSubmit && kind !== 'member' && (
        <AssignConfirm
          parked={parked}
          busy={busy}
          preview={preview}
          previewLoading={previewLoading}
          onStart={() => { setConfirming(false); onSubmit(true); }}
          onRegister={() => { setConfirming(false); onSubmit(false); }}
          onCancel={() => setConfirming(false)}
        />
      )}
      <p className="page-note">{KIND_NOTE[kind]}</p>
    </div>
  );
}
