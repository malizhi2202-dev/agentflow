import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { ExternalLink, GitPullRequest, Plus, Trash2 } from 'lucide-react';

export interface PullRequestItem {
  id: number;
  provider: string;
  repo: string;
  pr_number: number | null;
  title: string;
  url: string;
  branch: string;
  state: string;
  author: string;
}

interface Props {
  taskId: number;
  initialCount?: number;
  canManage: boolean;
}

const STATE_LABEL: Record<string, string> = {
  open: '开启',
  merged: '已合并',
  draft: '草稿',
  closed: '已关闭',
};

export default function TaskPrSection({ taskId, initialCount = 0, canManage }: Props) {
  const uiText = useTranslation();
  const [prs, setPrs] = useState<PullRequestItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [adding, setAdding] = useState(false);
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [branch, setBranch] = useState('');
  const [state, setState] = useState('open');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const fetchPrs = async () => {
    try {
      const res = await fetch(`/api/tasks/${taskId}/pull-requests`, { cache: 'no-store' });
      if (!res.ok) return;
      const data = await res.json().catch(() => ({}));
      if (Array.isArray(data.pull_requests)) {
        setPrs(data.pull_requests);
        setLoaded(true);
      }
    } catch {
      /* ignore when offline or unmocked in legacy tests */
    }
  };

  useEffect(() => {
    if (initialCount > 0) {
      void fetchPrs();
    }
  }, [taskId, initialCount]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await fetch(`/api/tasks/${taskId}/pull-requests`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: url.trim(),
          title: title.trim() || undefined,
          branch: branch.trim() || undefined,
          state,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || '关联 PR 失败');
      if (data.pull_request) {
        setPrs((prev) => [data.pull_request, ...prev]);
      }
      setUrl('');
      setTitle('');
      setBranch('');
      setAdding(false);
      setLoaded(true);
    } catch (err: any) {
      setError(err?.message || '关联 PR 失败');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (prId: number) => {
    setBusy(true);
    try {
      const res = await fetch(`/api/tasks/${taskId}/pull-requests/${prId}`, { method: 'DELETE' });
      if (res.ok || res.status === 204) {
        setPrs((prev) => prev.filter((item) => item.id !== prId));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="task-properties-card" aria-label="关联代码变更">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
        <h2 style={{ margin: 0, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <GitPullRequest size={14} /> {uiText('关联 PR (', 'Linked PRs (')}{loaded ? prs.length : initialCount})
        </h2>
        {canManage && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => {
              if (!loaded) void fetchPrs();
              setAdding((v) => !v);
            }}
          >
            <Plus size={12} /> 关联 PR
          </button>
        )}
      </div>

      {adding && (
        <form onSubmit={handleAdd} style={{ display: 'grid', gap: 6, marginBottom: 10 }}>
          <input
            aria-label="PR 链接地址"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://github.com/org/repo/pull/123"
            required
          />
          <input
            aria-label="PR 标题"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="PR 标题（可选）"
          />
          <div style={{ display: 'flex', gap: 6 }}>
            <input
              aria-label="分支名"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder="feat/branch（可选）"
              style={{ flex: 1 }}
            />
            <select aria-label="PR 状态" value={state} onChange={(e) => setState(e.target.value)}>
              <option value="open">开启</option>
              <option value="draft">{uiText('草稿', 'Draft')}</option>
              <option value="merged">已合并</option>
              <option value="closed">已关闭</option>
            </select>
          </div>
          {error && <div role="alert" style={{ color: 'var(--danger, #b91c1c)', fontSize: 11.5 }}>{error}</div>}
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !url.trim()}>保存关联</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAdding(false)}>{uiText('取消', 'Cancel')}</button>
          </div>
        </form>
      )}

      {prs.length === 0 ? (
        <span className="task-property-muted">尚未关联 Pull Request</span>
      ) : (
        <div style={{ display: 'grid', gap: 6 }}>
          {prs.map((pr) => (
            <div key={pr.id} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 8px', border: '1px solid var(--border)', borderRadius: 6, background: 'var(--bg-surface, #fff)' }}>
              <span className={`chip ${pr.state === 'merged' ? 'ok' : pr.state === 'closed' ? 'bad' : 'info'}`} style={{ fontSize: 10.5 }}>
                {STATE_LABEL[pr.state] || pr.state}
              </span>
              <a
                href={pr.url}
                target="_blank"
                rel="noreferrer"
                className="line-clamp-1"
                style={{ flex: 1, fontSize: 12, color: 'var(--text-primary)', textDecoration: 'none', fontWeight: 500 }}
              >
                {pr.pr_number ? `#${pr.pr_number} ` : ''}{pr.title}
              </a>
              <ExternalLink size={12} color="var(--text-muted)" />
              {canManage && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  aria-label={`移除 PR ${pr.title}`}
                  disabled={busy}
                  onClick={() => void handleDelete(pr.id)}
                  style={{ padding: '2px 4px' }}
                >
                  <Trash2 size={12} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
