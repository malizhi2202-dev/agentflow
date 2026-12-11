import { it,expect,vi,afterEach } from 'vitest';
import { render,screen,fireEvent,waitFor,cleanup } from '@testing-library/react';
import GroupDecisionBinding from '../components/GroupDecisionBinding';
import { invalidateCache } from '../utils/requestDedup';
afterEach(()=>{cleanup();vi.unstubAllGlobals();invalidateCache();});
it('prevents switching group while a binding save is pending',async()=>{
  let finish!:(response:Response)=>void;
  const response=(data:unknown)=>new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json'}});
  vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{
    if(init?.method==='PUT')return new Promise<Response>(resolve=>{finish=resolve;});
    return response(String(input)==='/api/chat/groups'?[{id:1,title:'Group A'},{id:2,title:'Group B'}]:
      {conversation_id:1,revision:2,model_id:null,router_agent_id:3,pair_limit:0,pairs_used:0});
  }));
  render(<GroupDecisionBinding models={[]}/>);
  await screen.findByRole('option',{name:'Group A'});
  fireEvent.change(screen.getByRole('combobox',{name:'决策绑定群'}),{target:{value:'1'}});
  const save=screen.getByRole('button',{name:'保存群路由授权'});await waitFor(()=>expect(save).toBeEnabled());
  fireEvent.click(save);
  expect(screen.getByRole('combobox',{name:'决策绑定群'})).toBeDisabled();
  finish(response({conversation_id:1,revision:3,router_agent_id:3,pair_limit:0,pairs_used:0}));
  await waitFor(()=>expect(screen.getByRole('combobox',{name:'决策绑定群'})).toBeEnabled());
});
