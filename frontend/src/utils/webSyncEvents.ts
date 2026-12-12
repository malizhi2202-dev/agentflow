import { createSyncEventSource, resolveApiUrl } from '../lib/apiClient';

export type WebSyncEvent = 'task:updated' | 'run:updated' | 'runtime:updated' |
  'approval:updated' | 'inbox:updated' | 'resync';

const EVENT_NAMES: WebSyncEvent[] = [
  'task:updated', 'run:updated', 'runtime:updated', 'approval:updated', 'inbox:updated',
];

/** ChangeLog hints only; pages refetch authoritative state with normal ACL checks. */
export function subscribeToWebSync(onEvent: (event: WebSyncEvent) => void): () => void {
  let stop: (() => void) | undefined;
  let paused = false;
  const sync = () => {
    if (document.hidden) {
      paused = true;
      stop?.();
      stop = undefined;
    } else if (!stop) {
      stop = openWebSync(onEvent, paused);
    }
  };
  sync();
  document.addEventListener('visibilitychange', sync);
  return () => {
    document.removeEventListener('visibilitychange', sync);
    stop?.();
  };
}

function openWebSync(onEvent: (event: WebSyncEvent) => void, resume: boolean): () => void {
  if (typeof EventSource === 'undefined') return () => {};
  let closed = false;
  let cursor = 0;
  let source: EventSource | null = null;
  let retry: ReturnType<typeof setTimeout> | null = null;

  const readCursor = async () => {
    const response = await fetch(resolveApiUrl('/api/watch/cursor'), { credentials: 'include', cache: 'no-store' });
    if (!response.ok) throw new Error(`watch cursor HTTP ${response.status}`);
    const body = await response.json() as { cursor?: unknown };
    const value = Number(body.cursor);
    if (!Number.isSafeInteger(value) || value < 0) throw new Error('invalid watch cursor');
    return value;
  };

  const schedule = (reset: boolean) => {
    if (closed || retry) return;
    retry = setTimeout(() => { retry = null; void connect(reset); }, 2000);
  };

  const connect = async (reset: boolean) => {
    if (closed) return;
    try {
      if (reset) cursor = await readCursor();
      if (closed) return;
      if (resume) { resume = false; onEvent('resync'); }
      const stream = createSyncEventSource(`/api/watch?since=${cursor}&max_polls=600`);
      source = stream;
      for (const name of EVENT_NAMES) {
        stream.addEventListener(name, (raw) => {
          const next = Number((raw as MessageEvent).lastEventId);
          if (Number.isSafeInteger(next) && next > cursor) cursor = next;
          onEvent(name);
        });
      }
      stream.addEventListener('resync', () => {
        if (source !== stream || closed) return;
        stream.close();
        source = null;
        void readCursor().then((next) => {
          if (closed) return;
          cursor = next;
          onEvent('resync');
          void connect(false);
        }).catch(() => schedule(true));
      });
      stream.onerror = () => {
        if (source !== stream || closed) return;
        stream.close();
        source = null;
        schedule(false);
      };
    } catch {
      schedule(true);
    }
  };

  void connect(true);
  return () => {
    closed = true;
    source?.close();
    if (retry) clearTimeout(retry);
  };
}
