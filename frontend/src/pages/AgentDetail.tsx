import { useTranslation } from '../language';
/**
 * Agent 详情/创建 · 壳（change: v26-agent-ui · 原型 agent-detail.html 两级 tab 的落点）
 *
 * 形态（用户三裁 2026-10-26）：
 * - 详情六栏：概览 / 工作 / 能力(5 子栏) / 设置(7 子栏) / 记忆 / 对话——监控并入概览；
 *   原型是四栏，记忆/对话是本仓既有真功能（CRUD/ChatWindow），保留为顶层栏并登记差异（RULINGS §五点六 R26-2）。
 * - 创建两栏：能力 / 设置（同骨架 tab 化，「两种入口一份配置」R5-1）；探活/危险区不进创建页（§6.4）。
 * - 侧栏「Agent 详情」二级入口已移除：列表点卡片即进本壳（AgentDetailPage.tsx 连同删除）。
 *
 * 状态纪律（CFG-06 的命门）：草稿容器 useAgentDraft 住在**本壳层**——切栏/切组都不卸载它，
 * 保存必须一次提交；分区组件零改动、pane 组件不许再持有可写草稿态。
 * 页面名归壳层 .crumb，页内不写 h1/h2。
 */
import { useState, useEffect, useRef } from 'react';
import { ArrowLeft } from 'lucide-react';
import AgentConfigEditor from '../components/agent-config/AgentConfigEditor';
import { useAgentDraft } from '../components/agent-config/useAgentDraft';
import OverviewPane from '../components/agent-detail/OverviewPane';
import WorkPane from '../components/agent-detail/WorkPane';
import MemoryPane from '../components/agent-detail/MemoryPane';
import ChatPane from '../components/agent-detail/ChatPane';
import { subscribeToChatEvents } from '../utils/chatEvents';
import {
  TOP_TABS_DETAIL, TOP_TABS_CREATE,
  DEFAULT_TOP_DETAIL, DEFAULT_TOP_CREATE,
  DEFAULT_CAP_PANE, DEFAULT_SET_PANE,
  type CapPaneId, type SetPaneId, type TopTabId,
} from '../components/agent-detail/panes';

export default function AgentDetail({ agent, onBack, onSave, onDelete, saveError, onOpenBoard }: {
  agent: any; onBack: () => void; onSave: (data: any) => void; onDelete?: () => void | Promise<void>;
  saveError?: string | null; onOpenBoard?: () => void;
}) {
  const uiText = useTranslation();
  var isNew = !agent || !agent.id;
  // 常规字段的期望态（壳层持有）：能力/设置两栏的分区通过 patch 改它，保存时由草稿容器组装
  var [data, setData] = useState<any>(Object.assign({
    name: '', description: '', runtime: '', model_name: '',
    token_soft_limit: 800000, token_hard_limit: 1000000,
    io_filter: 'none', system_prompt: '', role_def: '', sop: '',
  }, agent || {}));
  var draft = useAgentDraft(agent);
  // 顶层栏 + 两栏各自的子栏选中态（切栏不丢草稿：状态在本壳层，draft 也在）
  var [tab, setTab] = useState<TopTabId>(isNew ? DEFAULT_TOP_CREATE : DEFAULT_TOP_DETAIL);
  var [capPane, setCapPane] = useState<CapPaneId>(DEFAULT_CAP_PANE);
  var [setPane, setSetPane] = useState<SetPaneId>(DEFAULT_SET_PANE);
  // 对话（一条消息 = 一个 run，回复写回同一会话；messages 留壳层——切栏不丢会话显示）
  var [chatMessages, setChatMessages] = useState<any[]>([]);
  var [chatLoading, setChatLoading] = useState(false);
  var [chatError, setChatError] = useState<string | null>(null);
  var [chatConversationId, setChatConversationId] = useState<number | null>(null);
  var [chatArchived, setChatArchived] = useState(false);
  const chatAgentId = agent?.id;
  const activeChatAgentId = useRef(chatAgentId);
  activeChatAgentId.current = chatAgentId;

  useEffect(() => {
    if (!chatAgentId) return;
    let cancelled = false;
    setChatMessages([]); setChatConversationId(null); setChatArchived(false); setChatError(null); setChatLoading(false);
    fetch(`/api/chat/conversations?agent_id=${chatAgentId}`)
      .then(async response => {
        if (!response.ok) throw new Error('会话读取失败');
        const sessions = await response.json();
        const latest = (Array.isArray(sessions) ? sessions : []).find((session: any) =>
          session.channel_type === 'web' && session.project_id == null);
        if (!latest || cancelled) return;
        const history = await fetch(`/api/chat/${latest.id}/messages`);
        if (!history.ok) throw new Error('历史消息读取失败');
        const rows = await history.json();
        if (!cancelled) { setChatConversationId(latest.id); setChatArchived(Boolean(latest.archived_at));
          setChatMessages(Array.isArray(rows) ? rows.filter((message: any) => message.status !== 'cancelled') : []); }
      }).catch(error => { if (!cancelled) setChatError(error.message || '会话读取失败'); });
    return () => { cancelled = true; };
  }, [chatAgentId]);

  useEffect(() => {
    if (tab !== 'chat' || !chatConversationId || chatLoading) return;
    const currentAgentId = chatAgentId;
    const refreshMessages = async () => {
      try {
        const response = await fetch(`/api/chat/${chatConversationId}/messages?limit=100`);
        if (!response.ok) return;
        const rows = await response.json();
        if (activeChatAgentId.current === currentAgentId && Array.isArray(rows)) {
          setChatMessages(rows.filter((message: any) => message.status !== 'cancelled'));
        }
      } catch { /* 下一轮继续读取 */ }
    };
    const interval = setInterval(() => { void refreshMessages(); }, 2000);
    const unsubscribe = subscribeToChatEvents(chatConversationId, () => { void refreshMessages(); });
    return () => { clearInterval(interval); unsubscribe(); };
  }, [tab, chatConversationId, chatLoading, chatAgentId]);

  /** 分区 → 期望态：函数式更新，避免多个分区在同一 tick 内互相覆盖；顺手标脏 */
  var patch = function (p: any) {
    setData(function (prev: any) { return Object.assign({}, prev, p); });
    draft.touch();
  };

  /** 概览/对话卡的「去编辑 ▸」：跳到目标栏+目标子栏 */
  var goto = function (top: 'cap' | 'set' | 'memory', pane?: string) {
    if (top === 'memory') {
      setTab('memory');
      return;
    }
    setTab(top);
    if (top === 'cap') setCapPane(pane as CapPaneId);
    else setSetPane(pane as SetPaneId);
  };


  var sendChatMessage = function (content: string) {
    const currentAgentId = chatAgentId;
    setChatLoading(true); setChatError(null);
    var tempMsg = { id: -Date.now(), role: 'user', content: content, status: 'done', created_at: new Date().toISOString() };
    setChatMessages(function (prev: any[]) { return prev.concat([tempMsg]); });
    fetch('/api/agents/' + agent.id + '/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: content, conversation_id: chatConversationId, async: true }),
    }).then(async function (r) { return { ok: r.ok, data: await r.json() }; }).then(function ({ ok, data: d }) {
      if (activeChatAgentId.current !== currentAgentId) return;
      if (ok && d.ok) {
        setChatMessages(function (prev: any[]) { return prev.filter(function (m) { return m.id !== tempMsg.id; }).concat([d.user_message, d.agent_message]); });
        setChatConversationId(d.conversation_id);
        if (d.agent_message && d.agent_message.status === 'error') setChatError(d.agent_message.content);
      } else {
        setChatMessages(function (prev: any[]) { return prev.filter(function (m) { return m.id !== tempMsg.id; }); });
        setChatError(d.detail || '发送失败');
      }
      setChatLoading(false);
    }).catch(function () { if (activeChatAgentId.current === currentAgentId) {
      setChatMessages(function (prev: any[]) { return prev.filter(function (m) { return m.id !== tempMsg.id; }); });
      setChatLoading(false); setChatError('网络错误'); } });
  };

  const stopAgentChatRun = async (agentMessageId: number) => {
    const currentAgentId = chatAgentId;
    try {
      const response = await fetch(`/api/chat/runs/${agentMessageId}/stop`, { method: 'POST' });
      const data = await response.json();
      if (activeChatAgentId.current !== currentAgentId) return null;
      if (!response.ok) { setChatError(data.detail || '停止运行失败'); return null; }
      if (data.restore_to_input) {
        const removed = new Set<number>(data.removed_message_ids || []);
        setChatMessages(prev => prev.filter(message => !removed.has(message.id)));
      }
      return { restore_to_input: data.restore_to_input === true, content: String(data.content || '') };
    } catch (error: any) {
      if (activeChatAgentId.current === currentAgentId) setChatError(error.message || '停止运行失败');
      return null;
    }
  };

  var topTabs = isNew ? TOP_TABS_CREATE : TOP_TABS_DETAIL;

  return (
    <div className="page" style={{ gap: 12, height: '100%', overflow: 'auto', scrollbarGutter: 'stable' }}>
      <div className="subpage-bar" style={{ marginBottom: 0, flexShrink: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, flexWrap: 'wrap' }}>
          <button onClick={onBack} aria-label={uiText('返回', 'Back')} className="btn btn-sm" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <ArrowLeft size={14} /> Agent
          </button>
          <span className="muted">›</span>
          <strong style={{ fontSize: 14, color: 'var(--text)' }}>
            {isNew ? uiText('创建 Agent', 'Create agent') : (data.name || agent?.name || 'Agent')}
          </strong>
          {!isNew && <span className="pill pill-neutral mono">{'ID ' + agent.id}</span>}
          {!isNew && agent?.model_name && <span className="pill pill-ai mono">{agent.model_name}</span>}
        </div>
        {!isNew && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button type="button" className="pill pill-success" onClick={function () { goto('set', 'probe'); }}>
              ● 探活状态 ▸
            </button>
            <button type="button" className="btn btn-sm btn-soft" onClick={function () { setTab('chat'); }}>
              直接对话
            </button>
          </div>
        )}
      </div>

      <div className="underline-tabs" aria-label="Agent 详情标签" style={{ overflowX: 'auto', whiteSpace: 'nowrap', marginBottom: 0, flexShrink: 0 }}>
        {topTabs.map(function (t) {
          return (
            <button key={t.id} aria-current={tab === t.id ? 'page' : undefined} className={'utab' + (tab === t.id ? ' active' : '')}
              onClick={function () { setTab(t.id); }}>
              {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'overview' && !isNew && (
        <OverviewPane agent={agent} goto={goto} />
      )}

      {tab === 'work' && !isNew && (
        <WorkPane agent={agent} onOpenBoard={onOpenBoard} />
      )}

      {(tab === 'cap' || tab === 'set') && (
        <AgentConfigEditor
          agent={agent}
          data={data}
          patch={patch}
          onSave={onSave}
          onDelete={onDelete}
          saveError={saveError}
          draft={draft}
          group={tab}
          paneId={tab === 'cap' ? capPane : setPane}
          onSelectPane={function (id) { if (tab === 'cap') setCapPane(id as CapPaneId); else setSetPane(id as SetPaneId); }}
        />
      )}

      {tab === 'memory' && !isNew && <MemoryPane agentId={agent.id} />}

      {!isNew && agent && agent.id && <div key={agent.id} hidden={tab !== 'chat'}>
        <ChatPane
          agentId={agent.id}
          agentName={agent.name}
          messages={chatMessages}
          loading={chatLoading}
          error={chatError}
          onSend={sendChatMessage}
          onStop={stopAgentChatRun}
          readOnly={chatArchived}
          agent={agent}
          onRetry={function () { setChatError(null); }}
          onGoChannel={function () { goto('cap', 'int'); }}
        />
      </div>}
    </div>
  );
}
