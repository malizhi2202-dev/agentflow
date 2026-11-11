import { create } from 'zustand';
import type { Conversation, Message as ChatMessage } from '../components/chat/types';

/**
 * 会话/消息类型单一事实源 = `components/chat/types.ts`（页面、拆件、store 共用一份）。
 * 这里只做视图层的会话编排：拉列表 / 选会话 / 发消息 / 轮询新消息。
 *
 * 四语义（私密 / 一条消息=一个 run / 离线 queued / 归档只读）的判定与文案
 * 都在 `components/chat/chatSemantics.ts`，store 不重复实现一遍。
 */
export type { Conversation, ChatMessage };

interface ChatState {
  conversations: Conversation[];
  currentConversationId: number | null;
  currentAgentId: number | null;
  messages: ChatMessage[];
  loading: boolean;
  error: string | null;

  loadConversations: () => Promise<void>;
  selectConversation: (conv: Conversation) => void;
  createConversation: (agentId: number) => Promise<Conversation | null>;
  sendMessage: (content: string) => Promise<void>;
  loadMessages: (sinceId?: number) => void;
  pollMessages: () => void;
  clearError: () => void;
}

export const useChat = create<ChatState>((set, get) => ({
  conversations: [],
  currentConversationId: null,
  currentAgentId: null,
  messages: [],
  loading: false,
  error: null,

  loadConversations: async () => {
    try {
      const response = await fetch('/api/chat/conversations');
      const data = await response.json();
      set({ conversations: Array.isArray(data) ? data : [] });
    } catch {
      // Preserve the last loaded conversation list if refresh fails.
    }
  },

  selectConversation: (conv: Conversation) => {
    set({
      currentConversationId: conv.id,
      currentAgentId: conv.agent_id,
      messages: [],
      error: null,
    });
    get().loadMessages();
  },

  createConversation: async (agentId: number) => {
    try {
      const r = await fetch('/api/chat/conversations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_id: agentId }),
      });
      const conv = await r.json();
      if (conv.id) {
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

  sendMessage: async (content: string) => {
    const { currentAgentId, currentConversationId } = get();
    if (!currentAgentId) return;
    set({ loading: true, error: null });

    // optimistic UI: add user message
    const tempUserMsg: ChatMessage = {
      id: Date.now(),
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
        body: JSON.stringify({ content, conversation_id: currentConversationId }),
      });
      const data = await r.json();

      if (data.ok) {
        const newMsgs: ChatMessage[] = [data.user_message, data.agent_message].filter(Boolean);
        set(s => ({
          messages: [...s.messages.filter(m => m.id !== tempUserMsg.id), ...newMsgs],
          loading: false,
          currentConversationId: data.conversation_id,
        }));
        if (data.agent_message?.status === 'error') {
          set({ error: data.agent_message.content });
        }
        // refresh conversation list
        get().loadConversations();
      } else {
        set({
          loading: false,
          error: data.detail || '发送失败',
        });
      }
    } catch (e: any) {
      set({ loading: false, error: '网络错误: ' + (e.message || '') });
    }
  },

  loadMessages: (sinceId?: number) => {
    const { currentConversationId } = get();
    if (!currentConversationId) return;
    let url = '/api/chat/' + currentConversationId + '/messages?limit=100';
    if (sinceId) url += '&since_id=' + sinceId;
    fetch(url)
      .then(r => r.json())
      .then(data => {
        if (Array.isArray(data)) {
          set(s => sinceId ? { messages: [...s.messages, ...data] } : { messages: data });
        }
      })
      .catch(() => {});
  },

  pollMessages: () => {
    const { currentConversationId, messages } = get();
    if (!currentConversationId) return;
    const lastId = messages.length > 0 ? messages[messages.length - 1].id : 0;
    get().loadMessages(lastId);
  },

  clearError: () => set({ error: null }),
}));
