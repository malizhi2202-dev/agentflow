import { useTranslation } from '../language';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Plus, Search, Trash2, FolderKanban, UserRound, Bot, UsersRound } from 'lucide-react';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import ConfirmDialog from '../components/ConfirmDialog';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { subscribeToProjectUpdates } from '../utils/projectEvents';

interface Props { onSelect?: (id: number) => void; }
type LeadChoice = { kind: 'member' | 'agent' | 'team'; id: string; name: string };

export default function ProjectManager({ onSelect }: Props) {
  const uiText = useTranslation();
  const { projects, fetchProjects, createProject, deleteProject, loading, loadError } = useProjects();
  const { agents, fetchAgents } = useAgents();
  const [teams, setTeams] = useState<any[]>([]);
  const [users, setUsers] = useState<any[]>([]);
  const [executors, setExecutors] = useState<any[]>([]);
  const [runtimeRows, setRuntimeRows] = useState<any[]>([]);
  const [resourceDraft, setResourceDraft] = useState({
    type: 'none' as 'none' | 'github_repo' | 'local_directory',
    url: '', ref: '', default_branch_hint: '', executor_id: '', local_path: '',
    execution_mode: 'in_place' as 'in_place' | 'worktree',
  });
  const [showCreate, setShowCreate] = useState(false);
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [search, setSearch] = useState('');
  const [searchPage, setSearchPage] = useState(1);
  const [serverSearchResults, setServerSearchResults] = useState<any[]>([]);
  const [searchHasMore, setSearchHasMore] = useState(false);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState('');
  const searchRequest = useRef(0);
  const [form, setForm] = useState({ name: '', requirement_raw: '', lead_kind: '', lead_id: '' });
  const [error, setError] = useState('');
  const [creating, setCreating] = useState(false);
  const creatingRef = useRef(false);

  useEffect(() => {
    void fetchProjects(); void fetchAgents();
    fetch('/api/auth/list').then((r) => r.json()).then((d) => setUsers(d.users || [])).catch(() => {});
    fetch('/api/teams').then((r) => r.json()).then((d) => setTeams((d.teams || []).filter((team: any) => team.status === 'active' && team.leader_agent_id))).catch(() => {});
    fetch('/api/runtimes/executors').then((r) => r.ok ? r.json() : { executors: [] })
      .then((d) => setExecutors(d.executors || [])).catch(() => {});
    fetch('/api/runtimes').then((r) => r.ok ? r.json() : { runtimes: [] })
      .then((d) => setRuntimeRows(d.runtimes || [])).catch(() => {});
  }, []);

  useEffect(() => subscribeToProjectUpdates(() => { void fetchProjects(); }), [fetchProjects]);

  const searchTerm = search.trim();
  useEffect(() => {
    if (!searchTerm) {
      setServerSearchResults([]);
      setSearchHasMore(false);
      setSearchLoading(false);
      setSearchError('');
      return;
    }
    let active = true;
    const requestId = ++searchRequest.current;
    setSearchLoading(true);
    setServerSearchResults([]);
    setSearchHasMore(false);
    setSearchError('');
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ q: searchTerm, limit: '21', offset: String((searchPage - 1) * 20) });
      fetch(`/api/projects/search?${params.toString()}`)
        .then(async (response) => {
          if (!response.ok) throw new Error('项目搜索失败');
          return response.json();
        })
        .then((data) => {
          if (!active || requestId !== searchRequest.current) return;
          const rows = Array.isArray(data.projects) ? data.projects : [];
          setServerSearchResults(rows.slice(0, 20));
          setSearchHasMore(rows.length > 20);
        })
        .catch((error: unknown) => {
          if (!active || requestId !== searchRequest.current) return;
          setServerSearchResults([]);
          setSearchHasMore(false);
          setSearchError(error instanceof Error ? error.message : '项目搜索失败');
        })
        .finally(() => {
          if (active && requestId === searchRequest.current) setSearchLoading(false);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [searchTerm, searchPage]);

  const leadChoices: LeadChoice[] = useMemo(() => [
    ...users.map((u) => ({ kind: 'member' as const, id: String(u.id), name: u.name || u.id })),
    ...agents.map((a) => ({ kind: 'agent' as const, id: String(a.id), name: a.name })),
    ...teams.map((team) => ({ kind: 'team' as const, id: String(team.id), name: team.name })),
  ], [users, agents, teams]);
  const selectedLead = leadChoices.find((x) => x.kind === form.lead_kind && x.id === form.lead_id);
  const localDirectoryExecutors = executors.filter((executor) => !executor.revoked && runtimeRows.some((runtime) =>
    runtime.executor_id === executor.id && runtime.status === 'online' && runtime.task_execution_ready
    && runtime.capabilities?.includes('local_directory_v1')));
  const selectedExecutorSupportsWorktree = runtimeRows.some((runtime) =>
    runtime.executor_id === resourceDraft.executor_id && runtime.status === 'online'
    && runtime.task_execution_ready && runtime.capabilities?.includes('local_directory_worktree_v1'));
  const leadLabel = (project: any) => project.lead_name || leadChoices.find((x) => x.kind === project.lead_kind && x.id === String(project.lead_id))?.name
    || (project.lead_kind === 'member' && project.lead_id === project.owner_id ? '我' : '未设置');

  const handleCreate = async () => {
    if (creatingRef.current) return;
    creatingRef.current = true;
    setCreating(true);
    setError('');
    const code_resource = resourceDraft.type === 'github_repo' ? {
      type: 'github_repo', url: resourceDraft.url.trim(), ref: resourceDraft.ref.trim(),
      default_branch_hint: resourceDraft.default_branch_hint.trim(),
    } : resourceDraft.type === 'local_directory' ? {
      type: 'local_directory', executor_id: resourceDraft.executor_id,
      local_path: resourceDraft.local_path.trim(), execution_mode: resourceDraft.execution_mode,
    } : undefined;
    let project;
    try {
      project = await createProject({ name: form.name.trim(), requirement_raw: form.requirement_raw,
        requirement_type: 'text', lead_kind: form.lead_kind || undefined, lead_id: form.lead_id || undefined,
        ...(code_resource ? { code_resource } : {}) });
    } catch (error: unknown) {
      setError(error instanceof Error ? error.message : '项目创建失败，请检查负责人选择和权限后重试。');
      creatingRef.current = false;
      setCreating(false);
      return;
    }
    if (!project) { setError('项目创建失败，请检查负责人选择和权限后重试。'); creatingRef.current = false; setCreating(false); return; }
    setShowCreate(false);
    setForm({ name: '', requirement_raw: '', lead_kind: '', lead_id: '' });
    setResourceDraft({ type: 'none', url: '', ref: '', default_branch_hint: '', executor_id: '', local_path: '', execution_mode: 'in_place' });
    creatingRef.current = false;
    setCreating(false);
  };

  const pagination = useClientPagination(projects, 20, searchTerm);
  const displayedProjects = searchTerm ? serverSearchResults : pagination.items;
  const resultLabel = searchTerm
    ? searchLoading ? '搜索中…' : `${serverSearchResults.length}${searchHasMore ? '+' : ''} 个搜索结果`
    : `${projects.length} 个项目`;

  return <div className="page">
    <div className="list-toolbar">
      <label className="list-search"><Search size={15} aria-hidden="true" /><input aria-label={uiText('搜索项目', 'Search projects')} placeholder="搜索名称、说明、目标或摘要" value={search} onChange={(e) => { setSearch(e.target.value); setSearchPage(1); }} /></label>
      <span className="list-result-count">{resultLabel}</span><span className="grow" />
      <button type="button" className="btn btn-primary" onClick={() => setShowCreate(true)}><Plus size={15} /> {uiText('创建项目', 'Create project')}</button>
    </div>
    {searchError && <p className="form-error" role="alert">{searchError}</p>}
    {!showCreate && error && <p className="form-error" role="alert">{error}</p>}
    {loadError && !searchTerm ? <div className="list-empty" role="alert">项目读取失败 <button className="btn" onClick={() => void fetchProjects()}>{uiText('重试', 'Retry')}</button></div> : loading && projects.length === 0 && !searchTerm ? <p className="page-note" role="status">正在读取项目…</p> : searchLoading && serverSearchResults.length === 0 ? <p className="page-note" role="status">正在搜索项目…</p> : displayedProjects.length === 0 ? (
      <div className="list-empty" role="status">{searchTerm ? <>没有匹配的项目。<button type="button" className="btn btn-ghost btn-sm" onClick={() => { setSearch(''); setSearchPage(1); }}>{uiText('清除搜索', 'Clear search')}</button></> : <>还没有项目。<button type="button" className="btn btn-sm btn-primary" onClick={() => setShowCreate(true)}>创建第一个项目</button></>}</div>
    ) : <>
      <div className="project-card-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 12 }}>
        {displayedProjects.map((project) => {
          const summary = (searchTerm && project.matched_snippet) || project.parsed_summary || project.requirement_raw || '添加需求说明，帮助团队了解项目目标';
          const LeadIcon = project.lead_kind === 'agent' ? Bot : project.lead_kind && ['squad', 'team'].includes(project.lead_kind) ? UsersRound : UserRound;
          return (
            <article className="card" key={project.id} style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: 16 }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                  <span style={{ width: 32, height: 32, borderRadius: 8, background: 'var(--accent-soft)', color: 'var(--accent)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                    <FolderKanban size={16} />
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <button
                      type="button"
                      className="resource-row-title-button line-clamp-1"
                      style={{ background: 'transparent', border: 'none', padding: 0, fontWeight: 600, fontSize: 14, color: 'var(--text-primary)', cursor: 'pointer', textAlign: 'left' }}
                      onClick={() => onSelect?.(project.id)}
                    >
                      {project.name}
                    </button>
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{uiText('更新于', 'Updated')} {project.updated_at?.slice(0, 10) || '—'}</div>
                  </div>
                </div>
                {searchTerm && project.match_source && (
                  <span className="chip info">{uiText('命中', 'Hits')}{({ title: '名称', description: '说明', summary: '摘要', requirement: '目标', multiple: '多个字段' } as Record<string, string>)[project.match_source] || '内容'}</span>
                )}
              </div>

              <div className="line-clamp-2" style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.5, minHeight: 36 }}>
                {summary}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                <span className="chip"><LeadIcon size={12} /> 负责人 · {leadLabel(project)}</span>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingTop: 8, marginTop: 'auto', borderTop: '1px solid var(--border-subtle)' }}>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ color: 'var(--accent)', padding: '0 4px' }}
                  onClick={() => onSelect?.(project.id)}
                >
                  打开项目详情 →
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm danger-action"
                  aria-label={`删除 ${project.name}`}
                  title={uiText('删除', 'Delete')}
                  onClick={() => setDeleteId(project.id)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </article>
          );
        })}
      </div>
      {searchTerm ? <nav className="pagination" aria-label="搜索结果分页">
        <span className="pagination-summary">{uiText('第', 'Page')} {searchPage} 页 · 每页最多 20 项</span>
        <div className="pagination-controls">
          <button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('上一页', 'Previous')} disabled={searchPage <= 1 || searchLoading} onClick={() => setSearchPage((page) => Math.max(1, page - 1))}>{uiText('上一页', 'Previous')}</button>
          <span className="pagination-page">{searchPage}</span>
          <button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('下一页', 'Next')} disabled={!searchHasMore || searchLoading} onClick={() => setSearchPage((page) => page + 1)}>{uiText('下一页', 'Next')}</button>
        </div>
      </nav> : <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />}
    </>}
    {showCreate && <div role="presentation" style={{ position: 'fixed', inset: 0, zIndex: 100, display: 'grid', placeItems: 'center', padding: 20, background: 'rgba(4,8,16,.72)', backdropFilter: 'blur(8px)' }}>
      <section role="dialog" aria-modal="true" aria-labelledby="create-project-title" style={{ width: 540, maxWidth: '100%', maxHeight: '85vh', overflow: 'auto', padding: 24, borderRadius: 16, border: '1px solid var(--border)', background: 'var(--color-elevated)', boxShadow: '0 24px 80px rgba(0,0,0,.42)' }}>
        <h2 id="create-project-title" style={{ marginTop: 0 }}>{uiText('创建项目', 'Create project')}</h2>
        <p className="page-note">填写项目名称和目标，负责人可稍后指定。</p>
        <div style={{ display: 'grid', gap: 14 }}>
          <label style={{ display: 'grid', gap: 6 }}>项目名称<input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如：客户门户改版" /></label>
          <label style={{ display: 'grid', gap: 6 }}>项目目标<textarea className="input" rows={4} value={form.requirement_raw} onChange={(e) => setForm({ ...form, requirement_raw: e.target.value })} placeholder="描述要解决的问题或预期结果" /></label>
          <label style={{ display: 'grid', gap: 6 }}>负责人（可选）<select className="input" value={form.lead_kind ? `${form.lead_kind}:${form.lead_id}` : ''} onChange={(e) => { const [lead_kind, lead_id] = e.target.value.split(':'); setForm({ ...form, lead_kind, lead_id }); }}>
            <option value="">不指定，任务创建后单独分派</option>
            <optgroup label="成员">{leadChoices.filter((x) => x.kind === 'member').map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name}</option>)}</optgroup>
            <optgroup label="Agent">{leadChoices.filter((x) => x.kind === 'agent').map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name}</option>)}</optgroup>
            <optgroup label="团队（由 Leader 执行）">{leadChoices.filter((x) => x.kind === 'team').map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name}</option>)}</optgroup>
          </select></label>
          <section aria-label={uiText('项目代码资源', 'Project code resources')} style={{ display: 'grid', gap: 10, padding: 14, border: '1px solid var(--border)', borderRadius: 10, background: 'var(--bg-card, var(--surface))' }}>
            <div><strong style={{ fontSize: 13 }}>代码资源（可选）</strong><p className="page-note" style={{ margin: '4px 0 0' }}>可关联 Git 仓库或本地目录，也可稍后添加。</p></div>
            <label style={{ display: 'grid', gap: 6 }}>资源类型<select aria-label="创建时关联代码资源" className="input" value={resourceDraft.type}
              onChange={(e) => setResourceDraft({ ...resourceDraft, type: e.target.value as typeof resourceDraft.type })}>
              <option value="none">暂不关联</option><option value="github_repo">Git 仓库</option><option value="local_directory">本地目录</option>
            </select></label>
            {resourceDraft.type === 'github_repo' && <>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>仓库 URL<input className="input" aria-label="创建项目仓库 URL" placeholder="https://github.com/org/repo.git" value={resourceDraft.url}
                onChange={(e) => setResourceDraft({ ...resourceDraft, url: e.target.value })} /></label>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>固定 ref<input className="input" aria-label="创建项目仓库 ref" placeholder={uiText('可留空', 'Optional')} value={resourceDraft.ref}
                  onChange={(e) => setResourceDraft({ ...resourceDraft, ref: e.target.value })} /></label>
                <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>{uiText('默认分支提示', 'Default branch hint')}<input className="input" aria-label="创建项目默认分支提示" placeholder={uiText('可留空', 'Optional')} value={resourceDraft.default_branch_hint}
                  onChange={(e) => setResourceDraft({ ...resourceDraft, default_branch_hint: e.target.value })} /></label>
              </div>
            </>}
            {resourceDraft.type === 'local_directory' && <>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>在线执行器<select aria-label="创建项目本地目录执行器" className="input" value={resourceDraft.executor_id}
                onChange={(e) => setResourceDraft({ ...resourceDraft, executor_id: e.target.value, execution_mode: 'in_place' })}>
                <option value="">选择支持本地目录的执行器</option>{localDirectoryExecutors.map((executor) => <option key={executor.id} value={executor.id}>{executor.name}</option>)}
              </select></label>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>执行器上的绝对路径<input className="input" aria-label="创建项目本地目录路径" placeholder="/home/user/project" value={resourceDraft.local_path}
                onChange={(e) => setResourceDraft({ ...resourceDraft, local_path: e.target.value })} /></label>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>执行方式<select aria-label="创建项目本地目录执行方式" className="input" value={resourceDraft.execution_mode}
                onChange={(e) => setResourceDraft({ ...resourceDraft, execution_mode: e.target.value as 'in_place' | 'worktree' })}>
                <option value="in_place">原地执行（串行修改源目录）</option>
                <option value="worktree" disabled={!selectedExecutorSupportsWorktree}>隔离 worktree（并行执行）</option>
              </select></label>
              {localDirectoryExecutors.length === 0 && <p className="page-note" role="status">还没有在线且支持本地目录的执行器。先到“运行时”连接执行器，再回来绑定。</p>}
              {resourceDraft.execution_mode === 'worktree' && !selectedExecutorSupportsWorktree && <p className="page-note" role="status">当前执行器未声明 worktree 能力，请改选原地执行或升级执行器。</p>}
            </>}
          </section>
        </div>
        {error && <p role="alert" className="form-error">{error}</p>}
        <footer style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20 }}><button type="button" className="btn btn-ghost" disabled={creating} onClick={() => setShowCreate(false)}>{uiText('取消', 'Cancel')}</button><button type="button" className="btn btn-primary" disabled={creating || !form.name.trim() || (form.lead_kind !== '' && !selectedLead)
          || (resourceDraft.type === 'github_repo' && !resourceDraft.url.trim())
          || (resourceDraft.type === 'local_directory' && (!resourceDraft.executor_id || !resourceDraft.local_path.trim() || (resourceDraft.execution_mode === 'worktree' && !selectedExecutorSupportsWorktree)))} onClick={() => void handleCreate()}>{creating ? uiText('创建中…', 'Creating…') : uiText('创建项目', 'Create project')}</button></footer>
      </section>
    </div>}
    {deleteId && <ConfirmDialog open title={uiText('确认删除', 'Confirm deletion')} message="确定删除此项目？执行中的项目不可删除。" onConfirm={async () => {
      try {
        const deleted = await deleteProject(deleteId);
        if (!deleted) setError('删除项目失败。请检查权限和项目状态后重试。');
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : '删除项目失败，请重试。');
      }
      setDeleteId(null);
    }} onCancel={() => setDeleteId(null)} />}
  </div>;
}
