import { useTranslation } from '../language';
import { useState, type FormEvent } from 'react';
import './feedback-dialog.css';

interface FeedbackDialogProps {
  workspaceId: number | null;
  onClose: () => void;
}

export default function FeedbackDialog({ workspaceId, onClose }: FeedbackDialogProps) {
  const uiText = useTranslation();
  const [message, setMessage] = useState('');
  const [kind, setKind] = useState('general');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!message.trim() || pending) return;
    setPending(true);
    setError('');
    try {
      const response = await fetch('/api/feedback', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: message.trim(),
          kind,
          workspace_id: workspaceId == null ? undefined : String(workspaceId),
          // Keep query strings and fragments out of feedback metadata.
          url: `${window.location.origin}${window.location.pathname}`,
        }),
      });
      if (!response.ok) {
        setError(response.status === 429 ? '提交太频繁，请稍后再试。' : '反馈提交失败，请检查登录状态后重试。');
        return;
      }
      setMessage('');
      setSubmitted(true);
    } catch {
      setError('网络暂不可用，反馈内容仍保留在输入框中。');
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="feedback-dialog-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section className="feedback-dialog" role="dialog" aria-modal="true" aria-labelledby="feedback-title">
        <header className="feedback-dialog__header">
          <div>
            <h2 id="feedback-title">{uiText('产品反馈', 'Product feedback')}</h2>
            <p>告诉我们哪里需要改进。提交后会关联你的账号以便跟进。</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('关闭', 'Close')} onClick={onClose}>×</button>
        </header>
        {submitted ? (
          <div className="feedback-dialog__success" role="status">
            <strong>已收到反馈</strong>
            <span>感谢你的反馈。</span>
            <button type="button" className="btn btn-primary" onClick={onClose}>{uiText('完成', 'Done')}</button>
          </div>
        ) : (
          <form onSubmit={submit}>
            <label className="feedback-dialog__field">
              <span>{uiText('反馈类型', 'Feedback type')}</span>
              <select aria-label={uiText('反馈类型', 'Feedback type')} value={kind} onChange={(event) => setKind(event.target.value)}>
                <option value="bug">问题反馈</option>
                <option value="feature">功能建议</option>
                <option value="general">其他</option>
                <option value="praise">表扬</option>
              </select>
            </label>
            <label className="feedback-dialog__field">
              <span>{uiText('反馈内容', 'Feedback')}</span>
              <textarea aria-label={uiText('反馈内容', 'Feedback')} value={message} maxLength={10000} rows={6}
                placeholder="请描述遇到的问题或你的建议…"
                onChange={(event) => setMessage(event.target.value)} required />
              <small>{message.length}/10000 · 当前页面路径会随反馈提交，不包含查询参数。</small>
            </label>
            {error && <p className="feedback-dialog__error" role="alert">{error}</p>}
            <footer className="feedback-dialog__actions">
              <button type="button" className="btn btn-ghost" onClick={onClose}>{uiText('取消', 'Cancel')}</button>
              <button type="submit" className="btn btn-primary" disabled={pending || !message.trim()}>
                {pending ? uiText('正在提交…', 'Submitting…') : '提交反馈'}
              </button>
            </footer>
          </form>
        )}
      </section>
    </div>
  );
}
