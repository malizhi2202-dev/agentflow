import { ChevronLeft, ChevronRight } from 'lucide-react';

export default function Pagination({
  page,
  pageCount,
  total,
  pageSize = 20,
  onPageChange,
}: {
  page: number;
  pageCount: number;
  total: number;
  pageSize?: number;
  onPageChange: (page: number) => void;
}) {
  if (total <= pageSize || pageCount <= 1) return null;
  const first = (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);

  return (
    <nav className="pagination" aria-label="列表分页">
      <span className="pagination-summary" aria-live="polite">{first}–{last} / {total}</span>
      <div className="pagination-controls">
        <button type="button" className="btn btn-ghost btn-sm" aria-label="上一页" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
          <ChevronLeft size={14} /> 上一页
        </button>
        <span className="pagination-page">{page} / {pageCount}</span>
        <button type="button" className="btn btn-ghost btn-sm" aria-label="下一页" disabled={page >= pageCount} onClick={() => onPageChange(page + 1)}>
          下一页 <ChevronRight size={14} />
        </button>
      </div>
    </nav>
  );
}
