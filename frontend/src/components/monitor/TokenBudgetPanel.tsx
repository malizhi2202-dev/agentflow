import { useTranslation } from '../../language';
import { useEffect, useRef, useState } from 'react';
import { safeFetch } from '../../utils/requestDedup';
import { getActiveWorkspaceId } from '../../lib/workspaceContext';

type Account = { scope: string; scope_id: string; name: string; limit_tokens: number; used_tokens: number | null; reserved_tokens: number; remaining_tokens: number | null; output_tokens?: number; status?: string };
type CacheStats = { mode:string; bytes:number; entries:number; degraded:boolean; local_hits?:number; redis_hits?:number; db_loads?:number; errors?:number };
function CacheSummary({stats:s}:{stats:CacheStats}) {
  const uiText = useTranslation();
  const local=s.local_hits??0, shared=s.redis_hits??0, loaded=s.db_loads??0;
  const total=local+shared+loaded;
  const mode=s.degraded?'Redis 暂不可用，已回退':s.mode==='missing_key'?'缺少加密密钥，仅本机':s.mode==='disabled'?'已关闭':s.mode==='sentinel'?'Redis Sentinel':s.mode==='redis'?'Redis 共享':'仅本机';
  return <details style={{marginBlock:12}}>
    <summary style={{cursor:'pointer'}}>上下文缓存 · {mode} · 本进程命中率 {total?Math.round((local+shared)*100/total)+'%':'—'}</summary>
    <div className="monitor-metrics">
      <div className="monitor-metric"><span>本机命中</span><strong>{number(local)}</strong><p>{number(s.entries)} 项 · {number(s.bytes/1048576)} MB</p></div>
      <div className="monitor-metric"><span>共享命中</span><strong>{number(shared)}</strong><p>Redis 异常 {number(s.errors??0)} {uiText('次', 'times')}</p></div>
      <div className="monitor-metric"><span>数据库加载正文</span><strong>{number(loaded)}</strong><p>按条目统计，权限和版本检查另计</p></div>
    </div>
    <p className="muted">当前后端进程启动以来的统计，包含所有工作区。</p>
  </details>;
}
type BudgetState = { context_cache?:CacheStats; can_manage?:boolean; unknown_reserved_tokens?:number; items: Account[]; total: number; active_executions: number; usage_unknown_executions: number; avg_reported_tokens_per_second_60s: number; policy: { [key:string]:number; concurrency: number; daily_tokens: number; hour_tokens: number; minute_tokens: number } };
const labels: Record<string, string> = { workspace: '工作区日额度', background_memory: '自动记忆日额度', project: '项目', task: '任务', agent: 'Agent', conversation: '会话', skill: 'Skill 单次调用' };
const number = (value?: number | null) => value == null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 1 });

export default function TokenBudgetPanel({ refresh = 0 }: { refresh?: number }) {
  return <ScopedBudgetPanel key={getActiveWorkspaceId() ?? 'default'} refresh={refresh}/>;
}

const categories=[
  ['工作区与限流',{daily_tokens:'每日总量',hour_tokens:'滚动一小时',minute_tokens:'突发容量',refill_tokens:'每分钟补充',concurrency:'最大并发',interactive_percent:'交互预留 %'}],
  ['Agent 与资源',{agent_hour:'每 Agent 滚动一小时',agent_burst:'每 Agent 突发容量',agent_refill:'每 Agent 每分钟补充',agent_concurrency:'每 Agent 并发',project_tokens:'项目每日',task_tokens:'任务每日',session_tokens:'会话每日'}],
  ['执行与上下文',{run_initial:'任务初始额度',run_max:'单次执行上限',loop_tokens:'每轮上限',max_loops:'最大轮数',tool_calls:'每轮工具次数',stall_limit:'连续重复工具次数',context_tokens:'上下文容量',compact_at_tokens:'压缩阈值',output_tokens:'单轮输出上限与预留'}]
] as const;
function BudgetSettings({policy,done}:{policy:BudgetState['policy'];done:()=>void}){
  const uiText = useTranslation();
  const [draft,setDraft]=useState<Record<string,number>|null>(null);
  const [status,setStatus]=useState('');
  const [busy,setBusy]=useState(false);
  return <div style={{marginBlock:12}}>
    <button className="btn btn-sm" disabled={busy} onClick={()=>{
      setStatus('');
      setDraft(draft?null:Object.fromEntries(categories.flatMap(([,fields])=>Object.keys(fields).map(k=>[k,policy[k]]))));
    }}>{draft?'取消调整':'调整预算策略'}</button>
    {draft&&<form onSubmit={async e=>{
      e.preventDefault();if(busy)return;setBusy(true);setStatus('');
      try{
        const response=await fetch('/api/observability/budgets/policy',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(draft)});
        const result=await response.json();
        if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'保存失败');
        setDraft(null);setStatus('已保存，下次申请额度时生效');done();
      }catch(error){setStatus((error as Error).message);}finally{setBusy(false);}
    }}>
      {categories.map(([title,fields])=><fieldset disabled={busy} key={title} style={{border:'1px solid #b5d8cb',borderRadius:12,marginBlock:12,padding:14,minWidth:0}}>
        <legend>{title}</legend>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(min(162px,100%),1fr))',gap:12}}>
          {Object.entries(fields).map(([key,label])=><label key={key} style={{display:'grid',gap:4,fontSize:12}}>{label}
            <input required className="input" type="number" min={key==='interactive_percent'?0:1} step={1}
              value={Number.isFinite(draft[key])?draft[key]:''} onChange={e=>setDraft({...draft,[key]:e.target.valueAsNumber})}/>
          </label>)}
        </div>
      </fieldset>)}
      <p className="muted">Agent 日额度在各自的执行设置中调整。压缩阈值与输出预留之和不能超过上下文容量。</p>
      <button type="submit" disabled={busy} className="btn btn-primary">{busy?uiText('保存中…', 'Saving…'):'保存工作区策略'}</button>
    </form>}
    {status&&<p role="status">{status}</p>}
  </div>;
}

function ScopedBudgetPanel({ refresh }: { refresh: number }) {
  const uiText = useTranslation();
  const [revision,reload]=useState(0);
  const [page, setPage] = useState(0);
  const [scope, setScope] = useState('all');
  const [loaded, setLoaded] = useState<{ key: string; data: BudgetState } | null>(null);
  const [error, setError] = useState('');
  const generation = useRef(0);
  const query = `scope=${scope}&limit=20&offset=${page * 20}`;
  const endpoint = scope === 'skill' ? `/api/observability/budgets/skills?limit=20&offset=${page * 20}` : `/api/observability/budgets?${query}`;
  const data = loaded?.key === query ? loaded.data : null;
  useEffect(() => {
    let active = true;
    const load = () => {
      const current = ++generation.current;
      safeFetch(endpoint).then(result => {
        if (!active || current !== generation.current) return;
        if (!result.ok) throw new Error(result.error || '预算读取失败');
        setLoaded({ key: query, data: result.data }); setError('');
      }).catch(reason => { if (active && current === generation.current) setError(String(reason.message || reason)); });
    };
    load(); const timer = window.setInterval(load, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [query, endpoint, refresh, revision]);
  return <section className="monitor-panel" aria-label={uiText('执行预算', 'Execution budget')}>
    <div className="section-header"><div><h3>{uiText('执行预算', 'Execution budget')}</h3><p className="muted">当前工作区 · 每5秒刷新 · 北京时间零点恢复日额度</p></div>
      <select className="input" aria-label="预算层级" value={scope} onChange={event => { setPage(0); setScope(event.target.value); }}>
        <option value="all">全部层级</option>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></div>
    {scope!=='skill'&&data?.can_manage&&data.context_cache&&<CacheSummary stats={data.context_cache}/>}
    {scope!=='skill'&&data?.can_manage&&<BudgetSettings policy={data.policy} done={()=>reload(x=>x+1)}/>}
    {error && <p role="alert">{error}</p>}
    {scope !== 'skill' && <div className="monitor-metrics">
      <div className="monitor-metric"><span>活动执行 / 并发上限</span><strong>{number(data?.active_executions)} / {number(data?.policy.concurrency)}</strong><p>包括已领取的执行预留</p></div>
      <div className="monitor-metric"><span>近60秒上报平均 Token/s</span><strong>{number(data?.avg_reported_tokens_per_second_60s)}</strong><p>按真实回执入账时间，不代表逐字生成速度</p></div>
      <div className="monitor-metric"><span>用量待核实的执行</span><strong>{number(data?.usage_unknown_executions)}</strong><p>历史未核实预留 {number(data?.unknown_reserved_tokens)} Token</p></div>
      <div className="monitor-metric"><span>工作区每日总额度</span><strong>{number(data?.policy.daily_tokens)}<small>Token</small></strong><p>按北京时间零点切换，跨日保留历史</p></div>
    </div>}
    <p className="muted">{scope === 'skill' ? '每次调用独立分配；用量为运行时上报区间差，不能冒充提供商逐Skill精确计量。未登记的CLI内部调用不推断。' : `每分钟补充 ${number(data?.policy.refill_tokens)} · 突发容量 ${number(data?.policy.minute_tokens)} · 滚动一小时 ${number(data?.policy.hour_tokens)} Token。跨层级包含同一次用量，请勿相加。`}</p>
    <div className="monitor-table-wrap"><table className="monitor-table"><thead><tr><th>{uiText('层级 / 对象', 'Level / object')}</th><th>{scope === 'skill' ? '本次上限（Token）' : '每日上限（Token）'}</th><th>{scope === 'skill' ? '区间用量（Token）' : '已用（Token）'}</th><th>{scope === 'skill' ? '目标输出（Token）' : '执行预留（Token）'}</th><th>{scope === 'skill' ? '本次剩余（Token）' : '可分配（Token）'}</th></tr></thead><tbody>
      {data?.items.map(row => <tr key={`${row.scope}:${row.scope_id}`}><td><strong>{row.name}</strong><div className="muted">{labels[row.scope] || row.scope} · {row.scope_id}{row.status ? ` · ${row.status === 'active' ? '执行中' : row.status === 'finished' ? '已结束' : '用量待核实'}` : ''}</div></td><td>{number(row.limit_tokens)}</td><td>{number(row.used_tokens)}</td><td>{number(scope === 'skill' ? row.output_tokens : row.reserved_tokens)}</td><td>{number(row.remaining_tokens)}</td></tr>)}
      {!data?.items.length && <tr><td colSpan={5} className="monitor-empty">{data ? '暂无预算记录；首次实际执行后产生，历史用量未猜测回填。' : '正在读取预算…'}</td></tr>}
    </tbody></table></div>
    <div className="monitor-pagination"><span>{uiText('共', 'Total')} {data?.total ?? '—'} 条 · 第 {page + 1} {uiText('页', 'pages')}</span><div><button aria-label="预算 上一页" disabled={!page} onClick={() => setPage(value => value - 1)}>{uiText('上一页', 'Previous')}</button> <button aria-label="预算 下一页" disabled={!data || (page + 1) * 20 >= data.total} onClick={() => setPage(value => value + 1)}>{uiText('下一页', 'Next')}</button></div></div>
    <p className="muted">历史用量仅用于统计。待核实预留只占用对应周期。支持原生上限的接口在生成前限制输出。Codex 流式任务按可见文本触发中断，实际用量以回执为准。</p>
  </section>;
}
