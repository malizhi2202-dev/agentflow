import { create } from 'zustand';
import { useAuth } from './auth';
import { groupRequest, GroupRequestError, useChat } from './chat';
import { getActiveWorkspaceId } from '../lib/workspaceContext';
import type { GroupConversation, GroupMember, GroupAgentGrant, GroupUserOption,
  GroupMessage, GroupMessageDraft, GroupMessagePage, GroupUnread, GroupAttachment, GroupUpload } from '../components/chat/types';

type Outgoing = GroupMessageDraft & { client_message_id: string };
const draftPrefix = 'agentflow:group-outgoing:v1:';
const draftKey = (user: string, workspace: number, group: number) => `${draftPrefix}${encodeURIComponent(user)}:${workspace}:${group}`;
const validAttachmentIds = (ids: unknown): ids is string[] => Array.isArray(ids) && ids.length <= 10
  && new Set(ids).size === ids.length && ids.every(id => typeof id === 'string'
    && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id));
const uploadControllers = new Map<string, AbortController>();
function createClientMessageId(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') return globalThis.crypto.randomUUID();
  // randomUUID is restricted to secure contexts; the dev/LAN HTTP origin still needs a unique id.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, char => {
    const random = Math.random() * 16 | 0;
    return (char === 'x' ? random : (random & 0x3 | 0x8)).toString(16);
  });
}
const abortUploads = () => { uploadControllers.forEach(controller => controller.abort()); uploadControllers.clear(); };
function savedDraft(key: string): Outgoing | null {
  const raw = sessionStorage.getItem(key);
  if (!raw) return null;
  const draft = JSON.parse(raw) as Outgoing;
  if (typeof draft.content !== 'string' || draft.content.length > 4000
    || typeof draft.client_message_id !== 'string' || !draft.client_message_id.trim() || draft.client_message_id.length > 128
    || !Array.isArray(draft.mentions) || draft.mentions.length > 1000
    || draft.mentions.some(id => !Number.isInteger(id) || id < 1)
    || !validAttachmentIds(draft.attachment_ids ?? []) || typeof draft.mention_all !== 'boolean'
    || (draft.mention_all && draft.mentions.length > 0)
    || (draft.reply_to_message_id !== null && (!Number.isInteger(draft.reply_to_message_id) || draft.reply_to_message_id < 1))) {
    throw new Error('待确认草稿格式损坏，请清除本次草稿后重试');
  }
  return draft;
}
function removeSavedDraft(key: string, clientKey?: string) {
  try {
    if (!clientKey || savedDraft(key)?.client_message_id === clientKey) sessionStorage.removeItem(key);
  } catch { /* 存储不可读时不影响服务端已经确认成功的消息；下次读取仍先对账。 */ }
}
function clearOtherDrafts(user?: string) {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(draftPrefix) && (!user || !key.startsWith(`${draftPrefix}${encodeURIComponent(user)}:`))) sessionStorage.removeItem(key);
    }
  } catch { /* 隐私模式禁用存储时没有可读取的待确认草稿。 */ }
}
interface State {
  groupId: number | null;
  messages: GroupMessage[];
  members: GroupMember[];
  grants: GroupAgentGrant[];
  people: GroupUserOption[];
  unread: GroupUnread;
  watermark: number;
  syncCursor: number;
  historyCursor: number;
  composerKey: string;
  storageBlocked: boolean;
  ready: boolean;
  loading: boolean;
  loadingOlder: boolean;
  hasOlder: boolean;
  sending: boolean;
  failedDraft: Outgoing | null;
  sendUncertain: boolean;
  error: string | null;
  directoryError: string | null;
  uploads: GroupUpload[];
  uploadNotice: string | null;
  addFiles: (files: File[]) => Promise<void>;
  retryUpload: (id: string) => Promise<void>;
  removeUpload: (id: string) => void;
  open: (group: GroupConversation) => Promise<void>;
  close: () => void;
  sync: (refreshAttachments?: boolean) => Promise<boolean>;
  attachmentDeleted: (event: { conversation_id: number; message_id?: number; attachment_id?: string }) => void;
  loadOlder: () => Promise<void>;
  send: (draft?: GroupMessageDraft) => Promise<boolean>;
  discardDraft: () => void;
  markRead: (id: number) => Promise<void>;
}
const empty = { groupId: null, messages: [], members: [], grants: [], people: [],
  unread: { unread_count: 0, last_read_message_id: 0, event_watermark: 0 }, watermark: 0, syncCursor: 0, historyCursor: 0, composerKey: 'new',
  ready: false, loading: false, loadingOlder: false, hasOlder: false, sending: false,
  failedDraft: null, sendUncertain: false, storageBlocked: false, error: null, directoryError: null,
  uploads: [] as GroupUpload[], uploadNotice: null };
let generation = 0;
let syncing = false;
let reading = false;
let scopeUser: string | undefined;
let scopeWorkspace: number | null;
let scopeDraftKey: string | null = null;
let attachmentWatermark = 0;
let attachmentHistoryVersion = 0;
const deletedAttachments = new Set<string>();
const keepDeleted = (message: GroupMessage): GroupMessage => {
  for (const file of message.attachments || []) if (file.status === 'deleted') deletedAttachments.add(file.id);
  return { ...message,
    attachments: message.attachments?.map(file => deletedAttachments.has(file.id) ? { ...file, status: 'deleted' } : file) };
};
const current = (version: number) => version === generation
  && useAuth.getState().currentUser?.id === scopeUser && getActiveWorkspaceId() === scopeWorkspace;
const merge = (previous: GroupMessage[], incoming: GroupMessage[]) => {
  const messages = new Map(previous.map(message => [message.id, message]));
  incoming.forEach(message => messages.set(message.id, keepDeleted(message)));
  return [...messages.values()].sort((a, b) => a.id - b.id);
};

export const useGroupChat = create<State>((set, get) => {
  const fail = (error: unknown, version: number) => {
    if (!current(version)) return;
    const denied = error instanceof GroupRequestError && [401, 403, 404].includes(error.status);
    if (denied) abortUploads();
    set({ error: error instanceof Error ? error.message : '群消息操作失败，请重试',
      ...(denied ? { ready: false, messages: [], members: [], grants: [], failedDraft: null, uploads: [] } : {}) });
  };
  const applyUnread = (unread: GroupUnread) => {
    const groupId = get().groupId;
    if (groupId) useChat.getState().setGroupUnread(groupId, unread);
    set(state => ({ unread: unread.event_watermark >= state.unread.event_watermark
      && unread.last_read_message_id >= state.unread.last_read_message_id ? unread : state.unread,
    }));
  };
  return {
    ...empty,
    close: () => { ++generation; abortUploads(); deletedAttachments.clear(); attachmentWatermark = 0; attachmentHistoryVersion = 0;
      syncing = false; reading = false; scopeDraftKey = null; set(empty); },
    open: async (group) => {
      const version = ++generation;
      abortUploads();
      deletedAttachments.clear(); attachmentWatermark = 0; attachmentHistoryVersion = 0;
      scopeUser = useAuth.getState().currentUser?.id; scopeWorkspace = getActiveWorkspaceId();
      scopeDraftKey = scopeUser ? draftKey(scopeUser, group.workspace_id, group.id) : null;
      syncing = false; reading = false;
      set({ ...empty, groupId: group.id, loading: true });
      const base = `/api/chat/groups/${group.id}`;
      try {
        const directory = groupRequest<{ members: GroupUserOption[] }>(`/api/workspaces/${group.workspace_id}/members`)
          .then(result => ({ people: result.members || [], directoryError: null }))
          .catch(() => ({ people: [], directoryError: '成员姓名目录暂不可用，当前显示身份 ID' }));
        const [page, members, grants, unread, names] = await Promise.all([
          groupRequest<GroupMessagePage>(`${base}/messages?limit=50`),
          groupRequest<GroupMember[]>(`${base}/members`), groupRequest<GroupAgentGrant[]>(`${base}/agent-grants`),
          groupRequest<GroupUnread>(`${base}/unread`), directory,
        ]);
        if (!current(version)) return;
        attachmentWatermark = page.event_watermark;
        // 先经服务端当前群鉴权，再恢复本账号/工作区/群的待确认发送。
        let pending: Outgoing | null = null;
        let storageError: string | null = null;
        try { pending = scopeDraftKey ? savedDraft(scopeDraftKey) : null; }
        catch { storageError = '无法读取待确认草稿。放弃后重新发送，可能与先前已送达的消息重复。'; }
        const confirmed = pending && page.messages.some(message => message.client_message_id === pending?.client_message_id
          && message.sender_user_id === scopeUser);
        if (confirmed && pending && scopeDraftKey) removeSavedDraft(scopeDraftKey, pending.client_message_id);
        let pendingAttachments: GroupAttachment[] = [];
        if (pending?.attachment_ids?.length && !confirmed) {
          try { pendingAttachments = (await groupRequest<{ attachments: GroupAttachment[] }>(`${base}/attachments`)).attachments || []; }
          catch { /* 原UUID仍随待确认草稿恢复；附件权限由重试接口再次验证。 */ }
          if (!current(version)) return;
        }
        set({ messages: page.messages, members, grants, unread, ...names,
          hasOlder: page.has_more, watermark: page.event_watermark, syncCursor: page.next_after_id || 0,
          historyCursor: page.next_before_id || 0, ready: true,
          failedDraft: confirmed ? null : pending, sendUncertain: !!pending && !confirmed,
          storageBlocked: !!storageError, error: storageError,
          uploads: !confirmed ? (pending?.attachment_ids || []).map(id => ({ localId: id, status: 'uploaded' as const,
            filename: pendingAttachments.find(item => item.id === id)?.filename || `待确认附件 ${id.slice(0, 8)}`,
            attachment: pendingAttachments.find(item => item.id === id) })) : [],
          composerKey: pending ? `${confirmed ? 'confirmed:' : ''}${pending.client_message_id}` : 'new' });
        applyUnread(unread);
      } catch (error) { fail(error, version); }
      finally { if (current(version)) set({ loading: false }); }
    },
    attachmentDeleted: (event) => {
      if (!current(generation) || event.conversation_id !== get().groupId
        || !Number.isSafeInteger(event.message_id) || (event.message_id || 0) < 1
        || !validAttachmentIds([event.attachment_id])) return;
      deletedAttachments.add(event.attachment_id!);
      set(state => ({ messages: state.messages.map(keepDeleted) }));
    },
    sync: async (refreshAttachments = false) => {
      if (!get().ready || syncing) return get().ready;
      const version = generation;
      const id = get().groupId;
      syncing = true;
      try {
        // 按消息游标补齐全部页，不能把事件水位当成消息 ID。
        let cursor = get().syncCursor;
        let more = true;
        let observedWatermark = attachmentWatermark;
        while (more && current(version)) {
          const page = await groupRequest<GroupMessagePage>(`/api/chat/groups/${id}/messages?limit=100${cursor ? `&after_id=${cursor}` : ''}`);
          if (!current(version)) return false;
          observedWatermark = Math.max(observedWatermark, page.event_watermark);
          const pending = get().failedDraft;
          const confirmed = pending && page.messages.some(message => message.client_message_id === pending.client_message_id
            && message.sender_user_id === scopeUser);
          if (confirmed && scopeDraftKey) removeSavedDraft(scopeDraftKey, pending.client_message_id);
          set(state => ({ messages: merge(state.messages, page.messages),
            syncCursor: page.next_after_id || cursor,
            ...(cursor === 0 ? { hasOlder: page.has_more, historyCursor: page.next_before_id || 0 } : {}),
            ...(confirmed ? { failedDraft: null, sendUncertain: false, error: null, uploads: [], composerKey: `confirmed:${pending.client_message_id}` } : {}),
          }));
          const next = page.next_after_id || cursor;
          more = cursor > 0 && page.has_more && next > cursor;
          cursor = next;
        }
        // 新消息游标不会覆盖旧消息的附件删除。事件水位变化或重连时，
        // 回读所有已加载的附件消息（包括历史页），每批最多四个请求。
        if (refreshAttachments || observedWatermark > attachmentWatermark) {
          const historyVersion = attachmentHistoryVersion;
          const ids = get().messages.filter(message => message.attachments?.some(file => file.status !== 'deleted')).map(message => message.id);
          for (let start = 0; start < ids.length; start += 4) {
            const snapshots = await Promise.all(ids.slice(start, start + 4).map(async messageId => {
              const page = await groupRequest<GroupMessagePage>(`/api/chat/groups/${id}/messages?before_id=${messageId + 1}&limit=1`);
              return { messageId, message: page.messages.find(message => message.id === messageId) };
            }));
            if (!current(version)) return false;
            for (const snapshot of snapshots) for (const file of snapshot.message?.attachments || []) {
              if (file.status === 'deleted') deletedAttachments.add(file.id);
            }
            set(state => ({ messages: state.messages.map(message => {
              const snapshot = snapshots.find(item => item.messageId === message.id);
              return snapshot ? keepDeleted({ ...message, attachments: snapshot.message?.attachments
                || message.attachments?.map(file => ({ ...file, status: 'unavailable' })) }) : keepDeleted(message);
            }) }));
          }
          // 历史页若在回读期间刚加入，尚未包含在本轮ID集合，下一轮继续核对。
          attachmentWatermark = historyVersion === attachmentHistoryVersion ? observedWatermark : 0;
        }
        const [unread, members, grants] = await Promise.all([
          groupRequest<GroupUnread>(`/api/chat/groups/${id}/unread`),
          groupRequest<GroupMember[]>(`/api/chat/groups/${id}/members`),
          groupRequest<GroupAgentGrant[]>(`/api/chat/groups/${id}/agent-grants`),
        ]);
        if (!current(version)) return false;
        set(state => ({ members, grants, ...(!state.failedDraft && !state.storageBlocked ? { error: null } : {}) }));
        applyUnread(unread);
        return true;
      } catch (error) { fail(error, version); return false; }
      finally { if (current(version)) syncing = false; }
    },
    loadOlder: async () => {
      const { historyCursor, groupId, loadingOlder, hasOlder, ready } = get();
      if (!ready || loadingOlder || !hasOlder || !historyCursor) return;
      const version = generation;
      set({ loadingOlder: true });
      try {
        const page = await groupRequest<GroupMessagePage>(`/api/chat/groups/${groupId}/messages?limit=50&before_id=${historyCursor}`);
        if (current(version)) {
          ++attachmentHistoryVersion;
          // 较早启动的历史页请求不能让刚完成的删除校验永久失效。
          attachmentWatermark = Math.min(attachmentWatermark, page.event_watermark);
          set(state => ({ messages: merge(page.messages.map(keepDeleted), state.messages), hasOlder: page.has_more,
            historyCursor: page.next_before_id || 0 }));
        }
      } catch (error) { fail(error, version); }
      finally { if (current(version)) set({ loadingOlder: false }); }
    },
    discardDraft: () => {
      if (get().sending) return;
      if (scopeDraftKey) removeSavedDraft(scopeDraftKey);
      // 未确认发送可能已绑定附件；显式放弃后不能把同一附件悄悄带入新消息。
      set({ failedDraft: null, sendUncertain: false, storageBlocked: false, error: null, uploads: [] });
    },
    addFiles: async (files) => {
      if (!get().ready || get().sending || get().failedDraft || get().storageBlocked) return;
      const room = 10 - get().uploads.length;
      const selected = files.slice(0, room).map(file => ({ localId: crypto.randomUUID(), filename: file.name,
        file, status: 'error' as const }));
      set(state => ({ uploads: [...state.uploads, ...selected], uploadNotice: files.length > room ? '每条消息最多选择 10 个附件。' : null }));
      await Promise.all(selected.map(item => get().retryUpload(item.localId)));
    },
    retryUpload: async (id) => {
      const item = get().uploads.find(upload => upload.localId === id);
      if (!item?.file || !get().ready || get().sending || get().failedDraft || uploadControllers.has(id)) return;
      const file = item.file;
      const limit = file.type.startsWith('image/') ? 20 * 1024 * 1024 : 100 * 1024 * 1024;
      const update = (patch: Partial<GroupUpload>) => set(state => ({ uploads: state.uploads.map(upload => upload.localId === id ? { ...upload, ...patch } : upload) }));
      if (!file.size || file.size > limit) {
        update({ status: 'error', error: !file.size ? '不能上传空文件' : `文件超过 ${limit / 1024 / 1024} MiB 限制` }); return;
      }
      const version = generation;
      const controller = new AbortController(); uploadControllers.set(id, controller);
      update({ status: 'uploading', error: undefined });
      const body = new FormData(); body.append('file', file);
      try {
        const attachment = await groupRequest<GroupAttachment>(`/api/chat/groups/${get().groupId}/attachments`, {
          method: 'POST', body, signal: controller.signal,
        });
        if (!current(version) || controller.signal.aborted) return;
        if (attachment.conversation_id !== get().groupId || !validAttachmentIds([attachment.id])) throw new Error('附件上传响应无效');
        update({ status: 'uploaded', attachment });
      } catch (error) {
        if (!current(version) || controller.signal.aborted) return;
        update({ status: 'error', error: error instanceof Error ? error.message : '上传失败，请重试' });
        if (error instanceof GroupRequestError && [401, 403, 404].includes(error.status)) fail(error, version);
      } finally { if (uploadControllers.get(id) === controller) uploadControllers.delete(id); }
    },
    removeUpload: (id) => {
      if (get().sending || get().failedDraft) return;
      const item = get().uploads.find(upload => upload.localId === id);
      uploadControllers.get(id)?.abort(); uploadControllers.delete(id);
      set(state => ({ uploads: state.uploads.filter(upload => upload.localId !== id) }));
      if (item?.attachment) {
        const version = generation;
        void groupRequest(`/api/chat/groups/${get().groupId}/attachments/${item.attachment.id}`, { method: 'DELETE' })
          .catch(() => { if (current(version)) set({ uploadNotice: '附件已移出草稿，服务器清理暂未确认；未发送文件将自动过期。' }); });
      }
    },
    send: async (draft) => {
      const { sending, ready, failedDraft, groupId } = get();
      if (sending || !ready || get().storageBlocked || (!failedDraft && get().uploads.some(item => item.status !== 'uploaded'))) return false;
      const outgoing = failedDraft || (draft ? { ...draft, mentions: [...draft.mentions],
        ...(draft.attachment_ids ? { attachment_ids: [...draft.attachment_ids].sort() } : {}),
        client_message_id: createClientMessageId() } : null);
      if (!outgoing || (!outgoing.content.trim() && !outgoing.attachment_ids?.length) || outgoing.content.length > 4000
        || !validAttachmentIds(outgoing.attachment_ids ?? [])) return false;
      const version = generation;
      const storageKey = scopeDraftKey;
      try {
        if (!storageKey) throw new Error('未选择群');
        sessionStorage.setItem(storageKey, JSON.stringify(outgoing));
      } catch {
        set({ error: '浏览器无法保存待确认草稿，本次请求尚未发送。请恢复会话存储后重试。' }); return false;
      }
      set({ sending: true, failedDraft: outgoing, sendUncertain: false, composerKey: outgoing.client_message_id, error: null });
      try {
        const result = await groupRequest<{ message: GroupMessage; event_watermark: number; dispatch_notice?: string }>(`/api/chat/groups/${groupId}/messages`, {
          method: 'POST', body: JSON.stringify(outgoing),
        });
        removeSavedDraft(storageKey, outgoing.client_message_id);
        if (!current(version)) return false;
        set(state => ({ messages: merge(state.messages, [result.message]), failedDraft: null, uploads: [], uploadNotice: result.dispatch_notice || null,
          composerKey: `confirmed:${outgoing.client_message_id}` }));
        return true;
      } catch (error) {
        if (current(version)) set({ sendUncertain: !(error instanceof GroupRequestError) || error.status === 0 || error.status >= 500 });
        fail(error, version); return false;
      }
      finally { if (current(version)) set({ sending: false }); }
    },
    markRead: async (id) => {
      // POST 回执可能越过同时到达的他人消息；只确认已连续补齐的可见范围。
      id = Math.min(id, get().syncCursor);
      if (!get().ready || reading || id <= get().unread.last_read_message_id) return;
      const version = generation;
      reading = true;
      try {
        const unread = await groupRequest<GroupUnread>(`/api/chat/groups/${get().groupId}/read`, {
          method: 'PUT', body: JSON.stringify({ last_read_message_id: id }),
        });
        if (current(version)) applyUnread(unread);
      } catch (error) { fail(error, version); }
      finally { if (current(version)) reading = false; }
    },
  };
});
useAuth.subscribe((state, previous) => {
  if (state.currentUser?.id !== previous.currentUser?.id) {
    clearOtherDrafts(previous.currentUser?.id ? undefined : state.currentUser?.id);
    useGroupChat.getState().close();
  }
});
