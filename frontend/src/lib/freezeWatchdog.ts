import { captureEvent } from './analytics';

const THRESHOLD_MS = 2000;
const COOLDOWN_MS = 60_000;
let installed = false;
let lastReportedAt = 0;

export function installFreezeWatchdog(): void {
  if (installed || typeof window === 'undefined' || typeof PerformanceObserver === 'undefined') return;
  installed = true;
  try {
    const observer = new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (entry.duration < THRESHOLD_MS) continue;
        const now = Date.now();
        if (now - lastReportedAt < COOLDOWN_MS) continue;
        lastReportedAt = now;
        captureEvent('client_unresponsive', {
          source: 'longtask', duration_ms: Math.round(entry.duration),
          path: typeof location === 'undefined' ? undefined : location.pathname,
        });
      }
    });
    observer.observe({ type: 'longtask' });
  } catch { /* Long Task API is unavailable in some browsers. */ }
}
