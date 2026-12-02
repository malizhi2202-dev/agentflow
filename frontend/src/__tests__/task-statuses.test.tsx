import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import TaskStatuses from '../pages/TaskStatuses';
import { taskStatusAllowsDispatch, useTaskStatusCatalog } from '../stores/taskStatusCatalog';
import { invalidateCache } from '../utils/requestDedup';

const builtins = [
  ['backlog', '待开始', 'unstarted'], ['todo', '待做', 'unstarted'],
  ['in_progress', '进行中', 'started'], ['in_review', '待验收', 'started'],
  ['blocked', '阻塞', 'started'], ['done', '已完成', 'done'],
  ['cancelled', '已取消', 'closed'],
].map(([key, name, category], position) => ({
  key, name, category, description: '', color: '#64748b', icon: null,
  is_system: true, position,
}));

function response(data: unknown, status = 200) {
  const result: any = {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
    clone: () => result,
  };
  return result as Response;
}

afterEach(() => {
  vi.unstubAllGlobals();
  invalidateCache();
});

describe('工作区任务状态目录', () => {
  it('只允许目录中的已受理非终态派发，未知状态默认停车', () => {
    const previous = useTaskStatusCatalog.getState().statuses;
    try {
      useTaskStatusCatalog.setState({ statuses: [
        ...builtins as typeof previous,
        { key: 'custom_done', name: '自定义完成', category: 'done', description: '', color: '#000',
          icon: null, is_system: false, position: 7 },
        { key: 'custom_active', name: '自定义处理中', category: 'started', description: '', color: '#000',
          icon: null, is_system: false, position: 8 },
      ] });
      expect(taskStatusAllowsDispatch('backlog')).toBe(false);
      expect(taskStatusAllowsDispatch('todo')).toBe(true);
      expect(taskStatusAllowsDispatch('blocked')).toBe(true);
      expect(taskStatusAllowsDispatch('done')).toBe(false);
      expect(taskStatusAllowsDispatch('custom_done')).toBe(false);
      expect(taskStatusAllowsDispatch('custom_active')).toBe(true);
      expect(taskStatusAllowsDispatch('unknown_custom_status')).toBe(false);
    } finally {
      useTaskStatusCatalog.setState({ statuses: previous });
    }
  });

  it('普通成员可查看七个内置状态，但没有管理表单', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response({ statuses: builtins })));
    render(<TaskStatuses canManage={false} />);

    expect(await screen.findByText('个可用状态')).toBeInTheDocument();
    expect(screen.getByText('流转步骤')).toBeInTheDocument();
    expect(screen.queryByText('添加自定义状态')).not.toBeInTheDocument();
  });

  it('管理员可以创建自定义状态并刷新目录', async () => {
    let statuses = [...builtins];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        const body = JSON.parse(String(init.body));
        const created = { ...body, key: body.key || 'started_2', description: '', icon: null,
          is_system: false, position: 7 };
        statuses = [...statuses, created];
        return response({ status: created }, 201);
      }
      return response({ statuses });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<TaskStatuses canManage />);

    fireEvent.change(await screen.findByPlaceholderText('例如：待验收'), { target: { value: '待验收' } });
    fireEvent.click(screen.getByRole('button', { name: '添加状态' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/task-statuses', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ key: '', name: '待验收', category: 'started', color: '#7c3aed' }),
    })));
    expect(await screen.findByText('started_2')).toBeInTheDocument();
  });
});
