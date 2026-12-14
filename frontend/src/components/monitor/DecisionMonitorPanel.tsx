import { useTranslation } from '../../language';
import { useEffect,useState } from 'react';
import { safeFetch } from '../../utils/requestDedup';

const number=(v:number|null|undefined)=>v==null?'未上报':v.toLocaleString();
const stageNames:Record<string,string>={primary:'小模型',baseline:'对照基线',fallback:'实际回退',legacy:'原方案'};
export default function DecisionMonitorPanel({filters='',refresh=0,onOpenTrace,onOpenTask,onOpenConversation}:{
  filters?:string;refresh?:number;onOpenTrace?:(id:string)=>void;onOpenTask?:(id:number)=>void;onOpenConversation?:(id:number)=>void;
}){
  return <ScopedDecisions key={filters} {...{filters,refresh,onOpenTrace,onOpenTask,onOpenConversation}}/>;
}
function ScopedDecisions({filters='',refresh=0,onOpenTrace,onOpenTask,onOpenConversation}:Parameters<typeof DecisionMonitorPanel>[0]){
  const uiText = useTranslation();
  const [page,setPage]=useState(0),[model,setModel]=useState(''),[purpose,setPurpose]=useState(''),[outcome,setOutcome]=useState('');
  const [data,setData]=useState<any>(null),[error,setError]=useState('');
  const query=`${filters}&model_name=${encodeURIComponent(model)}&purpose=${encodeURIComponent(purpose)}&outcome=${encodeURIComponent(outcome)}`;
  useEffect(()=>{let active=true,generation=0;setData(null);setError('');
    const load=()=>{const current=++generation;
      safeFetch(`/api/observability/decisions?limit=20&offset=${page*20}${query}`).then(result=>{
        if(!active||current!==generation)return;if(!result.ok)throw new Error(result.error||'读取决策监控失败');setData(result.data);setError('');
      }).catch(e=>{if(active&&current===generation){setError(e.message);setData(null);}});
    };load();const timer=setInterval(load,30000);return()=>{active=false;clearInterval(timer);};
  },[query,page,refresh]);
  const summary=data?.summary,paired=data?.pairs?.summary;
  return <section className="monitor-panel" aria-label="决策模型监控">
    <div className="monitor-filters">
      <label>{uiText('模型', 'Model')} <select aria-label="决策模型筛选" value={model} onChange={e=>{setModel(e.target.value);setPage(0);}}><option value="">全部模型</option>{(data?.model_options||[]).filter(Boolean).map((name:string)=><option key={name}>{name}</option>)}</select></label>
      <label>用途 <select aria-label="决策用途筛选" value={purpose} onChange={e=>{setPurpose(e.target.value);setPage(0);}}><option value="">全部用途</option><option value="route">群路由</option><option value="probe">健康探测</option><option value="chat_triage">对话分诊</option><option value="simple_task">{uiText('简单任务', 'Simple task')}</option></select></label>
      <label>{uiText('结果', 'Result')} <select aria-label="决策结果筛选" value={outcome} onChange={e=>{setOutcome(e.target.value);setPage(0);}}><option value="">全部结果</option>{['selected','valid_decision','comparison_valid','valid_fallback','inference_error','invalid_decision','authorization_changed'].map(v=><option key={v}>{v}</option>)}</select></label>
    </div>
    {error&&<div role="alert">{error}</div>}
    <div className="card card-pad"><strong>实际决策调用</strong><p>调用 {number(summary?.calls)} 次 · 已记录 {number(summary?.total_tokens)} Token · 未知用量 {number(summary?.unknown_usage)} {uiText('条', 'records')}</p>
      <p className="muted">耗时中位数 {number(summary?.median_ms)} ms · P95 {number(summary?.p95_ms)} ms。每次真实模型调用只计一次；健康探测与业务路由按用途区分。</p>
    </div>
    <div className="card table-wrap"><table className="clean-table"><thead><tr><th>{uiText('模型 / 用途', 'Model / purpose')}</th><th>{uiText('阶段 / 结果', 'Phase / result')}</th><th>{uiText('输入 / 输出 Token', 'Input / output tokens')}</th><th>{uiText('总 Token', 'Total tokens')}</th><th>{uiText('耗时 / 加载 ms', 'Duration / load (ms)')}</th><th>{uiText('项目与链路', 'Project and trace')}</th></tr></thead><tbody>
      {(data?.items||[]).map((row:any)=><tr key={row.source_key}><td>{row.model_name||'模型未上报'}<div className="muted">{row.purpose} · {row.provider}</div></td><td>{stageNames[row.stage]||row.stage}<div>{row.outcome}</div>{row.reason_code&&<small>{row.reason_code}</small>}</td><td>{number(row.prompt_tokens)} / {number(row.completion_tokens)}</td><td>{number(row.total_tokens)}</td><td>{number(row.duration_ms)} / {number(row.load_ms)}</td><td>{row.project_id&&<span>{uiText('项目 #', 'Project #')}{row.project_id} </span>}{row.project_association==='current_group_link'&&<div className="muted">关联群建项前调用（未计入项目额度）</div>}{row.agent_id&&<span>Agent #{row.agent_id} </span>}{row.task_id&&<button className="btn btn-ghost btn-sm" onClick={()=>onOpenTask?.(row.task_id)}>{uiText('任务 #', 'Task #')}{row.task_id}</button>}{row.conversation_id&&<button className="btn btn-ghost btn-sm" onClick={()=>onOpenConversation?.(row.conversation_id)}>{uiText('会话 #', 'Session #')}{row.conversation_id}</button>}{row.trace_id&&<button className="btn btn-ghost btn-sm" onClick={()=>onOpenTrace?.(row.trace_id)}>查看调用链</button>}</td></tr>)}
      {data&&!data.items.length&&<tr><td colSpan={6}>当前范围暂无真实决策调用</td></tr>}
    </tbody></table></div>
    <div className="monitor-pagination"><button aria-label="决策调用 上一页" disabled={!page} onClick={()=>setPage(page-1)}>{uiText('上一页', 'Previous')}</button><span>{page+1} / {Math.max(1,Math.ceil((data?.total||0)/20))} · {data?.total||0} 次调用</span><button aria-label="决策调用 下一页" disabled={!data||(page+1)*20>=data.total} onClick={()=>setPage(page+1)}>{uiText('下一页', 'Next')}</button></div>
    <div className="card card-pad"><strong>同输入纯决策配对</strong><p>已知用量样本 {number(paired?.known_token_pairs)} 对 · Token 差值 {number(paired?.token_delta)} · 耗时差值 {number(paired?.latency_delta_ms)} ms</p><p>一致率 {paired?.agreement_rate==null?uiText('未上报', 'Not reported'):`${(paired.agreement_rate*100).toFixed(1)}%`}（{number(paired?.agreement_samples)} 对） · 正确率：未标注</p>
      <p className="muted">差值 = 原方案 − 小模型方案（含实际回退），负数表示开销增加。不同模型 Token 不代表等量算力；一致率不等于正确率，也不能推断整个项目的提效。</p>
      <div className="table-wrap"><table className="clean-table"><thead><tr><th>{uiText('配对 / 状态', 'Pair / status')}</th><th>{uiText('小模型方案 / 原方案 Token', 'Small model / original tokens')}</th><th>{uiText('Token 差值', 'Token difference')}</th><th>{uiText('耗时差值 ms', 'Duration difference (ms)')}</th><th>{uiText('决策一致', 'Decision match')}</th></tr></thead><tbody>{(data?.pairs?.items||[]).map((p:any)=><tr key={p.id}><td>{p.id.slice(0,8)} · {p.status}</td><td>{number(p.candidate_tokens)} / {number(p.baseline_tokens)}</td><td>{number(p.token_delta)}</td><td>{number(p.latency_delta_ms)}</td><td>{p.agreement==null?'未知':p.agreement?'一致':'不一致'}</td></tr>)}</tbody></table></div>
    </div>
  </section>;
}
