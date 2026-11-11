import { Section } from '../agent-config/Section';
import Pagination from '../ui/Pagination';
import { useClientPagination } from '../ui/useClientPagination';
import type { ProjectLite } from '../chat/types';

export default function KnowledgeSpacesSection({
  projects,
  loading,
  search,
}: {
  projects: ProjectLite[];
  loading: boolean;
  search: string;
}) {
  const query = search.trim().toLowerCase();
  const rows = projects.filter((project) => !query || project.name.toLowerCase().includes(query));
  const pagination = useClientPagination(rows, 20, search);

  return (
    <Section id="sec2" no={2} title="项目空间" note="每个项目对应一个知识空间。">
      {loading ? (
        <p className="page-note">正在读取项目…</p>
      ) : rows.length === 0 ? (
        <div className="list-empty" role="status">
          {projects.length === 0 ? '还没有可见项目。' : '没有匹配的项目。'}
        </div>
      ) : (
        <>
          <div className="resource-list" aria-label="项目空间清单">
            {pagination.items.map((project) => (
              <div className="resource-row" key={project.id}>
                <div className="resource-row-main">
                  <div className="resource-row-title">{project.name}</div>
                  <div className="resource-row-detail">项目 #{project.id}</div>
                </div>
                <span className="chip">{project.status || '状态未知'}</span>
              </div>
            ))}
          </div>
          <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
        </>
      )}
    </Section>
  );
}
