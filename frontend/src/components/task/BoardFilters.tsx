import { TASK_STATUSES, taskStatusLabel } from '../../stores/taskStatusCatalog';
import { useTranslation } from '../../language';
/**
 * 看板视图过滤（原型 board.html「视图 = 筛选快照」卡 + 变体 board__af-109 / af-116）
 *
 * 两条要落的口径：
 * 1. **需我处理** = 与我有关（创建者 / 派给我）且**已受理**（triage=triaged）；
 *    原型写作「creator/复核人=我 · triage=accepted」——复核人字段后端未接入，故按现有两列推导。
 * 2. **负责人含 Agent** = `assignee_kind=agent`（负责人轨过滤，与状态轴无关）。
 *
 * 过滤都真打端点（`GET /api/tasks?mine=…&triage_state=…&assignee_kind=…`），
 * 不做纯前端假筛；且**状态可见可清**：生效中的过滤逐条列在下面，带 ✕ 与「清除全部」。
 */
import { useEffect, useState } from 'react';
import type { TaskPriorityLevel } from '../../stores/collab';
import { useAuth } from '../../stores/auth';
import { taskDateFilterToApi, taskDatePreset, type TaskDateFilter } from '../../utils/taskDateRange';

type ViewBarPrefs = { hidden: string[]; order: string[] };
const EMPTY_VIEW_BAR_PREFS: ViewBarPrefs = { hidden: [], order: [] };

function safeViewBarPrefs(value: unknown): ViewBarPrefs {
  const record = value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
  const ids = (raw: unknown) => Array.isArray(raw)
    ? [...new Set(raw.filter((item): item is string => typeof item === 'string'))] : [];
  return { hidden: ids(record.hidden).filter((id) => id !== 'builtin:all'), order: ids(record.order) };
}

type PropertyFilterMember = string | { op: 'contains' | 'gt' | 'gte' | 'lt' | 'lte' | 'before' | 'after'; value: string };
type FilterableProperty = {
  id: number; name: string; type: string; config?: { options?: { id: string; name: string; color?: string }[] };
  scope_type?: string; scope_id?: string; archived?: boolean;
};
const NO_PROPERTY_VALUE = '__none__';

export interface BoardFiltersState {
  /** 需我处理：与我有关 且 已受理 */
  urgent: boolean;
  /** 负责人含 Agent */
  agentAssignee: boolean;
  search: string;
  status: string;
  statuses: string[];
  triage: '' | 'needs_triage' | 'triaged';
  /** Legacy priority buckets remain for saved views made before five-level support. */
  priority: '' | 'high' | 'normal' | 'low';
  priorityLevel: '' | TaskPriorityLevel;
  priorities: TaskPriorityLevel[];
  scheduled: boolean;
  due: '' | 'overdue' | 'upcoming' | 'none';
  assigneeKind: '' | 'member' | 'agent' | 'team' | 'squad';
  assigneeId: string;
  assignees: string[];
  creatorId: string;
  creators: string[];
  projectId: string;
  projects: string[];
  labelId: string;
  labels: number[];
  includeNoAssignee: boolean;
  includeNoProject: boolean;
  dateFilter: TaskDateFilter | null;
  runningOnly: boolean;
  propertyFilters: Record<string, PropertyFilterMember[]>;
  boardGroupBy: string;
  tableGroupBy: string;
  tableColumns: string[];
  tableColumnWidths: Record<string, number>;
  includeArchived: boolean;
  sort: 'title' | 'status' | 'priority' | 'priority_level' | 'start_date' | 'due_date' | 'created_at' | 'updated_at' | 'position' | `property:${number}`;
  direction: 'asc' | 'desc';
}
export const EMPTY_FILTERS: BoardFiltersState = {
  urgent: false, agentAssignee: false, search: '', status: '', statuses: [], triage: '', priority: '', priorityLevel: '', priorities: [], scheduled: false, due: '',
  assigneeKind: '', assigneeId: '', assignees: [], creatorId: '', creators: [], projectId: '', projects: [], labelId: '', labels: [],
  includeNoAssignee: false, includeNoProject: false, dateFilter: null, runningOnly: false, propertyFilters: {},
  boardGroupBy: 'status', tableGroupBy: 'none',
  tableColumns: ['title', 'identifier', 'status', 'triage', 'priority', 'assignee', 'project', 'start_date', 'due_date', 'labels'],
  tableColumnWidths: { title: 360, identifier: 140, status: 140, triage: 120, priority: 120, assignee: 180, project: 150, start_date: 140, due_date: 140, labels: 200 },
  includeArchived: false, sort: 'updated_at', direction: 'desc',
};

export interface ActiveFilter {
  key: keyof BoardFiltersState;
  label: string;
  hint: string;
}

export const FILTER_DEFS: (ActiveFilter & { title: string })[] = [
  {
    key: 'urgent',
    label: '需我处理',
    hint: '我创建或负责，且已受理',
    title: '显示与你有关且已受理的任务',
  },
  {
    key: 'agentAssignee',
    label: '负责人含 Agent',
    hint: '负责人是 Agent',
    title: '只显示由 Agent 负责的任务',
  },
];

/** 当前生效的过滤（顺序稳定，供「已生效」行与请求参数共用）。 */
export function activeFilters(state: BoardFiltersState): ActiveFilter[] {
  return FILTER_DEFS.filter((f) => state[f.key]);
}

/** 翻转一项（显式分支，避免 `{...state, [key]: v}` 在联合键上丢类型）。 */
export function toggleFilter(state: BoardFiltersState, key: keyof BoardFiltersState): BoardFiltersState {
  return { ...state, [key]: !state[key] } as BoardFiltersState;
}

/** 清掉一项。 */
export function clearFilter(state: BoardFiltersState, key: keyof BoardFiltersState): BoardFiltersState {
  return { ...state, [key]: typeof state[key] === 'boolean' ? false : '' } as BoardFiltersState;
}

type FacetChoice = { value: string; label: string; ariaLabel?: string };
function MultiValueFilter({ title, choices, selected, onToggle, emptyChoice }: {
  title: string; choices: FacetChoice[]; selected: string[];
  onToggle: (value: string) => void; emptyChoice?: { value: string; label: string; checked: boolean; onChange: () => void };
}) {
  const count = selected.length + Number(Boolean(emptyChoice?.checked));
  return (
    <details className="task-multi-filter" style={{ position: 'relative', display: 'inline-block' }}>
      <summary className="btn btn-ghost btn-sm" style={{ cursor: 'pointer' }} aria-label={`按${title}筛选`}>
        {title}{count ? ` · ${count}` : ''}
      </summary>
      <div role="group" aria-label={`筛选${title}选项`} className="task-multi-filter-options"
        style={{ position: 'absolute', zIndex: 30, top: '100%', left: 0, minWidth: 190, maxHeight: 280,
          overflowY: 'auto', padding: 10, display: 'grid', gap: 6, border: '1px solid var(--border)',
          borderRadius: 8, background: 'var(--bg-card, #fff)', boxShadow: '0 8px 24px rgba(0,0,0,.18)' }}>
        {choices.map((choice) => (
          <label key={choice.value} style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
            <input type="checkbox" aria-label={`筛选${title} ${choice.ariaLabel || choice.label}`} checked={selected.includes(choice.value)}
              onChange={() => onToggle(choice.value)} /> {choice.label}
          </label>
        ))}
        {emptyChoice && <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
          <input type="checkbox" aria-label={`筛选${emptyChoice.label}`} checked={emptyChoice.checked}
            onChange={emptyChoice.onChange} /> {emptyChoice.label}
        </label>}
      </div>
    </details>
  );
}

function toggleChoice(values: string[], value: string): string[] {
  return values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
}

export default function BoardFilters({
  value, onChange, total, directory, projects, view, workspaceId = null,
}: {
  value: BoardFiltersState;
  onChange: (next: BoardFiltersState) => void;
  total: number;
  directory?: { users: any[]; agents: any[]; teams: any[] };
  projects?: any[];
  view: 'board' | 'list' | 'table' | 'swimlane';
  workspaceId?: number | null;
}) {
  const uiText = useTranslation();
  const active = activeFilters(value);
  const currentUserId = useAuth((state) => state.currentUser?.id ?? null);
  const [savedViews, setSavedViews] = useState<{ id: number; name: string; filters: Record<string, unknown> }[]>([]);
  const [viewBarPrefs, setViewBarPrefs] = useState<ViewBarPrefs>(EMPTY_VIEW_BAR_PREFS);
  const [viewBarReady, setViewBarReady] = useState(false);
  const [viewBarBusy, setViewBarBusy] = useState(false);
  const [viewBarError, setViewBarError] = useState('');
  const [labels, setLabels] = useState<{ id: number; name: string; color: string }[]>([]);
  const [properties, setProperties] = useState<FilterableProperty[]>([]);
  const [selectedPropertyId, setSelectedPropertyId] = useState('');
  const [propertyOperator, setPropertyOperator] = useState('is');
  const [propertyValue, setPropertyValue] = useState('');
  const [propertyValues, setPropertyValues] = useState<string[]>([]);
  const [includeNoPropertyValue, setIncludeNoPropertyValue] = useState(false);
  const [selectedViewId, setSelectedViewId] = useState('');
  const [viewName, setViewName] = useState('');
  const [viewError, setViewError] = useState('');
  const [savingView, setSavingView] = useState(false);
  const [facets, setFacets] = useState<Record<string, any>>({});
  const [showAdvanced, setShowAdvanced] = useState(false);

  useEffect(() => {
    let current = true;
    setSavedViews([]);
    setSelectedViewId('');
    fetch('/api/tasks/views').then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '读取保存视图失败');
      return data.views || [];
    }).then((views) => {
      if (current) setSavedViews(views);
    }).catch((error) => {
      if (current) setViewError(error?.message || '读取保存视图失败');
    });
    return () => { current = false; };
  }, [workspaceId, currentUserId]);

  useEffect(() => {
    let current = true;
    setViewBarReady(false);
    setViewBarPrefs(EMPTY_VIEW_BAR_PREFS);
    if (!currentUserId || workspaceId == null) return () => { current = false; };
    fetch('/api/tasks/view-preference?scope_type=workspace').then(async (response) => {
      if (!response.ok) throw new Error('读取视图栏偏好失败');
      return response.json();
    }).then((data) => {
      if (current) { setViewBarPrefs(safeViewBarPrefs(data.prefs)); setViewBarReady(true); }
    }).catch((error) => { if (current) setViewBarError(error.message); });
    return () => { current = false; };
  }, [workspaceId, currentUserId]);

  const viewBarItems = [
    { id: 'builtin:all', name: '全部任务' },
    ...savedViews.map((saved) => ({ id: `view:${saved.id}`, name: saved.name })),
  ];
  const viewBarOrder = new Map(viewBarPrefs.order.map((id, index) => [id, index]));
  const orderedViewBarItems = [...viewBarItems].sort((a, b) => {
    const left = viewBarOrder.get(a.id);
    const right = viewBarOrder.get(b.id);
    if (left == null && right == null) return 0;
    if (left == null) return 1;
    if (right == null) return -1;
    return left - right;
  });

  const saveViewBarPrefs = async (next: ViewBarPrefs) => {
    if (!viewBarReady || viewBarBusy) return;
    const known = new Set(viewBarItems.map((item) => item.id));
    next = { hidden: next.hidden.filter((id) => known.has(id)),
      order: next.order.filter((id) => known.has(id)) };
    const before = viewBarPrefs;
    setViewBarPrefs(next);
    setViewBarError('');
    setViewBarBusy(true);
    try {
      const response = await fetch('/api/tasks/view-preference', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scope_type: 'workspace', prefs: next }),
      });
      if (!response.ok) throw new Error('保存视图栏偏好失败');
    } catch (error: any) {
      setViewBarPrefs(before);
      setViewBarError(error?.message || '保存视图栏偏好失败');
    } finally {
      setViewBarBusy(false);
    }
  };

  const moveViewBarItem = (id: string, delta: number) => {
    const ids = orderedViewBarItems.map((item) => item.id);
    const from = ids.indexOf(id);
    const to = from + delta;
    if (from < 0 || to < 0 || to >= ids.length) return;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    void saveViewBarPrefs({ ...viewBarPrefs, order: ids });
  };

  useEffect(() => {
    let current = true;
    fetch('/api/tasks/properties').then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '读取自定义属性失败');
      return data.properties || [];
    }).then((rows) => { if (current) setProperties(rows); })
      .catch(() => { if (current) setProperties([]); });
    return () => { current = false; };
  }, []);

  useEffect(() => {
    if (!showAdvanced) return;
    let current = true;
    const params = new URLSearchParams();
    if (value.urgent) params.set('mine', 'true');
    if (value.status) params.set('status', value.status);
    value.statuses.forEach((item) => params.append('statuses', item));
    if (value.triage || value.urgent) params.set('triage_state', value.triage || 'triaged');
    const assigneeKind = value.agentAssignee ? 'agent' : value.assigneeKind;
    if (assigneeKind) params.set('assignee_kind', assigneeKind);
    if (value.assigneeId) params.set('assignee_id', value.assigneeId);
    value.assignees.forEach((item) => params.append('assignees', item));
    if (value.creatorId) params.set('creator_id', value.creatorId);
    value.creators.forEach((item) => params.append('creators', item));
    if (value.search.trim()) params.set('q', value.search.trim());
    if (value.priorityLevel) params.set('priority_level', value.priorityLevel);
    else if (value.priority) params.set('priority', value.priority);
    value.priorities.forEach((item) => params.append('priorities', item));
    if (value.scheduled) params.set('scheduled', 'true');
    if (value.due) params.set('due', value.due);
    if (value.projectId) params.set('project_id', value.projectId);
    value.projects.forEach((item) => params.append('projects', item));
    if (value.labelId) params.set('label_id', value.labelId);
    value.labels.forEach((item) => params.append('labels', String(item)));
    if (value.includeNoAssignee) params.set('include_no_assignee', 'true');
    if (value.includeNoProject) params.set('include_no_project', 'true');
    const dateQuery = taskDateFilterToApi(value.dateFilter);
    if (dateQuery) {
      params.set('date_field', dateQuery.dateField);
      params.set('date_start', dateQuery.dateStart);
      params.set('date_end', dateQuery.dateEnd);
    }
    if (value.runningOnly) params.set('running_only', 'true');
    if (Object.keys(value.propertyFilters).length) params.set('properties', JSON.stringify(value.propertyFilters));
    if (value.includeArchived) params.set('include_archived', 'true');
    const timer = window.setTimeout(() => {
      const loadFacets = async (scopeRetry = 0) => {
        const response = await fetch(`/api/tasks/facets?${params.toString()}`);
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          if (response.status === 404 && data.detail === '元数据范围已变化，请刷新' && scopeRetry < 2) {
            await new Promise((resolve) => window.setTimeout(resolve, 50 * (scopeRetry + 1)));
            return loadFacets(scopeRetry + 1);
          }
          throw new Error(data.detail || '读取筛选计数失败');
        }
        return data;
      };
      void loadFacets().then((data) => { if (current) setFacets(data.facets || {}); })
        .catch(() => { if (current) setFacets({}); });
    }, 180);
    return () => { current = false; window.clearTimeout(timer); };
  }, [value, showAdvanced, workspaceId]);

  const facetCount = (kind: string, key: string) => {
    const row = (facets[kind] || []).find((item: any) => String(item.value) === String(key));
    return typeof row?.count === 'number' ? row.count : null;
  };
  const propertyFacetCount = (propertyId: number, selected: unknown) => {
    const facet = (facets.property || []).find((item: any) => item.property_id === propertyId);
    const row = facet?.values?.find((item: any) => JSON.stringify(item.value) === JSON.stringify(selected));
    return typeof row?.count === 'number' ? row.count : null;
  };
  const assigneeCount = (kind: string, id?: string) => {
    const rows = (facets.assignee || []).filter((item: any) => item.kind === kind
      && (id === undefined || String(item.id) === String(id)));
    return rows.reduce((sum: number, row: any) => sum + Number(row.count || 0), 0);
  };

  const selectedProperty = properties.find((property) => String(property.id) === selectedPropertyId && !property.archived);
  const activePropertyFilters = Object.entries(value.propertyFilters).filter(([, values]) => values.length > 0);
  const activeFilterCount = active.length + activePropertyFilters.length
    + value.statuses.length + value.priorities.length + value.assignees.length + value.creators.length
    + value.projects.length + value.labels.length + Number(value.includeNoAssignee) + Number(value.includeNoProject)
    + Number(Boolean(taskDateFilterToApi(value.dateFilter))) + Number(value.runningOnly);
  const setDatePreset = (days: number) => onChange({
    ...value, dateFilter: { field: value.dateFilter?.field || 'created_at', ...taskDatePreset(days) },
  });
  const groupBy = view === 'board' ? value.boardGroupBy : value.tableGroupBy;
  const propertyOptions = !selectedProperty ? []
    : ['select', 'multi_select'].includes(selectedProperty.type) ? (selectedProperty.config?.options || []).map((option) => {
      const count = propertyFacetCount(selectedProperty.id, option.id);
      return { value: option.id, label: `${option.name}${count !== null ? ` (${count})` : ''}` };
    })
      : selectedProperty.type === 'checkbox' ? [{ value: 'true', label: `是${propertyFacetCount(selectedProperty.id, true) !== null ? ` (${propertyFacetCount(selectedProperty.id, true)})` : ''}` }, { value: 'false', label: `否${propertyFacetCount(selectedProperty.id, false) !== null ? ` (${propertyFacetCount(selectedProperty.id, false)})` : ''}` }]
        : selectedProperty.type === 'actor' || selectedProperty.type === 'multi_actor' ? [
          ...(directory?.users || []).map((entry: any) => {
            const actorValue = `member:${entry.id}`;
            const count = propertyFacetCount(selectedProperty.id, actorValue);
            return { value: actorValue, label: `成员 · ${entry.name || entry.display_name || entry.id}${count !== null ? ` (${count})` : ''}` };
          }),
          ...(directory?.agents || []).map((entry: any) => {
            const actorValue = `agent:${entry.id}`;
            const count = propertyFacetCount(selectedProperty.id, actorValue);
            return { value: actorValue, label: `Agent · ${entry.name || entry.id}${count !== null ? ` (${count})` : ''}` };
          }),
          ...(directory?.teams || []).map((entry: any) => {
            const actorValue = `team:${entry.id}`;
            const count = propertyFacetCount(selectedProperty.id, actorValue);
            return { value: actorValue, label: `团队 · ${entry.name || entry.id}${count !== null ? ` (${count})` : ''}` };
          }),
        ] : [];
  const propertyOperators = selectedProperty?.type === 'text' || selectedProperty?.type === 'url'
    ? [{ value: 'is', label: '等于' }, { value: 'contains', label: '包含' }]
    : selectedProperty?.type === 'number'
      ? [{ value: 'is', label: '等于' }, { value: 'gt', label: '大于' }, { value: 'gte', label: '大于等于' }, { value: 'lt', label: '小于' }, { value: 'lte', label: '小于等于' }]
      : selectedProperty?.type === 'date'
        ? [{ value: 'is', label: '等于' }, { value: 'before', label: '早于' }, { value: 'after', label: '晚于' }]
        : [];
  const setPropertyFilter = (propertyId: number, values: PropertyFilterMember[]) => {
    const next = { ...value.propertyFilters };
    if (values.length) next[String(propertyId)] = values;
    else delete next[String(propertyId)];
    onChange({ ...value, propertyFilters: next });
    if (!values.length && String(propertyId) === selectedPropertyId) {
      setPropertyOperator('is');
      setPropertyValue('');
      setPropertyValues([]);
      setIncludeNoPropertyValue(false);
    }
  };

  const applyPropertyFilter = () => {
    if (!selectedProperty) return;
    const propertyType = selectedProperty.type;
    const values: PropertyFilterMember[] = [];
    if (['select', 'multi_select', 'checkbox', 'actor', 'multi_actor'].includes(propertyType)) {
      values.push(...propertyValues);
    } else if (propertyValue.trim()) {
      const raw = propertyValue.trim();
      if (raw !== NO_PROPERTY_VALUE) {
        values.push(propertyOperator === 'is' ? raw : { op: propertyOperator as Exclude<PropertyFilterMember, string>['op'], value: raw });
      }
    }
    if (includeNoPropertyValue) values.push(NO_PROPERTY_VALUE);
    setPropertyFilter(selectedProperty.id, values);
  };

  const selectProperty = (propertyId: string) => {
    setSelectedPropertyId(propertyId);
    setPropertyOperator('is');
    setPropertyValue('');
    setPropertyValues([]);
    setIncludeNoPropertyValue(false);
    const existing = value.propertyFilters[propertyId] || [];
    const selectedValue = existing.find((item) => item !== NO_PROPERTY_VALUE);
    if (typeof selectedValue === 'string') setPropertyValue(selectedValue);
    if (selectedValue && typeof selectedValue !== 'string') {
      setPropertyOperator(selectedValue.op);
      setPropertyValue(selectedValue.value);
    }
    setPropertyValues(existing.filter((item): item is string => typeof item === 'string' && item !== NO_PROPERTY_VALUE));
    setIncludeNoPropertyValue(existing.includes(NO_PROPERTY_VALUE));
  };

  const actorLabel = (value: PropertyFilterMember) => {
    if (typeof value !== 'string' || value === NO_PROPERTY_VALUE) return '未设置';
    const [kind, id] = value.split(':');
    const rows = kind === 'member' ? directory?.users : kind === 'agent' ? directory?.agents : directory?.teams;
    const entry = rows?.find((row: any) => String(row.id) === id);
    return entry?.name || entry?.display_name || value;
  };

  useEffect(() => {
    if (!showAdvanced) return;
    let current = true;
    fetch('/api/tasks/labels').then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '读取标签失败');
      return data.labels || [];
    }).then((rows) => { if (current) setLabels(rows); })
      .catch(() => { if (current) setLabels([]); });
    return () => { current = false; };
  }, [showAdvanced, workspaceId]);

  const saveCurrentView = async () => {
    if (!viewName.trim() || savingView) return;
    setSavingView(true);
    setViewError('');
    try {
      const response = await fetch('/api/tasks/views', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: viewName.trim(), filters: value }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '保存视图失败');
      setSavedViews((views) => [...views.filter((view) => view.id !== data.view.id), data.view]);
      setSelectedViewId(String(data.view.id));
      setViewName('');
    } catch (error: any) {
      setViewError(error?.message || '保存视图失败');
    } finally {
      setSavingView(false);
    }
  };

  const applySavedViewFilters = (filters: Record<string, unknown>) => {
    if (!filters || typeof filters !== 'object' || Array.isArray(filters)) return;
    const next = { ...EMPTY_FILTERS };
    for (const key of Object.keys(EMPTY_FILTERS) as (keyof BoardFiltersState)[]) {
      if (key in filters) {
        (next as any)[key] = filters[key];
      }
    }
    if (!('boardGroupBy' in filters) && typeof filters.groupBy === 'string') {
      next.boardGroupBy = filters.groupBy;
    }
    onChange(next);
    setViewError('');
  };

  const applySavedView = () => {
    const selected = savedViews.find((view) => String(view.id) === selectedViewId);
    if (selected) applySavedViewFilters(selected.filters);
  };

  const updateSelectedView = async () => {
    const selected = savedViews.find((view) => String(view.id) === selectedViewId);
    if (!selected) return;
    setViewError('');
    try {
      const response = await fetch(`/api/tasks/views/${selected.id}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filters: value }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '更新视图失败');
      setSavedViews((views) => views.map((view) => view.id === data.view.id ? data.view : view));
    } catch (error: any) {
      setViewError(error?.message || '更新视图失败');
    }
  };

  const deleteSelectedView = async () => {
    if (!selectedViewId) return;
    setViewError('');
    try {
      const response = await fetch(`/api/tasks/views/${selectedViewId}`, { method: 'DELETE' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '删除视图失败');
      setSavedViews((views) => views.filter((view) => String(view.id) !== selectedViewId));
      setSelectedViewId('');
    } catch (error: any) {
      setViewError(error?.message || '删除视图失败');
    }
  };

  const statusLabels = Object.fromEntries(TASK_STATUSES.map(key => [key, taskStatusLabel(key, uiText)]));
  const filterLabel = (filter: ActiveFilter) => uiText(filter.label, filter.key === 'urgent' ? 'Needs my attention' : 'Assigned to agents');
  const priorityLabels: Record<string, string> = {
    urgent: '紧急', high: '高', medium: '普通', low: '低', none: '无优先级',
  };
  const choiceName = (rows: any[] | undefined, id: string) => {
    const row = rows?.find((item) => String(item.id) === id);
    return row?.name || row?.display_name || row?.title || id;
  };
  const selectedFacetChips: { key: string; text: string; ariaLabel: string; remove: () => void }[] = [
    ...value.statuses.map((item) => ({ key: `status:${item}`, text: `${uiText('状态', 'Status')} · ${statusLabels[item] || item}`,
      ariaLabel: `${uiText('移除状态筛选', 'Remove status filter')} ${statusLabels[item] || item}`,
      remove: () => onChange({ ...value, statuses: value.statuses.filter((candidate) => candidate !== item), status: '' }) })),
    ...value.priorities.map((item) => ({ key: `priority:${item}`, text: `优先级 · ${priorityLabels[item] || item}`,
      ariaLabel: `移除优先级筛选 ${priorityLabels[item] || item}`,
      remove: () => onChange({ ...value, priorities: value.priorities.filter((candidate) => candidate !== item), priority: '', priorityLevel: '' }) })),
    ...value.assignees.map((item) => {
      const [kind, id] = item.split(':', 2);
      const rows = kind === 'member' ? directory?.users : kind === 'agent' ? directory?.agents : directory?.teams;
      const name = choiceName(rows, id);
      return { key: `assignee:${item}`, text: `负责人 · ${name}`, ariaLabel: `移除负责人筛选 ${name}`,
        remove: () => onChange({ ...value, assignees: value.assignees.filter((candidate) => candidate !== item) }) };
    }),
    ...value.creators.map((item) => ({ key: `creator:${item}`, text: `创建者 · ${choiceName(directory?.users, item)}`,
      ariaLabel: `移除创建者筛选 ${choiceName(directory?.users, item)}`,
      remove: () => onChange({ ...value, creators: value.creators.filter((candidate) => candidate !== item), creatorId: '' }) })),
    ...value.projects.map((item) => ({ key: `project:${item}`, text: `项目 · ${choiceName(projects, item)}`,
      ariaLabel: `移除项目筛选 ${choiceName(projects, item)}`,
      remove: () => onChange({ ...value, projects: value.projects.filter((candidate) => candidate !== item), projectId: '' }) })),
    ...value.labels.map((item) => ({ key: `label:${item}`, text: `标签 · ${choiceName(labels, String(item))}`,
      ariaLabel: `移除标签筛选 ${choiceName(labels, String(item))}`,
      remove: () => onChange({ ...value, labels: value.labels.filter((candidate) => candidate !== item), labelId: '' }) })),
    ...(value.includeNoAssignee ? [{ key: 'assignee:none', text: '未指派', ariaLabel: '移除未指派筛选',
      remove: () => onChange({ ...value, includeNoAssignee: false }) }] : []),
    ...(value.includeNoProject ? [{ key: 'project:none', text: '无项目', ariaLabel: '移除无项目筛选',
      remove: () => onChange({ ...value, includeNoProject: false }) }] : []),
    ...(taskDateFilterToApi(value.dateFilter) ? [{ key: 'date',
      text: `${value.dateFilter!.field === 'created_at' ? '创建时间' : '更新时间'} · ${value.dateFilter!.from} 至 ${value.dateFilter!.to}`,
      ariaLabel: '移除日期筛选', remove: () => onChange({ ...value, dateFilter: null }) }] : []),
    ...(value.runningOnly ? [{ key: 'running', text: 'Agent 正在运行', ariaLabel: '移除正在运行筛选',
      remove: () => onChange({ ...value, runningOnly: false }) }] : []),
  ];

  return (
    <div aria-label={uiText('任务筛选', 'Task filters')} style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 10 }}>
      {/* 原型单行快捷筛选条 */}
      <div className="toolbar" aria-label={uiText('快捷视图过滤', 'Quick filters')} style={{ gap: 6, flexWrap: 'wrap' }}>
        {FILTER_DEFS.map((f) => (
          <button
            key={f.key}
            type="button"
            className={`btn btn-sm${value[f.key] ? ' btn-soft' : ''}`}
            aria-pressed={Boolean(value[f.key])}
            title={uiText(f.title, f.key === 'urgent' ? 'Accepted tasks you created or own' : 'Only tasks assigned to agents')}
            onClick={() => onChange(toggleFilter(value, f.key))}
          >
            {filterLabel(f)}
          </button>
        ))}
        <button
          type="button"
          className={`btn btn-sm${value.scheduled ? ' btn-soft' : ''}`}
          aria-pressed={Boolean(value.scheduled)}
          onClick={() => onChange({ ...value, scheduled: !value.scheduled })}
        >
          {uiText('已排期', 'Scheduled')}
        </button>
        {view !== 'swimlane' && <select title={uiText('分组方式', 'Group by')} style={{ width: 148, maxWidth: '100%' }} className="input" aria-label={view === 'board' ? uiText('按列分组', 'Group columns') : uiText('按列表分组', 'Group list')} value={groupBy}
          onChange={(event) => onChange(view === 'board'
            ? { ...value, boardGroupBy: event.target.value }
            : { ...value, tableGroupBy: event.target.value })}>
          {view !== 'board' && <option value="none">{uiText('不分组', 'No grouping')}</option>}
          <option value="status">{uiText('按状态', 'By status')}</option>
          <option value="priority_level">{uiText('按优先级（五档）', 'By priority level')}</option>
          <option value="priority">{uiText('按优先级数值', 'By priority value')}</option>
          <option value="project">{uiText('按项目', 'By project')}</option>
          <option value="assignee">{uiText('按负责人', 'By assignee')}</option>
          {view === 'list' && <option value="parent">{uiText('按父任务', 'By parent task')}</option>}
          <option value="label">{uiText('按标签', 'By label')}</option>
          {properties.filter((property) => !property.archived && property.type === 'select').map((property) => (
            <option key={`group-property-${property.id}`} value={`property:${property.id}`}>{uiText('按属性', 'By property')} · {property.name}</option>
          ))}
        </select>}
        <input
          className="input"
          aria-label={uiText('搜索任务', 'Search tasks')}
          placeholder={uiText('搜索标题、描述或负责人…', 'Search title, description or assignee…')}
          value={value.search}
          onChange={(e) => onChange({ ...value, search: e.target.value })}
          style={{ width: 210, height: 30, fontSize: 12 }}
        />
        <button
          type="button"
          className={`btn btn-sm${showAdvanced ? ' btn-soft' : ''}`}
          aria-expanded={showAdvanced}
          onClick={() => setShowAdvanced((v) => !v)}
        >
          {uiText('视图与高级筛选', 'Views and advanced filters')} {showAdvanced ? '▴' : '▾'}
        </button>
        <span className="pill pill-neutral mono" title="当前返回条数（受生效过滤影响）" style={{ marginLeft: 'auto' }}>
          {uiText('共', 'Total')} {total} {uiText('条', 'records')}
        </span>

        {activeFilterCount > 0 && (
          <>
            <span className="pill pill-warning" title={uiText('生效中的过滤（逐条可清）', 'Active filters')}>
              {uiText('已筛', 'Filtered')} {activeFilterCount} {uiText('项', 'items')}
            </span>
            {active.map((f) => (
              <span key={f.key} className="pill pill-accent" title={uiText(f.hint, f.key === 'urgent' ? 'Accepted tasks you created or own' : 'Assigned to an agent')}>
                {filterLabel(f)}
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ marginLeft: 2, padding: '0 4px', height: 18 }}
                  aria-label={`${uiText('清除过滤：', 'Clear filter: ')}${filterLabel(f)}`}
                  onClick={() => onChange(clearFilter(value, f.key))}
                >
                  ✕
                </button>
              </span>
            ))}
            {selectedFacetChips.map((chip) => (
              <span key={chip.key} className="pill pill-accent">
                {chip.text}
                <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 2, padding: '0 4px', height: 18 }}
                  aria-label={chip.ariaLabel} onClick={chip.remove}>✕</button>
              </span>
            ))}
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onChange({ ...EMPTY_FILTERS })}
            >
              {uiText('清除全部过滤', 'Clear all filters')}
            </button>
          </>
        )}
      </div>

      {/* 展开后的高级筛选与保存视图面板 */}
      {showAdvanced && (
        <div className="card card-pad" style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div className="toolbar" aria-label={uiText('任务视图栏', 'Task view bar')}>
        {orderedViewBarItems.filter((item) => !viewBarPrefs.hidden.includes(item.id)).map((item) =>
          <button key={item.id} type="button" className={`btn btn-sm ${item.id === `view:${selectedViewId}` || (item.id === 'builtin:all' && !selectedViewId) ? 'btn-primary' : 'btn-ghost'}`}
            onClick={() => {
              if (item.id === 'builtin:all') { setSelectedViewId(''); onChange({ ...EMPTY_FILTERS }); }
              else { setSelectedViewId(item.id.slice(5)); const selected = savedViews.find((saved) => `view:${saved.id}` === item.id);
                if (selected) applySavedViewFilters(selected.filters); }
            }}>{item.name}</button>)}
        <details className="task-view-bar-manage">
          <summary className="btn btn-ghost btn-sm">{uiText('管理视图栏', 'Manage views')}</summary>
          <div className="task-view-bar-manage-list">
            {orderedViewBarItems.map((item, index) => <div key={item.id} className="toolbar">
              <label><input type="checkbox" aria-label={`显示${item.name}`} checked={!viewBarPrefs.hidden.includes(item.id)}
                disabled={!viewBarReady || viewBarBusy || item.id === 'builtin:all'} onChange={(event) => {
                  const hidden = event.target.checked ? viewBarPrefs.hidden.filter((id) => id !== item.id)
                    : [...viewBarPrefs.hidden, item.id];
                  if (!event.target.checked && item.id === `view:${selectedViewId}`) {
                    setSelectedViewId('');
                    onChange({ ...EMPTY_FILTERS });
                  }
                  void saveViewBarPrefs({ ...viewBarPrefs, hidden, order: orderedViewBarItems.map((row) => row.id) });
                }} />{item.name}</label>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={`${item.name}上移`}
                disabled={!viewBarReady || viewBarBusy || index === 0} onClick={() => moveViewBarItem(item.id, -1)}>↑</button>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={`${item.name}下移`}
                disabled={!viewBarReady || viewBarBusy || index === orderedViewBarItems.length - 1}
                onClick={() => moveViewBarItem(item.id, 1)}>↓</button>
            </div>)}
          </div>
        </details>
        {viewBarError && <span className="chip warn" role="alert">{viewBarError}</span>}
      </div>
      <div className="toolbar" aria-label={uiText('任务保存视图', 'Saved task views')}>
        <strong style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{uiText('我的保存视图', 'My saved views')}</strong>
        <select className="input" aria-label={uiText('已保存视图', 'Saved views')} value={selectedViewId}
          onChange={(event) => setSelectedViewId(event.target.value)}>
          <option value="">{uiText('选择一个视图', 'Choose a view')}</option>
          {savedViews.map((view) => <option key={view.id} value={String(view.id)}>{view.name}</option>)}
        </select>
        <button type="button" className="btn btn-ghost btn-sm" disabled={!selectedViewId}
          onClick={applySavedView}>{uiText('应用视图', 'Apply view')}</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={!selectedViewId}
          onClick={() => void updateSelectedView()}>{uiText('更新所选视图', 'Update selected view')}</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={!selectedViewId}
          onClick={() => void deleteSelectedView()}>{uiText('删除视图', 'Delete view')}</button>
        <input className="input" aria-label={uiText('保存视图名称', 'Saved view name')} placeholder={uiText('给当前筛选命名', 'Name this filter')}
          maxLength={128} value={viewName} onChange={(event) => setViewName(event.target.value)} />
        <button type="button" className="btn btn-primary btn-sm" disabled={!viewName.trim() || savingView}
          onClick={() => void saveCurrentView()}>{savingView ? uiText('保存中…', 'Saving…') : uiText('保存当前视图', 'Save current view')}</button>
        {viewError && <span className="chip warn" role="alert">{viewError}</span>}
      </div>

      <div className="toolbar">
        <strong style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{uiText('筛选任务', 'Filter tasks')}</strong>
        <details className="task-date-filter" style={{ position: 'relative', display: 'inline-block' }}>
          <summary className="btn btn-ghost btn-sm" style={{ cursor: 'pointer' }} aria-label={uiText('按日期筛选', 'Filter by date')}>
            {uiText('日期范围', 'Date range')}{taskDateFilterToApi(value.dateFilter) ? uiText('· 已启用', '· Active') : ''}
          </summary>
          <div role="group" aria-label={uiText('日期范围筛选', 'Date range filter')} style={{ position: 'absolute', zIndex: 30, top: '100%', left: 0,
            minWidth: 300, padding: 12, display: 'grid', gap: 8, border: '1px solid var(--border)',
            borderRadius: 8, background: 'var(--bg-card, #fff)', boxShadow: '0 8px 24px rgba(0,0,0,.18)' }}>
            <label style={{ display: 'grid', gap: 4 }}>{uiText('日期字段', 'Date field')}
              <select className="input" aria-label={uiText('日期字段', 'Date field')} value={value.dateFilter?.field || 'created_at'}
                onChange={(event) => onChange({ ...value, dateFilter: {
                  field: event.target.value as TaskDateFilter['field'], from: value.dateFilter?.from || '', to: value.dateFilter?.to || '',
                } })}>
                <option value="created_at">{uiText('创建时间', 'Created at')}</option><option value="updated_at">{uiText('更新时间', 'Updated')}</option>
              </select>
            </label>
            <div className="toolbar">
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDatePreset(1)}>{uiText('今天', 'Today')}</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDatePreset(3)}>{uiText('近 3 天', 'Last 3 days')}</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDatePreset(7)}>{uiText('近 7 天', 'Last 7 days')}</button>
            </div>
            <label style={{ display: 'grid', gap: 4 }}>{uiText('开始日期', 'Start date')}
              <input className="input" type="date" aria-label={uiText('开始日期', 'Start date')} value={value.dateFilter?.from || ''}
                onChange={(event) => onChange({ ...value, dateFilter: {
                  field: value.dateFilter?.field || 'created_at', from: event.target.value, to: value.dateFilter?.to || '',
                } })} />
            </label>
            <label style={{ display: 'grid', gap: 4 }}>{uiText('结束日期', 'End date')}
              <input className="input" type="date" aria-label={uiText('结束日期', 'End date')} value={value.dateFilter?.to || ''}
                onChange={(event) => onChange({ ...value, dateFilter: {
                  field: value.dateFilter?.field || 'created_at', from: value.dateFilter?.from || '', to: event.target.value,
                } })} />
            </label>
            {!taskDateFilterToApi(value.dateFilter) && <small className="dim">选好起止日期后应用；结束日期包含在范围内。</small>}
            {value.dateFilter && <button type="button" className="btn btn-ghost btn-sm"
              onClick={() => onChange({ ...value, dateFilter: null })}>{uiText('清除日期范围', 'Clear date range')}</button>}
          </div>
        </details>
        <label className="chip"><input aria-label="只看 Agent 正在运行的任务" type="checkbox" checked={value.runningOnly}
          onChange={(event) => onChange({ ...value, runningOnly: event.target.checked })} /> 只看 Agent 正在运行</label>
        <MultiValueFilter title={uiText('状态', 'Status')} selected={value.statuses.length ? value.statuses : value.status ? [value.status] : []}
          choices={Object.entries(statusLabels).map(([key, label]) => ({ value: key, ariaLabel: label, label: `${label}${facetCount('status', key) !== null ? ` (${facetCount('status', key)})` : ''}` }))}
          onToggle={(item) => onChange({ ...value, status: '', statuses: toggleChoice(value.statuses.length ? value.statuses : value.status ? [value.status] : [], item) })} />
        <MultiValueFilter title={uiText('优先级', 'Priority')} selected={value.priorities.length ? value.priorities
          : value.priorityLevel ? [value.priorityLevel] : value.priority ? [`legacy:${value.priority}`] : []}
          choices={[
            ['urgent', '紧急'], ['high', '高'], ['medium', '普通'], ['low', '低'], ['none', '无优先级'],
          ].map(([key, label]) => ({ value: key, ariaLabel: label, label: `${label}${facetCount('priority_level', key) !== null ? ` (${facetCount('priority_level', key)})` : ''}` }))
            .concat(value.priority ? [{ value: `legacy:${value.priority}`, ariaLabel: '旧视图优先级',
              label: `旧视图 · ${{ high: '高（数值 ≥70）', normal: '普通（数值 30–69）', low: '低（数值 <30）' }[value.priority]}` }] : [])}
          onToggle={(item) => {
            if (item.startsWith('legacy:')) {
              const selectedLegacy = item.slice('legacy:'.length) as BoardFiltersState['priority'];
              onChange({ ...value, priority: value.priority === selectedLegacy ? '' : selectedLegacy,
                priorityLevel: '', priorities: [] });
            } else {
              onChange({ ...value, priority: '', priorityLevel: '',
                priorities: toggleChoice(value.priorities.length ? value.priorities : value.priorityLevel ? [value.priorityLevel] : [], item) as TaskPriorityLevel[] });
            }
          }} />
        <select className="input" aria-label={uiText('按受理状态筛选', 'Filter by triage')} value={value.triage}
          onChange={(e) => onChange({ ...value, triage: e.target.value as BoardFiltersState['triage'] })}>
          <option value="">{uiText('全部受理状态', 'All triage states')}</option><option value="needs_triage">{uiText('待受理', 'Pending')}</option><option value="triaged">{uiText('已受理', 'Accepted')}</option>
        </select>
        <select className="input" aria-label={uiText('按截止时间筛选', 'Filter by due date')} value={value.due}
          onChange={(e) => onChange({ ...value, due: e.target.value as BoardFiltersState['due'] })}>
          <option value="">{uiText('全部截止时间', 'All due dates')}</option><option value="overdue">{uiText('已逾期', 'Overdue')}</option><option value="upcoming">{uiText('未逾期', 'Not overdue')}</option><option value="none">{uiText('无截止日期', 'No due date')}</option>
        </select>
        <label className="chip"><input aria-label={uiText('只看已排期', 'Scheduled only')} type="checkbox" checked={value.scheduled}
          onChange={(event) => onChange({ ...value, scheduled: event.target.checked })} /> {uiText('只看已排期', 'Scheduled only')}</label>
        <MultiValueFilter title={uiText('负责人', 'Assignee')} selected={value.assignees}
          choices={[
            ...(directory?.users || []).map((entry: any) => ({ value: `member:${entry.id}`, ariaLabel: entry.name || entry.display_name || entry.id, label: `${entry.name || entry.display_name || entry.id} (${assigneeCount('member', String(entry.id))})` })),
            ...(directory?.agents || []).map((entry: any) => ({ value: `agent:${entry.id}`, ariaLabel: entry.name || entry.id, label: `${entry.name || entry.id} (${assigneeCount('agent', String(entry.id))})` })),
            ...(directory?.teams || []).map((entry: any) => ({ value: `team:${entry.id}`, ariaLabel: entry.name || entry.id, label: `${entry.name || entry.id} (${assigneeCount('team', String(entry.id))})` })),
          ]}
          onToggle={(item) => onChange({ ...value, assigneeKind: '', assigneeId: '', assignees: toggleChoice(value.assignees, item) })}
          emptyChoice={{ value: '__none__', label: `未指派${facetCount('assignee', '__none__') !== null ? ` (${facetCount('assignee', '__none__')})` : ''}`, checked: value.includeNoAssignee,
            onChange: () => onChange({ ...value, assigneeKind: '', assigneeId: '', includeNoAssignee: !value.includeNoAssignee }) }} />
        <MultiValueFilter title={uiText('创建者', 'Creator')} selected={value.creators}
          choices={(directory?.users || []).map((entry: any) => ({
            value: String(entry.id), ariaLabel: entry.name || entry.display_name || entry.id,
            label: `${entry.name || entry.display_name || entry.id} (${facetCount('creator', String(entry.id)) ?? 0})`,
          }))}
          onToggle={(item) => onChange({ ...value, creatorId: '', creators: toggleChoice(value.creators, item) })} />
        <MultiValueFilter title={uiText('项目', 'Project')} selected={value.projects}
          choices={(projects || []).map((project: any) => ({
            value: String(project.id), ariaLabel: project.name || project.title || `项目 #${project.id}`,
            label: `${project.name || project.title || `项目 #${project.id}`} (${facetCount('project', String(project.id)) ?? 0})`,
          }))}
          onToggle={(item) => onChange({ ...value, projectId: '', projects: toggleChoice(value.projects, item) })}
          emptyChoice={{ value: '__none__', label: `无项目${facetCount('project', '__none__') !== null ? ` (${facetCount('project', '__none__')})` : ''}`, checked: value.includeNoProject,
            onChange: () => onChange({ ...value, projectId: '', includeNoProject: !value.includeNoProject }) }} />
        <MultiValueFilter title={uiText('标签', 'Labels')} selected={value.labels.map(String)}
          choices={labels.map((label) => ({ value: String(label.id), ariaLabel: label.name,
            label: `${label.name} (${facetCount('label', String(label.id)) ?? 0})` }))}
          onToggle={(item) => onChange({ ...value, labelId: '', labels: toggleChoice(value.labels.map(String), item).map(Number) })} />
        <label className="chip"><input aria-label={uiText('包含已归档任务', 'Include archived tasks')} type="checkbox" checked={value.includeArchived}
          onChange={(e) => onChange({ ...value, includeArchived: e.target.checked })} /> {uiText('包含已归档', 'Include archived')}</label>
        <select className="input" aria-label={uiText('排序字段', 'Sort by')} value={value.sort}
          onChange={(e) => onChange({ ...value, sort: e.target.value as BoardFiltersState['sort'] })}>
          <option value="updated_at">{uiText('最近更新', 'Recently updated')}</option><option value="created_at">{uiText('创建时间', 'Created at')}</option><option value="start_date">{uiText('开始日期', 'Start date')}</option><option value="due_date">{uiText('截止日期', 'Due date')}</option><option value="priority_level">{uiText('优先级（五档）', 'Priority level')}</option><option value="priority">{uiText('旧优先级（数值）', 'Legacy priority (numeric)')}</option><option value="title">{uiText('标题', 'Title')}</option><option value="status">{uiText('状态', 'Status')}</option><option value="position">{uiText('人工排序（可拖动）', 'Manual order (drag to reorder)')}</option>
          {properties.filter((property) => !property.archived).map((property) => <option key={`sort-property-${property.id}`} value={`property:${property.id}`}>{uiText('属性 ·', 'Property ·')} {property.name}</option>)}
        </select>
        <select className="input" aria-label={uiText('排序方向', 'Sort direction')} value={value.direction}
          onChange={(e) => onChange({ ...value, direction: e.target.value as BoardFiltersState['direction'] })}>
          <option value="desc">{uiText('降序', 'Descending')}</option><option value="asc">{uiText('升序', 'Ascending')}</option>
        </select>
      </div>
      <div className="toolbar" aria-label={uiText('自定义属性筛选', 'Custom property filter')} style={{ marginBottom: 8 }}>
        <strong style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{uiText('属性条件', 'Property condition')}</strong>
        <select className="input" aria-label={uiText('筛选自定义属性', 'Filter custom properties')} value={selectedPropertyId}
          onChange={(event) => selectProperty(event.target.value)}>
          <option value="">{uiText('选择自定义属性', 'Choose custom property')}</option>
          {properties.filter((property) => !property.archived).map((property) => <option key={property.id} value={String(property.id)}>{property.name} · {property.type}</option>)}
        </select>
        {selectedProperty && propertyOperators.length > 0 && <select className="input" aria-label={uiText('属性比较方式', 'Comparison')}
          value={propertyOperator} onChange={(event) => setPropertyOperator(event.target.value)}>
          {propertyOperators.map((operator) => <option key={operator.value} value={operator.value}>{operator.label}</option>)}
        </select>}
        {selectedProperty && propertyOperators.length > 0 && <input className="input" aria-label={uiText('属性筛选值', 'Filter value')}
          type={selectedProperty.type === 'number' ? 'number' : selectedProperty.type === 'date' ? 'date' : 'text'}
          step={selectedProperty.type === 'number' ? 'any' : undefined}
          inputMode={selectedProperty.type === 'number' ? 'decimal' : undefined}
          value={propertyValue} placeholder={selectedProperty.type === 'text' || selectedProperty.type === 'url' ? '输入匹配值' : undefined}
          onChange={(event) => setPropertyValue(event.target.value)} />}
        {selectedProperty && propertyOperators.length > 0 && propertyValue.trim() === NO_PROPERTY_VALUE && !includeNoPropertyValue &&
          <small role="note">该值保留给“未设置”筛选，请输入其他值或勾选“未设置”。</small>}
        {selectedProperty && propertyOperators.length === 0 && <select className="input" aria-label={uiText('属性筛选值', 'Filter value')} multiple
          value={propertyValues} onChange={(event) => setPropertyValues(Array.from(event.target.selectedOptions, (option) => option.value))}>
          {propertyOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>}
        {selectedProperty && <label className="chip"><input aria-label={uiText('包含属性未设置', 'Include unset properties')} type="checkbox" checked={includeNoPropertyValue}
          onChange={(event) => setIncludeNoPropertyValue(event.target.checked)} /> {uiText('未设置', 'Not set')}{propertyFacetCount(selectedProperty.id, null) !== null ? ` (${propertyFacetCount(selectedProperty.id, null)})` : ''}</label>}
        {selectedProperty && <button type="button" className="btn btn-primary btn-sm" disabled={
          !includeNoPropertyValue && (propertyOperators.length
            ? (!propertyValue.trim() || propertyValue.trim() === NO_PROPERTY_VALUE)
            : propertyValues.length === 0)
        } onClick={applyPropertyFilter}>{uiText('应用属性筛选', 'Apply property filter')}</button>}
        {activePropertyFilters.map(([propertyId, filterValues]) => {
          const definition = properties.find((property) => String(property.id) === propertyId);
          const choices = definition?.config?.options || [];
          const summary = filterValues.map((filterValue) => {
            if (typeof filterValue !== 'string') return `${filterValue.op} ${filterValue.value}`;
            if (filterValue === NO_PROPERTY_VALUE) return '未设置';
            return choices.find((option) => option.id === filterValue)?.name || actorLabel(filterValue);
          }).join(' / ');
          return <span className="chip info" key={propertyId} title={summary}>
            {definition?.name || `属性 ${propertyId}`} · {summary}
            <button type="button" className="btn btn-ghost btn-sm" aria-label={`清除属性过滤：${definition?.name || propertyId}`}
              onClick={() => setPropertyFilter(Number(propertyId), [])}>✕</button>
          </span>;
        })}
      </div>
      {(value.search || value.status || value.statuses.length || value.priority || value.priorityLevel || value.priorities.length
        || value.triage || value.scheduled || value.due || value.assigneeKind || value.assigneeId || value.assignees.length
        || value.creatorId || value.creators.length || value.projectId || value.projects.length || value.includeNoProject
        || value.includeNoAssignee || value.labelId || value.labels.length || activePropertyFilters.length > 0 || value.includeArchived
        || value.dateFilter || value.runningOnly) && (
        <div className="toolbar" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange({ ...EMPTY_FILTERS })}>{uiText('清除条件', 'Clear condition')}</button>
        </div>
      )}
        </div>
      )}
    </div>
  );
}
