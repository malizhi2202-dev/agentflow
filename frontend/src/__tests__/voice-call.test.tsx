import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {resolveVoice} from '../components/chat/voiceTargets';
import VoiceCall from '../components/chat/VoiceCall';
import {useAuth} from '../stores/auth';
import {useChat} from '../stores/chat';
const targets=[{name:'研发工程师',alias:'小明',enabled:true,id:8,agentId:1},
  {name:'前端研发工程师',alias:'小黑',enabled:true,id:9,agentId:2}];
it('点名优先于手选，解析多人和包含关系，不默认全员',()=>{
  expect(resolveVoice('小明、小黑，检查服务',targets,[]).ids).toEqual([8,9]);
  expect(resolveVoice('前端研发工程师，检查',targets,[8]).ids).toEqual([9]);
  expect(resolveVoice('大家好',targets,[]).ids).toEqual([]);
  expect(resolveVoice('检查',targets,[8]).ids).toEqual([8]);
  expect(resolveVoice('小明',targets.map(t=>({...t,alias:'小明'})),[]).error).toContain('歧义');
  expect(resolveVoice('小黑',targets.map(t=>({...t,enabled:false})),[]).ids).toEqual([]);
});
beforeEach(()=>{
  HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  vi.stubGlobal('fetch',vi.fn(async()=>Response.json({count:0,items:[]})));
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});
it('免提对话识别后自动提交，朗读结束后继续听，挂断释放识别器',async()=>{
  const abort=vi.fn(),start=vi.fn(),speak=vi.fn();
  let engine:any;
  vi.stubGlobal('SpeechRecognition',class{
    constructor(){engine=this;}
    start=start;abort=abort;
  });
  vi.stubGlobal('speechSynthesis',{speak,cancel:vi.fn(),getVoices:()=>[]});
  vi.stubGlobal('SpeechSynthesisUtterance',class{constructor(public text:string){}});
  const old=useChat.getState(),sendMessage=vi.fn().mockResolvedValue(16);
  useChat.setState({currentAgentId:1,loading:false,sendMessage});
  try{
    const {rerender}=render(<VoiceCall name="测试" agentId={1}/>);
    fireEvent.click(screen.getByText('语音通话'));
    fireEvent.click(screen.getByText('开始通话'));
    await waitFor(()=>expect(start).toHaveBeenCalledOnce());
    await act(async()=>engine.onresult({resultIndex:0,results:[{isFinal:true,0:{transcript:'验证字幕'}}]}));
    expect(sendMessage).toHaveBeenCalledWith('验证字幕',false);
    rerender(<VoiceCall name="测试" agentId={1} messages={[{id:16,role:'agent',status:'done',content:'听到了',created_at:''}]}/>);
    await waitFor(()=>expect(speak).toHaveBeenCalledOnce());
    expect(abort).toHaveBeenCalled();
    act(()=>speak.mock.calls[0][0].onend({type:'end'}));
    expect(start.mock.calls.length).toBeGreaterThan(1);
    fireEvent.click(screen.getByText('挂断'));
    expect(abort.mock.calls.length).toBe(start.mock.calls.length);
  }finally{useChat.setState(old);}
});
it('真人语音加入和退出完成房间清理',async()=>{
  const track={enabled:true,stop:vi.fn()};
  vi.stubGlobal('RTCPeerConnection',class{});
  const getUserMedia=vi.fn(async()=>({getAudioTracks:()=>[track],getTracks:()=>[track]}));
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia}});
  const actions:string[]=[];
  vi.stubGlobal('fetch',vi.fn(async(_url,init)=>{
    if(init?.body)actions.push(JSON.parse(init.body).action);
    return Response.json({count:0,sid:'test',peers:[],signals:[]});
  }));
  render(<VoiceCall name="测试" scope={{peer:'test'}}/>);
  fireEvent.click(screen.getByText('语音通话'));
  fireEvent.click(screen.getByText('开始通话'));
  await screen.findByText('等待对方接听');
  expect(getUserMedia).toHaveBeenCalledWith(expect.objectContaining({video:false}));
  fireEvent.click(screen.getByText('静音'));
  expect(track.enabled).toBe(false);
  fireEvent.click(screen.getByText('挂断'));
  expect(track.stop).toHaveBeenCalledOnce();
  expect(actions).toEqual(['join','poll','leave']);
});
it('选中两位后只点一次开始通话，自动群发、分声朗读并恢复识别',async()=>{
  const auth=useAuth.getState();
  useAuth.setState({currentUser:{id:'alice'} as never});
  const track={enabled:true,stop:vi.fn()};
  const speak=vi.fn(),start=vi.fn();
  let engine:any;
  vi.stubGlobal('SpeechRecognition',class{constructor(){engine=this;}start=start;abort=vi.fn();});
  vi.stubGlobal('speechSynthesis',{speak,cancel:vi.fn(),getVoices:()=>[]});
  vi.stubGlobal('SpeechSynthesisUtterance',class{constructor(public text:string){}});
  vi.stubGlobal('RTCPeerConnection',class{});
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:async()=>({getAudioTracks:()=>[track],getTracks:()=>[track]})}});
  const posts:any[]=[];
  vi.stubGlobal('fetch',vi.fn(async(url,init)=>{
    if(String(url).endsWith('/messages')){
      posts.push(JSON.parse(init.body));
      return Response.json({message:{id:77},request:{status:'queued'}});
    }
    return Response.json({count:0,sid:'test',peers:[],signals:[],items:[]});
  }));
  try{
    const props={name:'群聊',scope:{group:41},targets};
    const {rerender}=render(<VoiceCall {...props}/>);
    fireEvent.click(screen.getByText('发起群语音'));
    for(const checkbox of screen.getAllByRole('checkbox'))fireEvent.click(checkbox);
    fireEvent.click(screen.getByText('开始通话'));
    await screen.findByText(/真人仅你在线/);
    expect(screen.queryByText('开启识别')).toBeNull();
    expect(screen.queryByText('发送到群聊')).toBeNull();
    await act(async()=>engine.onresult({resultIndex:0,results:[{isFinal:true,0:{transcript:'大家进度怎么样'}}]}));
    await waitFor(()=>expect(posts).toHaveLength(1));
    expect(posts[0].mentions).toEqual([8,9]);
    const rows=targets.map(t=>({role:'agent' as const,content:'收到',agent_id:t.agentId,reply_to_message_id:77,id:t.id+80,status:'done',created_at:''}));
    rerender(<VoiceCall {...props} messages={rows}/>);
    await waitFor(()=>expect(speak).toHaveBeenCalledTimes(2));
    expect(speak.mock.calls[0][0].pitch).not.toBe(speak.mock.calls[1][0].pitch);
    const prior=start.mock.calls.length;
    act(()=>speak.mock.calls[1][0].onend({type:'end'}));
    expect(start.mock.calls.length).toBeGreaterThan(prior);
    fireEvent.click(screen.getByText('挂断'));
    expect(track.stop).toHaveBeenCalledOnce();
  }finally{useAuth.setState(auth);}
});
it('群语音预览目标和切入私密通话',async()=>{
  const privateCall=vi.fn();
  render(<VoiceCall name="开发组" scope={{group:1}} targets={targets} privateCall={privateCall}/>);
  fireEvent.click(screen.getByText('发起群语音'));
  fireEvent.change(screen.getByLabelText('通话字幕'),{target:{value:'小明，检查服务'}});
  expect(screen.getByText('发送给 研发工程师')).toBeTruthy();
  fireEvent.click(screen.getByLabelText('单独呼叫研发工程师'));
  expect(privateCall).toHaveBeenCalledWith('agent:1');
  expect(screen.queryByRole('dialog')).toBeNull();
});
it('只朗读当前通话对应回复并且允许打断',async()=>{
  const speak=vi.fn(),cancel=vi.fn();
  vi.stubGlobal('speechSynthesis',{speak,cancel,getVoices:()=>[]});
  vi.stubGlobal('SpeechSynthesisUtterance',class{constructor(public text:string){}});
  const old=useChat.getState();
  useChat.setState({currentAgentId:1,loading:false,sendMessage:vi.fn().mockResolvedValue(7)});
  try{
    const {rerender}=render(<VoiceCall agentId={1} name="研发" messages={[]}/>);
    fireEvent.click(screen.getByText('语音通话'));
    fireEvent.change(screen.getByLabelText('通话字幕'),{target:{value:'你好'}});
    fireEvent.click(screen.getByText('发送给 Agent'));
    await screen.findByText('已发送，等待回复');
    const rows=[6,7].map(id=>({id,role:'agent' as const,content:'回复'+id,status:'done',created_at:''}));
    rerender(<VoiceCall agentId={1} name="研发" messages={rows}/>);
    await waitFor(()=>expect(speak).toHaveBeenCalledTimes(1));
    expect(speak.mock.calls[0][0].text).toBe('回复7');
    fireEvent.click(screen.getByText('打断朗读'));
    expect(cancel).toHaveBeenCalledTimes(1);
  }finally{useChat.setState(old);}
});
