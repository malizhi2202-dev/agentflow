import { useTranslation } from '../../language';
import { useEffect, useRef, useState } from 'react';
import { Bot, Users, MessageSquare, Briefcase, Files, Inbox, Trash2 } from 'lucide-react';
import { useGroupChat } from '../../stores/groupChat';
import { groupRequest, useChat } from '../../stores/chat';
import { subscribeGroupEvents, type GroupConnection } from '../../utils/groupChatEvents';
import VoiceCall from './VoiceCall';
import { Phone } from 'lucide-react';
import GroupComposer from './GroupComposer';
import GroupMembers from './GroupMembers';
import GroupWorkPanel from './GroupWorkPanel';
import GroupAttachments from './GroupAttachments';
import GroupDecisions from './GroupDecisions';
import GroupMyActionsPanel from './GroupMyActionsPanel';
import type { AgentLite, GroupConversation, GroupMessage } from './types';
import './group-chat.css';

export default function GroupChat({ group, userId, agents, onBack, onPrivate }: {
  onPrivate?: (key:string,call?:boolean)=>void;
  group: GroupConversation; userId: string; agents: (AgentLite & { owner_id?: string })[]; onBack: () => void;
}) {
  const uiText = useTranslation();
  const state = useGroupChat();
  const [inviteAgents,setInviteAgents]=useState(false);
  const [showMembers, setShowMembers] = useState(false);
  const [activeTab, setActiveTab] = useState<'chat' | 'work' | 'materials' | 'actions'>('chat');
  const [reply, setReply] = useState<GroupMessage | null>(null);
  const [connection, setConnection] = useState<GroupConnection>('connecting');
  const [atBottom, setAtBottom] = useState(true);
  const [foreground, setForeground] = useState(document.visibilityState !== 'hidden');
  const [deleting, setDeleting] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const savedScrollTop = useRef(0);
  const openMembers = () => { setInviteAgents(false);savedScrollTop.current = scroller.current?.scrollTop || 0; setShowMembers(true); };
  const locateWorkSource = async (messageId: number) => {
    setAtBottom(false);
    setActiveTab('chat');
    for (let page = 0; page < 20; page++) {
      const current = useGroupChat.getState();
      if (current.groupId !== group.id || current.messages.some(message => message.id === messageId)
          || !current.hasOlder || !current.historyCursor) break;
      const before = current.historyCursor;
      await current.loadOlder();
      if (useGroupChat.getState().historyCursor === before) break;
    }
    requestAnimationFrame(() => scroller.current?.querySelector(`#group-message-${messageId}`)?.scrollIntoView({ block: 'center' }));
  };
  const safeMessages = Array.isArray(state.messages) ? state.messages : [];
  const safeMembers = Array.isArray(state.members) ? state.members : [];
  const safePeople = Array.isArray(state.people) ? state.people : [];
  const latestId = safeMessages[safeMessages.length - 1]?.id || 0;
  const personName = (id: string | null) => safePeople.find(person => person.user_id === id)?.name || id || '未知作者';
  const agentName = (id?: number | null) => agents.find(agent => agent.id === id)?.name || (id ? `Agent #${id}` : '未标识 Agent');
  const author = (message: GroupMessage) => message.role === 'user' ? personName(message.sender_user_id)
    : message.role === 'agent' ? agentName(message.agent_id) : '系统';
  const messageSummary = (message: GroupMessage) => message.content || message.attachments?.map(file => file.filename).join('、') || '附件消息';
  const replyMessage = reply || (state.failedDraft?.reply_to_message_id
    ? safeMessages.find(message => message.id === state.failedDraft?.reply_to_message_id) : null);
  const mentionName = (id: number) => {
    const member = safeMembers.find(item => item.id === id);
    return member ? member.member_kind === 'user' ? personName(member.user_id) : agentName(member.agent_id) : `成员 #${id}`;
  };
  useEffect(() => { void useGroupChat.getState().open(group); return () => useGroupChat.getState().close(); }, [group.id, group.workspace_id]);
  const deleteGroup = async () => {
    if (deleting || !window.confirm(`删除群「${group.title}」？群聊将从列表移除，历史记录会保留。`)) return;
    setDeleting(true);
    try {
      await groupRequest(`/api/chat/groups/${group.id}`, { method: 'DELETE' });
      useChat.getState().forgetGroup(group.id);
      onBack();
    } catch (error) {
      window.alert(error instanceof Error ? error.message : '删除群失败');
    } finally { setDeleting(false); }
  };
  useEffect(() => { if (state.composerKey.startsWith('confirmed:')) setReply(null); }, [state.composerKey]);
  useEffect(() => { if (!showMembers && scroller.current && !atBottom) scroller.current.scrollTop = savedScrollTop.current; }, [showMembers]);
  useEffect(() => {
    const update = () => setForeground(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);
  useEffect(() => {
    const node = scroller.current;
    if (!node || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => { if (atBottom && !showMembers) node.scrollTop = node.scrollHeight; });
    observer.observe(node);
    return () => observer.disconnect();
  }, [atBottom, showMembers]);
  useEffect(() => {
    if (!state.ready || state.groupId !== group.id) return;
    const sync = () => useGroupChat.getState().sync();
    const stop = subscribeGroupEvents({ conversationId: group.id, workspaceId: group.workspace_id,
      sinceId: useGroupChat.getState().watermark, onEvent: event => {
        if (event.type === 'attachment.deleted') useGroupChat.getState().attachmentDeleted(event);
        void sync();
      }, onReconnect: () => useGroupChat.getState().sync(true), onState: setConnection });
    const timer = setInterval(() => { void sync(); }, 5000);
    return () => { stop(); clearInterval(timer); };
  }, [group.id, group.workspace_id, state.ready, state.groupId]);
  useEffect(() => {
    if (atBottom && !showMembers && scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight;
    if (state.ready && foreground && atBottom && !showMembers && activeTab === 'chat' && latestId)
      void state.markRead(latestId);
  }, [latestId, state.syncCursor, state.ready, foreground, atBottom, showMembers, activeTab, state.markRead]);

  if (showMembers) return <GroupMembers initialAgentInvite={inviteAgents} group={group} userId={userId} agents={agents}
    onChanged={() => { void useChat.getState().loadGroups(); }}
    onLeave={() => { useChat.getState().forgetGroup(group.id); onBack(); }}
    onBack={() => { setShowMembers(false); void state.sync(); }} backLabel="返回群聊" />;

  return <section className="group-chat panel" aria-label={uiText('群聊', 'Group chat')}>
    <header className="group-chat-heading"><div><h2>{group.title}</h2>
      <p className="group-muted">{safeMembers.filter(member => member.member_kind === 'user').length} 位人类 · {' '}
        {safeMembers.filter(member => member.member_kind === 'agent').length} 位 Agent · 群成员可见</p></div>
      <div className="group-member-actions">
        <VoiceCall name={group.title} scope={{group:group.id}} messages={safeMessages}
          disabled={!state.ready || state.groupId!==group.id} privateCall={key=>onPrivate?.(key,true)}
          targets={safeMembers.filter(m=>m.member_kind==='agent'&&m.agent_id).map(m=>({
            id:m.id,agentId:m.agent_id!,name:mentionName(m.id),
            enabled:(state.grants||[]).some(g=>g.agent_id===m.agent_id&&g.status==='authorized')
          }))}/>
        {(group.owner_id===userId||safeMembers.some(m=>m.user_id===userId&&m.role==='admin')) &&
          <button className="btn btn-sm" onClick={()=>{openMembers();setInviteAgents(true);}}>{uiText('添加 Agent', 'Add agent')}</button>}
        <button className="btn btn-sm" onClick={openMembers}>{uiText('成员', 'Members')}</button>
        {group.owner_id === userId && <button className="btn btn-ghost btn-sm" disabled={deleting}
          onClick={() => void deleteGroup()} aria-label="删除群"><Trash2 size={14} />删除群</button>}
        <button className="btn btn-ghost btn-sm" onClick={onBack}>{uiText('返回会话列表', 'Back to conversations')}</button></div></header>
    <nav className="group-tabs" aria-label="群工作导航">
      <button className={`group-tab${activeTab === 'chat' ? ' active' : ''}`}
        aria-current={activeTab === 'chat' ? 'page' : undefined} onClick={() => setActiveTab('chat')}>
        <MessageSquare size={16} /> {uiText('群聊', 'Group chat')}</button>
      <button className={`group-tab${activeTab === 'work' ? ' active' : ''}`}
        aria-current={activeTab === 'work' ? 'page' : undefined} onClick={() => setActiveTab('work')}>
        <Briefcase size={16} /> {uiText('工作', 'Work')}</button>
      <button className={`group-tab${activeTab === 'materials' ? ' active' : ''}`}
        aria-current={activeTab === 'materials' ? 'page' : undefined} onClick={() => setActiveTab('materials')}><Files size={16} /> 资料</button>
      <button className={`group-tab${activeTab === 'actions' ? ' active' : ''}`}
        aria-current={activeTab === 'actions' ? 'page' : undefined} onClick={() => setActiveTab('actions')}><Inbox size={16} /> 待我处理</button>
    </nav>
    <div className="group-chat-body" hidden={activeTab !== 'chat'}><div className="group-chat-main">
      <div className="group-context-bar"><span>群内交流 · 可点名人类或 Agent</span>
        <span role="status">{{ connecting: '正在连接', live: '实时连接', reconnecting: '连接中断，正在重连', polling: '定时同步中' }[connection]}</span></div>
      {state.error && <div className="group-error" role="alert">{state.error}
        {state.storageBlocked && <button className="btn btn-sm" onClick={state.discardDraft}>放弃本次草稿</button>}
        {!state.ready && <button className="btn btn-sm" onClick={() => void state.open(group)}>重新加载群</button>}</div>}
      {state.directoryError && <p className="group-muted" role="status">{state.directoryError}</p>}
      <div ref={scroller} className="group-message-scroll" role="log" aria-label="群消息记录" aria-live="off"
        onScroll={() => { const node = scroller.current; if (node) setAtBottom(node.scrollHeight - node.scrollTop - node.clientHeight < 48); }}>
        {state.loading && <p role="status"><span className="af-busy-label">群消息加载中…</span></p>}
        {state.hasOlder && <button className="btn btn-ghost group-history" disabled={state.loadingOlder} onClick={async () => {
          const node = scroller.current; const height = node?.scrollHeight || 0; const top = node?.scrollTop || 0;
          setAtBottom(false); await state.loadOlder();
          requestAnimationFrame(() => { if (node) node.scrollTop = top + node.scrollHeight - height; });
        }}>{state.loadingOlder ? '加载历史中…' : '加载更早消息'}</button>}
        {state.ready && !safeMessages.length && <div className="group-chat-empty"><MessageSquare size={32} />
          <h3>{uiText('从一句话开始协作', 'Start with a message')}</h3><p className="group-muted">邀请同事和 Agent，或在这里发送第一条消息。</p></div>}
        {safeMessages.map(message => {
          const mine = message.role === 'user' && message.sender_user_id === userId;
          const quoted = state.messages.find(item => item.id === message.reply_to_message_id);
          return <article key={message.id} id={`group-message-${message.id}`} className={`group-message${mine ? ' mine' : ''}`}>
            <span className={`group-avatar ${message.role === 'agent' ? 'agent' : 'user'}`} aria-hidden="true">
              {message.role === 'agent' ? <Bot size={18} /> : <Users size={18} />}</span>
            <div className="group-message-body"><div className="group-byline"><strong title={message.sender_user_id || `Agent ${message.agent_id}`}>{author(message)}</strong>
              {onPrivate && !mine && (message.role==='user'?message.sender_user_id:message.role==='agent' && message.agent_id) &&
                <button className="af-private-link" onClick={()=>onPrivate(message.role+':'+(message.role==='user'?message.sender_user_id:message.agent_id))}>私聊</button>}
              <span className="chip">{message.role === 'agent' ? 'Agent' : message.role === 'user' ? uiText('人类', 'Human') : '系统'}{mine ? ' · 我' : ''}</span>
              <time dateTime={message.created_at}>{new Date(message.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time></div>
              <div className="group-message-bubble">
                {message.reply_to_message_id && <blockquote>{quoted ? `${author(quoted)}：${messageSummary(quoted).slice(0, 160)}`
                  : `引用消息 #${message.reply_to_message_id} · 加载更早消息后查看`}</blockquote>}
                {(message.mention_all || message.mentions.length > 0) && <div className="group-mention-chips">
                  {message.mention_all ? <span className="chip">@所有人</span>
                    : message.mentions.map(id => <span className="chip" key={id}>@{mentionName(id)}</span>)}</div>}
                <div className="group-message-content">{message.content}</div>
                {!!message.attachments?.length && <GroupAttachments attachments={message.attachments} conversationId={group.id} />}
                {message.status === 'error' && <span className="chip warn">响应失败</span>}
                {['pending', 'processing'].includes(message.status) && <span className="chip">{message.status === 'pending' ? '等待处理' : '正在处理'}</span>}
              </div>
              <button className="btn btn-ghost btn-sm" disabled={!state.ready || state.sending || !!state.failedDraft}
                aria-label={`回复消息 ${message.id}`} onClick={() => setReply(message)}>{uiText('回复', 'Reply')}</button>
            </div></article>;
        })}
      </div>
      {!atBottom && <button className="btn group-new-messages" onClick={() => {
        if (scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight; setAtBottom(true);
      }}>回到最新消息{state.unread.unread_count ? ` · ${state.unread.unread_count} 条未读` : ''}</button>}
      <GroupComposer key={state.composerKey} active={activeTab === 'chat'} initialDraft={state.failedDraft} focusOnMount={state.composerKey.startsWith('confirmed:')}
        uploads={state.uploads} onFiles={state.addFiles} onRemoveUpload={state.removeUpload} onRetryUpload={state.retryUpload}
        options={safeMembers.filter(member => !(member.member_kind === 'user' && member.user_id === userId))
          .map(member => ({ id: member.id, name: mentionName(member.id), kind: member.member_kind,
        available: member.member_kind === 'user' || (Array.isArray(state.grants) ? state.grants : []).some(grant => grant.agent_id === member.agent_id) }))}
        reply={replyMessage ? { id: replyMessage.id, content: messageSummary(replyMessage) }
          : state.failedDraft?.reply_to_message_id ? { id: state.failedDraft.reply_to_message_id,
            content: '原引用消息（历史尚未载入）' } : null} onCancelReply={() => setReply(null)} onSend={state.send}
        onDiscard={state.discardDraft} uncertain={state.sendUncertain}
        disabled={!state.ready || state.storageBlocked} sending={state.sending} failed={!!state.failedDraft && !state.sending} />
      {state.uploadNotice && <p role="status" className="group-upload-notice group-muted">{state.uploadNotice}</p>}
    </div><aside className="group-chat-context" aria-label={uiText('群工作空间', 'Group workspace')}>
      <h3>{uiText('群工作空间', 'Group workspace')}</h3><p className="group-muted">当前群成员</p>
      {state.members.map(member => <div className="group-context-member" key={member.id}>
        <span className={`group-avatar ${member.member_kind}`}>{member.member_kind === 'agent' ? <Bot size={16} /> : <Users size={16} />}</span>
        <span>{mentionName(member.id)}<small className="group-muted">{member.member_kind === 'agent' ? 'Agent' : uiText('人类', 'Human')} · {' '}
          {member.role === 'owner' ? '群主' : member.role === 'admin' ? uiText('管理员', 'Admin') : uiText('成员', 'Members')}</small></span>
        {onPrivate && member.user_id!==userId && <button aria-label={'与'+mentionName(member.id)+'私密语音'} title="私密语音" className="af-private-link"
          onClick={()=>onPrivate(member.member_kind+':'+(member.member_kind==='user'?member.user_id:member.agent_id),true)}><Phone size={14}/></button>}
        {onPrivate && member.user_id!==userId && <button className="btn btn-sm" aria-label={'与'+mentionName(member.id)+'私聊'}
          onClick={()=>onPrivate(member.member_kind+':'+(member.member_kind==='user'?member.user_id:member.agent_id))}>私聊</button>}</div>)}
      <button className="btn btn-sm" onClick={openMembers}>管理成员与授权</button>
      <div className="group-unread-summary"><h3>{uiText('我的未读', 'My unread messages')}</h3><p>{state.unread.unread_count} {uiText('条', 'records')}</p>
        <p className="group-muted">阅读到最新消息时，更新你的已读位置。</p></div>
    </aside></div>
    {activeTab === 'work' && <GroupWorkPanel group={group} agents={agents} onLocate={messageId => {
      void locateWorkSource(messageId);
    }} />}
    {activeTab === 'materials' && <GroupDecisions group={group} messages={state.messages} members={state.members}
      onLocate={messageId => { void locateWorkSource(messageId); }} />}
    {activeTab === 'actions' && <GroupMyActionsPanel group={group}
      onLocate={messageId => { void locateWorkSource(messageId); }} />}
  </section>;
}
