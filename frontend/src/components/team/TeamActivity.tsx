import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import Pagination from '../ui/Pagination';

interface MemberActivity {
  member_type: 'agent' | 'member'; member_id: string; status: string | null; last_active_at: string | null;
  active_issues: { issue_id: number; identifier: string; title: string; issue_status: string }[];
}
interface Evaluation {
  id: number; run_id: string; created_at?: string;
  data: { task_id: number; agent_id: number; outcome: string; reason: string };
}
const PRESENCE: Record<string, string> = { working: '执行中', idle: '空闲', offline: '离线', unstable: '连接不稳', archived: '已归档', disabled: '已停用' };
const OUTCOMES: Record<string, string> = { action: '已采取行动', no_action: '无需行动', failed: '评估失败' };

export default function TeamActivity({ teamRef, names, onOpenTask }: {
  teamRef: string; names: Record<string, string>; onOpenTask: (id: number) => void;
}) {
  const uiText = useTranslation();
  const [mode, setMode] = useState<'members' | 'activity'>('members');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [members, setMembers] = useState<MemberActivity[]>([]);
  const [events, setEvents] = useState<Evaluation[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(''); setMembers([]); setEvents([]); setTotal(0);
    const path = mode === 'members' ? 'members/status' : 'activity';
    void fetch(`/api/teams/${encodeURIComponent(teamRef)}/${path}?limit=20&offset=${(page - 1) * 20}`, { signal: controller.signal })
      .then(async response => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || '读取团队活动失败');
        if (!controller.signal.aborted) {
          setMembers(data.members || []); setEvents(data.events || []); setTotal(data.total || 0);
        }
      }).catch(err => { if (!controller.signal.aborted) setError(err.message || '读取团队活动失败'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [teamRef, mode, page, revision]);
  return <section className="teams-section-card" aria-label="成员运行与评估">
    <div className="teams-section-heading"><h3>{uiText('团队活动', 'Team activity')}</h3><button type="button" className="btn btn-ghost btn-sm" onClick={() => setRevision(value => value + 1)} disabled={loading}>刷新活动</button></div>
    <div className="toolbar" style={{ marginBottom: 12 }}>
      <button type="button" className={`btn btn-sm ${mode === 'members' ? 'btn-primary' : 'btn-ghost'}`} aria-pressed={mode === 'members'} onClick={() => { setMode('members'); setPage(1); }}>成员运行状态</button>
      <button type="button" className={`btn btn-sm ${mode === 'activity' ? 'btn-primary' : 'btn-ghost'}`} aria-pressed={mode === 'activity'} onClick={() => { setMode('activity'); setPage(1); }}>领导者评估</button>
    </div>
    {error && <p role="alert" className="teams-action-error">{error}</p>}
    {loading ? <p role="status">{uiText('读取中…', 'Loading…')}</p> : mode === 'members' ? <div className="team-task-list">
      {members.map(member => <article key={`${member.member_type}:${member.member_id}`} className="team-activity-member" style={{ padding: 12, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)' }}>
        <div className="toolbar"><strong>{names[`${member.member_type}:${member.member_id}`] || `${member.member_type === 'agent' ? 'Agent' : '成员'} #${member.member_id}`}</strong><span className={`chip ${member.status === 'working' ? 'ok' : ''}`}>{member.status ? PRESENCE[member.status] || member.status : '人类成员'}</span></div>
        {member.last_active_at && <small className="dim">最近活动 {new Date(member.last_active_at).toLocaleString()}</small>}
        {member.active_issues.map(issue => <button key={issue.issue_id} type="button" className="btn btn-ghost btn-sm" style={{ display: 'block', marginTop: 6 }} onClick={() => onOpenTask(issue.issue_id)}>{issue.identifier} · {issue.title}</button>)}
      </article>)}
      {members.length === 0 && !error && <p className="page-note">没有成员活动。</p>}
    </div> : <div className="team-task-list">
      {events.map(event => <article key={event.id} style={{ padding: 12, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)' }}>
        <div className="toolbar"><strong>{names[`agent:${event.data.agent_id}`] || `Agent #${event.data.agent_id}`}</strong><span className="chip">{OUTCOMES[event.data.outcome] || event.data.outcome}</span></div>
        <p style={{ whiteSpace: 'pre-wrap' }}>{event.data.reason}</p>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onOpenTask(event.data.task_id)}>查看任务 #{event.data.task_id}</button>
        {event.created_at && <small className="dim">{new Date(`${event.created_at}${event.created_at.endsWith('Z') ? '' : 'Z'}`).toLocaleString()}</small>}
      </article>)}
      {events.length === 0 && !error && <p className="page-note">暂无领导者评估记录。</p>}
    </div>}
    <Pagination page={page} pageCount={Math.ceil(total / 20)} total={total} onPageChange={setPage} />
  </section>;
}
