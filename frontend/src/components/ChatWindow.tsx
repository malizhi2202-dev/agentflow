import { useTranslation } from '../language';
/**
 * 对话窗口（消息流 + 输入区）。
 *
 * 三条硬语义都落在这一层，因为它们是「一次发送」的前后关系，拆到页面层就看不见闭环：
 *   ② 一条消息 = 一个 run：每条消息行挂 run 标识 + run 状态（queued/running/done/failed），
 *      失败行给出原因（后端 detail / 消息正文原样透传）。
 *   ③ 运行时离线 → queued 等待上线：顶部排队提示条 + 消息行的 queued 文案。
 *   ④ 归档 = 只读 · Agent 不可运行禁发：输入框与发送按钮同时禁用，并写明原因。
 *
 * 复用方须知：`ProjectDetail` / `AgentDetail` 也在用这个组件，所以新 prop 全部可选，
 * 默认行为与以前完全一致（未传 readOnly / agent 时输入区照旧可用）。
 */
import { useState, useRef, useEffect } from 'react';
import { Send, RefreshCw, AlertCircle, Lock, Download, Sparkles } from 'lucide-react';
import type { AgentLite, Message } from './chat/types';
import {
  PRIVACY_CHIP,
  QUEUED_NOTE,
  RUN_STATE_LABEL,
  RUN_STATE_TONE,
  composeBlockReason,
  runStateOf,
  type Reachability,
} from './chat/chatSemantics';
import RuntimeQueueNotice from './chat/RuntimeQueueNotice';
import ConversationSwarmStatus from './chat/ConversationSwarmStatus';
import { useAtMenu, type AtItem } from './AtMenu';
import { useAtSources } from './useAtSources';
import { useAuth } from '../stores/auth';
import { getActiveWorkspaceId } from '../lib/workspaceContext';
import { groupRequest } from '../stores/chat';
import '../styles/chat-discussion-dialog.css';

// 既有用例与页面都从 ChatWindow 取 Message 类型 → 继续转发（真正定义在 chat/types.ts）
export type { Message } from './chat/types';

interface ChatWindowProps {
  agentId: number;
  agentName: string;
  messages: Message[];
  loading: boolean;
  error: string | null;
  onSend: (content: string) => void;
  /** Explicit one-turn override; omitted means follow the conversation preference. */
  onSendWithDecisionModel?: (content: string, enabled?: boolean, swarmAgentIds?: number[]) => void;
  decisionModelDefault?: boolean;
  onDecisionModelDefaultChange?: (enabled: boolean) => void;
  onStop?: (agentMessageId: number) => Promise<{ restore_to_input: boolean; content: string } | null>;
  onRetry?: () => void;
  extraHeader?: React.ReactNode;
  /** 会话级门禁：归档 = 只读（历史可读，不能发新消息） */
  readOnly?: boolean;
  /** Agent 级门禁：status ∈ archived / disabled 时不能发新消息 */
  agent?: AgentLite | null;
  agents?: AgentLite[];
  /** 运行时可达性（离线时展示 queued 等待上线） */
  reachability?: Reachability;
  /** 当前排队中的消息条数（`status === 'pending'`） */
  queuedCount?: number;
  /** Web conversation id; enables server-generated suggestions on its latest reply. */
  conversationId?: number;
  /** Recheck durable drafts after chat lifecycle events or polling. */
  draftRestoreRefreshKey?: string | number;
}

const META: React.CSSProperties = { fontSize: 9.5, color: 'var(--text-dim)' };
const TRIAGE_LABEL: Record<string, string> = {
  direct_answer: '直接问答', workspace_action: '工作区操作', scene_invocation: '场景调用',
};
const TRIAGE_FALLBACK_LABEL: Record<string, string> = {
  low_confidence: '置信度不足', timeout: '请求超时', endpoint_unavailable: '模型服务不可用',
  invalid_output: '模型输出无效', inference_error: '推理失败',
};
const RUNTIME_LABEL: Record<string, string> = {
  hermes: 'Hermes', dsh: 'DSh', codex: 'Codex', claude_code: 'Claude Code', platform: '平台',
};
const RUNTIME_FALLBACK_LABEL: Record<string, string> = {
  runtime_execution_error: '运行时执行错误', runtime_unavailable: '运行时不可用',
  runtime_timeout: '运行时超时', runtime_error: '运行时错误',
};

function runtimeTracePresentation(trace: NonNullable<Message['runtime_trace']>) {
  if (!trace.actual) return null;
  const requested = trace.requested ? RUNTIME_LABEL[trace.requested] || trace.requested : '未知';
  const actual = RUNTIME_LABEL[trace.actual] || trace.actual;
  const fallback = Boolean(trace.fallback_from);
  const text = fallback ? `${requested} → ${actual} · 已回退`
    : requested === actual ? `运行时 · ${actual}` : `请求 ${requested} · 实际 ${actual}`;
  const reason = trace.fallback_reason
    ? RUNTIME_FALLBACK_LABEL[trace.fallback_reason] || '回退原因已记录' : null;
  const title = `请求 ${requested}；实际 ${actual}${reason ? `；回退原因：${reason}` : ''}`;
  return { text, title, fallback };
}

function downloadTextArtifact(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export default function ChatWindow({
  agentId,
  agentName,
  messages,
  loading,
  error,
  onSend,
  onStop,
  onRetry,
  extraHeader,
  readOnly = false,
  agent = null,
  agents = [],
  reachability,
  queuedCount = 0,
  conversationId,
  draftRestoreRefreshKey,
  onSendWithDecisionModel,
  decisionModelDefault = false,
  onDecisionModelDefaultChange,
}: ChatWindowProps) {
  const uiText = useTranslation();
  const [input, setInput] = useState('');
  const [swarmAgentIds, setSwarmAgentIds] = useState<number[]>([agentId]);
  const [discussion, setDiscussion] = useState<{ content: string; candidates: { id: number; name: string; reason: string }[] } | null>(null);
  const [recommending, setRecommending] = useState(false);
  const recommendationGeneration = useRef(0);
  const recommendationBusy = useRef(false);
  const discussionDialog = useRef<HTMLDialogElement>(null);
  const [decisionModelOverride, setDecisionModelOverride] = useState<boolean | null>(null);
  const [stoppingId, setStoppingId] = useState<number | null>(null);
  const [restoreNotice, setRestoreNotice] = useState<string | null>(null);
  const [fileOperationStates, setFileOperationStates] = useState<Record<number, { status: string; error?: string }>>({});
  const [suggestionState, setSuggestionState] = useState<{
    messageId: number; suggestions: { label: string; prompt: string; primary?: boolean }[];
  } | null>(null);
  const [suggestionBusy, setSuggestionBusy] = useState(false);
  const [suggestionError, setSuggestionError] = useState<string | null>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const followLatestRef = useRef(true);
  const displayedConversationRef = useRef(conversationId);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const currentUserId = useAuth(state => state.currentUser?.id);
  const workspace = getActiveWorkspaceId();
  const sources = useAtSources(!readOnly && /[@＠]/.test(input), agentId);
  const peers: AtItem[] = onSendWithDecisionModel ? agents.filter(a =>
    a.id !== agentId && a.status !== 'disabled' && a.status !== 'archived' &&
    (a.workspace_id == null || a.workspace_id === workspace) &&
    (a.owner_id === currentUserId || a.visibility === 'public')
  ).map(a => ({ id: a.id, name: a.name, kind: 'Agent', hint: '邀请讨论 · 发送前确认 · #' + a.id })) : [];
  const at = useAtMenu(inputRef, input, setInput, [...peers, ...sources.items], 3, sources.busy, sources.error);
  const consumedDraftRestoreIds = useRef(new Set<number>());

  useEffect(() => {
    at.reset();
    recommendationGeneration.current++;
    recommendationBusy.current = false;
    setRecommending(false);
    setDiscussion(null);
    setSwarmAgentIds([agentId]);
    return () => { recommendationGeneration.current++; };
  }, [agentId, conversationId]);
  useEffect(() => {
    if (!discussion) return;
    const dialog = discussionDialog.current;
    if (!dialog) return;
    const position = () => {
      const composer = inputRef.current?.closest('.chat-composer');
      if (!composer) return;
      const bounds = composer.getBoundingClientRect();
      dialog.style.left = `${bounds.left + 12}px`;
      dialog.style.width = `${Math.max(0, bounds.width - 24)}px`;
      dialog.style.bottom = `${Math.max(12, window.innerHeight - bounds.top + 8)}px`;
    };
    position();
    dialog.showModal();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(position);
    const composer = inputRef.current?.closest('.chat-composer');
    if (composer) observer?.observe(composer);
    window.addEventListener('resize', position);
    return () => { observer?.disconnect(); window.removeEventListener('resize', position); };
  }, [discussion]);

  useEffect(() => {
    if (!conversationId) return;
    let active = true;
    void fetch(`/api/chat/conversations/${conversationId}/draft-restores`, {
      credentials: 'include', cache: 'no-store',
    }).then(async (response) => {
      if (!response.ok) return;
      const payload = await response.json();
      if (!active || !Array.isArray(payload.restores)) return;
      const restore = payload.restores.find((item: { id: number; content: string }) =>
        !consumedDraftRestoreIds.current.has(item.id));
      if (!restore?.content) return;
      if (!inputRef.current?.value.trim()) {
        consumedDraftRestoreIds.current.add(restore.id);
        setInput(restore.content);
        setRestoreNotice(null);
        inputRef.current?.focus();
        await fetch(`/api/chat/conversations/${conversationId}/draft-restores/${restore.id}`, {
          method: 'DELETE', credentials: 'include',
        });
      } else {
        setRestoreNotice(restore.content);
      }
    }).catch(() => { /* keep durable draft on server; retry at next refresh */ });
    return () => { active = false; };
  }, [conversationId, draftRestoreRefreshKey]);

  useEffect(() => {
    const container = messagesContainerRef.current;
    if (displayedConversationRef.current !== conversationId) {
      displayedConversationRef.current = conversationId;
      followLatestRef.current = true;
    }
    if (container && followLatestRef.current) {
      // 只滚消息列表；scrollIntoView 会继续滚动外层页面，导致聊天区整体跑位。
      container.scrollTop = container.scrollHeight;
    }
  }, [messages]);

  useEffect(() => {
    let active = true;
    const pending = messages.filter((message) =>
      message.role === 'agent' && (message.decision?.project_file_operation_id
        || message.decision?.simple_task?.project_file_operation_id),
    );
    if (!pending.length) return () => { active = false; };
    const poll = async () => {
      await Promise.all(pending.map(async (message) => {
        try {
          const response = await fetch(`/api/project-file-operations/messages/${message.id}`, {
            credentials: 'include', cache: 'no-store',
          });
          if (!response.ok) return;
          const operation = await response.json();
          if (!active || !operation?.status) return;
          setFileOperationStates((current) => ({ ...current, [message.id]: {
            status: operation.status, error: operation.error || undefined,
          } }));
        } catch { /* keep the last known status and retry on the next poll */ }
      }));
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 2000);
    return () => { active = false; window.clearInterval(timer); };
  }, [messages]);

  // 发送门禁：只由 composeBlockReason 判定（归档优先，其次 Agent 不可运行）
  const blockedReason = composeBlockReason({ archived: readOnly, agent });
  const blocking = Boolean(blockedReason);
  const latestMessage = messages[messages.length - 1];
  const latestAssistantReply = latestMessage?.role === 'agent' && latestMessage.status === 'done'
    && Boolean(latestMessage.content.trim()) ? latestMessage : null;

  useEffect(() => {
    setSuggestionState(null);
    setSuggestionError(null);
  }, [conversationId, latestAssistantReply?.id]);

  const regenerateSuggestions = async (messageId: number) => {
    if (!conversationId || suggestionBusy || readOnly) return;
    setSuggestionBusy(true);
    setSuggestionError(null);
    try {
      const response = await fetch(`/api/chat/conversations/${conversationId}/suggestions/regenerate`, {
        method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message_id: messageId }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || '快捷建议生成失败，请稍后重试');
      if (payload.message_id !== messageId || !Array.isArray(payload.suggestions)) {
        throw new Error('回复已更新，请为最新回复重新生成建议');
      }
      setSuggestionState({ messageId, suggestions: payload.suggestions });
    } catch (error) {
      setSuggestionError(error instanceof Error ? error.message : '快捷建议生成失败，请稍后重试');
    } finally {
      setSuggestionBusy(false);
    }
  };

  const sendConfirmed = (trimmed: string, participants?: number[]) => {
    if (loading || blocking) return;
    setDiscussion(null);
    if (onSendWithDecisionModel && participants && participants.length > 1) {
      onSendWithDecisionModel(trimmed, decisionModelOverride ?? undefined, participants);
    } else if (onSendWithDecisionModel) {
      onSendWithDecisionModel(trimmed, decisionModelOverride ?? undefined);
    }
    else onSend(trimmed);
    at.reset();
    setInput('');
    setSwarmAgentIds([agentId]);
    setDecisionModelOverride(null);
    inputRef.current?.focus();
  };

  const handleSend = async () => {
    const trimmed = at.body.trim();
    if (!trimmed || loading || blocking || discussion || recommendationBusy.current) return;
    if (!onSendWithDecisionModel) { sendConfirmed(trimmed); return; }
    if (at.agents.length) {
      const candidates = at.agents.map(id => ({
        id, name: agents.find(a => a.id === id)?.name || 'Agent #' + id,
        reason: '你在消息中提及了这个 Agent',
      }));
      setSwarmAgentIds([agentId, ...at.agents]);
      setDiscussion({ content: trimmed, candidates });
      return;
    }
    const version = recommendationGeneration.current;
    recommendationBusy.current = true;
    setRecommending(true);
    try {
      const result = await groupRequest<{ candidates: { id: number; name: string; reason: string }[] }>(
        '/api/chat/discussion-recommendations', { method: 'POST', body: JSON.stringify({
          content: trimmed, agent_id: agentId, ...(conversationId ? { conversation_id: conversationId } : {}),
        }) });
      if (version !== recommendationGeneration.current) return;
      const candidates = [...result.candidates];
      if (candidates.length) {
        setSwarmAgentIds([agentId, ...candidates.slice(0, 3).map(item => item.id)]);
        setDiscussion({ content: trimmed, candidates });
      } else sendConfirmed(trimmed);
    } catch {
      // 推荐接口不可用不应阻断发送：这是可选增强（帮用户决定要不要拉多 Agent 讨论），
      // 失败就按普通单 Agent 消息直接发出去，避免「后端一抖，人就发不了话」。
      if (version === recommendationGeneration.current) sendConfirmed(trimmed);
    } finally {
      if (version === recommendationGeneration.current) {
        recommendationBusy.current = false; setRecommending(false);
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleStop = async (messageId: number) => {
    if (!onStop || stoppingId !== null) return;
    setStoppingId(messageId);
    try {
      const result = await onStop(messageId);
      if (result?.restore_to_input && result.content) {
        if (!inputRef.current?.value.trim()) {
          setInput(result.content);
          setRestoreNotice(null);
          inputRef.current?.focus();
        } else {
          setRestoreNotice(result.content);
        }
      }
    } finally {
      setStoppingId(null);
    }
  };

  const formatTime = (ts: string) => {
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return '--:--';
    return d.getHours().toString().padStart(2, '0') + ':' + d.getMinutes().toString().padStart(2, '0');
  };

  return (
    <div className="chat-window" style={{ background: 'var(--bg-card)', borderRadius: 8, border: '1px solid var(--border)' }}>
      <div style={{ minWidth: 0, borderBottom: '1px solid var(--border)' }}>
        <div style={{ padding: '10px 14px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text)' }}>🤖 {agentName}</span>
            <span style={{ fontSize: 10, color: 'var(--text-dim)', padding: '2px 8px', background: 'var(--bg-input)', borderRadius: 3 }}>私密会话</span>
            <span className="chip" title={PRIVACY_CHIP}><Lock size={10} /> {PRIVACY_CHIP}</span>
            {blockedReason && <span className="chip warn">{uiText('只读', 'Read-only')}</span>}
          </div>
          {extraHeader}
        </div>
        {reachability && <div style={{ padding: '0 14px 8px' }}>
          <RuntimeQueueNotice reachability={reachability} queuedCount={queuedCount} />
        </div>}
      </div>

      {/* Messages */}
      <div ref={messagesContainerRef} className="chat-messages" onScroll={(event) => {
        const target = event.currentTarget;
        followLatestRef.current = target.scrollHeight - target.scrollTop - target.clientHeight < 80;
      }} style={{ scrollBehavior: 'smooth', padding: '12px 14px' }}>
        <ConversationSwarmStatus conversationId={conversationId} agents={agents}
          enabled={messages.some((message) => message.decision?.kind === 'conversation_swarm')} />
        {messages.length === 0 && !loading && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--text-dim)', gap: 8 }}>
            <span style={{ fontSize: 32 }}>💬</span>
            <span style={{ fontSize: 13 }}>发送消息开始与 {agentName} {uiText('对话', 'Chat')}</span>
            <span style={{ fontSize: 11, opacity: 0.6 }}>{uiText('Enter 发送 · Shift+Enter 换行', 'Enter to send · Shift+Enter for a new line')}</span>
            {!blocking && <span style={{ fontSize: 12 }}>输入 @ 选择技能、工具或成员</span>}
          </div>
        )}

        {messages.map((msg) => {
          const state = runStateOf(msg.status);
          const failureReason = msg.failure_reason || msg.content;
          const artifact = msg.decision?.artifact || msg.decision?.simple_task?.artifact;
          const suggestions = suggestionState?.messageId === msg.id
            ? suggestionState.suggestions : msg.quick_actions ?? [];
          return (
            <div key={msg.id} style={{ marginBottom: 16, display: 'flex', flexDirection: 'column', alignItems: msg.role === 'user' ? 'flex-end' : 'flex-start' }}>
              {msg.role === 'agent' && msg.agent_id && (
                <span style={{ ...META, margin: '0 4px 4px' }}>
                  {agents.find((item) => item.id === msg.agent_id)?.name || `Agent #${msg.agent_id}`}
                </span>
              )}
              <div style={{
                maxWidth: '80%',
                padding: '10px 14px',
                borderRadius: msg.role === 'user' ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                background: msg.role === 'user' ? 'var(--color-primary)' : 'var(--bg-input)',
                color: msg.role === 'user' ? '#fff' : 'var(--color-text)',
                fontSize: 13,
                lineHeight: 1.5,
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}>
                {state === 'failed' && <AlertCircle size={14} style={{ display: 'inline', marginRight: 4, verticalAlign: -2, color: 'var(--red)' }} />}
                {msg.content}
              </div>
              {msg.role === 'agent' && artifact && (
                <button type="button" className="btn btn-ghost btn-sm"
                  aria-label={`下载${artifact.filename}`}
                  onClick={() => downloadTextArtifact(artifact.filename, artifact.content)}>
                  <Download size={14} /> {uiText('下载', 'Download')} {artifact.filename}
                </button>
              )}
              {conversationId && latestAssistantReply?.id === msg.id && !readOnly && (
                <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 6,
                  marginTop: 8, maxWidth: '90%' }}>
                  {suggestions.map((suggestion) => (
                    <button key={`${msg.id}:${suggestion.label}`} type="button"
                      className="btn btn-ghost btn-sm"
                      title={suggestion.prompt}
                      onClick={() => onSend(suggestion.prompt)}
                      style={{ borderRadius: 16, borderColor: suggestion.primary ? 'var(--color-primary)' : undefined }}>
                      <Sparkles size={12} /> {suggestion.label}
                    </button>
                  ))}
                  <button type="button" className="btn btn-ghost btn-sm"
                    aria-label={suggestions.length ? '为最新回复重新生成建议' : '为最新回复生成后续建议'}
                    disabled={suggestionBusy || loading}
                    onClick={() => void regenerateSuggestions(msg.id)}>
                    <RefreshCw size={12} style={{ animation: suggestionBusy ? 'spin 1s linear infinite' : undefined }} />
                    {suggestionBusy ? '生成中' : suggestions.length ? '重新生成' : '后续建议'}
                  </button>
                </div>
              )}
              {msg.role === 'agent' && (msg.decision?.project_file_operation_id
                || msg.decision?.simple_task?.project_file_operation_id) && (() => {
                const operation = fileOperationStates[msg.id];
                const status = operation?.status || msg.decision?.simple_task?.status
                  || msg.decision?.status || 'queued';
                const labels: Record<string, string> = {
                  queued: '项目文件等待执行器', running: '项目文件写入中',
                  succeeded: '项目文件已写入', failed: '项目文件写入失败',
                };
                return <span className={`chip ${status === 'succeeded' ? 'ok' : status === 'failed' ? 'warn' : 'mono'}`}
                  title={operation?.error || msg.decision?.simple_task?.write_error || msg.decision?.write_error}>
                  {labels[status] || `项目文件：${status}`}
                </span>;
              })()}

              {/* 消息行元信息：run 标识 + run 状态 + 失败原因 / 排队说明 */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, padding: '0 4px', flexWrap: 'wrap', justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start' }}>
                <span style={META}>
                  {msg.role === 'user' ? '你' : agentName} · {formatTime(msg.created_at)}
                </span>
                <span className={`chip ${RUN_STATE_TONE[state]}`}>{state}</span>
                <span style={{ ...META, color: state === 'failed' ? 'var(--red)' : 'var(--text-dim)' }}>
                  {RUN_STATE_LABEL[state]}
                </span>
                {state === 'failed' && (
                  <span style={{ ...META, color: 'var(--red)' }}>原因：{failureReason}</span>
                )}
                {state === 'queued' && (
                  <span style={{ ...META, color: 'var(--orange, #c80)' }}
                        aria-label={reachability?.state === 'offline' ? '运行时离线，消息等待上线' : '消息排队等待执行'}>
                    {reachability?.state === 'offline' ? '运行时离线，等待处理' : '消息已排队，等待执行'}
                  </span>
                )}
                {msg.role === 'agent' && msg.runtime_trace && (() => {
                  const runtime = runtimeTracePresentation(msg.runtime_trace);
                  if (!runtime) return null;
                  return <span className={`chip ${runtime.fallback ? 'warn' : 'mono'}`}
                    title={runtime.title} aria-label={runtime.title}>
                    {runtime.text}
                  </span>;
                })()}
                {msg.decision?.intent && (
                  <span className="chip mono" title={Object.entries(msg.decision.probabilities || {})
                    .map(([intent, probability]) => `${TRIAGE_LABEL[intent] || intent} ${Math.round(probability * 100)}%`)
                    .join(' · ')}>
                    分诊：{TRIAGE_LABEL[msg.decision.intent] || msg.decision.intent} {Math.round((msg.decision.confidence ?? 0) * 100)}%
                  </span>
                )}
                {msg.decision?.kind === 'chat_triage' && msg.decision.status === 'fallback' && (
                  <span className="chip warn" title={`模型 #${msg.decision.model_id ?? '未知'} · ${msg.decision.source || 'primary'}`}>
                    决策模型回退 · {TRIAGE_FALLBACK_LABEL[msg.decision.fallback_reason || '']
                      || msg.decision.fallback_reason || '推理失败'} · {msg.decision.latency_ms ?? 0}ms
                  </span>
                )}
                {msg.decision?.kind === 'simple_task' && (
                  <span className={`chip ${msg.decision.status === 'completed' ? 'ok' : 'warn'}`}>
                    {msg.decision.status === 'completed' ? uiText('小模型', 'Small model') : '已转 Agent 运行时'} · {
                      msg.decision.task_type === 'polish' ? '单句润色'
                        : msg.decision.task_type === 'rewrite' ? '单句改写'
                          : msg.decision.task_type === 'translate_en' ? '单句英译'
                            : msg.decision.task_type === 'translate_zh' ? '单句中译'
                              : msg.decision.task_type === 'create_file' ? '文件生成' : uiText('简单任务', 'Simple task')
                    } · {msg.decision.latency_ms}ms
                  </span>
                )}
                {msg.decision?.simple_task && (
                  <span className="chip mono">
                    {msg.decision.simple_task.status === 'completed' ? uiText('小模型', 'Small model') : '已转 Agent 运行时'} · {
                      msg.decision.simple_task.task_type === 'polish' ? '单句润色'
                        : msg.decision.simple_task.task_type === 'rewrite' ? '单句改写'
                          : msg.decision.simple_task.task_type === 'translate_en' ? '单句英译'
                            : msg.decision.simple_task.task_type === 'translate_zh' ? '单句中译'
                              : msg.decision.simple_task.task_type === 'create_file' ? '文件生成' : uiText('简单任务', 'Simple task')
                    } · {msg.decision.simple_task.latency_ms}ms
                  </span>
                )}
                {onStop && msg.role === 'agent' &&
                  (msg.status === 'pending' || msg.status === 'processing') && (
                    <button type="button" className="btn btn-ghost btn-sm"
                      disabled={stoppingId !== null}
                      onClick={() => void handleStop(msg.id)}
                      aria-label={`停止运行 ${msg.id}`}>
                      {stoppingId === msg.id ? uiText('停止中…', 'Stopping…') : uiText('停止', 'Stop')}
                    </button>
                  )}
              </div>
            </div>
          );
        })}
        {suggestionError && <div role="alert" style={{ color: 'var(--color-danger)', fontSize: 12, margin: '4px 0 12px' }}>
          {suggestionError}
        </div>}

        {loading && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 14px', color: 'var(--text-dim)', fontSize: 12 }}>
            <RefreshCw size={14} style={{ animation: 'spin 1s linear infinite' }} />
            {agentName} 思考中...
          </div>
        )}

        {error && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px', margin: '8px 0', background: 'rgba(255,100,100,0.1)', borderRadius: 8, border: '1px solid rgba(255,100,100,0.2)' }} role="alert">
            <AlertCircle size={14} style={{ color: 'var(--red)' }} />
            <span style={{ fontSize: 12, color: 'var(--red)', flex: 1 }}>{error}</span>
            {onRetry && (
              <button onClick={onRetry} style={{ padding: '4px 12px', fontSize: 11, background: 'var(--red)', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer' }}>
                {uiText('重试', 'Retry')}
              </button>
            )}
          </div>
        )}
      </div>

      <div className="chat-composer" style={{ minWidth: 0, borderTop: '1px solid var(--border)' }}>
      {(onDecisionModelDefaultChange || onSendWithDecisionModel) && !blockedReason && (
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 14,
          padding: '8px 14px 0', fontSize: 11, color: 'var(--text-dim)' }}>
          {onDecisionModelDefaultChange && <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <input aria-label="默认在此会话使用决策模型" type="checkbox" checked={decisionModelDefault}
              onChange={(event) => onDecisionModelDefaultChange(event.target.checked)} />
            默认在此会话使用决策模型
          </label>}
          {onSendWithDecisionModel && <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <input aria-label="本轮使用决策模型" type="checkbox"
              checked={decisionModelOverride ?? decisionModelDefault}
              onChange={(event) => setDecisionModelOverride(event.target.checked)} />
            本轮使用决策模型
          </label>}
          {decisionModelOverride !== null && <button type="button" className="btn btn-ghost btn-sm"
            onClick={() => setDecisionModelOverride(null)}>恢复会话默认</button>}
          {onSendWithDecisionModel && <span title="没有可用绑定时，决策分诊会跳过，仍由当前 Agent 正常处理。">
            无健康 chat_triage 绑定时会跳过分诊
          </span>}
        </div>
      )}
      {restoreNotice && <div role="note" style={{ padding: '8px 14px' }}>
        <span className="page-note">编辑器已有新内容，未处理的输入可从下方复制。</span>
        <textarea readOnly aria-label="可复制的未处理输入" value={restoreNotice}
          style={{ display: 'block', width: '100%', minHeight: 56, marginTop: 6 }} />
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setRestoreNotice(null)}>收起提示</button>
      </div>}
      {blockedReason && (
        <div style={{ padding: '8px 14px', display: 'flex', gap: 8, alignItems: 'flex-start', background: 'var(--bg-input)' }}>
          <span className="chip warn" style={{ flex: '0 0 auto' }}>不能发新消息</span>
          <span className="page-note" style={{ margin: 0 }}>{blockedReason}</span>
        </div>
      )}

      {reachability?.state === 'offline' && !blockedReason && (
        <p className="page-note" style={{ margin: 0, padding: '6px 14px 0', color: 'var(--orange, #c80)' }}>
          {QUEUED_NOTE}
        </p>
      )}

      <div style={{ padding: '10px 14px', display: 'flex', gap: 8, alignItems: 'flex-end', flexShrink: 0 }}>
        {at.menu}
        <textarea
          ref={inputRef}
          value={input}
          {...at.props}
          onKeyDown={event => { if (!at.keyDown(event)) handleKeyDown(event); }}
          disabled={blocking}
          aria-label="消息输入"
          placeholder={blockedReason
            ? (readOnly ? '会话已归档 · 只读' : 'Agent 不可运行 · 不能发新消息')
            : '给 ' + agentName + ' 发送消息...'}
          rows={1}
          style={{
            flex: 1,
            padding: '10px 14px',
            background: 'var(--bg-input)',
            color: 'var(--color-text)',
            border: '1px solid var(--border)',
            borderRadius: 8,
            fontSize: 13,
            resize: 'none',
            outline: 'none',
            fontFamily: 'var(--font-mono)',
            maxHeight: 120,
            cursor: blocking ? 'not-allowed' : 'text',
            opacity: blocking ? 0.7 : 1,
          }}
        />
        <button
          onClick={handleSend}
          disabled={!input.trim() || loading || blocking || recommending || !!discussion}
          aria-label={uiText('发送', 'Send')}
          style={{
            padding: '10px 16px',
            background: input.trim() && !loading && !blocking ? 'var(--color-primary)' : 'var(--bg-input)',
            color: input.trim() && !loading && !blocking ? '#fff' : 'var(--text-dim)',
            border: 'none',
            borderRadius: 8,
            cursor: input.trim() && !loading && !blocking ? 'pointer' : 'not-allowed',
            display: 'flex',
            alignItems: 'center',
            gap: 4,
            fontSize: 12,
            transition: 'background 0.15s',
          }}
        >
          <Send size={16} />
        </button>
      </div>
      {!blockedReason && (
        <p className="page-note" style={{ margin: '-4px 14px 8px', fontSize: 10 }}>
          {uiText('输入', 'Input')} <code>/help</code> 查看对话命令
        </p>
      )}
      </div>

      {discussion && <dialog ref={discussionDialog} className="chat-discussion-dialog" aria-labelledby="discussion-title"
        onCancel={(event) => { event.preventDefault(); sendConfirmed(discussion.content); }}
        >
        <h3 id="discussion-title">{uiText('邀请相关 Agent 一起讨论？', 'Invite related agents to discuss?')}</h3>
        <p>当前 Agent 将汇总意见。仅在你同意后调用所选成员；选择“否”则由当前 Agent 继续回答。</p>
        {!discussion.candidates.length && <p role="status">暂未取得推荐成员，可以直接继续回答。</p>}
        {discussion.candidates.map(item => <label key={item.id} style={{ display: 'block', margin: '12px 0' }}>
          <input type="checkbox" checked={swarmAgentIds.includes(item.id)}
            disabled={!swarmAgentIds.includes(item.id) && swarmAgentIds.length >= 4}
            onChange={event => setSwarmAgentIds(ids => event.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id))} />
          {' '}{item.name}<small style={{ display: 'block', marginLeft: 22 }}>{item.reason}</small>
        </label>)}
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 20 }}>
          <button className="btn btn-primary" disabled={swarmAgentIds.length < 2 || !discussion.candidates.length || loading || blocking}
            onClick={() => sendConfirmed(discussion.content, swarmAgentIds)}>同意，开始讨论</button>
          <button className="btn" disabled={loading || blocking} onClick={() => sendConfirmed(discussion.content)}>否，直接回答</button>
          <button className="btn btn-ghost" onClick={() => { setDiscussion(null); setSwarmAgentIds([agentId]); }}>返回编辑</button>
        </div>
      </dialog>}
      {/* Spinner keyframe */}
      <style>{`@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }`}</style>
    </div>
  );
}
