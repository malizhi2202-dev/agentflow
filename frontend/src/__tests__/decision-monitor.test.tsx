import { it,expect,vi,afterEach } from 'vitest';
import { render,screen,fireEvent,waitFor,cleanup } from '@testing-library/react';
import DecisionMonitorPanel from '../components/monitor/DecisionMonitorPanel';
vi.mock('../utils/requestDedup',()=>({safeFetch:vi.fn(async()=>({ok:true,data:{items:[{source_key:'one',model_name:'arch-router',purpose:'route',stage:'primary',outcome:'selected',total_tokens:null,duration_ms:12,trace_id:'abc',project_association:'current_group_link',related_project_id:9}],total:21,summary:{calls:21,unknown_usage:1},model_options:['arch-router'],pairs:{items:[],total:0,summary:{known_token_pairs:0}}}}))}));
afterEach(()=>{cleanup();vi.clearAllMocks();});
it('shows unknown usage, follows actual trace and requests server pagination',async()=>{
  const open=vi.fn();render(<DecisionMonitorPanel filters="&minutes=60" onOpenTrace={open}/>);
  expect((await screen.findAllByText('arch-router')).length).toBeGreaterThan(0);
  expect(screen.getAllByText('未上报').length).toBeGreaterThan(0);
  expect(screen.getByText('关联群建项前调用（未计入项目额度）')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'查看调用链'}));expect(open).toHaveBeenCalledWith('abc');
  fireEvent.click(screen.getByRole('button',{name:'决策调用 下一页'}));
  const {safeFetch}=await import('../utils/requestDedup');
  await waitFor(()=>expect(safeFetch).toHaveBeenCalledWith(expect.stringContaining('offset=20')));
});
