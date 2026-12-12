export type Scope = {group:number}|{peer:string};
type Peer = {id:string;uid:string;muted:boolean};
type Packet = {from:string;type:'offer'|'answer';sdp:string};
export async function signal(scope:Scope, action:string, extra:object={}) {
  const response=action==='status'
    ? await fetch('/api/chat/voice?'+new URLSearchParams('group' in scope?{group:String(scope.group)}:{peer:scope.peer}),
      {method:'GET',cache:'no-store',signal:AbortSignal.timeout(6500)})
    : await fetch('/api/chat/voice',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...scope,action,...extra}),keepalive:action==='leave',signal:AbortSignal.timeout(8000)});
  const body=await response.json();
  if(!response.ok) throw Error(typeof body.detail==='string'?body.detail:'通话连接失败');
  return body;
}

export class VoiceRoom {
  private sid='';
  private timer=0;
  private closed=false;
  private links=new Map<string,{pc:RTCPeerConnection; audio:HTMLAudioElement}>();
  private people:Peer[]=[];
  constructor(private scope:Scope,private stream:MediaStream,private update:(status:string)=>void,
              private fail:(reason:string)=>void) {}
  async join(){
    this.sid=(await signal(this.scope,'join')).sid;
    if(this.closed) this.leave();
    else void this.poll();
  }
  private report(){
    this.update(this.people.map(person=>{
      const state=this.links.get(person.id)?.pc.connectionState;
      return person.uid+' · '+(state==='connected'?(person.muted?'静音':'已连接'):state==='failed'?'网络不可达':'连接中');
    }).join('，')||('group' in this.scope?'真人仅你在线':'等待对方接听'));
  }
  private link(id:string){
    const pc=new RTCPeerConnection({iceServers:[]});
    const audio=new Audio();
    this.links.set(id,{pc,audio});
    pc.ontrack=e=>{
      audio.srcObject=e.streams[0]||new MediaStream([e.track]);
      void audio.play().catch(()=>this.fail('请允许浏览器播放音频后重新加入'));
    };
    pc.onconnectionstatechange=()=>{if(!this.closed)this.report();};
    this.stream.getAudioTracks().forEach(track=>pc.addTrack(track,this.stream));
    return pc;
  }
  private async send(pc:RTCPeerConnection,to:string){
    await pc.setLocalDescription();
    if(pc.iceGatheringState!=='complete') await new Promise<void>(resolve=>{
      const timeout=setTimeout(resolve,2500);
      pc.onicegatheringstatechange=()=>{if(pc.iceGatheringState==='complete'){clearTimeout(timeout);resolve();}};
    });
    if(this.closed || !this.links.has(to)) return;
    const desc=pc.localDescription!;
    await signal(this.scope,'signal',{sid:this.sid,to,kind:desc.type,sdp:desc.sdp});
  }
  private drop(id:string){
    const link=this.links.get(id);
    if(!link)return;
    link.pc.ontrack=null;
    link.pc.close();link.audio.pause();link.audio.srcObject=null;
    this.links.delete(id);
  }
  private async poll(){
    try{
      const {peers,signals}:{peers:Peer[];signals:Packet[]}=await signal(this.scope,'poll',{
        sid:this.sid,muted:!this.stream.getAudioTracks()[0]?.enabled});
      if(this.closed)return;
      this.people=peers;
      for(const id of this.links.keys())if(!peers.some(p=>p.id===id))this.drop(id);
      this.report();
      await Promise.all(peers.map(async ({id})=>{
        const existing=this.links.get(id);
        const packet=signals.find(s=>s.from===id);
        if(!existing && this.sid<id) return this.send(this.link(id),id);
        if(!packet)return;
        const pc=existing?.pc||this.link(id);
        await pc.setRemoteDescription({type:packet.type,sdp:packet.sdp});
        if(packet.type==='offer')await this.send(pc,id);
      }));
      if(!this.closed)this.timer=window.setTimeout(()=>void this.poll(),1500);
    }catch(err){if(!this.closed)this.fail((err as Error).message);}
  }
  leave(){
    this.closed=true;clearTimeout(this.timer);
    for(const id of this.links.keys())this.drop(id);
    if(this.sid)void signal(this.scope,'leave',{sid:this.sid}).catch(()=>{});
    this.sid='';
  }
}
