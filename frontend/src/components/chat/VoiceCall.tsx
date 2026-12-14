import { useTranslation } from '../../language';
import {useEffect,useRef,useState} from 'react';
import {Phone, PhoneOff, Mic, MicOff, Volume2, X} from 'lucide-react';
import {groupRequest,useChat} from '../../stores/chat';
import {readContacts} from './Contacts';
import type {GroupMessage, Message} from './types';
import {resolveVoice, type VoiceTarget} from './voiceTargets';
import {signal, VoiceRoom,type Scope} from './voiceRoom';
import './voice-call.css';

type Props={name:string;scope?:Scope;messages?:Message[];targets?:VoiceTarget[];disabled?:boolean;
  autoOpen?:boolean;onOpened?:()=>void;privateCall?:(key:string)=>void;agentId?:number};
interface Recognition {
  lang:string;continuous:boolean;interimResults:boolean;
  start():void;abort():void;
  onresult:(event:{resultIndex:number;results:ArrayLike<{isFinal:boolean;0:{transcript:string}}>})=>void;
  onerror:(event:{error:string})=>void;onend:()=>void;
}
const api=window as Window & {SpeechRecognition?:new()=>Recognition;webkitSpeechRecognition?:new()=>Recognition};


export default function VoiceCall(props:Props){
  const [open,setOpen]=useState(false);
  const [count,setCount]=useState(0);
  const key=JSON.stringify(props.scope);
  useEffect(()=>{
    if(props.autoOpen){setOpen(true);props.onOpened?.();}
  },[props.autoOpen]);
  useEffect(()=>{
    if(!key||open||props.disabled)return;
    let live=true,timer=0;
    async function check(){
      try{
        if(!document.hidden){
          const result=await signal(JSON.parse(key!), 'status');
          if(live)setCount(result.count);
        }
      }catch{if(live)setCount(0);}
      finally{if(live)timer=window.setTimeout(check,8000);}
    }
    void check();
    return ()=>{live=false;clearTimeout(timer);};
  },[key,open,props.disabled]);
  const label=count?'加入语音 · '+count:props.scope&&'group' in props.scope?'发起群语音':'语音通话';
  return <><button type="button" className="af-call-start" disabled={props.disabled} onClick={()=>setOpen(true)}>
    <Phone size={14}/>{label}</button>
    {open&&<CallPanel {...props} close={()=>setOpen(false)}/>}</>;
}

function CallPanel({name,scope,targets=[],messages=[],close,privateCall,agentId,disabled}:Props & {close:()=>void}){
  const uiText = useTranslation();
  const Recognizer=api.SpeechRecognition||api.webkitSpeechRecognition;
  const group=scope && 'group' in scope?scope.group:0;
  const peer=!!scope&&!group;
  const dialog=useRef<HTMLDialogElement>(null);
  const alive=useRef(true);
  const room=useRef<VoiceRoom|null>(null);
  const media=useRef<MediaStream|null>(null);
  const [online,setOnline]=useState(false);
  const [busy,setBusy]=useState(false);
  const [connection,setConnection]=useState('');
  const [muted,setMuted]=useState(false);
  const [listening,setListening]=useState(false);
  const [editingVoice,setEditingVoice]=useState<number>();
  const [talker,setTalker]=useState('');
  const [profiles,setProfiles]=useState<Record<number,{uri:string;tone:string}>>({});
  const [awaiting,setAwaiting]=useState<Record<number,number[]>>({});
  const [selected,setSelected]=useState<number[]>([]);
  const auto=online&&!peer&&(!group||selected.length>0);
  const [aliases,setAliases]=useState<Record<string,string>>({});
  const [draft,setDraft]=useState('');
  const [lastSent,setLastSent]=useState('');
  const [partial,setPartial]=useState('');
  const [notice,setNotice]=useState('');
  const [problem,setProblem]=useState('');
  const [spoken,setSpoken]=useState('');
  const [speaking,setSpeaking]=useState(false);
  const [sending,setSending]=useState(false);
  const [pending,setPending]=useState<number[]>([]);
  const seen=useRef(new Set<number>());
  const choices=targets.map(t=>({...t,alias:aliases[t.agentId]||t.alias}));
  const synth=window.speechSynthesis;
  const [voices,setVoices]=useState<SpeechSynthesisVoice[]>([]);
  const tones=[
    {name:'沉稳',pitch:0.81,rate:0.91},{name:'明快',pitch:1.19,rate:1.08},
    {name:'柔和',pitch:1.08,rate:0.9},{name:'干练',pitch:0.93,rate:1.13},
    {name:'清亮',pitch:1.28,rate:1.01}
  ];
  const toneFor=(id:number)=>{
    const index=selected.findIndex(mid=>choices.some(t=>t.id===mid&&t.agentId===id));
    return index>=0?index:id;
  };
  const profileFor=(id:number)=>profiles[id]||{
    uri:localStorage.getItem('agentflow:voice:'+id)||'',
    tone:localStorage.getItem('agentflow:tone:'+id)||''
  };
  const updateProfile=(id:number,uri:string,tone:string)=>{
    setProfiles(old=>({...old,[id]:{uri,tone}}));
    localStorage.setItem('agentflow:voice:'+id,uri);
    localStorage.setItem('agentflow:tone:'+id,tone);
  };
  const editId=agentId||editingVoice;
  const currentProfile=editId?profileFor(editId):null;
  const speakingNow=useRef(false);
  const epoch=useRef(0);
  function stopAudio(){
    epoch.current++;
    if(speakingNow.current)synth?.cancel();
    speakingNow.current=false;setSpeaking(false);
  }
  function say(content:string,id=agentId||0,who=''){
    setSpoken(content);
    if(!synth||!window.SpeechSynthesisUtterance){setProblem('当前浏览器不支持语音朗读，请查看字幕');return;}
    const line=new SpeechSynthesisUtterance(content.replace(/[`*_#]/g,'').slice(0,800));
    line.lang='zh-CN';
    const profile=profileFor(id);
    const index=toneFor(id);
    const tone=tones.find(t=>t.name===profile.tone)||tones[index%tones.length];
    const picked=voices.find(v=>v.voiceURI===profile.uri)||voices[index%voices.length];
    if(picked){line.voice=picked;line.lang=picked.lang;}
    line.pitch=tone.pitch;
    line.rate=tone.rate;
    const rev=epoch.current;
    speakingNow.current=true;setSpeaking(true);
    line.onstart=()=>{if(alive.current&&epoch.current===rev){setSpoken(content);setTalker(who);}};
    const complete=(event:Event)=>{
      if(!alive.current||epoch.current!==rev)return;
      if(event.type==='error')setProblem('朗读失败，请检查设备音色和浏览器播放权限');
      if(!synth.pending){speakingNow.current=false;setSpeaking(false);}
    };
    line.onend=complete;line.onerror=complete;
    synth.speak(line);
  }
  function disconnect(){
    room.current?.leave();room.current=null;
    media.current?.getTracks().forEach(t=>t.stop());media.current=null;
    setOnline(false);setListening(false);setConnection('');stopAudio();
  }
  useEffect(()=>{
    alive.current=true;
    dialog.current?.showModal();
    if(group)void readContacts().then(items=>{
      if(alive.current)setAliases(Object.fromEntries(items.filter(c=>c.kind==='agent'&&c.alias).map(c=>[c.ref,c.alias])));
    }).catch(()=>{if(alive.current)setNotice('别名加载失败，请使用完整名称');});
    const refresh=()=>setVoices(synth?.getVoices().filter(v=>/^zh/i.test(v.lang))||[]);
    refresh();synth?.addEventListener?.('voiceschanged',refresh);
    window.addEventListener('pagehide',close);
    return ()=>{alive.current=false;disconnect();synth?.removeEventListener?.('voiceschanged',refresh);window.removeEventListener('pagehide',close);};
  },[]);
  useEffect(()=>{if(disabled)close();},[disabled]);
  async function connect(){
    if(busy)return;
    setBusy(true);setProblem('');setMuted(false);
    try{
      if(scope){
        if(!navigator.mediaDevices?.getUserMedia||!window.RTCPeerConnection)throw Error('需要支持麦克风和 WebRTC 的 HTTPS 或本机浏览器');
        const input=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
        if(!alive.current){input.getTracks().forEach(t=>t.stop());return;}
        media.current=input;
        input.getAudioTracks()[0].onended=()=>{disconnect();setProblem('麦克风已断开');};
        const session=new VoiceRoom(scope,input,setConnection,reason=>{disconnect();setProblem(reason);});
        room.current=session;
        await session.join();
        if(!alive.current||room.current!==session)return;
      }
      setOnline(true);setListening(!peer&&(!group||selected.length>0)&&!!Recognizer);
    }catch(e){
      disconnect();
      setProblem((e as Error).name==='NotAllowedError'?'麦克风权限被拒绝，请在浏览器中允许后重试':(e as Error).message);
    }finally{setBusy(false);}
  }
  const inFlight=useRef(false);
  async function submit(text:string){
    if(!alive.current||inFlight.current||!text.trim()||disabled)return;
    const content=text.trim();
    const route=group?resolveVoice(content,online?choices.filter(t=>selected.includes(t.id)):choices,selected):{ids:[],error:''};
    if(route.error){setProblem(route.error);setDraft(content);return;}
    setProblem('');setDraft('');setSending(true);inFlight.current=true;
    try{
      let id:number|undefined;
      if(group){
        const response=await groupRequest<{message:GroupMessage;dispatch_notice?:string;request?:{status:string}}>('/api/chat/groups/'+group+'/messages',{
          method:'POST',body:JSON.stringify({content,mentions:route.ids,mention_all:false,client_message_id:crypto.randomUUID()})});
        id=response.message.id;
        if(response.request?.status==='awaiting_confirmation')setNotice('群策略要求确认，请在群内确认调用');
        else if(response.dispatch_notice)setNotice(response.dispatch_notice);
        else{
          setAwaiting(old=>({...old,[response.message.id]:choices.filter(t=>route.ids.includes(t.id)).map(t=>t.agentId)}));
          setNotice('');
        }
      }else{
        const store=useChat.getState();
        if(store.currentAgentId!==agentId||store.loading)throw Error('会话已切换或正在发送');
        id=await store.sendMessage(content,false);
        if(!id)throw Error(useChat.getState().error||'未获得回复编号，请检查会话后再试');
        setNotice('已发送，等待回复');
      }
      if(alive.current&&id)setLastSent(content);
      if(alive.current&&id)setPending(old=>[...old,id!].slice(-100));
    }catch(e){setProblem((e as Error).message);setDraft(content);disconnect();}
    finally{inFlight.current=false;setSending(false);}
  }
  const latest=useRef({auto,submit,draft});
  latest.current={auto,submit,draft};
  useEffect(()=>{
    if(!listening||muted||speaking||sending||!Recognizer||peer)return;
    let live=true,timer=0;
    const rec=new Recognizer();
    rec.lang='zh-CN';rec.continuous=true;rec.interimResults=true;
    const fail=()=>{if(live){live=false;disconnect();setProblem('识别不可用，请检查麦克风权限、网络或切换浏览器。可用文字发送。');}};
    const start=()=>{try{rec.start();}catch{fail();}};
    rec.onresult=e=>{
      if(!live||speakingNow.current)return;
      let final='',interim='';
      for(let i=e.resultIndex;i<e.results.length;i++){
        const r=e.results[i];
        if(r.isFinal)final+=r[0].transcript;else interim+=r[0].transcript;
      }
      setPartial(interim);
      if(final.trim()){
        if(latest.current.auto&&!latest.current.draft&&!inFlight.current)void latest.current.submit(final);
        else setDraft(old=>old+final);
      }
    };
    rec.onerror=e=>{if(e.error!=='no-speech'&&e.error!=='aborted')fail();};
    rec.onend=()=>{if(live)timer=window.setTimeout(start,350);};
    start();
    return ()=>{live=false;clearTimeout(timer);rec.abort();setPartial('');};
  },[listening,muted,speaking,sending,peer,Recognizer]);
  useEffect(()=>{
    if(!pending.length)return;
    for(const row of messages){
      if(row.role!=='agent'||seen.current.has(row.id)||!pending.includes(group?(row as GroupMessage).reply_to_message_id||0:row.id))continue;
      if(row.status!=='done'&&row.status!=='error')continue;
      seen.current.add(row.id);
      setNotice('');
      if(group){
        const source=(row as GroupMessage).reply_to_message_id!;
        setAwaiting(old=>{
          const remaining=(old[source]||[]).filter(id=>id!==row.agent_id);
          const next={...old};
          if(remaining.length)next[source]=remaining;else delete next[source];
          return next;
        });
      }
      if(row.status==='error'){setProblem(row.content||'Agent 回复失败');continue;}
      const who=choices.find(t=>t.agentId===row.agent_id);
      say((who?who.name+'，':'')+row.content,row.agent_id||agentId,who?.name||name);
    }
  },[messages,pending]);
  const resolved=group?resolveVoice(draft,online?choices.filter(t=>selected.includes(t.id)):choices,selected):null;
  const waiting=new Set(Object.values(awaiting).flat());
  const selectedAgents=choices.filter(t=>selected.includes(t.id));
  return <dialog ref={dialog} className="af-voice" aria-label={group?'群语音':'语音通话'} onCancel={close}>
    <header><div><small>{group?'群语音 · 群内可见':peer?'双人私密语音':'Agent 单聊 · 仅自己可见'}</small>
      <h2>{name}</h2></div><button aria-label="关闭通话" onClick={close}><X size={18}/></button></header>
    <div className="voice-body">
      <div className="voice-state" role="status"><span className={speaking||listening&&!muted?'active':''}><Mic size={20}/></span>
        <div><strong>{busy?'正在连接…':speaking?(talker||'语音')+' 正在朗读':muted?'已静音':sending?'正在发送…':listening?'正在聆听 · 自动发送':online?'语音已连接':'准备通话'}</strong>
          {group>0&&<small>{selected.length?'已选 '+selected.length+' / 5 位 Agent':'未选择 Agent · 仅真人通话'}{online?' · '+(connection||'正在连接真人音频'):''}</small>}
          {!group&&<small>{peer?connection||'双方打开同一私聊即可加入':'说完自动发送，读完回复后继续聆听'}</small>}
        </div></div>
      {problem&&<p role="alert">{problem}</p>}
      {notice&&<small>{notice}</small>}
      {waiting.size>0&&<small role="status">等待回复 · {choices.filter(t=>waiting.has(t.agentId)).map(t=>t.name).join('、')}</small>}
      {speaking&&<button onClick={stopAudio}>打断朗读</button>}
      {online&&!peer&&<>{lastSent&&<small>我 · {lastSent}</small>}{partial&&<small>{partial}</small>}{spoken&&<p className="voice-transcript">{spoken}</p>}</>}
      {group>0&&<>
        <strong>{online?'通话成员':'选择通话成员 · 最多 5 位 Agent'}</strong>
        <small>{selected.length?'不点名时所选 Agent 都会回复，点名时只叫选中的对应成员。':'勾选 Agent 后，开始通话即自动识别并发到群聊。'}</small>
        <div className="voice-grid">{(online?selectedAgents:choices).map(t=><div key={t.id}>
          <label>{!online&&<input type="checkbox" disabled={!t.enabled||(!selected.includes(t.id)&&selected.length>=5)} checked={selected.includes(t.id)}
            onChange={()=>setSelected(ids=>ids.includes(t.id)?ids.filter(id=>id!==t.id):[...ids,t.id])}/>}
            {t.name}{t.alias?' · '+t.alias:''}{!t.enabled?'（未授权）':''}</label>
          <button className="voice-setting" title="设置音色" aria-label={'设置'+t.name+'音色'} aria-pressed={editingVoice===t.agentId} onClick={()=>setEditingVoice(editingVoice===t.agentId?undefined:t.agentId)}><Volume2 size={14}/></button>
          {privateCall&&<button title="单独通话" aria-label={'单独呼叫'+t.name} onClick={()=>{close();privateCall('agent:'+t.agentId);}}><Phone size={14}/></button>}</div>)}</div>
        {!choices.length&&<small>当前群没有 Agent，可与在线成员通话。</small>}</>}
      {!peer&&<>
        {editId&&currentProfile&&<><small>{choices.find(t=>t.agentId===editId)?.name||name} · 本机音色</small>
        <div className="voice-tools">
          <select aria-label="回复音色" value={currentProfile.uri} onChange={e=>updateProfile(editId,e.target.value,currentProfile.tone)}>
            <option value="">自动分配中文音色</option>{voices.map(v=><option key={v.voiceURI} value={v.voiceURI}>{v.name}</option>)}</select>
          <select aria-label="语调" value={currentProfile.tone} onChange={e=>updateProfile(editId,currentProfile.uri,e.target.value)}>
            <option value="">自动 · {tones[toneFor(editId)%tones.length].name}</option>{tones.map(t=><option key={t.name}>{t.name}</option>)}</select>
          <button onClick={()=>say('你好，语音播放测试。',editId,'试听')} disabled={speaking}><Volume2 size={14}/>试听</button></div></>}
        {!online&&<small>{group?'麦克风音频对房间内真人开放。':''}浏览器识别可能联网，文字会保留在{group?uiText('群聊', 'Group chat'):uiText('单聊', 'Direct chat')}，回复在本机朗读。</small>}
        {!Recognizer&&<p>当前浏览器不支持语音识别，可使用支持识别的浏览器或键入文字。</p>}
        {(!online||draft||problem)&&<>
          <textarea aria-label="通话字幕" rows={2} maxLength={4000} placeholder={group?'也可键入消息，例如 小明、小黑，请检查接口':'也可键入文字'} value={draft} onChange={e=>setDraft(e.target.value)}/>
          {resolved&&draft&&<small>{resolved.error||'发送给 '+choices.filter(t=>resolved.ids.includes(t.id)).map(t=>t.name).join('、')}</small>}
          {draft&&<div className="voice-tools"><button disabled={sending||!!resolved?.error} onClick={()=>void submit(draft)}>{sending?uiText('发送中…', 'Sending…'):group?'发送到群聊':'发送给 Agent'}</button>
          <button onClick={()=>{setDraft('');setProblem('');}}>清空</button></div>}
        </>}
        {!online&&spoken&&<p className="voice-transcript">{spoken}</p>}
      </>}
    </div>
    <footer>
      {online?<button onClick={()=>{media.current?.getAudioTracks().forEach(track=>track.enabled=muted);setMuted(!muted);}}>
        {muted?<Mic size={16}/>:<MicOff size={16}/>}{muted?'取消静音':uiText('静音', 'Mute')}</button>:
        <button className="connect" disabled={busy||sending||!!draft.trim()||(!Recognizer&&(!scope||selected.length>0))} onClick={()=>void connect()}><Phone size={16}/>开始通话</button>}
      <button className="hangup" onClick={close}><PhoneOff size={16}/>{online||busy?'挂断':uiText('关闭', 'Close')}</button>
    </footer>
  </dialog>;
}
