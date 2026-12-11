import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import TraceExplorer from '../components/TraceExplorer';
import { safeFetch } from '../utils/requestDedup';
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn() }));

describe('trace explorer', () => {
  beforeEach(() => { vi.mocked(safeFetch).mockReset(); });
  it('labels project-only calls without inventing a conversation and marks requested models', async () => {
    vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ok:true,status:200,data:
      url.includes('/traces/project-only') ? {trace_id:'project-only',total:1,nodes:[{
        id:3,name:'project_inference',span_type:'model_call',status:'ok',duration_ms:10,
        project_id:8,usage:{model_name:'configured-model',model_source:'requested',total_tokens:5}}]}
      : {total:1,items:[{trace_id:'project-only',task_ids:[],agent_ids:[],project_ids:[8],conversation_ids:[],span_count:1}]}}));
    render(<TraceExplorer hideFilters />);
    const item=await screen.findByRole('button',{name:'查看调用链 project-only'});
    expect(item.textContent).toContain('项目 #8 调用');
    fireEvent.click(item);
    expect(await screen.findByText('请求配置（非运行时确认）')).toBeTruthy();
  });
  it('loads the original task, expands unknown usage, and follows server pagination', async () => {
    vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ ok: true, status: 200, data:
      url.includes('/traces/abc') ? { trace_id: 'abc', total: 1, nodes: [{ id: 1, name: 'model_call', span_type: 'model_call', status: 'ok', duration_ms: 12, task_id: 9, agent_id: 2, conversation_id: 4, usage: { model_name: '', total_tokens: null, event_kind: 'model' } }] }
      : { total: 21, items: [{ trace_id: 'abc', task_ids: [9], agent_ids: [2], span_count: 1 }] } }));
    const onOpenTask = vi.fn();
    render(<TraceExplorer taskId={9} onOpenTask={onOpenTask} />);
    await waitFor(() => expect(screen.getByRole('button', { name: '查看调用链 abc' })).toBeTruthy());
    expect(vi.mocked(safeFetch).mock.calls[0][0]).toContain('task_id=9');
    fireEvent.click(screen.getByRole('button', { name: '查看调用链 abc' }));
    await screen.findByRole('button', { name: '收起节点 model_call' });
    expect(screen.getByText('未上报模型')).toBeTruthy();
    expect(screen.getByText('未上报用量')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '打开任务 #9' }));
    expect(onOpenTask).toHaveBeenCalledWith(9);
    fireEvent.click(screen.getByRole('button', { name: '调用链下一页' }));
    await waitFor(() => expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('offset=20'))).toBe(true));
  });
  it('shows permission errors without retaining old nodes', async () => {
    vi.mocked(safeFetch).mockResolvedValue({ ok: false, status: 404, error: '调用链不存在' });
    render(<TraceExplorer hideFilters />);
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', '调用链不存在');
    expect(screen.queryByText('model_call')).toBeNull();
  });
  it('forwards Agent and time filters, preserves inspector across modes, and follows real links', async () => {
    vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ ok: true, status: 200, data: url.includes('/traces/') ? { trace_id: 'real', total: 101, nodes: [{ id: 7, parent_span_id: 3, name: 'worker', span_type: 'model_call', status: 'ok', duration_ms: 8, agent_id: 5, links: [{ trace_id: 'up/stream', span_id: 2 }], usage: { total_tokens: 0, cache_write_tokens: 19 } }] } : { total: 1, items: [{ trace_id: 'real', task_ids: [], agent_ids: [5], span_count: 101 }] } }));
    render(<TraceExplorer hideFilters agentId={5} minutes={60} />);
    fireEvent.click(await screen.findByRole('button', { name: '查看调用链 real' }));
    await screen.findByRole('button', { name: '收起节点 worker' });
    expect(vi.mocked(safeFetch).mock.calls[0][0]).toContain('agent_id=5');
    expect(vi.mocked(safeFetch).mock.calls[0][0]).toContain('minutes=60');
    expect(screen.getByText('0 Token')).toBeTruthy();
    expect(screen.getByText('19 tokens')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: '树形' }));
    expect(screen.queryByLabelText('worker 时间区间')).toBeNull();
    expect(screen.getByRole('complementary', { name: '节点详情' })).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Agent关系' }));
    expect(screen.getByText('· 父节点 #3 → 节点 #7')).toBeTruthy();
    expect(screen.getByRole('complementary', { name: '节点详情' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '关联 up/stream / #2 → 节点 #7' }));
    await waitFor(() => expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('/traces/up%2Fstream?'))).toBe(true));
    fireEvent.click(await screen.findByRole('button', { name: '下一批节点' }));
    await waitFor(() => expect(vi.mocked(safeFetch).mock.calls.some(([url]) => url.includes('offset=100'))).toBe(true));
    expect(screen.queryByRole('complementary', { name: '节点详情' })).toBeNull();
  });

});

