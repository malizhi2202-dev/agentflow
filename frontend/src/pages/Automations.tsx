import { useTranslation } from '../language';
/**
 * 自动化中心（P3-1）——原型 `automations.html` 九节
 *
 * 结构：左清单（①）+ 右侧分节（② 三段构成 / ③ schedule / ④ webhook / ⑤ 执行模式 /
 * ⑥ 两级账本 + Replay / ⑦ 治理 / ⑧ 权限两本账 / ⑨ 基线对照）。
 *
 * 纪律（照 `.specs/ui-parity` 口径）：
 * - 页名由壳层 `.app-top h1.crumb` 承担，页内**不写 h1/h2**，节标题一律 `.section-title`；
 * - 每一节都有空态（没选中 / 没有触发器 / 没有运行史 / 没有投递记录），不许删节凑数；
 * - 写操作失败把后端 `detail` 原样显示，不改写成「保存成功」；
 * - 权限判定只展示后端算好的两本账（manage ⟂ run），前端不复制判定；
 * - webhook / schedule / 手动运行入队后由同一持久运行器执行；已结束的 webhook 投递可单独人工重放。
 * - 运行结果不明时仍 fail-closed；不会自动重放可能已产生副作用的运行。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, Plus, RefreshCw, Trash2 } from 'lucide-react';
import {
  AUTOMATION_HISTORY_PAGE_SIZE,
  useAutomations,
  type Automation,
  type AutomationDelivery,
  type AutomationRun,
  type Runbook,
  type RuleVersion,
} from '../stores/automations';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { safeFetch } from '../utils/requestDedup';
import { useProjects } from '../stores/projects';

const EXEC_MODE_LABEL: Record<string, string> = {
  create_issue: '创建任务',
  run_only: '派发执行任务',
};
const TZ_OPTIONS = ['Asia/Shanghai', 'America/New_York', 'Europe/Berlin'];
const MONO: React.CSSProperties = { fontFamily: 'var(--font-mono)', fontSize: 11 };
const MUTED: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 11.5 };
const INPUT: React.CSSProperties = {
  padding: '4px 8px', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)',
  background: 'var(--bg)', color: 'var(--text)', fontSize: 12,
};
const TEXTAREA: React.CSSProperties = { ...INPUT, width: '100%', minHeight: 46, resize: 'vertical' };

const EMPTY_RUNBOOK: Runbook = { goal: '', background: '', constraints: '', steps: '' };
const PAGE_TABS = [
  { id: 'list', label: '清单' },
  { id: 'configuration', label: '配置' },
  { id: 'triggers', label: '触发器' },
  { id: 'execution', label: '执行方式' },
  { id: 'records', label: '运行与投递' },
  { id: 'governance', label: '治理与权限' },
] as const;

/** ISO（含偏移）→ `MM-DD HH:mm`：按服务端给的墙钟切，不在浏览器时区里重算。 */
function fmtNextRun(iso: string): string {
  if (!iso || iso.length < 16) return iso || '—';
  return `${iso.slice(5, 10)} ${iso.slice(11, 16)}`;
}

/** 两版 spec 的 key 级只读对比（v25 R25-4）：added/removed/changed 三类；等值键不列。 */
function diffSpecs(a: Record<string, unknown>, b: Record<string, unknown>):
  { key: string; from: string; to: string; kind: 'removed' | 'added' | 'changed' }[] {
  const norm = (v: unknown) => JSON.stringify(v ?? null);
  const keys = Array.from(new Set([...Object.keys(a || {}), ...Object.keys(b || {})])).sort();
  const rows: { key: string; from: string; to: string; kind: 'removed' | 'added' | 'changed' }[] = [];
  for (const k of keys) {
    const inA = Object.prototype.hasOwnProperty.call(a || {}, k);
    const inB = Object.prototype.hasOwnProperty.call(b || {}, k);
    const sa = norm((a || {})[k]);
    const sb = norm((b || {})[k]);
    if (inA && !inB) rows.push({ key: k, from: sa, to: '—', kind: 'removed' });
    else if (!inA && inB) rows.push({ key: k, from: '—', to: sb, kind: 'added' });
    else if (sa !== sb) rows.push({ key: k, from: sa, to: sb, kind: 'changed' });
  }
  return rows;
}

/** 规则版本子节（节②内 · 原型 automations.html「每次改动存版本快照，可看 diff」）：
 *  v1…vN 列表 + 任选两版 key 级 diff **只读**——后端是只读账（无回滚端点），
 *  原型 toast 里的「回滚到 v1」未实现，如实标「只读 · 回滚未接入」，不造按钮。 */
function RuleVersionSection({ versions, current, readError }:
  { versions: RuleVersion[]; current: number; readError?: string | null }) {
  const uiText = useTranslation();
  const [fromSel, setFromSel] = useState('');
  const [toSel, setToSel] = useState('');
  const list = useMemo(() => [...versions].sort((x, y) => x.version - y.version), [versions]);
  const from = fromSel || (list.length > 1 ? String(list[list.length - 2].version)
    : (list.length === 1 ? String(list[0].version) : ''));
  const to = toSel || (list.length ? String(list[list.length - 1].version) : '');
  const va = list.find((v) => String(v.version) === from);
  const vb = list.find((v) => String(v.version) === to);
  const diffs = useMemo(() => (va && vb ? diffSpecs(va.spec ?? {}, vb.spec ?? {}) : []), [va, vb]);
  return (
    <div style={{ marginTop: 10 }}>
      <div className="toolbar">
        <span className="section-title">{uiText('规则版本', 'Rule version')}</span>
        <span className="chip mono">{uiText('版本', 'Version')} {list.length}</span>
        <span className="chip">当前 v{current}</span>
      </div>
      {readError ? (
        <p className="page-note" style={{ color: 'var(--orange)' }}>
          版本读取失败（{readError}），其他功能仍可使用。
        </p>
      ) : list.length === 0 ? (
        <p className="page-note">暂无版本记录，修改后将自动记录。</p>
      ) : (
        <>
          <table className="tbl compact" aria-label="规则版本清单">
            <thead><tr><th>{uiText('版本', 'Version')}</th><th>{uiText('变更理由', 'Reason for change')}</th><th>{uiText('创建人', 'Created by')}</th><th>{uiText('时间', 'Time')}</th></tr></thead>
            <tbody>
              {list.map((v) => (
                <tr key={v.id}>
                  <td style={MONO}>
                    v{v.version}
                    {v.version === current && <span className="chip ok" style={{ marginLeft: 6 }}>{uiText('当前', 'Current')}</span>}
                  </td>
                  <td style={{ fontSize: 11.5 }}>{v.reason || '—'}</td>
                  <td style={{ fontSize: 11 }}>{v.created_by || '—'}</td>
                  <td style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                    {v.created_at ? new Date(v.created_at).toLocaleString('zh-CN') : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="toolbar" style={{ marginTop: 6, gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <label style={MUTED} htmlFor="rv-from">对比</label>
            <select id="rv-from" style={INPUT} value={from} onChange={(e) => setFromSel(e.target.value)}>
              {list.map((v) => <option key={v.id} value={String(v.version)}>v{v.version}</option>)}
            </select>
            <span style={MUTED}>→</span>
            <select id="rv-to" aria-label="对比目标版本" style={INPUT} value={to} onChange={(e) => setToSel(e.target.value)}>
              {list.map((v) => <option key={v.id} value={String(v.version)}>v{v.version}</option>)}
            </select>
            <span className="chip">仅查看差异</span>
          </div>
          {from === to ? (
            <p className="page-note" style={{ marginTop: 4 }}>请选择不同版本进行对比。</p>
          ) : diffs.length === 0 ? (
            <p className="page-note" style={{ marginTop: 4 }}>v{from} → v{to} 规格逐键一致（只有理由/创建人不同）。</p>
          ) : (
            <table className="tbl compact" aria-label="规则版本 diff" style={{ marginTop: 4 }}>
              <thead><tr><th>{uiText('字段', 'Field')}</th><th>v{from}</th><th>v{to}</th><th>{uiText('变化', 'Change')}</th></tr></thead>
              <tbody>
                {diffs.map((d) => (
                  <tr key={d.key}>
                    <td style={MONO}>{d.key}</td>
                    <td style={{ ...MONO, color: 'var(--red)', wordBreak: 'break-all' }}>{d.from}</td>
                    <td style={{ ...MONO, color: 'var(--green)', wordBreak: 'break-all' }}>{d.to}</td>
                    <td>
                      <span className={'chip ' + (d.kind === 'changed' ? 'warn' : d.kind === 'added' ? 'ok' : 'bad')}>
                        {d.kind}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </div>
  );
}

function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  return iso.replace('T', ' ').slice(0, 16);
}

function rateText(rate: number | null): string {
  return rate == null ? '—' : `${(rate * 100).toFixed(1)}%`;
}

function statusChip(a: Automation) {
  if (a.status === 'archived') return <span className="chip">已归档</span>;
  if (a.breaker_open) return <span className="chip bad">熔断待人工恢复</span>;
  if (!a.enabled) return <span className="chip warn">暂停</span>;
  return <span className="chip ok">启用</span>;
}

function emptyRow(colSpan: number, text: string) {
  return (
    <tr>
      <td colSpan={colSpan} style={MUTED}>{text}</td>
    </tr>
  );
}

type AutomationsProps = {
  onOpenTask?: (taskId: number) => void;
  focusId?: number | null;
  onFocusHandled?: () => void;
};

export default function Automations({ onOpenTask, focusId, onFocusHandled }: AutomationsProps) {
  const uiText = useTranslation();
  const store = useAutomations();
  const { projects, fetchProjects } = useProjects();
  const usableProjects = useMemo(() => projects.filter((project) => project.can_use), [projects]);
  const {
    items, meta, breakerRule, payloadLimit, selectedId, detail, triggers, runs, runsTotal, runsPage,
    deliveries, deliveriesTotal, deliveriesPage,
    ruleVersions, ruleVersionsError,
    error, loading, notice, secretOnce, fetchAll, select, create, saveSections, pause, resume,
    archive, setBreaker, runNow: queueRunNow, replayDelivery, addTrigger, toggleTrigger, deleteTrigger, rotateTrigger, previewCron,
    fetchRuns, fetchDeliveries,
    grantCollaborator, revokeCollaborator,
    clearNotice,
  } = store;

  const [actionError, setActionError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<(typeof PAGE_TABS)[number]['id']>('list');
  const [listSearch, setListSearch] = useState('');
  const [listStatus, setListStatus] = useState('all');
  const [showCreate, setShowCreate] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [pendingReplayId, setPendingReplayId] = useState<number | null>(null);
  const [collaboratorCandidates, setCollaboratorCandidates] = useState<{ id: string; name: string; role: string }[]>([]);
  const [collaboratorUserId, setCollaboratorUserId] = useState('');

  // ② Runbook 本地草稿（只有点「保存这一段」才提交：三段互不覆盖）
  const [runbookDraft, setRunbookDraft] = useState<Runbook>(EMPTY_RUNBOOK);
  // ② 负责人草稿
  const [ownerDraft, setOwnerDraft] = useState({ owner_track: 'agent', owner_id_ref: '' });
  // ⑤ 执行模式草稿
  const [execDraft, setExecDraft] = useState('run_only');
  const [projectDraft, setProjectDraft] = useState('');
  // 新建表单
  const [form, setForm] = useState({
    name: '', owner_track: 'agent', owner_id_ref: '', exec_mode: 'run_only', project_id: '',
    runbook: { ...EMPTY_RUNBOOK },
  });
  // ③ schedule 新增表单（必须先预览 Next runs 才给保存）
  const [sched, setSched] = useState({ cron: '30 8 * * 1-5', timezone: 'Asia/Shanghai' });
  const [schedPreview, setSchedPreview] = useState<string[] | null>(null);
  // ④ webhook 新增表单（事件过滤：一行一个 `event` 或 `event:action1,action2`）
  const [hookFilter, setHookFilter] = useState('');

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      await fetchAll();
      if (cancelled || focusId == null) return;
      await select(focusId);
      if (cancelled) return;
      setActiveTab('configuration');
      onFocusHandled?.();
    })();
    return () => { cancelled = true; };
  }, [fetchAll, focusId, onFocusHandled, select]);

  useEffect(() => { void fetchProjects(); }, [fetchProjects]);

  useEffect(() => {
    let cancelled = false;
    if (!detail || !detail.permissions.manage_access?.allowed) {
      setCollaboratorCandidates([]);
      return () => { cancelled = true; };
    }
    void safeFetch(`/api/automations/${detail.id}/collaborator-candidates`).then((out) => {
      if (!cancelled) setCollaboratorCandidates(out.ok ? out.data?.users || [] : []);
    });
    return () => { cancelled = true; };
  }, [detail?.id, detail?.permissions.manage_access?.allowed]);

  // 选中行变了：把右侧草稿对齐到服务端当前值（否则保存会用旧值覆盖别段）
  useEffect(() => {
    if (!detail) return;
    setRunbookDraft({ ...EMPTY_RUNBOOK, ...(detail.runbook || {}) });
    setOwnerDraft({ owner_track: detail.owner_track, owner_id_ref: detail.owner_id_ref });
    setExecDraft(detail.exec_mode);
    setProjectDraft(detail.project_id == null ? '' : String(detail.project_id));
    setConfirmArchive(false);
    setSelectedRunId(null);
  }, [detail?.id, detail?.updated_at]);

  // 预览结果只对当前 cron/tz 有效：改任一段就作废（「不预览不给保存」）
  useEffect(() => { setSchedPreview(null); }, [sched.cron, sched.timezone]);

  const run = useCallback(async (fn: () => Promise<{ ok: boolean; error?: string }>) => {
    setActionError(null);
    clearNotice();
    const out = await fn();
    if (!out.ok) setActionError(out.error || '操作失败');
    return out;
  }, [clearNotice]);

  const scheduleTriggers = useMemo(() => triggers.filter((t) => t.kind === 'schedule'), [triggers]);
  const webhookTriggers = useMemo(() => triggers.filter((t) => t.kind === 'webhook'), [triggers]);
  const selectedRun: AutomationRun | null = useMemo(
    () => runs.find((r) => r.id === selectedRunId) || null, [runs, selectedRunId]);
  const filteredItems = useMemo(() => items.filter((item) => {
    const query = listSearch.trim().toLowerCase();
    const matchesQuery = !query || [item.name, item.owner_ref_name, item.owner_id_ref, item.trigger_summary]
      .some((value) => String(value || '').toLowerCase().includes(query));
    const matchesStatus = listStatus === 'all'
      || (listStatus === 'enabled' && item.enabled && item.status !== 'archived' && !item.breaker_open)
      || (listStatus === 'paused' && !item.enabled && item.status !== 'archived' && !item.breaker_open)
      || (listStatus === 'breaker' && item.breaker_open)
      || (listStatus === 'archived' && item.status === 'archived');
    return matchesQuery && matchesStatus;
  }), [items, listSearch, listStatus]);
  const itemPagination = useClientPagination(filteredItems, 20, `${listSearch}:${listStatus}`);
  const runPagination = {
    page: runsPage,
    pageCount: Math.max(1, Math.ceil(runsTotal / AUTOMATION_HISTORY_PAGE_SIZE)),
    total: runsTotal,
    setPage: (page: number) => { void fetchRuns(selectedId ?? undefined, page); },
  };
  const deliveryPagination = {
    page: deliveriesPage,
    pageCount: Math.max(1, Math.ceil(deliveriesTotal / AUTOMATION_HISTORY_PAGE_SIZE)),
    total: deliveriesTotal,
    setPage: (page: number) => { void fetchDeliveries(selectedId ?? undefined, page); },
  };
  const changeTab = (index: number) => setActiveTab(PAGE_TABS[index].id);

  // ── 写操作 ──────────────────────────────────────────────
  const submitRunbook = () => run(() => saveSections(detail!.id, { runbook: runbookDraft }));
  const submitOwner = () => run(() => saveSections(detail!.id, {
    owner_track: ownerDraft.owner_track, owner_id_ref: ownerDraft.owner_id_ref,
  }));
  const submitExecMode = () => run(() => saveSections(detail!.id, { exec_mode: execDraft }));
  const submitProjectBinding = () => run(() => saveSections(detail!.id, {
    project_id: projectDraft ? Number(projectDraft) : null,
  }));
  const submitRunNow = async () => {
    if (!detail) return;
    const out = await run(() => queueRunNow(detail.id));
    if (out.ok) setActiveTab('records');
  };

  const submitReplay = async (deliveryId: number) => {
    if (!detail || pendingReplayId != null) return;
    setActionError(null);
    setPendingReplayId(deliveryId);
    try {
      const out = await replayDelivery(detail.id, deliveryId);
      if (!out.ok) setActionError(out.error || '重放失败');
    } finally {
      setPendingReplayId(null);
    }
  };

  const doPreview = async () => {
    if (!detail) return;
    setActionError(null);
    const out = await previewCron(detail.id, sched.cron, sched.timezone);
    if (!out.ok) { setSchedPreview(null); setActionError(out.error || '预览失败'); return; }
    setSchedPreview(out.next_runs || []);
  };

  const addSchedule = () => run(() => addTrigger(detail!.id, {
    kind: 'schedule', cron: sched.cron.trim(), timezone: sched.timezone,
  }));

  const addWebhook = () => run(() => addTrigger(detail!.id, {
    kind: 'webhook', event_filter: parseFilter(hookFilter),
  }));

  const submitCreate = async () => {
    setActionError(null);
    if (!form.name.trim()) { setActionError('名称不能为空'); return; }
    if (!form.owner_id_ref.trim()) { setActionError('负责人不能为空：Agent 或 Squad 二轨各须指一个目标'); return; }
    if (!form.runbook.goal.trim()) { setActionError('Runbook 目标不能为空'); return; }
    const out = await create({
      name: form.name.trim(),
      runbook: form.runbook,
      owner_track: form.owner_track,
      owner_id_ref: form.owner_id_ref.trim(),
      exec_mode: form.exec_mode,
      project_id: form.project_id ? Number(form.project_id) : null,
    });
    if (out.ok) {
      setShowCreate(false);
      setForm({ name: '', owner_track: 'agent', owner_id_ref: '', exec_mode: 'run_only', project_id: '', runbook: { ...EMPTY_RUNBOOK } });
    } else {
      setActionError(out.error || '创建失败');
    }
  };

  return (
    <div>
      <div className="toolbar" role="tablist" aria-label="自动化中心分区" style={{ marginBottom: 10, overflowX: 'auto' }}>
        {PAGE_TABS.map((tab, index) => (
          <button key={tab.id} id={`automations-tab-${tab.id}`} role="tab"
                  aria-selected={activeTab === tab.id} aria-controls={`automations-panel-${tab.id}`}
                  disabled={tab.id !== 'list' && !detail}
                  tabIndex={activeTab === tab.id ? 0 : -1}
                  className={`btn btn-ghost btn-sm${activeTab === tab.id ? ' active' : ''}`}
                  style={{ color: activeTab === tab.id ? 'var(--blue)' : 'var(--text-secondary)',
                    fontWeight: activeTab === tab.id ? 600 : 400, borderBottom: activeTab === tab.id ? '2px solid var(--blue)' : '2px solid transparent', borderRadius: 0 }}
                  onClick={() => setActiveTab(tab.id)}
                  onKeyDown={(event) => {
                    let next: number | null = null;
                    if (event.key === 'ArrowRight') next = (index + 1) % PAGE_TABS.length;
                    else if (event.key === 'ArrowLeft') next = (index + PAGE_TABS.length - 1) % PAGE_TABS.length;
                    else if (event.key === 'Home') next = 0;
                    else if (event.key === 'End') next = PAGE_TABS.length - 1;
                    if (next === null || (PAGE_TABS[next].id !== 'list' && !detail)) return;
                    event.preventDefault();
                    changeTab(next);
                    document.getElementById(`automations-tab-${PAGE_TABS[next].id}`)?.focus();
                  }}>
            {tab.label}
          </button>
        ))}
      </div>
      {(actionError || error) && <div role="alert" className="page-note" style={{ color: 'var(--red)' }}>
        <AlertCircle size={14} /> {actionError || error}
      </div>}
      {notice && <p className="page-note" role="status">{notice}</p>}
      {secretOnce && <div className="page-note" role="status" style={{ ...MONO, wordBreak: 'break-all' }}>
        webhook URL（写-only · 只此一次）：{secretOnce.webhook_url}<br />{secretOnce.note}
      </div>}

      {/* 页级清单与新建入口（页名由壳层 crumb 承担） */}
      <div id="automations-panel-list" role="tabpanel" aria-labelledby="automations-tab-list"
           hidden={activeTab !== 'list'}>
      <section className="panel" aria-label="自动化清单（①）">
        <div className="toolbar">
          <span className="section-title">自动化规则</span>
          <span className="chip mono">规则 {meta.total}</span>
          <span className="chip ok">{uiText('启用', 'Enable')} {meta.enabled}</span>
          <span className="chip warn">{uiText('暂停', 'Pause')} {meta.paused}</span>
          {meta.breaker_open > 0 && <span className="chip bad">熔断 {meta.breaker_open}</span>}
          <span className="chip">{uiText('已归档', 'Archived')} {meta.archived}</span>
          <span className="grow" />
          <button className="btn btn-ghost btn-sm"
                  onClick={() => run(async () => { await fetchAll(); return { ok: true }; })} title={uiText('刷新', 'Refresh')}>
            <RefreshCw size={13} /> {uiText('刷新', 'Refresh')}
          </button>
          <button className="btn btn-primary btn-sm" onClick={() => setShowCreate((v) => !v)}
                  aria-expanded={showCreate}>
            <Plus size={13} /> {uiText('新建自动化', 'New automation')}
          </button>
        </div>

        <p className="page-note">归档会停止触发并保留运行记录。</p>

        <div className="list-toolbar" role="search" aria-label="筛选自动化规则">
          <label className="list-search">
            <input aria-label="搜索自动化规则" value={listSearch} onChange={(event) => setListSearch(event.target.value)} placeholder="搜索名称、负责人或触发器" />
          </label>
          <select aria-label="按状态筛选自动化规则" value={listStatus} onChange={(event) => setListStatus(event.target.value)}>
            <option value="all">{uiText('全部状态', 'All statuses')}</option><option value="enabled">{uiText('启用', 'Enable')}</option><option value="paused">{uiText('已暂停', 'Paused')}</option><option value="breaker">熔断</option><option value="archived">{uiText('已归档', 'Archived')}</option>
          </select>
          <span className="list-result-count">{filteredItems.length} 条规则</span>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table className="tbl compact" aria-label="自动化规则清单">
            <thead>
              <tr>
                <th scope="col">{uiText('名称', 'Name')}</th>
                <th scope="col">{uiText('负责人轨', 'Assignee type')}</th>
                <th scope="col">{uiText('触发器摘要', 'Trigger summary')}</th>
                <th scope="col">{uiText('执行模式', 'Execution mode')}</th>
                <th scope="col">{uiText('状态', 'Status')}</th>
                <th scope="col">{uiText('近 7d 失败率', '7-day failure rate')}</th>
                <th scope="col" style={{ textAlign: 'right' }}>{uiText('操作', 'Actions')}</th>
              </tr>
            </thead>
            <tbody>
              {itemPagination.items.map((a) => (
                <tr key={a.id}
                    style={{ background: selectedId === a.id ? 'var(--bg-selected)' : undefined }}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{a.name}</div>
                    <div style={MUTED}>
                      #{a.id} · v{a.spec_version} · 创建者 {a.owner_id}
                    </div>
                  </td>
                  <td>
                    <span className="chip mono">{a.owner_track}</span>
                    <div style={MUTED}>
                      {a.owner_id_ref}{a.owner_ref_name ? ` · ${a.owner_ref_name}` : ''}
                    </div>
                  </td>
                  <td title={a.trigger_summary}>
                    <div style={{ maxWidth: 190, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {a.trigger_summary}
                    </div>
                    <div style={MUTED}>
                      {a.next_runs.length > 0
                        ? `下次触发：${a.next_runs.map(fmtNextRun).join(' · ')}`
                        : '无未来触发'}
                    </div>
                  </td>
                  <td>{EXEC_MODE_LABEL[a.exec_mode] || a.exec_mode}</td>
                  <td>{statusChip(a)}</td>
                  <td>
                    <span className={`chip ${a.failure_7d.breaker_gate ? 'bad' : ''}`}>
                      {rateText(a.failure_7d.rate)}
                    </span>
                    <div style={MUTED}>
                      {a.failure_7d.failed} 败 / {a.failure_7d.sample} 完结
                      {a.failure_7d.breaker_gate ? ' · 命中熔断门' : ' · 样本不足不进熔断'}
                    </div>
                  </td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <button className="btn btn-ghost btn-sm" aria-pressed={selectedId === a.id}
                            aria-label={`选中 ${a.name}`}
                            onClick={() => run(async () => { await select(a.id); setActiveTab('configuration'); return { ok: true }; })}>
                      {uiText('详情', 'Details')}
                    </button>
                    {a.enabled
                      ? <button className="btn btn-ghost btn-sm" onClick={() => run(() => pause(a.id, '人工暂停'))}>{uiText('暂停', 'Pause')}</button>
                      : <button className="btn btn-ghost btn-sm"
                                disabled={a.status === 'archived'}
                                onClick={() => run(() => resume(a.id))}>{uiText('恢复', 'Resume')}</button>}
                  </td>
                </tr>
              ))}
              {filteredItems.length === 0 && !loading && emptyRow(7,
                listSearch || listStatus !== 'all' ? '没有符合条件的规则。' : '还没有规则，选择「新建自动化」开始配置。')}
              {loading && emptyRow(7, '读取中…')}
            </tbody>
          </table>
        </div>
        <Pagination {...itemPagination} pageSize={20} onPageChange={itemPagination.setPage} />

      </section>

      {/* 新建自动化（局部表单：三段仍各存各的账） */}
      {showCreate && (
        <section className="panel" aria-label={uiText('新建自动化', 'New automation')}>
          <div className="toolbar">
            <span className="section-title">新建自动化规则</span>
            <span className="grow" />
            <button className="btn btn-ghost btn-sm" onClick={() => setShowCreate(false)}>{uiText('取消', 'Cancel')}</button>
          </div>
          <div className="toolbar" style={{ flexWrap: 'wrap' }}>
            <input style={INPUT} aria-label="自动化名称" placeholder="名称（同工作区唯一）"
                   value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <select style={INPUT} aria-label={uiText('负责人轨', 'Assignee type')} value={form.owner_track}
                    onChange={(e) => setForm({ ...form, owner_track: e.target.value })}>
              <option value="agent">Agent（直接入队）</option>
              <option value="squad">Squad（给 leader 入队 leader 任务）</option>
            </select>
            <input style={INPUT} aria-label="负责人引用" placeholder={form.owner_track === 'agent' ? 'Agent id' : 'Squad slug'}
                   value={form.owner_id_ref} onChange={(e) => setForm({ ...form, owner_id_ref: e.target.value })} />
            <select style={INPUT} aria-label="新建自动化项目" value={form.project_id}
                    onChange={(e) => setForm({ ...form, project_id: e.target.value })}>
              <option value="">不关联项目</option>
              {usableProjects.map((project) => (
                <option key={project.id} value={String(project.id)}>{project.name}</option>
              ))}
            </select>
            <select style={INPUT} aria-label={uiText('执行模式', 'Execution mode')} value={form.exec_mode}
                    onChange={(e) => setForm({ ...form, exec_mode: e.target.value })}>
              <option value="run_only">run_only · 派发 Agent 执行任务</option>
              <option value="create_issue">create_issue · 建任务（讨论/状态/运行挂任务）</option>
            </select>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 8, marginTop: 6 }}>
            {(['goal', 'background', 'constraints', 'steps'] as const).map((k) => (
              <label key={k} style={{ display: 'block' }}>
                <span style={MUTED}>{RUNBOOK_LABEL[k]}</span>
                <textarea style={TEXTAREA} aria-label={`新建 Runbook ${RUNBOOK_LABEL[k]}`}
                          value={form.runbook[k]}
                          onChange={(e) => setForm({ ...form, runbook: { ...form.runbook, [k]: e.target.value } })} />
              </label>
            ))}
          </div>
          <div className="toolbar" style={{ marginTop: 6 }}>
            <button className="btn btn-primary btn-sm" onClick={submitCreate}>创建自动化</button>
            <span style={MUTED}>创建后可添加定时或 webhook 触发器。</span>
          </div>
        </section>
      )}
      </div>

      {!detail && activeTab === 'list' && (
        <section className="panel" aria-label="未选中自动化">
          <p className="page-note">
            从上方清单选择一条自动化，查看配置与运行记录。
          </p>
        </section>
      )}

      {detail && (
        <>
          <div id="automations-panel-configuration" role="tabpanel" aria-labelledby="automations-tab-configuration"
               hidden={activeTab !== 'configuration'}>
          {/* ② 三段构成 */}
          <section className="panel" aria-label="三段构成（②）">
            <div className="toolbar">
              <span className="section-title">规则配置</span>
              <span className="chip mono">{detail.name} · v{detail.spec_version}</span>
              <span className="chip">exec_mode {detail.exec_mode}</span>
              <span className="grow" />
              <span style={MUTED}>各部分独立保存</span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
              <div>
                <span className="section-title">执行手册 · Runbook</span>
                {(['goal', 'background', 'constraints', 'steps'] as const).map((k) => (
                  <label key={k} style={{ display: 'block', marginTop: 4 }}>
                    <span style={MUTED}>{RUNBOOK_LABEL[k]}</span>
                    <textarea style={TEXTAREA} aria-label={`Runbook ${RUNBOOK_LABEL[k]}`}
                              value={runbookDraft[k]}
                              onChange={(e) => setRunbookDraft({ ...runbookDraft, [k]: e.target.value })} />
                  </label>
                ))}
                <div className="toolbar" style={{ marginTop: 4 }}>
                  <button className="btn btn-primary btn-sm" onClick={submitRunbook}>保存 Runbook</button>
                  <span style={MUTED}>改完立即对<b>此后</b>触发生效，<b>不回溯</b>在途 run</span>
                </div>
              </div>

              <div>
                <span className="section-title">{uiText('负责人', 'Assignee')}</span>
                <div className="toolbar" style={{ marginTop: 4, flexWrap: 'wrap' }}>
                  <select style={INPUT} aria-label="负责人轨（编辑）" value={ownerDraft.owner_track}
                          onChange={(e) => setOwnerDraft({ ...ownerDraft, owner_track: e.target.value })}>
                    <option value="agent">Agent（直接入队；成本落该 Agent 归属团队）</option>
                    <option value="squad">Squad（给 leader 入队 leader 任务；成员不抢单）</option>
                  </select>
                  <input style={INPUT} aria-label="负责人引用（编辑）" value={ownerDraft.owner_id_ref}
                         onChange={(e) => setOwnerDraft({ ...ownerDraft, owner_id_ref: e.target.value })} />
                  <button className="btn btn-primary btn-sm" onClick={submitOwner}>保存负责人</button>
                </div>
                <p className="page-note">
                  每条规则只能指定一位负责人。
                  被引用目标归档 / 当前调用者不可调用 → <code>403 not_callable · assignee_archived</code>，
                  原样给出，不降级成「保存成功」。
                </p>

                <span className="section-title">触发器</span>
                <p className="page-note">
                  {uiText('当前', 'Current')} {detail.trigger_count} 个：{detail.trigger_summary}。
                  触发器控制自动化的启动时机。
                </p>
              </div>
            </div>

            <div style={{ marginTop: 10, paddingTop: 8, borderTop: '1px solid var(--border)' }}>
              <div className="toolbar" style={{ flexWrap: 'wrap' }}>
                <label style={{ display: 'grid', gap: 4 }}>
                  <span className="section-title">关联项目（可选）</span>
                  <select aria-label="自动化项目（编辑）" style={INPUT} value={projectDraft}
                          onChange={(e) => setProjectDraft(e.target.value)}>
                    <option value="">不关联项目</option>
                    {detail.project_id != null && !usableProjects.some((project) => project.id === detail.project_id) && (
                      <option value={String(detail.project_id)} disabled>
                        {detail.project_name ? `${detail.project_name}（当前不可使用）` : `项目不可用 · #${detail.project_id}`}
                      </option>
                    )}
                    {usableProjects.map((project) => (
                      <option key={project.id} value={String(project.id)}>{project.name}</option>
                    ))}
                  </select>
                </label>
                <button className="btn btn-primary btn-sm" onClick={submitProjectBinding}>保存项目关联</button>
                <span style={MUTED}>
                  当前：{detail.project_name || (detail.project_id == null ? '未关联' : `项目 #${detail.project_id}（无读取权限）`)}。
                  执行时会再次检查项目权限。
                </span>
              </div>
            </div>

            {/* v25 R25-4：规则版本账子节（接 GET /api/automations/{id}/rule-versions） */}
            <RuleVersionSection versions={ruleVersions} current={detail.spec_version} readError={ruleVersionsError} />
          </section>

          </div>

          <div id="automations-panel-triggers" role="tabpanel" aria-labelledby="automations-tab-triggers"
               hidden={activeTab !== 'triggers'}>
          {/* ③ schedule */}
          <section className="panel" aria-label="schedule 触发器（③）">
            <div className="toolbar">
              <span className="section-title">定时触发器 · 五段 Cron 和 IANA 时区</span>
              <span className="chip mono">{scheduleTriggers.length} {uiText('条', 'records')}</span>
              <span className="grow" />
              <span style={MUTED}>服务端解析；非法表达式 422 直给错因，不静默存成「永不触发」</span>
            </div>

            <div className="toolbar" style={{ flexWrap: 'wrap' }}>
              <input style={{ ...INPUT, fontFamily: 'var(--font-mono)' }} aria-label="cron（5 段 分 时 日 月 周）"
                     placeholder="30 8 * * 1-5" value={sched.cron}
                     onChange={(e) => setSched({ ...sched, cron: e.target.value })} />
              <select style={INPUT} aria-label="cron 时区" value={sched.timezone}
                      onChange={(e) => setSched({ ...sched, timezone: e.target.value })}>
                {TZ_OPTIONS.map((tz) => <option key={tz} value={tz}>{tz}</option>)}
              </select>
              <button className="btn btn-ghost btn-sm" onClick={doPreview}>预览 Next runs</button>
              <button className="btn btn-primary btn-sm" disabled={schedPreview == null}
                      title={schedPreview == null ? '不预览不给保存：先看接下来 3 次触发时刻' : '保存 schedule 触发器'}
                      onClick={addSchedule}>
                保存 schedule
              </button>
              <span style={MUTED}>5 段 = 分 时 日 月 周，没有秒位（最小粒度 1 分钟）；默认 Asia/Shanghai，非默认显式标注</span>
            </div>

            <div className="page-note" role="status">
              {schedPreview == null
                ? 'Next runs 预览（必显） · 修改后请重新预览，再保存。'
                : schedPreview.length === 0
                  ? '预览结果：无未来触发（该表达式在可预见窗口里不会命中）'
                  : `接下来 3 次：${schedPreview.map(fmtNextRun).join(' · ')}`}
            </div>

            <table className="tbl compact" aria-label="schedule 触发器列表">
              <thead>
                <tr>
                  <th scope="col">cron</th>
                  <th scope="col">{uiText('时区', 'Time zone')}</th>
                  <th scope="col">{uiText('Next runs（服务端算）', 'Next runs (server time)')}</th>
                  <th scope="col">{uiText('启停', 'Start/stop')}</th>
                  <th scope="col" style={{ textAlign: 'right' }}>{uiText('操作', 'Actions')}</th>
                </tr>
              </thead>
              <tbody>
                {scheduleTriggers.map((t) => (
                  <tr key={t.id}>
                    <td style={MONO}>{t.cron}</td>
                    <td>{t.timezone}</td>
                    <td>
                      {(t.next_runs || []).length > 0
                        ? <span style={MONO}>{(t.next_runs || []).map(fmtNextRun).join(' · ')}</span>
                        : <span style={MUTED}>—</span>}
                      {t.next_runs_note && <div style={MUTED}>{t.next_runs_note}</div>}
                    </td>
                    <td>
                      <button className="btn btn-ghost btn-sm" aria-pressed={t.enabled}
                              aria-label={`${t.enabled ? '停用' : '启用'} schedule ${t.cron}`}
                              onClick={() => run(() => toggleTrigger(detail.id, t.id, !t.enabled))}>
                        {t.enabled ? uiText('开', 'On') : uiText('关', 'Off')}
                      </button>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <button className="btn btn-ghost btn-sm" aria-label={`删除 schedule ${t.cron}`}
                              onClick={() => run(() => deleteTrigger(detail.id, t.id))}>
                        <Trash2 size={12} /> {uiText('删除', 'Delete')}
                      </button>
                    </td>
                  </tr>
                ))}
                {scheduleTriggers.length === 0 && emptyRow(5,
                  '还没有定时触发器。')}
              </tbody>
            </table>
          </section>

          {/* ④ webhook */}
          <section className="panel" aria-label="webhook 触发器（④）">
            <div className="toolbar">
              <span className="section-title">Webhook 触发器</span>
              <span className="chip mono">{webhookTriggers.length} {uiText('条', 'records')}</span>
              <span className="grow" />
              <span style={MUTED}>载荷 JSON ≤ {payloadLimit} 字节（{Math.round(payloadLimit / 1024)} KiB），超限 413</span>
            </div>

            <div className="toolbar" style={{ flexWrap: 'wrap' }}>
              <input style={{ ...INPUT, minWidth: 280 }} aria-label="webhook 事件过滤"
                     placeholder="事件过滤：一行一条，如 push 或 pull_request:opened,closed（留空 = 全收）"
                     value={hookFilter} onChange={(e) => setHookFilter(e.target.value)} />
              <button className="btn btn-primary btn-sm" onClick={addWebhook}>添加 webhook</button>
              <span style={MUTED}>空规则 = 全收（不是全拒）；任一行匹配即跑</span>
            </div>

            <table className="tbl compact" aria-label="webhook 触发器列表">
              <thead>
                <tr>
                  <th scope="col">{uiText('token（遮蔽）', 'Masked token')}</th>
                  <th scope="col">{uiText('载荷上限', 'Payload limit')}</th>
                  <th scope="col">{uiText('事件过滤', 'Event filter')}</th>
                  <th scope="col">{uiText('启停', 'Start/stop')}</th>
                  <th scope="col" style={{ textAlign: 'right' }}>{uiText('操作', 'Actions')}</th>
                </tr>
              </thead>
              <tbody>
                {webhookTriggers.map((t) => (
                  <tr key={t.id}>
                    <td style={MONO}>{t.secret_preview || '（已轮换）'}</td>
                    <td>{t.payload_limit_human}</td>
                    <td>
                      {(t.event_filter || []).length === 0
                        ? <span className="chip ok">全收</span>
                        : (t.event_filter || []).map((f, i) => (
                          <span className="chip mono" key={i}>
                            {f.event}{f.actions.length > 0 ? `:${f.actions.join(',')}` : ''}
                          </span>
                        ))}
                    </td>
                    <td>
                      <button className="btn btn-ghost btn-sm" aria-pressed={t.enabled}
                              aria-label={`${t.enabled ? '停用' : '启用'} webhook ${t.secret_preview}`}
                              onClick={() => run(() => toggleTrigger(detail.id, t.id, !t.enabled))}>
                        {t.enabled ? uiText('开', 'On') : uiText('关', 'Off')}
                      </button>
                    </td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                      <button className="btn btn-ghost btn-sm" aria-label={`Rotate webhook ${t.secret_preview}`}
                              title="换新 URL；旧 URL 立即失效（写-only 不回显）"
                              onClick={() => run(() => rotateTrigger(detail.id, t.id))}>
                        Rotate
                      </button>
                      <button className="btn btn-ghost btn-sm" aria-label={`删除 webhook ${t.secret_preview}`}
                              onClick={() => run(() => deleteTrigger(detail.id, t.id))}>
                        <Trash2 size={12} /> {uiText('删除', 'Delete')}
                      </button>
                    </td>
                  </tr>
                ))}
                {webhookTriggers.length === 0 && emptyRow(5,
                  '还没有 webhook 触发器：外部系统没有入口投递（投递记录也会是空态）。')}
              </tbody>
            </table>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10, marginTop: 8 }}>
              <div>
                <span className="section-title">六步事件推断（按序取第一个命中的）</span>
                <ol style={{ margin: '4px 0 0 16px', padding: 0, ...MUTED, fontSize: 12, lineHeight: 1.75 }}>
                  <li>载荷里的 <code>event</code> 字段（显式，最优先）</li>
                  <li><code>X-GitHub-Event</code> ＋ 正文 <code>action</code></li>
                  <li><code>X-Gitlab-Event</code></li>
                  <li><code>X-Event-Type</code></li>
                  <li>正文里的 <code>type</code> / <code>action</code></li>
                  <li>兜底 <code>webhook.received</code>（什么都没认出来，仍收、仍记账）</li>
                </ol>
                <p className="page-note">
                  重复请求：<code>Idempotency-Key</code> 使用已处理的值时返回 200 duplicate，不会再次运行；
                  <code>X-GitHub-Delivery</code> 另记一个去重键。<b>签名不符属「门」</b>，与业务失败分开显示。
                </p>
              </div>
              <div>
                <span className="section-title">响应语义：业务性「不跑」也回 200</span>
                <table className="tbl compact" aria-label="webhook 响应语义">
                  <thead>
                    <tr><th scope="col">{uiText('响应', 'Response')}</th><th scope="col">{uiText('含义', 'Meaning')}</th></tr>
                  </thead>
                  <tbody>
                    <tr><td><code>202</code> accepted</td><td>收下了并派生成运行；运行结果另在运行史里</td></tr>
                    <tr><td><code>200</code> skipped</td><td>规则在但这次不跑：触发器停用 / 规则暂停 / 熔断 / 归档</td></tr>
                    <tr><td><code>200</code> ignored</td><td>事件过滤未命中，看完就放下</td></tr>
                    <tr><td><code>200</code> duplicate</td><td>请求已处理，不会重复运行</td></tr>
                    <tr><td><code>400 / 401 / 404 / 413</code></td><td>技术性拒绝：非法 JSON / 签名不符 / token 失效 / 载荷超限</td></tr>
                  </tbody>
                </table>
                <p className="page-note">
                  为什么不跑也回 200：上游只对非 2xx 重试，把「过滤掉了」回成 4xx 会让 CI 反复重投。
                </p>
              </div>
            </div>

          </section>

          </div>
          <div id="automations-panel-execution" role="tabpanel" aria-labelledby="automations-tab-execution"
               hidden={activeTab !== 'execution'}>
          {/* ⑤ 执行模式 */}
          <section className="panel" aria-label="执行模式（⑤）">
            <div className="toolbar">
              <span className="section-title">{uiText('执行模式', 'Execution mode')}</span>
              <span className="grow" />
              <span className="chip mono">{uiText('当前', 'Current')} {detail.exec_mode}</span>
              <button className="btn btn-primary btn-sm" onClick={submitRunNow}
                      disabled={!detail.permissions.run.allowed}
                      title={detail.permissions.run.allowed ? '立即按当前规则运行' : detail.permissions.run.detail}>
                立即运行
              </button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10 }}>
              <label style={{ display: 'block', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 8 }}>
                <input type="radio" name="exec-mode" value="create_issue" aria-label="执行模式 create_issue"
                       checked={execDraft === 'create_issue'}
                       onChange={() => setExecDraft('create_issue')} />{' '}
                <b>create_issue</b>（建任务）
                <p className="page-note">
                  给<b>需要人持续跟进</b>的活：创建协作任务，触发记录在任务建立并派发后完成；后续讨论、状态和执行记录继续挂在任务上。
                  触发时负责人离线也<b>照建任务</b>（<code>runtime_offline</code> 暂存不丢），没有结果时人仍可接手。
                </p>
              </label>
              <label style={{ display: 'block', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 8 }}>
                <input type="radio" name="exec-mode" value="run_only" aria-label="执行模式 run_only"
                       checked={execDraft === 'run_only'}
                       onChange={() => setExecDraft('run_only')} />{' '}
                <b>run_only</b>（派发执行任务）
                <p className="page-note">
                  给希望自动派给 Agent 执行的活：创建并派发一条 Agent 任务；自动化运行会跟踪任务直到完成、失败或停止，任务详情可查看执行对话和日志。
                  负责人运行时离线时任务保留在队列，恢复后继续；不创建额外的 issue。
                </p>
              </label>
            </div>
            <div className="toolbar" style={{ marginTop: 6 }}>
              <button className="btn btn-primary btn-sm" onClick={submitExecMode}>保存执行模式</button>
              <span style={MUTED}>成功率仅统计已完成和失败的运行。</span>
            </div>
          </section>

          </div>

          <div id="automations-panel-records" role="tabpanel" aria-labelledby="automations-tab-records"
               hidden={activeTab !== 'records'}>
          {/* ⑥ 两级账本 + Replay */}
          <section className="panel" aria-label="两级账本（⑥）">
            <div className="toolbar">
              <span className="section-title">运行与投递记录</span>
              <span className="grow" />
              <span className="chip mono">{uiText('运行', 'Run')} {runsTotal}</span>
              <span className="chip mono">投递 {deliveriesTotal}</span>
            </div>

            <span className="section-title">{uiText('运行记录', 'Run history')}</span>
            <table className="tbl compact" aria-label="自动化运行史">
              <thead>
                <tr>
                  <th scope="col">{uiText('触发源', 'Trigger source')}</th>
                  <th scope="col">{uiText('时间', 'Time')}</th>
                  <th scope="col">{uiText('状态', 'Status')}</th>
                  <th scope="col">{uiText('汇总 / 失败原因', 'Summary / failure reason')}</th>
                  <th scope="col">{uiText('规则版本', 'Rule version')}</th>
                  <th scope="col" style={{ textAlign: 'right' }}>{uiText('详情', 'Details')}</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r: AutomationRun) => (
                  <tr key={r.id} style={{ background: selectedRunId === r.id ? 'var(--bg-selected)' : undefined }}>
                    <td>{r.trigger_label}</td>
                    <td style={MONO}>{fmtTime(r.started_at)}</td>
                    <td>
                      <span className={`chip ${r.next_retry_at ? 'warn' : r.status === 'failed' ? 'bad' : r.status === 'completed' ? 'ok' : ''}`}>
                        {r.next_retry_at ? '等待恢复重试' : r.status}
                      </span>
                    </td>
                    <td>
                      {r.summary || '—'}
                      {r.next_retry_at && (
                        <div style={{ color: 'var(--orange)', fontSize: 11 }}>
                          已排第 {r.attempt_count} 次恢复重试 · 下次重试：{fmtTime(r.next_retry_at)}
                        </div>
                      )}
                      {r.error && !r.next_retry_at && (
                        <div style={{ color: 'var(--red)', fontSize: 11 }}>
                          [{r.error_kind === 'gate' ? '门' : r.error_kind === 'work' ? '活' : uiText('失败', 'Failed')}] {r.error}
                        </div>
                      )}
                    </td>
                    <td style={MONO}>v{r.spec_version}</td>
                    <td style={{ textAlign: 'right' }}>
                  <button className="btn btn-ghost btn-sm" aria-label={`查看运行详情 ${r.id}`}
                          onClick={() => setSelectedRunId(r.id)}>{uiText('详情', 'Details')}</button>
                    </td>
                  </tr>
                ))}
                {runsTotal === 0 && emptyRow(6, '这条规则还没有运行记录。')}
              </tbody>
            </table>
            <Pagination {...runPagination} pageSize={AUTOMATION_HISTORY_PAGE_SIZE} onPageChange={runPagination.setPage} />

            <span className="section-title" style={{ display: 'block', marginTop: 8 }}>
              投递记录
            </span>
            <table className="tbl compact" aria-label="webhook 投递记录">
              <thead>
                <tr>
                  <th scope="col">{uiText('投递号', 'Delivery ID')}</th>
                  <th scope="col">{uiText('解析后事件', 'Parsed event')}</th>
                  <th scope="col">{uiText('响应', 'Response')}</th>
                  <th scope="col">{uiText('载荷', 'Payload')}</th>
                  <th scope="col">{uiText('去重信息', 'Deduplication')}</th>
                  <th scope="col">{uiText('时间 / 失败原因', 'Time / failure reason')}</th>
                  <th scope="col">{uiText('关联运行 / 操作', 'Related run / actions')}</th>
                </tr>
              </thead>
              <tbody>
                {deliveries.map((d: AutomationDelivery) => (
                  <tr key={d.id}>
                    <td style={MONO}>d-{d.id}</td>
                    <td>{d.event || '—'}</td>
                    <td>
                      <span className={`chip ${d.response_code >= 400 ? 'bad' : d.status === 'accepted' ? 'ok' : ''}`}>
                        {d.response_code} {d.status}
                      </span>
                    </td>
                    <td style={MONO}>{d.payload_bytes} B</td>
                    <td style={MONO}>{d.dedup_key || '—'}</td>
                    <td>
                      <span style={MONO}>{fmtTime(d.received_at)}</span>
                      {d.error && <div style={{ color: 'var(--red)', fontSize: 11 }}>{d.error}</div>}
                    </td>
                    <td>
                      <div style={MONO}>
                        {d.run_id ? `run #${d.run_id}` : '—'}
                        {d.replayed_from != null && <div>
                          {d.status === 'duplicate' ? '重复自' : '重放自'} d-{d.replayed_from}
                        </div>}
                      </div>
                      {d.replayable ? (
                        <button className="btn btn-ghost btn-sm" style={{ marginTop: 4 }}
                          disabled={pendingReplayId != null}
                          aria-label={`重放投递 d-${d.id}`}
                          onClick={() => void submitReplay(d.id)}>
                          {pendingReplayId === d.id ? '正在排队…' : '重放'}
                        </button>
                      ) : d.replay_block_reason ? (
                        <span title={d.replay_block_reason} style={{ color: 'var(--text-muted)', fontSize: 11 }}>
                          {d.replay_block_reason}
                        </span>
                      ) : null}
                    </td>
                  </tr>
                ))}
                {deliveriesTotal === 0 && emptyRow(7,
                  '没有投递记录（这条规则没有 webhook 触发器，或还没人投过；空态不放 0 条假数据）。')}
              </tbody>
            </table>
            <Pagination {...deliveryPagination} pageSize={AUTOMATION_HISTORY_PAGE_SIZE} onPageChange={deliveryPagination.setPage} />

            <span className="section-title" style={{ display: 'block', marginTop: 8 }}>{uiText('运行详情', 'Run details')}</span>
            {selectedRun ? (
              <div className="page-note" style={{ borderLeft: '2px solid var(--border)', paddingLeft: 8 }}>
                <div style={MONO}>run #{selectedRun.id} · {selectedRun.trigger_label} · {selectedRun.next_retry_at ? '等待恢复重试' : selectedRun.status} · v{selectedRun.spec_version}</div>
                <div>{uiText('开始', 'Start')} {fmtTime(selectedRun.started_at)} / 结束 {fmtTime(selectedRun.finished_at)}</div>
                {selectedRun.next_retry_at && <div style={{ color: 'var(--orange)' }}>
                  已排第 {selectedRun.attempt_count} 次恢复重试 · 下次重试：{fmtTime(selectedRun.next_retry_at)}
                </div>}
                <div>汇总：{selectedRun.summary || '—'}</div>
                {selectedRun.error && !selectedRun.next_retry_at && <div style={{ color: 'var(--red)' }}>失败原因：{selectedRun.error}</div>}
                {selectedRun.task_id && <button className="btn btn-ghost btn-sm" style={{ marginTop: 6 }}
                    onClick={() => onOpenTask?.(selectedRun.task_id!)}>
                  {uiText('打开任务 #', 'Open task #')}{selectedRun.task_id}
                </button>}
              </div>
            ) : (
              <p className="page-note">选择一条运行记录查看详情。</p>
            )}
          </section>

          </div>

          <div id="automations-panel-governance" role="tabpanel" aria-labelledby="automations-tab-governance"
               hidden={activeTab !== 'governance'}>
          {/* ⑦ 失败治理 */}
          <section className="panel" aria-label="失败治理（⑦）">
            <div className="toolbar">
              <span className="section-title">运行控制</span>
              <span className="grow" />
              <span style={MUTED}>{breakerRule}</span>
            </div>
            <table className="tbl compact" aria-label="失败治理三态">
              <thead>
                <tr>
                  <th scope="col">{uiText('方式', 'Method')}</th>
                  <th scope="col">{uiText('条件', 'Condition')}</th>
                  <th scope="col">{uiText('停了什么（后果）', 'What stopped and why')}</th>
                  <th scope="col">{uiText('怎么恢复', 'How to resume')}</th>
                  <th scope="col" style={{ textAlign: 'right' }}>{uiText('操作', 'Actions')}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>失败率熔断（自动）</td>
                  <td style={MUTED}>{breakerRule}</td>
                  <td>暂停后不再启动新的运行{detail.breaker_reason ? `（原因：${detail.breaker_reason}）` : ''}</td>
                  <td>问题处理后需人工恢复。</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    {detail.breaker_open
                      ? <button className="btn btn-ghost btn-sm"
                                onClick={() => run(() => setBreaker(detail.id, false, ''))}>复位熔断</button>
                      : <button className="btn btn-ghost btn-sm"
                                onClick={() => run(() => setBreaker(detail.id, true, '人工演练熔断门'))}>打开熔断</button>}
                  </td>
                </tr>
                <tr>
                  <td>手动暂停（人）</td>
                  <td style={MUTED}>由有管理权限的成员暂停</td>
                  <td>暂停后不再启动新的运行；已开始的运行会继续完成。</td>
                  <td>人工恢复{detail.paused_reason && !detail.breaker_open ? `（暂停原因：${detail.paused_reason}）` : ''}</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    {detail.enabled
                      ? <button className="btn btn-ghost btn-sm" onClick={() => run(() => pause(detail.id, '人工暂停'))}>{uiText('暂停', 'Pause')}</button>
                      : <button className="btn btn-ghost btn-sm" disabled={detail.status === 'archived'}
                                onClick={() => run(() => resume(detail.id))}>{uiText('恢复', 'Resume')}</button>}
                  </td>
                </tr>
                <tr>
                  <td>{uiText('归档', 'Archive')}</td>
                  <td style={MUTED}>停止后续触发并保留历史</td>
                  <td>停止后续触发，历史运行与投递记录仍可查看。</td>
                  <td>归档后不可恢复；需要时请新建规则。</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    {detail.status === 'archived'
                      ? <span className="chip">{uiText('已归档', 'Archived')}</span>
                      : confirmArchive
                        ? (
                          <span style={{ whiteSpace: 'nowrap' }}>
                            <button className="btn btn-primary btn-sm"
                                    onClick={() => run(() => archive(detail.id, '页面归档'))}>{uiText('确认归档', 'Confirm archive')}</button>
                            <button className="btn btn-ghost btn-sm" onClick={() => setConfirmArchive(false)}>{uiText('取消', 'Cancel')}</button>
                          </span>
                        )
                        : <button className="btn btn-ghost btn-sm" onClick={() => setConfirmArchive(true)}>归档…</button>}
                  </td>
                </tr>
              </tbody>
            </table>
            <p className="page-note">负责人失效时规则将暂停。更换负责人后可重新启用。</p>
          </section>

          {/* ⑧ 权限两本账 */}
          <section className="panel" aria-label="权限两本账（⑧）">
            <div className="toolbar">
              <span className="section-title">{uiText('权限', 'Permissions')}</span>
              <span className="grow" />
              <span style={MUTED}>管理权限与运行权限分别显示。</span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10 }}>
              <div style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 8 }}>
                <span className="section-title">规则管理</span>
                <div style={{ marginTop: 4 }}>
                  <span className={`chip ${detail.permissions.manage.allowed ? 'ok' : 'bad'}`}>
                    {detail.permissions.manage.allowed ? 'allowed' : detail.permissions.manage.reason}
                  </span>
                  <div style={MUTED}>{detail.permissions.manage.detail}</div>
                  <div style={MONO}>创建者：{detail.owner_id}</div>
                </div>
                <p className="page-note">
                  管理权限控制规则编辑、启停和归档；只读成员无法执行这些操作。
                </p>
              </div>
              <div style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 8 }}>
                <span className="section-title">协作者授权</span>
                <div style={{ marginTop: 4 }}>
                  <span className={`chip ${detail.permissions.manage_access?.allowed ? 'ok' : 'bad'}`}>
                    {detail.permissions.manage_access?.allowed ? '可以授权' : '无授权管理权'}
                  </span>
                  <div style={MUTED}>{detail.permissions.manage_access?.detail || '仅拥有者或管理员可以授权和撤销协作者。'}</div>
                </div>
              </div>
              <div style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 8 }}>
                <span className="section-title">{uiText('运行状态', 'Run status')}</span>
                <div style={{ marginTop: 4 }}>
                  <span className={`chip ${detail.permissions.run.allowed ? 'ok' : 'bad'}`}>
                    {detail.permissions.run.allowed ? '可运行' : `暂不可运行 · ${detail.permissions.run.reason}`}
                  </span>
                  <div style={MUTED}>{detail.permissions.run.detail}</div>
                </div>
                <p className="page-note">
                  自动化运行仍受负责人状态和运行权限限制。
                </p>
              </div>
            </div>
            <section aria-label="自动化协作者" style={{ marginTop: 14, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
              <div className="toolbar">
                <span className="section-title">{uiText('协作者', 'Collaborators')}</span>
                <span className="chip">{(detail.collaborators || []).length} {uiText('人', 'people')}</span>
                <span className="grow" />
                <span style={MUTED}>协作者可编辑、运行和管理触发器；只有拥有者或管理员能授权他人。</span>
              </div>
              {(detail.collaborators || []).length > 0 ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, margin: '8px 0' }}>
                  {(detail.collaborators || []).map((member) => (
                    <div key={member.user_id} className="chip" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                      <span>{member.name} <span style={MUTED}>({member.user_id})</span></span>
                      {detail.permissions.manage_access?.allowed && (
                        <button className="btn btn-ghost btn-sm" aria-label={`撤销协作者 ${member.user_id}`}
                                onClick={() => run(() => revokeCollaborator(detail.id, member.user_id))}>
                          {uiText('撤销', 'Undo')}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              ) : <p className="page-note">尚未添加协作者。</p>}
              {detail.permissions.manage_access?.allowed && (
                <div className="toolbar" style={{ flexWrap: 'wrap' }}>
                  <select aria-label="选择自动化协作者" style={INPUT} value={collaboratorUserId}
                          onChange={(event) => setCollaboratorUserId(event.target.value)}>
                    <option value="">选择一个有效用户</option>
                    {collaboratorCandidates.filter((candidate) =>
                      !(detail.collaborators || []).some((member) => member.user_id === candidate.id),
                    ).map((candidate) => (
                      <option key={candidate.id} value={candidate.id}>
                        {candidate.name} · {candidate.id} · {candidate.role}
                      </option>
                    ))}
                  </select>
                  <button className="btn btn-primary btn-sm" disabled={!collaboratorUserId}
                          onClick={() => run(async () => {
                            const out = await grantCollaborator(detail.id, collaboratorUserId);
                            if (out.ok) setCollaboratorUserId('');
                            return out;
                          })}>
                    添加协作者
                  </button>
                </div>
              )}
            </section>
          </section>

          </div>
        </>
      )}
    </div>
  );
}

const RUNBOOK_LABEL: Record<'goal' | 'background' | 'constraints' | 'steps', string> = {
  goal: '目标（做成什么 · 可判成败）',
  background: '背景（为什么这么干 · 上下文指针）',
  constraints: '约束（不许碰什么）',
  steps: '步骤（有序 · 可偏离但须在结论里说明）',
};

/** 事件过滤输入：一行一条；`event` 或 `event:action1,action2`；空 = 全收。 */
function parseFilter(raw: string): { event: string; actions: string[] }[] {
  return raw
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [event, actions] = line.split(':');
      return {
        event: (event || '').trim(),
        actions: (actions || '').split(',').map((a) => a.trim()).filter(Boolean),
      };
    })
    .filter((row) => row.event.length > 0);
}
