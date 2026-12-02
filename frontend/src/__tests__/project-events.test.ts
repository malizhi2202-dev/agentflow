import { afterEach, expect, it, vi } from 'vitest';
import { subscribeToProjectUpdates } from '../utils/projectEvents';

class MockEventSource {
  static instances: MockEventSource[] = [];
  listeners = new Map<string, EventListener>();
  onerror: ((event: Event) => void) | null = null;
  closed = false;

  constructor(readonly url: string) { MockEventSource.instances.push(this); }
  addEventListener(type: string, listener: EventListener) { this.listeners.set(type, listener); }
  close() { this.closed = true; }
  emit(type: string, data = '', lastEventId = '') {
    this.listeners.get(type)?.({ data, lastEventId } as MessageEvent<string>);
  }
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  MockEventSource.instances = [];
});

it('从已收到的 change 游标恢复连接，并忽略重复 project 事件', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('EventSource', MockEventSource);
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ cursor: 40 }) })));
  const listener = vi.fn();
  const unsubscribe = subscribeToProjectUpdates(listener);
  await vi.waitFor(() => expect(MockEventSource.instances).toHaveLength(1));

  const first = MockEventSource.instances[0];
  expect(first.url).toBe('/api/watch?since=40&max_polls=600');
  first.emit('project:updated', '{"project_id":7}', '41');
  first.emit('change', '{"resource_type":"workflow"}', '42');
  expect(listener).toHaveBeenCalledWith(7);
  first.onerror?.(new Event('error'));
  await vi.advanceTimersByTimeAsync(1000);
  await vi.waitFor(() => expect(MockEventSource.instances).toHaveLength(2));

  const second = MockEventSource.instances[1];
  expect(second.url).toBe('/api/watch?since=42&max_polls=600');
  second.emit('project:updated', '{"project_id":7}', '41');
  second.emit('project:updated', '{"project_id":8}', '43');
  expect(listener.mock.calls.map(([projectId]) => projectId)).toEqual([null, 7, null, 8]);
  unsubscribe();
  expect(second.closed).toBe(true);
});

it('删除项目事件刷新项目视图、隐藏 ACL 快照并按事件 ID 去重', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('EventSource', MockEventSource);
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ cursor: 40 }) })));
  const listener = vi.fn();
  const unsubscribe = subscribeToProjectUpdates(listener);
  await vi.waitFor(() => expect(MockEventSource.instances).toHaveLength(1));

  const first = MockEventSource.instances[0];
  first.emit('project:deleted', '{"project_id":9,"_acl":{"reader_ids":["alice"]}}', '41');
  first.emit('project:deleted', '{"project_id":9,"_acl":{"reader_ids":["alice"]}}', '41');
  first.emit('project:deleted', '{"project_id":10}', '42');
  expect(listener.mock.calls.map(([projectId]) => projectId)).toEqual([null, 9, 10]);

  first.onerror?.(new Event('error'));
  await vi.advanceTimersByTimeAsync(1000);
  await vi.waitFor(() => expect(MockEventSource.instances).toHaveLength(2));
  expect(MockEventSource.instances[1].url).toBe('/api/watch?since=42&max_polls=600');
  unsubscribe();
});

it('游标过期时先刷新数据，再以新高水位重新订阅', async () => {
  vi.stubGlobal('EventSource', MockEventSource);
  const fetchMock = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ cursor: 5 }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ cursor: 50 }) });
  vi.stubGlobal('fetch', fetchMock);
  const listener = vi.fn();
  const unsubscribe = subscribeToProjectUpdates(listener);
  await vi.waitFor(() => expect(MockEventSource.instances).toHaveLength(1));

  MockEventSource.instances[0].emit('resync', '{"reason":"cursor_expired"}');
  await vi.waitFor(() => expect(MockEventSource.instances).toHaveLength(2));

  expect(listener).toHaveBeenCalledWith(null);
  expect(MockEventSource.instances[1].url).toBe('/api/watch?since=50&max_polls=600');
  expect(MockEventSource.instances[0].closed).toBe(true);
  unsubscribe();
});
