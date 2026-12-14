import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { ArrowUp, Clock3, ListTodo, Trash2 } from 'lucide-react';
import Pagination from '../ui/Pagination';
import type { Message } from './types';

type PendingRun = {
  run_id: number;
  conversation_id: number;
  status: 'queued' | 'running' | string;
  created_at?: string | null;
};

type PendingPage = { items: PendingRun[]; total: number };
type SessionQueue = {
  head: null | {
    run_id: number;
    status: string;
    stop_requested?: boolean;
    wait_reason?: string | null;
    user_message_id: number;
    content: string;
  };
  queued: Array<{ run_id: number; status: string; user_message_id: number; content: string; created_at?: string | null }>;
  total: number;
};

const statusText = (status: string) => status === 'running' ? '运行中' : '排队中';
const waitReasonText: Record<string, string> = {
  runtime_disabled: '运行时已关闭',
  runtime_offline: '等待运行时上线',
  queued: '等待执行',
};

/** 当前会话专属队列快照。正文只补充尚未出现在本地 transcript 中的输入。 */
export function ConversationPendingRuns({
  conversationId,
  messages,
  refreshKey,
}: {
  conversationId: number;
  messages: Message[];
  refreshKey: string | number;
}) {
  const uiText = useTranslation();
  const [snapshot, setSnapshot] = useState<SessionQueue | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [prioritizing, setPrioritizing] = useState<number | null>(null);
  const [clearing, setClearing] = useState(false);
  const [localRefresh, setLocalRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    fetch(`/api/chat/conversations/${conversationId}/pending-runs`)
      .then(async (response) => {
        if (response.ok === false) throw new Error(`读取会话队列失败 (${response.status})`);
        return response.json() as Promise<SessionQueue>;
      })
      .then((data) => { if (active) { setSnapshot(data); setError(null); } })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : '读取会话队列失败'); });
    return () => { active = false; };
  }, [conversationId, refreshKey, localRefresh]);

  const prioritize = async (runId: number) => {
    setPrioritizing(runId);
    setActionError(null);
    try {
      const response = await fetch(`/api/chat/runs/${runId}/prioritize`, { method: 'POST' });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : `调整队列失败 (${response.status})`);
      }
      setLocalRefresh((value) => value + 1);
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : '调整队列失败');
    } finally {
      setPrioritizing(null);
    }
  };

  const clearFollowups = async () => {
    if (!window.confirm(`清空 ${snapshot?.queued.length || 0} 条后续消息？队首会保留。`)) return;
    setClearing(true);
    setActionError(null);
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/pending-runs`, { method: 'DELETE' });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : `清空队列失败 (${response.status})`);
      }
      setLocalRefresh((value) => value + 1);
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : '清空队列失败');
    } finally {
      setClearing(false);
    }
  };

  if (error) return <div className="page-note" role="status">{error}</div>;
  if (!snapshot?.head) return null;

  const visibleIds = new Set(messages.map((message) => message.id));
  const notInTranscript = [
    { run_id: snapshot.head.run_id, user_message_id: snapshot.head.user_message_id,
      content: snapshot.head.content, status: snapshot.head.status },
  ].filter((run) => !run.user_message_id || !visibleIds.has(run.user_message_id));

  return (
    <section className="panel" aria-label="当前会话队列" style={{ padding: '8px 12px' }}>
      <div className="toolbar" style={{ gap: 8 }}>
        <Clock3 size={14} aria-hidden="true" />
        <strong style={{ fontSize: 12 }}>本会话待处理</strong>
        <span className="chip warn">队首 · {statusText(snapshot.head.status)}</span>
        {snapshot.head.wait_reason && <span className="page-note">{waitReasonText[snapshot.head.wait_reason] || snapshot.head.wait_reason}</span>}
        {snapshot.total > 1 && <span className="chip">后续 {snapshot.total - 1} {uiText('条', 'records')}</span>}
        {snapshot.queued.length > 0 && (
          <button className="btn btn-sm" type="button" disabled={clearing || prioritizing !== null}
            onClick={() => void clearFollowups()}>
            <Trash2 size={13} aria-hidden="true" />
            {clearing ? '清理中…' : `清空后续 (${snapshot.queued.length})`}
          </button>
        )}
      </div>
      {notInTranscript.length > 0 && (
        <ul style={{ margin: '6px 0 0', paddingLeft: 28, color: 'var(--text-secondary)', fontSize: 11 }}>
          {notInTranscript.map((run) => (
            <li key={run.run_id}>{uiText('运行 #', 'Run #')}{run.run_id} · {statusText(run.status)}{run.content ? ` · ${run.content}` : ''}</li>
          ))}
        </ul>
      )}
      {snapshot.queued.length > 0 && (
        <ul aria-label="待执行消息" style={{ listStyle: 'none', margin: '8px 0 0', padding: 0, display: 'grid', gap: 6 }}>
          {snapshot.queued.map((run) => (
            <li key={run.run_id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
              <span className="chip warn">{uiText('排队中', 'Queued')}</span>
              <span className="grow">{run.content || `运行 #${run.run_id}`}</span>
              {snapshot.head?.status === 'running' && !snapshot.head.stop_requested && (
                <button className="btn btn-sm" type="button" disabled={prioritizing !== null}
                  onClick={() => void prioritize(run.run_id)} aria-label={`优先执行运行 #${run.run_id}`}>
                  <ArrowUp size={13} aria-hidden="true" />
                  {prioritizing === run.run_id ? uiText('处理中…', 'Processing…') : '下一条执行'}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {actionError && <div role="alert" className="page-note">{actionError}</div>}
    </section>
  );
}

/** 工作区级待处理摘要。API 投影不含消息正文，列表使用服务端分页。 */
export default function ChatPendingRuns({
  scopeKey,
  refreshKey,
}: {
  scopeKey: string;
  refreshKey?: string | number;
}) {
  const uiText = useTranslation();
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<PendingPage>({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const pageSize = 20;

  useEffect(() => { setPage(1); }, [scopeKey]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    fetch(`/api/chat/pending-runs?offset=${(page - 1) * pageSize}&limit=${pageSize}`)
      .then(async (response) => {
        if (response.ok === false) throw new Error(`读取待处理清单失败 (${response.status})`);
        return response.json() as Promise<PendingPage>;
      })
      .then((data) => { if (active) {
        setResult({ items: Array.isArray(data?.items) ? data.items : [], total: Number(data?.total) || 0 });
        setError(null);
      } })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : '读取待处理清单失败'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [scopeKey, page, refreshKey]);

  const pageCount = Math.max(1, Math.ceil(result.total / pageSize));
  return (
    <section className="panel" aria-label="待处理对话运行" style={{ padding: 12 }}>
      <div className="toolbar" style={{ marginBottom: 8 }}>
        <ListTodo size={16} aria-hidden="true" />
        <strong>待处理对话</strong>
        <span className="chip">{result.total}</span>
        <span className="grow" />
        {loading && <span className="page-note">{uiText('刷新中…', 'Refreshing…')}</span>}
      </div>
      {error ? <div role="alert" className="page-note">{error}</div> : result.items.length === 0 && !loading ? (
        <div className="page-note">当前没有待处理的对话运行</div>
      ) : (
        <>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 5 }}>
            {result.items.map((run) => (
              <li key={run.run_id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
                <span className={`chip ${run.status === 'running' ? 'ok' : 'warn'}`}>{statusText(run.status)}</span>
                <span>{uiText('运行 #', 'Run #')}{run.run_id}</span>
                <span className="page-note">{uiText('会话 #', 'Session #')}{run.conversation_id}</span>
                {run.created_at && <time className="page-note" dateTime={run.created_at}>{run.created_at.slice(0, 16).replace('T', ' ')}</time>}
              </li>
            ))}
          </ul>
          <Pagination page={page} pageCount={pageCount} total={result.total} pageSize={pageSize} onPageChange={setPage} />
        </>
      )}
    </section>
  );
}
