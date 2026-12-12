/**
 * 协作层状态（波 3 的 API × 波 8-ui 的界面）
 *
 * 口径（主档 §6.20）：
 * - 任务 = 上下文容器：七个独立 `status` 与 `triage_state` 是正交两维；
 * - **状态与权限权威在后端**——前端展示七个状态，拒绝原因以后端文案为准；
 * - 收件箱 = **指针不是副本**：合并键是任务本身，读/归档只动指针。
 *
 * 读写分离：读走 `safeFetch`（5s 缓存 + in-flight 去重），写走 `dedupedFetch`
 * ——因为 `safeFetch` 会把非 2xx 压成 `Server error: 400`，把后端的业务文案（例如
 * 状态或权限拒绝文案）吃掉；写操作需要把这句原样给用户看。
 */
import { create } from 'zustand';
import { safeFetch, dedupedFetch, invalidateCache } from '../utils/requestDedup';
import { TASK_STATUSES, BUILTIN_STATUS_LABELS } from './taskStatusCatalog';

export type TaskStatus = string;
export type TaskPriorityLevel = 'urgent' | 'high' | 'medium' | 'low' | 'none';

export interface Task {
  id: number;
  number?: number;
  identifier?: string;
  title: string;
  description: string;
  team_id?: string | null;
  project_id: number | null;
  status: TaskStatus;
  triage_state: 'needs_triage' | 'triaged';
  assignee_kind: 'member' | 'agent' | 'team' | 'squad' | null;
  assignee_id: string | null;
  priority: number;
  /** Canonical priority; absent on responses from legacy servers. */
  priority_level?: TaskPriorityLevel;
  position?: number | null;
  revision?: number;
  start_date?: string | null;
  due_date: string | null;
  squad_id: number | null;
  is_leader_task: boolean;
  evidence: { label?: string; ref?: string }[];
  evidence_warned: boolean;
  originator_id: string;
  accountable_id: string;
  parent_id: number | null;
  labels?: { id: number; name: string; color: string; description?: string }[];
  match_source?: 'title' | 'description' | 'comment' | 'creator' | 'assignee';
  matched_snippet?: string | null;
  matched_description_snippet?: string | null;
  matched_comment_snippet?: string | null;
  created_at: string;
  updated_at: string;
}

export function taskIdentifier(task: { id: number; number?: number | null; identifier?: string | null }): string {
  return task.identifier?.trim() || `TASK-${task.number ?? task.id}`;
}

export interface InboxEntry {
  id: number;
  work_item_id: number | null;
  automation_id: number | null;
  event_type: string;
  actor_type?: 'member' | 'agent' | 'system' | null;
  actor_id?: string | null;
  relation: string;
  title: string;
  body: string;
  action_required: boolean;
  has_failure: boolean;
  merged_count: number;
  read: boolean;
  archived: boolean;
  read_at: string | null;
  updated_at: string;
  work_item_status?: string | null;
  priority_level?: TaskPriorityLevel | null;
}

export interface InboxArchiveFilters {
  statuses: string[];
  priorities: TaskPriorityLevel[];
  actors: string[];
  unreadOnly: boolean;
}

/** 展示顺序；状态转换与权限仍由后端裁决。 */
export { TASK_STATUSES };

export const STATUS_LABEL: Record<TaskStatus, string> = BUILTIN_STATUS_LABELS;

let taskListRequestGeneration = 0;
let inboxRequestGeneration = 0;

type WriteResult = { ok: boolean; data?: any; error?: string };
export interface TaskListQuery {
  boardPages?: Record<string, number>;
  signal?: AbortSignal;
  mine?: boolean;
  status?: string;
  statuses?: string[];
  triageState?: 'needs_triage' | 'triaged';
  assigneeKind?: 'member' | 'agent' | 'team' | 'squad';
  assigneeId?: string;
  assignees?: string[];
  creatorId?: string;
  creators?: string[];
  search?: string;
  /** Legacy numeric bucket aliases. Prefer priorityLevel in new callers. */
  priority?: '' | 'high' | 'normal' | 'low';
  priorityLevel?: '' | TaskPriorityLevel;
  priorities?: TaskPriorityLevel[];
  scheduled?: boolean;
  due?: '' | 'overdue' | 'upcoming' | 'none';
  projectId?: string;
  projects?: string[];
  labelId?: string;
  labels?: number[];
  includeNoAssignee?: boolean;
  includeNoProject?: boolean;
  dateField?: 'created_at' | 'updated_at';
  dateStart?: string;
  dateEnd?: string;
  runningOnly?: boolean;
  includeArchived?: boolean;
  sort?: 'title' | 'status' | 'priority' | 'priority_level' | 'start_date' | 'due_date' | 'created_at' | 'updated_at' | 'position' | `property:${number}`;
  groupBy?: string;
  groupKey?: string;
  propertyFilters?: Record<string, (string | { op: string; value: string })[]>;
  direction?: 'asc' | 'desc';
  limit?: number;
  offset?: number;
}
export interface TaskListPage {
  statusTotals?: Record<string, number>;
  tasks: Task[];
  total: number;
  limit: number;
  offset: number;
  error: string | null;
}

/** 写请求：保留后端 detail 文案（safeFetch 会把它压成 "Server error: 400"）。 */
async function writeJson(url: string, body?: unknown): Promise<WriteResult> {
  try {
    const res = await dedupedFetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    invalidateCache();
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return { ok: false, data, error: data?.detail || `请求失败 (${res.status})` };
    }
    return { ok: true, data };
  } catch (err: any) {
    return { ok: false, error: err?.message || '网络错误' };
  }
}

interface CollabState {
  tasks: Task[];
  tasksError: string | null;
  tasksLoading: boolean;
  actionRequired: InboxEntry[];
  muted: InboxEntry[];
  unreadCount: number;
  inboxError: string | null;
  inboxLoading: boolean;
  inboxIncludeArchived: boolean;
  inboxFilters: InboxArchiveFilters | null;
  inboxTotal: number;
  inboxOffset: number;
  inboxHasMore: boolean;

  fetchTasks: (opts?: TaskListQuery) => Promise<void>;
  fetchTasksPage: (opts?: TaskListQuery) => Promise<TaskListPage>;
  // v26：Agent 详情「工作」栏——按本 Agent 过滤，**不污染看板的全局 tasks 态**（只返回不 set）
  fetchTasksForAgent: (agentId: number, limit?: number, offset?: number) => Promise<{
    tasks: Task[]; total: number; limit: number; offset: number; error: string | null;
  }>;
  createTask: (payload: {
    title: string; description?: string;
    assignee_kind?: 'member' | 'agent' | 'team' | 'squad' | null; assignee_id?: string | null;
    priority?: number;
    priority_level?: TaskPriorityLevel;
  }) => Promise<WriteResult>;
  moveStatus: (id: number, status: TaskStatus, evidence?: object[]) => Promise<WriteResult>;
  // v25 R25-8：`start=true` = 确认层「开始」（当场建 run）；缺省 = 「先不开工」只登记
  assign: (id: number, kind: 'member' | 'agent' | 'team' | 'squad', assigneeId: string,
           start?: boolean) => Promise<WriteResult>;
  triage: (id: number) => Promise<WriteResult>;

  fetchInbox: (opts?: { includeArchived?: boolean; offset?: number; filters?: InboxArchiveFilters }) => Promise<void>;
  readItem: (id: number, filters?: InboxArchiveFilters) => Promise<WriteResult>;
  unreadItem: (id: number, filters?: InboxArchiveFilters) => Promise<WriteResult>;
  archiveItem: (id: number, filters?: InboxArchiveFilters) => Promise<WriteResult>;
  unarchiveItem: (id: number, filters?: InboxArchiveFilters) => Promise<WriteResult>;
  readAll: () => Promise<WriteResult>;
  archiveRead: () => Promise<WriteResult>;
}

export const useCollab = create<CollabState>((set, get) => ({
  tasks: [], tasksError: null, tasksLoading: false,
  actionRequired: [], muted: [], unreadCount: 0, inboxError: null, inboxLoading: false,
  inboxIncludeArchived: false, inboxFilters: null, inboxTotal: 0, inboxOffset: 0, inboxHasMore: false,

  fetchTasks: async (opts) => {
    const requestGeneration = ++taskListRequestGeneration;
    set({ tasksLoading: true, tasksError: null });
    const params = new URLSearchParams();
    if (opts?.mine) params.set('mine', 'true');
    if (opts?.status) params.set('status', opts.status);
    opts?.statuses?.forEach((value) => params.append('statuses', value));
    // 视图过滤（看板变体 board__af-109 / af-116）：受理态一轴、负责人轨一轴
    if (opts?.triageState) params.set('triage_state', opts.triageState);
    if (opts?.assigneeKind) params.set('assignee_kind', opts.assigneeKind);
    if (opts?.assigneeId) params.set('assignee_id', opts.assigneeId);
    opts?.assignees?.forEach((value) => params.append('assignees', value));
    if (opts?.creatorId) params.set('creator_id', opts.creatorId);
    opts?.creators?.forEach((value) => params.append('creators', value));
    if (opts?.search?.trim()) params.set('q', opts.search.trim());
    if (opts?.priorityLevel) params.set('priority_level', opts.priorityLevel);
    else if (opts?.priority) params.set('priority', opts.priority);
    opts?.priorities?.forEach((value) => params.append('priorities', value));
    if (opts?.scheduled) params.set('scheduled', 'true');
    if (opts?.due) params.set('due', opts.due);
    if (opts?.projectId) params.set('project_id', opts.projectId);
    opts?.projects?.forEach((value) => params.append('projects', value));
    if (opts?.labelId) params.set('label_id', opts.labelId);
    opts?.labels?.forEach((value) => params.append('labels', String(value)));
    if (opts?.includeNoAssignee) params.set('include_no_assignee', 'true');
    if (opts?.includeNoProject) params.set('include_no_project', 'true');
    if (opts?.dateField && opts.dateStart && opts.dateEnd) {
      params.set('date_field', opts.dateField); params.set('date_start', opts.dateStart); params.set('date_end', opts.dateEnd);
    }
    if (opts?.runningOnly) params.set('running_only', 'true');
    if (opts?.propertyFilters && Object.keys(opts.propertyFilters).length) params.set('properties', JSON.stringify(opts.propertyFilters));
    if (opts?.includeArchived) params.set('include_archived', 'true');
    if (opts?.sort) params.set('sort', opts.sort);
    if (opts?.direction) params.set('direction', opts.direction);
    if (opts?.groupBy) params.set('group_by', opts.groupBy);
    if (opts?.groupKey) params.set('group_key', opts.groupKey);
    params.set('limit', '500');
    const tasks: Task[] = [];
    let total = Number.POSITIVE_INFINITY;
    let offset = 0;
    while (offset < total) {
      if (requestGeneration !== taskListRequestGeneration) return;
      params.set('offset', String(offset));
      const result = await safeFetch(`/api/tasks?${params.toString()}`, { cache: 'no-store' });
      if (!result.ok) {
        if (requestGeneration === taskListRequestGeneration) {
          set({ tasksLoading: false, tasksError: result.error || '任务读取失败' });
        }
        return;
      }
      const page = (result.data?.tasks || []) as Task[];
      tasks.push(...page);
      total = Number(result.data?.total ?? tasks.length);
      if (page.length === 0) break;
      offset += page.length;
    }
    if (requestGeneration === taskListRequestGeneration) {
      const uniqueTasks = [...new Map(tasks.map((task) => [task.id, task])).values()];
      set({ tasks: uniqueTasks, tasksLoading: false, tasksError: null });
    }
  },

  fetchTasksPage: async (opts) => {
    const params = new URLSearchParams();
    if (opts?.boardPages) params.set('board_pages', JSON.stringify(opts.boardPages));
    if (opts?.mine) params.set('mine', 'true');
    if (opts?.status) params.set('status', opts.status);
    opts?.statuses?.forEach((value) => params.append('statuses', value));
    if (opts?.triageState) params.set('triage_state', opts.triageState);
    if (opts?.assigneeKind) params.set('assignee_kind', opts.assigneeKind);
    if (opts?.assigneeId) params.set('assignee_id', opts.assigneeId);
    opts?.assignees?.forEach((value) => params.append('assignees', value));
    if (opts?.creatorId) params.set('creator_id', opts.creatorId);
    opts?.creators?.forEach((value) => params.append('creators', value));
    if (opts?.search?.trim()) params.set('q', opts.search.trim());
    if (opts?.priorityLevel) params.set('priority_level', opts.priorityLevel);
    else if (opts?.priority) params.set('priority', opts.priority);
    opts?.priorities?.forEach((value) => params.append('priorities', value));
    if (opts?.scheduled) params.set('scheduled', 'true');
    if (opts?.due) params.set('due', opts.due);
    if (opts?.projectId) params.set('project_id', opts.projectId);
    opts?.projects?.forEach((value) => params.append('projects', value));
    if (opts?.labelId) params.set('label_id', opts.labelId);
    opts?.labels?.forEach((value) => params.append('labels', String(value)));
    if (opts?.includeNoAssignee) params.set('include_no_assignee', 'true');
    if (opts?.includeNoProject) params.set('include_no_project', 'true');
    if (opts?.dateField && opts.dateStart && opts.dateEnd) {
      params.set('date_field', opts.dateField); params.set('date_start', opts.dateStart); params.set('date_end', opts.dateEnd);
    }
    if (opts?.runningOnly) params.set('running_only', 'true');
    if (opts?.propertyFilters && Object.keys(opts.propertyFilters).length) params.set('properties', JSON.stringify(opts.propertyFilters));
    if (opts?.includeArchived) params.set('include_archived', 'true');
    if (opts?.sort) params.set('sort', opts.sort);
    if (opts?.direction) params.set('direction', opts.direction);
    if (opts?.groupBy) params.set('group_by', opts.groupBy);
    if (opts?.groupKey) params.set('group_key', opts.groupKey);
    params.set('limit', String(opts?.limit ?? 25));
    params.set('offset', String(opts?.offset ?? 0));
    const result = await safeFetch(`/api/tasks?${params.toString()}`, { cache: 'no-store', signal: opts?.signal });
    if (!result.ok) {
      return { tasks: [], total: 0, limit: opts?.limit ?? 25, offset: opts?.offset ?? 0,
        error: result.error || '任务读取失败' };
    }
    return {
      statusTotals: result.data?.status_totals,
      tasks: (result.data?.tasks || []) as Task[], total: Number(result.data?.total || 0),
      limit: Number(result.data?.limit || opts?.limit || 25),
      offset: Number(result.data?.offset || 0), error: null,
    };
  },

  // v26：Agent 详情「工作」栏专用——只读本 Agent 相关任务，返回不写全局 tasks（避免与看板态互污）
  fetchTasksForAgent: async (agentId, limit = 10, offset = 0) => {
    const params = new URLSearchParams({ assignee_kind: 'agent', assignee_id: String(agentId),
      limit: String(limit), offset: String(offset) });
    const result = await safeFetch(`/api/tasks?${params.toString()}`, { cache: 'no-store' });
    if (!result.ok) return { tasks: [], total: 0, limit, offset, error: result.error || '任务读取失败' };
    return {
      tasks: (result.data?.tasks || []) as Task[],
      total: Number(result.data?.total ?? result.data?.tasks?.length ?? 0),
      limit: Number(result.data?.limit ?? limit), offset: Number(result.data?.offset ?? offset), error: null,
    };
  },

  createTask: async (payload) => {
    const out = await writeJson('/api/tasks', payload);
    if (out.ok) await get().fetchTasks();
    return out;
  },

  moveStatus: async (id, status, evidence) => {
    const body = evidence === undefined ? { status } : { status, evidence };
    const out = await writeJson(`/api/tasks/${id}/status`, body);
    if (out.ok) await get().fetchTasks();
    return out;
  },

  assign: async (id, kind, assigneeId, start) => {
    const out = await writeJson(`/api/tasks/${id}/assign`, {
      assignee_kind: kind, assignee_id: assigneeId,
      // 只在「开始」那一下带 start；「先不开工」不传（= 旧行为，兼容存量调用方）
      ...(start ? { start: true } : {}),
    });
    if (out.ok) await get().fetchTasks();
    return out;
  },

  triage: async (id) => {
    const out = await writeJson(`/api/tasks/${id}/triage`, { triage_state: 'triaged' });
    if (out.ok) await get().fetchTasks();
    return out;
  },

  fetchInbox: async (opts) => {
    const requestGeneration = ++inboxRequestGeneration;
    const includeArchived = opts?.includeArchived ?? get().inboxIncludeArchived;
    const offset = Math.max(0, opts?.offset ?? 0);
    const filters = includeArchived ? opts?.filters ?? get().inboxFilters ?? undefined : undefined;
    // Publish the requested view before the read completes. Sync events can
    // arrive while a tab switches to Archive and must refresh that same view.
    set({ inboxLoading: true, inboxError: null, inboxIncludeArchived: includeArchived,
      inboxFilters: filters ?? null, inboxOffset: offset });
    let url = '/api/inbox';
    if (includeArchived) {
      const params = new URLSearchParams({ limit: '20', offset: String(offset) });
      if (filters?.statuses.length) params.set('statuses', filters.statuses.join(','));
      if (filters?.priorities.length) params.set('priorities', filters.priorities.join(','));
      if (filters?.actors.length) params.set('actors', filters.actors.join(','));
      if (filters?.unreadOnly) params.set('unread_only', 'true');
      url = `/api/inbox/archived/page?${params.toString()}`;
    }
    const result = await safeFetch(url, { cache: 'no-store' });
    if (requestGeneration !== inboxRequestGeneration) return;
    if (!result.ok) {
      set({ inboxLoading: false, inboxError: result.error || '收件箱读取失败' });
      return;
    }
    const items: InboxEntry[] = includeArchived
      ? (result.data?.items || [])
      : [...(result.data?.action_required || []), ...(result.data?.muted || [])];
    set({
      actionRequired: items.filter((item) => item.action_required && !item.read),
      muted: items.filter((item) => !(item.action_required && !item.read)),
      unreadCount: includeArchived ? get().unreadCount : (result.data?.unread_count || 0),
      inboxIncludeArchived: includeArchived,
      inboxFilters: filters ?? null,
      inboxTotal: result.data?.total || 0,
      inboxOffset: result.data?.offset || 0,
      inboxHasMore: Boolean(result.data?.has_more),
      inboxLoading: false, inboxError: null,
    });
  },

  readItem: async (id, filters) => {
    const out = await writeJson(`/api/inbox/${id}/read`);
    if (out.ok) await get().fetchInbox({ includeArchived: get().inboxIncludeArchived, offset: get().inboxOffset, filters });
    return out;
  },

  unreadItem: async (id, filters) => {
    const out = await writeJson(`/api/inbox/${id}/unread`);
    if (out.ok) await get().fetchInbox({ includeArchived: get().inboxIncludeArchived, offset: get().inboxOffset, filters });
    return out;
  },

  archiveItem: async (id, filters) => {
    const out = await writeJson(`/api/inbox/${id}/archive`);
    if (out.ok) await get().fetchInbox({ includeArchived: get().inboxIncludeArchived, offset: get().inboxOffset, filters });
    return out;
  },

  unarchiveItem: async (id, filters) => {
    const out = await writeJson(`/api/inbox/${id}/unarchive`);
    if (out.ok) await get().fetchInbox({ includeArchived: get().inboxIncludeArchived, offset: get().inboxOffset, filters });
    return out;
  },

  readAll: async () => {
    const out = await writeJson('/api/inbox/read-all');
    if (out.ok) await get().fetchInbox({ includeArchived: get().inboxIncludeArchived, offset: get().inboxOffset });
    return out;
  },

  archiveRead: async () => {
    const out = await writeJson('/api/inbox/archive-read');
    if (out.ok) await get().fetchInbox({ includeArchived: get().inboxIncludeArchived, offset: get().inboxOffset });
    return out;
  },
}));
