/**
 * 对话中心的视图类型（单一事实源）。
 *
 * 为什么单独一个文件：`Message` / `Conversation` 既要被 store 用、又要被 ChatWindow 与
 * 拆分出来的 chat/* 组件用。此前它们写死在 ChatWindow.tsx 与 stores/chat.ts 两处，
 * 语义类拆件后会出现第三处副本；这里收口成一份，ChatWindow 只做 `export type` 转发
 * （既有用例仍可 `import type { Message } from '../components/ChatWindow'`）。
 */

export type ChatRole = 'user' | 'agent' | 'system';

/** 一条对话消息。**一条消息 = 一个 run**，所以 run 的状态就挂在这条消息上。 */
export interface Message {
  id: number;
  agent_id?: number | null;
  role: ChatRole;
  content: string;
  /**
   * 后端 `messages.status`（`models/message.py:MSG_STATUSES = pending/processing/done/error`）。
   * 保留原始字符串而不是收窄成枚举：后端加状态值时页面不该崩，映射见 chatSemantics.runStateOf。
   */
  status: string;
  created_at: string;
  /**
   * run 标识。后端 messages 表暂无 run_id 列 → 可空，缺省由消息 id 承载
   * 缺省时由 chatSemantics.runLabel 使用消息 id 作为标识。
   */
  run_id?: string | null;
  /** Requested/actual runtime and safe fallback reason, joined from ChatRun history. */
  runtime_trace?: {
    requested?: string | null;
    actual?: string | null;
    fallback_from?: string | null;
    fallback_reason?: string | null;
  } | null;
  /** 失败原因。后端 `chat_service` 只把原始 error 放在响应体，消息行本身可空 → 可空。 */
  failure_reason?: string | null;
  /** Decision model result, present only when the current user's chat_triage binding ran. */
  decision?: {
    kind?: 'simple_task' | string;
    fallback_reason?: string;
    source?: string;
    intent?: 'direct_answer' | 'workspace_action' | 'scene_invocation' | string;
    probabilities?: Record<string, number>;
    confidence?: number;
    model_id?: number;
    latency_ms?: number;
    task_type?: string;
    status?: string;
    artifact?: { filename: string; content: string };
    project_file_operation_id?: string;
    write_error?: string;
    simple_task?: {
      task_type: string;
      model_id: number;
      latency_ms: number;
      status: string;
      artifact?: { filename: string; content: string };
      project_file_operation_id?: string;
      write_error?: string;
    };
  } | null;
  /** Server-persisted follow-up prompts attached to this assistant turn. */
  quick_actions?: { label: string; prompt: string; primary?: boolean }[];
}

export interface Conversation {
  id: number;
  kind?: 'direct' | 'group';
  workspace_id?: number;
  agent_id: number | null;
  owner_id: string;
  channel_type: string;
  title: string;
  pinned?: boolean;
  pinned_at?: string | null;
  unread_count?: number;
  has_unread?: boolean;
  last_message?: Message | null;
  created_at: string;
  updated_at: string;
  /** 归档时间；服务端拒绝新消息，历史仍可读取。 */
  archived_at?: string | null;
  /** Persisted default for optional chat intent triage; defaults off. */
  decision_model_enabled?: boolean;
}

export interface GroupConversation extends Conversation {
  kind: 'group';
  workspace_id: number;
}

export interface GroupMember {
  id: number;
  conversation_id: number;
  member_kind: 'user' | 'agent';
  user_id: string | null;
  agent_id: number | null;
  role: 'owner' | 'admin' | 'member';
  membership_version: number;
  left_at: string | null;
}

export interface GroupAgentGrant {
  agent_id: number;
  status: 'authorized';
  capabilities: string[];
  version: number;
}

export interface GroupUserOption { user_id: string; name: string }

export interface GroupMessage extends Message {
  conversation_id: number;
  sender_user_id: string | null;
  reply_to_message_id: number | null;
  client_message_id: string | null;
  mentions: number[];
  mention_all: boolean;
  attachments?: GroupAttachment[];
}
export interface GroupAttachment {
  id: string;
  conversation_id: number;
  message_id: number | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: string;
  download_url: string;
}
export interface GroupUpload {
  localId: string;
  filename: string;
  status: 'uploading' | 'uploaded' | 'error';
  file?: File;
  attachment?: GroupAttachment;
  error?: string;
}
export interface GroupMessagePage {
  messages: GroupMessage[];
  has_more: boolean;
  next_before_id: number | null;
  next_after_id: number | null;
  event_watermark: number;
}
export interface GroupUnread {
  unread_count: number;
  last_read_message_id: number;
  event_watermark: number;
}
export interface GroupMessageDraft {
  content: string;
  mentions: number[];
  mention_all: boolean;
  reply_to_message_id: number | null;
  attachment_ids?: string[];
}

/** 会话列表/切换器需要的 Agent 最小字段（`GET /api/agents` 的 to_dict 子集）。 */
export interface AgentLite {
  owner_id?: string;
  visibility?: string;
  id: number;
  workspace_id?: number | null;
  name: string;
  status?: string;
  runtime?: string;
  execution_mode?: 'cli' | 'provider';
  model_name?: string;
}

/** 运行时注册表行（`GET /api/runtimes`，services/runtime_registry.list_runtimes）。 */
export interface RuntimeLite {
  id: number;
  cli: string;
  status: 'online' | 'offline';
  machine_name?: string;
}

/** 项目最小字段（`GET /api/projects` 的 to_dict 子集）。 */
export interface ProjectLite {
  id: number;
  name: string;
  description?: string | null;
  status?: string;
}
