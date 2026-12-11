/**
 * 对话中心的四语义 + 门禁口径 —— 措辞与判定只在这里写一次。
 *
 * 为什么集中：原型（chat.html）把四件事写成两句「定位句」，页面里如果每块各写一套，
 * 就会出现「列表说私密、详情说管理员可见」这种自相矛盾。这里把
 * ① 1:1 完全私密 ② 一条消息 = 一个 run ③ 运行时离线 → queued 等待上线
 * ④ 归档 = 只读 / Agent 不可运行禁发
 * 的文案与判定收口，页面只做渲染；用例断言打的也是这些常量，文案改了用例会跟着红。
 *
 * 口径来源（不是自造）：
 * - 「1:1 完全私密 · 管理员也看不到」：原型 chat.html 定位句 + callout；
 *   后端 `chat_service.list_conversations/get_messages` 只按 `owner_id` 过滤，事实一致。
 * - 「Agent 不可运行」：`services/team_service.py` 的既有判定 `agent.status in ("archived", "disabled")`
 *   —— 与团队/小队侧同一口径，不另造第三套。
 * - 「运行时离线 queued 等待上线」：原型与自动化侧 `runtime_offline 暂存不丢` 同一口径。
 */
import type { AgentLite, Conversation, Message, RuntimeLite } from './types';

// ── 一条消息 = 一个 run ────────────────────────────────────────────

/** run 的四个状态（原型口径：queued / running / done / failed）。 */
export type RunState = 'queued' | 'running' | 'done' | 'failed' | 'stopped';

/**
 * 消息状态 → run 状态。
 *
 * 为什么不是各页自判：后端唯一的状态源是 `models/message.py:MSG_STATUSES`
 * （pending / processing / done / error）。这里一一映射，未知值按 done 兜底
 * （宁可显示已完成，也不把历史消息渲染成失败）。
 */
export function runStateOf(status?: string | null): RunState {
  switch ((status || '').toLowerCase()) {
    case 'pending':
    case 'queued':
      return 'queued';
    case 'processing':
    case 'running':
      return 'running';
    case 'error':
    case 'failed':
      return 'failed';
    case 'stopped':
    case 'cancelled':
      return 'stopped';
    default:
      return 'done';
  }
}

export const RUN_STATE_LABEL: Record<RunState, string> = {
  queued: '等待执行',
  running: '运行中',
  done: '已完成',
  // 沿用旧实现的口径（原 ChatWindow 失败徽标文案就是「发送失败」），既有回归用例打的是这个字符串；
  // 失败原因单独一行给（后端 detail 原样透传），所以这里不需要再改写成「失败」。
  failed: '发送失败',
  stopped: '已停止',
};

/** chip 的语义色类（ui.css 只有 ok/bad/warn/info 四档）。 */
export const RUN_STATE_TONE: Record<RunState, string> = {
  queued: 'warn',
  running: 'info',
  done: 'ok',
  failed: 'bad',
  stopped: 'warn',
};

/** 每条消息显示其关联的运行标识。 */
export function runLabel(msg: Message): string {
  const raw = msg.run_id ? String(msg.run_id) : `msg-${msg.id}`;
  return raw;
}

// ── 1:1 完全私密 ──────────────────────────────────────────────────

export const PRIVACY_CHIP = '一对一 · 完全私密';

export const PRIVACY_NOTE =
  '会话完全私密：仅我与该 Agent。其他成员与管理员也看不到内容、会话不出现在任何列表（审计除外）。';


// ── 运行时离线 → queued 等待上线 ─────────────────────────────────

export const QUEUED_NOTE =
  '运行时离线，消息等待处理。';

export const QUEUED_WAIT_TEXT = '等待上线';

// ── 归档 = 只读 / Agent 不可运行 ─────────────────────────────────

export const ARCHIVED_READONLY_REASON =
  '会话已归档 = 只读：历史随便读，不能发新消息（取消归档后恢复发送）。';

/**
 * 「Agent 不可运行」的判定口径。
 *
 * 为什么和团队侧共用一份：`services/team_service.py` 用
 * `agent.status in ("archived", "disabled")` 拦队长/成员指派；聊天这里如果自造
 * 「只看 archived」，同一个 Agent 会在两页得到两种结论。
 */
export const NOT_RUNNABLE_STATUSES = ['archived', 'disabled'] as const;

export function isAgentRunnable(agent?: AgentLite | null): boolean {
  if (!agent) return false;
  return !NOT_RUNNABLE_STATUSES.includes(
    (agent.status || '') as (typeof NOT_RUNNABLE_STATUSES)[number],
  );
}

export function agentNotRunnableReason(agent?: AgentLite | null): string {
  const status = agent?.status || 'unknown';
  return (
    `Agent 已归档或失去可运行权限（status=${status}）→ 不能发新消息；` +
    '历史与已产出的回复仍可读（与小队侧「已归档 Agent 不可指派」同一判定）'
  );
}

/**
 * 发送门禁的唯一判定：返回 null 表示可发，返回字符串表示原因。
 * 归档（会话级）优先于 Agent 级——用户看到的第一个原因应该是「这个会话不能发」。
 */
export function composeBlockReason(opts: {
  archived?: boolean;
  agent?: AgentLite | null;
}): string | null {
  if (opts.archived) return ARCHIVED_READONLY_REASON;
  if (!opts.agent) return null;
  if (!isAgentRunnable(opts.agent)) return agentNotRunnableReason(opts.agent);
  return null;
}

// ── 运行时可达性 ──────────────────────────────────────────────────

export interface Reachability {
  state: 'online' | 'offline' | 'unregistered';
  label: string;
  detail: string;
}

/**
 * Agent 的运行时是否在线。
 *
 * 口径：`GET /api/runtimes` 是「机器 × CLI」注册表（services/runtime_registry），
 * 只有 CLI 运行时（dsh / hermes / codex…）会被上报；langgraph 这类进程内 provider
 * 不在注册表里 → 判 unregistered，**不当成离线**（否则会把进程内直连误报成离线排队）。
 */
export function runtimeReachability(
  agentRuntime: string | undefined | null,
  runtimes: RuntimeLite[],
  executionMode?: 'cli' | 'provider',
): Reachability {
  if (executionMode === 'provider') {
    return { state: 'unregistered', label: '进程内模型',
      detail: '此 Agent 由进程内模型处理，CLI 运行时的在线状态不影响发送。' };
  }
  const cli = (agentRuntime || '').trim();
  if (!cli) {
    return { state: 'unregistered', label: '运行时未登记', detail: 'Agent 没有 runtime 字段，无法判定线上状态。' };
  }
  const hits = runtimes.filter((r) => (r.cli || '').trim() === cli);
  if (hits.length === 0) {
    return {
      state: 'unregistered',
      label: `运行时 ${cli} · 未登记`,
      detail: `运行时注册表里没有 ${cli}：进程内 provider 无需上线，或本机尚未上报该 CLI。此状态下不展示「离线等待上线」。`,
    };
  }
  if (hits.some((r) => r.status === 'online')) {
    const online = hits.find((r) => r.status === 'online')!;
    return {
      state: 'online',
      label: `运行时 ${cli} · 在线`,
      detail: `已连上 ${online.machine_name || '本机'}，消息直接发送（不排队）。`,
    };
  }
  return {
    state: 'offline',
    label: `运行时 ${cli} · 离线`,
    detail: QUEUED_NOTE,
  };
}

// ── 会话列表分组 ──────────────────────────────────────────────────

export interface AgentConversationGroup {
  key: string;
  title: string;
  items: Conversation[];
}

/** Group the conversation directory by its current/default Agent, with unassigned legacy rows last. */
export function groupConversationsByAgent(
  conversations: Conversation[],
  agents: Pick<AgentLite, 'id' | 'name'>[],
): AgentConversationGroup[] {
  const agentNames = new Map(agents.map((agent) => [agent.id, agent.name]));
  const buckets = new Map<string, Conversation[]>();
  for (const conversation of conversations) {
    const key = conversation.agent_id == null ? 'unassigned' : `agent:${conversation.agent_id}`;
    const bucket = buckets.get(key) || [];
    bucket.push(conversation);
    buckets.set(key, bucket);
  }

  const latestTimestamp = (items: Conversation[]) => Math.max(...items.map((item) => {
    const timestamp = Date.parse(item.updated_at || item.created_at || '');
    return Number.isFinite(timestamp) ? timestamp : 0;
  }));
  return Array.from(buckets.entries()).map(([key, items]) => {
    items.sort((left, right) => {
      const priority = (item: Conversation) => item.archived_at ? 4
        : item.pinned || item.pinned_at ? 0
          : runStateOf(item.last_message?.status) === 'running' ? 1
            : runStateOf(item.last_message?.status) === 'queued' ? 2 : 3;
      const byPriority = priority(left) - priority(right);
      if (byPriority) return byPriority;
      return latestTimestamp([right]) - latestTimestamp([left]);
    });
    const agentId = key.startsWith('agent:') ? Number(key.slice('agent:'.length)) : null;
    return {
      key,
      title: agentId === null ? '未分组' : (agentNames.get(agentId) || `Agent #${agentId}`),
      items,
    };
  }).sort((left, right) => {
    if (left.key === 'unassigned') return 1;
    if (right.key === 'unassigned') return -1;
    return latestTimestamp(right.items) - latestTimestamp(left.items);
  });
}
