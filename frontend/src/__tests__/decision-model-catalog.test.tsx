import { beforeEach, afterEach, it, expect, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import DecisionModels from '../pages/DecisionModels';
import { invalidateCache } from '../utils/requestDedup';
import { useAuth } from '../stores/auth';
const base={ owner_id:'alice',track:'local',base_url:'http://127.0.0.1:11434',domain_id:null,
  api_key_configured:false,health:'healthy',probe_latency_ms:10,latency_p95_ms:null,
  threshold:0.6,escalated:0,fallback:0,bindings:[],auto_selectable:false };
beforeEach(()=>{
  invalidateCache();useAuth.setState({currentUser:{id:'alice',role:'user'} as never});
  vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo | URL)=>{
    const path=String(input).split('?')[0];
    const body=path==='/api/decision-models'?{models:[
      {...base,id:1,name:'gemma4:12b',kind:'ollama',enabled:false},
      {...base,id:2,name:'arch-router:1.5b-q4_k_m',kind:'ollama_arch_router',enabled:true},
    ]}:path==='/api/domains'?{domains:[]}:path==='/api/chat/groups'?{groups:[]}:
      path==='/api/decision-models/orchestrator'?{orchestrator:{enabled:false}}:{versions:[]};
    return new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json'}});
  }));
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();invalidateCache();useAuth.setState({currentUser:null});});

it('shows disabled models as disabled and prevents binding despite historical healthy probe',async()=>{
  render(<DecisionModels/>);
  const row=await screen.findByRole('row',{name:/gemma4:12b local/});
  expect(within(row).getByText('已停用')).toBeInTheDocument();
  expect(within(row).getByRole('checkbox',{name:'gemma4:12b 路由决策'})).toBeDisabled();
});

it('identifies the 1.5B specialist and does not offer unsupported generic text/probability bindings',async()=>{
  render(<DecisionModels/>);
  const row=await screen.findByRole('row',{name:/arch-router:1.5b-q4_k_m local/});
  expect(within(row).getByText('专用路由 · 1.5B')).toBeInTheDocument();
  expect(within(row).queryByRole('checkbox',{name:/简单任务/})).not.toBeInTheDocument();
  expect(within(row).getByText(/不提供校准置信度/)).toBeInTheDocument();
});
