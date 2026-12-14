import { useTranslation } from '../../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Files, RefreshCw } from 'lucide-react';
import { GroupRequestError, groupRequest } from '../../stores/chat';
import { useAuth } from '../../stores/auth';
import GroupAttachments from './GroupAttachments';
import './GroupDecisions.css';
import type { GroupConversation, GroupMember, GroupMessage } from './types';

interface Decision { id: number; conversation_id: number; source_message_id: number; source_attachment_id: string | null;
  created_by_user_id: string; confirmed_by_user_id: string; content: string; status: 'active' | 'invalidated' | 'revoked'; revision: number; created_at: string; updated_at: string }
interface Pending { kind: 'create' | 'modify' | 'revoke'; id?: number; payload: { operation_id: string; revision?: number; content?: string; source_message_id?: number; source_attachment_id?: string | null } }
interface Props { group: GroupConversation; messages: GroupMessage[]; members: GroupMember[]; onLocate: (id: number) => void }
const STORAGE = 'agentflow:group-decision:';
function purgeOtherAccounts(userId?: string) {
  try { for (const key of Object.keys(sessionStorage)) if (key.startsWith(STORAGE) && (!userId || !key.startsWith(`${STORAGE}${encodeURIComponent(userId)}:`))) sessionStorage.removeItem(key); } catch { /* No operation is sent unless storage can persist its key. */ }
}
useAuth.subscribe((state, previous) => { if (state.currentUser?.id !== previous.currentUser?.id) purgeOtherAccounts(state.currentUser?.id); });
function readPending(key: string): Pending | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || 'null');
    if (value && ['create', 'modify', 'revoke'].includes(value.kind) && typeof value.payload?.operation_id === 'string'
        && /^[A-Za-z0-9_-]{1,64}$/.test(value.payload.operation_id)
        && (value.kind === 'create' ? Number.isInteger(value.payload.source_message_id)
          : Number.isInteger(value.id) && Number.isInteger(value.payload.revision))) return value;
  } catch { /* Ignore malformed storage. */ }
  return null;
}
export default function GroupDecisions(props: Props) {
  const userId = useAuth(state => state.currentUser?.id);
  const member = props.members.find(row => row.member_kind === 'user' && row.user_id === userId && !row.left_at);
  const canManage = !!member && ['owner', 'admin'].includes(member.role);
  return <DecisionPanel key={`${userId}:${props.group.workspace_id}:${props.group.id}:${member?.membership_version}:${member?.role}`}
    {...props} userId={userId} canManage={canManage} />;
}
function DecisionPanel({ group, messages, onLocate, userId, canManage }: Props & { userId?: string; canManage: boolean }) {
  const uiText = useTranslation();
  const storageKey = `${STORAGE}${encodeURIComponent(userId || '')}:${group.workspace_id}:${group.id}`;
  const [items, setItems] = useState<Decision[]>([]);
  const [pending, setPending] = useState<Pending | null>(() => readPending(storageKey));
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [editor, setEditor] = useState<'create' | Decision | null>(null);
  const [revoke, setRevoke] = useState<Decision | null>(null);
  const [discard, setDiscard] = useState(false);
  const [sourceId, setSourceId] = useState('');
  const [attachmentId, setAttachmentId] = useState('');
  const [content, setContent] = useState('');
  const [before, setBefore] = useState<number | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const generation = useRef(0), lifetime = useRef(0);
  const base = `/api/chat/groups/${group.id}/decisions`;
  const source = messages.find(row => row.id === Number(sourceId));
  const refresh = useCallback(async () => {
    if (busyRef.current) return;
    const current = ++generation.current;
    try {
      const result = await groupRequest<{ items: Decision[]; next_before_id: number | null }>(`${base}?include_inactive=true${before ? `&before_id=${before}` : ''}`);
      if (!Array.isArray(result.items)) throw new Error();
      if (current !== generation.current) return;
      setItems(previous => result.items.map(row => { const old = previous.find(item => item.id === row.id); return old && old.revision > row.revision ? old : row; }));
      setNext(result.next_before_id); setError('');
    } catch {
      if (current !== generation.current) return;
      setItems([]); setEditor(null); setRevoke(null); setError('群决定加载失败，请刷新后重试');
    } finally { if (current === generation.current) setLoading(false); }
  }, [base, before]);
  useEffect(() => {
    ++lifetime.current; purgeOtherAccounts(userId); void refresh();
    const timer = setInterval(() => { void refresh(); }, 5000);
    return () => { ++lifetime.current; ++generation.current; clearInterval(timer); };
  }, [refresh, userId]);
  const clearPending = () => { sessionStorage.removeItem(storageKey); setPending(null); setDiscard(false); };
  const submit = async (operation: Pending) => {
    if (!canManage || busyRef.current) return;
    try { sessionStorage.setItem(storageKey, JSON.stringify(operation)); }
    catch { setError('浏览器无法保存重试标识，操作尚未发送；请启用会话存储后重试'); return; }
    busyRef.current = true; setBusy(true); setPending(operation); setEditor(null); setRevoke(null); setError(''); setNotice('');
    ++generation.current; const active = lifetime.current;
    try {
      const updated = await groupRequest<Decision>(`${base}${operation.kind === 'create' ? '' : `/${operation.id}`}`, {
        method: operation.kind === 'create' ? 'POST' : operation.kind === 'modify' ? 'PATCH' : 'DELETE',
        body: JSON.stringify(operation.payload), signal: AbortSignal.timeout(15000),
      });
      if (active !== lifetime.current) return;
      setItems(previous => [updated, ...previous.filter(row => row.id !== updated.id)]); clearPending(); setNotice('决定操作已保存');
    } catch (failure) {
      if (active !== lifetime.current) return;
      const status = failure instanceof GroupRequestError ? failure.status : 0;
      if ([401, 403, 404].includes(status)) { clearPending(); setItems([]); setError('当前权限或来源已变化，请刷新检查'); }
      else if (status === 409) { clearPending(); setNotice('决定已变化，请查看最新记录后重新编辑或确认'); }
      else if (status >= 400 && status < 500) { clearPending(); setNotice('决定操作未被接受，请检查来源、附件和正文后重新确认'); }
      else setNotice('结果未确认。请重试同一操作，服务端会检查原操作编号，避免重复创建。');
    } finally {
      busyRef.current = false;
      if (active === lifetime.current) { setBusy(false); void refresh(); }
    }
  };
  const save = () => {
    if (!editor || pending || !content.trim() || content.trim().length > 4096) return;
    const operation_id = crypto.randomUUID();
    if (editor === 'create') {
      if (!source || (source.attachments?.length && !source.attachments.some(file => file.id === attachmentId && file.status === 'uploaded'))) return;
      void submit({ kind: 'create', payload: { source_message_id: source.id, content: content.trim(), operation_id,
        ...(attachmentId ? { source_attachment_id: attachmentId } : {}) } });
    } else void submit({ kind: 'modify', id: editor.id, payload: { revision: editor.revision, content: content.trim(), operation_id } });
  };
  const openEditor = (item: 'create' | Decision) => { setEditor(item); setRevoke(null); setContent(item === 'create' ? '' : item.content); setSourceId(item === 'create' ? '' : String(item.source_message_id)); setAttachmentId(item === 'create' ? '' : item.source_attachment_id || ''); };
  return <section className="group-work-panel group-decisions" aria-label="群资料与决定" aria-busy={loading}>
    <div className="group-section-heading"><div><h3><Files size={18} /> {uiText('群决定', 'Group decisions')}</h3><p className="group-muted">群主或管理员明确确认；保留来源、确认人与历史状态。</p></div>
      <div className="group-work-actions"><button className="btn btn-ghost btn-sm" onClick={() => void refresh()}><RefreshCw size={14} /> 刷新决定</button>
        {canManage && !pending && !loading && !error && <button className="btn btn-primary btn-sm" onClick={() => openEditor('create')}>确认群决定</button>}</div></div>
    {loading && <p role="status">正在加载群决定…</p>}{error && <p role="alert" className="group-error">{error}</p>}{notice && <p role="status">{notice}</p>}
    {pending && <div className="group-work-card"><h4>{busy ? '正在提交决定操作…' : '有一项结果待确认的决定操作'}</h4>
      <p className="group-muted">{pending.kind === 'create' ? '创建决定' : pending.kind === 'modify' ? '修改决定' : '撤销决定'} · {pending.payload.content || `决定 #${pending.id}`}</p>
      {canManage && !busy && <div className="group-work-actions"><button className="btn btn-primary btn-sm" onClick={() => void submit(pending)}>重试同一决定操作</button><button className="btn btn-ghost btn-sm" onClick={() => setDiscard(true)}>放弃待确认操作</button></div>}
      {discard && !busy && <div><p>原操作可能已经提交。放弃后重新创建可能产生重复记录，请先检查群决定。</p><button className="btn btn-secondary btn-sm" onClick={clearPending}>确认放弃重试</button><button className="btn btn-ghost btn-sm" onClick={() => setDiscard(false)}>保留重试</button></div>}
    </div>}
    {editor && canManage && !pending && <form className="group-work-card" aria-label="决定编辑" onSubmit={event => { event.preventDefault(); save(); }}>
      {editor === 'create' ? <><label className="group-field">决定来源消息<select aria-label="决定来源消息" value={sourceId} onChange={event => { setSourceId(event.target.value); setAttachmentId(''); }}>
        <option value="">选择已加载的群消息</option>{messages.filter(row => row.status === 'done' && ['user', 'agent'].includes(row.role)).map(row => <option key={row.id} value={row.id}>#{row.id} · {row.sender_user_id || `Agent #${row.agent_id}`} · {(row.content || row.attachments?.map(file => file.filename).join('、') || '附件').slice(0, 60)}</option>)}
      </select></label><p className="group-muted">更早来源可先回群聊加载历史消息。</p>
        {!!source?.attachments?.length && <label className="group-field">决定来源附件<select aria-label="决定来源附件" value={attachmentId} onChange={event => setAttachmentId(event.target.value)}><option value="">请选择确切附件</option>{source.attachments.map(file => <option key={file.id} value={file.id} disabled={file.status !== 'uploaded'}>{file.filename}{file.status === 'deleted' ? '（已删除）' : ''}</option>)}</select></label>}
      </> : <p className="group-muted">修改正文保留原来源消息 #{editor.source_message_id}，不会更换来源。</p>}
      {source && <blockquote>{source.content || '附件消息'}</blockquote>}
      <label className="group-field">决定正文<textarea aria-label="决定正文" value={content} maxLength={4096} rows={4} onChange={event => setContent(event.target.value)} /></label>
      <div className="group-work-actions"><button className="btn btn-primary btn-sm" type="submit" disabled={!content.trim() || (editor === 'create' && (!source || (!!source.attachments?.length && !source.attachments.some(file => file.id === attachmentId && file.status === 'uploaded'))))}>确认保存决定</button>
      <button className="btn btn-ghost btn-sm" type="button" onClick={() => setEditor(null)}>{uiText('取消编辑', 'Cancel edit')}</button></div>
    </form>}
    {!loading && !error && items.length === 0 && <p className="group-muted">暂无群决定。明确确认后会记录在这里。</p>}
    <div className="group-work-list">{items.map(item => {
      const original = messages.find(row => row.id === item.source_message_id);
      const file = original?.attachments?.find(row => row.id === item.source_attachment_id);
      const invalid = item.status === 'invalidated' || (!!file && file.status === 'deleted');
      return <article className="group-work-card" key={item.id}>
        <div className="group-work-card-head"><strong>决定 #{item.id}</strong><span className={`chip ${item.status === 'active' && !invalid ? 'ok' : 'warn'}`}>{item.status === 'revoked' ? '已撤销 · 历史记录' : invalid ? '来源或确认资格已失效' : '当前有效'}</span></div>
        <p style={{ whiteSpace: 'pre-wrap' }}>{item.content}</p><p className="group-muted">确认人 {item.confirmed_by_user_id} · 修订 {item.revision}</p>
        <p className="group-muted">来源消息 #{item.source_message_id}{item.source_attachment_id ? ` · 附件 ${file?.filename || item.source_attachment_id}` : ''}</p>
        {original && <blockquote>{original.content || '附件消息'}</blockquote>}
        {file && item.status === 'active' && !invalid && <GroupAttachments attachments={[file]} conversationId={group.id} />}
        {(invalid || item.status === 'revoked') && item.source_attachment_id && <p className="group-muted">附件仅保留来源记录；当前决定不再提供预览或下载。</p>}
        <div className="group-work-actions"><button className="btn btn-ghost btn-sm" onClick={() => onLocate(item.source_message_id)}>查看来源消息</button>
          {canManage && !pending && !error && item.status === 'active' && !invalid && <button className="btn btn-ghost btn-sm" onClick={() => openEditor(item)}>编辑决定</button>}
          {canManage && !pending && !error && item.status !== 'revoked' && <button className="btn btn-ghost btn-sm" onClick={() => { setRevoke(item); setEditor(null); }}>撤销决定</button>}</div>
        {revoke?.id === item.id && !pending && <div className="group-work-cancel"><p>撤销后保留历史记录，不会删除原消息或附件。</p><button className="btn btn-secondary btn-sm" onClick={() => void submit({ kind: 'revoke', id: revoke.id, payload: { revision: revoke.revision, operation_id: crypto.randomUUID() } })}>确认撤销决定</button><button className="btn btn-ghost btn-sm" onClick={() => setRevoke(null)}>保留决定</button></div>}
      </article>;
    })}</div>
    <div className="group-work-actions">{next && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => { setLoading(true); setEditor(null); setBefore(next); }}>更早决定</button>}{before && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => { setLoading(true); setEditor(null); setBefore(null); }}>返回最新决定</button>}</div>
  </section>;
}
