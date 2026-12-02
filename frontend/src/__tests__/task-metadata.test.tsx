import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import TaskMetadataPanel from '../components/task/TaskMetadataPanel';

afterEach(() => vi.unstubAllGlobals());

const task = {
  id: 5,
  labels: [{ id: 1, name: 'bug', color: '#cc2233', description: '' }],
  properties: [{
    definition: { id: 10, name: '阶段说明', type: 'text', config: {}, archived: false },
    value: '待联调',
  }],
};

function apiMock() {
  const calls: { url: string; method: string; body?: any }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = (init?.method || 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url, method, body });
    const response = url === '/api/tasks/labels?task_id=5'
      ? { labels: [task.labels[0], { id: 2, name: '紧急', color: '#ee7722', description: '' }] }
      : url === '/api/auth/list'
        ? { users: [{ id: 'alice', name: 'Alice', role: 'user' }] }
      : url === '/api/agents'
        ? { agents: [{ id: 7, name: '分析 Agent', status: 'active' }] }
      : url === '/api/teams'
        ? { teams: [{ id: 21, name: '核心团队', status: 'active' }] }
      : url === '/api/tasks/labels' && method === 'POST'
        ? { label: { id: 3, name: body.name, color: body.color, description: '' } }
        : url === '/api/tasks/properties' && method === 'POST'
          ? { property: { id: 11, name: body.name, type: body.type, config: body.config || {}, archived: false } }
          : { ok: true };
    return { ok: true, status: method === 'POST' ? 201 : 200, json: async () => response } as Response;
  }));
  return calls;
}

describe('任务标签与类型化属性', () => {
  it('展示标签和属性值，并保存标签集合与文本属性', async () => {
    const calls = apiMock();
    const onUpdated = vi.fn();
    render(<TaskMetadataPanel task={{ ...task, revision: 7 } as any} canManageTask canManageCatalog={false} onUpdated={onUpdated} />);
    await screen.findByLabelText('选择标签 紧急');
    expect(screen.getAllByText('bug').length).toBeGreaterThan(0);
    expect(screen.getByDisplayValue('待联调')).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText('选择标签 紧急'));
    fireEvent.click(screen.getByRole('button', { name: '保存标签' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT' &&
      call.url === '/api/tasks/5/labels' && call.body?.label_ids?.join(',') === '1,2')).toBe(true));
    expect(calls.find((call) => call.url === '/api/tasks/5/labels' && call.method === 'PUT')?.body)
      .toMatchObject({ expected_revision: 7 });

    fireEvent.change(screen.getByLabelText('自定义属性 阶段说明'), { target: { value: '待验收' } });
    fireEvent.click(screen.getByRole('button', { name: '保存属性 阶段说明' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'PUT' &&
      call.url === '/api/tasks/5/properties/10' && call.body?.value === '待验收')).toBe(true));
    expect(calls.find((call) => call.url === '/api/tasks/5/properties/10')?.body)
      .toMatchObject({ expected_revision: 7 });
    expect(onUpdated).toHaveBeenCalled();
  });

  it('范围拥有者可在任务详情创建标签和自定义属性', async () => {
    const calls = apiMock();
    render(<TaskMetadataPanel task={{ id: 5, labels: [], properties: [] } as any}
      canManageTask canManageCatalog onUpdated={vi.fn()} />);
    await screen.findByText('标签与自定义属性');
    fireEvent.change(screen.getByLabelText('新标签名称'), { target: { value: '回归' } });
    fireEvent.click(screen.getByRole('button', { name: '创建标签' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST' &&
      call.url === '/api/tasks/labels' && call.body?.task_id === 5 && call.body?.name === '回归')).toBe(true));

    fireEvent.change(screen.getByLabelText('新属性名称'), { target: { value: '复测日期' } });
    fireEvent.change(screen.getByLabelText('新属性类型'), { target: { value: 'date' } });
    fireEvent.click(screen.getByRole('button', { name: '创建属性' }));
    await waitFor(() => expect(calls.some((call) => call.method === 'POST' &&
      call.url === '/api/tasks/properties' && call.body?.task_id === 5 &&
      call.body?.name === '复测日期' && call.body?.type === 'date')).toBe(true));
  });

  it('actor 与 multi_actor 属性使用成员、Agent、团队选择器并保存引用', async () => {
    const calls = apiMock();
    const actorTask = {
      id: 5, labels: [], properties: [
        { definition: { id: 20, name: '跟进人', type: 'actor', config: {}, archived: false }, value: 'member:alice' },
        { definition: { id: 21, name: '参与对象', type: 'multi_actor', config: {}, archived: false }, value: ['agent:7'] },
      ],
    };
    render(<TaskMetadataPanel task={actorTask as any} canManageTask canManageCatalog={false} onUpdated={vi.fn()} />);
    await screen.findByLabelText('选择属性 团队 核心团队');
    expect(screen.getByLabelText('自定义属性 跟进人')).toHaveValue('member:alice');
    expect(screen.getByLabelText('自定义属性 参与对象')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('自定义属性 跟进人'), { target: { value: 'team:21' } });
    fireEvent.click(screen.getByRole('button', { name: '保存属性 跟进人' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/5/properties/20' && call.body?.value === 'team:21')).toBe(true));

    fireEvent.click(screen.getByLabelText('选择属性 成员 Alice'));
    fireEvent.click(screen.getByRole('button', { name: '保存属性 参与对象' }));
    await waitFor(() => expect(calls.some((call) => call.url === '/api/tasks/5/properties/21' &&
      call.body?.value?.join(',') === 'agent:7,member:alice')).toBe(true));
    expect(screen.queryByPlaceholderText(/member:id|agent:id|team:id/)).not.toBeInTheDocument();
  });

  it('多成员属性达到 20 个引用上限时禁用未选成员', async () => {
    const selected = [...Array.from({ length: 19 }, (_, index) => `member:legacy-${index}`), 'agent:7'];
    apiMock();
    render(<TaskMetadataPanel task={{ id: 5, labels: [], properties: [{
      definition: { id: 22, name: '知会对象', type: 'multi_actor', config: {}, archived: false }, value: selected,
    }] } as any} canManageTask canManageCatalog={false} onUpdated={vi.fn()} />);
    expect(await screen.findByLabelText('选择属性 成员 Alice')).toBeDisabled();
    expect(screen.getByLabelText('选择属性 Agent 分析 Agent')).toBeChecked();
  });

  it('创建单选属性时可设置描述、选项名称和颜色', async () => {
    const calls = apiMock();
    render(<TaskMetadataPanel task={{ id: 5, labels: [], properties: [] } as any}
      canManageTask canManageCatalog onUpdated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('新属性名称'), { target: { value: '风险级别' } });
    fireEvent.change(screen.getByLabelText('新属性类型'), { target: { value: 'select' } });
    fireEvent.change(screen.getByLabelText('新属性描述'), { target: { value: '用于排序风险' } });
    fireEvent.change(screen.getByLabelText('新属性选项名称 1'), { target: { value: '高' } });
    fireEvent.change(screen.getByLabelText('新属性选项颜色 1'), { target: { value: '#cc2233' } });
    fireEvent.click(screen.getByRole('button', { name: '添加属性选项' }));
    fireEvent.change(screen.getByLabelText('新属性选项名称 2'), { target: { value: '低' } });
    fireEvent.click(screen.getByRole('button', { name: '创建属性' }));
    await waitFor(() => {
      const call = calls.find((item) => item.url === '/api/tasks/properties' && item.method === 'POST');
      expect(call?.body).toMatchObject({
        name: '风险级别', type: 'select', description: '用于排序风险',
        config: { options: [{ name: '高', color: '#cc2233' }, { name: '低', color: '#64748b' }] },
      });
      expect(call?.body.config.options.every((option: any) => !option.id)).toBe(true);
    });
  });

  it('编辑属性描述和选项时保留原有选项 ID，并支持改名、改色、添加和删除', async () => {
    const calls = apiMock();
    const propertyTask = {
      id: 5, labels: [], properties: [{
        definition: {
          id: 30, name: '环境', type: 'multi_select', description: '现有说明', archived: false,
          config: { options: [
            { id: '11111111-1111-4111-8111-111111111111', name: '生产', color: '#112233' },
            { id: '22222222-2222-4222-8222-222222222222', name: '预发', color: '#445566' },
          ] },
        }, value: ['11111111-1111-4111-8111-111111111111'],
      }],
    };
    render(<TaskMetadataPanel task={propertyTask as any} canManageTask canManageCatalog onUpdated={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: '编辑属性 环境' }));
    fireEvent.change(screen.getByLabelText('属性名称 环境'), { target: { value: '运行环境' } });
    fireEvent.change(screen.getByLabelText('属性描述 环境'), { target: { value: '发布环境标记' } });
    fireEvent.change(screen.getByLabelText('属性选项名称 环境 1'), { target: { value: '正式' } });
    fireEvent.change(screen.getByLabelText('属性选项颜色 环境 1'), { target: { value: '#abcdef' } });
    fireEvent.click(screen.getByRole('button', { name: '删除属性选项 环境 2' }));
    fireEvent.click(screen.getByRole('button', { name: '添加属性选项 环境' }));
    fireEvent.change(screen.getByLabelText('属性选项名称 环境 2'), { target: { value: '灰度' } });
    fireEvent.click(screen.getByRole('button', { name: '保存属性定义 环境' }));
    await waitFor(() => {
      const call = calls.find((item) => item.url === '/api/tasks/properties/30' && item.method === 'PATCH');
      expect(call?.body).toMatchObject({
        name: '运行环境', description: '发布环境标记',
        config: { options: [
          { id: '11111111-1111-4111-8111-111111111111', name: '正式', color: '#abcdef' },
          { name: '灰度', color: '#64748b' },
        ] },
      });
    });
  });

  it('归档的单选属性只显示历史值，不能编辑值或定义', async () => {
    apiMock();
    render(<TaskMetadataPanel task={{ id: 5, labels: [], properties: [{
      definition: { id: 40, name: '部署区域', type: 'select', archived: true,
        config: { options: [{ id: '33333333-3333-4333-8333-333333333333', name: '旧区域', color: '#334455' }] } },
      value: '33333333-3333-4333-8333-333333333333',
    }] } as any} canManageTask canManageCatalog onUpdated={vi.fn()} />);
    expect(await screen.findByText('旧区域')).toBeInTheDocument();
    expect(screen.getByText('已归档')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '保存属性 部署区域' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '编辑属性 部署区域' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('自定义属性 部署区域')).not.toBeInTheDocument();
  });
});
