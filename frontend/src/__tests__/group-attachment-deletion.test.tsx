import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { useGroupChat } from '../stores/groupChat';
import { useAuth } from '../stores/auth';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import { subscribeGroupEvents } from '../utils/groupChatEvents';
import GroupAttachments from '../components/chat/GroupAttachments';

const group = { id: 41, workspace_id: 7, kind: 'group' as const, owner_id: 'alice', agent_id: null,
  channel_type: 'web', title: '删除验收群', created_at: '', updated_at: '' };
const file = { id: '00000000-0000-0000-0000-000000000001', conversation_id: 41, message_id: 2,
  filename: 'old.png', content_type: 'image/png', size_bytes: 100, status: 'uploaded',
  download_url: '/api/chat/groups/41/attachments/00000000-0000-0000-0000-000000000001?workspace_id=7' };
const old = { id: 2, conversation_id: 41, role: 'user' as const, sender_user_id: 'bob', content: '',
  status: 'done', created_at: '', mentions: [], mention_all: false, reply_to_message_id: null,
  client_message_id: 'old', attachments: [file] };
const json = (body: unknown) => new Response(JSON.stringify(body));
const fetchMock = vi.fn();
let watermark = 5;
let deleted = false;
beforeEach(async () => {
  watermark = 5; deleted = false;
  setActiveWorkspaceId(7); useAuth.setState({ currentUser: { id: 'alice' } as never });
  vi.stubGlobal('fetch', fetchMock); fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string) => {
    if (url.includes('/messages')) return json({ messages: url.includes('after_id=200') ? []
      : url.includes('before_id=3') ? [{ ...old, attachments: [{ ...file, status: deleted ? 'deleted' : 'uploaded' }] }]
      : [old], has_more: false, next_after_id: 200, next_before_id: 2, event_watermark: watermark });
    if (url.endsWith('/unread')) return json({ unread_count: 0, last_read_message_id: 200, event_watermark: watermark });
    if (url.startsWith('/api/workspaces')) return json({ members: [] });
    return json([]);
  });
  await useGroupChat.getState().open(group);
});
afterEach(() => { cleanup(); useGroupChat.getState().close(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); setActiveWorkspaceId(null); });

it('纯轮询发现新事件水位后回读已加载旧页的附件消息，移除预览和下载', async () => {
  const view = render(<GroupAttachments attachments={useGroupChat.getState().messages[0].attachments!} conversationId={41} />);
  expect(screen.getByRole('img')).toBeInTheDocument();
  deleted = true; watermark = 6;
  await useGroupChat.getState().sync();
  expect(useGroupChat.getState().messages[0].attachments![0].status).toBe('deleted');
  view.rerender(<GroupAttachments attachments={useGroupChat.getState().messages[0].attachments!} conversationId={41} />);
  expect(screen.queryByRole('img')).not.toBeInTheDocument(); expect(screen.queryByRole('link')).not.toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('已删除');
  expect(fetchMock.mock.calls.some(([url]) => url.includes('before_id=3&limit=1'))).toBe(true);
});

it('稳定水位不反复查询旧消息，重连强制复核可以发现错过的删除', async () => {
  fetchMock.mockClear();
  await useGroupChat.getState().sync();
  expect(fetchMock.mock.calls.some(([url]) => url.includes('before_id=3'))).toBe(false);
  deleted = true;
  await useGroupChat.getState().sync(true);
  expect(useGroupChat.getState().messages[0].attachments![0].status).toBe('deleted');
});

it('旧消息回读暂时失败不推进校验水位，下轮轮询继续复核', async () => {
  const normal = fetchMock.getMockImplementation()!;
  let attempts = 0;
  fetchMock.mockImplementation(async (url: string) => url.includes('before_id=3') && ++attempts === 1
    ? new Response(JSON.stringify({ detail: '暂时不可用' }), { status: 503 }) : normal(url));
  deleted = true; watermark = 6;
  expect(await useGroupChat.getState().sync()).toBe(false);
  expect(await useGroupChat.getState().sync()).toBe(true);
  expect(attempts).toBe(2);
  expect(useGroupChat.getState().messages[0].attachments![0].status).toBe('deleted');
});

it('切群后丢弃迟到的附件回读；跨群删除事件不能污染当前群', async () => {
  useGroupChat.getState().attachmentDeleted({ conversation_id: 99, message_id: 2, attachment_id: file.id });
  expect(useGroupChat.getState().messages[0].attachments![0].status).toBe('uploaded');
  const normal = fetchMock.getMockImplementation()!;
  let finish!: (value: Response) => void;
  let started!: () => void;
  const reading = new Promise<void>(resolve => { started = resolve; });
  fetchMock.mockImplementation((url: string) => url.includes('before_id=3')
    ? new Promise(resolve => { finish = resolve; started(); }) : normal(url));
  watermark = 6;
  const pending = useGroupChat.getState().sync(); await reading;
  useGroupChat.getState().close();
  finish(json({ messages: [{ ...old, attachments: [{ ...file, status: 'deleted' }] }], event_watermark: 6 }));
  expect(await pending).toBe(false);
  expect(useGroupChat.getState().messages).toEqual([]);
});

it('历史页在删除复核期间迟到时，下轮仍会复核刚载入的旧附件', async () => {
  const earlier = { ...old, id: 1, attachments: [{ ...file, id: file.id.slice(0, -1) + '2', message_id: 1 }] };
  useGroupChat.setState({ hasOlder: true, historyCursor: 2 });
  const normal = fetchMock.getMockImplementation()!;
  let finishHistory!: (value: Response) => void, finishCheck!: (value: Response) => void;
  let checking!: () => void;
  const checkStarted = new Promise<void>(resolve => { checking = resolve; });
  let firstCheck = true;
  fetchMock.mockImplementation((url: string) => {
    if (url.includes('limit=50&before_id=2')) return new Promise(resolve => { finishHistory = resolve; });
    if (url.includes('before_id=3&limit=1') && firstCheck) {
      firstCheck = false; checking(); return new Promise(resolve => { finishCheck = resolve; });
    }
    if (url.includes('before_id=2&limit=1')) return Promise.resolve(json({ messages: [{ ...earlier,
      attachments: earlier.attachments.map(item => ({ ...item, status: 'deleted' })) }], event_watermark: 6 }));
    return normal(url);
  });
  const loading = useGroupChat.getState().loadOlder(); watermark = 6;
  const syncing = useGroupChat.getState().sync(); await checkStarted;
  finishHistory(json({ messages: [earlier], has_more: false, next_before_id: 1, event_watermark: 5 }));
  await loading;
  finishCheck(json({ messages: [old], event_watermark: 6 })); await syncing;
  await useGroupChat.getState().sync();
  expect(useGroupChat.getState().messages.find(message => message.id === 1)?.attachments?.[0].status).toBe('deleted');
});

it('实时删除事件在新消息补查正在进行时立即隐藏附件，并抵御迟到的旧元数据', async () => {
  let finish!: (value: Response) => void;
  const normal = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url: string) => url.includes('after_id=200')
    ? new Promise(resolve => { finish = resolve; }) : normal(url));
  const pending = useGroupChat.getState().sync();
  useGroupChat.getState().attachmentDeleted({ conversation_id: 41, message_id: 2, attachment_id: file.id });
  expect(useGroupChat.getState().messages[0].attachments![0].status).toBe('deleted');
  finish(json({ messages: [old], has_more: false, next_after_id: 200, event_watermark: 5 }));
  await pending;
  expect(useGroupChat.getState().messages[0].attachments![0].status).toBe('deleted');
});

it('订阅删除事件并保留事件水位，重复和跨群删除不触发', () => {
  const listeners = new Map<string, (event: MessageEvent) => void>();
  class Stream {
    onopen = null; onerror = null;
    constructor() { /* minimal browser stream contract */ }
    addEventListener(type: string, listener: (event: MessageEvent) => void) { listeners.set(type, listener); }
    close() { /* no network in this unit test */ }
  }
  vi.stubGlobal('EventSource', Stream);
  const receive = vi.fn();
  const stop = subscribeGroupEvents({ conversationId: 41, workspaceId: 7, sinceId: 5,
    onEvent: receive, onReconnect: vi.fn().mockResolvedValue(true), onState: vi.fn() });
  const notify = (cid: number, id: number) => listeners.get('attachment.deleted')?.(new MessageEvent('attachment.deleted', {
    lastEventId: String(id), data: JSON.stringify({ conversation_id: cid, message_id: 2, attachment_id: file.id }),
  }));
  notify(99, 6); expect(receive).not.toHaveBeenCalled();
  notify(41, 6); notify(41, 6);
  expect(receive).toHaveBeenCalledTimes(1);
  expect(receive).toHaveBeenCalledWith(expect.objectContaining({ type: 'attachment.deleted', message_id: 2, attachment_id: file.id }));
  stop();
});
