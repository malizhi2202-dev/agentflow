export type VoiceTarget={id:number;agentId:number;name:string;alias?:string;enabled:boolean};
const norm=(s:string)=>s.normalize('NFKC').toLowerCase().replace(/\s/g,'');
export function resolveVoice(text:string, targets:VoiceTarget[], selected:number[]){
  if(selected.length>5)return {ids:[],error:'语音通话最多选择 5 位 Agent'};
  const phrase=norm(text);
  const hits=targets.flatMap(t=>[t.alias,t.name].flatMap(label=>{
    const key=norm(label||'');
    const start=key?phrase.indexOf(key):-1;
    return start<0?[]:[{id:t.id,start,end:start+key.length}];
  }));
  const matches=hits.filter(h=>!hits.some(o=>o.start<=h.start && o.end>=h.end && o.end-o.start>h.end-h.start));
  if(matches.some(h=>matches.some(o=>o.id!==h.id && o.start<h.end && h.start<o.end))){
    return {ids:[],error:'称呼有歧义，请去掉称呼并手动选择 Agent'};
  }
  const ids=matches.length?[...new Set(matches.sort((a,b)=>a.start-b.start).map(m=>m.id))]:selected;
  if(ids.length>5)return {ids:[],error:'语音通话最多选择 5 位 Agent'};
  if(!ids.length)return {ids:[],error:'请点名或勾选要回复的 Agent'};
  if(ids.some(id=>!targets.some(t=>t.id===id&&t.enabled)))return {ids:[],error:'包含未授权或已离群的 Agent'};
  return {ids,error:''};
}
