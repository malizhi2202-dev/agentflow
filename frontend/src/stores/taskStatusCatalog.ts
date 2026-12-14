import { create } from 'zustand';
import { invalidateCache, safeFetch } from '../utils/requestDedup';

export type TaskStatusCategory = 'unstarted' | 'started' | 'done' | 'closed';
export interface TaskStatusDefinition {
  key: string; name: string; category: TaskStatusCategory; description: string;
  color: string; icon: string | null; is_system: boolean; position: number;
}

export const TASK_STATUSES = ['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'];
export const BUILTIN_STATUS_LABELS: Record<string, string> = {
  backlog: '待开始', todo: '待做', in_progress: '进行中', in_review: '待验收',
  blocked: '阻塞', done: '已完成', cancelled: '已取消',
};

interface TaskStatusCatalogState {
  statuses: TaskStatusDefinition[];
  loading: boolean;
  error: string | null;
  fetchStatuses: (force?: boolean) => Promise<void>;
  labelFor: (key: string) => string;
}

export const useTaskStatusCatalog = create<TaskStatusCatalogState>((set, get) => ({
  statuses: TASK_STATUSES.map((key, position) => ({
    key, name: key, category: (position < 2 ? 'unstarted' : position < 5 ? 'started' : position === 5 ? 'done' : 'closed') as TaskStatusCategory,
    description: '', color: '#64748b', icon: null, is_system: true, position,
  })),
  loading: false,
  error: null,
  fetchStatuses: async (force = false) => {
    if (force) invalidateCache('/api/task-statuses');
    set({ loading: true, error: null });
    const result = await safeFetch('/api/task-statuses');
    if (!result.ok) {
      set({ loading: false, error: result.error || '任务状态目录加载失败' });
      return;
    }
    const rows = Array.isArray(result.data?.statuses) ? result.data.statuses as TaskStatusDefinition[] : [];
    if (rows.length) set({ statuses: rows, loading: false, error: null });
    else set({ loading: false, error: '工作区没有可用任务状态' });
  },
  labelFor: (key: string) => get().statuses.find((status) => status.key === key)?.name
    || BUILTIN_STATUS_LABELS[key] || key,
}));

const englishLabels: Record<string, string> = {
  backlog: 'Backlog', todo: 'To do', in_progress: 'In progress', in_review: 'In review',
  blocked: 'Blocked', done: 'Done', cancelled: 'Cancelled',
};

export function taskStatusLabel(key: string, translate?: (zh: string, en: string) => string): string {
  if (translate && TASK_STATUSES.includes(key)) return translate(BUILTIN_STATUS_LABELS[key], englishLabels[key]);
  if (BUILTIN_STATUS_LABELS[key]) return BUILTIN_STATUS_LABELS[key];
  return useTaskStatusCatalog.getState().labelFor(key);
}

/** Backlog is parked; any accepted nonterminal status may run. */
export function taskStatusAllowsDispatch(key: string): boolean {
  if (key === 'backlog') return false;
  const status = useTaskStatusCatalog.getState().statuses.find((item) => item.key === key);
  return Boolean(status && status.category !== 'done' && status.category !== 'closed');
}
