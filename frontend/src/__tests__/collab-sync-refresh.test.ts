import { afterEach, expect, it, vi } from 'vitest';
import { useCollab, type InboxArchiveFilters } from '../stores/collab';
import { invalidateCache } from '../utils/requestDedup';

afterEach(() => {
  vi.unstubAllGlobals();
  invalidateCache();
  useCollab.setState({ inboxIncludeArchived: false, inboxFilters: null, actionRequired: [], muted: [] });
});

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

it('已归档收件箱收到事件后保留当前筛选条件', async () => {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({ items: [], total: 0, offset: 0 }), {
    headers: { 'Content-Type': 'application/json' },
  }));
  vi.stubGlobal('fetch', fetchMock);
  const filters: InboxArchiveFilters = { statuses: ['done'], priorities: ['high'], actors: [], unreadOnly: true };
  await useCollab.getState().fetchInbox({ includeArchived: true, offset: 0, filters });
  await useCollab.getState().fetchInbox({ includeArchived: true, offset: 0 });
  expect(fetchMock).toHaveBeenNthCalledWith(2,
    '/api/inbox/archived/page?limit=20&offset=0&statuses=done&priorities=high&unread_only=true',
    { cache: 'no-store' },
  );
});

it('收件箱切换筛选后丢弃旧请求的迟到结果', async () => {
  let resolveOld: ((value: Response) => void) | undefined;
  const old = new Promise<Response>((resolve) => { resolveOld = resolve; });
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => String(input) === '/api/inbox'
    ? old
    : Promise.resolve(new Response(JSON.stringify({ items: [], total: 0, offset: 0 }), {
        headers: { 'Content-Type': 'application/json' },
      }))));
  const first = useCollab.getState().fetchInbox({ includeArchived: false });
  await useCollab.getState().fetchInbox({ includeArchived: true, filters: {
    statuses: [], priorities: [], actors: [], unreadOnly: false,
  } });
  resolveOld?.(new Response(JSON.stringify({ action_required: [{ id: 9, title: '过期通知', action_required: true, read: false }], muted: [] }), {
    headers: { 'Content-Type': 'application/json' },
  }));
  await first;
  expect(useCollab.getState().inboxIncludeArchived).toBe(true);
  expect(useCollab.getState().actionRequired).toHaveLength(0);
});

it('切到已归档的请求尚未完成时，同步刷新保持已归档视图', async () => {
  let resolveArchive: ((value: Response) => void) | undefined;
  const pendingArchive = new Promise<Response>((resolve) => { resolveArchive = resolve; });
  let archiveCalls = 0;
  const fetchMock = vi.fn((input: RequestInfo | URL) => String(input).startsWith('/api/inbox/archived/page?')
    ? ++archiveCalls === 1 ? pendingArchive
      : Promise.resolve(new Response(JSON.stringify({ items: [], total: 0, offset: 0 }), {
        headers: { 'Content-Type': 'application/json' },
      }))
    : Promise.reject(new Error(`Unexpected inbox request: ${String(input)}`)));
  vi.stubGlobal('fetch', fetchMock);
  const filters: InboxArchiveFilters = { statuses: ['todo'], priorities: [], actors: [], unreadOnly: false };
  const switching = useCollab.getState().fetchInbox({ includeArchived: true, filters });
  expect(useCollab.getState().inboxIncludeArchived).toBe(true);
  expect(useCollab.getState().inboxFilters).toEqual(filters);
  const state = useCollab.getState();
  await state.fetchInbox({ includeArchived: state.inboxIncludeArchived, offset: state.inboxOffset });
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(fetchMock).toHaveBeenNthCalledWith(2,
    '/api/inbox/archived/page?limit=20&offset=0&statuses=todo', { cache: 'no-store' });
  resolveArchive?.(new Response(JSON.stringify({ items: [], total: 0, offset: 0 }), {
    headers: { 'Content-Type': 'application/json' },
  }));
  await switching;
});
