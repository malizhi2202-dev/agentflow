import { createSyncEventSource } from '../lib/apiClient';

export type GroupConnection = 'connecting' | 'live' | 'reconnecting' | 'polling';
export interface GroupEvent {
  type: string;
  conversation_id: number;
  message_id?: number;
  attachment_id?: string;
}

/** 事件只用于唤醒；消息与未读始终经已鉴权 REST 回读。 */
export function subscribeGroupEvents(options: {
  conversationId: number; workspaceId: number; sinceId: number;
  onEvent: (event: GroupEvent) => void; onReconnect: () => Promise<boolean>;
  onState: (state: GroupConnection) => void;
}): () => void {
  if (typeof EventSource === 'undefined') { options.onState('polling'); return () => {}; }
  let cursor = options.sinceId;
  let source: EventSource | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let disposed = false;
  let delay = 1000;
  const retry = () => {
    timer = setTimeout(async () => {
      if (disposed) return;
      const authorized = await options.onReconnect().catch(() => false);
      if (disposed) return;
      if (authorized) connect();
      else { options.onState('polling'); retry(); }
    }, delay);
    delay = Math.min(delay * 2, 15000);
  };
  const connect = () => {
    if (disposed) return;
    options.onState('connecting');
    const stream = createSyncEventSource(`/api/chat/groups/${options.conversationId}/events?workspace_id=${options.workspaceId}&since_id=${cursor}`);
    source = stream;
    stream.onopen = () => { if (!disposed && source === stream) { delay = 1000; options.onState('live'); } };
    for (const type of ['message.created', 'read.updated', 'attachment.deleted']) stream.addEventListener(type, raw => {
      try {
        const event = raw as MessageEvent<string>;
        const id = Number(event.lastEventId);
        const payload = JSON.parse(event.data);
        if (disposed || source !== stream || !Number.isSafeInteger(id) || id <= cursor || payload.conversation_id !== options.conversationId) return;
        cursor = id; options.onEvent({ ...payload, type });
      } catch { /* 损坏事件不能污染已持久化的消息。轮询会补查。 */ }
    });
    stream.onerror = () => {
      if (disposed || source !== stream) return;
      stream.close();
      options.onState('reconnecting');
      clearTimeout(timer); retry();
    };
  };
  connect();
  return () => { disposed = true; source?.close(); clearTimeout(timer); };
}
