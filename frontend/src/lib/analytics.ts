export interface AnalyticsConfig {
  key: string;
  host: string;
  environment?: string;
  appVersion?: string;
}

const EVENT_SCHEMA_VERSION = 2;
const ALLOWED_EVENTS = new Set(['client_unresponsive', 'client_crash']);
const MAX_EXCEPTION_FINGERPRINTS = 50;
const MAX_EXCEPTION_SAMPLES = 3;
let initialized = false;
let loading = false;
let resolved = false;
let resetAfterInitialize = false;
let posthog: typeof import('posthog-js').default | undefined;
let currentUserId: string | null = null;
let environment = 'dev';
let superProperties: Record<string, unknown> = {};
let pendingIdentify: { id: string; properties: Record<string, unknown> } | null = null;
const pendingEvents: Array<{ name: string; properties: Record<string, unknown> } | { error: unknown; properties: Record<string, unknown> }> = [];

export function initAnalytics(config: AnalyticsConfig | null | undefined): boolean {
  if (typeof window === 'undefined') return false;
  if (initialized) return true;
  resolved = true;
  if (!config?.key || !/^https?:\/\//i.test(config.host)) {
    pendingIdentify = null;
    pendingEvents.length = 0;
    return false;
  }
  environment = normalizeEnvironment(config.environment);
  superProperties = {
    client_type: detectClientType(),
    event_schema_version: EVENT_SCHEMA_VERSION,
    environment,
    is_demo: false,
    ...(config.appVersion ? { app_version: config.appVersion } : {}),
  };
  initialized = true;
  loading = true;
  void import('posthog-js').then(({ default: sdk }) => {
    posthog = sdk;
    posthog.init(config.key, {
      api_host: config.host,
      person_profiles: 'identified_only',
      capture_pageview: false,
      autocapture: false,
      capture_heatmaps: false,
      capture_dead_clicks: false,
      capture_exceptions: true,
      disable_session_recording: true,
      disable_surveys: true,
      before_send: (event) => {
        if (event?.event !== '$exception') return event;
        const properties = event.properties as Record<string, unknown> | undefined;
        if (!properties || isBenignException(properties)) return null;
        redactExceptionProperties(properties);
        return shouldDropException(properties) ? null : event;
      },
    });
    if (resetAfterInitialize) posthog.reset();
    posthog.register(superProperties);
    loading = false;
    if (pendingIdentify) {
      currentUserId = pendingIdentify.id;
      posthog.identify(pendingIdentify.id, pendingIdentify.properties);
      pendingIdentify = null;
    }
    while (pendingEvents.length) {
      const pending = pendingEvents.shift()!;
      if ('name' in pending) sendEvent(pending.name, pending.properties);
      else sendException(pending.error, pending.properties);
    }
  }).catch(() => {
    initialized = false;
    loading = false;
    pendingEvents.length = 0;
    pendingIdentify = null;
  });
  return true;
}

export function detectClientType(): 'desktop' | 'web' {
  if (typeof window === 'undefined') return 'web';
  const runtime = window as Window & { electron?: unknown; desktopAPI?: unknown };
  return runtime.electron || runtime.desktopAPI || /Electron/i.test(navigator.userAgent) ? 'desktop' : 'web';
}

export function identify(userId: string, properties: Record<string, unknown> = {}): void {
  currentUserId = userId;
  if (!initialized) {
    if (!resolved) pendingIdentify = { id: userId, properties };
    return;
  }
  if (!posthog) pendingIdentify = { id: userId, properties };
  else posthog.identify(userId, properties);
}

export function resetAnalytics(): void {
  currentUserId = null;
  pendingIdentify = null;
  pendingEvents.length = 0;
  if (!initialized) return;
  if (!posthog && loading) {
    resetAfterInitialize = true;
    return;
  }
  resetAfterInitialize = false;
  if (!posthog) return;
  posthog.reset();
  posthog.register(superProperties);
}

export function captureEvent(name: string, properties: Record<string, unknown> = {}): void {
  if (!ALLOWED_EVENTS.has(name)) return;
  if (name === 'client_crash' && detectClientType() !== 'desktop') return;
  const enriched = {
    ...properties,
    ...(currentUserId ? { user_id: currentUserId } : {}),
    event_schema_version: EVENT_SCHEMA_VERSION,
    environment,
    is_demo: false,
  };
  if (!initialized && !resolved) queueEvent({ name, properties: enriched });
  else if (initialized && !posthog) queueEvent({ name, properties: enriched });
  else if (posthog) sendEvent(name, enriched);
}

export function captureException(error: unknown, properties: Record<string, unknown> = {}): void {
  const enriched = {
    ...properties,
    ...(currentUserId ? { user_id: currentUserId } : {}),
    event_schema_version: EVENT_SCHEMA_VERSION,
    environment,
    is_demo: false,
  };
  if (!initialized && !resolved) queueEvent({ error, properties: enriched });
  else if (initialized && !posthog) queueEvent({ error, properties: enriched });
  else if (posthog) sendException(error, enriched);
}

function queueEvent(event: (typeof pendingEvents)[number]): void {
  if (pendingEvents.length < 25) pendingEvents.push(event);
}

function sendEvent(name: string, properties: Record<string, unknown>): void {
  posthog?.capture(name, properties);
}

function sendException(error: unknown, properties: Record<string, unknown>): void {
  posthog?.captureException(error, properties);
}

const REDACTED = '[redacted]';
const REDACTION_PATTERNS: Array<[RegExp, string]> = [
  [/[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}/gi, REDACTED],
  [/((?:https?|file):\/\/[^\s?#]*)[?#]\S*/gi, `$1?${REDACTED}`],
  [/\b[A-Za-z0-9_-]{24,}\b/g, REDACTED],
];

function redactText(value: unknown): unknown {
  if (typeof value !== 'string') return value;
  return REDACTION_PATTERNS.reduce((result, [pattern, replacement]) => result.replace(pattern, replacement), value);
}

function redactExceptionProperties(properties: Record<string, unknown>): void {
  if ('$exception_message' in properties) properties.$exception_message = redactText(properties.$exception_message);
  const list = properties.$exception_list;
  if (Array.isArray(list)) {
    for (const entry of list) {
      if (entry && typeof entry === 'object' && 'value' in entry) {
        (entry as Record<string, unknown>).value = redactText((entry as Record<string, unknown>).value);
      }
    }
  }
}

function isBenignException(properties: Record<string, unknown>): boolean {
  const messages = [properties.$exception_message,
    ...(Array.isArray(properties.$exception_list) ? properties.$exception_list.map((row) =>
      row && typeof row === 'object' ? (row as Record<string, unknown>).value : undefined) : [])];
  return messages.some((message) => typeof message === 'string' && /ResizeObserver loop/i.test(message));
}

function shouldDropException(properties: Record<string, unknown>): boolean {
  try {
    const list = properties.$exception_list;
    const first = Array.isArray(list) ? list[0] as Record<string, unknown> | undefined : undefined;
    const stack = first?.stacktrace as { frames?: Array<Record<string, unknown>> } | undefined;
    const frames = stack?.frames;
    const frame = frames?.length ? frames[frames.length - 1] : undefined;
    const key = JSON.stringify([first?.type ?? properties.$exception_type, first?.value ?? properties.$exception_message,
      frame?.filename, frame?.function, frame?.lineno, frame?.colno]);
    if (!key || key === '[]') return false;
    const storage = window.sessionStorage;
    const counts = JSON.parse(storage.getItem('agentflow:exception-fingerprints:v1') || '{}') as Record<string, number>;
    const count = counts[key] || 0;
    if (count >= MAX_EXCEPTION_SAMPLES) return true;
    if (count === 0 && Object.keys(counts).length >= MAX_EXCEPTION_FINGERPRINTS) return false;
    counts[key] = count + 1;
    storage.setItem('agentflow:exception-fingerprints:v1', JSON.stringify(counts));
    return false;
  } catch {
    return false;
  }
}

function normalizeEnvironment(value?: string): string {
  const normalized = (value || '').trim().toLowerCase();
  if (['production', 'prod'].includes(normalized)) return 'production';
  if (['staging', 'stage'].includes(normalized)) return 'staging';
  return 'dev';
}
