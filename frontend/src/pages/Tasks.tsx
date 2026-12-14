import { useTaskLabels } from '../components/task/useTaskLabels';
import { useTranslation } from '../language';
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
import { useEffect, useMemo, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from 'react';
import { AlertCircle, ChevronRight, Columns3, GripVertical, Plus, RefreshCw } from 'lucide-react';

import { useAuth } from '../stores/auth';
import { TASK_STATUSES, taskIdentifier, useCollab, type Task, type TaskListQuery } from '../stores/collab';
import BoardFilters, {
  EMPTY_FILTERS, activeFilters, type BoardFiltersState,
} from '../components/task/BoardFilters';
import NewTaskForm from '../components/task/NewTaskForm';
import TaskCard from '../components/task/TaskCard';
import { TASK_PRIORITY_OPTIONS,  taskPriorityLevel } from '../components/task/axis';
import { invalidateCache } from '../utils/requestDedup';
import { taskStatusAllowsDispatch, taskStatusLabel, useTaskStatusCatalog } from '../stores/taskStatusCatalog';
import { taskDateFilterToApi } from '../utils/taskDateRange';

type BoardGroup = {
  key: string;
  kind: string;
  status?: string;
  priority?: string;
  priority_level?: string;
  parent_id?: number | null;
  project_id?: number | null;
  assignee_kind?: Task['assignee_kind'];
  assignee_id?: string | null;
  label_id?: number | null;
  color?: string | null;
  property_id?: number;
  label?: string;
  count: number;
};

type SwimlaneGrouping = 'parent' | 'project' | 'assignee';
type BoardDrag = { task: Task; sourceKey: string; sourceCellKey?: string };
type SwimlanePreferences = {
  orderByGrouping: Record<SwimlaneGrouping, string[]>;
  collapsedByGrouping: Record<SwimlaneGrouping, string[]>;
};
type SwimlanePreferenceState = { userId: string | null; preferences: SwimlanePreferences };

const EMPTY_SWIMLANE_PREFERENCES: SwimlanePreferences = {
  orderByGrouping: { parent: [], project: [], assignee: [] },
  collapsedByGrouping: { parent: [], project: [], assignee: [] },
};

function swimlanePreferenceKey(group: BoardGroup): string {
  if (group.kind === 'parent' && group.label === '不可见父任务') return '__orphans__';
  if (group.key === '__none__') return 'none';
  return group.key;
}

function isPinnedSwimlane(group: BoardGroup): boolean {
  return group.key === '__none__' || (group.kind === 'parent' && group.label === '不可见父任务');
}

function swimlanePreferenceStorageKey(userId: string): string {
  return `agentflow:task-swimlane:v1:${encodeURIComponent(userId)}`;
}

function readSwimlanePreferences(userId: string): SwimlanePreferences {
  try {
    const raw = localStorage.getItem(swimlanePreferenceStorageKey(userId));
    if (!raw) return EMPTY_SWIMLANE_PREFERENCES;
    const parsed = JSON.parse(raw);
    const readGroupingMap = (value: unknown): Record<SwimlaneGrouping, string[]> => {
      const map = value && typeof value === 'object' ? value as Record<string, unknown> : {};
      return {
        parent: Array.isArray(map.parent) ? map.parent.filter((entry): entry is string => typeof entry === 'string') : [],
        project: Array.isArray(map.project) ? map.project.filter((entry): entry is string => typeof entry === 'string') : [],
        assignee: Array.isArray(map.assignee) ? map.assignee.filter((entry): entry is string => typeof entry === 'string') : [],
      };
    };
    return {
      orderByGrouping: readGroupingMap(parsed?.orderByGrouping),
      collapsedByGrouping: readGroupingMap(parsed?.collapsedByGrouping),
    };
  } catch {
    return EMPTY_SWIMLANE_PREFERENCES;
  }
}

function reorderVisibleSwimlanes(storedOrder: string[], visibleOrder: string[], activeKey: string,
                                 targetKey: string): string[] {
  const from = visibleOrder.indexOf(activeKey);
  const to = visibleOrder.indexOf(targetKey);
  if (from < 0 || to < 0 || from === to) return storedOrder;
  const nextVisible = [...visibleOrder];
  const [moved] = nextVisible.splice(from, 1);
  nextVisible.splice(to, 0, moved);
  const visibleSet = new Set(visibleOrder);
  let cursor = 0;
  const merged = storedOrder.map((key) => visibleSet.has(key) ? nextVisible[cursor++] : key);
  return [...merged, ...nextVisible.slice(cursor)];
}

function orderSwimlaneGroups(groups: BoardGroup[], storedOrder: string[]): BoardGroup[] {
  const pinned = groups.filter((group) => isPinnedSwimlane(group));
  const movable = groups.filter((group) => !isPinnedSwimlane(group));
  const order = new Map(storedOrder.map((key, index) => [key, index]));
  return [
    ...pinned.filter((group) => !(group.kind === 'parent' && group.label === '不可见父任务')),
    ...pinned.filter((group) => group.kind === 'parent' && group.label === '不可见父任务'),
    ...movable.map((group, index) => ({ group, index })).sort((left, right) => {
      const leftIndex = order.get(swimlanePreferenceKey(left.group));
      const rightIndex = order.get(swimlanePreferenceKey(right.group));
      if (leftIndex != null && rightIndex != null) return leftIndex - rightIndex;
      if (leftIndex != null) return -1;
      if (rightIndex != null) return 1;
      return left.index - right.index;
    }).map(({ group }) => group),
  ];
}

function swimlaneCellKey(groupKey: string, status: Task['status']): string {
  return `${groupKey}:${status}`;
}

function isUnavailableParentLane(group?: BoardGroup): boolean {
  return group?.kind === 'parent' && group.label === '不可见父任务';
}

const taskTableColumns = (t: ReturnType<typeof useTranslation>) => [
  { key: 'title', label: t('任务', 'Task') }, { key: 'identifier', label: t('编号', 'ID') }, { key: 'status', label: t('状态', 'Status') },
  { key: 'triage', label: t('受理', 'Triage') }, { key: 'priority', label: t('优先级', 'Priority') },
  { key: 'assignee', label: t('负责人', 'Assignee') }, { key: 'project', label: t('项目', 'Project') },
  { key: 'start_date', label: t('开始日期', 'Start date') }, { key: 'due_date', label: t('截止日期', 'Due date') },
  { key: 'labels', label: t('标签', 'Labels') },
] as const;

function positionAtIndex(tasks: Task[], index: number): number {
  const previous = tasks[index - 1];
  const next = tasks[index];
  const previousPosition = previous?.position ?? (index - 1);
  const nextPosition = next?.position ?? index;
  if (previous && next) return (previousPosition + nextPosition) / 2;
  if (previous) return previousPosition + 1;
  if (next) return nextPosition - 1;
  return 0;
}

function compareTaskPosition(left: Task, right: Task): number {
  if (left.position == null || right.position == null) {
    if (left.position == null && right.position != null) return 1;
    if (right.position == null && left.position != null) return -1;
  } else if (left.position !== right.position) {
    return left.position - right.position;
  }
  const byUpdated = String(right.updated_at || '').localeCompare(String(left.updated_at || ''));
  return byUpdated || right.id - left.id;
}

function appendTaskFilterParams(params: URLSearchParams, query: TaskListQuery,
                                triageState?: TaskListQuery['triageState']) {
  if (query.mine) params.set('mine', 'true');
  if (triageState) params.set('triage_state', triageState);
  if (query.assigneeKind) params.set('assignee_kind', query.assigneeKind);
  if (query.assigneeId) params.set('assignee_id', query.assigneeId);
  query.assignees?.forEach((value) => params.append('assignees', value));
  if (query.creatorId) params.set('creator_id', query.creatorId);
  query.creators?.forEach((value) => params.append('creators', value));
  if (query.projectId) params.set('project_id', query.projectId);
  query.projects?.forEach((value) => params.append('projects', value));
  if (query.labelId) params.set('label_id', query.labelId);
  query.labels?.forEach((value) => params.append('labels', String(value)));
  if (query.includeNoAssignee) params.set('include_no_assignee', 'true');
  if (query.includeNoProject) params.set('include_no_project', 'true');
  if (query.propertyFilters && Object.keys(query.propertyFilters).length) {
    params.set('properties', JSON.stringify(query.propertyFilters));
  }
  query.statuses?.forEach((value) => params.append('statuses', value));
  if (query.search?.trim()) params.set('q', query.search.trim());
  if (query.priorityLevel) params.set('priority_level', query.priorityLevel);
  else if (query.priority) params.set('priority', query.priority);
  query.priorities?.forEach((value) => params.append('priorities', value));
  if (query.scheduled) params.set('scheduled', 'true');
  if (query.due) params.set('due', query.due);
  if (query.dateField && query.dateStart && query.dateEnd) {
    params.set('date_field', query.dateField);
    params.set('date_start', query.dateStart);
    params.set('date_end', query.dateEnd);
  }
  if (query.runningOnly) params.set('running_only', 'true');
  if (query.includeArchived) params.set('include_archived', 'true');
}

export default function Tasks({ onOpenTask = () => {}, workspaceId = null }: {
  onOpenTask?: (id: number) => void; workspaceId?: number | null;
} = {}) {
  const uiText = useTranslation();
  const columnsForView = taskTableColumns(uiText);
  const { priorityLabels, triageLabels } = useTaskLabels();
  const { fetchTasksPage, createTask, assign } = useCollab();
  const statusDefinitions = useTaskStatusCatalog((state) => state.statuses);
  const fetchStatuses = useTaskStatusCatalog((state) => state.fetchStatuses);
  const statusKeys = useMemo(() => [...new Set([...TASK_STATUSES, ...statusDefinitions.map((status) => status.key)])], [statusDefinitions]);
  const statusSignature = JSON.stringify(statusKeys);
  const statusName = (status: string) => taskStatusLabel(status, uiText);
  const statusStyle = (key: string) => {
    const definition = statusDefinitions.find((row) => row.key === key);
    return definition && !definition.is_system ? {
      color: definition.color, borderColor: definition.color,
      backgroundColor: `${definition.color}22`,
    } : undefined;
  };
  useEffect(() => { void fetchStatuses(); }, [fetchStatuses]);
  const currentUserId = useAuth((state) => state.currentUser?.id ?? null);
  const [swimlanePreferenceState, setSwimlanePreferenceState] = useState<SwimlanePreferenceState>({
    userId: null, preferences: EMPTY_SWIMLANE_PREFERENCES,
  });
  const swimlanePreferences = swimlanePreferenceState.userId === currentUserId
    ? swimlanePreferenceState.preferences : EMPTY_SWIMLANE_PREFERENCES;
  const [filters, setFilters] = useState<BoardFiltersState>({ ...EMPTY_FILTERS });
  const [showCreate, setShowCreate] = useState(false);
  const [pageByColumn, setPageByColumn] = useState<Record<string, number>>({});
  const [boardPages, setBoardPages] = useState<Record<string, Task[]>>({});
  const [boardTotals, setBoardTotals] = useState<Record<string, number>>({});
  const [boardGroupsPage, setBoardGroupsPage] = useState(0);
  const [boardGroupTotal, setBoardGroupTotal] = useState(0);
  const [boardTaskTotal, setBoardTaskTotal] = useState(0);
  const [boardGroups, setBoardGroups] = useState<BoardGroup[]>(() =>
    TASK_STATUSES.map((status) => ({ key: status, kind: 'status', status, count: 0 })));
  const [boardLoading, setBoardLoading] = useState(false);
  const [boardError, setBoardError] = useState<string | null>(null);
  const [boardDragError, setBoardDragError] = useState<string | null>(null);
  const [boardDragNotice, setBoardDragNotice] = useState<string | null>(null);
  const [boardDrag, setBoardDrag] = useState<BoardDrag | null>(null);
  const boardDragRef = useRef<BoardDrag | null>(null);
  const [boardDropTargetKey, setBoardDropTargetKey] = useState<string | null>(null);
  const [boardDragBusy, setBoardDragBusy] = useState(false);
  const [boardRefreshKey, setBoardRefreshKey] = useState(0);
  const [foldedStages, setFoldedStages] = useState<string[]>([]);
  const [stacked, setStacked] = useState(true);
  const [view, setView] = useState<'board' | 'list' | 'table' | 'swimlane'>('board');
  const listLikeView = view === 'list' || view === 'table';
  const [swimlaneGroupBy, setSwimlaneGroupBy] = useState<SwimlaneGrouping>('assignee');
  const [swimlaneGroups, setSwimlaneGroups] = useState<BoardGroup[]>([]);
  const [swimlaneDragKey, setSwimlaneDragKey] = useState<string | null>(null);
  const [swimlaneDropTargetKey, setSwimlaneDropTargetKey] = useState<string | null>(null);
  const [swimlanePages, setSwimlanePages] = useState<Record<string, Task[]>>({});
  const [swimlaneTotals, setSwimlaneTotals] = useState<Record<string, number>>({});
  const [pageBySwimlane, setPageBySwimlane] = useState<Record<string, number>>({});
  const [swimlaneGroupsPage, setSwimlaneGroupsPage] = useState(0);
  const [swimlaneGroupTotal, setSwimlaneGroupTotal] = useState(0);
  const [swimlaneTotal, setSwimlaneTotal] = useState(0);
  const [swimlaneLoading, setSwimlaneLoading] = useState(false);
  const [swimlaneError, setSwimlaneError] = useState<string | null>(null);
  const [swimlaneRefreshKey, setSwimlaneRefreshKey] = useState(0);
  const [listTasks, setListTasks] = useState<Task[]>([]);
  const [listGroups, setListGroups] = useState<BoardGroup[]>([]);
  const [listGroupsPage, setListGroupsPage] = useState(0);
  const [listGroupTotal, setListGroupTotal] = useState(0);
  const [listGroupPages, setListGroupPages] = useState<Record<string, Task[]>>({});
  const [listGroupTotals, setListGroupTotals] = useState<Record<string, number>>({});
  const [pageByListGroup, setPageByListGroup] = useState<Record<string, number>>({});
  const [collapsedListGroupKeys, setCollapsedListGroupKeys] = useState<Set<string>>(() => new Set());
  const [listTotal, setListTotal] = useState(0);
  const [listPage, setListPage] = useState(0);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);
  const [listRefreshKey, setListRefreshKey] = useState(0);
  const [editingTableCell, setEditingTableCell] = useState<{ taskId: number; key: string } | null>(null);
  const [tableCellError, setTableCellError] = useState('');
  const [tableCellBusy, setTableCellBusy] = useState(false);
  const [tableLabelsByTask, setTableLabelsByTask] = useState<Record<number, any[]>>({});
  const [tableAssigneeDraft, setTableAssigneeDraft] = useState<{ taskId: number; kind: 'member' | 'agent' | 'team'; id: string } | null>(null);
  const [tableExpandedTaskIds, setTableExpandedTaskIds] = useState<Set<number>>(() => new Set());
  const [tableChildrenByTask, setTableChildrenByTask] = useState<Record<number, { tasks: Task[]; total: number }>>({});
  const [tableChildrenLoading, setTableChildrenLoading] = useState<Record<number, boolean>>({});
  const [tableChildrenErrors, setTableChildrenErrors] = useState<Record<number, string>>({});
  const tableChildrenGeneration = useRef(0);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [batchMode, setBatchMode] = useState<'status' | 'priority' | 'due_date' | 'assignee' | 'delete'>('status');
  const [batchValue, setBatchValue] = useState('todo');
  const [assigneeKind, setAssigneeKind] = useState<'member' | 'agent' | 'team'>('member');
  const [assigneeId, setAssigneeId] = useState('');
  const [directory, setDirectory] = useState<{ users: any[]; agents: any[]; teams: any[] }>({ users: [], agents: [], teams: [] });
  const [directoryLoaded, setDirectoryLoaded] = useState(false);
  const [projects, setProjects] = useState<any[]>([]);
  const [batchError, setBatchError] = useState('');
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchPreview, setBatchPreview] = useState<{ readyIds: number[]; checked: number } | null>(null);
  const [batchDeleteConfirm, setBatchDeleteConfirm] = useState(false);
  const listPageSize = 25;
  const groupDirectoryPageSize = 20;

  const selectedStatuses = useMemo(() => filters.statuses.length ? filters.statuses : filters.status ? [filters.status] : [],
    [filters.statuses, filters.status]);
  const selectedPriorities = useMemo(() => filters.priorities.length ? filters.priorities
    : filters.priorityLevel ? [filters.priorityLevel] : [], [filters.priorities, filters.priorityLevel]);
  const selectedAssignees = filters.assignees || [];
  const selectedCreators = useMemo(() => filters.creators.length ? filters.creators : filters.creatorId ? [filters.creatorId] : [],
    [filters.creators, filters.creatorId]);
  const selectedProjects = useMemo(() => filters.projects.length ? filters.projects : filters.projectId ? [filters.projectId] : [],
    [filters.projects, filters.projectId]);
  const selectedLabels = useMemo(() => filters.labels.length ? filters.labels : filters.labelId ? [Number(filters.labelId)] : [],
    [filters.labels, filters.labelId]);
  const selectedDateRange = taskDateFilterToApi(filters.dateFilter);
  // 过滤真打端点：需我处理 = 与我有关 + 已受理；负责人含 Agent = assignee_kind=agent
  const query = {
    mine: filters.urgent || undefined,
    triageState: filters.urgent ? ('triaged' as const) : undefined,
    assigneeKind: filters.agentAssignee ? ('agent' as const) : filters.assigneeKind || undefined,
    assigneeId: filters.assigneeId || undefined,
    assignees: selectedAssignees,
    creatorId: filters.creatorId || undefined,
    creators: selectedCreators,
    projectId: filters.projectId || undefined,
    projects: selectedProjects,
    labelId: filters.labelId || undefined,
    labels: selectedLabels,
    includeNoAssignee: filters.includeNoAssignee,
    includeNoProject: filters.includeNoProject,
    dateField: selectedDateRange?.dateField,
    dateStart: selectedDateRange?.dateStart,
    dateEnd: selectedDateRange?.dateEnd,
    runningOnly: filters.runningOnly,
    propertyFilters: filters.propertyFilters,
    statuses: selectedStatuses,
    search: filters.search,
    priority: filters.priority,
    priorityLevel: filters.priorityLevel || undefined,
    priorities: selectedPriorities,
    scheduled: filters.scheduled,
    due: filters.due,
    includeArchived: filters.includeArchived,
    sort: filters.sort,
    direction: filters.direction,
  };
  const queryMine = query.mine;
  const queryTriage = filters.triage || query.triageState;
  const queryKind = query.assigneeKind;
  const queryCreatorId = query.creatorId;
  const boardGroupBy = filters.boardGroupBy;
  const tableGroupBy = filters.tableGroupBy;
  useEffect(() => {
    setCollapsedListGroupKeys(new Set());
  }, [tableGroupBy, filters]);
  const boardPageSize = 8;
  const swimlanePageSize = 12;
  const swimlaneGroupsPageSize = 20;

  useEffect(() => {
    setSwimlaneDragKey(null);
    setSwimlaneDropTargetKey(null);
    setSwimlanePreferenceState({
      userId: currentUserId,
      preferences: currentUserId ? readSwimlanePreferences(currentUserId) : EMPTY_SWIMLANE_PREFERENCES,
    });
  }, [currentUserId]);

  useEffect(() => {
    if (!currentUserId || swimlanePreferenceState.userId !== currentUserId) return;
    try {
      localStorage.setItem(swimlanePreferenceStorageKey(currentUserId), JSON.stringify(swimlanePreferenceState.preferences));
    } catch {
      // Keep the view usable if browser storage is disabled or full.
    }
  }, [currentUserId, swimlanePreferenceState]);

  const orderedSwimlaneGroups = useMemo(() => orderSwimlaneGroups(
    swimlaneGroups, swimlanePreferences.orderByGrouping[swimlaneGroupBy],
  ), [swimlaneGroups, swimlanePreferences.orderByGrouping, swimlaneGroupBy]);

  const updateSwimlanePreferences = (update: (current: SwimlanePreferences) => SwimlanePreferences) => {
    if (!currentUserId) return;
    setSwimlanePreferenceState((current) => ({
      userId: currentUserId,
      preferences: update(current.userId === currentUserId ? current.preferences : EMPTY_SWIMLANE_PREFERENCES),
    }));
  };
  useEffect(() => {
    if (view !== 'board') return;
    let current = true;
    setBoardLoading(true); setBoardError(null);
    if (boardGroupBy !== 'status') {
      const params = new URLSearchParams({ group_by: boardGroupBy,
        limit: String(groupDirectoryPageSize), offset: String(boardGroupsPage * groupDirectoryPageSize) });
      appendTaskFilterParams(params, query, queryTriage);
      fetch(`/api/tasks/groups?${params.toString()}`).then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || '读取任务分组失败');
        return data;
      }).then(async (data) => {
        if (!current) return;
        const groups = (data.groups || []) as BoardGroup[];
        setBoardGroups(groups);
        setBoardGroupTotal(Number(data.group_total ?? groups.length));
        setBoardTaskTotal(Number(data.total || 0));
        const results = await Promise.all(groups.map(async (group) => {
          const result = await fetchTasksPage({ ...query, triageState: queryTriage, groupBy: boardGroupBy,
            groupKey: group.key, limit: boardPageSize,
            offset: (pageByColumn[group.key] || 0) * boardPageSize });
          return { group, ...result };
        }));
        if (!current) return;
        const pages: Record<string, Task[]> = {};
        const totals: Record<string, number> = {};
        for (const result of results) {
          pages[result.group.key] = result.tasks;
          totals[result.group.key] = result.total;
        }
        setBoardPages(pages); setBoardTotals(totals);
        setBoardError(results.find((result) => result.error)?.error || null);
        setBoardLoading(false);
      }).catch((error: any) => {
        if (!current) return;
        setBoardGroups([]); setBoardPages({}); setBoardTotals({});
        setBoardGroupTotal(0); setBoardTaskTotal(0);
        setBoardError(error?.message || '读取任务分组失败');
        setBoardLoading(false);
      });
      return () => { current = false; };
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void fetchTasksPage({ ...query, triageState: queryTriage, boardPages: pageByColumn,
        limit: boardPageSize, signal: controller.signal }).then(result => {
        if (!current) return;
        setBoardLoading(false);
        if (result.error) { setBoardError(result.error); return; }
        const pages: Record<string, Task[]> = {};
        for (const task of result.tasks) (pages[task.status] ??= []).push(task);
        const totals = result.statusTotals ?? Object.fromEntries(Object.entries(pages).map(([key, tasks]) => [key, tasks.length]));
        const keys = [...new Set([...statusKeys, ...Object.keys(totals)])];
        setBoardPages(pages);
        setBoardTotals(totals);
        setBoardGroupTotal(keys.length);
        setBoardTaskTotal(result.total);
        setBoardGroups(keys.map(status => ({ key: status, kind: 'status', status, label: statusName(status), count: totals[status] || 0 })));
      }).catch(error => {
        if (current) { setBoardError(error.message || '读取看板失败'); setBoardLoading(false); }
      });
    }, query.search?.trim() ? 220 : 0);
    return () => { current = false; window.clearTimeout(timer); controller.abort(); };
  }, [view, fetchTasksPage, boardGroupBy, boardGroupsPage, queryMine, queryTriage, queryKind, query.assigneeId, queryCreatorId,
    query.assignees, query.creators, query.projects, query.labels, query.includeNoAssignee, query.includeNoProject,
    query.projectId, query.labelId, query.statuses, query.priorities, query.scheduled, statusSignature,
    query.propertyFilters, query.search, query.priority, query.priorityLevel, query.due, query.includeArchived, query.sort, query.direction,
    query.dateField, query.dateStart, query.dateEnd, query.runningOnly,
    pageByColumn, boardRefreshKey]);

  useEffect(() => {
    setListPage(0); setPageByListGroup({});
    setBoardGroupsPage(0); setListGroupsPage(0);
  }, [filters]);

  useEffect(() => {
    if (!listLikeView) return;
    let current = true;
    const generation = ++tableChildrenGeneration.current;
    const cleanup = () => {
      current = false;
      if (tableChildrenGeneration.current === generation) tableChildrenGeneration.current += 1;
    };
    setListLoading(true);
    setListError(null);
    setTableExpandedTaskIds(new Set());
    setTableChildrenByTask({});
    setTableChildrenLoading({});
    setTableChildrenErrors({});
    const listQuery: TaskListQuery = {
      mine: queryMine,
      triageState: filters.triage || queryTriage,
      assigneeKind: queryKind,
      assigneeId: query.assigneeId,
      assignees: query.assignees,
      creatorId: queryCreatorId,
      creators: query.creators,
      projectId: query.projectId,
      projects: query.projects,
      labelId: query.labelId,
      labels: query.labels,
      includeNoAssignee: query.includeNoAssignee,
      includeNoProject: query.includeNoProject,
      dateField: query.dateField,
      dateStart: query.dateStart,
      dateEnd: query.dateEnd,
      runningOnly: query.runningOnly,
      propertyFilters: filters.propertyFilters,
      search: filters.search,
      statuses: query.statuses,
      priority: filters.priority,
      priorityLevel: filters.priorityLevel || undefined,
      priorities: query.priorities,
      scheduled: filters.scheduled,
      due: filters.due,
      includeArchived: filters.includeArchived,
      sort: filters.sort,
      direction: filters.direction,
    };
    const timer = window.setTimeout(() => {
      if (tableGroupBy === 'none') {
        void fetchTasksPage({ ...listQuery, limit: listPageSize, offset: listPage * listPageSize }).then((result) => {
          if (!current) return;
          setListTasks(result.tasks); setListGroups([]); setListGroupTotal(0);
          setListGroupPages({}); setListGroupTotals({});
          setListTotal(result.total); setListError(result.error); setListLoading(false);
        });
        return;
      }
      const params = new URLSearchParams({ group_by: tableGroupBy,
        limit: String(groupDirectoryPageSize), offset: String(listGroupsPage * groupDirectoryPageSize) });
      appendTaskFilterParams(params, listQuery, listQuery.triageState);
      void fetch(`/api/tasks/groups?${params.toString()}`).then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || '读取任务分组失败');
        return data;
      }).then(async (data) => {
        if (!current) return;
        const groups = (data.groups || []) as BoardGroup[];
        setListGroups(groups); setListTotal(data.total || 0);
        setListGroupTotal(Number(data.group_total ?? groups.length)); setListTasks([]);
        const results = await Promise.all(groups.map(async (group) => {
          const result = await fetchTasksPage({ ...listQuery, groupBy: tableGroupBy, groupKey: group.key,
            limit: listPageSize, offset: (pageByListGroup[group.key] || 0) * listPageSize });
          return { group, ...result };
        }));
        if (!current) return;
        const pages: Record<string, Task[]> = {};
        const totals: Record<string, number> = {};
        for (const result of results) { pages[result.group.key] = result.tasks; totals[result.group.key] = result.total; }
        setListGroupPages(pages); setListGroupTotals(totals);
        setListError(results.find((result) => result.error)?.error || null); setListLoading(false);
      }).catch((error: any) => {
        if (!current) return;
        setListTasks([]); setListGroups([]); setListGroupTotal(0);
        setListGroupPages({}); setListGroupTotals({});
        setListTotal(0); setListError(error?.message || '读取任务分组失败'); setListLoading(false);
      });
    }, 120);
    return () => { cleanup(); window.clearTimeout(timer); };
  }, [listLikeView, tableGroupBy, listGroupsPage, queryMine, queryTriage, queryKind, query.assigneeId, queryCreatorId,
    query.projectId, query.labelId, filters, listPage, pageByListGroup, listRefreshKey, fetchTasksPage]);

  useEffect(() => {
    if (view !== 'swimlane') return;
    let current = true;
    setSwimlaneLoading(true);
    setSwimlaneError(null);
    const params = new URLSearchParams({
      group_by: swimlaneGroupBy,
      limit: String(swimlaneGroupsPageSize),
      offset: String(swimlaneGroupsPage * swimlaneGroupsPageSize),
    });
    appendTaskFilterParams(params, query, queryTriage);
    fetch(`/api/tasks/groups?${params.toString()}`).then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '读取泳道分组失败');
      return data;
    }).then(async (data) => {
      if (!current) return;
      const groups = (data.groups || []) as BoardGroup[];
      setSwimlaneGroups(groups);
      setSwimlaneTotal(Number(data.total || 0));
      setSwimlaneGroupTotal(Number(data.group_total ?? groups.length));
      const cellQueries = groups.flatMap((group) => statusKeys.map((status) => ({ group, status,
        key: swimlaneCellKey(group.key, status) })));
      const results: Array<{ group: BoardGroup; status: Task['status']; key: string;
        tasks: Task[]; total: number; error: string | null }> = [];
      // Bound requests when a page contains many lanes. A lane directory page
      // can otherwise fan out into 140 simultaneous requests (20 × 7 statuses).
      for (let index = 0; index < cellQueries.length; index += 12) {
        const batch = await Promise.all(cellQueries.slice(index, index + 12).map(async ({ group, status, key }) => {
          if (selectedStatuses.length && !selectedStatuses.includes(status)) {
            return { group, status, key, tasks: [], total: 0, error: null };
          }
          const result = await fetchTasksPage({
            ...query,
            status,
            triageState: queryTriage,
            groupBy: swimlaneGroupBy,
            groupKey: group.key,
            limit: swimlanePageSize,
            offset: (pageBySwimlane[key] || 0) * swimlanePageSize,
          });
          return { group, status, key, ...result };
        }));
        if (!current) return;
        results.push(...batch);
      }
      if (!current) return;
      const pages: Record<string, Task[]> = {};
      const totals: Record<string, number> = {};
      for (const result of results) {
        pages[result.key] = result.tasks;
        totals[result.key] = result.total;
      }
      setSwimlanePages(pages);
      setSwimlaneTotals(totals);
      setSwimlaneError(results.find((result) => result.error)?.error || null);
      setSwimlaneLoading(false);
    }).catch((error: any) => {
      if (!current) return;
      setSwimlaneGroups([]);
      setSwimlanePages({});
      setSwimlaneTotals({});
      setSwimlaneError(error?.message || '读取泳道失败');
      setSwimlaneLoading(false);
    });
    return () => { current = false; };
  }, [view, swimlaneGroupBy, swimlaneGroupsPage, pageBySwimlane, swimlaneRefreshKey, statusKeys,
    fetchTasksPage, queryMine, queryTriage, queryKind, query.assigneeId, queryCreatorId,
    query.projectId, query.projects, query.labels, query.assignees, query.creators,
    query.includeNoAssignee, query.includeNoProject, selectedStatuses, query.propertyFilters, query.search,
    query.priority, query.priorityLevel, query.priorities, query.due, query.includeArchived, query.sort, query.direction,
    query.dateField, query.dateStart, query.dateEnd, query.runningOnly]);

  const currentTablePageTasks = tableGroupBy === 'none' ? listTasks : Object.values(listGroupPages).flat();
  const currentTablePageIds = new Set(currentTablePageTasks.map((task) => task.id));
  const tableVisibleChildIds = new Set([
    ...Object.values(tableChildrenByTask).flatMap(({ tasks }) => tasks.map((task) => task.id)),
    ...currentTablePageTasks.filter((task) => task.parent_id != null && currentTablePageIds.has(task.parent_id)).map((task) => task.id),
  ]);
  const flattenExpandedTableTasks = (tasks: Task[], depth = 0, ancestors = new Set<number>()): Task[] => tasks
    .filter((task) => depth > 0 || !tableVisibleChildIds.has(task.id))
    .flatMap((task) => ancestors.has(task.id) ? [] : [task, ...(tableExpandedTaskIds.has(task.id)
      ? flattenExpandedTableTasks(tableChildrenByTask[task.id]?.tasks || [], depth + 1, new Set(ancestors).add(task.id))
      : [])]);
  const visibleTableTasks = flattenExpandedTableTasks(currentTablePageTasks);
  const loadedTableTasks = Array.from(new Map([
    ...currentTablePageTasks,
    ...Object.values(tableChildrenByTask).flatMap(({ tasks }) => tasks),
  ].map((task) => [task.id, task])).values());
  const selectableTasks = listLikeView
    ? (view === 'table' ? visibleTableTasks : currentTablePageTasks)
    : view === 'swimlane' ? Object.values(swimlanePages).flat()
      : Object.values(boardPages).flat();
  const selectedTasks = (view === 'table' ? loadedTableTasks : selectableTasks).filter((task) => selectedIds.includes(task.id));
  const allVisibleSelected = selectableTasks.length > 0 && selectableTasks.every((task) => selectedIds.includes(task.id));

  useEffect(() => {
    setSelectedIds([]);
    setBatchPreview(null);
    setBatchDeleteConfirm(false);
    setBatchError('');
  }, [view, listPage, pageByColumn, pageByListGroup, pageBySwimlane,
    boardGroupsPage, listGroupsPage, swimlaneGroupsPage, filters]);

  useEffect(() => {
    setPageBySwimlane({});
    setSwimlaneGroupsPage(0);
  }, [filters, swimlaneGroupBy]);

  useEffect(() => {
    if (directoryLoaded) return;
    let current = true;
    Promise.all([
      fetch('/api/auth/list').then((r) => r.ok ? r.json() : Promise.reject()).catch(() => ({ users: [] })),
      fetch('/api/agents').then((r) => r.ok ? r.json() : Promise.reject()).catch(() => ({ agents: [] })),
      fetch('/api/teams').then((r) => r.ok ? r.json() : Promise.reject()).catch(() => ({ teams: [] })),
      fetch('/api/projects').then((r) => r.ok ? r.json() : Promise.reject()).catch(() => ({ projects: [] })),
    ]).then(([users, agents, teams, projectData]) => {
      if (current) {
        setDirectory({ users: users.users || [], agents: agents.agents || [], teams: (teams.teams || []).filter((team: any) => team.status === 'active' && team.leader_agent_id) });
        setProjects(projectData.projects || projectData.items || []);
      }
    }).finally(() => { if (current) setDirectoryLoaded(true); });
    return () => { current = false; };
  }, [directoryLoaded]);

  const expectedRevisionsFor = (ids: number[]) => {
    const idsSet = new Set(ids);
    const tasks = selectedTasks.filter((task) => idsSet.has(task.id));
    if (tasks.length !== ids.length || tasks.some((task) => typeof task.revision !== 'number')) return undefined;
    return Object.fromEntries(tasks.map((task) => [String(task.id), task.revision!]));
  };

  const postBatch = async (ids: number[], updates: Record<string, unknown>) => {
    if (!ids.length) return;
    const expectedRevisions = expectedRevisionsFor(ids);
    const response = await fetch('/api/tasks/batch', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids, updates, ...(expectedRevisions ? { expected_revisions: expectedRevisions } : {}) }),
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 409) {
      invalidateCache('/api/tasks');
      refreshCurrentView();
    }
    if (!response.ok) throw new Error(data.detail || '批量更新失败');
    invalidateCache('/api/tasks');
  };

  const deleteSelectedTasks = async () => {
    if (!selectedIds.length || batchBusy) return;
    setBatchBusy(true); setBatchError('');
    try {
      const response = await fetch('/api/tasks/batch-delete', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: selectedIds }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '删除任务失败');
      invalidateCache('/api/tasks');
      setSelectedIds([]); setBatchDeleteConfirm(false);
      refreshCurrentView();
    } catch (error: any) { setBatchError(error?.message || '删除任务失败'); }
    finally { setBatchBusy(false); }
  };

  const applyBatch = async (start?: boolean) => {
    if (!selectedIds.length || batchBusy) return;
    setBatchBusy(true); setBatchError('');
    try {
      let updates: Record<string, unknown>;
      if (batchMode === 'status') updates = { status: batchValue };
      else if (batchMode === 'priority') updates = { priority_level: batchValue };
      else if (batchMode === 'due_date') updates = { due_date: batchValue || null };
      else updates = { assignee_kind: assigneeKind, assignee_id: assigneeId, start: start === true };
      await postBatch(selectedIds, updates);
      setSelectedIds([]); setBatchPreview(null);
      refreshCurrentView();
    } catch (error: any) {
      setBatchError(error?.message || '批量更新失败');
    } finally { setBatchBusy(false); }
  };

  const prepareBatchAssignment = async () => {
    if (!assigneeId || !selectedIds.length) return;
    setBatchBusy(true); setBatchError('');
    try {
      const eligible = selectedTasks.filter((task) => taskStatusAllowsDispatch(task.status) && task.triage_state === 'triaged');
      const previews = await Promise.all(eligible.map(async (task) => {
        const response = await fetch('/api/tasks/dispatch-preview', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ event: 'assign', task_id: task.id, assignee_kind: assigneeKind, assignee_id: assigneeId, start: true }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || `任务 #${task.id} 的派发预览失败`);
        return { id: task.id, ready: Boolean(data.would_enqueue) };
      }));
      setBatchPreview({ readyIds: previews.filter((item) => item.ready).map((item) => item.id), checked: eligible.length });
    } catch (error: any) { setBatchError(error?.message || '派发预览失败'); }
    finally { setBatchBusy(false); }
  };

  const confirmBatchStart = async () => {
    if (!batchPreview) return;
    setBatchBusy(true); setBatchError('');
    try {
      const ready = new Set(batchPreview.readyIds);
      await postBatch(batchPreview.readyIds, { assignee_kind: assigneeKind, assignee_id: assigneeId, start: true });
      await postBatch(selectedIds.filter((id) => !ready.has(id)), { assignee_kind: assigneeKind, assignee_id: assigneeId, start: false });
      setSelectedIds([]); setBatchPreview(null);
      refreshCurrentView();
    } catch (error: any) { setBatchError(error?.message || '批量指派失败'); }
    finally { setBatchBusy(false); }
  };

  useEffect(() => { setPageByColumn({}); }, [filters]);
  useEffect(() => { setPageByColumn({}); }, [boardGroupBy]);
  const filteredTotal = listLikeView ? listTotal : view === 'swimlane' ? swimlaneTotal
    : boardGroupBy === 'status' ? Object.values(boardTotals).reduce((sum, count) => sum + count, 0)
      : boardTaskTotal;
  const refreshCurrentView = () => listLikeView ? setListRefreshKey((key) => key + 1)
    : view === 'swimlane' ? setSwimlaneRefreshKey((key) => key + 1)
      : setBoardRefreshKey((key) => key + 1);

  useEffect(() => {
    let timer: number | undefined;
    const onSync = (event: Event) => {
      const type = (event as CustomEvent<{ type?: string }>).detail?.type;
      if (type !== 'task:updated' && type !== 'run:updated' && type !== 'resync') return;
      if (timer !== undefined) return;
      timer = window.setTimeout(() => {
        timer = undefined;
        setListRefreshKey((key) => key + 1);
        setSwimlaneRefreshKey((key) => key + 1);
        setBoardRefreshKey((key) => key + 1);
      }, 800);
    };
    window.addEventListener('agentflow:web-sync', onSync);
    return () => { window.clearTimeout(timer); window.removeEventListener('agentflow:web-sync', onSync); };
  }, []);

  const beginBoardDrag = (event: DragEvent<HTMLElement>, task: Task, group: BoardGroup) => {
    if (!listGroupMoveUpdates(group) || boardDragBusy ||
        (group.kind !== 'status' && typeof task.revision !== 'number') || isUnavailableParentLane(group)) {
      event.preventDefault();
      return;
    }
    setBoardDragError(null);
    setBoardDropTargetKey(null);
    const drag = { task, sourceKey: group.kind === 'status' ? task.status : group.key };
    boardDragRef.current = drag;
    setBoardDrag(drag);
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', String(task.id));
    }
  };

  const dropBoardTask = async (event: DragEvent<HTMLElement>, group: BoardGroup, targetTask?: Task) => {
    event.preventDefault();
    event.stopPropagation();
    const drag = boardDragRef.current || boardDrag;
    boardDragRef.current = null;
    setBoardDrag(null);
    setBoardDropTargetKey(null);
    if (!drag || boardDragBusy) return;

    const sourceGroup = boardGroups.find((candidate) => candidate.key === drag.sourceKey) ||
      (group.kind === 'status' ? { key: drag.sourceKey, kind: 'status', status: drag.task.status, count: 0 } : undefined);
    if (!sourceGroup || sourceGroup.kind !== group.kind || isUnavailableParentLane(sourceGroup) ||
        isUnavailableParentLane(group)) return;
    const sourceUpdates = listGroupMoveUpdates(sourceGroup);
    const targetUpdates = listGroupMoveUpdates(group);
    if (!sourceUpdates || !targetUpdates) return;
    const changesGroup = sourceGroup.key !== group.key;
    const manualSameGroupReorder = group.kind === 'status' && filters.sort === 'position';
    if (!changesGroup && !manualSameGroupReorder) return;

    const moving = drag.task;
    if ((group.kind !== 'status' && typeof moving.revision !== 'number') || targetTask?.id === moving.id) return;
    const destinationStatus = group.kind === 'status' ? group.status as Task['status'] : moving.status;
    const sourceStatus = moving.status;
    const changesStatus = sourceStatus !== destinationStatus;
    const targetTasks = (boardPages[group.key] || []).filter((task) =>
      task.id !== moving.id && task.status === destinationStatus);
    const targetIndex = targetTask ? targetTasks.findIndex((task) => task.id === targetTask.id) : -1;
    const dropIndex = targetIndex >= 0 ? targetIndex : targetTasks.length;
    const nextPosition = filters.sort === 'position' ? positionAtIndex(targetTasks, dropIndex) : undefined;
    const sameRelativeMoveGroup = targetTasks.every((task) => task.project_id === moving.project_id &&
      (task.team_id || null) === (moving.team_id || null));
    const useRelativeMove = group.kind === 'status'
      ? nextPosition !== undefined && sameRelativeMoveGroup && typeof moving.revision === 'number'
      : changesGroup || (nextPosition !== undefined && sameRelativeMoveGroup && typeof moving.revision === 'number');
    const moveTargetUpdates = group.kind === 'status' ? {} : targetUpdates;
    const optimisticTask = { ...moving, ...targetUpdates, status: destinationStatus,
      ...(nextPosition === undefined ? {} : { position: nextPosition }) } as Task;
    const previousPages = boardPages;
    const previousTotals = boardTotals;

    setBoardPages((current) => {
      const next = { ...current };
      if (changesGroup) next[drag.sourceKey] = (next[drag.sourceKey] || []).filter((task) => task.id !== moving.id);
      next[group.key] = [...targetTasks.slice(0, dropIndex), optimisticTask, ...targetTasks.slice(dropIndex)];
      return next;
    });
    if (changesGroup) {
      setBoardTotals((current) => ({ ...current,
        [drag.sourceKey]: Math.max(0, (current[drag.sourceKey] || 0) - 1),
        [group.key]: (current[group.key] || 0) + 1,
      }));
    }

    setBoardDragBusy(true);
    setBoardDragError(null);
    setBoardDragNotice(null);
    try {
      const body = useRelativeMove
        ? { ...moveTargetUpdates, ...(changesStatus ? { status: destinationStatus } : {}),
            before_id: targetTasks[dropIndex - 1]?.id ?? null,
            after_id: targetTasks[dropIndex]?.id ?? null,
            ...(typeof moving.revision === 'number' ? { expected_revision: moving.revision } : {}) }
        : { ...moveTargetUpdates, ...(changesStatus ? { status: destinationStatus } : {}),
        ...(nextPosition === undefined ? {} : { position: nextPosition }),
        ...(typeof moving.revision === 'number' ? { expected_revision: moving.revision } : {}) };
      const response = await fetch(useRelativeMove ? `/api/tasks/${moving.id}/move` : `/api/tasks/${moving.id}`, {
        method: useRelativeMove ? 'POST' : 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const error = new Error(data.detail || '任务移动失败') as Error & { status?: number };
        error.status = response.status;
        throw error;
      }
      if (data.evidence_warning) setBoardDragNotice(data.evidence_warning);
      invalidateCache();
      refreshCurrentView();
    } catch (error: any) {
      setBoardPages(previousPages);
      setBoardTotals(previousTotals);
      setBoardDragError(error?.message || '任务移动失败');
      if (error?.status === 409) {
        invalidateCache();
        refreshCurrentView();
      }
    } finally {
      setBoardDragBusy(false);
    }
  };

  const beginSwimlaneDrag = (event: DragEvent<HTMLElement>, task: Task, group: BoardGroup) => {
    if (boardDragBusy || isUnavailableParentLane(group)) {
      event.preventDefault();
      return;
    }
    setBoardDragError(null);
    setBoardDropTargetKey(null);
    const drag = { task, sourceKey: group.key, sourceCellKey: swimlaneCellKey(group.key, task.status) };
    boardDragRef.current = drag;
    setBoardDrag(drag);
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', String(task.id));
    }
  };

  const dropSwimlaneTask = async (event: DragEvent<HTMLElement>, group: BoardGroup,
                                  destinationStatus: Task['status'], targetTask?: Task) => {
    event.preventDefault();
    event.stopPropagation();
    const drag = boardDragRef.current || boardDrag;
    boardDragRef.current = null;
    setBoardDrag(null);
    setBoardDropTargetKey(null);
    const sourceGroup = drag ? swimlaneGroups.find((candidate) => candidate.key === drag.sourceKey) : undefined;
    if (!drag || boardDragBusy || isUnavailableParentLane(sourceGroup) || isUnavailableParentLane(group)) return;

    const moving = drag.task;
    const sourceStatus = moving.status;
    const changesStatus = sourceStatus !== destinationStatus;
    const changesLane = drag.sourceKey !== group.key;
    const sourceCellKey = drag.sourceCellKey || swimlaneCellKey(drag.sourceKey, sourceStatus);
    const targetCellKey = swimlaneCellKey(group.key, destinationStatus);
    const changesCell = sourceCellKey !== targetCellKey;
    if (!changesStatus && !changesLane && filters.sort !== 'position') return;
    if (targetTask?.id === moving.id) return;
    if (typeof moving.revision !== 'number') {
      setBoardDragError('任务版本已过期，请刷新后重试');
      return;
    }

    const sourceCellTasks = swimlanePages[sourceCellKey] || [];
    const targetCellTasks = swimlanePages[targetCellKey] || [];
    const targetTasks = targetCellTasks.filter((task) => task.id !== moving.id);
    const displayDropIndex = targetTask
      ? Math.max(0, targetTasks.findIndex((task) => task.id === targetTask.id))
      : targetTasks.length;
    const relativeTasks = filters.sort === 'position' ? targetTasks : [...targetTasks].sort((left, right) => {
      const leftMissing = left.position == null;
      const rightMissing = right.position == null;
      if (leftMissing !== rightMissing) return leftMissing ? 1 : -1;
      if (!leftMissing && left.position !== right.position) return (left.position || 0) - (right.position || 0);
      const byUpdated = String(right.updated_at || '').localeCompare(String(left.updated_at || ''));
      return byUpdated || right.id - left.id;
    });
    const relativeDropIndex = targetTask
      ? Math.max(0, relativeTasks.findIndex((task) => task.id === targetTask.id))
      : relativeTasks.length;
    const nextPosition = positionAtIndex(relativeTasks, relativeDropIndex);
    const laneUpdates = group.kind === 'parent' ? { parent_id: group.parent_id ?? null }
      : group.kind === 'project' ? { project_id: group.project_id ?? null }
        : group.kind === 'assignee' ? {
          assignee_kind: group.assignee_kind ?? null,
          assignee_id: group.assignee_id ?? null,
        } : {};
    const optimisticTask = { ...moving, ...laneUpdates, status: destinationStatus, position: nextPosition };
    const nextSourceCell = sourceCellTasks.filter((task) => task.id !== moving.id);
    const nextTargetCell = [...targetTasks];
    nextTargetCell.splice(displayDropIndex, 0, optimisticTask);
    const previousPages = swimlanePages;

    setSwimlanePages((current) => changesCell
      ? { ...current, [sourceCellKey]: nextSourceCell, [targetCellKey]: nextTargetCell }
      : { ...current, [targetCellKey]: nextTargetCell });
    setBoardDragBusy(true);
    setBoardDragError(null);
    setBoardDragNotice(null);
    try {
      const useRelativeMove = changesLane || filters.sort === 'position';
      const body = useRelativeMove ? { ...laneUpdates,
        ...(changesStatus ? { status: destinationStatus } : {}),
        before_id: relativeTasks[relativeDropIndex - 1]?.id ?? null,
        after_id: relativeTasks[relativeDropIndex]?.id ?? null,
        expected_revision: moving.revision }
        : { status: destinationStatus, expected_revision: moving.revision };
      const response = await fetch(useRelativeMove ? `/api/tasks/${moving.id}/move` : `/api/tasks/${moving.id}`, {
        method: useRelativeMove ? 'POST' : 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const error = new Error(data.detail || '任务移动失败') as Error & { status?: number };
        error.status = response.status;
        throw error;
      }
      if (data.evidence_warning) setBoardDragNotice(data.evidence_warning);
      invalidateCache();
      refreshCurrentView();
    } catch (error: any) {
      setSwimlanePages(previousPages);
      setBoardDragError(error?.message || '任务移动失败');
      if (error?.status === 409) {
        invalidateCache();
        refreshCurrentView();
      }
    } finally {
      setBoardDragBusy(false);
    }
  };

  const toggleSwimlaneCollapse = (group: BoardGroup) => {
    const key = swimlanePreferenceKey(group);
    updateSwimlanePreferences((current) => {
      const collapsed = current.collapsedByGrouping[swimlaneGroupBy];
      return {
        ...current,
        collapsedByGrouping: {
          ...current.collapsedByGrouping,
          [swimlaneGroupBy]: collapsed.includes(key)
            ? collapsed.filter((item) => item !== key) : [...collapsed, key],
        },
      };
    });
  };

  const beginSwimlaneReorder = (event: DragEvent<HTMLElement>, group: BoardGroup) => {
    if (isPinnedSwimlane(group)) {
      event.preventDefault();
      return;
    }
    const key = swimlanePreferenceKey(group);
    setSwimlaneDragKey(key);
    setSwimlaneDropTargetKey(null);
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', key);
    }
  };

  const beginSwimlanePointerReorder = (event: ReactPointerEvent<HTMLElement>, group: BoardGroup) => {
    if (event.button !== 0 || isPinnedSwimlane(group)) return;
    event.preventDefault();
    setSwimlaneDragKey(swimlanePreferenceKey(group));
    setSwimlaneDropTargetKey(null);
  };

  const finishSwimlaneReorder = (event: DragEvent<HTMLElement> | ReactPointerEvent<HTMLElement>, target: BoardGroup) => {
    if (!swimlaneDragKey) return;
    event.preventDefault();
    event.stopPropagation();
    const activeKey = swimlaneDragKey;
    setSwimlaneDragKey(null);
    setSwimlaneDropTargetKey(null);
    if (isPinnedSwimlane(target)) return;
    const active = orderedSwimlaneGroups.find((group) => swimlanePreferenceKey(group) === activeKey);
    if (!active || isPinnedSwimlane(active)) return;
    const visibleOrder = orderedSwimlaneGroups.filter((group) => !isPinnedSwimlane(group))
      .map(swimlanePreferenceKey);
    const nextOrder = reorderVisibleSwimlanes(
      swimlanePreferences.orderByGrouping[swimlaneGroupBy], visibleOrder,
      activeKey, swimlanePreferenceKey(target),
    );
    updateSwimlanePreferences((current) => ({
      ...current,
      orderByGrouping: { ...current.orderByGrouping, [swimlaneGroupBy]: nextOrder },
    }));
  };

  const active = activeFilters(filters);
  const groupLabel = (group: BoardGroup) => {
    if (group.kind === 'status') return statusName(group.status || group.key);
    if (group.kind === 'priority_level') return group.label || ({ urgent: '紧急', high: '高', medium: '普通', low: '低', none: '无优先级' }[group.priority_level || ''] || group.key);
    if (group.kind === 'priority') return group.label || ({ high: '高', normal: '普通', low: '低' }[group.priority || ''] || group.key);
    if (group.kind === 'label') return group.label || '无标签';
    if (group.kind === 'project') {
      if (group.project_id == null) return '无项目';
      const project = projects.find((entry: any) => String(entry.id) === String(group.project_id));
      return project?.name || project?.title || group.label || `${uiText('项目 #', 'Project #')}${group.project_id}`;
    }
    if (group.kind === 'assignee') {
      if (!group.assignee_kind || !group.assignee_id) return uiText('未指派', 'Unassigned');
      const collection = group.assignee_kind === 'member' ? directory.users
        : group.assignee_kind === 'agent' ? directory.agents : directory.teams;
      const actor = collection.find((entry: any) => String(entry.id) === String(group.assignee_id));
      return actor?.name || actor?.display_name || group.label || `${group.assignee_kind} · ${group.assignee_id}`;
    }
    return group.label || group.key;
  };
  const listGroupMoveUpdates = (group: BoardGroup): Record<string, unknown> | null => {
    if (group.kind === 'status' && group.status) return { status: group.status };
    if (group.kind === 'project') return { project_id: group.project_id ?? null };
    if (group.kind === 'assignee') return {
      assignee_kind: group.assignee_kind ?? null,
      assignee_id: group.assignee_id ?? null,
    };
    if (group.kind === 'parent') return { parent_id: group.parent_id ?? null };
    return null;
  };
  const canDragListTask = (task: Task, group?: BoardGroup) => Boolean(
    (view === 'list' || view === 'table') && group && !boardDragBusy && typeof task.revision === 'number' &&
    listGroupMoveUpdates(group) && !isUnavailableParentLane(group),
  );
  const beginListTaskDrag = (event: DragEvent<HTMLElement>, task: Task, group?: BoardGroup) => {
    if (!group || !canDragListTask(task, group)) {
      event.preventDefault();
      return;
    }
    setBoardDragError(null);
    setBoardDragNotice(null);
    const drag = { task, sourceKey: group.key };
    boardDragRef.current = drag;
    setBoardDrag(drag);
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', String(task.id));
    }
  };
  const dropListTask = async (event: DragEvent<HTMLElement>, group: BoardGroup, targetTask?: Task) => {
    event.preventDefault();
    event.stopPropagation();
    const drag = boardDragRef.current || boardDrag;
    boardDragRef.current = null;
    setBoardDrag(null);
    if (!drag || boardDragBusy || (view !== 'list' && view !== 'table')) return;
    const sourceGroup = listGroups.find((candidate) => candidate.key === drag.sourceKey);
    if (!sourceGroup || isUnavailableParentLane(sourceGroup) || isUnavailableParentLane(group)) return;
    const sourceUpdates = listGroupMoveUpdates(sourceGroup);
    const targetUpdates = listGroupMoveUpdates(group);
    if (!sourceUpdates || !targetUpdates || sourceGroup.kind !== group.kind) return;
    const changesGroup = sourceGroup.key !== group.key;
    const manualSameGroupReorder = filters.sort === 'position';
    if (!changesGroup && !manualSameGroupReorder) {
      setBoardDragNotice('切换到人工排序后可调整当前分组内顺序。');
      return;
    }
    const moving = drag.task;
    if (typeof moving.revision !== 'number' || targetTask?.id === moving.id) return;

    const destinationStatus = group.kind === 'status' ? group.status : moving.status;
    let targetTasks = (listGroupPages[group.key] || []).filter((task) =>
      task.id !== moving.id && task.status === destinationStatus,
    );
    if (group.kind === 'status') {
      targetTasks = targetTasks.filter((task) => task.project_id === moving.project_id &&
        (task.team_id || null) === (moving.team_id || null));
    }
    targetTasks = [...targetTasks].sort(compareTaskPosition);
    let dropIndex: number;
    if (filters.sort === 'position') {
      const targetIndex = targetTask ? targetTasks.findIndex((task) => task.id === targetTask.id) : -1;
      dropIndex = targetIndex >= 0 ? targetIndex : targetTasks.length;
    } else {
      dropIndex = targetTasks.findIndex((task) => compareTaskPosition(moving, task) < 0);
      if (dropIndex < 0) dropIndex = targetTasks.length;
    }
    const optimisticTask = { ...moving, ...targetUpdates } as Task;
    const previousPages = listGroupPages;
    const previousTotals = listGroupTotals;
    setListGroupPages((current) => {
      const next = { ...current };
      if (changesGroup) next[drag.sourceKey] = (next[drag.sourceKey] || []).filter((task) => task.id !== moving.id);
      next[group.key] = [...targetTasks.slice(0, dropIndex), optimisticTask, ...targetTasks.slice(dropIndex)];
      return next;
    });
    if (changesGroup) setListGroupTotals((current) => ({
      ...current,
      [drag.sourceKey]: Math.max(0, (current[drag.sourceKey] ?? listGroupTotals[drag.sourceKey] ?? sourceGroup.count) - 1),
      [group.key]: (current[group.key] ?? listGroupTotals[group.key] ?? group.count) + 1,
    }));
    setBoardDragBusy(true);
    setBoardDragError(null);
    setBoardDragNotice(null);
    try {
      const body = {
        ...targetUpdates,
        before_id: targetTasks[dropIndex - 1]?.id ?? null,
        after_id: targetTasks[dropIndex]?.id ?? null,
        expected_revision: moving.revision,
      };
      const useRelativeMove = sourceGroup.kind !== 'status' || filters.sort === 'position';
      const response = await fetch(`/api/tasks/${moving.id}${useRelativeMove ? '/move' : ''}`, {
        method: useRelativeMove ? 'POST' : 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(useRelativeMove ? body : { status: group.status, expected_revision: moving.revision }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const error = new Error(data.detail || '任务移动失败') as Error & { status?: number };
        error.status = response.status;
        throw error;
      }
      invalidateCache();
      refreshCurrentView();
    } catch (error: any) {
      setListGroupPages(previousPages);
      if (changesGroup) setListGroupTotals(previousTotals);
      setBoardDragError(error?.message || '任务移动失败');
      if (error?.status === 409) {
        invalidateCache();
        refreshCurrentView();
      }
    } finally {
      setBoardDragBusy(false);
    }
  };
  const hasListRows = tableGroupBy === 'none' ? listTasks.length > 0
    : Object.values(listGroupPages).some((rows) => rows.length > 0);
  const visibleTaskTableColumns = filters.tableColumns.flatMap((key) => {
    const column = columnsForView.find((item) => item.key === key);
    return column ? [column] : [];
  });
  const saveTaskTableRequest = async (task: Task, path: string, body: Record<string, unknown>, method: 'PUT' | 'POST' = 'PUT') => {
    if (tableCellBusy) return;
    setTableCellBusy(true);
    setTableCellError('');
    try {
      const response = await fetch(`/api/tasks/${task.id}${path}`, {
        method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
          ...body, ...(typeof task.revision === 'number' ? { expected_revision: task.revision } : {}),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const error = new Error(data.detail || '任务更新失败') as Error & { status?: number };
        error.status = response.status;
        throw error;
      }
      setEditingTableCell(null);
      invalidateCache();
      refreshCurrentView();
    } catch (error: any) {
      setTableCellError(error?.message || '任务更新失败');
      if (error?.status === 409) {
        invalidateCache();
        refreshCurrentView();
      }
    } finally {
      setTableCellBusy(false);
    }
  };
  const saveTaskTableCell = (task: Task, field: 'status' | 'triage_state' | 'priority_level' | 'start_date' | 'due_date', value: string) =>
    saveTaskTableRequest(task, '', { [field]: field.endsWith('_date') && !value ? null : value });
  const openTaskTableLabels = async (task: Task) => {
    setTableCellError('');
    setEditingTableCell({ taskId: task.id, key: 'labels' });
    if (tableLabelsByTask[task.id]) return;
    try {
      const response = await fetch(`/api/tasks/labels?task_id=${task.id}`);
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '读取任务标签失败');
      setTableLabelsByTask((current) => ({ ...current, [task.id]: data.labels || [] }));
    } catch (error: any) {
      setTableCellError(error?.message || '读取任务标签失败');
      setEditingTableCell(null);
    }
  };
  const loadTableChildren = async (task: Task) => {
    const generation = tableChildrenGeneration.current;
    const cached = tableChildrenByTask[task.id];
    const offset = cached?.tasks.length || 0;
    setTableChildrenLoading((current) => ({ ...current, [task.id]: true }));
    setTableChildrenErrors((current) => ({ ...current, [task.id]: '' }));
    try {
      const response = await fetch(`/api/tasks/${task.id}/children?limit=30&offset=${offset}`);
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '读取子任务失败');
      if (generation !== tableChildrenGeneration.current) return;
      const children = Array.isArray(data.tasks) ? data.tasks as Task[] : [];
      setTableChildrenByTask((current) => {
        const previous = current[task.id]?.tasks || [];
        const merged = offset === 0 ? children
          : [...previous, ...children.filter((child) => !previous.some((item) => item.id === child.id))];
        return { ...current, [task.id]: { tasks: merged, total: Number(data.total ?? merged.length) } };
      });
    } catch (error: any) {
      if (generation === tableChildrenGeneration.current) {
        setTableChildrenErrors((current) => ({ ...current, [task.id]: error?.message || '读取子任务失败' }));
      }
    } finally {
      if (generation === tableChildrenGeneration.current) {
        setTableChildrenLoading((current) => ({ ...current, [task.id]: false }));
      }
    }
  };
  const renderListTask = (task: Task, group?: BoardGroup) => (
    <article key={task.id} className="panel task-result-row" draggable={canDragListTask(task, group)}
      onDragStart={(event) => beginListTaskDrag(event, task, group)}
      onDragEnd={() => setBoardDrag(null)}
      onDragOver={(event) => { if (boardDrag && !boardDragBusy) event.preventDefault(); }}
      onDrop={(event) => { if (group) void dropListTask(event, group, task); }}
      style={canDragListTask(task, group) ? { cursor: 'grab' } : undefined}>
      <label className="task-select-control"><input type="checkbox" aria-label={`${uiText('选择任务 ', 'Select task ')}${task.id}`} checked={selectedIds.includes(task.id)} onChange={(event) => setSelectedIds((ids) => event.target.checked ? [...new Set([...ids, task.id])] : ids.filter((id) => id !== task.id))} /></label>
      <button type="button" className="task-result-open" onClick={() => onOpenTask(task.id)}
        aria-label={`${uiText('查看任务详情：', 'View task: ')}${task.title}`}>
        <strong>{task.title}</strong>
        <span className="task-result-meta">
          <span className={`chip status-${task.status}`} style={statusStyle(task.status)}>{statusName(task.status)}</span>
          <span className={`chip ${task.triage_state === 'triaged' ? 'ok' : 'warn'}`}>{task.triage_state === 'triaged' ? uiText('已受理', 'Accepted') : uiText('待受理', 'Pending')}</span>
          <span className={`chip priority-chip priority-${taskPriorityLevel(task)}`}>
            {uiText('优先级', 'Priority')} {priorityLabels[taskPriorityLevel(task)]}
          </span>
          <span className="chip">{task.assignee_kind ? `${task.assignee_kind} · ${task.assignee_id}` : uiText('未指派', 'Unassigned')}</span>
          {task.start_date && <span className="chip">{uiText('开始', 'Start')} {task.start_date}</span>}
          {task.due_date && <span className="chip">{uiText('截止', 'Due')} {task.due_date}</span>}
          {task.labels?.map((label) => <span key={label.id} className="chip" style={{ color: label.color, borderColor: label.color }}>{label.name}</span>)}
        </span>
        {task.description && !(filters.search?.trim() && task.match_source === 'description') &&
          <span className="task-result-description">{task.description}</span>}
        {filters.search?.trim() && task.match_source && (() => {
          const excerpt = task.match_source === 'comment' ? task.matched_comment_snippet
            : task.match_source === 'description' ? task.matched_description_snippet
              : task.matched_snippet;
          if (!excerpt) return null;
          const sourceLabel = ({ title: '标题', description: '说明', comment: '讨论', creator: '创建者', assignee: '负责人' } as const)[task.match_source];
          return <span className="task-result-match"><span className="task-result-match-source">{uiText('命中', 'Hits')}{sourceLabel}</span>
            <span className="task-result-match-snippet">{excerpt}</span></span>;
        })()}
      </button>
    </article>
  );
  const renderTaskTableChoice = (task: Task, field: 'status' | 'triage_state' | 'priority_level',
                                 label: string, value: string, options: Array<[string, string]>) => (
    editingTableCell?.taskId === task.id && editingTableCell.key === field
      ? <select aria-label={`${label}${uiText('编辑：', ' editor: ')}${task.title}`} autoFocus disabled={tableCellBusy} value={value}
          onChange={(event) => void saveTaskTableCell(task, field, event.target.value)}>
          {options.map(([option, optionLabel]) => <option key={option} value={option}>{optionLabel}</option>)}
        </select>
      : <button type="button" className="btn btn-ghost btn-sm" aria-label={`${uiText('编辑', 'Edit ')}${label}${uiText('：', ': ')}${task.title}`}
          onClick={() => { setTableCellError(''); setEditingTableCell({ taskId: task.id, key: field }); }}>
          <span className={`chip ${field === 'status' ? `status-${task.status}` : field === 'priority_level' ? `priority-chip priority-${value}` : ''}`}
            style={field === 'status' ? statusStyle(task.status) : undefined}>
            {field === 'status' ? statusName(task.status)
              : field === 'triage_state' ? triageLabels[task.triage_state]
              : priorityLabels[value as keyof typeof priorityLabels]}
          </span>
        </button>
  );
  const renderTaskTableRows = (tasks: Task[], group?: BoardGroup, depth = 0,
                               ancestors = new Set<number>()): JSX.Element[] => tasks
    .filter((task) => depth > 0 || !tableVisibleChildIds.has(task.id))
    .flatMap((task) => {
      if (ancestors.has(task.id)) return [];
      const childState = tableChildrenByTask[task.id];
      const children = childState?.tasks || [];
      const expanded = tableExpandedTaskIds.has(task.id);
      const isLoading = !!tableChildrenLoading[task.id];
      const childError = tableChildrenErrors[task.id];
      const row = <tr key={task.id} data-task-depth={depth} draggable={canDragListTask(task, group)}
        onDragStart={(event) => beginListTaskDrag(event, task, group)}
        onDragEnd={() => { boardDragRef.current = null; setBoardDrag(null); }}
        onDragOver={(event) => { if ((boardDragRef.current || boardDrag) && !boardDragBusy) event.preventDefault(); }}
        onDrop={(event) => { if (group) void dropListTask(event, group, task); }}
        style={canDragListTask(task, group) ? { cursor: 'grab' } : undefined}>{visibleTaskTableColumns.map(({ key }) => {
          if (key === 'identifier') return <td key={key}><code>{taskIdentifier(task)}</code></td>;
          if (key === 'title') return <td key={key}><div className="task-table-title-cell">
            <input type="checkbox" aria-label={`${uiText('选择任务 ', 'Select task ')}${task.id}`} checked={selectedIds.includes(task.id)}
              onChange={(event) => setSelectedIds((ids) => event.target.checked
                ? [...new Set([...ids, task.id])] : ids.filter((id) => id !== task.id))} />
            <span style={{ display: 'inline-flex', alignItems: 'center', paddingInlineStart: depth * 18 }}>
              {childState?.total === 0 ? <span aria-hidden="true" style={{ width: 28, display: 'inline-block' }} />
                : <button type="button" className="btn btn-ghost btn-sm" disabled={isLoading}
                    aria-label={isLoading ? `${uiText('加载子任务中：', 'Loading subtasks: ')}${task.title}` : expanded ? `${uiText('折叠子任务：', 'Collapse subtasks: ')}${task.title}`
                      : childError ? `${uiText('重试加载子任务：', 'Retry subtasks: ')}${task.title}` : `${uiText('展开子任务：', 'Expand subtasks: ')}${task.title}`}
                    aria-expanded={expanded} onClick={() => {
                      if (expanded) {
                        setTableExpandedTaskIds((current) => { const next = new Set(current); next.delete(task.id); return next; });
                        return;
                      }
                      setTableExpandedTaskIds((current) => new Set(current).add(task.id));
                      if (!childState || children.length < childState.total || childError) void loadTableChildren(task);
                    }}>{isLoading ? '…' : expanded ? '▾' : '▸'}</button>}
              <button type="button" className="btn btn-ghost btn-sm task-table-title"
                aria-label={`${uiText('查看任务详情：', 'View task: ')}${task.title}`} onClick={() => onOpenTask(task.id)}>{task.title}</button>
            </span>
          </div>{childError && <button type="button" className="btn btn-ghost btn-sm"
            disabled={isLoading} onClick={() => void loadTableChildren(task)}>{uiText('读取失败：', 'Load failed: ')}{childError} {uiText('· 重试', '· Retry')}</button>}</td>;
          if (key === 'status') return <td key={key}>{renderTaskTableChoice(task, 'status', uiText('状态', 'Status'), task.status,
            statusKeys.map((status) => [status, statusName(status)]))}</td>;
          if (key === 'triage') return <td key={key}>{renderTaskTableChoice(task, 'triage_state', uiText('受理', 'Triage'), task.triage_state,
            [['needs_triage', triageLabels.needs_triage], ['triaged', triageLabels.triaged]])}</td>;
          if (key === 'priority') {
            const priority = taskPriorityLevel(task);
            return <td key={key}>{renderTaskTableChoice(task, 'priority_level', uiText('优先级', 'Priority'), priority,
              TASK_PRIORITY_OPTIONS.map((option) => [option, priorityLabels[option]]))}</td>;
          }
          if (key === 'assignee') {
            const editing = editingTableCell?.taskId === task.id && editingTableCell.key === 'assignee';
            const taskKind = task.assignee_kind === 'agent' || task.assignee_kind === 'team' ? task.assignee_kind : 'member';
            const kind: 'member' | 'agent' | 'team' = editing && tableAssigneeDraft?.taskId === task.id ? tableAssigneeDraft.kind : taskKind;
            const collection = kind === 'agent' ? directory.agents : kind === 'team' ? directory.teams : directory.users;
            const currentActor = collection.find((entry: any) => String(entry.id) === String(task.assignee_id));
            return <td key={key}>{editing
              ? <>
                <select aria-label={`${uiText('负责人类型编辑：', 'Assignee type: ')}${task.title}`} disabled={tableCellBusy} value={kind}
                  onChange={(event) => setTableAssigneeDraft({ taskId: task.id, kind: event.target.value as 'member' | 'agent' | 'team', id: '' })}>
                  <option value="member">{uiText('成员', 'Members')}</option><option value="agent">Agent</option><option value="team">{uiText('团队', 'Team')}</option>
                </select>
                <select aria-label={`${uiText('负责人编辑：', 'Assignee: ')}${task.title}`} autoFocus disabled={tableCellBusy} value={tableAssigneeDraft?.taskId === task.id ? tableAssigneeDraft.id : String(task.assignee_id || '')}
                  onChange={(event) => {
                    const id = event.target.value;
                    setTableAssigneeDraft({ taskId: task.id, kind, id });
                    if (id !== String(task.assignee_id || '') || (id && kind !== taskKind)) void saveTaskTableRequest(task, '/assign', {
                      assignee_kind: id ? kind : null, assignee_id: id || null, start: false,
                    }, 'POST');
                  }}>
                  <option value="">{uiText('未指派（清除负责人）', 'Unassigned (clear assignee)')}</option>
                  {collection.map((entry: any) => <option key={entry.id} value={String(entry.id)}>{entry.name || entry.title || `#${entry.id}`}</option>)}
                </select>
              </>
              : <button type="button" className="btn btn-ghost btn-sm" aria-label={`${uiText('编辑负责人：', 'Edit assignee: ')}${task.title}`}
                  onClick={() => { setTableCellError(''); setTableAssigneeDraft({ taskId: task.id, kind: taskKind, id: String(task.assignee_id || '') }); setEditingTableCell({ taskId: task.id, key: 'assignee' }); }}>
                  {currentActor?.name || currentActor?.title || (task.assignee_id ? `${kind} · ${task.assignee_id}` : uiText('未指派', 'Unassigned'))}
                </button>}</td>;
          }
          if (key === 'project') {
            const editing = editingTableCell?.taskId === task.id && editingTableCell.key === 'project';
            const project = projects.find((entry: any) => String(entry.id) === String(task.project_id));
            return <td key={key}>{editing
              ? <select aria-label={`${uiText('项目编辑：', 'Project: ')}${task.title}`} autoFocus disabled={tableCellBusy}
                  value={task.project_id == null ? '' : String(task.project_id)}
                  onChange={(event) => void saveTaskTableRequest(task, '', {
                    project_id: event.target.value ? Number(event.target.value) : null,
                  })}>
                  <option value="">{uiText('无项目', 'No project')}</option>
                  {projects.map((entry: any) => <option key={entry.id} value={String(entry.id)}>
                    {entry.name || entry.title || `${uiText('项目 #', 'Project #')}${entry.id}`}
                  </option>)}
                </select>
              : <button type="button" className="btn btn-ghost btn-sm" aria-label={`${uiText('编辑项目：', 'Edit project: ')}${task.title}`}
                  onClick={() => { setTableCellError(''); setEditingTableCell({ taskId: task.id, key: 'project' }); }}>
                  {project?.name || project?.title || (task.project_id ? `${uiText('项目 #', 'Project #')}${task.project_id}` : uiText('未关联', 'Unlinked'))}
                </button>}</td>;
          }
          if (key === 'start_date' || key === 'due_date') {
            const dateLabel = key === 'start_date' ? uiText('开始日期', 'Start date') : uiText('截止日期', 'Due date');
            const editing = editingTableCell?.taskId === task.id && editingTableCell.key === key;
            const value = task[key] || '';
            return <td key={key}>{editing
              ? <input type="date" aria-label={`${dateLabel}${uiText('编辑：', ' editor: ')}${task.title}`} autoFocus disabled={tableCellBusy} value={value}
                  onChange={(event) => void saveTaskTableCell(task, key, event.target.value)} />
              : <button type="button" className="btn btn-ghost btn-sm" aria-label={`${uiText('编辑', 'Edit ')}${dateLabel}${uiText('：', ': ')}${task.title}`}
                  onClick={() => { setTableCellError(''); setEditingTableCell({ taskId: task.id, key }); }}>{value || '—'}</button>}</td>;
          }
          const editingLabels = editingTableCell?.taskId === task.id && editingTableCell.key === 'labels';
          const availableLabels = tableLabelsByTask[task.id];
          return <td key={key}>{editingLabels
            ? availableLabels
              ? <select multiple aria-label={`${uiText('标签编辑：', 'Labels: ')}${task.title}`} autoFocus disabled={tableCellBusy}
                  value={(task.labels || []).map((item) => String(item.id))}
                  onChange={(event) => {
                    const ids = Array.from(event.currentTarget.selectedOptions).map((option) => Number(option.value));
                    void saveTaskTableRequest(task, '/labels', { label_ids: ids });
                  }}>
                  {availableLabels.map((item: any) => <option key={item.id} value={String(item.id)}>{item.name}</option>)}
                </select>
              : <span className="dim">{uiText('加载标签…', 'Loading labels…')}</span>
            : <button type="button" className="btn btn-ghost btn-sm" aria-label={`${uiText('编辑标签：', 'Edit labels: ')}${task.title}`}
                onClick={() => void openTaskTableLabels(task)}>{task.labels?.length ? task.labels.map((item) => item.name).join('、') : '—'}</button>}</td>;
        })}</tr>;
      const nextAncestors = new Set(ancestors).add(task.id);
      const descendants = expanded ? renderTaskTableRows(children, group, depth + 1, nextAncestors) : [];
      const loadMore = expanded && childState && children.length < childState.total
        ? [<tr key={`${task.id}-more`}><td colSpan={visibleTaskTableColumns.length} style={{ paddingInlineStart: (depth + 1) * 18 }}>
            <button type="button" className="btn btn-ghost btn-sm" disabled={isLoading}
              onClick={() => void loadTableChildren(task)}>{isLoading ? uiText('加载子任务…', 'Loading subtasks…') : uiText('加载更多子任务', 'Load more subtasks')}</button>
          </td></tr>]
        : [];
      return [row, ...descendants, ...loadMore];
    });
  const renderTaskTable = (tasks: Task[], label = uiText('任务表格', 'Task table'), group?: BoardGroup) => (
    <div className="task-table-scroll" tabIndex={0} role="region" aria-label={label + uiText('滚动区域', ' scroll area')}>
      <table className="tbl compact task-data-table" aria-label={label}>
        <colgroup>{visibleTaskTableColumns.map(({ key }) =>
          <col key={key} style={{ width: `${filters.tableColumnWidths[key] || 180}px` }} />)}</colgroup>
        <thead><tr>{visibleTaskTableColumns.map(({ key, label: columnLabel }) =>
          <th scope="col" key={key} style={{ width: `${filters.tableColumnWidths[key] || 180}px` }}>{columnLabel}</th>)}</tr></thead>
        <tbody>{renderTaskTableRows(tasks, group)}</tbody>
      </table>
    </div>
  );
  return (
    <div className="page af-tasks" style={{ gap: 12 }}>
      <header className="toolbar" style={{ marginBottom: 4, justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div role="group" aria-label={uiText('任务视图', 'Task views')} className="tabs">
          <button type="button" className={`tab-btn${view === 'board' ? ' active' : ''}`}
            aria-pressed={view === 'board'} onClick={() => setView('board')}>{uiText('看板', 'Board')}</button>
          <button type="button" className={`tab-btn${view === 'list' ? ' active' : ''}`}
            aria-pressed={view === 'list'} onClick={() => setView('list')}>{uiText('列表', 'List')}</button>
          <button type="button" className={`tab-btn${view === 'table' ? ' active' : ''}`}
            aria-pressed={view === 'table'} onClick={() => setView('table')}>{uiText('表格', 'Table')}</button>
          <button type="button" className={`tab-btn${view === 'swimlane' ? ' active' : ''}`}
            aria-pressed={view === 'swimlane'} onClick={() => setView('swimlane')}>{uiText('泳道', 'Swimlanes')}</button>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <button
            className="btn btn-sm"
            onClick={refreshCurrentView}
            disabled={listLikeView ? listLoading : view === 'swimlane' ? swimlaneLoading : boardLoading}
          >
            <RefreshCw size={13} style={{ marginRight: 4 }} />{uiText('刷新', 'Refresh')}
          </button>
          <a href="/task-statuses" className="btn btn-sm" style={{ textDecoration: 'none' }}>{uiText('任务状态', 'Task status')}</a>
          <button
            className="btn btn-primary btn-sm"
            onClick={() => setShowCreate((v) => !v)}
            aria-expanded={showCreate}
          >
            <Plus size={13} style={{ marginRight: 4 }} />{uiText('新建任务', 'New task')}
          </button>
        </div>
      </header>

      <BoardFilters value={filters} onChange={setFilters} total={filteredTotal} directory={directory} projects={projects} view={view} workspaceId={workspaceId}
      />

      {view === 'table' && tableCellError && <div className="error" role="alert">{tableCellError}</div>}

      {view === 'swimlane' && <div className="toolbar task-swimlane-controls" aria-label={uiText('泳道分组设置', 'Swimlane settings')}>
        <strong>{uiText('泳道按', 'Group lanes by')}</strong>
        <select className="input" aria-label={uiText('泳道分组', 'Swimlane grouping')} value={swimlaneGroupBy}
          onChange={(event) => setSwimlaneGroupBy(event.target.value as SwimlaneGrouping)}>
          <option value="parent">{uiText('父任务', 'Parent task')}</option>
          <option value="project">{uiText('项目', 'Project')}</option>
          <option value="assignee">{uiText('负责人', 'Assignee')}</option>
        </select>
        <span className="dim">{uiText('按状态查看各组任务。', 'View each group by status.')}</span>
      </div>}

      {(view === 'table' || (view === 'list' ? hasListRows : selectableTasks.length > 0)) && <div className="toolbar task-batch-select-all">
        {view === 'table' && <details className="task-table-column-picker">
          <summary className="btn btn-ghost btn-sm" aria-label={uiText('表格列', 'Columns')}><Columns3 size={15} aria-hidden="true" />{uiText('表格列', 'Columns')}</summary>
          <div className="task-table-column-options" aria-label={uiText('表格列选项', 'Column options')}>
            {columnsForView.map(({ key, label }) => <div key={key} className="task-table-column-option">
              <label><input type="checkbox" aria-label={label} checked={filters.tableColumns.includes(key)} disabled={key === 'title'}
                onChange={(event) => setFilters((current) => ({ ...current,
                  tableColumns: event.target.checked
                    ? [...current.tableColumns, key]
                    : current.tableColumns.filter((column) => column !== key),
                }))} /> {label}</label>
              <input type="number" aria-label={`${label}${uiText('列宽', ' column width')}`} min={100} max={800} step={20}
                value={filters.tableColumnWidths[key] || 180}
                onChange={(event) => {
                  const width = Number(event.target.value);
                  if (Number.isInteger(width) && width >= 100 && width <= 800) {
                    setFilters((current) => ({ ...current, tableColumnWidths: { ...current.tableColumnWidths, [key]: width } }));
                  }
                }} />
              <button type="button" className="btn btn-ghost btn-sm" aria-label={`${label}${uiText('列上移', ': move column up')}`}
                disabled={filters.tableColumns.indexOf(key) <= 1}
                onClick={() => setFilters((current) => {
                  const columns = [...current.tableColumns]; const index = columns.indexOf(key);
                  if (index <= 1) return current;
                  [columns[index - 1], columns[index]] = [columns[index], columns[index - 1]];
                  return { ...current, tableColumns: columns };
                })}>↑</button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={`${label}${uiText('列下移', ': move column down')}`}
                disabled={filters.tableColumns.indexOf(key) < 1 || filters.tableColumns.indexOf(key) === filters.tableColumns.length - 1}
                onClick={() => setFilters((current) => {
                  const columns = [...current.tableColumns]; const index = columns.indexOf(key);
                  if (index < 1 || index >= columns.length - 1) return current;
                  [columns[index + 1], columns[index]] = [columns[index], columns[index + 1]];
                  return { ...current, tableColumns: columns };
                })}>↓</button>
            </div>)}
          </div>
        </details>}
        {selectableTasks.length > 0 && <>
        <label><input type="checkbox" aria-label={uiText('全选当前页任务', 'Select all tasks on this page')} checked={allVisibleSelected}
          onChange={(event) => setSelectedIds(event.target.checked ? selectableTasks.map((task) => task.id) : [])} /> {uiText('全选当前页', 'Select all on this page')}</label>
        {selectedIds.length > 0 && <button className="btn btn-ghost btn-sm" onClick={() => { setSelectedIds([]); setBatchPreview(null); }}>{uiText('清除选择（', 'Clear selection (')}{selectedIds.length}）</button>}
        </>}
      </div>}

      {selectedIds.length > 0 && <section className="panel task-batch-toolbar" aria-label={uiText('批量任务操作', 'Bulk task actions')}>
        <strong>{uiText('已选择', 'Selected')} {selectedIds.length} {uiText('条任务', 'tasks')}</strong>
        <select aria-label={uiText('批量操作', 'Bulk action')} value={batchMode} onChange={(event) => { const mode = event.target.value as typeof batchMode; setBatchMode(mode); setBatchValue(mode === 'status' ? 'todo' : mode === 'priority' ? 'high' : ''); setBatchPreview(null); setBatchDeleteConfirm(false); setBatchError(''); }}>
          <option value="status">{uiText('更改状态', 'Change status')}</option><option value="priority">{uiText('更改优先级', 'Change priority')}</option><option value="due_date">{uiText('更改截止日期', 'Change due date')}</option><option value="assignee">{uiText('批量指派', 'Assign in bulk')}</option><option value="delete">{uiText('删除任务', 'Delete tasks')}</option>
        </select>
        {batchMode === 'status' && <select aria-label={uiText('批量状态', 'Bulk status')} value={batchValue} onChange={(event) => setBatchValue(event.target.value)}>
          {statusKeys.map((status) => <option key={status} value={status}>{statusName(status)}</option>)}
        </select>}
        {batchMode === 'priority' && <select aria-label={uiText('批量优先级', 'Bulk priority')} value={batchValue || 'high'} onChange={(event) => setBatchValue(event.target.value)}>
          {TASK_PRIORITY_OPTIONS.map((level) => <option key={level} value={level}>{priorityLabels[level]}</option>)}
        </select>}
        {batchMode === 'due_date' && <input aria-label={uiText('批量截止日期', 'Bulk due date')} type="date" value={batchValue} onChange={(event) => setBatchValue(event.target.value)} />}
        {batchMode === 'assignee' && <>
          <select aria-label={uiText('批量负责人类型', 'Bulk assignee type')} value={assigneeKind} onChange={(event) => { setAssigneeKind(event.target.value as typeof assigneeKind); setAssigneeId(''); setBatchPreview(null); }}>
            <option value="member">{uiText('人', 'people')}</option><option value="agent">Agent</option><option value="team">{uiText('团队', 'Team')}</option>
          </select>
          <select aria-label={uiText('批量负责人', 'Bulk assignee')} value={assigneeId} onChange={(event) => { setAssigneeId(event.target.value); setBatchPreview(null); }}>
            <option value="">{uiText('选择负责人…', 'Choose assignee…')}</option>
            {(assigneeKind === 'member' ? directory.users : assigneeKind === 'agent' ? directory.agents : directory.teams).map((entry: any) => <option key={entry.id} value={String(entry.id)}>{entry.name || entry.title || `#${entry.id}`}</option>)}
          </select>
        </>}
        {batchMode === 'delete'
          ? <button type="button" className="btn btn-sm" disabled={batchBusy} onClick={() => setBatchDeleteConfirm(true)}>{uiText('删除所选任务', 'Delete selected tasks')}</button>
          : batchMode === 'assignee' && assigneeKind !== 'member'
          ? <button type="button" className="btn btn-primary btn-sm" disabled={batchBusy || !assigneeId} onClick={() => void prepareBatchAssignment()}>{batchBusy ? uiText('检查中…', 'Checking…') : uiText('预览并指派', 'Preview and assign')}</button>
          : <button type="button" className="btn btn-primary btn-sm" disabled={batchBusy} onClick={() => void applyBatch()}>{batchBusy ? uiText('处理中…', 'Processing…') : uiText('应用到所选任务', 'Apply to selected tasks')}</button>}
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSelectedIds([])}>{uiText('取消', 'Cancel')}</button>
        {batchError && <span role="alert" className="chip warn">{batchError}</span>}
        {batchDeleteConfirm && <div className="task-batch-confirm" role="alertdialog" aria-label={uiText('确认永久删除任务', 'Confirm permanent deletion')}>
          <span>{uiText('不可撤销：删除', 'Permanently delete')} {selectedIds.length} 条任务及评论、通知；正在运行的任务会停止，未删除的子任务将解除父级关联。</span>
          <button type="button" className="btn btn-danger btn-sm" disabled={batchBusy} onClick={() => void deleteSelectedTasks()}>{batchBusy ? uiText('删除中…', 'Deleting…') : uiText('确认永久删除', 'Delete permanently')}</button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={batchBusy} onClick={() => setBatchDeleteConfirm(false)}>{uiText('取消删除', 'Cancel deletion')}</button>
        </div>}
        {batchPreview && <div className="task-batch-confirm" role="status">
          <span>{uiText('派发预览：', 'Dispatch preview: ')}{batchPreview.readyIds.length} {uiText('条将排队，其他', ' will be queued. The other ')} {selectedIds.length - batchPreview.readyIds.length} {uiText('条只登记负责人。', ' will only be assigned.')}</span>
          <button type="button" className="btn btn-primary btn-sm" disabled={batchBusy || batchPreview.readyIds.length === 0} onClick={() => void confirmBatchStart()}>{uiText('开始可派发任务', 'Start eligible tasks')}</button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={batchBusy} onClick={() => void applyBatch(false)}>{uiText('只登记负责人', 'Assign only')}</button>
        </div>}
      </section>}

      {showCreate && (
        <NewTaskForm onCreate={async (payload) => {
          const result = await createTask(payload);
          if (result.ok) refreshCurrentView();
          return result;
        }}
                     onAssign={(id, k, who, start) => assign(id, k, who, start)}
                     onCancel={() => setShowCreate(false)} />
      )}

      {(listLikeView ? listError : view === 'swimlane' ? swimlaneError : boardError) && (
        <div role="alert" style={{ marginBottom: 10, color: 'var(--red)', fontSize: 12.5, display: 'flex', gap: 6, alignItems: 'center' }}>
          <AlertCircle size={14} /> {listLikeView ? listError : view === 'swimlane' ? swimlaneError : boardError}
        </div>
      )}

      {listLikeView && !listLoading && !hasListRows && !listError && (
        <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>
          {listTotal > 0 ? '当前页没有任务；检查过滤条件或返回上一页。' : '当前条件下没有任务；可清除过滤查看其他任务。'}
        </p>
      )}
      {view === 'board' && !boardLoading && filteredTotal === 0 && !boardError && (
        active.length > 0
          ? (
            <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>
              当前视图下没有任务；可逐条清除过滤或「清除全部过滤」看全量。
            </p>
          )
          : <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>还没有任务。点「新建任务」开始。</p>
      )}
      {(view === 'board' || view === 'swimlane' || view === 'list') && boardDragError && <div role="alert" className="page-note error" style={{ marginBottom: 8 }}>{boardDragError}</div>}
      {(view === 'board' || view === 'swimlane' || view === 'list') && boardDragNotice && <div role="status" className="page-note" style={{ marginBottom: 8 }}>{boardDragNotice}</div>}

      {view === 'swimlane' && !swimlaneLoading && swimlaneTotal === 0 && !swimlaneError && (
        <p className="task-swimlane-empty">{uiText('当前筛选下没有任务。', 'No tasks match your filters.')}</p>
      )}

      {listLikeView ? (
        <>
          {tableGroupBy === 'none' ? <>
            {view === 'table' ? renderTaskTable(listTasks) :
              <section aria-label={uiText('任务列表', 'Task list')} className="task-results-list">{listTasks.map((task) => renderListTask(task))}</section>}
            <footer className="toolbar task-list-pagination" aria-label={uiText('任务列表分页', 'Task list pagination')}>
            <span className="dim">{uiText('共', 'Total')} {listTotal} {uiText('条 · 每页', ' records · Per page')} {listPageSize} {uiText('条', 'records')}</span>
            <div className="grow" />
            <button type="button" className="btn btn-ghost btn-sm" disabled={listLoading || listPage === 0}
              onClick={() => setListPage((page) => Math.max(0, page - 1))}>{uiText('上一页', 'Previous')}</button>
            <span className="chip">{uiText('第', 'Page')} {listPage + 1} / {Math.max(1, Math.ceil(listTotal / listPageSize))} {uiText('页', 'pages')}</span>
            <button type="button" className="btn btn-ghost btn-sm"
              disabled={listLoading || (listPage + 1) * listPageSize >= listTotal}
              onClick={() => setListPage((page) => page + 1)}>{uiText('下一页', 'Next')}</button>
            </footer>
          </> : <>
            <section aria-label={uiText('分组任务列表', 'Grouped tasks')} className="task-results-list task-grouped-results">
            {listGroups.map((group) => {
              const label = groupLabel(group);
              const total = listGroupTotals[group.key] ?? group.count;
              const page = pageByListGroup[group.key] || 0;
              const collapsed = collapsedListGroupKeys.has(group.key);
              return <section key={group.key} aria-label={`${label}任务`} className="panel task-result-group">
                <header className="toolbar">
                  <button type="button" className="btn btn-ghost btn-sm" aria-label={`${collapsed ? '展开' : '折叠'}分组：${label}`}
                    aria-expanded={!collapsed}
                    onClick={() => setCollapsedListGroupKeys((current) => {
                      const next = new Set(current);
                      if (next.has(group.key)) next.delete(group.key);
                      else next.add(group.key);
                      return next;
                    })}>
                    <span aria-hidden="true">{collapsed ? '▸' : '▾'}</span> {label}
                  </button>
                  <span className="chip">{total} {uiText('条', 'records')}</span>
                </header>
                {!collapsed && (view === 'table' ? renderTaskTable(listGroupPages[group.key] || [], `${label}${uiText('任务表格', ' task table')}`, group) :
                  <div className="task-results-list" onDragOver={(event) => {
                    if (boardDrag && !boardDragBusy && listGroupMoveUpdates(group) && !isUnavailableParentLane(group)) event.preventDefault();
                  }} onDrop={(event) => { if (listGroupMoveUpdates(group)) void dropListTask(event, group); }}>
                    {(listGroupPages[group.key] || []).map((task) => renderListTask(task, group))}
                  </div>)}
                {!collapsed && total > listPageSize && <footer className="toolbar task-list-pagination" aria-label={`${label}任务分页`}>
                  <span className="chip">{uiText('第', 'Page')} {page + 1} / {Math.ceil(total / listPageSize)} {uiText('页', 'pages')}</span><div className="grow" />
                  <button type="button" className="btn btn-ghost btn-sm" disabled={listLoading || page === 0}
                    onClick={() => setPageByListGroup((current) => ({ ...current, [group.key]: Math.max(0, page - 1) }))}>{uiText('上一页', 'Previous')}</button>
                  <button type="button" className="btn btn-ghost btn-sm" disabled={listLoading || page >= Math.ceil(total / listPageSize) - 1}
                    onClick={() => setPageByListGroup((current) => ({ ...current, [group.key]: page + 1 }))}>{uiText('下一页', 'Next')}</button>
                </footer>}
              </section>;
            })}
            </section>
            {listGroupTotal > groupDirectoryPageSize && <footer className="toolbar task-list-pagination"
              aria-label={uiText('列表分组分页', 'Group pagination')}>
              <span className="dim">{uiText('共', 'Total')} {listGroupTotal} {uiText('个分组', 'groups')}</span><div className="grow" />
              <button type="button" className="btn btn-ghost btn-sm" disabled={listLoading || listGroupsPage === 0}
                onClick={() => setListGroupsPage((page) => Math.max(0, page - 1))}>{uiText('上一组', 'Previous group')}</button>
              <span className="chip">{uiText('第', 'Page')} {listGroupsPage + 1} / {Math.ceil(listGroupTotal / groupDirectoryPageSize)} {uiText('组', 'groups')}</span>
              <button type="button" className="btn btn-ghost btn-sm"
                disabled={listLoading || (listGroupsPage + 1) * groupDirectoryPageSize >= listGroupTotal}
                onClick={() => setListGroupsPage((page) => page + 1)}>{uiText('下一组', 'Next group')}</button>
            </footer>}
          </>}
        </>
      ) : view === 'swimlane' ? <>
        {swimlaneGroups.length > 0 && <div className="task-swimlane-stack" aria-label={uiText('任务泳道', 'Task swimlanes')}>
          {orderedSwimlaneGroups.map((group) => {
            const label = groupLabel(group);
            const total = swimlaneTotals[group.key] ?? group.count;
            const preferenceKey = swimlanePreferenceKey(group);
            const collapsed = swimlanePreferences.collapsedByGrouping[swimlaneGroupBy].includes(preferenceKey);
            const pinned = isPinnedSwimlane(group);
            return <section key={group.key}
              className={`panel task-swimlane-lane${collapsed ? ' is-collapsed' : ''}${swimlaneDropTargetKey === preferenceKey ? ' is-reorder-target' : ''}`}
              role="region" aria-label={`${label}泳道`}
              onDragOver={(event) => {
                if (swimlaneDragKey && !pinned) {
                  event.preventDefault();
                  setSwimlaneDropTargetKey(preferenceKey);
                }
              }}
              onPointerEnter={() => {
                if (swimlaneDragKey && !pinned) setSwimlaneDropTargetKey(preferenceKey);
              }}
              onPointerUp={(event) => finishSwimlaneReorder(event, group)}
              onPointerCancel={() => { setSwimlaneDragKey(null); setSwimlaneDropTargetKey(null); }}
              onDrop={(event) => finishSwimlaneReorder(event, group)}>
              <header className="task-swimlane-heading">
                <button type="button" className="task-swimlane-collapse" aria-expanded={!collapsed}
                  aria-label={`${collapsed ? '展开' : '折叠'}泳道 ${label}`}
                  onClick={() => toggleSwimlaneCollapse(group)}>
                  <ChevronRight size={15} className={collapsed ? '' : 'is-expanded'} />
                </button>
                <div className="task-swimlane-title"><strong>{label}</strong><span className="chip">{total} {uiText('条任务', 'tasks')}</span></div>
                <span className="dim task-swimlane-hint">{uiText('按状态分别分页', 'Paginate by status')}</span>
                {!pinned && <button type="button" className="task-swimlane-reorder" draggable
                  aria-label={`拖动泳道 ${label}`} title={uiText('拖动以调整泳道顺序', 'Drag to reorder swimlanes')}
                  onPointerDown={(event) => beginSwimlanePointerReorder(event, group)}
                  onDragStart={(event) => beginSwimlaneReorder(event, group)}
                  onDragEnd={() => { setSwimlaneDragKey(null); setSwimlaneDropTargetKey(null); }}>
                  <GripVertical size={15} aria-hidden="true" />
                </button>}
              </header>
              {!collapsed && <div className="task-swimlane-scroll">
                <div className="task-swimlane-grid">
                  {statusKeys.map((status) => {
                    const cellKey = swimlaneCellKey(group.key, status);
                    const statusTasks = swimlanePages[cellKey] || [];
                    const cellTotal = swimlaneTotals[cellKey] ?? 0;
                    const page = pageBySwimlane[cellKey] || 0;
                    const dropKey = `${group.key}:${status}`;
                    return <section key={status} className={`task-swimlane-column status-${status}${boardDropTargetKey === dropKey ? ' is-drop-target' : ''}`}
                      aria-label={`${statusName(status)}任务`}
                      onDragOver={(event) => {
                          if (boardDrag && !boardDragBusy) {
                          event.preventDefault();
                          if (boardDropTargetKey !== dropKey) setBoardDropTargetKey(dropKey);
                        }
                      }} onDrop={(event) => { void dropSwimlaneTask(event, group, status); }}>
                      <h3 style={statusStyle(status)}>{statusName(status)} <span>{cellTotal}</span></h3>
                      <div className="task-swimlane-cards">
                        {statusTasks.map((task) => <TaskCard key={task.id} task={task}
                          selected={selectedIds.includes(task.id)}
                          onSelect={(checked) => setSelectedIds((ids) => checked
                            ? [...new Set([...ids, task.id])] : ids.filter((id) => id !== task.id))}
                          onOpen={(selected) => onOpenTask(selected.id)} onChange={refreshCurrentView}
                          draggable={!boardDragBusy}
                          onDragStart={(event) => beginSwimlaneDrag(event, task, group)}
                          onDragEnd={() => { setBoardDrag(null); setBoardDropTargetKey(null); }}
                          onDragOver={(event) => { if (boardDrag) event.preventDefault(); }}
                          onDrop={(event) => { void dropSwimlaneTask(event, group, status, task); }} />)}
                        {statusTasks.length === 0 && <p className="task-swimlane-column-empty">{uiText('暂无', 'None')}</p>}
                      </div>
                      {cellTotal > swimlanePageSize && <footer className="task-swimlane-pagination" aria-label={`${label} ${statusName(status)}分页`}>
                        <button type="button" className="btn btn-ghost btn-sm" disabled={swimlaneLoading || page === 0}
                          aria-label={`上一页 ${label} ${statusName(status)}`} onClick={() => setPageBySwimlane((current) => ({
                            ...current, [cellKey]: Math.max(0, page - 1),
                          }))}>{uiText('上一页', 'Previous')}</button>
                        <span className="chip">{uiText('第', 'Page')} {page + 1} / {Math.ceil(cellTotal / swimlanePageSize)} {uiText('页 · 显示', ' pages · Showing')} {statusTasks.length} {uiText('条', 'records')}</span>
                        <button type="button" className="btn btn-ghost btn-sm" disabled={swimlaneLoading || page >= Math.ceil(cellTotal / swimlanePageSize) - 1}
                          aria-label={`下一页 ${label} ${statusName(status)}`} onClick={() => setPageBySwimlane((current) => ({
                            ...current, [cellKey]: page + 1,
                          }))}>{uiText('下一页', 'Next')}</button>
                      </footer>}
                    </section>;
                  })}
                </div>
              </div>}
            </section>;
          })}
        </div>}
        {swimlaneGroupTotal > swimlaneGroupsPageSize && <footer className="toolbar task-swimlane-group-pagination" aria-label={uiText('泳道分组分页', 'Swimlane pagination')}>
          <span className="dim">{uiText('共', 'Total')} {swimlaneGroupTotal} {uiText('条泳道', 'lanes')}</span><div className="grow" />
          <button type="button" className="btn btn-ghost btn-sm" disabled={swimlaneLoading || swimlaneGroupsPage === 0}
            onClick={() => setSwimlaneGroupsPage((page) => Math.max(0, page - 1))}>{uiText('上一组', 'Previous group')}</button>
          <span className="chip">{uiText('第', 'Page')} {swimlaneGroupsPage + 1} / {Math.ceil(swimlaneGroupTotal / swimlaneGroupsPageSize)} {uiText('组', 'groups')}</span>
          <button type="button" className="btn btn-ghost btn-sm" disabled={swimlaneLoading || (swimlaneGroupsPage + 1) * swimlaneGroupsPageSize >= swimlaneGroupTotal}
            onClick={() => setSwimlaneGroupsPage((page) => page + 1)}>{uiText('下一组', 'Next group')}</button>
        </footer>}
      </> : <>
        {boardLoading && !boardTaskTotal && <div className="af-loading" role="status">{uiText('正在读取任务…', 'Loading tasks…')}</div>}
        <div className="af-stages" aria-busy={boardLoading}>
          <div className="af-progress">
            <strong>{boardGroupBy === 'status' ? uiText('完成进度', 'Completion progress') : uiText('任务分组', 'Task groups')}</strong>
            {boardGroupBy === 'status' && boardTaskTotal > 0 && <b>{Math.round(100 * (boardTotals.done || 0) / boardTaskTotal)}%</b>}
          </div>
          <nav aria-label={uiText('跳转到任务分组', 'Jump to task group')}>{boardGroups.map((group, index) =>
            <button type="button" key={group.key} data-stage={group.status} disabled={stacked && !boardTotals[group.key]} onClick={() => {
              setFoldedStages(old => old.filter(key => key !== group.key));
              requestAnimationFrame(() => document.getElementById('af-stage-'+index)?.scrollIntoView({ block: 'start', inline: 'start' }));
            }}><i/>{groupLabel(group)} <b>{boardTotals[group.key] || 0}</b></button>)}</nav>
          <button className="btn btn-sm" type="button" onClick={() => setStacked(v => !v)}>
            <Columns3 size={14}/>{stacked ? uiText('横向看板', 'Horizontal board') : uiText('分区浏览', 'Stacked board')}
          </button>
        </div>
        <div data-dragging={!!boardDrag} className={'task-board-grid' + (stacked ? ' af-stacked' : '')}>
        {boardGroups.map((group, index) => {
          const label = groupLabel(group);
          const page = pageByColumn[group.key] || 0;
          const total = boardTotals[group.key] || 0;
          const folded = stacked && !boardDrag && foldedStages.includes(group.key);
          return <section id={'af-stage-'+index} key={group.key} aria-label={`${label}任务`}
            className={`task-board-column ${group.kind === 'status' ? `status-${group.status}` : `task-group-${group.kind}`}${boardDropTargetKey === group.key ? ' is-drop-target' : ''}`} style={{ minWidth: 0 }}
            onDragOver={(event) => {
              if ((boardDragRef.current || boardDrag) && listGroupMoveUpdates(group) && !boardDragBusy && !isUnavailableParentLane(group)) {
                event.preventDefault();
                if (boardDropTargetKey !== group.key) setBoardDropTargetKey(group.key);
              }
            }} onDrop={(event) => { void dropBoardTask(event, group); }}>
            <h3 data-stage={group.status}>
              <button type="button" disabled={!stacked || !total} aria-expanded={!folded}
                onClick={() => setFoldedStages(old => folded ? old.filter(k => k !== group.key) : [...old, group.key])}>
                {stacked && total > 0 && <ChevronRight size={15} style={{transform: folded ? undefined : 'rotate(90deg)'}}/>}
                <i style={group.kind === 'label' && group.color ? {background:group.color} : undefined}/>
                {label} <b>{total}</b>
              </button>
            </h3>
            <div className="task-column-list" hidden={folded}>
              {(boardPages[group.key] || []).map((task) => <TaskCard key={task.id} task={task} compact={stacked}
                ownerName={(task.assignee_kind === 'agent' ? directory.agents : task.assignee_kind === 'team' ? directory.teams : directory.users)
                  .find(person => String(person.id) === String(task.assignee_id))?.name} selected={selectedIds.includes(task.id)} onSelect={(checked) => setSelectedIds((ids) => checked ? [...new Set([...ids, task.id])] : ids.filter((id) => id !== task.id))} onOpen={(selected) => onOpenTask(selected.id)} onChange={refreshCurrentView}
                draggable={Boolean(listGroupMoveUpdates(group)) && !boardDragBusy &&
                  (group.kind === 'status' || typeof task.revision === 'number') && !isUnavailableParentLane(group)}
                onDragStart={(event) => beginBoardDrag(event, task, group)} onDragEnd={() => { setBoardDrag(null); setBoardDropTargetKey(null); }}
                onDragOver={(event) => { if (boardDragRef.current || boardDrag) event.preventDefault(); }}
                onDrop={(event) => { void dropBoardTask(event, group, task); }} />)}
            </div>
            {!folded && total > boardPageSize && <div className="toolbar" style={{ justifyContent: 'space-between', marginTop: 6 }}>
              <button type="button" className="btn btn-ghost btn-sm" disabled={!page} onClick={() => setPageByColumn((current) => ({ ...current, [group.key]: Math.max(0, (current[group.key] || 0) - 1) }))}>{uiText('上一页', 'Previous')}</button>
              <span className="chip">{uiText('第', 'Page')} {page + 1} / {Math.ceil(total / boardPageSize)} {uiText('页', 'pages')}</span>
              <button type="button" className="btn btn-ghost btn-sm" disabled={page >= Math.ceil(total / boardPageSize) - 1} onClick={() => setPageByColumn((current) => ({ ...current, [group.key]: (current[group.key] || 0) + 1 }))}>{uiText('下一页', 'Next')}</button>
            </div>}
          </section>
        })}
        </div>
        {boardGroupBy !== 'status' && boardGroupTotal > groupDirectoryPageSize &&
          <footer className="toolbar task-list-pagination" aria-label={uiText('看板分组分页', 'Board group pagination')}>
            <span className="dim">{uiText('共', 'Total')} {boardGroupTotal} {uiText('个分组', 'groups')}</span><div className="grow" />
            <button type="button" className="btn btn-ghost btn-sm" disabled={boardLoading || boardGroupsPage === 0}
              onClick={() => setBoardGroupsPage((page) => Math.max(0, page - 1))}>{uiText('上一组', 'Previous group')}</button>
            <span className="chip">{uiText('第', 'Page')} {boardGroupsPage + 1} / {Math.ceil(boardGroupTotal / groupDirectoryPageSize)} {uiText('组', 'groups')}</span>
            <button type="button" className="btn btn-ghost btn-sm"
              disabled={boardLoading || (boardGroupsPage + 1) * groupDirectoryPageSize >= boardGroupTotal}
              onClick={() => setBoardGroupsPage((page) => page + 1)}>{uiText('下一组', 'Next group')}</button>
          </footer>}
      </>}
    </div>
  );
}
