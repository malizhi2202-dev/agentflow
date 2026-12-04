import { createSyncEventSource } from '../lib/apiClient';

type ProjectUpdateListener = (projectId: number | null) => void;

const WATCH_CURSOR_URL = '/api/watch/cursor';
const WATCH_RETRY_MS = 1000;

async function readWatchCursor(): Promise<number> {
  const response = await fetch(WATCH_CURSOR_URL, { credentials: 'same-origin' });
  if (!response.ok) throw new Error(`Project watch cursor failed (${response.status})`);
  const body = await response.json() as { cursor?: unknown };
  const cursor = Number(body.cursor);
  if (!Number.isSafeInteger(cursor) || cursor < 0) throw new Error('Project watch cursor is invalid');
  return cursor;
}

function eventCursor(event: MessageEvent<string>): number | null {
  if (!event.lastEventId) return null;
  const id = Number(event.lastEventId);
  return Number.isSafeInteger(id) && id >= 0 ? id : null;
}

/** Subscribe to ID-only project change hints; callers refetch through normal project ACLs. */
export function subscribeToProjectUpdates(listener: ProjectUpdateListener): () => void {
  if (typeof EventSource === 'undefined') return () => {};

  let closed = false;
  let cursor: number | null = null;
  let source: EventSource | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;

  const closeSource = () => {
    source?.close();
    source = null;
  };

  const scheduleRetry = (refreshCursor: boolean) => {
    if (closed || retryTimer !== null) return;
    retryTimer = setTimeout(() => {
      retryTimer = null;
      void connect(refreshCursor);
    }, WATCH_RETRY_MS);
  };

  const connect = async (refreshCursor: boolean) => {
    if (closed) return;
    try {
      if (refreshCursor || cursor === null) cursor = await readWatchCursor();
    } catch {
      scheduleRetry(true);
      return;
    }
    if (closed || cursor === null) return;

    let current: EventSource;
    try {
      current = createSyncEventSource(`/api/watch?since=${cursor}&max_polls=600`);
    } catch {
      scheduleRetry(false);
      return;
    }
    source = current;

    const advanceCursor = (event: MessageEvent<string>) => {
      const next = eventCursor(event);
      if (next !== null && (cursor === null || next > cursor)) cursor = next;
    };

    current.addEventListener('change', (rawEvent) => {
      advanceCursor(rawEvent as MessageEvent<string>);
    });
    const handleProjectEvent = (rawEvent: Event) => {
      const event = rawEvent as MessageEvent<string>;
      const previousCursor = cursor;
      advanceCursor(event);
      const nextCursor = eventCursor(event);
      if (nextCursor !== null && previousCursor !== null && nextCursor <= previousCursor) return;
      try {
        const payload = JSON.parse(event.data) as { project_id?: unknown };
        const projectId = Number(payload.project_id);
        if (Number.isSafeInteger(projectId) && projectId > 0) listener(projectId);
      } catch {
        // A malformed hint cannot corrupt project state; the next valid event still refreshes it.
      }
    };
    current.addEventListener('project:created', handleProjectEvent);
    current.addEventListener('project:updated', handleProjectEvent);
    current.addEventListener('project:deleted', handleProjectEvent);
    current.addEventListener('resync', () => {
      if (source !== current || closed) return;
      closeSource();
      void (async () => {
        try {
          cursor = await readWatchCursor();
          if (closed) return;
          // Refresh after obtaining a new high-water mark. Changes during the refresh replay after it.
          listener(null);
          await connect(false);
        } catch {
          scheduleRetry(true);
        }
      })();
    });
    current.onerror = () => {
      if (source !== current || closed) return;
      closeSource();
      scheduleRetry(false);
    };

    // Establish a fresh snapshot after the cursor is set, closing the mount-time race.
    listener(null);
  };

  void connect(true);
  return () => {
    closed = true;
    closeSource();
    if (retryTimer !== null) clearTimeout(retryTimer);
    retryTimer = null;
  };
}
