import { useTranslation } from '../../language';
import './approved-knowledge.css';
import { useState } from 'react';
import { useAuth } from '../../stores/auth';
import { useProjects } from '../../stores/projects';
import ProjectMemorySpace from '../project/ProjectMemorySpace';
import type { ProjectLite } from '../chat/types';

export default function KnowledgeSpacesSection({ projects, loading, search, onOpenProject }: {
  projects: ProjectLite[]; loading: boolean; search: string; onOpenProject?: (projectId: number) => void;
}) {
  const uiText = useTranslation();
  const currentUser = useAuth(state => state.currentUser);
  const fullProjects = useProjects(state => state.projects);
  const [selectedId, setSelectedId] = useState<number | null>(() => Number(new URLSearchParams(window.location.search).get('project')) || null);
  const query = search.trim().toLowerCase();
  const rows = projects.filter(project => !query || project.name.toLowerCase().includes(query));
  const selected = rows.find(project => project.id === selectedId) ?? rows[0];
  return <section className="approved-project-spaces" aria-label={uiText('项目知识空间', 'Project knowledge space')}>
    <header className="project-library-heading"><div><label htmlFor="knowledge-project">当前项目</label><select id="knowledge-project" className="input" aria-label="选择项目空间" value={selected?.id ?? ''} onChange={event => setSelectedId(Number(event.target.value))}>{rows.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select></div><p>汇集项目总结、代码与外部资料，供项目成员和 Agent 按需检索。</p>{selected && onOpenProject && <button className="btn btn-ghost" onClick={() => onOpenProject(selected.id)}>查看项目 ↗</button>}</header>
    {loading ? <p role="status"><span className="af-busy-label">项目加载中…</span></p> : !rows.length ? <p role="status">{projects.length ? '没有匹配的项目。' : '还没有可见项目。'}</p> : <div className="approved-knowledge-layout">
      {selected && <div style={{ minWidth: 0 }}>
        <ProjectMemorySpace knowledgeView initialTab="documents" key={selected.id} projectId={selected.id} canManage={!!currentUser && (currentUser.role === 'admin' || fullProjects.find(project => project.id === selected.id)?.owner_id === currentUser.id)} canMountKnowledge={!!currentUser && fullProjects.find(project => project.id === selected.id)?.owner_id === currentUser.id} />
      </div>}
    </div>}
  </section>;
}



