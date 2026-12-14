import { useTranslation } from '../../language';
import { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, Search, X } from 'lucide-react';
import { safeFetch } from '../../utils/requestDedup';
import './monitor.css';

export type MonitorFilterValue = { projectId?: number; agentId?: number; taskId?: number; minutes: number };
type Choice = { id: number; name: string };
export function NamedFilter({ label, value, options, onChange, onSearch, hint }: {
  label: string; value?: number; options: Choice[]; onChange: (id?: number) => void;
  onSearch?: (text: string) => void; hint?: string;
}) {
  const uiText = useTranslation();
  const [open, setOpen] = useState(false); const [search, setSearch] = useState('');
  const id = useId(); const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const close = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close); return () => document.removeEventListener('mousedown', close); }, []);
  const selected = options.find(item => item.id === value);
  const matches = onSearch ? options : options.filter(item => `${item.name} ${item.id}`.toLowerCase().includes(search.toLowerCase()));
  return <div className="monitor-named-filter" ref={ref}>
    <button type="button" className="monitor-filter-trigger" aria-label={`${label}筛选`} aria-expanded={open} aria-controls={id}
      onClick={() => setOpen(!open)}><Search size={14}/><span>{selected?.name || (value ? `${label} #${value}` : `全部${label}`)}</span><ChevronDown size={14}/></button>
    {open && <div className="monitor-filter-menu" id={id} onKeyDown={event => { if (event.key === 'Escape') setOpen(false); }}>
      <input autoFocus aria-label={`搜索${label}`} placeholder={hint || `搜索${label}名称 / ID`} value={search}
        onChange={event => { setSearch(event.target.value); onSearch?.(event.target.value); }}/>
      <div role="listbox" aria-label={label}><button type="button" role="option" aria-selected={!value} onClick={() => { onChange(undefined); setOpen(false); }}>{uiText('全部', 'All')}{label}</button>
        {matches.map(item => <button type="button" role="option" aria-selected={item.id === value} key={item.id}
          onClick={() => { onChange(item.id); setOpen(false); }}>{item.name}<small>#{item.id}</small></button>)}
        {!matches.length && <p className="muted">未找到匹配{label}</p>}
      </div>
    </div>}
  </div>;
}

export default function MonitorFilters({ value, onChange, showTime = true }: {
  value: MonitorFilterValue; onChange: (next: MonitorFilterValue) => void; showTime?: boolean;
}) {
  const uiText = useTranslation();
  const [projects, setProjects] = useState<Choice[]>([]); const [agents, setAgents] = useState<Choice[]>([]);
  const [tasks, setTasks] = useState<Choice[]>([]); const [taskSearch, setTaskSearch] = useState(''); const [error, setError] = useState('');
  const taskScope = `${value.projectId ?? ''}:${taskSearch}`;
  const [loadedTaskScope, setLoadedTaskScope] = useState('');
  useEffect(() => { let active = true;
    Promise.all([safeFetch('/api/projects'), safeFetch('/api/agents')]).then(([p, a]) => {
      if (!active) return; setProjects(p.ok ? p.data?.projects || [] : []); setAgents(a.ok ? a.data?.agents || [] : []);
      if (!p.ok || !a.ok) setError('筛选目录读取失败，请刷新重试');
    }); return () => { active = false; }; }, []);
  useEffect(() => { let active = true; const timer = setTimeout(() => {
    const query = new URLSearchParams({ limit: '30', offset: '0' });
    if (value.projectId) query.set('project_id', String(value.projectId));
    if (taskSearch) query.set('q', taskSearch);
    safeFetch(`/api/tasks?${query}`).then(result => { if (active) { setLoadedTaskScope(taskScope); setTasks(result.ok ? (result.data?.tasks || []).map((t: any) => ({ id: t.id, name: t.title })) : []); } });
  }, 250); return () => { active = false; clearTimeout(timer); }; }, [value.projectId, taskSearch]);
  return <><div className="monitor-filters">
    {showTime && <select aria-label="监控时间范围" value={value.minutes} onChange={event => onChange({ ...value, minutes: Number(event.target.value) })}>
      <option value={60}>最近1小时</option><option value={1440}>最近24小时</option><option value={10080}>最近7天</option><option value={43200}>最近30天</option>
    </select>}
    <label>{uiText('项目', 'Project')}</label><NamedFilter label="项目" options={projects} value={value.projectId} onChange={projectId => onChange({ ...value, projectId, taskId: undefined })}/>
    <label>Agent</label><NamedFilter label="Agent" options={agents} value={value.agentId} onChange={agentId => onChange({ ...value, agentId })}/>
    <NamedFilter label="任务" hint="搜索任务名称 / ID（最多30项匹配）" options={loadedTaskScope === taskScope ? tasks : []} value={value.taskId} onSearch={setTaskSearch} onChange={taskId => onChange({ ...value, taskId })}/>
    {(value.projectId || value.agentId || value.taskId) && <button className="btn btn-ghost btn-sm" aria-label="清除监控筛选" onClick={() => onChange({ minutes: value.minutes })}><X size={14}/></button>}
  </div>{error && <div role="alert" className="muted">{error}</div>}</>;
}
