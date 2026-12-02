import { useCallback, useEffect, useRef } from 'react';

const INSTALL_ID_KEY = 'agentflow:client-install-id:v1';
const DISABLED_KEY = 'agentflow:client-usage-disabled:v1';
const REPORTED_PREFIX = 'agentflow:client-usage-reported:v1';

export function clientUsageDisabled(): boolean {
  try { return localStorage.getItem(DISABLED_KEY) === 'true'; } catch { return false; }
}

export function setClientUsageDisabled(disabled: boolean): void {
  try {
    if (disabled) localStorage.setItem(DISABLED_KEY, 'true');
    else localStorage.removeItem(DISABLED_KEY);
  } catch { /* Telemetry preference storage must not block the application. */ }
}

function installId(): string {
  const existing = localStorage.getItem(INSTALL_ID_KEY);
  if (existing && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(existing)) {
    return existing.toLowerCase();
  }
  const id = crypto.randomUUID().toLowerCase();
  localStorage.setItem(INSTALL_ID_KEY, id);
  return id;
}

export function utcActivityDay(date = new Date()): string {
  return date.toISOString().slice(0, 10);
}

export default function ClientUsageReporter({ userId }: { userId: string | null | undefined }) {
  const inFlight = useRef(false);
  const report = useCallback(async () => {
    if (!userId || clientUsageDisabled() || inFlight.current) return;
    let id: string;
    try { id = installId(); } catch { return; }
    const day = utcActivityDay();
    const key = `${REPORTED_PREFIX}:${userId}:${id}`;
    try { if (localStorage.getItem(key) === day) return; } catch { return; }
    inFlight.current = true;
    try {
      const response = await fetch('/api/client-usage', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ install_id: id }),
      });
      if (response.ok) localStorage.setItem(key, day);
    } catch { /* Best effort: never interrupt startup for local usage registration. */ }
    finally { inFlight.current = false; }
  }, [userId]);

  useEffect(() => { void report(); }, [report]);
  useEffect(() => {
    const onFocus = () => void report();
    const onVisibility = () => { if (document.visibilityState === 'visible') void report(); };
    window.addEventListener('focus', onFocus);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      window.removeEventListener('focus', onFocus);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [report]);
  return null;
}
