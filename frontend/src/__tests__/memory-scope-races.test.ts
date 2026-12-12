import { describe, expect, it, vi } from 'vitest';
import { safeFetch } from '../utils/requestDedup';
import { useRsi } from '../stores/rsi';
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn() }));
describe('memory scoped requests', () => {
  it('discards late list and review responses from previous selections', async () => {
    let oldList: any; let oldReview: any;
    vi.mocked(safeFetch).mockImplementation((url: string) => url.includes('project_id=1') ? new Promise(resolve => { oldList = resolve; })
      : url.includes('memory_id=1') ? new Promise(resolve => { oldReview = resolve; })
      : Promise.resolve({ ok: true, status: 200, data: url.includes('reviews') ? { reviews: [{ id: 2 }] } : { memories: [{ id: 2 }], total: 1 } }));
    const first = useRsi.getState().fetchMemories({ project_id: 1, limit: 20 });
    const next = useRsi.getState().fetchMemories({ project_id: 2, limit: 20 }); await next;
    oldList({ ok: true, data: { memories: [{ id: 1 }], total: 900 } }); await first;
    expect(useRsi.getState().memories.map(row => row.id)).toEqual([2]); expect(useRsi.getState().memoriesTotal).toBe(1);
    const r1 = useRsi.getState().fetchReviews(1); const r2 = useRsi.getState().fetchReviews(2); await r2;
    oldReview({ ok: true, data: { reviews: [{ id: 1 }] } }); await r1;
    expect(useRsi.getState().reviews.map(row => row.id)).toEqual([2]);
  });
});

it('keeps the current page visible during a same-scope refresh and coalesces duplicate reads', async () => {
  const query = { project_id: 8, limit: 20, offset: 20 };
  const read = vi.mocked(safeFetch);
  read.mockReset();
  read.mockResolvedValueOnce({ ok: true, status: 200, data: { memories: [{ id: 81 }], total: 25 } });
  await useRsi.getState().fetchMemories(query);
  let finish!: (value: any) => void;
  read.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const pending = useRsi.getState().fetchMemories(query);
  void useRsi.getState().fetchMemories(query);
  expect(read).toHaveBeenCalledTimes(2);
  expect(useRsi.getState().memoriesLoading).toBe(true);
  expect(useRsi.getState().memories[0].id).toBe(81);
  finish({ ok: true, status: 200, data: { memories: [{ id: 82 }], total: 25 } });
  await pending;
  expect(useRsi.getState().memories[0].id).toBe(82);
  expect(useRsi.getState().memoriesLoading).toBe(false);
});
