import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { afterEach, describe, it, expect, vi } from 'vitest';
import MemoryAutomaticOverview from '../components/knowledge/MemoryAutomaticOverview';
import MemoryL0Sources from '../components/knowledge/MemoryL0Sources';
afterEach(() => vi.unstubAllGlobals());
describe('memory layer navigation and real raw conversations', () => {
 it('exposes all four actual layer selections', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok:true,json:async()=>({running:true,paused_reasons:[],interval_seconds:45,memory_counts:{L0:2,L1:8,L2:0,L3:0},recent_conversations:[]}) }));
  const change=vi.fn(); render(<MemoryAutomaticOverview selectedLayer="L2" onLayerChange={change}/>);
  await screen.findByText('2 个对话');
  for (const layer of ['L0','L1','L2','L3']) { fireEvent.click(screen.getByRole('tab',{name:new RegExp(layer)})); expect(change).toHaveBeenLastCalledWith(layer); }
  expect(screen.getByRole('tab',{name:/场景记忆/})).toHaveAttribute('aria-selected','true');
 });
 it('reads real source and message APIs and applies project/Agent filters', async () => {
  const fetchMock=vi.fn(async(url:string)=>({ok:true,json:async()=>url.includes('/messages?')?{items:[{id:51,role:'user',content:'实际原始消息'}],total:1}:{items:[{id:7,title:'真实对话',kind:'direct',message_count:1}],total:1}}));
  vi.stubGlobal('fetch',fetchMock);render(<MemoryL0Sources projectId={3} agentId={8}/>);
  expect(await screen.findByText('实际原始消息')).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith('/api/rsi/l0-sources?limit=20&offset=0&project_id=3&agent_id=8',expect.anything());
  expect(fetchMock).toHaveBeenCalledWith('/api/rsi/l0-sources/7/messages?limit=20&offset=0',expect.anything());
  fireEvent.change(screen.getByLabelText('对话来源类型'),{target:{value:'group'}});
  await waitFor(()=>expect(fetchMock).toHaveBeenCalledWith('/api/rsi/l0-sources?limit=20&offset=0&project_id=3&agent_id=8&kind=group',expect.anything()));
 });
});
