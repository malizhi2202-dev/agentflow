import { useEffect, useState } from 'react';

export function useClientPagination<T>(items: readonly T[], pageSize = 20, resetKey?: string) {
  const [page, setPage] = useState(1);
  const pageCount = Math.max(1, Math.ceil(items.length / pageSize));
  const currentPage = Math.min(page, pageCount);

  useEffect(() => {
    setPage(1);
  }, [resetKey]);

  useEffect(() => {
    if (currentPage !== page) setPage(currentPage);
  }, [currentPage, page]);

  return {
    page: currentPage,
    pageCount,
    total: items.length,
    items: items.slice((currentPage - 1) * pageSize, currentPage * pageSize),
    setPage,
  };
}
