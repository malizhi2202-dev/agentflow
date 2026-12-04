import { getActiveWorkspaceId } from '../lib/workspaceContext';
import { createSyncEventSource } from '../lib/apiClient';

const CHAT_LIFECYCLE_EVENTS = [
  'chat:message', 'chat:queued', 'chat:running', 'chat:stopping',
  'chat:done', 'chat:failed', 'chat:cancelled',
  'chat:session_read',
] as const;

export type ChatLifecycleEvent = {
  type: (typeof CHAT_LIFECYCLE_EVENTS)[number];
  conversationId: number;
  payload: Record<string, unknown>;
};

/** Lifecycle events are hints; callers reload the authenticated message history as source of truth. */
export function subscribeToChatEvents(
  conversationId: number,
  onEvent: (event: ChatLifecycleEvent) => void,
): () => void {
  if (typeof EventSource === 'undefined') return () => {};
  const workspaceId = getActiveWorkspaceId();
  const workspaceQuery = workspaceId === null ? '' : `?workspace_id=${workspaceId}`;
  const source = createSyncEventSource(`/api/chat/conversations/${conversationId}/events${workspaceQuery}`);
  for (const type of CHAT_LIFECYCLE_EVENTS) {
    source.addEventListener(type, (rawEvent) => {
      try {
        const payload = JSON.parse((rawEvent as MessageEvent<string>).data) as Record<string, unknown>;
        onEvent({ type, conversationId, payload });
      } catch {
        // A malformed notification cannot replace or corrupt the persisted messages.
      }
    });
  }
  return () => source.close();
}
