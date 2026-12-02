import { beforeEach, expect, it, vi } from 'vitest';

const { posthog } = vi.hoisted(() => ({ posthog: {
  init: vi.fn(), identify: vi.fn(), reset: vi.fn(), register: vi.fn(), capture: vi.fn(), captureException: vi.fn(),
} }));

vi.mock('posthog-js', () => ({ default: posthog }));

beforeEach(() => {
  vi.clearAllMocks();
  vi.resetModules();
  sessionStorage.clear();
});

it('keeps product analytics inert without a public key', async () => {
  const { initAnalytics, captureEvent, identify } = await import('../lib/analytics');
  expect(initAnalytics(null)).toBe(false);
  captureEvent('client_unresponsive', { duration_ms: 2100 });
  identify('alice', { email: 'alice@example.test' });
  expect(posthog.init).not.toHaveBeenCalled();
  expect(posthog.capture).not.toHaveBeenCalled();
});

it('initializes only the allowlisted client signals and clears identity on reset', async () => {
  const { initAnalytics, captureEvent, identify, resetAnalytics } = await import('../lib/analytics');
  expect(initAnalytics({ key: 'public-key', host: 'https://ph.example.test', environment: 'production' })).toBe(true);
  await vi.waitFor(() => expect(posthog.init).toHaveBeenCalledOnce());
  const [, options] = posthog.init.mock.calls[0] as [string, Record<string, unknown>];
  expect(options).toMatchObject({
    api_host: 'https://ph.example.test',
    capture_pageview: false,
    autocapture: false,
    capture_heatmaps: false,
    capture_dead_clicks: false,
    capture_exceptions: true,
    disable_session_recording: true,
    disable_surveys: true,
  });
  identify('alice', { email: 'alice@example.test', name: 'Alice' });
  captureEvent('client_unresponsive', { duration_ms: 2300 });
  captureEvent('client_crash', { source: 'renderer' });
  captureEvent('page_view', { path: '/private' });
  expect(posthog.identify).toHaveBeenCalledWith('alice', { email: 'alice@example.test', name: 'Alice' });
  expect(posthog.capture).toHaveBeenCalledTimes(1);
  expect(posthog.capture).toHaveBeenCalledWith('client_unresponsive', expect.objectContaining({
    duration_ms: 2300, user_id: 'alice', event_schema_version: 2, environment: 'production',
  }));
  expect(posthog.register).toHaveBeenCalledWith(expect.objectContaining({
    client_type: 'web', event_schema_version: 2, environment: 'production',
  }));
  resetAnalytics();
  expect(posthog.reset).toHaveBeenCalledOnce();
  expect(posthog.register).toHaveBeenCalledWith(expect.objectContaining({ client_type: 'web' }));
});

it('redacts exception values before deduplication and drops repeated fingerprints', async () => {
  const { initAnalytics } = await import('../lib/analytics');
  initAnalytics({ key: 'public-key', host: 'https://ph.example.test' });
  await vi.waitFor(() => expect(posthog.init).toHaveBeenCalledOnce());
  const [, options] = posthog.init.mock.calls[0] as [string, { before_send: (event: any) => any }];
  const exception = {
    event: '$exception',
    properties: {
      $exception_message: 'failed for alice@example.test token abcdefghijklmnopqrstuvwxyz123456',
      $exception_list: [{ type: 'Error', value: 'failed for alice@example.test' }],
    },
  };
  expect(options.before_send(exception)).toBe(exception);
  expect(exception.properties.$exception_message).not.toContain('alice@example.test');
  const duplicate = () => options.before_send({
    event: '$exception', properties: JSON.parse(JSON.stringify(exception.properties)),
  });
  expect(duplicate()).not.toBeNull();
  expect(duplicate()).not.toBeNull();
  expect(duplicate()).toBeNull();
});
