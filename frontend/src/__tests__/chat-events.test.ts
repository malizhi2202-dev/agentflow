import { afterEach, expect, it, vi } from 'vitest';
import { subscribeToChatEvents } from '../utils/chatEvents';
import { setActiveWorkspaceId } from '../lib/workspaceContext';

afterEach(() => { vi.unstubAllGlobals(); setActiveWorkspaceId(null); });

it('订阅会话生命周期并把事件交给页面刷新历史', () => {
  const listeners = new Map<string, EventListener>();
  const close = vi.fn();
  const addEventListener = vi.fn((type: string, listener: EventListener) => listeners.set(type, listener));
  const EventSourceMock = vi.fn(() => ({ addEventListener, close })) as any;
  vi.stubGlobal('EventSource', EventSourceMock);
  const received = vi.fn();

  const unsubscribe = subscribeToChatEvents(42, received);
  expect(EventSourceMock).toHaveBeenCalledWith('/api/chat/conversations/42/events');
  listeners.get('chat:done')?.({ data: '{"agent_message_id":8}' } as MessageEvent);
  expect(received).toHaveBeenCalledWith({
    type: 'chat:done', conversationId: 42, payload: { agent_message_id: 8 },
  });
  unsubscribe();
  expect(close).toHaveBeenCalledOnce();
});

it('通过 EventSource 查询参数携带当前工作区', () => {
  const EventSourceMock = vi.fn(() => ({ addEventListener: vi.fn(), close: vi.fn() })) as any;
  vi.stubGlobal('EventSource', EventSourceMock);
  setActiveWorkspaceId(23);

  subscribeToChatEvents(42, vi.fn());

  expect(EventSourceMock).toHaveBeenCalledWith('/api/chat/conversations/42/events?workspace_id=23');
});
