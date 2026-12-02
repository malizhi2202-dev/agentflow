import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useProjects } from '../stores/projects';
import { invalidateCache, safeFetch } from '../utils/requestDedup';

const response = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });

describe('projects store cache coherence', () => {
  beforeEach(() => {
    invalidateCache();
    useProjects.setState({ projects: [], loading: false });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('creates a project then reads the new server list instead of cached empty data', async () => {
    const created = { id: 8, name: '新项目', owner_id: 'alice', status: 'pending' };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ projects: [] }))
      .mockResolvedValueOnce(response(created))
      .mockResolvedValueOnce(response({ projects: [created] }));
    vi.stubGlobal('fetch', fetchMock);

    await safeFetch('/api/projects');
    expect(await useProjects.getState().createProject({ name: '新项目' })).toEqual(created);
    await useProjects.getState().fetchProjects();

    expect(useProjects.getState().projects).toEqual([created]);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it('preserves the server validation reason when project creation fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: '本地目录执行器未连接' }), {
        status: 400, headers: { 'Content-Type': 'application/json' },
      }),
    ));

    await expect(useProjects.getState().createProject({
      name: '本地项目', code_resource: { type: 'local_directory' },
    })).rejects.toThrow('本地目录执行器未连接');
  });
});
