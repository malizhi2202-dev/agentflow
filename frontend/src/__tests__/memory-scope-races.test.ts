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
