import { useCallback, useEffect, useMemo, useState } from 'react';

type Reaction = { id: number; work_item_id: number; actor_type: string; actor_id: string; emoji: string };
const QUICK_REACTIONS = ['👍', '❤️', '🎉', '👀', '🚀'];

export default function TaskReactions({ taskId, userId }: { taskId: number; userId?: string }) {
  const [rows, setRows] = useState<Reaction[]>([]);
  const [busyEmoji, setBusyEmoji] = useState('');
  const [error, setError] = useState('');
  const url = `/api/tasks/${taskId}/reactions`;

  const refresh = useCallback(async () => {
    const response = await fetch(url);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || '任务回应加载失败');
    setRows(Array.isArray(body.reactions) ? body.reactions : []);
  }, [url]);

  useEffect(() => {
    let alive = true;
    fetch(url).then(async (response) => {
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || '任务回应加载失败');
      if (alive) setRows(Array.isArray(body.reactions) ? body.reactions : []);
    }).catch((reason: any) => {
      if (alive) setError(reason?.message || '任务回应加载失败');
    });
    return () => { alive = false; };
  }, [url]);

  const groups = useMemo(() => {
    const grouped = new Map<string, Reaction[]>();
    for (const row of rows) grouped.set(row.emoji, [...(grouped.get(row.emoji) || []), row]);
    return [...grouped.entries()].map(([emoji, actors]) => ({
      emoji, actors, mine: actors.some((row) => row.actor_type === 'member' && row.actor_id === userId),
    }));
  }, [rows, userId]);

  async function toggle(emoji: string, remove: boolean) {
    if (busyEmoji) return;
    setBusyEmoji(emoji);
    setError('');
    try {
      const response = await fetch(url, {
        method: remove ? 'DELETE' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ emoji }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || '任务回应更新失败');
      await refresh();
    } catch (reason: any) {
      setError(reason?.message || '任务回应更新失败');
    } finally {
      setBusyEmoji('');
    }
  }

  return <div className="task-reactions" aria-label="任务回应">
    {groups.map(({ emoji, actors, mine }) => <button key={emoji} type="button"
      className={`task-reaction${mine ? ' is-mine' : ''}`} aria-label={`${emoji} ${actors.length}`}
      aria-pressed={mine} title={actors.map((actor) => actor.actor_id).join(', ')} disabled={!!busyEmoji}
      onClick={() => void toggle(emoji, mine)}>
      <span aria-hidden="true">{emoji}</span><span>{actors.length}</span>
    </button>)}
    <details className="task-reaction-picker">
      <summary aria-label="添加任务回应" title="回应">＋</summary>
      <div role="group" aria-label="选择任务回应表情">
        {QUICK_REACTIONS.map((emoji) => <button key={emoji} type="button" aria-label={`添加任务回应 ${emoji}`}
          disabled={!!busyEmoji} onClick={() => void toggle(emoji, false)}>{emoji}</button>)}
      </div>
    </details>
    {error && <span className="task-reaction-error" role="alert">{error}</span>}
  </div>;
}
