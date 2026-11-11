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

export interface BoardFiltersState {
  /** 需我处理：与我有关 且 已受理 */
  urgent: boolean;
  /** 负责人含 Agent */
  agentAssignee: boolean;
  search: string;
  status: string;
  triage: '' | 'needs_triage' | 'triaged';
  priority: '' | 'high' | 'normal' | 'low';
  due: '' | 'overdue' | 'upcoming' | 'none';
}

export const EMPTY_FILTERS: BoardFiltersState = {
  urgent: false, agentAssignee: false, search: '', status: '', triage: '', priority: '', due: '',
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

export default function BoardFilters({
  value, onChange, total,
}: {
  value: BoardFiltersState;
  onChange: (next: BoardFiltersState) => void;
  total: number;
}) {
  const active = activeFilters(value);
  return (
    <div className="panel" aria-label="任务筛选" style={{ padding: 10, marginBottom: 10 }}>
      <div className="toolbar" style={{ marginBottom: 8 }}>
        <strong style={{ fontSize: 12, color: 'var(--text-secondary)' }}>筛选任务</strong>
        <input className="input" aria-label="搜索任务" placeholder="搜索标题、描述或负责人" value={value.search}
          onChange={(e) => onChange({ ...value, search: e.target.value })} style={{ width: 240 }} />
        <select className="input" aria-label="按状态筛选" value={value.status}
          onChange={(e) => onChange({ ...value, status: e.target.value })}>
          <option value="">全部状态</option>
          <option value="backlog">待开始</option><option value="todo">待做</option>
          <option value="in_progress">进行中</option><option value="in_review">待验收</option>
          <option value="blocked">阻塞</option><option value="done">已完成</option><option value="cancelled">已取消</option>
        </select>
        <select className="input" aria-label="按优先级筛选" value={value.priority}
          onChange={(e) => onChange({ ...value, priority: e.target.value as BoardFiltersState['priority'] })}>
          <option value="">全部优先级</option><option value="high">高</option><option value="normal">普通</option><option value="low">低</option>
        </select>
        <select className="input" aria-label="按受理状态筛选" value={value.triage}
          onChange={(e) => onChange({ ...value, triage: e.target.value as BoardFiltersState['triage'] })}>
          <option value="">全部受理状态</option><option value="needs_triage">待受理</option><option value="triaged">已受理</option>
        </select>
        <select className="input" aria-label="按截止时间筛选" value={value.due}
          onChange={(e) => onChange({ ...value, due: e.target.value as BoardFiltersState['due'] })}>
          <option value="">全部截止时间</option><option value="overdue">已逾期</option><option value="upcoming">未逾期</option><option value="none">无截止日期</option>
        </select>
      </div>
      <div className="toolbar" aria-label="快捷视图过滤">
      {FILTER_DEFS.map((f) => (
        <button
          key={f.key}
          type="button"
          className={`chip${value[f.key] ? ' info' : ''}`}
          style={{ cursor: 'pointer' }}
          aria-pressed={Boolean(value[f.key])}
          title={f.title}
          onClick={() => onChange(toggleFilter(value, f.key))}
        >
          {f.label}
        </button>
      ))}

      <span className="chip mono" title="当前返回条数（受生效过滤影响）">共 {total} 条</span>

      {active.length > 0 && (
        <>
          <span className="chip warn" title="生效中的过滤（逐条可清）">
            视图已收窄 · {active.length} 项
          </span>
          {active.map((f) => (
            <span key={f.key} className="chip info" title={f.hint}>
              {f.label}
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ marginLeft: 4, padding: '0 4px' }}
                aria-label={`清除过滤：${f.label}`}
                onClick={() => onChange(clearFilter(value, f.key))}
              >
                ✕
              </button>
            </span>
          ))}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => onChange({ ...EMPTY_FILTERS })}
          >
            清除全部过滤
          </button>
        </>
      )}
      {(value.search || value.status || value.priority || value.triage || value.due) && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange({ ...value, search: '', status: '', priority: '', triage: '', due: '' })}>清除条件</button>
      )}
      </div>
    </div>
  );
}
