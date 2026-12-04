import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import ProjectManager from '../pages/ProjectManager';

const spies = vi.hoisted(() => ({ fetchProjects: vi.fn(), fetchAgents: vi.fn(), createProject: vi.fn() }));

vi.mock('../stores/projects', () => ({
  useProjects: () => ({
    projects: [{ id: 1, name: '本地未匹配项目', requirement_raw: '', parsed_summary: '', owner_id: 'alice', updated_at: '' }],
    loading: false, fetchProjects: spies.fetchProjects, createProject: spies.createProject, deleteProject: vi.fn(),
  }),
}));
vi.mock('../stores/agents', () => ({ useAgents: () => ({ agents: [], fetchAgents: spies.fetchAgents }) }));

function project(id: number, name: string) {
  return { id, name, requirement_raw: '', parsed_summary: '', owner_id: 'alice', updated_at: '2026-11-21' };
}

afterEach(() => {
  vi.unstubAllGlobals();
  spies.fetchProjects.mockClear();
  spies.fetchAgents.mockClear();
  spies.createProject.mockReset();
});

describe('ProjectManager server search', () => {
  it('项目创建和更新事件到达后会重新读取项目列表', async () => {
    const listeners = new Map<string, EventListener>();
    const source = {
      addEventListener: vi.fn((type: string, listener: EventListener) => listeners.set(type, listener)),
      close: vi.fn(),
    };
    const EventSourceMock = vi.fn(() => source) as any;
    vi.stubGlobal('EventSource', EventSourceMock);
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      if (String(input) === '/api/watch/cursor') return { ok: true, json: async () => ({ cursor: 20 }) };
      return { ok: true, json: async () => ({ users: [], teams: [], runtimes: [], executors: [] }) };
    }));

    render(<ProjectManager />);

    await waitFor(() => expect(EventSourceMock).toHaveBeenCalledWith('/api/watch?since=20&max_polls=600'));
    expect(spies.fetchProjects).toHaveBeenCalledTimes(2); // Initial page load plus cursor-established snapshot.
    await act(async () => {
      listeners.get('project:updated')?.({ data: '{"project_id":17}', lastEventId: '21' } as MessageEvent);
    });
    expect(spies.fetchProjects).toHaveBeenCalledTimes(3);
    await act(async () => {
      listeners.get('project:created')?.({ data: '{"project_id":18}', lastEventId: '22' } as MessageEvent);
    });
    expect(spies.fetchProjects).toHaveBeenCalledTimes(4);
  });

  it('can create a project with a Git repository and stays on the project list', async () => {
    spies.createProject.mockResolvedValue({ id: 12, name: '带仓库项目' });
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ users: [], teams: [], runtimes: [], executors: [] }) })));
    const onSelect = vi.fn();
    render(<ProjectManager onSelect={onSelect} />);
    fireEvent.click(screen.getByRole('button', { name: '创建项目' }));
    fireEvent.change(screen.getByLabelText('项目名称'), { target: { value: '带仓库项目' } });
    fireEvent.change(screen.getByLabelText('创建时关联代码资源'), { target: { value: 'github_repo' } });
    fireEvent.change(screen.getByLabelText('创建项目仓库 URL'), { target: { value: 'https://github.com/example/repo.git' } });
    await act(async () => {
      fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /^创建项目$/ }));
    });
    await waitFor(() => expect(spies.createProject).toHaveBeenCalledWith(expect.objectContaining({
      name: '带仓库项目',
      code_resource: { type: 'github_repo', url: 'https://github.com/example/repo.git', ref: '', default_branch_hint: '' },
    })));
    expect(onSelect).not.toHaveBeenCalled();
  });

  it('can create a project with a local directory on an online executor', async () => {
    spies.createProject.mockResolvedValue({ id: 13, name: '本地目录项目' });
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/runtimes/executors') return { ok: true, json: async () => ({ executors: [{ id: 'exec-1', name: '开发机' }] }) };
      if (url === '/api/runtimes') return { ok: true, json: async () => ({ runtimes: [{ executor_id: 'exec-1', status: 'online', task_execution_ready: true, capabilities: ['local_directory_v1'] }] }) };
      return { ok: true, json: async () => ({ users: [], teams: [] }) };
    }));
    render(<ProjectManager />);
    fireEvent.click(screen.getByRole('button', { name: '创建项目' }));
    fireEvent.change(screen.getByLabelText('项目名称'), { target: { value: '本地目录项目' } });
    fireEvent.change(screen.getByLabelText('创建时关联代码资源'), { target: { value: 'local_directory' } });
    await screen.findByRole('option', { name: '开发机' });
    fireEvent.change(screen.getByLabelText('创建项目本地目录执行器'), { target: { value: 'exec-1' } });
    fireEvent.change(screen.getByLabelText('创建项目本地目录路径'), { target: { value: '/home/alice/project' } });
    await act(async () => {
      fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /^创建项目$/ }));
    });
    await waitFor(() => expect(spies.createProject).toHaveBeenCalledWith(expect.objectContaining({
      name: '本地目录项目',
      code_resource: { type: 'local_directory', executor_id: 'exec-1', local_path: '/home/alice/project', execution_mode: 'in_place' },
    })));
  });

  it('shows the backend reason when project creation with a code resource fails', async () => {
    spies.createProject.mockRejectedValue(new Error('仓库地址只支持 https、ssh 或 git URL'));
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ users: [], teams: [], runtimes: [], executors: [] }) })));
    render(<ProjectManager />);
    fireEvent.click(screen.getByRole('button', { name: '创建项目' }));
    fireEvent.change(screen.getByLabelText('项目名称'), { target: { value: '本地目录项目' } });
    fireEvent.change(screen.getByLabelText('创建时关联代码资源'), { target: { value: 'github_repo' } });
    fireEvent.change(screen.getByLabelText('创建项目仓库 URL'), { target: { value: 'https://github.com/example/repo.git' } });
    await act(async () => {
      fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /^创建项目$/ }));
    });
    expect(await screen.findByRole('alert')).toHaveTextContent('仓库地址只支持 https、ssh 或 git URL');
  });

  it('提交中的连续点击只创建一个项目', async () => {
    let finish!: (value: unknown) => void;
    spies.createProject.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ users: [], teams: [], runtimes: [], executors: [] }) })));
    render(<ProjectManager />);
    fireEvent.click(screen.getByRole('button', { name: '创建项目' }));
    fireEvent.change(screen.getByLabelText('项目名称'), { target: { value: '只创建一次' } });
    const submit = within(screen.getByRole('dialog')).getByRole('button', { name: /^创建项目$/ });
    fireEvent.click(submit);
    fireEvent.click(submit);
    expect(spies.createProject).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: '创建中…' })).toBeDisabled();
    await act(async () => { finish({ id: 14, name: '只创建一次' }); });
  });

  it('uses the project search API and displays its results instead of filtering only loaded rows', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith('/api/projects/search?')) {
        return { ok: true, json: async () => ({ projects: [{
          ...project(9, '服务端命中项目'), match_source: 'description', matched_snippet: '项目说明中的命中片段',
        }] }) };
      }
      return { ok: true, json: async () => ({ users: [], teams: [] }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectManager />);

    fireEvent.change(screen.getByRole('textbox', { name: '搜索项目' }), { target: { value: '服务端关键词' } });

    expect(await screen.findByRole('button', { name: '服务端命中项目' })).toBeInTheDocument();
    expect(screen.getByText('命中说明')).toBeInTheDocument();
    expect(screen.getByText('项目说明中的命中片段')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '本地未匹配项目' })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/^\/api\/projects\/search\?q=.+&limit=21&offset=0/));
  });

  it('requests the next server page using a lookahead row to determine whether another page exists', async () => {
    const firstPage = Array.from({ length: 21 }, (_, index) => project(index + 1, `结果 ${index + 1}`));
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith('/api/projects/search?')) {
        const offset = Number(new URL(url, window.location.origin).searchParams.get('offset'));
        return { ok: true, json: async () => ({ projects: offset === 0 ? firstPage : [project(21, '下一页结果')] }) };
      }
      return { ok: true, json: async () => ({ users: [], teams: [] }) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectManager />);
    fireEvent.change(screen.getByRole('textbox', { name: '搜索项目' }), { target: { value: '结果' } });

    expect(await screen.findByRole('button', { name: '结果 1' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '结果 21' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    expect(await screen.findByRole('button', { name: '下一页结果' })).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringMatching(/\/api\/projects\/search\?.*offset=20/),
    ));
  });
});
