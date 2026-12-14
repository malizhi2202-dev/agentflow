import { useTranslation } from '../language';
import { useEffect, useState } from 'react'

interface Decision {
  incident?: string
  run_id: number
  task_id: number
  agent_id: number
  action: string
  attempt: number
  report: {reason?: string; coordination?: string; next?: string; evidence?: string; lesson?: string;check?:string;model?:string;source_run?:number
    gap?:string; approval_id?:number; resumed_run?:number; recovery?:{label:string; strategy:string;lead?:number;status?:string;advice?:string;opinions?:{agent:number;advice:string}[]}}
  skill_id?: number
  lesson: string
  verified_scene_id?: number
}
const titles: Record<string,string> = {
  rework:'独立复核退回', feedback:'评审已回复，等待修改',
  continue:'已派发续跑', review:'待验收', blocked:'需要处理', limit:'已达续跑上限',
  stalled:'无进展，已暂停', missing_report:'缺少有效回执', missing_evidence:'缺少证据',
}
const labels: Record<string,string> = {pending:'待审核', published:'已补充', withdrawn:'已撤回'}
const consult: Record<string,string> = {pending:'待诊断',started:'只读诊断中',advised:'已提出建议',fallback:'未取得建议，采用内置方案',suggested:'历史记录分析'}

export default function DeliveryPanel({projectId}: {projectId: number}) {
  const uiText = useTranslation();
  const [data, setData] = useState<{enabled:boolean; auto_learn:boolean; records:Decision[]
    live?:{task:number;run:number;agent:number;status:string;heartbeat:number|null;tokens:number|null;milestones:number|null}[]
    coordination?:{options:{id:number;name:string}[];experts:number[];prioritize:boolean}}>()
  const config = data?.coordination
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function refresh(body?: object) {
    const url = '/api/projects/' + projectId + '/delivery'
    setBusy(true)
    setError('')
    try {
      if (body) {
        const saved = await fetch(url, {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
        if (!saved.ok) throw new Error((await saved.json()).detail || '保存失败')
      }
      const response = await fetch(url)
      if (!response.ok) throw new Error('暂时无法读取交付记录')
      setData(await response.json())
    } catch (e) {
      setError(e instanceof Error ? e.message : '操作失败')
    } finally { setBusy(false) }
  }
  useEffect(() => { void refresh() }, [projectId])
  useEffect(() => {
    if (!data?.enabled || busy) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        if (document.visibilityState === 'visible') {
          const result = await fetch('/api/projects/' + projectId + '/delivery', {signal:controller.signal,cache:'no-store'})
          if (!result.ok) throw new Error('监督状态暂时无法同步')
          const current = await result.json()
          if (!controller.signal.aborted) { setData(current); setError('') }
        } else if (!controller.signal.aborted) setData({...data})
      } catch {
        if (!controller.signal.aborted) {setError('监督状态暂时无法同步，显示上次结果');setData({...data})}
      }
    }, data.live?.length ? 15000 : 60000)
    return () => {window.clearTimeout(timer);controller.abort()}
  }, [projectId,data,busy])
  return <section style={{border:'1px solid var(--border)',borderRadius:14,padding:16,display:'grid',gap:10,
    background:'linear-gradient(120deg,rgba(16,185,129,.1),transparent)',overflowWrap:'anywhere'}}>
    <div style={{display:'flex',alignItems:'center',gap:12,flexWrap:'wrap'}}>
      <strong style={{marginRight:'auto'}}>自主交付监督</strong>
      <button disabled={busy} onClick={()=>refresh()}>{busy?'同步中…':uiText('刷新', 'Refresh')}</button>
      {data && <label><input type="checkbox" checked={data.enabled} disabled={busy}
        onChange={e=>refresh({enabled:e.target.checked})}/> {data.enabled?uiText('已开启', 'Enabled'):'开启监督'}</label>}
    </div>
    <small>仅监督你发起的指定 Agent 任务。每项最多自动续跑 3 次，验收仍需复核。关闭后不再追加续跑。</small>
    {data?.enabled && <label><input type="checkbox" checked={data.auto_learn} disabled={busy}
      onChange={e=>refresh({enabled:true,auto_learn:e.target.checked})}/> 自动复盘与项目负责人只读诊断（消耗模型额度），复核后补充项目 Skill</label>}
    {data?.enabled && config && <>
      <label><input type="checkbox" checked={config.prioritize} disabled={busy}
        onChange={e=>refresh({experts:config.experts,prioritize:e.target.checked})}/> 优先执行能解锁更多后续任务的前置任务</label>
      {data.auto_learn && <details>
        <summary style={{cursor:'pointer'}}>协作专家 · 已选 {config.experts.length} / 2</summary>
        <p style={{fontSize:13}}>总控诊断前并行征询，每位最多调用一次模型。执行者与总控自动排除。</p>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(min(100%,190px),1fr))',gap:8,maxHeight:190,overflowY:'auto'}}>
          {config.options.map(a=><label key={a.id}><input type="checkbox" checked={config.experts.includes(a.id)}
            disabled={busy || (config.experts.length>=2 && !config.experts.includes(a.id))}
            onChange={e=>refresh({prioritize:config.prioritize,experts:e.target.checked?[...config.experts,a.id]:config.experts.filter(id=>id!==a.id)})}/> {a.name} · #{a.id}</label>)}
        </div>
      </details>}
    </>}
    {error && <div role="alert">{error}</div>}
    {data?.live?.map(row=><div key={'live-'+row.run} style={{display:'flex',gap:10,flexWrap:'wrap',alignItems:'center'}}>
      <strong>#{row.task} · {row.status}</strong><small>{uiText('运行 #', 'Run #')}{row.run} · Agent #{row.agent}</small>
      {row.heartbeat!=null && <small>心跳 {row.heartbeat} 秒前</small>}
      {row.tokens!=null && <small>{row.tokens.toLocaleString()} Token</small>}
      {row.milestones!=null && <small>进展信号 {row.milestones} {uiText('次', 'times')}</small>}
    </div>)}
    {data && !data.records.length && <small>暂无监督回执</small>}
    {data?.records.map(d=><details key={d.incident ?? d.run_id} style={{borderTop:'1px solid var(--border)',paddingTop:8}}>
      <summary style={{cursor:'pointer'}}>{uiText('任务 #', 'Task #')}{d.task_id} · 运行 #{d.run_id} · {d.report.coordination || titles[d.action] || d.action}
        {d.report.coordination && d.report.resumed_run && ' · 已续跑 #' + d.report.resumed_run}
        {!d.report.coordination && d.report.recovery && ' · ' + d.report.recovery.label}
        {d.skill_id ? ' · Skill #' + d.skill_id + ' ' + (labels[d.lesson] || '仅记录') : ''}</summary>
      <div style={{display:'grid',gap:8,fontSize:13,padding:'10px 0'}}>
        <small>Agent #{d.agent_id} · {d.incident ? '平台自动归类 · 内置排障提示' : '第 ' + d.attempt + ' 轮'}</small>
        {d.verified_scene_id && <small>由场景运行 #{d.verified_scene_id} 复核</small>}
        {d.report.reason && <div>{uiText('原因', 'Reason')}　{d.report.reason}</div>}
        {d.report.approval_id && <a href="/approvals">查看审批 #{d.report.approval_id} {d.report.resumed_run && ' · 已恢复运行 #' + d.report.resumed_run}</a>}
        {d.report.gap && <div>未满足条件　{d.report.gap}</div>}
        {d.report.recovery && <div style={{borderLeft:'3px solid var(--border)',paddingLeft:10,display:'grid',gap:6}}>
          <strong>{d.report.recovery.label} {d.report.recovery.lead && ' · 总控 #' + d.report.recovery.lead} {consult[d.report.recovery.status || '']}</strong>
          <div>处理方案　{d.report.recovery.strategy}</div>
          {d.report.recovery.opinions?.map(o=><div key={o.agent}>专家 #{o.agent}　{o.advice}</div>)}
          {d.report.recovery.advice && <div>总控建议　{d.report.recovery.advice}</div>}
        </div>}
        {d.report.evidence && <div>证据　{d.report.evidence}</div>}
        {d.report.next && <div>{uiText('下一步', 'Next')}　{d.report.next}</div>}
        {d.report.check && <div>内置提示　{d.report.check}</div>}
        {d.report.lesson && <div>Agent 复盘　{d.report.lesson}</div>}
        {d.report.model && <small>复盘模型 {d.report.model} {uiText('· 来源运行 #', '· Source run #')}{d.report.source_run}</small>}
        {d.skill_id && ['pending','published'].includes(d.lesson) && <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>
          {d.lesson === 'pending' && <button disabled={busy}
            onClick={()=>refresh({incident:d.incident,run_id:d.run_id,lesson:'published'})}>已核实，补充到本项目 Skill</button>}
          <button disabled={busy} onClick={()=>refresh({incident:d.incident,run_id:d.run_id,lesson:'withdrawn'})}>
            {d.lesson === 'pending'?'驳回':'撤回补充'}</button>
        </div>}
      </div>
    </details>)}
  </section>
}
