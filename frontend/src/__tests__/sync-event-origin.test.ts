import { afterEach, expect, it, vi } from 'vitest';
import { createSyncEventSource, setSyncServerBaseUrl } from '../lib/apiClient';

afterEach(() => {
  setSyncServerBaseUrl('');
  vi.unstubAllGlobals();
});

it('routes realtime events to the selected sync server with session credentials', () => {
  const EventSourceMock = vi.fn(() => ({ close: vi.fn() })) as any;
  vi.stubGlobal('EventSource', EventSourceMock);
  setSyncServerBaseUrl('https://sync.example.test');

  createSyncEventSource('/api/watch?since=12');

  expect(EventSourceMock).toHaveBeenCalledWith(
    'https://sync.example.test/api/watch?since=12',
    { withCredentials: true },
  );
});
