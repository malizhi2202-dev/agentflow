import { useTranslation } from '../language';
/** 对话中心：会话列表与消息窗口。 */
import { useEffect, useRef, useState } from 'react';
import { MessageSquare, Plus, Bot, Pin } from 'lucide-react';
import { Contacts, PeerChat, PeerRecent, readContacts, type Contact } from '../components/chat/Contacts';
import VoiceCall from '../components/chat/VoiceCall';
import ChatWindow from '../components/ChatWindow';
import ConversationList from '../components/chat/ConversationList';
import GroupChat from '../components/chat/GroupChat';
import ChatPendingRuns, { ConversationPendingRuns } from '../components/chat/ChatPendingRuns';
import ConfirmDialog from '../components/ConfirmDialog';
import {
  PRIVACY_CHIP,
  agentNotRunnableReason,
  isAgentRunnable,
  runStateOf,
  runtimeReachability,
} from '../components/chat/chatSemantics';
import { cancelHistoryRead, useChat } from '../stores/chat';
import { useAgents } from '../stores/agents';
import { useRuntimes } from '../stores/runtimes';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { subscribeToChatEvents } from '../utils/chatEvents';
import { getActiveWorkspaceId } from '../lib/workspaceContext';

const EXTERNAL_CHANNEL_TYPES = new Set([
  'wechat', 'feishu', 'lark', 'dingtalk', 'slack', 'telegram', 'smtp_email', 'wecom', 'self_hosted_im',
]);

export default function ConversationCenter({ initialConversationId, onInitialConversationSelected }:
  { initialConversationId?: number | null; onInitialConversationSelected?: () => void } = {}) {
  const uiText = useTranslation();
  const {
    userId, conversations, currentConversationId, currentAgentId,
    messages, loading, error, historyStatus, listStatus,
    loadConversations, selectConversation, createConversation, setCurrentAgent, setConversationDefaultAgent,
    setConversationArchived, setDecisionModelPreference, deleteConversation,
    sendMessage, stopRun, pollMessages, markConversationRead, clearError,
    groups, groupUnread, currentGroupId, groupsLoading, groupsError, groupsWorkspaceId,
    loadGroups, createGroup, selectGroup,
  } = useChat();

  const { agents, fetchAgents } = useAgents();
  const { registry, fetchRegistry } = useRuntimes();
  const [agentSearch, setAgentSearch] = useState('');
  const [showAgentPicker, setShowAgentPicker] = useState(false);
  const [pinnedAgentIds, setPinnedAgentIds] = useState<number[]>([]);
  const [pinError, setPinError] = useState<string | null>(null);
  const [archiveBusy, setArchiveBusy] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [defaultAgentBusy, setDefaultAgentBusy] = useState(false);
  const [handoffError, setHandoffError] = useState<string | null>(null);
  const [appForeground, setAppForeground] = useState(() => document.visibilityState !== 'hidden');
  const [queueRefresh, setQueueRefresh] = useState(0);
  const [showGroupCreate, setShowGroupCreate] = useState(false);
  const [chatScopeFilter, setChatScopeFilter] = useState<'all' | 'direct' | 'group' | 'contacts'>('all');
  const [peerChoice,setPeerChoice] = useState<{scope:string;item:Contact}|null>(null);
  const [voiceInvite,setVoiceInvite]=useState('');
  const [contactError,setContactError] = useState('');
  const [groupTitle, setGroupTitle] = useState('');
  const [groupCreateBusy, setGroupCreateBusy] = useState(false);
  const [groupCreateError, setGroupCreateError] = useState<string | null>(null);
  const createGroupButton = useRef<HTMLButtonElement>(null);
  const [conversationSearch, setConversationSearch] = useState('');
  const contactRequest = useRef(0);
  function switchChatScope(next: typeof chatScopeFilter) {
    ++contactRequest.current;
    setChatScopeFilter(next);
    setConversationSearch('');
    setContactError('');
    setShowGroupCreate(false);
    setAgentSearch('');
    setShowAgentPicker(next === 'direct');
    if (next === 'direct') {
      setPeerChoice(null);
      setVoiceInvite('');
      if (currentGroupId !== null) selectGroup(null);
    }
  }
  const query = conversationSearch.trim().toLowerCase();
  const matches = query ? conversations.filter(c => [c.title, agents.find(a => a.id === c.agent_id)?.name]
    .some(value => value?.toLowerCase().includes(query))) : conversations;
  const conversationPagination = useClientPagination(matches, 20, 'conversations:'+query);
  const activeWorkspaceId = getActiveWorkspaceId();
  const conversationListScope = `${userId || 'signed-out'}:${activeWorkspaceId ?? 'default'}`;
  const visibleGroups = groupsWorkspaceId === activeWorkspaceId ? groups : [];
  const peer = peerChoice?.scope===conversationListScope && !currentGroupId && !currentConversationId && !currentAgentId ? peerChoice.item : null;
  useEffect(()=>{
    setPeerChoice(null);
    setContactError('');
  },[conversationListScope]);
  const sameScope = ()=>getActiveWorkspaceId()===activeWorkspaceId && useChat.getState().userId===userId;
  async function openContact(item:Contact) {
    if (!sameScope()) return;
    const request = ++contactRequest.current;
    setContactError('');
    setShowAgentPicker(false);
    setShowGroupCreate(false);
    if (item.kind==='user') {
      selectGroup(null);
      setPeerChoice({scope:conversationListScope,item});
      return;
    }
    setPeerChoice(null);
    const id = Number(item.ref);
    if (item.kind==='group') {
      if (!visibleGroups.some(g=>g.id===id)) await loadGroups();
      if (!sameScope() || request !== contactRequest.current) return;
      selectGroup(id);
      if(useChat.getState().currentGroupId!==id) setContactError('无法打开该群，请刷新通讯录');
      return;
    }
    const existing = conversations.find(c=>c.agent_id===id && c.channel_type==='web' && !c.archived_at);
    if (existing) return selectConversation(existing);
    const agent=agents.find(a=>a.id===id);
    if(agent && !isAgentRunnable(agent)) return setContactError(agentNotRunnableReason(agent)||'Agent 暂不可用');
    if(!await createConversation(id) && sameScope()) setContactError('无法创建对话，请检查 Agent 授权');
  }
  async function fromGroup(key:string,call=false) {
    const source=currentGroupId;
    const rows=await readContacts().catch(()=>null);
    if(!sameScope() || useChat.getState().currentGroupId!==source) return;
    const item=rows?.find(row=>row.key===key);
    if(item) {
      await openContact(item);
      if(call && sameScope() && (item.kind==='user'||useChat.getState().currentAgentId===Number(item.ref)))setVoiceInvite(key);
    }
    else setContactError(rows?'该成员暂不可私聊，群内授权仅限群聊':'通讯录加载失败，请重试');
  }
  const matchingGroups = visibleGroups.filter(g => g.title.toLowerCase().includes(query));
  const currentGroup = visibleGroups.find(group => group.id === currentGroupId);

  useEffect(() => {
    if (!appForeground) return;
    void loadGroups();
    const interval = setInterval(() => { void loadGroups(); }, 5000);
    return () => clearInterval(interval);
  }, [loadGroups, userId, activeWorkspaceId, appForeground]);

  useEffect(() => {
    if (!appForeground) return;
    loadConversations();
    pollMessages();
    fetchAgents();
    fetchRegistry();
    // 轮询新消息（既有实现：2s）
    const messageInterval = setInterval(() => pollMessages(), 2000);
    const conversationInterval = setInterval(() => loadConversations(), 5000);
    const queueInterval = setInterval(() => setQueueRefresh((value) => value + 1), 10000);
    return () => {
      cancelHistoryRead();
      clearInterval(messageInterval);
      clearInterval(conversationInterval);
      clearInterval(queueInterval);
    };
  }, [loadConversations, fetchAgents, fetchRegistry, pollMessages, appForeground, activeWorkspaceId]);

  useEffect(() => {
    if (!initialConversationId) return;
    const group = visibleGroups.find(item => item.id === initialConversationId);
    if (group) { selectGroup(group.id); onInitialConversationSelected?.(); return; }
    const target = conversations.find((conversation) => conversation.id === initialConversationId);
    if (!target) return;
    selectConversation(target);
    onInitialConversationSelected?.();
  }, [initialConversationId, conversations, groups, groupsWorkspaceId, activeWorkspaceId,
    selectGroup, selectConversation, onInitialConversationSelected]);

  useEffect(() => {
    let active = true;
    setPinnedAgentIds([]);
    setPinError(null);
    fetch('/api/chat/pinned-agents')
      .then(async (response) => {
        if (!response.ok) throw new Error(`加载固定 Agent 失败 (${response.status})`);
        return response.json();
      })
      .then((payload) => {
        if (active) setPinnedAgentIds((payload.agents || []).map((agent: { id: number }) => agent.id));
      })
      .catch((error) => { if (active) setPinError(error instanceof Error ? error.message : '加载固定 Agent 失败'); });
    return () => { active = false; };
  }, [userId, activeWorkspaceId]);

  useEffect(() => {
    if (!appForeground || !currentConversationId) return;
    return subscribeToChatEvents(currentConversationId, () => {
      pollMessages();
      loadConversations();
      setQueueRefresh((value) => value + 1);
    });
  }, [currentConversationId, loadConversations, pollMessages, appForeground, activeWorkspaceId]);

  useEffect(() => {
    const syncForeground = () => setAppForeground(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', syncForeground);
    window.addEventListener('focus', syncForeground);
    window.addEventListener('blur', syncForeground);
    return () => {
      document.removeEventListener('visibilitychange', syncForeground);
      window.removeEventListener('focus', syncForeground);
      window.removeEventListener('blur', syncForeground);
    };
  }, []);

  const currentAgent = agents.find((a) => a.id === currentAgentId) || null;
  const currentConv = conversations.find((c) => c.id === currentConversationId) || null;
  const currentUnreadCount = currentConv?.unread_count || 0;
  const archived = Boolean(currentConv?.archived_at);
  const channelReadOnly = Boolean(currentConv && currentConv.channel_type !== 'web');
  const externalChannelConversation = Boolean(currentConv &&
    EXTERNAL_CHANNEL_TYPES.has(currentConv.channel_type));
  const canManageConversation = Boolean(currentConv &&
    (currentConv.channel_type === 'web' || externalChannelConversation));
  const canDeleteConversation = Boolean(currentConv &&
    (currentConv.channel_type === 'web' || (externalChannelConversation && archived)));
  const conversationReadOnly = archived || channelReadOnly;
  const reachability = runtimeReachability(currentAgent?.runtime, registry, currentAgent?.execution_mode);
  const queuedCount = messages.filter((m) => runStateOf(m.status) === 'queued').length;
  const sessionQueueRefresh = `${queueRefresh}:${messages.length}:${messages[messages.length - 1]?.status ?? ''}`;

  useEffect(() => {
    if (!appForeground || !currentConversationId || !currentUnreadCount) return;
    void markConversationRead(currentConversationId);
  }, [appForeground, currentConversationId, currentUnreadCount, markConversationRead]);

  const filteredAgents = agents.filter(
    (a) => !agentSearch || a.name.toLowerCase().includes(agentSearch.toLowerCase()),
  );
  const pinnedAgentSet = new Set(pinnedAgentIds);
  const pinnedAgents = pinnedAgentIds
    .map((id) => filteredAgents.find((agent) => agent.id === id))
    .filter((agent): agent is typeof filteredAgents[number] => Boolean(agent));
  const unpinnedAgents = filteredAgents.filter((agent) => !pinnedAgentSet.has(agent.id));

  const toggleAgentPin = async (agentId: number) => {
    const isPinned = pinnedAgentIds.includes(agentId);
    setPinError(null);
    try {
      const response = await fetch(`/api/chat/pinned-agents/${agentId}`, {
        method: isPinned ? 'DELETE' : 'PUT',
      });
      if (!response.ok) {
        const body = typeof response.json === 'function'
          ? await response.json().catch(() => ({}))
          : {};
        throw new Error(typeof body.detail === 'string' ? body.detail : `保存固定 Agent 失败 (${response.status})`);
      }
      setPinnedAgentIds((ids) => isPinned ? ids.filter((id) => id !== agentId) : [...ids, agentId]);
    } catch (error) {
      setPinError(error instanceof Error ? error.message : '保存固定 Agent 失败');
    }
  };

  const renderAgentOption = (agent: typeof filteredAgents[number]) => {
    const runnable = isAgentRunnable(agent);
    const isPinned = pinnedAgentIds.includes(agent.id);
    return (
      <div key={agent.id} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
        <button
          type="button"
          disabled={!runnable}
          title={runnable ? undefined : agentNotRunnableReason(agent)}
          onClick={() => {
            if (!runnable) return;
            setPeerChoice(null);createConversation(agent.id);
            setShowAgentPicker(false);
            setAgentSearch('');
          }}
          style={{
            display: 'flex', alignItems: 'center', gap: 6, flex: 1, minWidth: 0,
            textAlign: 'left', padding: '7px 8px', borderRadius: 4, fontSize: 12,
            background: 'transparent', border: 'none', cursor: runnable ? 'pointer' : 'not-allowed',
            color: runnable ? 'var(--color-text)' : 'var(--text-dim)', opacity: runnable ? 1 : 0.7,
          }}
        >
          <Bot size={14} style={{ color: 'var(--text-dim)', flex: 'none' }} />
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{agent.name}</span>
          {!runnable && <span className="chip warn" style={{ fontSize: 9 }}>已归档 · 不可作为会话归属</span>}
        </button>
        <button
          type="button"
          aria-label={`${isPinned ? '取消固定' : '固定'} Agent ${agent.name}`}
          title={isPinned ? '取消固定' : '固定到会话中心'}
          onClick={() => void toggleAgentPin(agent.id)}
          style={{ width: 28, height: 28, display: 'grid', placeItems: 'center', flex: 'none',
            border: '1px solid var(--border)', borderRadius: 5, background: 'var(--bg-card)',
            color: isPinned ? 'var(--color-primary)' : 'var(--text-muted)', cursor: 'pointer' }}
        ><Pin size={13} fill={isPinned ? 'currentColor' : 'none'} /></button>
      </div>
    );
  };

  return (
    <div className={`conversation-center${peer || currentGroup || currentConversationId && !showGroupCreate ? ' group-selected' : ''}${
      !peer && !currentGroup && (showGroupCreate || (!currentConversationId && !currentAgentId)) ? ' group-browsing' : ''}`}>
      {/* 消息列表独立滚动，输入区固定在窗口底部。 */}
      <div className="conversation-layout">
        {/* ── 左栏：会话与协作群（对齐冻结原型 .chat-list-col） ── */}
        <aside
          aria-label="会话列表"
          className="panel conversation-sidebar"
          style={{ padding: 0 }}
        >
          <div style={{ padding: '10px 12px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
              <span className="pill pill-neutral" style={{ fontSize: 10.5, padding: '1px 7px' }}>{currentGroup ? '群成员可见' : PRIVACY_CHIP}</span>
              <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowAgentPicker((v) => !v)}
                  aria-expanded={showAgentPicker}
                  style={{ height: 26, minHeight: 26, padding: '0 8px', fontSize: 11.5 }}
                >
                  <Plus size={12} /> {uiText('新对话', 'New chat')}
                </button>
                <button type="button" className="btn btn-sm btn-primary" ref={createGroupButton}
                  aria-expanded={showGroupCreate} onClick={() => {setPeerChoice(null);setShowGroupCreate(value => !value);}}
                  style={{ height: 26, minHeight: 26, padding: '0 8px', fontSize: 11.5 }}>
                  <Plus size={12} /> 创建群
                </button>
              </div>
            </div>
            <input type="search" className="input af-chat-search" placeholder={chatScopeFilter==='contacts'?'搜索联系人、备注或别名':'搜索对话、Agent 或群名'} aria-label="搜索对话" value={conversationSearch} onChange={event => setConversationSearch(event.target.value)} />
            <div className="tabs" style={{ width: '100%' }}>
              {([['all', '全部'], ['direct', '单聊'], ['group', '协作群'], ['contacts','通讯录']] as const).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  className={`tab-btn${chatScopeFilter === k ? ' active' : ''}`}
                  style={{ flex: 1, minWidth:0, paddingInline:2, whiteSpace:'nowrap', justifyContent: 'center', fontSize: 12 }}
                  onClick={() => switchChatScope(k)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {showGroupCreate && <form className="group-create" onSubmit={async event => {
            event.preventDefault();
            if (groupCreateBusy || !groupTitle.trim()) return;
            setGroupCreateBusy(true);
            setGroupCreateError(null);
            try {
              if (await createGroup(groupTitle)) { setGroupTitle(''); setShowGroupCreate(false); }
              else setGroupCreateError(useChat.getState().groupsError || '创建群失败，请重试');
            } finally { setGroupCreateBusy(false); }
          }} onKeyDown={event => {
            if (event.key === 'Escape' && !groupCreateBusy) {
              setShowGroupCreate(false); createGroupButton.current?.focus();
            }
          }}>
            <label>群名称<input className="input" autoFocus required maxLength={120} value={groupTitle}
              disabled={groupCreateBusy} onChange={event => setGroupTitle(event.target.value)} /></label>
            <p className="group-muted">创建后邀请同工作区的人和 Agent。</p>
            {groupCreateError && <p role="alert" className="group-error">{groupCreateError}</p>}
            <div className="group-member-actions">
              <button type="button" className="btn btn-sm" disabled={groupCreateBusy}
                onClick={() => { setShowGroupCreate(false); createGroupButton.current?.focus(); }}>{uiText('取消', 'Cancel')}</button>
              <button type="submit" className="btn btn-primary btn-sm" disabled={groupCreateBusy || !groupTitle.trim()}>
                {groupCreateBusy ? uiText('创建中…', 'Creating…') : '确认创建'}</button>
            </div>
          </form>}

          {showAgentPicker && (
            <div style={{ padding: '8px 12px', borderBottom: '1px solid var(--border-subtle)', background: 'var(--bg-surface)' }}>
              <input
                value={agentSearch}
                onChange={(e) => setAgentSearch(e.target.value)}
                placeholder="搜索 Agent..."
                aria-label={uiText('搜索 Agent', 'Search agents')}
                style={{ width: '100%', height: 30, fontSize: 12, boxSizing: 'border-box' }}
              />
              {pinError && <div role="alert" style={{ color: 'var(--danger)', fontSize: 11, padding: '4px 0' }}>{pinError}</div>}
              <div style={{ maxHeight: 220, overflowY: 'auto', marginTop: 6 }}>
                {pinnedAgents.length > 0 && <div role="group" aria-label={uiText('固定 Agent', 'Pinned agent')} style={{ marginBottom: 6 }}>
                  <div style={{ padding: '4px 8px', color: 'var(--text-muted)', fontSize: 10 }}>{uiText('固定 Agent', 'Pinned agent')}</div>
                  {pinnedAgents.map(renderAgentOption)}
                </div>}
                {unpinnedAgents.length > 0 && <div role="group" aria-label={uiText('全部 Agent', 'All agents')}>
                  {pinnedAgents.length > 0 && <div style={{ padding: '4px 8px', color: 'var(--text-muted)', fontSize: 10 }}>{uiText('全部 Agent', 'All agents')}</div>}
                  {unpinnedAgents.map(renderAgentOption)}
                </div>}
                {filteredAgents.length === 0 && (
                  <div style={{ padding: 8, fontSize: 11, color: 'var(--text-muted)', textAlign: 'center' }}>
                    {uiText('没有匹配的 Agent', 'No matching agents')}
                  </div>
                )}
              </div>
            </div>
          )}

          <div style={{ flex: 1, minHeight: 0, overflowY: 'auto', padding: '6px 8px' }}>
            {chatScopeFilter==='contacts' ? <Contacts key={conversationListScope} query={conversationSearch} open={item=>void openContact(item)}/> : <>
            {chatScopeFilter !== 'group' && <PeerRecent key={conversationListScope} query={conversationSearch} open={item=>void openContact(item)}/>}
            {chatScopeFilter !== 'group' && (
              <>
                <div className="app-nav-heading" style={{ padding: '6px 8px 4px' }}>单独对话</div>
                <ConversationList
                  key={conversationListScope}
                  conversations={conversationPagination.items}
                  agents={agents}
                  currentConversationId={currentConversationId}
                  onSelect={conv => { setPeerChoice(null);setShowGroupCreate(false);setShowAgentPicker(false); selectConversation(conv); }}
                  preferenceScope={conversationListScope}
                />
                <Pagination {...conversationPagination} pageSize={20} onPageChange={conversationPagination.setPage} />
                {listStatus === 'loading' && <p role="status"><span className="af-busy-label">会话加载中…</span></p>}
                {listStatus === 'failed' && <p role="status">会话列表刷新失败 <button type="button"
                  className="btn btn-sm" onClick={() => { void loadConversations(); }}>{uiText('重试', 'Retry')}</button></p>}
                {listStatus === 'ready' && query && matches.length === 0 && <p className="group-muted">未找到相关对话</p>}
                {listStatus === 'ready' && !query && conversations.length === 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', padding: '10px 12px', color: 'var(--text-muted)', gap: 4 }}>
                    <span style={{ fontSize: 12 }}>{visibleGroups.length ? '暂无单独对话' : '暂无对话'}</span>
                    <span style={{ fontSize: 11 }}>点击「新对话」选择 Agent 开始</span>
                  </div>
                )}
              </>
            )}

            {chatScopeFilter !== 'direct' && (
              <>
                <div className="app-nav-heading" style={{ padding: '10px 8px 4px' }}>{uiText('协作群', 'Team chat')}</div>
                {groupsError && <div role="alert" className="group-error">{groupsError}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => void loadGroups()}>重试群列表</button>
                </div>}
                {groupsLoading && visibleGroups.length === 0 && <p role="status" className="group-muted"><span className="af-busy-label">群聊加载中…</span></p>}
                {!groupsLoading && !groupsError && visibleGroups.length === 0 && <p className="group-muted group-list">还没有加入协作群</p>}
                {query && !matchingGroups.length && !groupsLoading && <p className="group-muted">未找到相关群</p>}
                <nav className="group-list" aria-label={uiText('协作群', 'Team chat')} hidden={visibleGroups.length === 0}>
                  {matchingGroups.map(group => (
                    <button type="button" key={group.id} className="group-list-item"
                      aria-label={group.title}
                      aria-current={group.id === currentGroupId ? 'true' : undefined} onClick={() => {setPeerChoice(null);selectGroup(group.id);}}>
                      <span className="avatar avatar-sm avatar-squad">{uiText('群', 'Group')}</span>
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1, textAlign: 'left', fontWeight: 600, fontSize: 12.5 }}>{group.title}</span>
                      {groupUnread[group.id]?.unread_count > 0 && <span className="group-unread-badge"
                        aria-label={`${groupUnread[group.id].unread_count} 条未读`}>{groupUnread[group.id].unread_count}</span>}
                    </button>
                  ))}
                </nav>
              </>
            )}

            <details style={{ margin: '10px 4px 4px' }}>
              <summary style={{ cursor: 'pointer', color: 'var(--text-muted)', fontSize: 11.5, padding: '5px 4px' }}>
                工作区待处理运行
              </summary>
              <ChatPendingRuns scopeKey={conversationListScope} refreshKey={queueRefresh} />
            </details></>}
          </div>
        </aside>

        {/* ── 右栏：会话详情（对齐冻结原型 .chat-thread-col） ── */}
        <div className="conversation-pane">
          {contactError && <div role="alert">{contactError} <button className="btn btn-sm" onClick={()=>setContactError('')}>{uiText('关闭', 'Close')}</button></div>}
          {peer ? <PeerChat key={conversationListScope+peer.key} peer={peer} autoOpen={voiceInvite===peer.key} onOpened={()=>setVoiceInvite('')} back={()=>{setPeerChoice(null);setChatScopeFilter('contacts');}}/> : currentGroup && userId ? <GroupChat onPrivate={(key,call)=>void fromGroup(key,call)} key={`${conversationListScope}:${currentGroup.id}`}
            group={currentGroup} userId={userId} agents={agents}
            onBack={() => { selectGroup(null); requestAnimationFrame(() => createGroupButton.current?.focus()); }} /> : <>
          <div className="chat-thread-header-bar">
            <div className="toolbar" style={{ width: '100%', margin: 0 }}>
              {currentConversationId && <button className="btn btn-sm direct-chat-back" type="button"
                onClick={() => selectGroup(null)}>{uiText('返回会话列表', 'Back to conversations')}</button>}
              <span className="avatar avatar-agent">{currentAgent ? currentAgent.name.slice(0, 2) : 'AI'}</span>
              <span style={{ fontWeight: 600, fontSize: 13.5, color: 'var(--text-primary)' }}>{currentAgent ? currentAgent.name : '未选会话'}</span>
              {currentConversationId && currentAgent && currentConv?.channel_type==='web' && !conversationReadOnly &&
                <VoiceCall key={conversationListScope+':'+currentConversationId+':'+currentAgent.id}
                  autoOpen={voiceInvite==='agent:'+currentAgent.id} onOpened={()=>setVoiceInvite('')}
                  name={currentAgent.name} agentId={currentAgent.id} messages={messages}/>}
              {currentConversationId && <span className="direct-chat-title" title={currentConv?.title}>
                #{currentConversationId} {currentConv?.title}
              </span>}
              {currentConv?.channel_type === 'web' && currentConversationId && (
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--text-secondary)' }}>
                  <span>本轮由</span>
                  <select aria-label="选择本轮对话 Agent" className="input" value={currentAgentId || ''}
                    disabled={conversationReadOnly || loading}
                    style={{ height: 27, fontSize: 12 }}
                    onChange={(event) => { setHandoffError(null); setCurrentAgent(Number(event.target.value)); }}>
                    {agents.filter((agent) => agent.status !== 'archived' && agent.status !== 'disabled')
                      .map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
                  </select>
                  {currentAgentId && currentAgentId !== currentConv.agent_id && (
                    <button type="button" className="btn btn-soft btn-sm" disabled={defaultAgentBusy}
                      onClick={async () => {
                        setDefaultAgentBusy(true);
                        try {
                          const ok = await setConversationDefaultAgent(currentConv.id, currentAgentId);
                          setHandoffError(ok ? null : '保存会话默认 Agent 失败');
                        } finally { setDefaultAgentBusy(false); }
                      }}>
                      {defaultAgentBusy ? uiText('保存中', 'Saving') : '设为会话默认'}
                    </button>
                  )}
                </label>
              )}
              {handoffError && <span role="alert" className="pill pill-warning">{handoffError}</span>}
              <span className={`pill ${reachability.state === 'offline' ? 'pill-warning' : reachability.state === 'online' ? 'pill-success' : 'pill-neutral'}`}>
                {reachability.label}
              </span>
              {archived && <span className="pill pill-warning">{uiText('已归档 · 只读', 'Archived · Read-only')}</span>}
              {channelReadOnly && <span className="pill pill-warning">
                {externalChannelConversation ? '外部渠道会话 · 只读' : '系统会话 · 只读'}
              </span>}
              <span className="grow" />
              {canManageConversation && <button type="button" className="btn btn-ghost btn-sm"
                disabled={archiveBusy}
                onClick={async () => {
                  setArchiveBusy(true);
                  try { await setConversationArchived(currentConv!.id, !archived); }
                  finally { setArchiveBusy(false); }
                }}>
                {archived ? '恢复会话' : '归档会话'}
              </button>}
              {canDeleteConversation && <button type="button" className="btn btn-danger-soft btn-sm"
                disabled={deleteBusy}
                onClick={() => setDeleteConfirmOpen(true)}>
                删除会话
              </button>}
            </div>
          </div>

          <div className="conversation-chat-slot">
            {currentConversationId && !messages.length && historyStatus !== 'ready' ? (
              <div role="status" className="af-chat-empty">
                {historyStatus === 'failed' ? <>
                  消息加载失败
                  <button type="button" className="btn btn-sm" onClick={() => {
                    useChat.setState({ historyStatus: 'loading' });
                    pollMessages();
                  }}>{uiText('重试', 'Retry')}</button>
                </> : <span className="af-busy-label">消息加载中…</span>}
              </div>
            ) : currentAgentId && currentAgent ? (
              <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0, minWidth: 0, gap: 6 }}>
                {currentConversationId && <ConversationPendingRuns
                  conversationId={currentConversationId}
                  messages={messages}
                  refreshKey={sessionQueueRefresh}
                />}
                <div style={{ display: 'flex', flex: 1, minHeight: 0, minWidth: 0 }}>
                  <ChatWindow
                    key={`${userId}:${currentConversationId}`}
                    agentId={currentAgentId}
                    agentName={currentAgent.name}
                    conversationId={currentConversationId || undefined}
                    draftRestoreRefreshKey={sessionQueueRefresh}
                    messages={messages}
                    loading={loading}
                    error={error}
                    onSend={(content) => sendMessage(content)}
                    onSendWithDecisionModel={(content, enabled, swarmAgentIds) =>
                      sendMessage(content, enabled, swarmAgentIds)}
                    decisionModelDefault={currentConv?.decision_model_enabled === true}
                    onDecisionModelDefaultChange={currentConv
                      ? (enabled) => { void setDecisionModelPreference(currentConv.id, enabled); }
                      : undefined}
                    onStop={stopRun}
                    onRetry={() => clearError()}
                    readOnly={conversationReadOnly}
                    agent={currentAgent}
                    agents={agents}
                    reachability={reachability}
                    queuedCount={queuedCount}
                  />
                </div>
              </div>
            ) : (
              <div className="af-chat-empty">
                <span className="af-chat-symbol"><MessageSquare size={32} /></span>
                <span style={{ fontSize: 14, fontWeight: 500, color: 'var(--text-secondary)' }}>选择一个 Agent 开始对话</span>
                <span style={{ fontSize: 12 }}>也可以打开最近的对话或协作群</span>
                <button
                  type="button"
                  onClick={() => setShowAgentPicker(true)}
                  className="btn btn-primary btn-sm"
                >
                  <Plus size={13} /> {uiText('新对话', 'New chat')}
                </button>
              </div>
            )}
          </div>

          </>}
        </div>
      </div>
      <ConfirmDialog open={deleteConfirmOpen} title="永久删除会话"
        message={externalChannelConversation
          ? '此操作不可恢复。已归档的外部渠道会话及其历史将被删除；之后的外部消息会建立新的会话。'
          : '此操作不可恢复。未完成的对话或场景运行会先请求停止；仍在停止中的运行会保留归档会话，稍后可重试删除。项目文件和已执行的资源操作不会随会话删除。'}
        danger onCancel={() => setDeleteConfirmOpen(false)} onConfirm={async () => {
          if (!currentConv || deleteBusy) return;
          setDeleteConfirmOpen(false);
          setDeleteBusy(true);
          try {
            await deleteConversation(currentConv.id);
          } finally { setDeleteBusy(false); }
        }} />
    </div>
  );
}
