import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useKnowledge } from '../stores/knowledge';

const response = (body: unknown) => new Response(JSON.stringify(body), {
  headers: { 'Content-Type': 'application/json' },
});

describe('资料源列表切换', () => {
  beforeEach(() => useKnowledge.setState({ sources: [], loading: false }));
  afterEach(() => vi.unstubAllGlobals());

  it.each(['success', 'failure'])('旧 Agent 的迟到 %s 不覆盖新 Agent', async (outcome) => {
    let finish!: (value: Response) => void;
    const oldResponse = new Promise<Response>((resolve) => { finish = resolve; });
    vi.stubGlobal('fetch', vi.fn()
      .mockReturnValueOnce(oldResponse)
      .mockResolvedValueOnce(response([{ id: 22, agent_id: 2, name: '新 Agent 资料' }])));
    const old = useKnowledge.getState().fetchKnowledgeSources(1);
    await useKnowledge.getState().fetchKnowledgeSources(2);
    finish(outcome === 'success'
      ? response([{ id: 11, agent_id: 1, name: '旧 Agent 资料' }])
      : new Response('', { status: 403 }));
    await old;
    expect(useKnowledge.getState().sources.map((source) => source.id)).toEqual([22]);
    expect(useKnowledge.getState().loading).toBe(false);
  });

  it('切换后立即清空旧资料，旧请求结束不提前结束新请求加载', async () => {
    let finishOld!: (value: Response) => void;
    let finishNew!: (value: Response) => void;
    vi.stubGlobal('fetch', vi.fn()
      .mockReturnValueOnce(new Promise<Response>((resolve) => { finishOld = resolve; }))
      .mockReturnValueOnce(new Promise<Response>((resolve) => { finishNew = resolve; })));
    useKnowledge.setState({ sources: [{ id: 11, agent_id: 1 } as any] });
    const old = useKnowledge.getState().fetchKnowledgeSources(1);
    const fresh = useKnowledge.getState().fetchKnowledgeSources(2);
    expect(useKnowledge.getState().sources).toEqual([]);
    finishOld(response([{ id: 11, agent_id: 1 }]));
    await old;
    expect(useKnowledge.getState().loading).toBe(true);
    expect(useKnowledge.getState().sources).toEqual([]);
    finishNew(response([{ id: 22, agent_id: 2 }]));
    await fresh;
    expect(useKnowledge.getState().sources.map((source) => source.id)).toEqual([22]);
  });
});
