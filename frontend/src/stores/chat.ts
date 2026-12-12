import { create } from 'zustand';
import type { Conversation, GroupConversation, GroupUnread, Message as ChatMessage } from '../components/chat/types';
import { useAuth } from './auth';
import { getActiveWorkspaceId } from '../lib/workspaceContext';
import { dedupedFetch } from '../utils/requestDedup';

/**
 * 会话/消息类型单一事实源 = `components/chat/types.ts`（页面、拆件、store 共用一份）。
 * 这里只做视图层的会话编排：拉列表 / 选会话 / 发消息 / 轮询新消息。
 *
 * 四语义（私密 / 一条消息=一个 run / 离线 queued / 归档只读）的判定与文案
 * 都在 `components/chat/chatSemantics.ts`，store 不重复实现一遍。
 */
export type { Conversation, ChatMessage };

let conversationListVersion = 0;
let groupListVersion = 0;
let historyRequest: AbortController | null = null;

export function cancelHistoryRead() {
  historyRequest?.abort();
  historyRequest = null;
}

function singleFlight(read: () => Promise<void>, version: () => number) {
  let active: { key: string; result: Promise<void> } | undefined;
  const scope = () => JSON.stringify([useAuth.getState().currentUser?.id, getActiveWorkspaceId(), version()]);
  return () => {
    if (active?.key === scope()) return active.result;
    const result = read().finally(() => {
      if (active?.result === result) active = undefined;
    });
    active = { key: scope(), result };
    return result;
  };
}

export class GroupRequestError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

/** 群权限与成员身份需要即时核验，不复用通用请求层的五秒缓存。 */
export async function groupRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const userId = useAuth.getState().currentUser?.id;
  const workspaceId = getActiveWorkspaceId();
  if (!userId) throw new GroupRequestError('请先登录', 401);
  const response = await dedupedFetch(path, { ...options, cache: 'no-store',
    headers: { ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...options.headers } });
  const payload = response.status === 204 ? null : await response.json().catch(() => null);
  if (useAuth.getState().currentUser?.id !== userId || getActiveWorkspaceId() !== workspaceId) {
    throw new GroupRequestError('账号或工作区已切换，请重新打开群', 0);
  }
  if (!response.ok) throw new GroupRequestError(
    typeof payload?.detail === 'string' ? payload.detail : `群操作失败 (${response.status})`, response.status);
  return payload as T;
}

interface ChatState {
  userId: string | null;
  groups: GroupConversation[];
  groupUnread: Record<number, GroupUnread>;
  setGroupUnread: (id: number, unread: GroupUnread) => void;
  currentGroupId: number | null;
  groupsWorkspaceId: number | null;
  groupsLoading: boolean;
  groupsError: string | null;
  loadGroups: () => Promise<void>;
  createGroup: (title: string) => Promise<GroupConversation | null>;
  selectGroup: (id: number | null) => void;
  forgetGroup: (id: number) => void;
  conversations: Conversation[];
  currentConversationId: number | null;
  currentAgentId: number | null;
  setCurrentAgent: (agentId: number) => void;
  setConversationDefaultAgent: (conversationId: number, agentId: number) => Promise<boolean>;
  messages: ChatMessage[];
  listStatus: 'loading' | 'failed' | 'ready';
  historyStatus: 'loading' | 'failed' | 'ready';
  loading: boolean;
  error: string | null;

  loadConversations: () => Promise<void>;
  selectConversation: (conv: Conversation) => void;
  createConversation: (agentId: number) => Promise<Conversation | null>;
  setConversationArchived: (conversationId: number, archived: boolean) => Promise<boolean>;
  setConversationPinned: (conversationId: number, pinned: boolean) => Promise<boolean>;
  markConversationRead: (conversationId: number) => Promise<boolean>;
  deleteConversation: (conversationId: number) => Promise<boolean>;
  renameConversation: (conversationId: number, title: string) => Promise<string | null>;
  stopRun: (agentMessageId: number) => Promise<{ restore_to_input: boolean; content: string } | null>;
  sendMessage: (content: string, useDecisionModel?: boolean, swarmAgentIds?: number[]) => Promise<number | undefined>;
  setDecisionModelPreference: (conversationId: number, enabled: boolean) => Promise<boolean>;
  loadMessages: (sinceId?: number) => void;
  pollMessages: () => void;
  clearError: () => void;
}

export const useChat = create<ChatState>((set, get) => ({
  // Auth may already be ready on a lazy import or Vite hot update.
  userId: useAuth.getState().currentUser?.id ?? null,
  groups: [], groupUnread: {}, currentGroupId: null, groupsWorkspaceId: null, groupsLoading: false, groupsError: null,
  setGroupUnread: (id, unread) => set(state => {
    const previous = state.groupUnread[id];
    if (previous && (unread.event_watermark < previous.event_watermark
      || unread.last_read_message_id < previous.last_read_message_id)) return {};
    return { groupUnread: { ...state.groupUnread, [id]: unread } };
  }),
  loadGroups: singleFlight(async () => {
    const userId = useAuth.getState().currentUser?.id;
    const workspaceId = getActiveWorkspaceId();
    if (!userId || get().userId !== userId) return;
    const version = ++groupListVersion;
    set(state => ({ groupsLoading: true, groupsError: null, groupsWorkspaceId: workspaceId,
      ...(state.groupsWorkspaceId !== workspaceId ? { groups: [], groupUnread: {}, currentGroupId: null } : {}) }));
    try {
      const groups = await groupRequest<GroupConversation[]>('/api/chat/groups', { signal: AbortSignal.timeout(15000) });
      if (!listScopeCurrent()) return;
      if (!Array.isArray(groups)) throw new Error('群列表格式不正确');
      set(state => ({ groups: groups.filter(group => group.kind === 'group'), groupsLoading: false,
        groupsError: state.currentGroupId && !groups.some(group => group.id === state.currentGroupId)
          ? '此群已不可访问，请选择其他会话' : null,
        currentGroupId: groups.some(group => group.id === state.currentGroupId) ? state.currentGroupId : null }));
      // 现有接口逐群读取；每批四个请求，避免群数量变多时同时打开无界连接。
      for (let start = 0; start < groups.length && listScopeCurrent(); start += 4) {
        await Promise.all(groups.slice(start, start + 4).map(async group => {
          try {
            const unread = await groupRequest<GroupUnread>(`/api/chat/groups/${group.id}/unread`, { signal: AbortSignal.timeout(12000) });
            if (listScopeCurrent() && typeof unread.unread_count === 'number') get().setGroupUnread(group.id, unread);
          } catch { /* 单群未读失败不覆盖最后确认的读位置；下一轮列表复核成员资格。 */ }
        }));
      }
    } catch (error) {
      if (version !== groupListVersion || get().userId !== userId || getActiveWorkspaceId() !== workspaceId) return;
      const denied = error instanceof GroupRequestError && [401, 403, 404].includes(error.status);
      set({ groupsLoading: false, groupsError: error instanceof Error ? error.message : '加载群失败',
        ...(denied ? { groups: [], groupUnread: {}, currentGroupId: null } : {}) });
    }
    function listScopeCurrent() {
      return version === groupListVersion && get().userId === userId && getActiveWorkspaceId() === workspaceId;
    }
  }, () => groupListVersion),
  createGroup: async (title) => {
    const userId = useAuth.getState().currentUser?.id;
    const workspaceId = getActiveWorkspaceId();
    if (!userId || get().userId !== userId) return null;
    set({ groupsError: null });
    try {
      const group = await groupRequest<GroupConversation>('/api/chat/groups', {
        method: 'POST', body: JSON.stringify({ title: title.trim() }),
      });
      ++groupListVersion;
      set(state => ({ groups: [group, ...(state.groupsWorkspaceId === workspaceId
        ? state.groups.filter(item => item.id !== group.id) : [])],
        groupsWorkspaceId: workspaceId, groupsLoading: false }));
      get().selectGroup(group.id);
      return group;
    } catch (error) {
      if (get().userId === userId && getActiveWorkspaceId() === workspaceId) {
        set({ groupsError: error instanceof Error ? error.message : '创建群失败' });
      }
      return null;
    }
  },
  selectGroup: (id) => {
    if (id !== null && (!get().groups.some(group => group.id === id)
      || get().groupsWorkspaceId !== getActiveWorkspaceId()
      || get().userId !== useAuth.getState().currentUser?.id)) return;
    set({ currentGroupId: id, currentConversationId: null, currentAgentId: null,
      messages: [], loading: false, error: null });
  },
  forgetGroup: (id) => {
    ++groupListVersion;
    set(state => ({ groups: state.groups.filter(group => group.id !== id),
      currentGroupId: state.currentGroupId === id ? null : state.currentGroupId }));
  },
  conversations: [],
  currentConversationId: null,
  currentAgentId: null,
  setCurrentAgent: (agentId) => {
    const conversation = get().conversations.find((item) => item.id === get().currentConversationId);
    if (conversation?.channel_type === 'web') set({ currentAgentId: agentId });
  },
  setConversationDefaultAgent: async (conversationId, agentId) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const conversation = get().conversations.find((item) => item.id === conversationId);
    if (!userId || get().userId !== userId || conversation?.owner_id !== userId
        || conversation.channel_type !== 'web') return false;
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/default-agent`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_id: agentId }),
      });
      if (!response.ok || get().userId !== userId
          || useAuth.getState().currentUser?.id !== userId) return false;
      set((state) => ({ conversations: state.conversations.map((item) =>
        item.id === conversationId ? { ...item, agent_id: agentId } : item) }));
      return true;
    } catch { return false; }
  },
  setDecisionModelPreference: async (conversationId, enabled) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const conversation = get().conversations.find((item) => item.id === conversationId);
    if (!userId || get().userId !== userId || conversation?.owner_id !== userId
        || conversation.channel_type !== 'web') return false;
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/decision-model-preference`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      const payload = await response.json().catch(() => ({}));
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) return false;
      if (!response.ok) {
        set({ error: payload.detail || '保存决策模型会话偏好失败' });
        return false;
      }
      set((state) => ({ error: null, conversations: state.conversations.map((item) =>
        item.id === conversationId ? { ...item, decision_model_enabled: payload.decision_model_enabled === true } : item) }));
      return true;
    } catch {
      if (get().userId === userId && useAuth.getState().currentUser?.id === userId) {
        set({ error: '网络错误：保存决策模型会话偏好失败' });
      }
      return false;
    }
  },
  messages: [],
  loading: false,
  error: null,

  historyStatus: 'ready',
  listStatus: 'ready',
  loadConversations: singleFlight(async () => {
    const userId = useAuth.getState().currentUser?.id || null;
    if (!userId || get().userId !== userId) return;
    const workspace = getActiveWorkspaceId();
    const listVersion = ++conversationListVersion;
    const current = () => workspace === getActiveWorkspaceId() && listVersion === conversationListVersion &&
      get().userId === userId && useAuth.getState().currentUser?.id === userId;
    if (!get().conversations.length && get().listStatus !== 'failed') set({ listStatus: 'loading' });
    try {
      const response = await fetch('/api/chat/conversations', { signal: AbortSignal.timeout(15000) });
      if (response.ok === false) throw new Error('list unavailable');
      const data = await response.json();
      if (!current()) return;
      if (!Array.isArray(data)) throw new Error('invalid list');
      set({ listStatus: 'ready', conversations: data
        .filter((conv: Conversation) => conv.owner_id === userId)
        .map((conv: Conversation) => ({ ...conv, unread_count: conv.unread_count || 0,
          has_unread: conv.has_unread ?? (conv.unread_count || 0) > 0 })) });
    } catch {
      if (current()) set({ listStatus: 'failed' });
    }
  }, () => conversationListVersion),

  selectConversation: (conv: Conversation) => {
    const userId = useAuth.getState().currentUser?.id || null;
    if (!userId || get().userId !== userId || conv.owner_id !== userId || conv.kind === 'group') return;
    cancelHistoryRead();
    set({
      historyStatus: 'loading',
      currentGroupId: null,
      currentConversationId: conv.id,
      currentAgentId: conv.agent_id,
      messages: [],
      loading: false,
      error: null,
    });
    get().loadMessages();
  },

  createConversation: async (agentId: number) => {
    const userId = useAuth.getState().currentUser?.id || null;
    if (!userId || get().userId !== userId) return null;
    try {
      const r = await fetch('/api/chat/conversations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_id: agentId }),
      });
      const conv = await r.json();
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) return null;
      if (conv.id && conv.owner_id === userId) {
        ++conversationListVersion;
        const newConv: Conversation = {
          id: conv.id,
          agent_id: conv.agent_id,
          owner_id: conv.owner_id,
          channel_type: conv.channel_type || 'web',
          title: conv.title || '新对话',
          created_at: conv.created_at,
          updated_at: conv.updated_at,
        };
        set(s => ({ conversations: [newConv, ...s.conversations] }));
        get().selectConversation(newConv);
        return newConv;
      }
      return null;
    } catch {
      return null;
    }
  },

  setConversationArchived: async (conversationId: number, archived: boolean) => {
    const userId = useAuth.getState().currentUser?.id || null;
    if (!userId || get().userId !== userId ||
        !get().conversations.some(conv => conv.id === conversationId && conv.owner_id === userId)) return false;
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/archive`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ archived }),
      });
      const data = await response.json();
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) return false;
      if (!response.ok) {
        const detail = typeof data.detail === 'string' ? data.detail
          : typeof data.detail?.message === 'string' ? data.detail.message : '会话状态更新失败';
        if (archived && response.status === 409 && data.detail?.conversation_archived === true) {
          // The server commits the read-only archive before waiting for active
          // runs to stop, so a 409 still means the composer must be locked.
          ++conversationListVersion;
          set(state => ({ conversations: state.conversations.map(conv =>
            conv.id === conversationId && conv.owner_id === userId
              ? { ...conv, archived_at: conv.archived_at || new Date().toISOString() } : conv),
          error: detail }));
          return false;
        }
        if (get().currentConversationId === conversationId) set({ error: detail });
        return false;
      }
      if (data.id !== conversationId || data.owner_id !== userId) {
        if (get().currentConversationId === conversationId) set({ error: '会话状态响应不匹配' });
        return false;
      }
      if (archived !== Boolean(data.archived_at)) {
        if (get().currentConversationId === conversationId) set({ error: '会话状态响应不匹配' });
        return false;
      }
      ++conversationListVersion;
      set(state => ({ conversations: state.conversations.map(conv =>
        conv.id === conversationId ? { ...conv, archived_at: data.archived_at } : conv),
        error: state.currentConversationId === conversationId ? null : state.error }));
      return true;
    } catch (error: any) {
      if (get().userId === userId && get().currentConversationId === conversationId) {
        set({ error: `网络错误: ${error.message || '会话状态更新失败'}` });
      }
      return false;
    }
  },

  setConversationPinned: async (conversationId: number, pinned: boolean) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const current = get().conversations.find(conv => conv.id === conversationId);
    if (!userId || get().userId !== userId || !current || current.owner_id !== userId) return false;
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/pin`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pinned }),
      });
      const data = await response.json();
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) return false;
      if (!response.ok) {
        if (get().currentConversationId === conversationId) {
          set({ error: data.detail || '会话置顶状态更新失败' });
        }
        return false;
      }
      if (data.id !== conversationId || data.owner_id !== userId || data.pinned !== pinned) {
        if (get().currentConversationId === conversationId) set({ error: '会话置顶响应不匹配' });
        return false;
      }
      ++conversationListVersion;
      set(state => ({ conversations: state.conversations.map(conv =>
        conv.id === conversationId && conv.owner_id === userId
          ? { ...conv, pinned: data.pinned, pinned_at: data.pinned_at } : conv),
      error: state.currentConversationId === conversationId ? null : state.error }));
      await get().loadConversations();
      return true;
    } catch (error: any) {
      if (get().userId === userId && get().currentConversationId === conversationId) {
        set({ error: `网络错误: ${error.message || '会话置顶状态更新失败'}` });
      }
      return false;
    }
  },

  markConversationRead: async (conversationId: number) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const current = get().conversations.find(conv => conv.id === conversationId);
    if (!userId || get().userId !== userId || !current || current.owner_id !== userId) return false;
    if (!(current.unread_count || 0)) return true;
    ++conversationListVersion;
    set(state => ({ conversations: state.conversations.map(conv =>
      conv.id === conversationId && conv.owner_id === userId
        ? { ...conv, unread_count: 0, has_unread: false } : conv) }));
    try {
      const response = await fetch('/api/chat/conversations/' + conversationId + '/read', { method: 'POST' });
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) return false;
      if (!response.ok) {
        await get().loadConversations();
        if (get().currentConversationId === conversationId) set({ error: '会话已读状态更新失败' });
        return false;
      }
      return true;
    } catch (error: any) {
      if (get().userId === userId && useAuth.getState().currentUser?.id === userId) {
        await get().loadConversations();
        if (get().currentConversationId === conversationId) {
          set({ error: "网络错误: " + (error.message || '会话已读状态更新失败') });
        }
      }
      return false;
    }
  },

  deleteConversation: async (conversationId: number) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const target = get().conversations.find(conv => conv.id === conversationId);
    if (!userId || get().userId !== userId || !target || target.owner_id !== userId) return false;
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}`, { method: 'DELETE' });
      let data: any = null;
      try { data = await response.json(); } catch { /* DELETE may return 204. */ }
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) return false;
      if (!response.ok) {
        const detail = typeof data?.detail === 'string' ? data.detail
          : typeof data?.detail?.message === 'string' ? data.detail.message : '会话删除失败';
        if (get().currentConversationId === conversationId) {
          set(state => ({ conversations: response.status === 409
            && data?.detail?.conversation_archived === true
            ? state.conversations.map(conv => conv.id === conversationId && conv.owner_id === userId
              ? { ...conv, archived_at: conv.archived_at || new Date().toISOString() } : conv)
            : state.conversations,
          error: detail }));
        }
        return false;
      }
      ++conversationListVersion;
      set(state => {
        const deletingCurrent = state.currentConversationId === conversationId;
        return {
          conversations: state.conversations.filter(conv => conv.id !== conversationId || conv.owner_id !== userId),
          ...(deletingCurrent ? {
            currentConversationId: null, currentAgentId: null, messages: [], loading: false, error: null,
          } : {}),
        };
      });
      return true;
    } catch (error: any) {
      if (get().userId === userId && get().currentConversationId === conversationId) {
        set({ error: `网络错误: ${error.message || '会话删除失败'}` });
      }
      return false;
    }
  },

  renameConversation: async (conversationId: number, title: string) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const current = get().conversations.find(conv => conv.id === conversationId);
    const normalized = title.trim();
    if (!userId || get().userId !== userId || !current || current.owner_id !== userId) {
      return '当前用户无权修改此会话';
    }
    if (!normalized || normalized.length > 120) return '标题必须为 1 到 120 个字符';
    if (normalized === current.title) return null;
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/title`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: normalized }),
      });
      const data = await response.json();
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId) {
        return '用户已切换，请重新加载会话';
      }
      if (!response.ok) return data.detail || '会话标题更新失败';
      if (data.id !== conversationId || data.owner_id !== userId || data.title !== normalized) {
        return '会话标题响应不匹配';
      }
      ++conversationListVersion;
      set(state => ({ conversations: state.conversations.map(conv =>
        conv.id === conversationId && conv.owner_id === userId ? { ...conv, title: normalized } : conv),
        error: state.currentConversationId === conversationId ? null : state.error }));
      return null;
    } catch (error: any) {
      return `网络错误: ${error.message || '会话标题更新失败'}`;
    }
  },

  stopRun: async (agentMessageId: number) => {
    const userId = useAuth.getState().currentUser?.id || null;
    const conversationId = get().currentConversationId;
    if (!userId || get().userId !== userId || !conversationId ||
        !get().conversations.some(conv => conv.id === conversationId && conv.owner_id === userId) ||
        !get().messages.some(message => message.id === agentMessageId && message.role === 'agent'
          && (message.status === 'pending' || message.status === 'processing'))) return null;
    try {
      const response = await fetch(`/api/chat/runs/${agentMessageId}/stop`, { method: 'POST' });
      const data = await response.json();
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId ||
          get().currentConversationId !== conversationId) return null;
      if (!response.ok) {
        set({ error: data.detail || '停止运行失败' });
        return null;
      }
      if (data.restore_to_input) {
        const removed = new Set<number>(data.removed_message_ids || []);
        set(state => ({ messages: state.messages.filter(message => !removed.has(message.id)), error: null }));
      }
      return { restore_to_input: data.restore_to_input === true, content: String(data.content || '') };
    } catch (error: any) {
      if (get().userId === userId && get().currentConversationId === conversationId) {
        set({ error: `网络错误: ${error.message || '停止运行失败'}` });
      }
      return null;
    }
  },

  sendMessage: async (content: string, useDecisionModel?: boolean, swarmAgentIds?: number[]) => {
    const { currentAgentId, currentConversationId } = get();
    const userId = useAuth.getState().currentUser?.id || null;
    if (!currentAgentId || !userId || get().userId !== userId) return;
    set({ loading: true, error: null });

    // optimistic UI: add user message
    const tempUserMsg: ChatMessage = {
      id: -Date.now() - Math.floor(Math.random() * 1000),
      role: 'user',
      content,
      status: 'done',
      created_at: new Date().toISOString(),
    };
    set(s => ({ messages: [...s.messages, tempUserMsg] }));

    try {
      const r = await fetch('/api/agents/' + currentAgentId + '/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content, conversation_id: currentConversationId, async: true,
          ...(typeof useDecisionModel === 'boolean' ? { use_decision_model: useDecisionModel } : {}),
          ...(swarmAgentIds && swarmAgentIds.length > 1 ? { swarm_agent_ids: swarmAgentIds } : {}) }),
      });
      const data = await r.json();
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId ||
          get().currentConversationId !== currentConversationId || get().currentAgentId !== currentAgentId) return;

      if (r.ok && data.ok) {
        const newMsgs: ChatMessage[] = [data.user_message, data.agent_message].filter(Boolean);
        set(s => ({
          messages: [...s.messages.filter(m => m.id !== tempUserMsg.id && !newMsgs.some(next => next.id === m.id)), ...newMsgs],
          loading: false,
          currentConversationId: data.conversation_id,
        }));
        if (data.agent_message?.status === 'error') {
          set({ error: data.agent_message.content });
        }
        // refresh conversation list
        get().loadConversations();
        return data.agent_message?.id as number | undefined;
      } else {
        set(s => ({
          messages: s.messages.filter(m => m.id !== tempUserMsg.id),
          loading: false,
          error: data.detail || '发送失败',
        }));
        get().loadMessages();
      }
    } catch (e: any) {
      if (get().userId !== userId || useAuth.getState().currentUser?.id !== userId ||
          get().currentConversationId !== currentConversationId || get().currentAgentId !== currentAgentId) return;
      set(s => ({ messages: s.messages.filter(m => m.id !== tempUserMsg.id),
        loading: false, error: '网络错误: ' + (e.message || '') }));
      get().loadMessages();
    }
  },

  loadMessages: (sinceId?: number) => {
    const { currentConversationId } = get();
    const userId = useAuth.getState().currentUser?.id || null;
    if (!currentConversationId || !userId || get().userId !== userId) return;
    let url = '/api/chat/' + currentConversationId + '/messages?limit=100';
    if (sinceId) url += '&since_id=' + sinceId;
    if (historyRequest) return;
    const controller = new AbortController();
    const workspace = getActiveWorkspaceId();
    historyRequest = controller;
    const timer = setTimeout(() => controller.abort(), 12000);
    fetch(url, { signal: controller.signal })
      .then(r => {
        if (r.ok === false) throw new Error('history unavailable');
        return r.json();
      })
      .then(data => {
        if (historyRequest !== controller || workspace !== getActiveWorkspaceId() ||
            get().userId !== userId || get().currentConversationId !== currentConversationId ||
            useAuth.getState().currentUser?.id !== userId) return;
        if (!Array.isArray(data)) throw new Error('invalid history');
        if (data.length || get().historyStatus !== 'ready') {
          set(s => {
            const byId = new Map<number, ChatMessage>();
            for (const message of s.messages) byId.set(message.id, message);
            for (const message of data as ChatMessage[]) byId.set(message.id, message);
            const nextMessages = [...byId.values()].filter(message => message.status !== 'cancelled')
              .sort((a, b) => a.id - b.id);
            return { messages: nextMessages, historyStatus: 'ready' };
          });
        }
      })
      .catch(() => {
        if (historyRequest === controller && workspace === getActiveWorkspaceId() &&
            get().historyStatus === 'loading') set({ historyStatus: 'failed' });
      })
      .finally(() => {
        clearTimeout(timer);
        if (historyRequest === controller) historyRequest = null;
      });
  },

  pollMessages: () => {
    const { currentConversationId, messages } = get();
    if (!currentConversationId) return;
    const lastId = messages.length > 0 ? messages[messages.length - 1].id : 0;
    // processing/pending 行会原地更新，消息 ID 不变；从最早未完成行的前一条开始重取。
    const unfinishedIds = messages.filter(m => m.status === 'processing' || m.status === 'pending').map(m => m.id);
    const sinceId = unfinishedIds.length ? Math.max(0, Math.min(...unfinishedIds) - 1) : lastId;
    get().loadMessages(sinceId);
  },

  clearError: () => set({ error: null }),
}));

useChat.subscribe((state, previous) => {
  if (state.currentConversationId !== previous.currentConversationId || state.userId !== previous.userId) {
    cancelHistoryRead();
  }
});

// 身份变化时同步清空会话内存；旧账号的异步响应也会被上面的 userId 检查丢弃。
useAuth.subscribe((state, previous) => {
  const userId = state.currentUser?.id || null;
  if (userId === (previous.currentUser?.id || null)) return;
  ++conversationListVersion;
  ++groupListVersion;
  useChat.setState({ userId, listStatus: 'ready', historyStatus: 'ready', conversations: [], currentConversationId: null,
    currentAgentId: null, messages: [], loading: false, error: null,
    groups: [], groupUnread: {}, currentGroupId: null, groupsWorkspaceId: null, groupsLoading: false, groupsError: null });
});
