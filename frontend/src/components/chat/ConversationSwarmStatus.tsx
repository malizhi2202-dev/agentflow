import { useEffect, useState } from 'react';
import type { AgentLite } from './types';

type MemberRun = {
  agent_id: number;
  role: string;
  status: string;
  requested_runtime?: string;
  actual_runtime?: string;
  output?: string | null;
  error?: string;
};

type SwarmRun = {
  id: number;
  status: string;
  summary?: string | null;
  error?: string;
  members: MemberRun[];
};

const labels: Record<string, string> = {
  queued: '排队中', running: '讨论中', done: '已完成', partial: '部分完成',
  failed: '失败', cancelled: '已停止', pending: '等待运行',
};

export default function ConversationSwarmStatus({
  conversationId, agents, enabled,
}: { conversationId?: number; agents: AgentLite[]; enabled: boolean }) {
  const [runs, setRuns] = useState<SwarmRun[]>([]);
  useEffect(() => {
    if (!conversationId || !enabled) { setRuns([]); return; }
    let active = true;
    const load = async () => {
      try {
        const response = await fetch(`/api/chat/conversations/${conversationId}/swarms`, {
          credentials: 'include', cache: 'no-store',
        });
        if (!response.ok) return;
        const payload = await response.json();
        if (active && Array.isArray(payload.swarms)) setRuns(payload.swarms);
      } catch { /* next poll will retry */ }
    };
    void load();
    const timer = window.setInterval(() => void load(), 1500);
    return () => { active = false; window.clearInterval(timer); };
  }, [conversationId, enabled]);

  if (!enabled || !runs.length) return null;
  const nameFor = (id: number) => agents.find((agent) => agent.id === id)?.name || `Agent #${id}`;
  return <section aria-label="蜂群讨论进度" style={{ display: 'grid', gap: 8, marginBottom: 12 }}>
    {runs.map((run) => <details key={run.id} open={run.status === 'running'}
      style={{ border: '1px solid var(--border)', borderRadius: 10, padding: '9px 12px',
        background: 'var(--bg-card)' }}>
      <summary style={{ cursor: 'pointer', display: 'flex', gap: 8, alignItems: 'center' }}>
        <strong>多 Agent 讨论 #{run.id}</strong>
        <span className={`chip ${run.status === 'failed' ? 'warn' : run.status === 'done' ? 'ok' : ''}`}>
          {labels[run.status] || run.status}
        </span>
      </summary>
      <div style={{ display: 'grid', gap: 8, marginTop: 10 }}>
        {run.members.map((member) => <article key={member.agent_id}
          style={{ padding: '8px 10px', borderRadius: 8, background: 'var(--bg-input)' }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <strong>{nameFor(member.agent_id)}</strong>
            <span className="chip">{labels[member.status] || member.status}</span>
            <span style={{ color: 'var(--text-dim)', fontSize: 11 }}>
              {member.actual_runtime || member.requested_runtime || '运行时待确定'}
            </span>
          </div>
          {member.output && <p style={{ whiteSpace: 'pre-wrap', margin: '6px 0 0' }}>{member.output}</p>}
          {member.error && <p role="alert" style={{ color: 'var(--color-danger)', margin: '6px 0 0' }}>
            {member.error}
          </p>}
        </article>)}
        {run.error && <p role="alert">{run.error}</p>}
        {run.summary && <div><strong>汇总结果</strong><p style={{ whiteSpace: 'pre-wrap' }}>{run.summary}</p></div>}
      </div>
    </details>)}
  </section>;
}
