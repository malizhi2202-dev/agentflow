import { useTranslation } from '../../language';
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
  const uiText = useTranslation();
  if (total <= pageSize || pageCount <= 1) return null;
  const first = (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);

  return (
    <nav className="pagination" aria-label={uiText('列表分页', 'Pagination')}>
      <span className="pagination-summary" aria-live="polite">{first}–{last} / {total}</span>
      <div className="pagination-controls">
        <button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('上一页', 'Previous')} disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
          <ChevronLeft size={14} /> {uiText('上一页', 'Previous')}
        </button>
        <span className="pagination-page">{page} / {pageCount}</span>
        <button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('下一页', 'Next')} disabled={page >= pageCount} onClick={() => onPageChange(page + 1)}>
          {uiText('下一页', 'Next')} <ChevronRight size={14} />
        </button>
      </div>
    </nav>
  );
}
