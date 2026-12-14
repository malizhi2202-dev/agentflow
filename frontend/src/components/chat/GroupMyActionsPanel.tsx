import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { AtSign, BellRing, CheckCircle2, ExternalLink, Inbox, RefreshCw } from 'lucide-react';
import { groupRequest } from '../../stores/chat';
import type { GroupConversation } from './types';

interface GroupActionItem {
  id: string;
  kind: 'mention' | 'mention_all' | 'request';
  request_id?: number;
  message_id: number;
  sender_user_id?: string | null;
  agent_id?: number | null;
  status?: string;
  work_item_id?: number | null;
  unread: boolean;
  title: string;
  excerpt: string;
  created_at: string | null;
}

interface MyActionsPayload {
  items: GroupActionItem[];
  counts: {
    mentions: number;
    requests: number;
    unread_mentions?: number;
    total: number;
  };
}

export default function GroupMyActionsPanel({
  group,
  onLocate,
}: {
  group: GroupConversation;
  onLocate: (messageId: number) => void;
}) {
  const uiText = useTranslation();
  const [data, setData] = useState<MyActionsPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await groupRequest<MyActionsPayload>(`/api/chat/groups/${group.id}/my-actions?workspace_id=${group.workspace_id}`);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取待我处理事项失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [group.id, group.workspace_id]);

  return (
    <div style={{ padding: 16, overflowY: 'auto', flex: 1 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
        <strong style={{ fontSize: 14, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <Inbox size={16} /> 待我处理
        </strong>
        {data && (
          <>
            <span className="chip info">@提及 {data.counts?.mentions ?? 0}</span>
            <span className="chip warn">待确认请求 {data.counts?.requests ?? 0}</span>
          </>
        )}
        <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 'auto' }} onClick={() => void load()} disabled={loading}>
          <RefreshCw size={13} /> {uiText('刷新', 'Refresh')}
        </button>
      </div>

      {loading && !data ? (
        <p role="status" className="group-muted">正在加载与你相关的提及和协作请求…</p>
      ) : error ? (
        <div role="alert" className="group-error">
          {error}
          <button type="button" className="btn btn-sm" style={{ marginLeft: 8 }} onClick={() => void load()}>{uiText('重试', 'Retry')}</button>
        </div>
      ) : !data || !Array.isArray(data.items) || data.items.length === 0 ? (
        <div className="group-chat-empty" style={{ padding: '32px 16px' }}>
          <CheckCircle2 size={28} color="var(--success, #15803d)" />
          <h3>{uiText('当前没有待你处理的群事项', 'No group items need your attention')}</h3>
          <p className="group-muted">群成员 @提及你或发起需确认的协作请求时，会自动汇总到这里。</p>
        </div>
      ) : (
        <div style={{ display: 'grid', gap: 8 }}>
          {data.items.map((item) => (
            <article
              key={item.id}
              style={{
                border: '1px solid var(--border)',
                borderRadius: 10,
                padding: '10px 12px',
                background: 'var(--bg-surface, #ffffff)',
                display: 'flex',
                alignItems: 'flex-start',
                gap: 10,
              }}
            >
              <span className={`chip ${item.kind === 'request' ? 'warn' : item.unread ? 'info' : ''}`} style={{ flexShrink: 0 }}>
                {item.kind === 'request' ? <BellRing size={12} /> : <AtSign size={12} />} {item.title}
              </span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <p className="card-clamp-2" style={{ margin: 0, fontSize: 12.5, color: 'var(--text-primary)' }}>
                  {item.excerpt || '点击定位查看完整上下文'}
                </p>
                {item.created_at && (
                  <small className="group-muted" style={{ fontSize: 11 }}>
                    {new Date(item.created_at).toLocaleString('zh-CN', { dateStyle: 'short', timeStyle: 'short' })}
                    {item.unread ? ' · 未读' : ''}
                  </small>
                )}
              </div>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onLocate(item.message_id)}
                aria-label={`定位到消息 ${item.message_id}`}
              >
                <ExternalLink size={12} /> 定位消息
              </button>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
