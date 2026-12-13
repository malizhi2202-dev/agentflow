import { it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import TokenBudgetPanel from '../components/monitor/TokenBudgetPanel';
import { safeFetch } from '../utils/requestDedup';
vi.mock('../utils/requestDedup', () => ({ safeFetch: vi.fn() }));

it('shows units and unknown usage separately and paginates real accounts', async () => {
  vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ ok:true,status:200,data:{
    items:[{scope:'task',scope_id:'7',name:url.includes('offset=20')?'第二页任务':'验收任务',limit_tokens:6000000,used_tokens:100,reserved_tokens:400,remaining_tokens:5999500}],
    total:25,active_executions:1,usage_unknown_executions:2,avg_reported_tokens_per_second_60s:12,
    policy:{concurrency:4,daily_tokens:50000000,hour_tokens:20000000,minute_tokens:4000000},
  }}));
  render(<TokenBudgetPanel/>);
  await screen.findByText('验收任务');
  expect(screen.queryByRole('button',{name:'调整预算策略'})).toBeNull();
  expect(screen.getByText('近60秒上报平均 Token/s')).toBeTruthy();
  expect(screen.getByText('用量待核实的执行')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'预算 下一页'}));
  await screen.findByText('第二页任务');
});

it('submits the updated loop budget from the admin form', async () => {
  const policy = {
    daily_tokens:70000000,hour_tokens:20000000,minute_tokens:8000000,refill_tokens:4000000,
    concurrency:4,interactive_percent:15,agent_hour:4000000,agent_burst:1000000,agent_refill:500000,
    agent_concurrency:2,project_tokens:40000000,task_tokens:6000000,session_tokens:20000000,
    run_initial:400000,run_max:1600000,loop_tokens:128000,max_loops:40,tool_calls:15,stall_limit:5,
    context_tokens:65536,compact_at_tokens:45000,output_tokens:6000,
  };
  vi.mocked(safeFetch).mockResolvedValue({ok:true,status:200,data:{items:[],total:0,can_manage:true,policy,context_cache:{mode:'redis',entries:4,bytes:1000,local_hits:3,redis_hits:1,db_loads:1,degraded:false}}});
  const save = vi.fn().mockResolvedValue({ok:true,json:async()=>({})});
  vi.stubGlobal('fetch',save);
  try {
    render(<TokenBudgetPanel/>);
    expect(await screen.findByText(/Redis 共享 · 本进程命中率 80%/)).toBeTruthy();
    fireEvent.click(await screen.findByRole('button',{name:'调整预算策略'}));
    fireEvent.change(screen.getByLabelText('最大轮数'),{target:{value:'25'}});
    fireEvent.click(screen.getByRole('button',{name:'保存工作区策略'}));
    await screen.findByText('已保存，下次申请额度时生效');
    expect(save.mock.calls[0][0]).toBe('/api/observability/budgets/policy');
    expect(JSON.parse(save.mock.calls[0][1].body)).toEqual({...policy,max_loops:25});
  } finally {
    vi.unstubAllGlobals();
  }
});

it('uses the invocation endpoint for Skill budgets and does not turn unknown usage into zero', async () => {
  vi.mocked(safeFetch).mockImplementation(async (url: string) => ({ok:true,status:200,data:{
    items:url.includes('/skills?')?[{scope:'skill',scope_id:'invocation-1',name:'归档技能',limit_tokens:64000,used_tokens:null,remaining_tokens:null,output_tokens:2000,status:'usage_unknown'}]:[],
    total:url.includes('/skills?')?1:0,policy:{concurrency:4},
  }}));
  render(<TokenBudgetPanel/>);
  fireEvent.change(screen.getByRole('combobox',{name:'预算层级'}),{target:{value:'skill'}});
  await screen.findByText('归档技能');
  expect(screen.getByText('本次上限（Token）')).toBeTruthy();
  expect(screen.getByText('目标输出（Token）')).toBeTruthy();
  expect(vi.mocked(safeFetch).mock.calls.some(([url])=>url.includes('/budgets/skills?'))).toBe(true);
});
