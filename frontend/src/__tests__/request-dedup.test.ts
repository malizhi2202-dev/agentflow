/**
 * requestDedup：写后读一致性（v21 T-04 回归）
 *
 * 真实缺陷（MySQL + 真实浏览器 E2E 抓到）：创建团队后立刻 fetchTeams，
 * 若「页面挂载时的 GET /api/teams」仍在途（或刚被 invalidate 却在途），
 * 它在 settle 后又把自己写回缓存 → 列表 5s 内一直是创建前的旧数据。
 * 修法：缓存代际（invalidateCache 自增，旧代际响应不写缓存、不被复用）。
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { dedupedFetch, invalidateCache, safeFetch } from '../utils/requestDedup';
import { setActiveWorkspaceId } from '../lib/workspaceContext';

const jsonResponse = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });

describe('requestDedup', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    setActiveWorkspaceId(null);
    invalidateCache(); // 每个用例从干净代际开始
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('非成功响应保留后端可操作错误说明', async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ detail: '团队任务不可访问' }), { status: 403 }));
    expect(await safeFetch('/api/team/tasks')).toMatchObject({ ok: false, status: 403, error: '团队任务不可访问' });
  });

  it('非JSON错误保持状态码而不抛解析异常', async () => {
    fetchMock.mockResolvedValue(new Response('Bad Gateway', { status: 502 }));
    expect(await safeFetch('/api/team/tasks')).toMatchObject({ ok: false, status: 502, error: 'Server error: 502' });
  });

  it('GET 在 TTL 内命中缓存，不重复打网络', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ n: 1 }));
    await dedupedFetch('/api/x');
    await dedupedFetch('/api/x');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('切换 workspace 后相同 URL 不复用旧 workspace 的 GET 缓存', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ projects: [] }));
    setActiveWorkspaceId(41);
    await dedupedFetch('/api/projects');
    setActiveWorkspaceId(42);
    await dedupedFetch('/api/projects');
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('POST 后 GET 必须拿到新结果（缓存被写操作失效）', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ teams: [] }))          // 挂载时读
      .mockResolvedValueOnce(jsonResponse({ ok: true }))           // 写
      .mockResolvedValueOnce(jsonResponse({ teams: [{ id: 1 }] })); // 写后读
    await dedupedFetch('/api/teams');
    await dedupedFetch('/api/teams', { method: 'POST', body: '{}' });
    invalidateCache();
    const res = await dedupedFetch('/api/teams');
    expect(await res.json()).toEqual({ teams: [{ id: 1 }] });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it('在途的读请求被 invalidate 后，不得把旧响应写回缓存', async () => {
    let releaseOld: (r: Response) => void = () => {};
    const oldGate = new Promise<Response>((resolve) => { releaseOld = resolve; });
    fetchMock
      .mockImplementationOnce(() => oldGate)                       // 挂载读：故意挂起
      .mockResolvedValueOnce(jsonResponse({ teams: [{ id: 2 }] }));// 写后读：新数据

    const pendingOld = dedupedFetch('/api/teams');                  // 在途旧读
    await Promise.resolve();                                        // 让 fetch 真正发起
    invalidateCache();                                             // 创建成功后失效
    const fresh = await dedupedFetch('/api/teams');                 // 写后读 → 新请求
    expect(await fresh.json()).toEqual({ teams: [{ id: 2 }] });

    releaseOld(jsonResponse({ teams: [] }));                        // 旧读这时候才回来
    await pendingOld;
    // 旧响应不得污染缓存：再读一次仍是新数据，且不再打网络（命中新数据的缓存）
    const again = await dedupedFetch('/api/teams');
    expect(await again.json()).toEqual({ teams: [{ id: 2 }] });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('并发同 URL 只发一次请求（in-flight 去重）', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ n: 1 }));
    const [a, b] = await Promise.all([dedupedFetch('/api/y'), dedupedFetch('/api/y')]);
    expect(await a.json()).toEqual({ n: 1 });
    expect(await b.json()).toEqual({ n: 1 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(['POST', 'PUT', 'PATCH', 'DELETE'])('并发%s写操作各自发送、各自返回结果', async (method) => {
    let finish!: (response: Response) => void;
    fetchMock.mockReturnValueOnce(new Promise<Response>(resolve => { finish = resolve; }))
      .mockResolvedValueOnce(jsonResponse({ id: 2 }));
    const first = dedupedFetch('/api/tasks', { method, body: JSON.stringify({ title: '任务一' }) });
    const second = dedupedFetch('/api/tasks', { method, body: JSON.stringify({ title: '任务二' }) });
    finish(jsonResponse({ id: 1 }));
    const results = await Promise.all([first, second]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(await results[0].json()).toEqual({ id: 1 });
    expect(await results[1].json()).toEqual({ id: 2 });
  });

  it('相同内容的两个创建动作也不能被请求层静默合并', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ id: 1 })).mockResolvedValueOnce(jsonResponse({ id: 2 }));
    const requests = await Promise.all([
      dedupedFetch('/api/tasks', { method: 'POST', body: '{}' }),
      dedupedFetch('/api/tasks', { method: 'POST', body: '{}' }),
    ]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(await requests[1].json()).toEqual({ id: 2 });
  });

  it('HTTP错误不缓存，重试能请求服务端恢复后的结果', async () => {
    fetchMock.mockResolvedValueOnce(new Response('Unavailable', { status: 503 }))
      .mockResolvedValueOnce(jsonResponse({ tasks: [] }));
    expect((await dedupedFetch('/api/tasks')).status).toBe(503);
    expect((await dedupedFetch('/api/tasks')).status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
