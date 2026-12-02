/** 对话中心：会话列表与消息窗口。 */
import { useEffect, useRef, useState } from 'react';
import { MessageSquare, Plus, Bot, Pin, Users } from 'lucide-react';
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
import { useChat } from '../stores/chat';
import { useAgents } from '../stores/agents';
import { useRuntimes } from '../stores/runtimes';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { subscribeToChatEvents } from '../utils/chatEvents';
import { getActiveWorkspaceId } from '../lib/workspaceContext';

const EXTERNAL_CHANNEL_TYPES = new Set([
  'feishu', 'lark', 'dingtalk', 'slack', 'telegram', 'smtp_email', 'wecom', 'self_hosted_im',
]);

export default function ConversationCenter({ initialConversationId, onInitialConversationSelected }:
  { initialConversationId?: number | null; onInitialConversationSelected?: () => void } = {}) {
  const {
    userId, conversations, currentConversationId, currentAgentId,
    messages, loading, error,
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
  const [groupTitle, setGroupTitle] = useState('');
  const [groupCreateBusy, setGroupCreateBusy] = useState(false);
  const [groupCreateError, setGroupCreateError] = useState<string | null>(null);
  const createGroupButton = useRef<HTMLButtonElement>(null);
  const conversationPagination = useClientPagination(conversations, 20, 'conversations');
  const activeWorkspaceId = getActiveWorkspaceId();
  const conversationListScope = `${userId || 'signed-out'}:${activeWorkspaceId ?? 'default'}`;
  const visibleGroups = groupsWorkspaceId === activeWorkspaceId ? groups : [];
  const currentGroup = visibleGroups.find(group => group.id === currentGroupId);

  useEffect(() => {
    void loadGroups();
    const interval = setInterval(() => { void loadGroups(); }, 5000);
    return () => clearInterval(interval);
  }, [loadGroups, userId, activeWorkspaceId]);

  useEffect(() => {
    loadConversations();
    fetchAgents();
    fetchRegistry();
    // 轮询新消息（既有实现：2s）
    const messageInterval = setInterval(() => pollMessages(), 2000);
    const conversationInterval = setInterval(() => loadConversations(), 5000);
    const queueInterval = setInterval(() => setQueueRefresh((value) => value + 1), 10000);
    return () => {
      clearInterval(messageInterval);
      clearInterval(conversationInterval);
      clearInterval(queueInterval);
    };
  }, [loadConversations, fetchAgents, fetchRegistry, pollMessages]);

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
    if (!currentConversationId) return;
    return subscribeToChatEvents(currentConversationId, () => {
      pollMessages();
      loadConversations();
      setQueueRefresh((value) => value + 1);
    });
  }, [currentConversationId, loadConversations, pollMessages]);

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
            createConversation(agent.id);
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
    <div className={`conversation-center${currentGroup ? ' group-selected' : ''}${
      !currentGroup && (showGroupCreate || (!currentConversationId && !currentAgentId)) ? ' group-browsing' : ''}`}>
      {/* 消息列表独立滚动，输入区固定在窗口底部。 */}
      <div className="conversation-layout">
        {/* ── 左栏：会话列表 ───────────────────────────────── */}
        <aside
          aria-label="会话列表"
          className="panel conversation-sidebar"
          style={{ padding: 0 }}
        >
          <div className="toolbar" style={{ padding: '10px 12px', borderBottom: '1px solid var(--border)' }}>
            <span className="section-title" style={{ fontSize: 13, color: 'var(--text)' }}>💬 对话中心</span>
            <span className="chip">{currentGroup ? '群成员可见' : PRIVACY_CHIP}</span>
            <span className="grow" />
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setShowAgentPicker((v) => !v)}
              aria-expanded={showAgentPicker}
            >
              <Plus size={13} /> 新对话
            </button>
          </div>

          <div className="group-list-heading">
            <strong>协作群</strong>
            <button type="button" className="btn btn-primary btn-sm" ref={createGroupButton}
              aria-expanded={showGroupCreate} onClick={() => setShowGroupCreate(value => !value)}>
              <Plus size={13} /> 创建群
            </button>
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
                onClick={() => { setShowGroupCreate(false); createGroupButton.current?.focus(); }}>取消</button>
              <button type="submit" className="btn btn-primary btn-sm" disabled={groupCreateBusy || !groupTitle.trim()}>
                {groupCreateBusy ? '创建中…' : '确认创建'}</button>
            </div>
          </form>}
          {groupsError && <div role="alert" className="group-error">{groupsError}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void loadGroups()}>重试群列表</button>
          </div>}
          {groupsLoading && visibleGroups.length === 0 && <p role="status" className="group-muted">正在加载群…</p>}
          {!groupsLoading && !groupsError && visibleGroups.length === 0 && <p className="group-muted group-list">还没有加入协作群</p>}
          <nav className="group-list" aria-label="协作群" hidden={visibleGroups.length === 0}>
            {visibleGroups.map(group => <button type="button" key={group.id} className="group-list-item"
              aria-label={group.title}
              aria-current={group.id === currentGroupId ? 'true' : undefined} onClick={() => selectGroup(group.id)}>
              <Users size={18} /><span>{group.title}</span>
              {groupUnread[group.id]?.unread_count > 0 && <span className="group-unread-badge"
                aria-label={`${groupUnread[group.id].unread_count} 条未读`}>{groupUnread[group.id].unread_count}</span>}
            </button>)}
          </nav>
          <div className="group-list-heading"><strong>单独对话</strong></div>

          {showAgentPicker && (
            <div style={{ padding: '8px 12px', borderBottom: '1px solid var(--border)' }}>
              <input
                value={agentSearch}
                onChange={(e) => setAgentSearch(e.target.value)}
                placeholder="搜索 Agent..."
                aria-label="搜索 Agent"
                style={{
                  width: '100%', padding: '6px 10px', background: 'var(--bg-input)', color: 'var(--color-text)',
                  border: '1px solid var(--border)', borderRadius: 4, fontSize: 11, boxSizing: 'border-box',
                }}
              />
              {pinError && <div role="alert" style={{ color: 'var(--color-danger)', fontSize: 11, padding: '4px 0' }}>{pinError}</div>}
              <div style={{ maxHeight: 220, overflowY: 'auto', marginTop: 6 }}>
                {pinnedAgents.length > 0 && <div role="group" aria-label="固定 Agent" style={{ marginBottom: 6 }}>
                  <div style={{ padding: '4px 8px', color: 'var(--text-muted)', fontSize: 10 }}>固定 Agent</div>
                  {pinnedAgents.map(renderAgentOption)}
                </div>}
                {unpinnedAgents.length > 0 && <div role="group" aria-label="全部 Agent">
                  {pinnedAgents.length > 0 && <div style={{ padding: '4px 8px', color: 'var(--text-muted)', fontSize: 10 }}>全部 Agent</div>}
                  {unpinnedAgents.map(renderAgentOption)}
                </div>}
                {filteredAgents.length === 0 && (
                  <div style={{ padding: 8, fontSize: 11, color: 'var(--text-dim)', textAlign: 'center' }}>
                    没有匹配的 Agent
                  </div>
                )}
              </div>
            </div>
          )}

          <details style={{ margin: '8px 10px' }}>
            <summary style={{ cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 12, padding: '5px 2px' }}>
              工作区待处理运行
            </summary>
            <ChatPendingRuns scopeKey={conversationListScope} refreshKey={queueRefresh} />
          </details>

          <ConversationList
            key={conversationListScope}
            conversations={conversationPagination.items}
            agents={agents}
            currentConversationId={currentConversationId}
            onSelect={selectConversation}
            preferenceScope={conversationListScope}
          />
          <Pagination {...conversationPagination} pageSize={20} onPageChange={conversationPagination.setPage} />
          {conversations.length === 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', padding: '0 16px 16px', color: 'var(--text-dim)', gap: 6 }}>
              <MessageSquare size={28} style={{ opacity: 0.3 }} />
              <span style={{ fontSize: 12 }}>{visibleGroups.length ? '暂无单独对话' : '暂无对话'}</span>
              <span style={{ fontSize: 10, opacity: 0.6 }}>点击「新对话」选择 Agent 开始</span>
            </div>
          )}
        </aside>

        {/* ── 右栏：会话详情 ───────────────────────────────── */}
        <div className="conversation-pane">
          {currentGroup && userId ? <GroupChat key={`${conversationListScope}:${currentGroup.id}`}
            group={currentGroup} userId={userId} agents={agents}
            onBack={() => { selectGroup(null); requestAnimationFrame(() => createGroupButton.current?.focus()); }} /> : <>
          <div className="panel" style={{ padding: 'var(--s2) var(--s3)' }}>
            <div className="toolbar">
              <span className="chip">{currentAgent ? currentAgent.name : '未选会话'}</span>
              {currentConv?.channel_type === 'web' && currentConversationId && (
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                  <span>本轮由</span>
                  <select aria-label="选择本轮对话 Agent" className="input" value={currentAgentId || ''}
                    disabled={conversationReadOnly || loading}
                    onChange={(event) => { setHandoffError(null); setCurrentAgent(Number(event.target.value)); }}>
                    {agents.filter((agent) => agent.status !== 'archived' && agent.status !== 'disabled')
                      .map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
                  </select>
                  {currentAgentId && currentAgentId !== currentConv.agent_id && (
                    <button type="button" className="btn btn-ghost btn-sm" disabled={defaultAgentBusy}
                      onClick={async () => {
                        setDefaultAgentBusy(true);
                        try {
                          const ok = await setConversationDefaultAgent(currentConv.id, currentAgentId);
                          setHandoffError(ok ? null : '保存会话默认 Agent 失败');
                        } finally { setDefaultAgentBusy(false); }
                      }}>
                      {defaultAgentBusy ? '保存中' : '设为会话默认'}
                    </button>
                  )}
                </label>
              )}
              {handoffError && <span role="alert" className="chip warn">{handoffError}</span>}
              <span className={`chip ${reachability.state === 'offline' ? 'warn' : reachability.state === 'online' ? 'ok' : ''}`}>
                {reachability.label}
              </span>
              {archived && <span className="chip warn">已归档 · 只读</span>}
              {channelReadOnly && <span className="chip warn">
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
              {canDeleteConversation && <button type="button" className="btn btn-danger btn-sm"
                disabled={deleteBusy}
                onClick={() => setDeleteConfirmOpen(true)}>
                删除会话
              </button>}
            </div>
          </div>

          <div className="conversation-chat-slot">
            {currentAgentId && currentAgent ? (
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
              <div style={{
                display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
                height: '100%', minHeight: 320, color: 'var(--text-dim)', gap: 12,
                background: 'var(--bg-card)', borderRadius: 8, border: '1px solid var(--border)',
              }}>
                <MessageSquare size={40} style={{ opacity: 0.2 }} />
                <span style={{ fontSize: 14 }}>选择一个 Agent 开始对话</span>
                <span style={{ fontSize: 11, opacity: 0.5 }}>左侧选择已有对话，或点击「新对话」</span>
                <button
                  type="button"
                  onClick={() => setShowAgentPicker(true)}
                  className="btn btn-primary btn-sm"
                >
                  <Plus size={13} /> 新对话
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
