import { useTranslation } from '../../language';
import { useEffect, useRef, useState } from 'react';
import { Download, FileText, Film, Music, Image as ImageIcon } from 'lucide-react';
import type { GroupAttachment } from './types';

const imageTypes = new Set(['image/png', 'image/jpeg', 'image/gif', 'image/webp']);
function safeUrl(attachment: GroupAttachment, conversationId: number): string | null {
  if (attachment.conversation_id !== conversationId || attachment.status !== 'uploaded'
    || !/^[0-9a-f-]{36}$/.test(attachment.id)) return null;
  try {
    const url = new URL(attachment.download_url, window.location.origin);
    return url.origin === window.location.origin
      && url.pathname === `/api/chat/groups/${conversationId}/attachments/${attachment.id}`
      && /^\d+$/.test(url.searchParams.get('workspace_id') || '') ? url.href : null;
  } catch { return null; }
}
function MediaPreview({ kind, url, filename, onError }: {
  kind: 'audio' | 'video'; url: string; filename: string; onError: () => void;
}) {
  const media = useRef<HTMLMediaElement | null>(null);
  useEffect(() => {
    const player = media.current;
    // StrictMode replays effects on the same DOM node after cleanup.
    if (player && player.getAttribute('src') !== url) player.setAttribute('src', url);
    return () => {
      if (!player) return;
      // Capture this element before React detaches the ref. Clearing src + load
      // also aborts metadata/range requests when access or attachment state changes.
      if (!player.paused) player.pause();
      player.removeAttribute('src');
      if (player.networkState !== HTMLMediaElement.NETWORK_EMPTY) player.load();
    };
  }, [url]);
  const props = { ref: (node: HTMLMediaElement | null) => { media.current = node; },
    src: url, controls: true, preload: 'metadata', onError, className: 'group-media-preview',
    'aria-label': `${kind === 'audio' ? '音频' : '视频'}播放：${filename}` };
  return kind === 'audio' ? <audio {...props} /> : <video {...props} playsInline />;
}
function FileCard({ attachment, conversationId }: { attachment: GroupAttachment; conversationId: number }) {
  const uiText = useTranslation();
  const [previewFailed, setPreviewFailed] = useState(false);
  const [failedMediaUrl, setFailedMediaUrl] = useState<string | null>(null);
  const url = safeUrl(attachment, conversationId);
  const picture = imageTypes.has(attachment.content_type);
  const mediaKind = attachment.content_type.startsWith('audio/') ? 'audio'
    : attachment.content_type.startsWith('video/') ? 'video' : null;
  const Icon = picture ? ImageIcon : attachment.content_type.startsWith('audio/') ? Music
    : attachment.content_type.startsWith('video/') ? Film : FileText;
  const size = attachment.size_bytes >= 1024 * 1024 ? `${(attachment.size_bytes / 1024 / 1024).toFixed(1)} MiB`
    : `${Math.max(1, Math.ceil(attachment.size_bytes / 1024))} KiB`;
  return <div className="group-attachment-card">
    {url && picture && !previewFailed && <img className="group-image-preview" src={url} loading="lazy"
      alt={`图片预览：${attachment.filename}`} onError={() => setPreviewFailed(true)} />}
    {url && mediaKind && failedMediaUrl !== url && <MediaPreview key={`${mediaKind}:${url}`}
      kind={mediaKind} url={url} filename={attachment.filename} onError={() => setFailedMediaUrl(url)} />}
    <div className="group-attachment-info"><Icon size={20} aria-hidden="true" />
      <span><strong>{attachment.filename}</strong><small className="group-muted">{size}
        {previewFailed && attachment.status !== 'deleted' ? ' · 预览不可用，可尝试下载' : ''}</small>
        {attachment.status !== 'deleted' && attachment.content_type.startsWith('audio/') &&
          <small className="group-muted">音频未转写</small>}
        {attachment.status !== 'deleted' && mediaKind === 'video' && <small className="group-muted">视频未分析</small>}
        {url && failedMediaUrl === url && <small role="status" className="group-muted">播放不可用，可尝试下载</small>}
        {attachment.status === 'deleted' && <small role="status" className="group-muted">已删除</small>}</span>
      {url ? <a className="btn btn-ghost btn-sm" href={url} download={attachment.filename}
        aria-label={`下载 ${attachment.filename}`}><Download size={16} /> {uiText('下载', 'Download')}</a>
        : attachment.status !== 'deleted' && <span className="group-muted">附件不可用</span>}
    </div>
  </div>;
}
export default function GroupAttachments({ attachments, conversationId }: {
  attachments: GroupAttachment[]; conversationId: number;
}) {
  return <div className="group-attachments" aria-label="消息附件">{attachments.map(attachment =>
    <FileCard key={attachment.id} attachment={attachment} conversationId={conversationId} />)}</div>;
}
