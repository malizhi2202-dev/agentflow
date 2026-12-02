import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useGroupChat } from '../stores/groupChat';
import { useAuth } from '../stores/auth';
import { setActiveWorkspaceId } from '../lib/workspaceContext';
import GroupComposer from '../components/chat/GroupComposer';
import GroupAttachments from '../components/chat/GroupAttachments';
import GroupChat from '../components/chat/GroupChat';

const group = { id: 41, workspace_id: 7, kind: 'group' as const, owner_id: 'alice', agent_id: null,
  channel_type: 'web', title: '附件群', created_at: '', updated_at: '' };
const attachment = { id: '00000000-0000-0000-0000-000000000001', conversation_id: 41, message_id: null,
  filename: 'brief.md', content_type: 'text/markdown', size_bytes: 7, status: 'uploaded',
  download_url: '/api/chat/groups/41/attachments/00000000-0000-0000-0000-000000000001?workspace_id=7' };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const fetchMock = vi.fn();
beforeEach(() => {
  sessionStorage.clear(); setActiveWorkspaceId(7);
  useAuth.setState({ currentUser: { id: 'alice' } as never });
  vi.stubGlobal('fetch', fetchMock); fetchMock.mockReset();
  fetchMock.mockImplementation(async (url: string, init: RequestInit = {}) => {
    if (url.endsWith('/attachments') && init.method === 'POST') return json(attachment, 201);
    if (url.endsWith('/attachments')) return json({ attachments: [attachment] });
    if (init.method === 'DELETE') return new Response(null, { status: 204 });
    if (url.includes('/messages') && init.method === 'POST') {
      const draft = JSON.parse(String(init.body));
      return json({ message: { ...draft, id: 1, conversation_id: 41, sender_user_id: 'alice',
        role: 'user', attachments: [{ ...attachment, message_id: 1 }], created_at: '', status: 'done' }, event_watermark: 1 }, 201);
    }
    if (url.includes('/messages')) return json({ messages: [], has_more: false, event_watermark: 0 });
    if (url.endsWith('/unread')) return json({ unread_count: 0, last_read_message_id: 0, event_watermark: 0 });
    if (url.startsWith('/api/workspaces')) return json({ members: [] });
    return json([]);
  });
});
afterEach(() => { cleanup(); useGroupChat.getState().close(); vi.unstubAllGlobals(); setActiveWorkspaceId(null); });

describe('群文件发送', () => {
  it('真实FormData上传不设JSON头，上传完成后允许纯附件消息并携带UUID', async () => {
    await useGroupChat.getState().open(group);
    await useGroupChat.getState().addFiles([new File(['# brief'], 'brief.md', { type: 'text/markdown' })]);
    const upload = fetchMock.mock.calls.find(([url, init]) => url.endsWith('/attachments') && init.method === 'POST')!;
    expect(upload[1].body).toBeInstanceOf(FormData);
    expect(new Headers(upload[1].headers).has('Content-Type')).toBe(false);
    expect(useGroupChat.getState().uploads[0].status).toBe('uploaded');
    expect(await useGroupChat.getState().send({ content: '', mentions: [], mention_all: false,
      reply_to_message_id: null, attachment_ids: [attachment.id] })).toBe(true);
    expect(useGroupChat.getState().messages[0].attachments?.[0].id).toBe(attachment.id);
    expect(useGroupChat.getState().uploads).toEqual([]);
  });

  it('文件选择入口和上传状态可见，正在上传时不能发送', () => {
    const choose = vi.fn();
    render(<GroupComposer options={[]} reply={null} onCancelReply={vi.fn()} onSend={vi.fn()}
      onDiscard={vi.fn()} uncertain={false} disabled={false} sending={false} failed={false}
      uploads={[{ localId: 'upload', filename: 'brief.md', status: 'uploading' }]}
      onFiles={choose} onRemoveUpload={vi.fn()} onRetryUpload={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('选择群附件'), { target: { files: [new File(['abc'], 'brief.md')] } });
    expect(choose).toHaveBeenCalledOnce();
    expect(screen.getByText('正在上传')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '取消上传 brief.md' })).toBeInTheDocument();
    fireEvent.change(screen.getByRole('textbox', { name: '输入群消息' }), { target: { value: '正文' } });
    expect(screen.getByRole('button', { name: '发送群消息' })).toBeDisabled();
  });

  it('上传失败可以重试，失败附件阻止发出不完整消息', async () => {
    await useGroupChat.getState().open(group);
    const normal = fetchMock.getMockImplementation()!;
    let attempt = 0;
    fetchMock.mockImplementation((url, init) => url.endsWith('/attachments') && init?.method === 'POST'
      && ++attempt === 1 ? Promise.reject(new Error('网络中断')) : normal(url, init));
    await useGroupChat.getState().addFiles([new File(['abc'], 'brief.md')]);
    const item = useGroupChat.getState().uploads[0];
    expect(item).toMatchObject({ status: 'error', error: '网络中断' });
    expect(await useGroupChat.getState().send({ content: '正文', mentions: [], mention_all: false, reply_to_message_id: null })).toBe(false);
    await useGroupChat.getState().retryUpload(item.localId);
    expect(useGroupChat.getState().uploads[0].status).toBe('uploaded');
  });

  it('取消会中止请求，迟到的完成结果不会恢复附件；切账号也清理文件', async () => {
    await useGroupChat.getState().open(group);
    let complete!: (response: Response) => void;
    let signal!: AbortSignal;
    fetchMock.mockImplementation((_url, init) => { signal = init.signal; return new Promise(resolve => { complete = resolve; }); });
    const uploading = useGroupChat.getState().addFiles([new File(['abc'], 'brief.md')]);
    useGroupChat.getState().removeUpload(useGroupChat.getState().uploads[0].localId);
    expect(signal.aborted).toBe(true);
    complete(json(attachment, 201)); await uploading;
    expect(useGroupChat.getState().uploads).toEqual([]);
    const second = useGroupChat.getState().addFiles([new File(['abc'], 'second.md')]);
    useAuth.setState({ currentUser: { id: 'bob' } as never });
    expect(signal.aborted).toBe(true);
    complete(json(attachment, 201)); await second;
    expect(useGroupChat.getState().uploads).toEqual([]);
  });

  it('选择空文件或超限文件只显示错误，不发上传请求，最多保留十个附件', async () => {
    await useGroupChat.getState().open(group); fetchMock.mockClear();
    const large = new File(['abc'], 'huge.png', { type: 'image/png' });
    Object.defineProperty(large, 'size', { value: 21 * 1024 * 1024 });
    await useGroupChat.getState().addFiles([new File([], 'empty.md'), large]);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(useGroupChat.getState().uploads.map(item => item.error)).toEqual(['不能上传空文件', '文件超过 20 MiB 限制']);
    await useGroupChat.getState().addFiles(Array.from({ length: 12 }, (_, i) => new File([], `empty-${i}`)));
    expect(useGroupChat.getState().uploads).toHaveLength(10);
    expect(useGroupChat.getState().uploadNotice).toMatch('最多选择 10');
  });

  it('附件发送结果未知时关闭并恢复仍沿用同一ID与key，放弃不会删除可能已发送的附件', async () => {
    await useGroupChat.getState().open(group);
    await useGroupChat.getState().addFiles([new File(['abc'], 'brief.md')]);
    const normal = fetchMock.getMockImplementation()!;
    let failures = 0;
    fetchMock.mockImplementation((url, init) => url.endsWith('/messages') && init?.method === 'POST'
      && ++failures === 1 ? Promise.reject(new Error('响应丢失')) : normal(url, init));
    await useGroupChat.getState().send({ content: '', mentions: [], mention_all: false,
      reply_to_message_id: null, attachment_ids: [attachment.id] });
    const key = useGroupChat.getState().failedDraft!.client_message_id;
    useGroupChat.getState().close(); await useGroupChat.getState().open(group);
    expect(useGroupChat.getState().failedDraft).toMatchObject({ client_message_id: key, attachment_ids: [attachment.id] });
    expect(useGroupChat.getState().uploads[0].filename).toBe('brief.md');
    useGroupChat.getState().removeUpload(attachment.id);
    expect(useGroupChat.getState().uploads).toHaveLength(1);
    expect(await useGroupChat.getState().send()).toBe(true);
    const payloads = fetchMock.mock.calls.filter(([url, init]) => url.endsWith('/messages') && init?.method === 'POST')
      .map(([, init]) => JSON.parse(init.body));
    expect(payloads[0]).toEqual(payloads[1]);
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
  });

  it('上传403后撤销发送能力并清理附件', async () => {
    await useGroupChat.getState().open(group);
    fetchMock.mockResolvedValue(json({ detail: '群已不可访问' }, 403));
    await useGroupChat.getState().addFiles([new File(['abc'], 'brief.md')]);
    expect(useGroupChat.getState().ready).toBe(false);
    expect(useGroupChat.getState().uploads).toEqual([]);
    expect(useGroupChat.getState().error).toBe('群已不可访问');
  });

  it('纯附件提交来自已上传条目，并且失败发送期间不能移除文件', async () => {
    const send = vi.fn().mockResolvedValue(true);
    const props = { options: [], reply: null, onCancelReply: vi.fn(), onSend: send,
      onDiscard: vi.fn(), uncertain: false, disabled: false, sending: false, failed: false,
      uploads: [{ localId: 'a', filename: attachment.filename, status: 'uploaded' as const, attachment }], onRemoveUpload: vi.fn() };
    const view = render(<GroupComposer {...props} />);
    fireEvent.click(screen.getByRole('button', { name: '发送群消息' }));
    await waitFor(() => expect(send).toHaveBeenCalledWith(expect.objectContaining({ content: '', attachment_ids: [attachment.id] })));
    view.rerender(<GroupComposer {...props} failed />);
    expect(screen.getByRole('button', { name: '移除附件 brief.md' })).toBeDisabled();
  });

  it('图片预览失败保留下载；PDF/MD不嵌活动内容，音视频仅原生播放器', () => {
    render(<GroupAttachments conversationId={41} attachments={[
      { ...attachment, filename: 'photo.png', content_type: 'image/png' },
      ...['application/pdf', 'text/markdown', 'audio/mpeg', 'video/mp4'].map((mime, i) => ({ ...attachment,
        id: attachment.id.slice(0, -1) + (i + 2), filename: `file-${i}`, content_type: mime,
        download_url: attachment.download_url.replace(attachment.id, attachment.id.slice(0, -1) + (i + 2)) })),
    ]} />);
    const preview = screen.getByRole('img', { name: '图片预览：photo.png' });
    fireEvent.error(preview);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.getAllByRole('link')).toHaveLength(5);
    expect(document.querySelector('iframe,object,embed')).toBeNull();
    expect(document.querySelectorAll('video[controls],audio[controls]')).toHaveLength(2);
  });

  it('拒绝跨群、跨域、活动URL与已删除文件的下载/图片入口', () => {
    const view = render(<GroupAttachments conversationId={41} attachments={[{ ...attachment, content_type: 'image/png', download_url: 'https://evil.test/pixel' }]} />);
    expect(screen.queryByRole('link')).not.toBeInTheDocument(); expect(screen.queryByRole('img')).not.toBeInTheDocument();
    for (const patch of [{ download_url: 'javascript:alert(1)' }, { conversation_id: 99 }, { status: 'deleted' }]) {
      view.rerender(<GroupAttachments conversationId={41} attachments={[{ ...attachment, ...patch }]} />);
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
    }
  });

  it('引用纯附件消息时显示文件名，避免只有空作者标签', async () => {
    const normal = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url, init) => url.includes('/messages') && !init?.method
      ? json({ messages: [{ id: 1, content: '', attachments: [attachment], role: 'user', sender_user_id: 'alice',
        mentions: [], created_at: '2026-11-30T10:00:00Z' }], has_more: false, event_watermark: 0 }) : normal(url, init));
    render(<GroupChat group={group} userId="alice" agents={[]} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: '回复消息 1' }));
    expect(screen.getByText('回复 #1：brief.md')).toBeInTheDocument();
  });
});
