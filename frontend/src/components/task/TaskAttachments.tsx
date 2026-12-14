import { useTranslation } from '../../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Paperclip, Trash2, Upload } from 'lucide-react';

type Attachment = {
  id: string;
  task_id: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  uploader_id: string;
  can_delete?: boolean;
  created_at: string | null;
  download_url: string;
};

type Props = { taskId: number; userId?: string; isAdmin: boolean };

const formatBytes = (bytes: number) => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

export default function TaskAttachments({ taskId, userId, isAdmin }: Props) {
  const uiText = useTranslation();
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch(`/api/tasks/${taskId}/attachments`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '附件读取失败');
      setAttachments(Array.isArray(data.attachments) ? data.attachments : []);
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '附件读取失败');
    } finally {
      setLoading(false);
    }
  }, [taskId]);

  useEffect(() => { void refresh(); }, [refresh]);

  const uploadFiles = async (files: FileList | null) => {
    if (!files?.length || busy) return;
    setBusy(true);
    setError('');
    try {
      for (const file of Array.from(files)) {
        const form = new FormData();
        form.append('file', file);
        const response = await fetch(`/api/tasks/${taskId}/attachments`, { method: 'POST', body: form });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || `${file.name} 上传失败`);
      }
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '附件上传失败');
      await refresh();
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  const deleteAttachment = async (attachment: Attachment) => {
    if (busy || !window.confirm(`删除附件“${attachment.filename}”？`)) return;
    setBusy(true);
    setError('');
    try {
      const response = await fetch(`/api/tasks/${taskId}/attachments/${attachment.id}`, { method: 'DELETE' });
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || '附件删除失败');
      }
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '附件删除失败');
    } finally {
      setBusy(false);
    }
  };

  return <section className="task-detail-section task-attachments" aria-labelledby="task-attachments-heading">
    <div className="task-detail-section-heading">
      <div><h2 id="task-attachments-heading">{uiText('任务附件', 'Task attachments')}</h2><p>文件只对当前有权查看任务的人开放</p></div>
      <div className="task-detail-heading-actions">
        <span className="task-run-count">{attachments.length}</span>
        <label className="btn btn-sm task-attachment-upload" aria-label={uiText('添加附件', 'Attach file')}>
          <Upload size={13} />{busy ? uiText('处理中…', 'Processing…') : uiText('添加附件', 'Attach file')}
          <input ref={inputRef} aria-label="选择任务附件" type="file" multiple disabled={busy}
            onChange={(event) => void uploadFiles(event.currentTarget.files)} />
        </label>
      </div>
    </div>
    {error && <p className="task-attachment-error" role="alert">{error}</p>}
    {loading ? <p className="task-detail-inline-state">正在读取附件…</p>
      : attachments.length ? <ul className="task-attachment-list">
        {attachments.map((attachment) => <li className="task-attachment-row" key={attachment.id}>
          <Paperclip size={15} aria-hidden="true" />
          <a href={attachment.download_url} className="task-attachment-link">{attachment.filename}</a>
          <span className="task-attachment-size">{formatBytes(attachment.size_bytes)}</span>
          {(attachment.can_delete ?? (isAdmin || attachment.uploader_id === userId)) && <button type="button" className="task-attachment-delete"
            aria-label={`删除附件 ${attachment.filename}`} disabled={busy}
            onClick={() => void deleteAttachment(attachment)}><Trash2 size={14} /></button>}
        </li>)}
      </ul> : <p className="task-detail-inline-state">还没有附件</p>}
    <small className="task-attachment-limit">单个文件最大 100 MB。</small>
  </section>;
}
