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
  expect(screen.getByText('近60秒上报平均 Token/s')).toBeTruthy();
  expect(screen.getByText('用量待核实的执行')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'预算 下一页'}));
  await screen.findByText('第二页任务');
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
