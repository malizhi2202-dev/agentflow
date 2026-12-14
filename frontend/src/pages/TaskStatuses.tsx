import { useTranslation } from '../language';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { ArrowDown, ArrowUp, Check, LoaderCircle, Pencil, Plus, RotateCcw, Tag, Trash2, X } from 'lucide-react';
import { invalidateCache, safeFetch } from '../utils/requestDedup';
import './TaskStatuses.css';

type Category = 'unstarted' | 'started' | 'done' | 'closed';
type StatusRow = {
  key: string; name: string; category: Category; description: string;
  color: string; icon: string | null; is_system: boolean; position: number;
};

const CATEGORY_LABEL: Record<Category, string> = {
  unstarted: '未开始', started: '进行中', done: '已完成', closed: '已关闭',
};

export default function TaskStatuses({ canManage }: { canManage: boolean }) {
  const uiText = useTranslation();
  const [statuses, setStatuses] = useState<StatusRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [draft, setDraft] = useState({ key: '', name: '', category: 'started' as Category, color: '#7c3aed' });
  const [editing, setEditing] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState({ name: '', color: '#64748b' });

  const refresh = useCallback(async (force = false) => {
    setLoading(true);
    setError('');
    if (force) invalidateCache('/api/task-statuses');
    const result = await safeFetch('/api/task-statuses');
    if (!result.ok) {
      setError(result.error || '状态目录读取失败');
      setStatuses([]);
    } else {
      setStatuses(Array.isArray(result.data?.statuses) ? result.data.statuses : []);
    }
    setLoading(false);
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const mutate = async (url: string, method: string, body?: object) => {
    setBusy(true);
    setError('');
    try {
      const response = await fetch(url, {
        method,
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      const data = response.status === 204 ? {} : await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || '状态更新失败');
      await refresh(true);
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '状态更新失败');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const addStatus = async (event: FormEvent) => {
    event.preventDefault();
    if (!draft.name.trim()) return;
    if (await mutate('/api/task-statuses', 'POST', draft)) {
      setDraft({ key: '', name: '', category: 'started', color: '#7c3aed' });
    }
  };

  const saveEdit = async (key: string) => {
    if (await mutate(`/api/task-statuses/${encodeURIComponent(key)}`, 'PATCH', editDraft)) {
      setEditing(null);
    }
  };

  const move = async (index: number, delta: number) => {
    const next = [...statuses];
    const target = index + delta;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    await mutate('/api/task-statuses/order', 'PATCH', { keys: next.map((row) => row.key) });
  };

  return <section className="task-status-page" aria-label="任务状态管理">
    <header className="task-status-hero">
      <div className="task-status-hero-icon"><Tag size={20} /></div>
      <div>
        <div className="task-status-eyebrow">工作区设置 · 任务流转</div>
        <h1>{uiText('任务状态', 'Task status')}</h1>
        <p>自定义状态仅用于分类，不影响派发、审批和阻塞规则。</p>
      </div>
      <div className="task-status-count"><strong>{statuses.length}</strong><span>个可用状态</span></div>
    </header>

    {error && <div className="task-status-error" role="alert">{error}</div>}

    {canManage && <form className="task-status-create" onSubmit={(event) => void addStatus(event)}>
      <div className="task-status-create-heading"><Plus size={16} /><strong>添加自定义状态</strong><span>仅工作区拥有者和管理员可管理</span></div>
      <label>状态名称<input value={draft.name} maxLength={64} onChange={(event) => setDraft({ ...draft, name: event.target.value })} placeholder="例如：待验收" /></label>
      <label>状态 key（可选）<input value={draft.key} maxLength={32} onChange={(event) => setDraft({ ...draft, key: event.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '') })} placeholder="留空时按名称生成" /></label>
      <label>生命周期<select value={draft.category} onChange={(event) => setDraft({ ...draft, category: event.target.value as Category })}>
        {Object.entries(CATEGORY_LABEL).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label className="task-status-color-label">颜色<input type="color" value={draft.color} onChange={(event) => setDraft({ ...draft, color: event.target.value })} /></label>
      <button className="btn btn-primary" disabled={busy || !draft.name.trim()}><Plus size={15} /> 添加状态</button>
    </form>}

    <section className="task-status-list" aria-label="状态目录">
      <div className="task-status-list-head"><div><span className="task-status-eyebrow">状态目录</span><h2>{uiText('流转步骤', 'Workflow steps')}</h2></div>
        <button className="btn btn-ghost btn-sm" type="button" disabled={loading || busy} onClick={() => void refresh(true)}><RotateCcw size={14} />{uiText('刷新', 'Refresh')}</button>
      </div>
      {loading ? <div className="task-status-empty"><LoaderCircle className="spin" size={18} />正在读取状态目录…</div> :
        statuses.length === 0 ? <div className="task-status-empty">当前工作区没有可用状态</div> :
          <div className="task-status-grid">{statuses.map((status, index) => <article className="task-status-card" key={status.key}>
            <div className="task-status-card-order">
              {canManage && <>
                <button type="button" aria-label={`上移 ${status.name}`} disabled={busy || index === 0} onClick={() => void move(index, -1)}><ArrowUp size={14} /></button>
                <button type="button" aria-label={`下移 ${status.name}`} disabled={busy || index === statuses.length - 1} onClick={() => void move(index, 1)}><ArrowDown size={14} /></button>
              </>}
            </div>
            <span className="task-status-dot" style={{ background: status.color, boxShadow: `0 0 0 5px ${status.color}22` }} />
            <div className="task-status-card-main">
              {editing === status.key ? <div className="task-status-edit">
                <input aria-label="状态名称" value={editDraft.name} maxLength={64} onChange={(event) => setEditDraft({ ...editDraft, name: event.target.value })} />
                <input aria-label="状态颜色" type="color" value={editDraft.color} onChange={(event) => setEditDraft({ ...editDraft, color: event.target.value })} />
                <button type="button" aria-label="保存状态" disabled={busy} onClick={() => void saveEdit(status.key)}><Check size={15} /></button>
                <button type="button" aria-label={uiText('取消编辑', 'Cancel edit')} onClick={() => setEditing(null)}><X size={15} /></button>
              </div> : <><strong>{status.name}</strong><span className="task-status-key">{status.key}</span></>}
              <span className={`task-status-category ${status.category}`}>{CATEGORY_LABEL[status.category]}</span>
            </div>
            <div className="task-status-card-actions">
              {status.is_system ? <span className="task-status-fixed">系统固定</span> : canManage && <>
                <button type="button" aria-label={`编辑 ${status.name}`} disabled={busy} onClick={() => { setEditing(status.key); setEditDraft({ name: status.name, color: status.color }); }}><Pencil size={14} /></button>
                <button type="button" aria-label={`归档 ${status.name}`} disabled={busy} onClick={() => {
                  if (window.confirm(`归档“${status.name}”？状态仍被任务使用时服务端会拒绝。`)) {
                    void mutate(`/api/task-statuses/${encodeURIComponent(status.key)}`, 'DELETE');
                  }
                }}><Trash2 size={14} /></button>
              </>}
            </div>
          </article>)}</div>}
    </section>
  </section>;
}
