import { useEffect, useRef, useState } from 'react';
import { AlertCircle, Archive, Bell, Check, RefreshCw } from 'lucide-react';
import { STATUS_LABEL, useCollab, type InboxArchiveFilters, type InboxEntry, type TaskPriorityLevel } from '../stores/collab';
import { TASK_PRIORITY_LABEL, TASK_PRIORITY_OPTIONS } from '../components/task/axis';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

const EVENT_LABEL: Record<string, string> = {
  assigned: '指派给我', unassigned: '取消指派', mentioned: '被提及', comment: '新评论',
  status: '状态变化', priority: '优先级变化', date: '日期变化', reactions: '回应',
  task_failed: '运行失败', quick_create: '快速创建', automation: '自动化',
};

const PREFERENCE_GROUPS = [
  ['assignments', '任务指派'], ['status_changes', '任务状态变化'],
  ['comments', '任务评论'], ['mentions', '@提及'], ['updates', '优先级与日期更新'],
  ['agent_activity', 'Agent 执行活动'], ['system_notifications', '系统通知横幅'],
] as const;

const rowStyle: React.CSSProperties = {
  display: 'flex', alignItems: 'flex-start', gap: 10,
  padding: '8px 10px', borderBottom: '1px solid var(--border)', fontSize: 12.5,
};

type ArchiveFacets = { statuses: Record<string, number>; priorities: Record<string, number>; actors: Record<string, number>; unread_count: number };
const EMPTY_ARCHIVE_FILTERS: InboxArchiveFilters = { statuses: [], priorities: [], actors: [], unreadOnly: false };

function actorLabel(key: string): string {
  if (key === 'unknown') return '未知触发者';
  if (key === 'system') return '系统';
  const [kind, ...id] = key.split(':');
  return kind === 'agent' ? `Agent #${id.join(':')}` : `成员 ${id.join(':')}`;
}

function Row({ entry, onOpenAutomation, archiveFilters }: {
  entry: InboxEntry; onOpenAutomation?: (id: number) => void; archiveFilters?: InboxArchiveFilters;
}) {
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

  return (
    <div style={{ ...rowStyle, background: entry.read ? 'transparent' : 'var(--bg-selected)' }}>
      <span
        aria-hidden
        style={{
          width: 7, height: 7, borderRadius: '50%', marginTop: 6, flexShrink: 0,
          background: entry.read ? 'var(--border)' : entry.has_failure ? 'var(--red)' : 'var(--blue)',
        }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ fontWeight: entry.read ? 400 : 600 }}>{entry.title || '（无标题）'}</span>
          <span style={{ fontSize: 10.5, color: 'var(--text-muted)', border: '1px solid var(--border)', borderRadius: 10, padding: '0 6px' }}>
            {EVENT_LABEL[entry.event_type] || entry.event_type}
          </span>
          {entry.merged_count > 1 && (
            <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>合并 {entry.merged_count} 条</span>
          )}
          {entry.has_failure && <span style={{ fontSize: 10.5, color: 'var(--red)' }}>失败</span>}
        </div>
        {entry.body && <div style={{ color: 'var(--text-secondary)', marginTop: 2 }}>{entry.body}</div>}
        <div style={{ color: 'var(--text-muted)', fontSize: 11, marginTop: 2 }}>
          {entry.automation_id != null ? <button className="btn btn-ghost btn-sm" onClick={() => onOpenAutomation?.(entry.automation_id!)}>打开自动化 #{entry.automation_id}</button> : `任务 #${entry.work_item_id ?? '—'}`}
          {' · '}{entry.updated_at ? new Date(entry.updated_at).toLocaleString() : ''}
        </div>
        {err && <div role="alert" style={{ color: 'var(--red)', fontSize: 11.5, marginTop: 4 }}>{err}</div>}
      </div>
      <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
        {entry.read ? (
          <button className="btn btn-ghost btn-sm" onClick={() => run(() => unreadItem(entry.id, archiveFilters))} title="标为未读">未读</button>
        ) : (
          <button className="btn btn-ghost btn-sm" onClick={() => run(() => readItem(entry.id, archiveFilters))} title="标为已读（只动指针）">
            <Check size={13} />
          </button>
        )}
        {entry.archived ? (
          <button className="btn btn-ghost btn-sm" onClick={() => run(() => unarchiveItem(entry.id, archiveFilters))} title="取消归档">
            <Archive size={13} />
          </button>
        ) : (
          <button className="btn btn-ghost btn-sm" onClick={() => run(() => archiveItem(entry.id, archiveFilters))} title="归档（只动指针，任务本身不动）">
            <Archive size={13} />
          </button>
        )}
      </div>
    </div>
  );
}

export default function Inbox({ onOpenAutomation }: { onOpenAutomation?: (id: number) => void }) {
  const {
    actionRequired, muted, unreadCount, inboxLoading, inboxError,
    inboxTotal, inboxOffset, inboxHasMore, fetchInbox, readAll, archiveRead,
  } = useCollab();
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
  const actionPagination = useClientPagination(actionRows, 20, 'inbox-action');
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
    <div style={{ padding: 16 }}>
      <header className="toolbar" style={{ marginBottom: 12 }}>
        <span className="chip mono">{archiveView ? `已归档 ${inboxTotal}` : `未读 ${unreadCount} · 需我处理 ${actionRows.length}`}</span>
        <div style={{ flex: 1 }} />
        <button className="btn btn-ghost btn-sm" onClick={() => fetchInbox({ includeArchived: archiveView, offset: archiveView ? archivePage * 20 : 0, filters: archiveView ? archiveFilters : undefined })} disabled={inboxLoading}>
          <RefreshCw size={13} style={{ marginRight: 4 }} />刷新
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => { setArchivePage(0); setArchiveView(value => !value); }} aria-pressed={archiveView}>
          {archiveView ? '返回收件箱' : '已归档'}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => void togglePreferences()} aria-expanded={preferencesOpen}>
          <Bell size={13} style={{ marginRight: 4 }} />通知偏好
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

      {preferencesOpen && <section aria-label="通知偏好" style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-md)', background: 'var(--bg-card)', padding: 14, marginBottom: 16 }}>
        <h3 style={{ margin: '0 0 10px', fontSize: 13 }}>此工作区的通知类别</h3>
        {preferencesLoading ? <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>读取中…</div> :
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

      {archiveView ? <section aria-label="已归档通知">
        <h3 style={{ fontSize: 12, color: 'var(--text-secondary)', margin: '0 0 6px' }}>
          已归档通知（{inboxTotal}）
        </h3>
        <div role="group" aria-label="归档通知筛选" style={{ display: 'flex', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap', padding: 10, marginBottom: 8, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'var(--bg-card)' }}>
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
        <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', overflow: 'hidden' }}>
          {mutedRows.length === 0
            ? <div style={{ padding: 12, color: 'var(--text-muted)', fontSize: 12 }}>暂无归档通知。</div>
            : mutedRows.map((entry) => <Row key={entry.id} entry={entry} onOpenAutomation={onOpenAutomation}
              archiveFilters={archiveFilters} />)}
        </div>
        {inboxTotal > 20 && <div className="toolbar" style={{ justifyContent: 'flex-end', marginTop: 8 }}>
          <button className="btn btn-ghost btn-sm" disabled={archivePage === 0 || inboxLoading} onClick={() => setArchivePage(page => Math.max(0, page - 1))}>上一页</button>
          <span className="chip mono">第 {archivePage + 1} 页</span>
          <button className="btn btn-ghost btn-sm" disabled={!inboxHasMore || inboxLoading} onClick={() => setArchivePage(page => page + 1)}>下一页</button>
        </div>}
      </section> : <>
      <section aria-label="需我处理" style={{ marginBottom: 16 }}>
        <h3 style={{ fontSize: 12, color: 'var(--text-secondary)', margin: '0 0 6px' }}>
          需我处理（{actionRows.length}）
        </h3>
        <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', overflow: 'hidden' }}>
          {actionRows.length === 0
            ? <div style={{ padding: 12, color: 'var(--text-muted)', fontSize: 12 }}>没有需要你处理的事。</div>
            : actionPagination.items.map((e) => <Row key={e.id} entry={e} onOpenAutomation={onOpenAutomation} />)}
        </div>
        <Pagination {...actionPagination} pageSize={20} onPageChange={actionPagination.setPage} />
      </section>

      <section aria-label="其余">
        <h3 style={{ fontSize: 12, color: 'var(--text-secondary)', margin: '0 0 6px' }}>
          其余（{muted.length}）
        </h3>
        <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', overflow: 'hidden' }}>
          {muted.length === 0
            ? <div style={{ padding: 12, color: 'var(--text-muted)', fontSize: 12 }}>暂无其它通知。</div>
            : mutedPagination.items.map((e) => <Row key={e.id} entry={e} onOpenAutomation={onOpenAutomation} />)}
        </div>
        <Pagination {...mutedPagination} pageSize={20} onPageChange={mutedPagination.setPage} />
      </section>
      </>}
    </div>
  );
}
