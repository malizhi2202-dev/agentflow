import { useTranslation } from '../language';
import ReactMarkdown from 'react-markdown';
import { safeFetch } from '../utils/requestDedup';
import { useProjects } from '../stores/projects';
import '../styles/inbox-operations.css';
import { utcTimestamp } from '../utils/utcTimestamp';
import { useEffect, useId, useRef, useState } from 'react';
import { AlertCircle, Archive, Bell, Check, RefreshCw } from 'lucide-react';
import { STATUS_LABEL, useCollab, type InboxArchiveFilters, type InboxEntry, type TaskPriorityLevel } from '../stores/collab';
import { TASK_PRIORITY_LABEL, TASK_PRIORITY_OPTIONS } from '../components/task/axis';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

const EVENT_LABEL: Record<string, string> = {
  assigned: '指派给我', unassigned: '取消指派', mentioned: '被提及', comment: '新评论',
  status: '状态变化', priority: '优先级变化', date: '日期变化', reactions: '回应',
  task_failed: '运行失败', quick_create: '快速创建', automation: '自动化',
  approval: '审批', group_mention: '群 @我', review_requested: '请求评审',
};

function eventPillClass(entry: InboxEntry): string {
  if (entry.has_failure || entry.event_type === 'task_failed') return 'pill-danger';
  if (entry.event_type === 'approval') return 'pill-warning';
  if (entry.event_type === 'mentioned' || entry.event_type === 'group_mention') return 'pill-ai';
  if (entry.event_type === 'assigned' || entry.action_required) return 'pill-accent';
  return 'pill-success';
}

const PREFERENCE_GROUPS = [
  ['assignments', '任务指派'], ['status_changes', '任务状态变化'],
  ['comments', '任务评论'], ['mentions', '@提及'], ['updates', '优先级与日期更新'],
  ['agent_activity', 'Agent 执行活动'], ['system_notifications', '系统通知横幅'],
] as const;

type ArchiveFacets = { statuses: Record<string, number>; priorities: Record<string, number>; actors: Record<string, number>; unread_count: number };
const EMPTY_ARCHIVE_FILTERS: InboxArchiveFilters = { statuses: [], priorities: [], actors: [], unreadOnly: false };

function actorLabel(key: string): string {
  if (key === 'unknown') return '未知触发者';
  if (key === 'system') return '系统';
  const [kind, ...id] = key.split(':');
  return kind === 'agent' ? `Agent #${id.join(':')}` : `成员 ${id.join(':')}`;
}

function NotificationBody({ body }: { body: string }) {
  const uiText = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const bodyId = useId();
  const long = body.length > 180 || body.split('\n').length > 4;
  const preview = body.replace(/\s+/g, ' ').trim().slice(0, 160);
  return <div style={{ marginTop: 3 }}>
    <div id={bodyId} className="secondary" style={{ fontSize: 12.5, lineHeight: 1.6,
      whiteSpace: long && !expanded ? 'normal' : 'pre-wrap', overflowWrap: 'anywhere' }}>
      {long && !expanded ? `${preview}…` : body}
    </div>
    {long && <button type="button" className="btn btn-ghost btn-sm"
      aria-expanded={expanded} aria-controls={bodyId}
      onKeyDown={event => event.stopPropagation()}
      onClick={event => { event.stopPropagation(); setExpanded(value => !value); }}>
      {expanded ? uiText('收起全文', 'Show less') : uiText('展开全文', 'Read more')}
    </button>}
  </div>;
}

function Row({ entry, onOpenTask, onOpenAutomation, onNavigate, archiveFilters }: {
  entry: InboxEntry;
  onOpenTask?: (id: number) => void;
  onOpenAutomation?: (id: number) => void;
  onNavigate?: (page: string) => void;
  archiveFilters?: InboxArchiveFilters;
}) {
  const uiText = useTranslation();
  const readItem = useCollab((s) => s.readItem);
  const unreadItem = useCollab((s) => s.unreadItem);
  const archiveItem = useCollab((s) => s.archiveItem);
  const unarchiveItem = useCollab((s) => s.unarchiveItem);
  const [err, setErr] = useState<string | null>(null);

  const run = async (fn: () => Promise<{ ok: boolean; error?: string }>) => {
    setErr(null);
    const out = await fn();
    if (!out.ok) setErr(out.error || '操作失败');
  };

  const canOpen = Boolean(
    (entry.automation_id != null && onOpenAutomation)
    || (entry.work_item_id != null && onOpenTask)
    || (entry.event_type === 'approval' && onNavigate)
    || (entry.event_type === 'group_mention' && onNavigate)
  );

  const handleOpen = () => {
    if (!entry.read) {
      void readItem(entry.id, archiveFilters);
    }
    if (entry.event_type === 'approval' && onNavigate) {
      onNavigate('approvals');
      return;
    }
    if (entry.event_type === 'group_mention' && onNavigate) {
      onNavigate('chat');
      return;
    }
    if (entry.automation_id != null && onOpenAutomation) {
      onOpenAutomation(entry.automation_id);
      return;
    }
    if (entry.work_item_id != null && onOpenTask) {
      onOpenTask(entry.work_item_id);
    }
  };

  return (
    <div
      className="action-row"
      role={canOpen ? 'button' : undefined}
      tabIndex={canOpen ? 0 : undefined}
      onClick={canOpen ? handleOpen : undefined}
      onKeyDown={canOpen ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); handleOpen(); } } : undefined}
      style={{
        alignItems: 'flex-start',
        cursor: canOpen ? 'pointer' : 'default',
        background: entry.read ? 'transparent' : 'var(--bg-selected, #E5EEFF)',
      }}
    >
      <span
        aria-hidden
        className={`status-dot ${entry.read ? 'dot-muted' : entry.has_failure ? 'dot-danger' : 'dot-accent'}`}
        style={{ marginTop: 7 }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className={`pill ${eventPillClass(entry)}`} style={{ fontSize: 11 }}>
            {EVENT_LABEL[entry.event_type] || entry.event_type}
          </span>
          <strong style={{ fontWeight: entry.read ? 500 : 650, fontSize: 13 }}>{entry.title || '（无标题）'}</strong>
          {entry.merged_count > 1 && (
            <span className="pill pill-neutral" style={{ fontSize: 10.5 }}>合并 {entry.merged_count} {uiText('条', 'records')}</span>
          )}
          {entry.has_failure && <span className="pill pill-danger" style={{ fontSize: 10.5 }}>{uiText('失败', 'Failed')}</span>}
        </div>
        {entry.body && <NotificationBody key={entry.body} body={entry.body} />}
        <div className="muted" style={{ fontSize: 11.5, marginTop: 3 }}>
          {entry.automation_id != null
            ? `自动化 #${entry.automation_id}`
            : entry.event_type === 'approval'
              ? '审批中心'
              : entry.event_type === 'group_mention'
                ? '对话中心'
                : `任务 #${entry.work_item_id ?? '—'}`}
          {' · '}{entry.updated_at ? utcTimestamp(entry.updated_at).toLocaleString() : ''}
        </div>
        {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 11.5, marginTop: 4 }}>{err}</div>}
      </div>
      <div
        style={{ display: 'flex', gap: 6, flexShrink: 0, alignItems: 'center' }}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
      >
        {canOpen && (
          <button type="button" className="btn btn-sm" onClick={handleOpen}
            aria-label={entry.automation_id != null ? `打开自动化 #${entry.automation_id}`
              : entry.work_item_id != null ? `打开任务 #${entry.work_item_id}` : '打开通知详情'}>
            前往 →
          </button>
        )}
        {entry.read ? (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => run(() => unreadItem(entry.id, archiveFilters))} title={uiText('标为未读', 'Mark unread')}>{uiText('未读', 'Unread')}</button>
        ) : (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => run(() => readItem(entry.id, archiveFilters))} title="标为已读">
            <Check size={13} />
          </button>
        )}
        {entry.archived ? (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => run(() => unarchiveItem(entry.id, archiveFilters))} title="取消归档">
            <Archive size={13} />
          </button>
        ) : (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => run(() => archiveItem(entry.id, archiveFilters))} title="归档通知">
            <Archive size={13} />
          </button>
        )}
      </div>
    </div>
  );
}

export default function Inbox({ onOpenTask, onOpenAutomation, onNavigate }: {
  onOpenTask?: (id: number) => void;
  onOpenAutomation?: (id: number) => void;
  onNavigate?: (page: string) => void;
}) {
  const uiText = useTranslation();
  const {
    actionRequired, muted, unreadCount, inboxLoading, inboxError,
    inboxTotal, inboxOffset, inboxHasMore, fetchInbox, readAll, archiveRead,
  } = useCollab();
  const projects = useProjects(state => state.projects);
  const storedTasks = useCollab(state => state.tasks);
  const [taskDetails, setTaskDetails] = useState<Record<number, { id: number; project_id: number | null; status: string }>>({});
  const tasks = [...Object.values(taskDetails), ...storedTasks];
  const taskIds = [...new Set([...actionRequired, ...muted].map(entry => entry.work_item_id).filter((id): id is number => id != null))].sort((a,b) => a-b).join(',');
  useEffect(() => { void useProjects.getState().fetchProjects(); }, []);
  useEffect(() => { let active = true; setTaskDetails({});
    void Promise.all(taskIds.split(',').filter(Boolean).map(async id => { const result = await safeFetch(`/api/tasks/${id}`); return result.ok ? result.data?.task : null; })).then(rows => { if (active) setTaskDetails(Object.fromEntries(rows.filter(Boolean).map(task => [task.id, task]))); });
    return () => { active = false; };
  }, [taskIds]);
  const [search, setSearch] = useState('');
  const groupFor = (entry: InboxEntry) => { const projectId = tasks.find(task => task.id === entry.work_item_id)?.project_id; return projects.find(project => project.id === projectId)?.name || (entry.work_item_id != null ? '任务通知' : '自动化与协作通知'); };
  const [allView, setAllView] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [archiveView, setArchiveView] = useState(false);
  const [archivePage, setArchivePage] = useState(0);
  const [archiveFilters, setArchiveFilters] = useState<InboxArchiveFilters>(EMPTY_ARCHIVE_FILTERS);
  const [archiveFacets, setArchiveFacets] = useState<ArchiveFacets | null>(null);
  const [archiveFacetsLoading, setArchiveFacetsLoading] = useState(false);
  const [archiveFacetsError, setArchiveFacetsError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [preferencesOpen, setPreferencesOpen] = useState(false);
  const [preferences, setPreferences] = useState<Record<string, string>>({});
  const [preferenceError, setPreferenceError] = useState<string | null>(null);
  const [preferencesLoading, setPreferencesLoading] = useState(false);
  const preferenceWriteVersions = useRef<Record<string, number>>({});
  const actionRows = archiveView ? [] : actionRequired.filter((entry) => !entry.archived);
  const mutedRows = archiveView
    ? [...actionRequired, ...muted].filter((entry) => entry.archived)
    : muted.filter((entry) => !entry.archived);
  const listRows = (allView ? [...actionRows, ...mutedRows] : actionRows).filter(entry => `${entry.title} ${entry.body} ${entry.work_item_id ?? ''}`.toLowerCase().includes(search.toLowerCase()));
  const selected = [...actionRows, ...mutedRows].find(entry => entry.id === selectedId) || (archiveView ? mutedRows[0] : listRows[0]);
  const actionPagination = useClientPagination(listRows, 10, `${allView}:${search}`);
  const mutedPagination = useClientPagination(mutedRows, 20, 'inbox-muted');

  useEffect(() => {
    void fetchInbox({ includeArchived: archiveView, offset: archiveView ? archivePage * 20 : 0,
      filters: archiveView ? archiveFilters : undefined });
  }, [fetchInbox, archiveView, archivePage, archiveFilters]);

  useEffect(() => {
    if (!archiveView) return;
    const params = new URLSearchParams();
    if (archiveFilters.statuses.length) params.set('statuses', archiveFilters.statuses.join(','));
    if (archiveFilters.priorities.length) params.set('priorities', archiveFilters.priorities.join(','));
    if (archiveFilters.actors.length) params.set('actors', archiveFilters.actors.join(','));
    if (archiveFilters.unreadOnly) params.set('unread_only', 'true');
    const controller = new AbortController();
    setArchiveFacetsLoading(true);
    setArchiveFacetsError(null);
    fetch(`/api/inbox/archived/facets${params.size ? `?${params.toString()}` : ''}`, {
      credentials: 'same-origin', signal: controller.signal,
    }).then(async response => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '读取归档筛选项失败');
      if (!data || typeof data.statuses !== 'object' || typeof data.priorities !== 'object'
          || typeof data.actors !== 'object' || !Number.isFinite(data.unread_count)) {
        throw new Error('归档筛选项响应格式错误');
      }
      setArchiveFacets(data as ArchiveFacets);
    }).catch(error => {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      setArchiveFacetsError(error instanceof Error ? error.message : '读取归档筛选项失败');
    }).finally(() => {
      if (!controller.signal.aborted) setArchiveFacetsLoading(false);
    });
    return () => controller.abort();
  }, [archiveView, archiveFilters]);

  useEffect(() => {
    if (archiveView && !inboxLoading && archivePage > 0 && inboxOffset >= inboxTotal) {
      setArchivePage((page) => Math.max(0, page - 1));
    }
  }, [archiveView, archivePage, inboxLoading, inboxOffset, inboxTotal]);

  const togglePreferences = async () => {
    const opening = !preferencesOpen;
    setPreferencesOpen(opening);
    if (!opening) return;
    setPreferencesLoading(true);
    setPreferenceError(null);
    try {
      const response = await fetch('/api/notification-preferences', { credentials: 'same-origin' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '读取通知偏好失败');
      setPreferences(data.preferences || {});
    } catch (error) {
      setPreferenceError(error instanceof Error ? error.message : '读取通知偏好失败');
    } finally {
      setPreferencesLoading(false);
    }
  };

  const setPreference = async (group: string, value: string) => {
    const previous = preferences[group] || 'all';
    const version = (preferenceWriteVersions.current[group] || 0) + 1;
    preferenceWriteVersions.current[group] = version;
    setPreferences(current => ({ ...current, [group]: value }));
    setPreferenceError(null);
    try {
      const response = await fetch('/api/notification-preferences', {
        method: 'PATCH', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preferences: { [group]: value } }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '保存通知偏好失败');
      if (preferenceWriteVersions.current[group] === version) {
        setPreferences(current => ({ ...current, [group]: value }));
      }
    } catch (error) {
      if (preferenceWriteVersions.current[group] === version) {
        setPreferences(current => ({ ...current, [group]: previous }));
        setPreferenceError(error instanceof Error ? error.message : '保存通知偏好失败');
      }
    }
  };

  const runBatch = async (
    fn: () => Promise<{ ok: boolean; data?: any; error?: string }>, label: string,
  ) => {
    setNotice(null);
    const out = await fn();
    setNotice(out.ok ? `${label}：${out.data?.count ?? 0} 条` : (out.error || `${label}失败`));
  };

  const updateArchiveFilters = (update: (current: InboxArchiveFilters) => InboxArchiveFilters) => {
    setArchivePage(0);
    setArchiveFilters(update);
  };
  const toggleArchiveValue = (dimension: 'statuses' | 'priorities' | 'actors', value: string) => {
    updateArchiveFilters(current => {
      const selected = current[dimension];
      return { ...current, [dimension]: selected.includes(value as never)
        ? selected.filter(item => item !== value) as never
        : [...selected, value] as never };
    });
  };
  const activeArchiveFilterCount = archiveFilters.statuses.length + archiveFilters.priorities.length
    + archiveFilters.actors.length + Number(archiveFilters.unreadOnly);

  return (
    <div className="inbox-operations">
      <header className="toolbar" style={{ marginBottom: 12 }}>
        <span className="inbox-unread-heading">{archiveView ? `${uiText('已归档', 'Archived')} ${inboxTotal}` : `${uiText('未读', 'Unread')} ${unreadCount} · ${uiText('需我处理', 'Needs my attention')} ${actionRows.length}`}</span>
        <div style={{ flex: 1 }} />
        <button className="btn btn-ghost btn-sm" onClick={() => fetchInbox({ includeArchived: archiveView, offset: archiveView ? archivePage * 20 : 0, filters: archiveView ? archiveFilters : undefined })} disabled={inboxLoading}>
          <RefreshCw size={13} style={{ marginRight: 4 }} />{uiText('刷新', 'Refresh')}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => { setArchivePage(0); setArchiveView(value => !value); }} aria-pressed={archiveView}>
          {archiveView ? '返回收件箱' : uiText('已归档', 'Archived')}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => void togglePreferences()} aria-expanded={preferencesOpen}>
          <Bell size={13} style={{ marginRight: 4 }} />{uiText('通知偏好', 'Notification preferences')}
        </button>
        {!archiveView && <>
          <button className="btn btn-ghost btn-sm" onClick={() => runBatch(readAll, '全部标读')}>全部标读</button>
          <button className="btn btn-ghost btn-sm" onClick={() => runBatch(archiveRead, '归档已读')}>归档已读</button>
        </>}
      </header>

      {inboxError && (
        <div role="alert" style={{ marginBottom: 10, color: 'var(--red)', fontSize: 12.5, display: 'flex', gap: 6, alignItems: 'center' }}>
          <AlertCircle size={14} /> {inboxError}
        </div>
      )}
      {notice && <div role="status" style={{ marginBottom: 10, color: 'var(--text-secondary)', fontSize: 12 }}>{notice}</div>}

      {preferencesOpen && <section aria-label={uiText('通知偏好', 'Notification preferences')} style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-md)', background: 'var(--bg-card)', padding: 14, marginBottom: 16 }}>
        <h3 style={{ margin: '0 0 10px', fontSize: 13 }}>{uiText('此工作区的通知类别', 'Workspace notifications')}</h3>
        {preferencesLoading ? <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>{uiText('读取中…', 'Loading…')}</div> :
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8 }}>
            {PREFERENCE_GROUPS.map(([key, label]) => <label key={key} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: '8px 10px', fontSize: 12 }}>
              <span>{label}</span>
              <select className="input" aria-label={label} value={preferences[key] || 'all'}
                onChange={event => void setPreference(key, event.target.value)}>
                <option value="all">接收</option><option value="muted">静音</option>
              </select>
            </label>)}
          </div>}
        <p style={{ margin: '9px 0 0', color: 'var(--text-muted)', fontSize: 11 }}>
          设置只影响之后产生的收件箱通知，不删除已有通知。系统通知横幅当前尚未接入浏览器推送。
        </p>
        {preferenceError && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, marginTop: 8 }}>{preferenceError}</div>}
      </section>}

      <div className="inbox-split">
      {archiveView ? <section aria-label="已归档通知" className="card">
        <div className="section-header" style={{ padding: '12px 16px', margin: 0, borderBottom: '1px solid var(--border-subtle)' }}>
          <span className="section-title">已归档通知（{inboxTotal}）</span>
        </div>
        <div style={{ padding: '10px 14px', borderBottom: '1px solid var(--border-subtle)', background: 'var(--bg-subtle)' }}>
        <div role="group" aria-label="归档通知筛选" style={{ display: 'flex', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
            <input type="checkbox" aria-label="仅显示未读归档通知" checked={archiveFilters.unreadOnly}
              onChange={() => updateArchiveFilters(current => ({ ...current, unreadOnly: !current.unreadOnly }))} />
            仅未读{archiveFacets?.unread_count ? ` · ${archiveFacets.unread_count}` : ''}
          </label>
          {(['statuses', 'priorities', 'actors'] as const).map(dimension => {
            const data = archiveFacets?.[dimension] ?? {};
            const selected = archiveFilters[dimension] as string[];
            const options = [...new Set([...Object.keys(data), ...selected])].sort();
            const title = dimension === 'statuses' ? '状态' : dimension === 'priorities' ? '优先级' : '触发者';
            return <fieldset key={dimension} style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, border: 0, padding: 0, margin: 0, minWidth: 0 }}>
              <legend style={{ float: 'left', fontSize: 11, color: 'var(--text-muted)', marginRight: 4 }}>{title}</legend>
              {options.map(value => {
                const label = dimension === 'statuses' ? (STATUS_LABEL[value] || value)
                  : dimension === 'priorities' ? TASK_PRIORITY_LABEL[value as TaskPriorityLevel] || value
                    : actorLabel(value);
                return <label key={value} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11.5 }}>
                  <input type="checkbox" aria-label={`归档${title} · ${label} · ${data[value] ?? 0}`}
                    checked={selected.includes(value)} onChange={() => toggleArchiveValue(dimension, value)} />
                  {label}<span className="chip mono">{data[value] ?? 0}</span>
                </label>;
              })}
              {dimension === 'priorities' && options.length === 0 && TASK_PRIORITY_OPTIONS.map(value => <span key={value} className="chip">{TASK_PRIORITY_LABEL[value]} · 0</span>)}
              {dimension === 'statuses' && options.length === 0 && <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>暂无任务状态</span>}
              {dimension === 'actors' && options.length === 0 && <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>暂无触发者</span>}
            </fieldset>;
          })}
          {activeArchiveFilterCount > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => updateArchiveFilters(() => EMPTY_ARCHIVE_FILTERS)}>清除筛选（{activeArchiveFilterCount}）</button>}
          {archiveFacetsLoading && <span role="status" style={{ fontSize: 11, color: 'var(--text-muted)' }}>更新筛选计数…</span>}
          {archiveFacetsError && <span role="alert" style={{ fontSize: 11, color: 'var(--red)' }}>{archiveFacetsError}</span>}
        </div>
        </div>
        <div>
          {mutedRows.length === 0
            ? <div style={{ padding: 14, color: 'var(--text-muted)', fontSize: 12.5 }}>暂无归档通知。</div>
            : mutedRows.map(entry => <button className="inbox-summary" key={entry.id} onClick={() => setSelectedId(entry.id)}>{entry.read ? '○' : '●'} {entry.title}</button>)}
        </div>
        {inboxTotal > 20 && <div className="toolbar" style={{ justifyContent: 'flex-end', padding: '10px 14px', borderTop: '1px solid var(--border-subtle)' }}>
          <button className="btn btn-ghost btn-sm" disabled={archivePage === 0 || inboxLoading} onClick={() => setArchivePage(page => Math.max(0, page - 1))}>{uiText('上一页', 'Previous')}</button>
          <span className="chip mono">{uiText('第', 'Page')} {archivePage + 1} {uiText('页', 'pages')}</span>
          <button className="btn btn-ghost btn-sm" disabled={!inboxHasMore || inboxLoading} onClick={() => setArchivePage(page => page + 1)}>{uiText('下一页', 'Next')}</button>
        </div>}
      </section> : <section className="card" aria-label="通知摘要列表">
        <div className="inbox-tabs" role="tablist" aria-label="通知视图">
          <button role="tab" aria-selected={!allView} onClick={() => setAllView(false)}>待处理 · {actionRows.length}</button>
          <button role="tab" aria-selected={allView} onClick={() => setAllView(true)}>全部 · {actionRows.length + mutedRows.length}</button><button role="tab" aria-selected={false} onClick={() => { setArchiveView(true); setArchivePage(0); }}>{uiText('已归档', 'Archived')}</button>
        </div>
        <div className="inbox-list-search"><span>按项目分组</span><input aria-label="搜索通知" placeholder="搜索通知标题、任务或内容" value={search} onChange={event => setSearch(event.target.value)} /></div>
        {actionPagination.items.length === 0 && <p>暂无通知</p>}
        {Array.from(new Set(actionPagination.items.map(groupFor))).map(taskId => <details open key={taskId ?? 'system'} className="inbox-group"><summary>{taskId}<span>本页 {actionPagination.items.filter(entry => groupFor(entry) === taskId).length} {uiText('条', 'records')}</span></summary>
          {actionPagination.items.filter(entry => groupFor(entry) === taskId).map(entry => <button className={'inbox-summary ' + (selected?.id === entry.id ? 'selected' : '')} key={entry.id} onClick={() => setSelectedId(entry.id)}><span>{entry.read ? '○' : '●'}</span><strong>{entry.title || '（无标题）'}</strong><span className={'pill ' + eventPillClass(entry)}>{EVENT_LABEL[entry.event_type] || entry.event_type}</span><time>{entry.updated_at ? utcTimestamp(entry.updated_at).toLocaleString() : ''}</time></button>)}
        </details>)}
        <Pagination {...actionPagination} pageSize={10} onPageChange={actionPagination.setPage} />
      </section>}
      <article className="inbox-reader" aria-label="通知全文阅读区">{selected ? <><span className={`pill ${eventPillClass(selected)}`}>{EVENT_LABEL[selected.event_type] || selected.event_type}</span><h2>{selected.title || '（无标题）'}</h2><dl className="inbox-metadata"><dt>{uiText('来源任务', 'Source task')}</dt><dd>{selected.work_item_id != null ? `任务 #${selected.work_item_id}` : selected.automation_id != null ? `自动化 #${selected.automation_id}` : '协作通知'}</dd><dt>{uiText('任务状态', 'Task status')}</dt><dd>{(selected.work_item_status || tasks.find(task => task.id === selected.work_item_id)?.status) ? STATUS_LABEL[selected.work_item_status || tasks.find(task => task.id === selected.work_item_id)!.status] || selected.work_item_status || tasks.find(task => task.id === selected.work_item_id)?.status : uiText('未上报', 'Not reported')}</dd><dt>{uiText('通知时间', 'Notification time')}</dt><dd>{selected.updated_at ? utcTimestamp(selected.updated_at).toLocaleString() : uiText('未上报', 'Not reported')}</dd></dl><div className="inbox-full-body"><ReactMarkdown>{selected.body || '此通知没有正文。'}</ReactMarkdown></div><Row entry={{ ...selected, body: '' }} onOpenTask={onOpenTask} onOpenAutomation={onOpenAutomation} onNavigate={onNavigate} archiveFilters={archiveView ? archiveFilters : undefined} /></> : <p>选择通知阅读全文</p>}</article>
      </div>
    </div>
  );
}
