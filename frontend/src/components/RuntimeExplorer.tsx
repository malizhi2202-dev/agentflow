import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { Box, Bot, Code2, Layers, Monitor, MessageSquare, Sparkles, ChevronRight } from 'lucide-react';
import { safeFetch } from '../utils/requestDedup';
import type { RuntimeRegistryRow } from '../stores/runtimes';
import '../styles/runtime-explorer.css';

export function runtimeType(cli: string) {
  const key = cli.toLowerCase().replace(/[-_ ]/g, '');
  return ({ claude: 'Claude Code', claudecode: 'Claude Code', codex: 'Codex', codexcli: 'Codex', copilot: 'Copilot', githubcopilot: 'Copilot' } as Record<string, string>)[key] || cli;
}
const stateLabel = (value?: string) => ({ online: '在线', offline: '离线', unknown: '未知', registration_only: '仅注册信息', available: '可用', unavailable: '不可用', running: '运行中', stopped: '已停止', idle: '空闲', heartbeat: '心跳上报', probe: '探测' } as Record<string,string>)[value || 'unknown'] || value;
function ProviderIcon({ name }: { name: string }) { return name === 'Claude Code' ? <Sparkles/> : name === 'Copilot' ? <Bot/> : <Code2/>; }

export default function RuntimeExplorer({ rows, runtimeId, onSkills, onUsage }: {
  rows: RuntimeRegistryRow[]; runtimeId?: number; onSkills: (id: number) => void; onUsage: (id: number) => void;
}) {
  const uiText = useTranslation();
  const [type, setType] = useState('');
  const [selected, setSelected] = useState<number | undefined>(runtimeId);
  const [tab, setTab] = useState('overview');
  const [message, setMessage] = useState('');
  const preferred = rows.find(row => row.mine && runtimeType(row.cli) === 'Codex' && row.status === 'online') || rows.find(row => row.mine && row.status === 'online') || rows[0];
  const effectiveType = type || runtimeType(rows.find(row => row.id === selected)?.cli || preferred?.cli || '');
  const active = rows.find(row => row.id === selected) || (!runtimeId ? rows.find(row => row.mine && runtimeType(row.cli) === effectiveType) || rows.find(row => runtimeType(row.cli) === effectiveType) : undefined);
  const [skillReport, setSkillReport] = useState<{ runtimeId: number; skills: { key: string; name: string; description?: string }[] } | null>(null);
  useEffect(() => { let valid = true; setSkillReport(null);
    if (active?.mine) safeFetch(`/api/runtimes/${active.id}/local-skills`).then(result => {
      if (valid && result.ok && result.data?.status === 'completed') setSkillReport({ runtimeId: active.id, skills: result.data.skills || [] });
    }).catch(() => {});
    return () => { valid = false; };
  }, [active?.id, active?.mine]);
  const skills = skillReport?.runtimeId === active?.id ? skillReport?.skills : undefined;
  const types = [...new Set(rows.map(row => runtimeType(row.cli)))];
  const instances = rows.filter(row => !effectiveType || runtimeType(row.cli) === effectiveType);
  const instanceButton = (row: RuntimeRegistryRow) => <button key={row.id} className="runtime-instance" aria-pressed={active?.id === row.id} onClick={() => { setSelected(row.id); setMessage(''); }}>
    <div className="runtime-instance-title"><strong>{row.custom_name || row.machine_name || row.machine_id}</strong><ChevronRight size={15}/></div>
    <span>{row.host_kind === 'server_shared' ? '共享路由' : uiText('本机执行器', 'Local runner')} · {row.protocol_family}</span>
    <small className={`runtime-availability ${row.availability === 'online' ? 'is-online' : ''}`}><i/>{row.availability === 'unknown' ? '未探测' : stateLabel(row.availability)}<span>会话未知</span></small>
  </button>;
  return <div className="runtime-explorer">
    <section className="runtime-metrics" aria-label="接入概览"><div><Layers/><strong>{types.length} 种运行时</strong><span>工具类型</span></div><div><Monitor/><strong>{rows.length} 个接入实例</strong><span>{uiText('已注册环境', 'Registered environments')}</span></div><div><MessageSquare/><strong>{rows.filter(row => row.availability === 'online').length} 个在线</strong><span>接入可用 · 执行状态单独上报</span></div></section>
    <section aria-label="运行时实例浏览" className="runtime-columns">
      <nav aria-label="运行时类型"><h3>{uiText('运行时类型（', 'Runtime types (')}{types.length}）</h3>
        {types.map(value => <button key={value} aria-pressed={effectiveType === value} onClick={() => { setType(value); setSelected(undefined); }}><span className={`runtime-provider-icon provider-${value.toLowerCase().replace(/ /g, '-')}`}><ProviderIcon name={value}/></span>{value || '全部类型'}<small>{rows.filter(row => !value || runtimeType(row.cli) === value).length} 个实例</small></button>)}
      </nav>
      <div aria-label="运行时实例" className="runtime-instances"><h3>{effectiveType || '全部运行时'}{uiText('的接入实例（', ' connections (')}{instances.length}）</h3>
        {instances.filter(row => row.status !== 'offline').map(instanceButton)}
        {instances.some(row => row.status === 'offline') && <details><summary>离线与历史实例（{instances.filter(row => row.status === 'offline').length}）</summary>{instances.filter(row => row.status === 'offline').map(instanceButton)}</details>}
        {!instances.length && <p>暂无注册实例</p>}
      </div>
      <article className="runtime-detail">
        {active ? <><div className="runtime-detail-title"><span className="runtime-detail-provider"><ProviderIcon name={runtimeType(active.cli)}/></span><div><small>{runtimeType(active.cli)}</small><h2>{active.custom_name || active.machine_name}</h2></div></div>
          <dl className="runtime-summary-fields"><dt>{uiText('版本', 'Version')}</dt><dd>{active.version || '未上报'}</dd><dt>{uiText('机器', 'Machine')}</dt><dd>{active.machine_name || active.machine_id}</dd><dt>{uiText('协议', 'Protocol')}</dt><dd>{active.protocol_family} · <span className="mono">{active.cli}</span></dd><dt>{uiText('详情链接', 'Details link')}</dt><dd><a href={`/runtimes/${active.id}`}>/runtimes/{active.id}</a> <button className="btn btn-ghost btn-sm" onClick={async () => { try { await navigator.clipboard.writeText(`${location.origin}/runtimes/${active.id}`); setMessage('已复制详情链接'); } catch { setMessage('复制失败'); } }}>{uiText('复制', 'Copy')}</button></dd></dl>
          <div role="tablist" aria-label="运行时详情" className="runtime-detail-tabs">{[['overview','概览'],['models',`模型 ${active.models.length}`],['skills','Skills'],['executions','执行记录']].map(([value,label]) => <button key={value} role="tab" aria-selected={tab === value} onClick={() => setTab(value)}>{label}</button>)}</div>
          <section role="tabpanel">
            {tab === 'overview' && <><h3>{uiText('常用模型', 'Common models')} <button className="btn btn-ghost btn-sm" onClick={() => setTab('models')}>查看全部</button></h3>{active.models.slice(0, 2).map(model => <div className="runtime-model" key={model}><Box size={18}/> {model}</div>)}{!active.models.length && <p className="muted">模型目录未上报</p>}<h3 className="runtime-skills-heading">Skills <button className="btn btn-ghost btn-sm" onClick={() => setTab('skills')}>查看技能</button></h3>{skills?.length ? skills.slice(0,3).map(skill => <div className="runtime-skill-preview" key={skill.key}><Code2 size={18}/><div><strong>{skill.name}</strong><p>{skill.description || '未提供说明'}</p></div></div>) : <p className="muted">{active.mine ? '尚无可用的技能上报' : '共享实例未授权读取本机技能'}</p>}<details className="runtime-status-details"><summary>接入与进程状态</summary><dl><dt>{uiText('注册', 'Registration')}</dt><dd>已注册</dd><dt>{uiText('可用性', 'Availability')}</dt><dd>{stateLabel(active.availability)}</dd><dt>{uiText('检查来源', 'Check source')}</dt><dd>{active.availability_source ? stateLabel(active.availability_source) : uiText('未上报', 'Not reported')}</dd><dt>{uiText('检查时间', 'Checked at')}</dt><dd>{active.availability_checked_at || '未上报'}</dd><dt>{uiText('进程状态', 'Process status')}</dt><dd>{stateLabel(active.process_state)}</dd><dt>{uiText('活动会话', 'Active sessions')}</dt><dd>未知（未提供实例活动会话来源）</dd><dt>{uiText('配置来源', 'Configuration source')}</dt><dd>{active.source_file || '未上报'}</dd></dl></details><button className="btn" onClick={() => onUsage(active.id)}>查看用量详情</button></>}
            {tab === 'models' && <><h3>{uiText('上报模型目录', 'Reported models')}</h3>{active.models.map(model => <div className="runtime-model" key={model}>{model}</div>)}{!active.models.length && <p>{active.models_error || '此实例未上报模型目录'}</p>}</>}
            {tab === 'skills' && <><h3>{uiText('本机 SKILL.md 技能', 'Local SKILL.md skills')}</h3><p>从所选运行时机器读取真实技能清单。</p>{active.mine ? <button className="btn" disabled={active.status !== 'online'} onClick={() => onSkills(active.id)}>读取本机技能</button> : <p>共享实例未授权读取本机技能。</p>}</>}
            {tab === 'executions' && <><h3>{uiText('实例执行记录', 'Instance runs')}</h3><p>当前注册表未提供可关联到此实例的执行记录。下方高级区保留历史导入日志；它们不能用于判断此实例的实时进程。</p><button className="btn" onClick={() => onUsage(active.id)}>查看实例用量记录</button></>}
          </section><p role="status">{message}</p>
        </> : <p>{runtimeId ? '指定实例不存在或无权访问' : '选择实例查看模型、技能和执行情况'}</p>}
      </article>
    </section>
  </div>;
}
