import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import BoardFilters, { EMPTY_FILTERS } from '../components/task/BoardFilters';
import TaskCard from '../components/task/TaskCard';
import { useCollab } from '../stores/collab';
import { invalidateCache } from '../utils/requestDedup';

beforeEach(() => {
  invalidateCache();
  vi.restoreAllMocks();
});

describe('task priority contract', () => {
  it('sends canonical priorityLevel as priority_level and preserves legacy priority aliases', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      void input;
      return {
        ok: true,
        status: 200,
        json: async () => ({ tasks: [], total: 0, limit: 25, offset: 0 }),
        text: async () => '',
        clone() { return this; },
      } as Response;
    });
    vi.stubGlobal('fetch', fetchMock);

    await useCollab.getState().fetchTasksPage({ priorityLevel: 'urgent' });
    await useCollab.getState().fetchTasksPage({ priority: 'high' });
    await useCollab.getState().fetchTasks({ priorityLevel: 'none' });
    await useCollab.getState().fetchTasksPage({ scheduled: true, sort: 'start_date' } as any);

    const urls = fetchMock.mock.calls.map(([input]) => String(input));
    expect(urls[0]).toContain('priority_level=urgent');
    expect(urls[0]).not.toContain('priority=');
    expect(urls[1]).toContain('priority=high');
    expect(urls[1]).not.toContain('priority_level=');
    expect(urls[2]).toContain('priority_level=none');
    expect(urls[3]).toContain('scheduled=true');
    expect(urls[3]).toContain('sort=start_date');
  });

  it('offers the Mutica scheduled filter and start-date sort control', async () => {
    const onChange = vi.fn();
    render(<BoardFilters value={EMPTY_FILTERS} onChange={onChange} total={0} view="list" />);
    fireEvent.click(await screen.findByLabelText('只看已排期'));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ scheduled: true }));
    const sort = screen.getByLabelText('排序字段') as HTMLSelectElement;
    expect([...sort.options].some((option) => option.value === 'start_date')).toBe(true);
    fireEvent.change(sort, { target: { value: 'start_date' } });
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ sort: 'start_date' }));
  });

  it('offers the five canonical levels, uses exact facet counts, and keeps legacy saved selections visible', async () => {
    const calls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      const body = url.startsWith('/api/tasks/facets')
        ? { facets: { priority_level: [
          { value: 'urgent', count: 1 }, { value: 'high', count: 2 },
          { value: 'medium', count: 3 }, { value: 'low', count: 4 }, { value: 'none', count: 5 },
        ], priority: [{ value: 'high', count: 9 }] } }
        : url === '/api/tasks/views' ? { views: [] }
          : url === '/api/tasks/properties' ? { properties: [] }
            : url === '/api/tasks/labels' ? { labels: [] }
              : {};
      return { ok: true, status: 200, json: async () => body } as Response;
    }));
    const onChange = vi.fn();
    const oldView = { ...EMPTY_FILTERS, priority: 'high' as const };
    const { rerender } = render(<BoardFilters value={oldView} onChange={onChange}
      total={0} view="board" />);

    fireEvent.click(await screen.findByLabelText('按优先级筛选'));
    expect(screen.getByLabelText('筛选优先级 紧急')).toBeInTheDocument();
    expect(screen.getByLabelText('筛选优先级 高')).toBeInTheDocument();
    expect(screen.getByLabelText('筛选优先级 普通')).toBeInTheDocument();
    expect(screen.getByLabelText('筛选优先级 低')).toBeInTheDocument();
    expect(screen.getByLabelText('筛选优先级 无优先级')).toBeInTheDocument();
    expect(screen.getByLabelText('筛选优先级 旧视图优先级')).toBeChecked();
    await waitFor(() => expect(calls.some((url) => url.startsWith('/api/tasks/facets?')
      && new URL(url, 'http://localhost').searchParams.get('priority') === 'high'
      && !new URL(url, 'http://localhost').searchParams.has('priority_level')))
      .toBe(true));

    fireEvent.click(screen.getByLabelText('筛选优先级 紧急'));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({
      priority: '', priorityLevel: '', priorities: ['urgent'],
    }));

    rerender(<BoardFilters value={{ ...EMPTY_FILTERS, priorityLevel: 'urgent' }}
      onChange={onChange} total={0} view="board" />);
    await waitFor(() => expect(calls.some((url) => url.startsWith('/api/tasks/facets?')
      && new URL(url, 'http://localhost').searchParams.get('priority_level') === 'urgent'))
      .toBe(true));
  });

  it('shows the canonical level when available and derives a legacy label from numeric priority otherwise', () => {
    const task = {
      id: 1, title: 'urgent task', description: '', project_id: null, status: 'todo' as const,
      triage_state: 'triaged' as const, assignee_kind: null, assignee_id: null, priority: 10,
      priority_level: 'urgent' as const, due_date: null, squad_id: null, is_leader_task: false,
      evidence: [], evidence_warned: false, originator_id: 'alice', accountable_id: 'alice',
      parent_id: null, created_at: '', updated_at: '',
    };
    const { rerender } = render(<TaskCard task={task} />);

    expect(screen.getByLabelText('任务 urgent task').querySelector('.priority-chip'))
      .toHaveTextContent('紧急');
    expect(screen.getByLabelText('任务 urgent task').querySelector('.priority-chip'))
      .toHaveClass('priority-urgent');

    rerender(<TaskCard task={{ ...task, priority: 80, priority_level: undefined } as any} />);
    expect(screen.getByLabelText('任务 urgent task').querySelector('.priority-chip'))
      .toHaveTextContent('高');
  });
});
