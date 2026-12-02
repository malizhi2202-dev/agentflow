import { useState } from 'react';

export type CommentReactionGroup = {
  emoji: string;
  count: number;
  reacted_by_me: boolean;
  actors: string[];
};

const QUICK_REACTIONS = ['👍', '❤️', '🎉', '👀', '🚀'];

export default function CommentReactions({ taskId, commentId, reactions, onChanged }: {
  taskId: number;
  commentId: number;
  reactions: CommentReactionGroup[];
  onChanged: () => void;
}) {
  const [busyEmoji, setBusyEmoji] = useState('');
  const [error, setError] = useState('');

  async function toggle(emoji: string, remove: boolean) {
    if (busyEmoji) return;
    setBusyEmoji(emoji);
    setError('');
    try {
      const response = await fetch(`/api/tasks/${taskId}/comments/${commentId}/reactions`, {
        method: remove ? 'DELETE' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ emoji }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || '回应更新失败');
      onChanged();
    } catch (reason: any) {
      setError(reason?.message || '回应更新失败');
    } finally {
      setBusyEmoji('');
    }
  }

  return <div className="task-comment-reactions" aria-label="评论回应">
    {reactions.map((reaction) => <button key={reaction.emoji} type="button"
      className={`task-comment-reaction${reaction.reacted_by_me ? ' is-mine' : ''}`}
      aria-label={`${reaction.emoji} ${reaction.count}`} aria-pressed={reaction.reacted_by_me}
      disabled={!!busyEmoji} onClick={() => void toggle(reaction.emoji, reaction.reacted_by_me)}>
      <span aria-hidden="true">{reaction.emoji}</span><span>{reaction.count}</span>
    </button>)}
    <details className="task-comment-reaction-picker">
      <summary aria-label="添加评论回应" title="回应">＋</summary>
      <div role="group" aria-label="选择回应表情">
        {QUICK_REACTIONS.map((emoji) => <button key={emoji} type="button" aria-label={`添加回应 ${emoji}`}
          disabled={!!busyEmoji} onClick={() => void toggle(emoji, false)}>{emoji}</button>)}
      </div>
    </details>
    {error && <span className="task-comment-reaction-error" role="alert">{error}</span>}
  </div>;
}
