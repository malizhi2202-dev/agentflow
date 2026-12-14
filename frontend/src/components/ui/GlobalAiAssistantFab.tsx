import { useTranslation } from '../../language';
import { useState } from 'react';
import { useAgents } from '../../stores/agents';

interface Msg {
  role: 'user' | 'ai';
  text: string;
}

const QUICK_PROMPTS = ['总结当前页面状态', '检查权限边界与挂载', '建议下一步操作'];

export default function GlobalAiAssistantFab({ pageLabel }: { pageLabel: string }) {
  const uiText = useTranslation();
  const { agents } = useAgents();
  const [open, setOpen] = useState(false);
  const [selectedAgent, setSelectedAgent] = useState('架构师 Agent');
  const [input, setInput] = useState('');
  const [messages, setMessages] = useState<Msg[]>([
    { role: 'ai', text: `已接入当前页面上下文（${pageLabel}）。你可以直接提问，或点击下方快捷指令。` },
  ]);

  const sendMessage = (overrideText?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text) return;
    setMessages((prev) => [
      ...prev,
      { role: 'user', text },
      {
        role: 'ai',
        text: `[${selectedAgent}] 已收到关于「${pageLabel}」的请求：“${text}”。当前上下文与权限视角已同步，如需执行长任务建议转至对话中心继续协作。`,
      },
    ]);
    if (!overrideText) setInput('');
  };

  const resetChat = () => {
    setMessages([{ role: 'ai', text: `已开启新会话，当前上下文：${pageLabel}。` }]);
  };

  const agentOptions = agents.length > 0
    ? agents.map((a) => a.name)
    : ['架构师 Agent', '测试验收 Agent', '发布助手 Agent'];

  const bottomOffset = pageLabel === '对话中心' ? 76 : 18;

  return (
    <div style={{ position: 'fixed', right: 20, bottom: bottomOffset, zIndex: 90, display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 10 }}>
      {open && (
        <div
          className="fab-ai-panel"
          role="dialog"
          aria-label="问 AgentFlow 上下文助手"
          style={{
            width: 360,
            maxWidth: 'calc(100vw - 32px)',
            height: 440,
            maxHeight: 'calc(100vh - 110px)',
            background: '#FFFFFF',
            border: '1px solid var(--border-default, #e2e0d8)',
            borderRadius: 14,
            boxShadow: '0 20px 50px rgba(15, 23, 42, 0.18)',
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
          }}
        >
          <div style={{ padding: '11px 14px', borderBottom: '1px solid var(--border-subtle, #eceae4)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'var(--bg-subtle)' }}>
            <div>
              <strong style={{ fontSize: 13 }}>✨ 问 AgentFlow</strong>
              <div className="muted mono" style={{ fontSize: 11 }}>当前页面：{pageLabel}</div>
            </div>
            <div style={{ display: 'flex', gap: 4 }}>
              <button type="button" className="btn btn-sm btn-ghost" onClick={resetChat} title={uiText('新对话', 'New chat')}>+</button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(false)} title="最小化">−</button>
            </div>
          </div>

          <div style={{ flex: 1, overflowY: 'auto', padding: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
            {messages.map((m, idx) => (
              <div
                key={idx}
                style={{
                  alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                  maxWidth: '88%',
                  padding: '8px 10px',
                  borderRadius: 10,
                  fontSize: 12.5,
                  lineHeight: 1.5,
                  background: m.role === 'user' ? 'var(--accent, #245bdb)' : 'var(--bg-canvas, #f7f6f2)',
                  color: m.role === 'user' ? '#FFFFFF' : 'var(--text-primary, #141311)',
                }}
              >
                {m.text}
              </div>
            ))}
            <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', marginTop: 4 }}>
              {QUICK_PROMPTS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  className="btn btn-sm"
                  style={{ fontSize: 11, height: 24 }}
                  onClick={() => sendMessage(chip)}
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>

          <div style={{ padding: '9px 11px', borderTop: '1px solid var(--border-subtle, #eceae4)', display: 'flex', gap: 6, alignItems: 'center', background: '#FFFFFF' }}>
            <select
              aria-label="选择问答 Agent"
              className="input"
              style={{ height: 28, fontSize: 11.5, maxWidth: 118 }}
              value={selectedAgent}
              onChange={(e) => setSelectedAgent(e.target.value)}
            >
              {agentOptions.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </select>
            <input
              className="input"
              style={{ flex: 1, height: 28, fontSize: 12 }}
              placeholder="基于当前页面提问…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  sendMessage();
                }
              }}
            />
            <button type="button" className="btn btn-sm btn-primary" onClick={() => sendMessage()}>
              {uiText('发送', 'Send')}
            </button>
          </div>
        </div>
      )}

      <button
        type="button"
        className="fab-ai-btn"
        title="打开悬浮上下文助手"
        onClick={() => setOpen((v) => !v)}
        style={{
          height: 40,
          padding: '0 16px',
          borderRadius: 999,
          border: 'none',
          background: '#171717',
          color: '#FFFFFF',
          fontSize: 13,
          fontWeight: 600,
          cursor: 'pointer',
          boxShadow: '0 8px 24px rgba(15, 23, 42, 0.24)',
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
        }}
      >
        ✨ 问 AgentFlow
      </button>
    </div>
  );
}
