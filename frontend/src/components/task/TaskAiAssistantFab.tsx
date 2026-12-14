import { useTranslation } from '../../language';
import { useState } from 'react';
import { Bot, ExternalLink, Sparkles, X } from 'lucide-react';

interface Props {
  taskIdentifier: string;
  taskTitle: string;
  taskStatus: string;
  runsCount: number;
  unresolvedCommentsCount: number;
  chatAgentId?: number | null;
  onInsertCommentDraft: (text: string) => void;
  onContinueChat?: (agentId: number) => void;
}

export default function TaskAiAssistantFab({
  taskIdentifier,
  taskTitle,
  taskStatus,
  runsCount,
  unresolvedCommentsCount,
  chatAgentId,
  onInsertCommentDraft,
  onContinueChat,
}: Props) {
  const uiText = useTranslation();
  const [open, setOpen] = useState(false);

  const generateChecklistDraft = () => {
    onInsertCommentDraft(
      `【阶段跟进 · ${taskIdentifier}】\n- 当前状态：${taskStatus}\n- 待核对项：请确认阻塞点与验收产物（当前共有 ${runsCount} 次运行、${unresolvedCommentsCount} 条未解决讨论）。`,
    );
    setOpen(false);
  };

  return (
    <>
      <button
        type="button"
        aria-label="问 AgentFlow 任务助手"
        onClick={() => setOpen((v) => !v)}
        style={{
          position: 'fixed',
          right: 20,
          bottom: 76,
          zIndex: 45,
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
          padding: '8px 14px',
          borderRadius: 999,
          border: '1px solid var(--ai-soft-border, var(--border-strong, #c8c4bc))',
          background: 'var(--bg-surface, #ffffff)',
          color: 'var(--ai-accent, #5b21b6)',
          boxShadow: 'var(--shadow-md)',
          fontSize: 12.5,
          fontWeight: 600,
          cursor: 'pointer',
        }}
      >
        <Sparkles size={14} /> 问 AgentFlow
      </button>

      {open && (
        <aside
          role="dialog"
          aria-label="AgentFlow 任务上下文助手"
          style={{
            position: 'fixed',
            right: 20,
            bottom: 122,
            width: 'min(340px, calc(100vw - 32px))',
            zIndex: 46,
            borderRadius: 12,
            border: '1px solid var(--border-strong, #c8c4bc)',
            background: 'var(--bg-surface, #ffffff)',
            boxShadow: 'var(--shadow-lg)',
            padding: 14,
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <strong style={{ fontSize: 13, display: 'inline-flex', alignItems: 'center', gap: 6, color: 'var(--ai-accent, #5b21b6)' }}>
              <Bot size={15} /> AgentFlow 上下文助手
            </strong>
            <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭任务助手" onClick={() => setOpen(false)}>
              <X size={14} />
            </button>
          </div>
          <div style={{ fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.5 }}>
            <div className="line-clamp-1" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
              {taskIdentifier} · {taskTitle}
            </div>
            <div>{uiText('运行记录', 'Run history')} {runsCount} 条 · 未解决评论 {unresolvedCommentsCount} {uiText('条', 'records')}</div>
          </div>
          <div style={{ display: 'grid', gap: 6 }}>
            <button type="button" className="btn btn-sm" onClick={generateChecklistDraft}>
              生成跟进小结并填入评论框
            </button>
            {chatAgentId && onContinueChat && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => {
                  setOpen(false);
                  onContinueChat(chatAgentId);
                }}
              >
                <ExternalLink size={13} /> 转入对话中心深度协作
              </button>
            )}
          </div>
        </aside>
      )}
    </>
  );
}
