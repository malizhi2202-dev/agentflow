import { useTranslation } from '../../language';
/**
 * 会话列表（左栏）：分组 + 私密性说明 + 归档/排队态。
 *
 * 按当前/默认 Agent 分组，未分配 Agent 的历史会话归入「未分组」；运行态由行内状态 chip 表示。
 *
 * 私密性说明放在列表底部常驻：这是「1:1 完全私密」最容易被后人删掉的一块，
 * 用例断言也打在这里（PRIVACY_NOTE 里含「管理员也看不到」）。
 */
import { useState } from 'react';
import { ChevronDown, ChevronRight, Pin } from 'lucide-react';
import type { AgentLite, Conversation } from './types';
import { PRIVACY_NOTE, groupConversationsByAgent, runStateOf } from './chatSemantics';
import RunStatusChip from './RunStatusChip';
import { useChat } from '../../stores/chat';
import { getActiveWorkspaceId } from '../../lib/workspaceContext';

export default function ConversationList({
  conversations,
  agents,
  currentConversationId,
  onSelect,
  preferenceScope,
}: {
  conversations: Conversation[];
  agents: AgentLite[];
  currentConversationId: number | null;
  onSelect: (conv: Conversation) => void;
  preferenceScope?: string;
}) {
  const uiText = useTranslation();
  const userId = useChat((state) => state.userId);
  const storageKey = `agentflow:chat:collapsed-agent-groups:${preferenceScope ||
    `${userId || 'anonymous'}:${getActiveWorkspaceId() ?? 'default'}`}`;
  const storeConversations = useChat((state) => state.conversations);
  const renameConversation = useChat((state) => state.renameConversation);
  const setConversationPinned = useChat((state) => state.setConversationPinned);
  const storedById = new Map(storeConversations.map((conv) => [conv.id, conv]));
  const visibleConversations = conversations.map((conv) => storedById.get(conv.id) || conv);
  const groups = groupConversationsByAgent(visibleConversations, agents);
  const [collapsedGroups, setCollapsedGroups] = useState<string[]>(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      const parsed: unknown = saved ? JSON.parse(saved) : [];
      return Array.isArray(parsed) ? parsed.filter((key): key is string => typeof key === 'string') : [];
    } catch {
      return [];
    }
  });
  const [renamingId, setRenamingId] = useState<number | null>(null);
  const [draft, setDraft] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const agentName = (id: number | null) => id == null ? '未分组' : agents.find((a) => a.id === id)?.name || `Agent #${id}`;
  const toggleGroup = (key: string) => {
    setCollapsedGroups((current) => {
      const next = current.includes(key) ? current.filter((item) => item !== key) : [...current, key];
      try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* Storage may be disabled. */ }
      return next;
    });
  };

  const beginRename = (event: React.MouseEvent, conv: Conversation) => {
    event.stopPropagation();
    setRenamingId(conv.id);
    setDraft(conv.title || '');
    setRenameError(null);
  };

  const saveRename = async (conv: Conversation) => {
    if (saving) return;
    const title = draft.trim();
    if (!title) {
      setRenameError('标题不能为空');
      return;
    }
    if (title === conv.title) {
      setRenamingId(null);
      setRenameError(null);
      return;
    }
    setSaving(true);
    const error = await renameConversation(conv.id, title);
    setSaving(false);
    if (error) {
      setRenameError(error);
      return;
    }
    setRenamingId(null);
    setRenameError(null);
  };

  return (
    <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
      {groups.map((group) => {
        const collapsed = collapsedGroups.includes(group.key);
        const groupId = `conversation-group-${group.key.replace(/[^a-zA-Z0-9_-]/g, '-')}`;
        return (
        <section key={group.key}>
          <button
            type="button"
            aria-expanded={!collapsed}
            aria-controls={groupId}
            aria-label={`${collapsed ? '展开' : '折叠'} Agent ${group.title}`}
            onClick={() => toggleGroup(group.key)}
            style={{
              display: 'flex', alignItems: 'center', gap: 7, width: '100%', textAlign: 'left',
              fontSize: 11, color: 'var(--text-secondary)', padding: '9px 12px',
              letterSpacing: 0.2, border: 0, borderBottom: '1px solid var(--border)',
              background: 'var(--bg-card)', cursor: 'pointer', fontWeight: 650,
            }}
          >
            {collapsed ? <ChevronRight size={13} /> : <ChevronDown size={13} />}
            <span style={{ flex: 1 }}>{group.title}</span>
            <span style={{ fontSize: 10, color: 'var(--text-muted)', fontWeight: 500 }}>{group.items.length}</span>
          </button>
          <div id={groupId} role="group" aria-label={`会话分组：${group.title}`} hidden={collapsed}>
          {group.items.map((conv) => {
            const isActive = conv.id === currentConversationId;
            const archived = Boolean(conv.archived_at);
            const state = runStateOf(conv.last_message?.status);
            const preview = conv.last_message?.content?.slice(0, 60) || '';
            const isRenaming = renamingId === conv.id;
            return (
              <div key={conv.id} className="af-conversation-row">
              <button
                type="button"
                onClick={() => onSelect(conv)}
                aria-current={isActive ? 'true' : undefined}
                aria-label={`打开会话 ${conv.title}`}
                style={{
                  display: 'block', width: '100%', textAlign: 'left', minWidth: 0, overflowWrap: 'anywhere',
                  padding: '9px 12px', cursor: 'pointer',
                  background: isActive ? 'var(--bg-selected)' : 'transparent',
                  border: 'none',
                  borderLeft: isActive ? '3px solid var(--color-primary)' : '3px solid transparent',
                  color: 'var(--color-text)', opacity: archived ? 0.75 : 1,
                }}
              >
                {!isRenaming && <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                  <div style={{ flex: 1, minWidth: 0, fontSize: 12, fontWeight: 600,
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {conv.title || '新对话'}
                  </div>
                  {(conv.unread_count || 0) > 0 && <span
                    aria-label={(conv.unread_count || 0) + ' 条未读回复'}
                    title={(conv.unread_count || 0) + ' 条未读回复'}
                    style={{ flex: 'none', minWidth: 17, height: 17, display: 'grid',
                      placeItems: 'center', borderRadius: 10, padding: '0 4px',
                      background: 'var(--color-primary)', color: '#fff', fontSize: 9,
                      fontWeight: 700, boxSizing: 'border-box' }}>
                    {(conv.unread_count || 0) > 99 ? '99+' : conv.unread_count}
                  </span>}
                </div>}
                <div style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 3 }}>
                  {agentName(conv.agent_id)} · {(conv.updated_at || conv.created_at || '').slice(0, 16).replace('T', ' ')}
                </div>
                {preview && (
                  <div style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {preview}
                  </div>
                )}
                <div style={{ display: 'flex', gap: 4, marginTop: 4, flexWrap: 'wrap' }}>
                  {archived && <span className="chip warn">{uiText('已归档 · 只读', 'Archived · Read-only')}</span>}
                  {conv.last_message && <RunStatusChip state={state} />}
                </div>
              </button>
              <div className="af-conversation-actions">
              {!archived && <button
                type="button"
                aria-label={`${conv.pinned || conv.pinned_at ? '取消置顶' : '置顶'}会话 ${conv.title || '新对话'}`}
                title={conv.pinned || conv.pinned_at ? '取消置顶' : '置顶会话'}
                onClick={(event) => {
                  event.stopPropagation();
                  void setConversationPinned(conv.id, !(conv.pinned || conv.pinned_at));
                }}
                style={{ width: 36, height: 28,
                  display: 'grid', placeItems: 'center', border: '1px solid var(--border)',
                  borderRadius: 4, background: 'var(--bg-card)',
                  color: conv.pinned || conv.pinned_at ? 'var(--color-primary)' : 'var(--text-muted)',
                  cursor: 'pointer' }}
              ><Pin size={13} fill={conv.pinned || conv.pinned_at ? 'currentColor' : 'none'} /></button>}
              {!isRenaming && <button
                type="button"
                aria-label={`重命名会话 ${conv.title || '新对话'}`}
                title="重命名会话"
                onClick={(event) => beginRename(event, conv)}
                style={{ width: 36, minHeight: 28, padding: '3px 4px', border: '1px solid var(--border)', borderRadius: 4, background: 'var(--bg-card)', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 10 }}
              >改名</button>}
              </div>
              {isRenaming && <div style={{ gridColumn: '1 / -1', padding: '8px 12px', borderLeft: '3px solid var(--color-primary)', background: 'var(--bg-selected)' }}>
                <input
                  autoFocus
                  aria-label="会话标题"
                  value={draft}
                  maxLength={120}
                  disabled={saving}
                  onChange={(event) => { setDraft(event.target.value); setRenameError(null); }}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') { event.preventDefault(); void saveRename(conv); }
                    if (event.key === 'Escape' && !saving) { setRenamingId(null); setRenameError(null); }
                  }}
                  style={{ width: '100%', boxSizing: 'border-box', padding: '6px 8px', color: 'var(--color-text)', background: 'var(--bg-input)', border: '1px solid var(--border)', borderRadius: 4 }}
                />
                {renameError && <div role="alert" style={{ color: 'var(--color-danger)', fontSize: 11, marginTop: 5 }}>{renameError}</div>}
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, marginTop: 6 }}>
                  <button type="button" className="btn btn-ghost btn-sm" disabled={saving}
                    onClick={() => { setRenamingId(null); setRenameError(null); }}>{uiText('取消', 'Cancel')}</button>
                  <button type="button" className="btn btn-primary btn-sm" disabled={saving}
                    onClick={() => void saveRename(conv)}>{saving ? uiText('保存中…', 'Saving…') : uiText('保存', 'Save')}</button>
                </div>
              </div>}
              </div>
            );
          })}
          </div>
        </section>
      );})}

      <p
        className="page-note"
        style={{ padding: '10px 12px', borderTop: '1px solid var(--border)', marginTop: 'auto' }}
      >
        🔒 {PRIVACY_NOTE}
      </p>
    </div>
  );
}
