import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {Contacts,PeerChat} from '../components/chat/Contacts';
const peer={key:'user:u',kind:'user' as const,ref:'u',name:'王明',category:'工作区成员',remark:'',alias:'小明',favorite:false};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('按别名找人，收藏后保留真实目标',async()=>{
  const open=vi.fn();
  const fetchMock=vi.fn(async()=>Response.json({items:[peer]}));
  vi.stubGlobal('fetch',fetchMock);
  render(<Contacts query="小明" open={open}/>);
  fireEvent.click(await screen.findByLabelText('收藏王明'));
  await screen.findByText('常用联系人');
  fireEvent.click(screen.getByLabelText('打开王明'));
  expect(open).toHaveBeenCalledWith({...peer,favorite:true});
});
it('私信失败重试复用消息编号，切换目标清空历史',async()=>{
  const calls:string[]=[];
  vi.stubGlobal('fetch',async (url:string,init:RequestInit)=>{
    if(init.method==='GET')return Response.json({items:[],more:false});
    calls.push(String(init.body));
    return calls.length===1?Response.json({detail:'重试一次'},{status:503}):Response.json({id:1,mine:true,content:'消息',created_at:'2026-01-01'});
  });
  const {rerender}=render(<PeerChat key="a" peer={peer} back={vi.fn()}/>);
  await screen.findByText('发送第一条私信');
  fireEvent.change(screen.getByLabelText('输入私信'),{target:{value:'消息'}});
  fireEvent.click(screen.getByText('发送'));
  await screen.findByText('重试一次');
  fireEvent.click(screen.getByText('发送'));
  await waitFor(()=>expect(screen.getByRole('article').textContent).toContain('消息'));
  expect(calls).toHaveLength(2);
  expect(calls[0]).toBe(calls[1]);
  rerender(<PeerChat key="b" peer={{...peer,ref:'b'}} back={vi.fn()}/>);
  expect(screen.queryByRole('article')).toBeNull();
});
