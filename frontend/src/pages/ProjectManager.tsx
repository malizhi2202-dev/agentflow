import { useEffect, useMemo, useState } from 'react';
import { Plus, Search, Trash2, FolderKanban, UserRound, Bot, UsersRound } from 'lucide-react';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface Props { onSelect?: (id: number) => void; }
type LeadChoice = { kind: 'member' | 'agent' | 'team'; id: string; name: string };

export default function ProjectManager({ onSelect }: Props) {
  const { projects, fetchProjects, createProject, deleteProject, loading } = useProjects();
  const { agents, fetchAgents } = useAgents();
  const [teams, setTeams] = useState<any[]>([]);
  const [users, setUsers] = useState<any[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [search, setSearch] = useState('');
  const [form, setForm] = useState({ name: '', requirement_raw: '', lead_kind: '', lead_id: '' });
  const [error, setError] = useState('');

  useEffect(() => {
    void fetchProjects(); void fetchAgents();
    fetch('/api/auth/list').then((r) => r.json()).then((d) => setUsers(d.users || [])).catch(() => {});
    fetch('/api/teams').then((r) => r.json()).then((d) => setTeams((d.teams || []).filter((team: any) => team.status === 'active' && team.leader_agent_id))).catch(() => {});
  }, []);

  const leadChoices: LeadChoice[] = useMemo(() => [
    ...users.map((u) => ({ kind: 'member' as const, id: String(u.id), name: u.name || u.id })),
    ...agents.map((a) => ({ kind: 'agent' as const, id: String(a.id), name: a.name })),
    ...teams.map((team) => ({ kind: 'team' as const, id: String(team.id), name: team.name })),
  ], [users, agents, teams]);
  const selectedLead = leadChoices.find((x) => x.kind === form.lead_kind && x.id === form.lead_id);
  const leadLabel = (project: any) => project.lead_name || leadChoices.find((x) => x.kind === project.lead_kind && x.id === String(project.lead_id))?.name
    || (project.lead_kind === 'member' && project.lead_id === project.owner_id ? '我' : '未设置');

  const handleCreate = async () => {
    setError('');
    const project = await createProject({ name: form.name.trim(), requirement_raw: form.requirement_raw, requirement_type: 'text', lead_kind: form.lead_kind || undefined, lead_id: form.lead_id || undefined });
    if (!project) { setError('项目创建失败，请检查负责人选择和权限后重试。'); return; }
    setShowCreate(false);
    setForm({ name: '', requirement_raw: '', lead_kind: '', lead_id: '' });
  };

  const filteredProjects = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    if (!term) return projects;
    return projects.filter((project) => [project.name, project.parsed_summary, project.requirement_raw, leadLabel(project)]
      .some((value) => String(value || '').toLocaleLowerCase().includes(term)));
  }, [projects, search, leadChoices]);
  const pagination = useClientPagination(filteredProjects, 20, search);

  return <div className="page">
    <div className="list-toolbar">
      <label className="list-search"><Search size={15} aria-hidden="true" /><input aria-label="搜索项目" placeholder="搜索项目、需求或负责人" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
      <span className="list-result-count">{filteredProjects.length} 个项目</span><span className="grow" />
      <button type="button" className="btn btn-primary" onClick={() => setShowCreate(true)}><Plus size={15} /> 创建项目</button>
    </div>
    {loading && projects.length === 0 ? <p className="page-note" role="status">正在读取项目…</p> : filteredProjects.length === 0 ? (
      <div className="list-empty" role="status">{search ? <>没有匹配的项目。<button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearch('')}>清除搜索</button></> : <>还没有项目。<button type="button" className="btn btn-sm btn-primary" onClick={() => setShowCreate(true)}>创建第一个项目</button></>}</div>
    ) : <>
      <div className="resource-list project-resource-list">
        {pagination.items.map((project) => {
          const summary = project.parsed_summary || project.requirement_raw || '添加需求说明，帮助团队了解项目目标';
          const LeadIcon = project.lead_kind === 'agent' ? Bot : project.lead_kind && ['squad', 'team'].includes(project.lead_kind) ? UsersRound : UserRound;
          return <div className="resource-row project-resource-row" key={project.id}>
            <div className="resource-row-main">
              <button type="button" className="resource-row-title-button" onClick={() => onSelect?.(project.id)}><FolderKanban size={15} /> {project.name}</button>
              <div className="resource-row-detail summary-clamp">{summary}</div>
            </div>
            <div className="project-resource-links"><span><LeadIcon size={13} /> 负责人 · {leadLabel(project)}</span></div>
            <div className="project-resource-meta"><span>{project.updated_at?.slice(0, 10) || '—'}</span></div>
            <div className="resource-row-actions"><button type="button" className="btn btn-ghost btn-sm danger-action" aria-label={`删除 ${project.name}`} title="删除" onClick={() => setDeleteId(project.id)}><Trash2 size={14} /></button></div>
          </div>;
        })}
      </div>
      <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
    </>}
    {showCreate && <div role="presentation" style={{ position: 'fixed', inset: 0, zIndex: 100, display: 'grid', placeItems: 'center', padding: 20, background: 'rgba(4,8,16,.72)', backdropFilter: 'blur(8px)' }}>
      <section role="dialog" aria-modal="true" aria-labelledby="create-project-title" style={{ width: 540, maxWidth: '100%', maxHeight: '85vh', overflow: 'auto', padding: 24, borderRadius: 16, border: '1px solid var(--border)', background: 'var(--color-elevated)', boxShadow: '0 24px 80px rgba(0,0,0,.42)' }}>
        <h2 id="create-project-title" style={{ marginTop: 0 }}>创建项目</h2>
        <p className="page-note">项目负责组织目标与任务，可选负责人；不需要绑定 Agent 或场景。</p>
        <div style={{ display: 'grid', gap: 14 }}>
          <label style={{ display: 'grid', gap: 6 }}>项目名称<input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如：客户门户改版" /></label>
          <label style={{ display: 'grid', gap: 6 }}>项目目标<textarea className="input" rows={4} value={form.requirement_raw} onChange={(e) => setForm({ ...form, requirement_raw: e.target.value })} placeholder="描述要解决的问题或预期结果" /></label>
          <label style={{ display: 'grid', gap: 6 }}>负责人（可选）<select className="input" value={form.lead_kind ? `${form.lead_kind}:${form.lead_id}` : ''} onChange={(e) => { const [lead_kind, lead_id] = e.target.value.split(':'); setForm({ ...form, lead_kind, lead_id }); }}>
            <option value="">不指定，任务创建后单独分派</option>
            <optgroup label="成员">{leadChoices.filter((x) => x.kind === 'member').map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name}</option>)}</optgroup>
            <optgroup label="Agent">{leadChoices.filter((x) => x.kind === 'agent').map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name}</option>)}</optgroup>
            <optgroup label="团队（由 Leader 执行）">{leadChoices.filter((x) => x.kind === 'team').map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name}</option>)}</optgroup>
          </select></label>
        </div>
        {error && <p role="alert" className="form-error">{error}</p>}
        <footer style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20 }}><button type="button" className="btn btn-ghost" onClick={() => setShowCreate(false)}>取消</button><button type="button" className="btn btn-primary" disabled={!form.name.trim() || (form.lead_kind !== '' && !selectedLead)} onClick={() => void handleCreate()}>创建项目</button></footer>
      </section>
    </div>}
    {deleteId && <ConfirmDialog open title="确认删除" message="确定删除此项目？执行中的项目不可删除。" onConfirm={async () => { await deleteProject(deleteId); setDeleteId(null); }} onCancel={() => setDeleteId(null)} />}
  </div>;
}
