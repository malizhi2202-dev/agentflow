import { useTranslation } from '../language';
import { useEffect,useState } from 'react';
import { dedupedFetch,invalidateCache } from '../utils/requestDedup';

type Model={id:number;name:string;enabled:boolean;health:string};
export default function GroupDecisionBinding({models}:{models:Model[]}){
  const uiText = useTranslation();
  const [groups,setGroups]=useState<{id:number;title:string}[]>([]),[gid,setGid]=useState('');
  const [binding,setBinding]=useState<any>(null),[mid,setMid]=useState(''),[limit,setLimit]=useState(0);
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[note,setNote]=useState('');
  useEffect(()=>{let active=true;dedupedFetch('/api/chat/groups').then(r=>r.json()).then(data=>{
    if(active)setGroups(Array.isArray(data)?data:data.groups||[]);
  }).catch(()=>{if(active)setError('群目录读取失败');});return()=>{active=false;};},[]);
  useEffect(()=>{let active=true;setBinding(null);setError('');setNote('');if(!gid)return;
    dedupedFetch(`/api/decision-models/groups/${gid}/route-binding`).then(async r=>{const data=await r.json();
      if(!r.ok)throw new Error(data.detail||'读取群绑定失败');if(active){setBinding(data);setMid(data.model_id?String(data.model_id):'');setLimit(data.pair_limit);}
    }).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[gid]);
  const save=async()=>{setBusy(true);setError('');setNote('');try{
    const r=await dedupedFetch(`/api/decision-models/groups/${gid}/route-binding`,{method:'PUT',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({revision:binding.revision,model_id:mid?Number(mid):null,pair_limit:limit})});
    const data=await r.json();invalidateCache();if(!r.ok)throw new Error(data.detail||'保存失败');
    setBinding(data);setNote('群路由授权已保存；仅对后续真实路由生效');
  }catch(e:any){setError(e.message);}finally{setBusy(false);}};
  return <section className="card card-pad" aria-label="群决策模型绑定"><strong>群路由使用模型</strong>
    <p className="muted">选择群并明确授权。该群须已有可调用的路由 Agent；不继承私聊绑定。配对只双跑决策，不重复执行任务。</p>
    <div className="toolbar" style={{gap:10,flexWrap:'wrap'}}>
      <label>{uiText('群', 'Group')} <select className="input" aria-label="决策绑定群" disabled={busy} value={gid} onChange={e=>setGid(e.target.value)}><option value="">请选择群</option>{groups.map(g=><option key={g.id} value={g.id}>{g.title}</option>)}</select></label>
      <label>{uiText('模型', 'Model')} <select className="input" aria-label="群路由模型" disabled={!binding||busy} value={mid} onChange={e=>setMid(e.target.value)}><option value="">不使用小模型（原路由方案）</option>{models.filter(m=>m.enabled&&m.health==='healthy'||String(m.id)===mid).map(m=><option key={m.id} value={m.id} disabled={!m.enabled||m.health!=='healthy'}>{m.name}{!m.enabled?'（已停用）':''}</option>)}</select></label>
      <label>配对总上限 <input className="input" aria-label="群决策配对上限" type="number" min={binding?.pairs_used||0} max={10} value={limit} disabled={!binding||busy} onChange={e=>setLimit(Number(e.target.value))}/></label>
      <button className="btn btn-primary" disabled={!binding||busy||limit<binding.pairs_used||limit>10||limit<0} onClick={()=>void save()}>保存群路由授权</button>
    </div>
    {binding&&<p className="muted">已消耗 {binding.pairs_used} / {binding.pair_limit} 对；修改配置不会重置计数。群路由 Agent：{binding.router_agent_id?`#${binding.router_agent_id}`:'尚未配置'}</p>}
    {error&&<div role="alert">{error}</div>}{note&&<div role="status">{note}</div>}
  </section>;
}
