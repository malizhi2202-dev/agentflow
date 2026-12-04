import { afterEach, expect, it, vi } from 'vitest';
import { useCollab } from '../stores/collab';
import { invalidateCache } from '../utils/requestDedup';

afterEach(() => { vi.unstubAllGlobals(); invalidateCache(); });

it('任务和收件箱连续刷新读取服务端新结果', async () => {
  let version = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    version += 1;
    const body = url.startsWith('/api/tasks?')
      ? { tasks: [{ id: 1, title: `任务 ${version}` }], total: 1, limit: 25, offset: 0 }
      : { action_required: [{ id: 1, title: `通知 ${version}`, action_required: true, read: false }], muted: [], total: 1, unread_count: 1 };
    return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);

  const firstTasks = await useCollab.getState().fetchTasksPage();
  const secondTasks = await useCollab.getState().fetchTasksPage();
  expect(firstTasks.tasks[0].title).toBe('任务 1');
  expect(secondTasks.tasks[0].title).toBe('任务 2');
  await useCollab.getState().fetchInbox();
  expect(useCollab.getState().actionRequired[0].title).toBe('通知 3');
  await useCollab.getState().fetchInbox();
  expect(useCollab.getState().actionRequired[0].title).toBe('通知 4');
  expect(fetchMock).toHaveBeenCalledTimes(4);
  expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/^\/api\/(tasks|inbox)/), { cache: 'no-store' });
});
