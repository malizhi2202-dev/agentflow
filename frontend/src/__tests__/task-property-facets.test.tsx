import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';

import BoardFilters, { EMPTY_FILTERS, type BoardFiltersState } from '../components/task/BoardFilters';

const properties = [
  { id: 1, name: 'Summary', type: 'text', config: {} },
  { id: 2, name: 'Link', type: 'url', config: {} },
  { id: 3, name: 'Points', type: 'number', config: {} },
  { id: 4, name: 'Target date', type: 'date', config: {} },
  { id: 5, name: 'Stage', type: 'select', config: { options: [{ id: 'ready', name: 'Ready' }] } },
  { id: 6, name: 'Tags', type: 'multi_select', config: { options: [{ id: 'blocked', name: 'Blocked' }] } },
  { id: 7, name: 'Verified', type: 'checkbox', config: {} },
  { id: 8, name: 'Owner', type: 'actor', config: {} },
  { id: 9, name: 'Reviewers', type: 'multi_actor', config: {} },
];

const facets = {
  property: [
    { property_id: 5, values: [{ value: 'ready', count: 3 }, { value: null, value_state: 'unset', count: 2 }] },
    { property_id: 6, values: [{ value: 'blocked', count: 4 }, { value: null, value_state: 'unset', count: 1 }] },
    { property_id: 7, values: [{ value: true, count: 5 }, { value: false, count: 6 }, { value: null, value_state: 'unset', count: 7 }] },
    { property_id: 8, values: [{ value: 'member:u1', count: 8 }, { value: null, value_state: 'unset', count: 9 }] },
    { property_id: 9, values: [{ value: 'agent:12', count: 10 }, { value: null, value_state: 'unset', count: 11 }] },
  ],
};

const jsonResponse = (body: unknown) => ({
  ok: true,
  status: 200,
  json: async () => body,
} as Response);

beforeEach(() => {
  vi.restoreAllMocks();
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === '/api/tasks/properties') return jsonResponse({ properties });
    if (url === '/api/tasks/views') return jsonResponse({ views: [] });
    if (url === '/api/tasks/labels') return jsonResponse({ labels: [] });
    if (url.startsWith('/api/tasks/facets?')) return jsonResponse({ facets });
    return jsonResponse({});
  }));
});

describe('task custom-property filters', () => {
  it('retries facet counts when metadata scopes changed during the request', async () => {
    let facetRequests = 0;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === '/api/tasks/properties') return jsonResponse({ properties });
      if (url === '/api/tasks/views') return jsonResponse({ views: [] });
      if (url.startsWith('/api/tasks/facets?')) {
        facetRequests += 1;
        if (facetRequests === 1) return {
          ok: false, status: 404, json: async () => ({ detail: '元数据范围已变化，请刷新' }),
        } as Response;
        return jsonResponse({ facets: { status: [{ value: 'todo', count: 4 }] } });
      }
      return jsonResponse({});
    }));

    render(<BoardFilters value={EMPTY_FILTERS} onChange={vi.fn()} total={0} view="board" />);
    await screen.findByLabelText('按状态筛选');
    await waitFor(() => expect(facetRequests).toBe(2));
    // 状态筛选已从单选 <select> 改为 <details> 折叠多选，选项是带计数的复选框，
    // 不再是 role="option"；断言按当前 UI 形态取复选框。
    await waitFor(() => expect(screen.getByLabelText('筛选状态 待做').closest('label')).toHaveTextContent('待做 (4)'));
  });

  it('offers each scalar type its supported comparison operators', async () => {
    render(<BoardFilters value={EMPTY_FILTERS} onChange={vi.fn()} total={0} view="board" />);
    const propertyPicker = await screen.findByLabelText('筛选自定义属性');

    const operatorCases = [
      ['1', ['is', 'contains']],
      ['2', ['is', 'contains']],
      ['3', ['is', 'gt', 'gte', 'lt', 'lte']],
      ['4', ['is', 'before', 'after']],
    ] as const;

    for (const [id, expectedOperators] of operatorCases) {
      fireEvent.change(propertyPicker, { target: { value: id } });
      const operators = await screen.findByLabelText('属性比较方式');
      expect(Array.from((operators as HTMLSelectElement).options, (option) => option.value)).toEqual(expectedOperators);
    }
  });

  it('shows option, actor, checkbox, and unset counts from the property facets', async () => {
    render(<BoardFilters value={EMPTY_FILTERS} onChange={vi.fn()} total={0} view="board"
      directory={{
        users: [{ id: 'u1', name: 'Alice' }],
        agents: [{ id: 12, name: 'Reviewer' }],
        teams: [],
      }} />);
    const propertyPicker = await screen.findByLabelText('筛选自定义属性');

    fireEvent.change(propertyPicker, { target: { value: '5' } });
    let valuePicker = await screen.findByLabelText('属性筛选值');
    expect(await within(valuePicker).findByRole('option', { name: 'Ready (3)' })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText('包含属性未设置').parentElement).toHaveTextContent('未设置 (2)'));

    fireEvent.change(propertyPicker, { target: { value: '6' } });
    valuePicker = await screen.findByLabelText('属性筛选值');
    expect(within(valuePicker).getByRole('option', { name: 'Blocked (4)' })).toBeInTheDocument();
    expect(screen.getByLabelText('包含属性未设置').parentElement).toHaveTextContent('未设置 (1)');

    fireEvent.change(propertyPicker, { target: { value: '7' } });
    valuePicker = await screen.findByLabelText('属性筛选值');
    expect(within(valuePicker).getByRole('option', { name: '是 (5)' })).toBeInTheDocument();
    expect(within(valuePicker).getByRole('option', { name: '否 (6)' })).toBeInTheDocument();
    expect(screen.getByLabelText('包含属性未设置').parentElement).toHaveTextContent('未设置 (7)');

    fireEvent.change(propertyPicker, { target: { value: '8' } });
    valuePicker = await screen.findByLabelText('属性筛选值');
    expect(within(valuePicker).getByRole('option', { name: '成员 · Alice (8)' })).toBeInTheDocument();
    expect(screen.getByLabelText('包含属性未设置').parentElement).toHaveTextContent('未设置 (9)');

    fireEvent.change(propertyPicker, { target: { value: '9' } });
    valuePicker = await screen.findByLabelText('属性筛选值');
    expect(within(valuePicker).getByRole('option', { name: 'Agent · Reviewer (10)' })).toBeInTheDocument();
    expect(screen.getByLabelText('包含属性未设置').parentElement).toHaveTextContent('未设置 (11)');
  });

  it('restores a property filter selection when reopening that property in the picker', async () => {
    const onChange = vi.fn();
    const filter = {
      ...EMPTY_FILTERS,
      propertyFilters: { '3': [{ op: 'gte' as const, value: '3.5' }, '__none__'], '5': ['ready', '__none__'] },
    };
    render(<BoardFilters value={filter} onChange={onChange} total={0} view="board" />);
    const propertyPicker = await screen.findByLabelText('筛选自定义属性');

    fireEvent.change(propertyPicker, { target: { value: '5' } });
    const valuePicker = await screen.findByLabelText('属性筛选值') as HTMLSelectElement;
    expect(Array.from(valuePicker.selectedOptions, (option) => option.value)).toEqual(['ready']);
    expect(screen.getByLabelText('包含属性未设置')).toBeChecked();

    fireEvent.change(propertyPicker, { target: { value: '3' } });
    expect(await screen.findByLabelText('属性比较方式')).toHaveValue('gte');
    expect(screen.getByLabelText('属性筛选值')).toHaveValue(3.5);
    expect(screen.getByLabelText('属性筛选值')).toHaveAttribute('step', 'any');
    expect(screen.getByLabelText('包含属性未设置')).toBeChecked();
  });

  it('clearing the active property filter also clears its editor draft', async () => {
    const initial = {
      ...EMPTY_FILTERS,
      propertyFilters: { '1': [{ op: 'contains' as const, value: 'incident' }] },
    };
    const ControlledFilters = () => {
      const [value, setValue] = useState<BoardFiltersState>(initial);
      return <BoardFilters value={value} onChange={setValue} total={0} view="board" />;
    };
    render(<ControlledFilters />);
    fireEvent.change(await screen.findByLabelText('筛选自定义属性'), { target: { value: '1' } });

    expect(await screen.findByLabelText('属性筛选值')).toHaveValue('incident');
    fireEvent.click(screen.getByRole('button', { name: '清除属性过滤：Summary' }));

    await waitFor(() => expect(screen.queryByRole('button', { name: '清除属性过滤：Summary' })).not.toBeInTheDocument());
    expect(screen.getByLabelText('属性筛选值')).toHaveValue('');
    expect(screen.getByRole('button', { name: '应用属性筛选' })).toBeDisabled();
  });

  it('serializes scalar operators using the shared task-property filter shape', async () => {
    const onChange = vi.fn();
    render(<BoardFilters value={EMPTY_FILTERS} onChange={onChange} total={0} view="board" />);
    const propertyPicker = await screen.findByLabelText('筛选自定义属性');

    fireEvent.change(propertyPicker, { target: { value: '1' } });
    fireEvent.change(await screen.findByLabelText('属性比较方式'), { target: { value: 'contains' } });
    fireEvent.change(screen.getByLabelText('属性筛选值'), { target: { value: 'incident' } });
    fireEvent.click(screen.getByRole('button', { name: '应用属性筛选' }));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      propertyFilters: { '1': [{ op: 'contains', value: 'incident' }] },
    }));

    fireEvent.change(propertyPicker, { target: { value: '3' } });
    fireEvent.change(await screen.findByLabelText('属性比较方式'), { target: { value: 'gte' } });
    fireEvent.change(screen.getByLabelText('属性筛选值'), { target: { value: '3.5' } });
    fireEvent.click(screen.getByRole('button', { name: '应用属性筛选' }));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      propertyFilters: { '3': [{ op: 'gte', value: '3.5' }] },
    }));

    fireEvent.change(propertyPicker, { target: { value: '4' } });
    fireEvent.change(await screen.findByLabelText('属性比较方式'), { target: { value: 'before' } });
    fireEvent.change(screen.getByLabelText('属性筛选值'), { target: { value: '2026-12-01' } });
    fireEvent.click(screen.getByRole('button', { name: '应用属性筛选' }));
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      propertyFilters: { '4': [{ op: 'before', value: '2026-12-01' }] },
    })));
  });

  it('does not treat the reserved no-value token as a scalar literal', async () => {
    const onChange = vi.fn();
    render(<BoardFilters value={EMPTY_FILTERS} onChange={onChange} total={0} view="board" />);
    fireEvent.change(await screen.findByLabelText('筛选自定义属性'), { target: { value: '1' } });
    fireEvent.change(await screen.findByLabelText('属性筛选值'), { target: { value: '__none__' } });

    expect(screen.getByRole('button', { name: '应用属性筛选' })).toBeDisabled();
    expect(onChange).not.toHaveBeenCalled();
  });
});
