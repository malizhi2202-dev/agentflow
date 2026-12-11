import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import Runtimes from '../pages/Runtimes';
import RuntimeLocalSkillsPanel from '../components/runtime/RuntimeLocalSkillsPanel';
import { useAuth } from '../stores/auth';
import { invalidateCache } from '../utils/requestDedup';

afterEach(() => {
  cleanup(); vi.unstubAllGlobals(); invalidateCache(); useAuth.setState({ isAdmin: true });
});

describe('运行时本地 Skill 导入', () => {
  it('在选定运行时扫描并把选中的本机技能导入个人技能库', async () => {
    const calls: Array<{ url: string; method: string; body?: any }> = [];
    const skill = { key: 'codex:provider:review', name: 'Code review',
      description: 'Review changes', source_path: '~/.codex/skills/review', provider: 'codex', file_count: 2 };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ url, method, body });
      const routes: Record<string, any> = {
        'GET /api/runtimes': { runtimes: [{ id: 1, machine_id: 'ws', machine_name: 'ws', cli: 'codex',
          protocol_family: 'exec', version: '1', models: [], models_error: '', capabilities: [],
          status: 'online', last_seen: new Date().toISOString(), visibility: 'private', bound_agents: 0,
          mine: true, executor_id: 'exec-1' }] },
        'GET /api/runtimes/executors': { executors: [] },
        'GET /api/runtime/summary': { sessions: 0, total_output_tokens: 0 },
        'GET /api/runtime/stats': { total: 0 },
        'GET /api/runtime/sessions': { sessions: [] },
        'POST /api/runtimes/1/local-skills': { id: 'scan-1', runtime_id: 1, kind: 'discover',
          status: 'completed', supported: true, skills: [skill] },
        'POST /api/runtimes/1/local-skills/import': { id: 'import-1', runtime_id: 1, kind: 'import',
          status: 'completed', tool_id: 72 },
      };
      const result = routes[`${method} ${url}`] || { detail: `missing route ${method} ${url}` };
      const response: any = { ok: !result.detail, status: result.detail ? 404 : 200,
        headers: new Map(), json: async () => result, text: async () => JSON.stringify(result) };
      response.clone = () => response;
      return response as Response;
    });
    vi.stubGlobal('fetch', fetchMock);
    useAuth.setState({ isAdmin: false }); invalidateCache();
    render(<Runtimes />);

    fireEvent.click(await screen.findByRole('button', { name: '扫描ws codex本机技能' }));
    fireEvent.click(await screen.findByRole('button', { name: '扫描本机技能' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST'
      && call.url.endsWith('/api/runtimes/1/local-skills'))).toBe(true));
    expect(await screen.findByText('Code review')).toBeInTheDocument();
    expect(screen.getByText(/~\/\.codex\/skills\/review/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '导入到我的技能' }));
    expect(await screen.findByText(/已导入「Code review」，技能库 ID 72/)).toBeInTheDocument();
    expect(calls.find((call) => call.url === '/api/runtimes/1/local-skills/import')?.body)
      .toEqual({ skill_key: 'codex:provider:review', name: '', action: 'create' });
    expect(screen.getByRole('dialog', { name: '运行时本地技能' })).toBeInTheDocument();
  });

  it('同名技能冲突时可选择覆盖自己的旧技能', async () => {
    let importCount = 0;
    const importBodies: any[] = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const method = (init?.method || 'GET').toUpperCase();
      const key = `${method} ${url}`;
      let body: any = {};
      if (key === 'GET /api/runtimes') body = { runtimes: [{ id: 1, machine_id: 'ws', machine_name: 'ws',
        cli: 'codex', protocol_family: 'exec', version: '1', models: [], models_error: '', capabilities: [],
        status: 'online', last_seen: new Date().toISOString(), visibility: 'private', bound_agents: 0,
        mine: true, executor_id: 'exec-1' }] };
      else if (key === 'GET /api/runtimes/executors') body = { executors: [] };
      else if (key === 'POST /api/runtimes/1/local-skills') body = { id: 'scan-2', status: 'completed',
        supported: true, skills: [{ key: 'codex:provider:review', name: 'Review', source_path: '~/.codex/skills/review',
          provider: 'codex', file_count: 1 }] };
      else if (key === 'POST /api/runtimes/1/local-skills/import') {
        const requestBody = JSON.parse(String(init?.body));
        importBodies.push(requestBody); importCount += 1;
        body = importCount === 1
          ? { id: 'import-conflict', status: 'conflict', existing_tool_id: 72 }
          : { id: 'import-overwrite', status: 'completed', tool_id: 72 };
      } else body = { sessions: [] };
      const response: any = { ok: true, status: 200, headers: new Map(), json: async () => body,
        text: async () => JSON.stringify(body) };
      response.clone = () => response;
      return response as Response;
    });
    vi.stubGlobal('fetch', fetchMock);
    useAuth.setState({ isAdmin: false }); invalidateCache(); render(<Runtimes />);
    fireEvent.click(await screen.findByRole('button', { name: '扫描ws codex本机技能' }));
    fireEvent.click(await screen.findByRole('button', { name: '扫描本机技能' }));
    fireEvent.click(await screen.findByRole('button', { name: '导入到我的技能' }));
    const overwrite = await screen.findByRole('button', { name: '覆盖我的已有技能' });
    fireEvent.click(overwrite);
    expect(await screen.findByText(/已更新「Review」，技能库 ID 72/)).toBeInTheDocument();
    expect(importBodies[1]).toEqual({ skill_key: 'codex:provider:review', name: 'Review',
      action: 'overwrite', target_tool_id: 72 });
  });
});

describe('自动技能目录快照', () => {
  it.each([
    ['never_scanned', undefined, [], '尚未扫描，等待本机执行器上报或手动扫描。'],
    ['failed', true, [], 'fixture scan failed'],
    ['completed', true, [], '此运行时没有发现可导入的技能。'],
    ['completed', false, [], '此运行时暂不支持本机技能扫描。'],
    ['completed', true, [{ key:'codex:k',name:'Snapshot skill',provider:'codex',source_path:'~/.codex/skills/k',file_count:1 }], 'Snapshot skill'],
  ])('%s supported=%s 展示真实快照且不触发导入', async (status, supported, skills, expected) => {
    const fetchMock=vi.fn(async () => ({ok:true,json:async()=>({status,supported,skills,error:'fixture scan failed'})}) as Response);
    vi.stubGlobal('fetch',fetchMock);
    render(<RuntimeLocalSkillsPanel runtime={{id:1,cli:'codex',machine_id:'host'} as any} onClose={()=>{}} />);
    expect(await screen.findByText(String(expected))).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledWith('/api/runtimes/1/local-skills');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
