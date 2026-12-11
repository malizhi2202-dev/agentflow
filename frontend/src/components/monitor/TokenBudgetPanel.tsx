import { useEffect, useRef, useState } from 'react';
import { safeFetch } from '../../utils/requestDedup';
import { getActiveWorkspaceId } from '../../lib/workspaceContext';

type Account = { scope: string; scope_id: string; name: string; limit_tokens: number; used_tokens: number | null; reserved_tokens: number; remaining_tokens: number | null; output_tokens?: number; status?: string };
type BudgetState = { items: Account[]; total: number; active_executions: number; usage_unknown_executions: number; avg_reported_tokens_per_second_60s: number; policy: { concurrency: number; daily_tokens: number; hour_tokens: number; minute_tokens: number } };
const labels: Record<string, string> = { workspace: '工作区日额度', background_memory: '自动记忆日额度', project: '项目', task: '任务', agent: 'Agent', conversation: '会话', skill: 'Skill 单次调用' };
const number = (value?: number | null) => value == null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 1 });

export default function TokenBudgetPanel({ refresh = 0 }: { refresh?: number }) {
  return <ScopedBudgetPanel key={getActiveWorkspaceId() ?? 'default'} refresh={refresh}/>;
}

function ScopedBudgetPanel({ refresh }: { refresh: number }) {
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
  }, [query, endpoint, refresh]);
  return <section className="monitor-panel" aria-label="执行预算">
    <div className="section-header"><div><h3>执行预算</h3><p className="muted">当前工作区 · 每5秒刷新 · 累计额度与单次执行额度分别控制</p></div>
      <select className="input" aria-label="预算层级" value={scope} onChange={event => { setPage(0); setScope(event.target.value); }}>
        <option value="all">全部层级</option>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></div>
    {error && <p role="alert">{error}</p>}
    {scope !== 'skill' && <div className="monitor-metrics">
      <div className="monitor-metric"><span>活动执行 / 并发上限</span><strong>{number(data?.active_executions)} / {number(data?.policy.concurrency)}</strong><p>包括已领取的执行预留</p></div>
      <div className="monitor-metric"><span>近60秒上报平均 Token/s</span><strong>{number(data?.avg_reported_tokens_per_second_60s)}</strong><p>按真实回执入账时间，不代表逐字生成速度</p></div>
      <div className="monitor-metric"><span>用量待核实的执行</span><strong>{number(data?.usage_unknown_executions)}</strong><p>保守保留预留，未当作零消费</p></div>
      <div className="monitor-metric"><span>工作区每日总额度</span><strong>{number(data?.policy.daily_tokens)}<small>Token</small></strong><p>UTC日切换；分钟、小时使用滑动窗口</p></div>
    </div>}
    <p className="muted">{scope === 'skill' ? '每次调用独立分配；用量为运行时上报区间差，不能冒充提供商逐Skill精确计量。未登记的CLI内部调用不推断。' : `每分钟 ${number(data?.policy.minute_tokens)} Token · 每小时 ${number(data?.policy.hour_tokens)} Token。跨层级包含同一次用量，请勿相加。`}</p>
    <div className="monitor-table-wrap"><table className="monitor-table"><thead><tr><th>层级 / 对象</th><th>{scope === 'skill' ? '本次上限（Token）' : '累计上限（Token）'}</th><th>{scope === 'skill' ? '区间用量（Token）' : '已用（Token）'}</th><th>{scope === 'skill' ? '目标输出（Token）' : '执行预留（Token）'}</th><th>{scope === 'skill' ? '本次剩余（Token）' : '可分配（Token）'}</th></tr></thead><tbody>
      {data?.items.map(row => <tr key={`${row.scope}:${row.scope_id}`}><td><strong>{row.name}</strong><div className="muted">{labels[row.scope] || row.scope} · {row.scope_id}{row.status ? ` · ${row.status === 'active' ? '执行中' : row.status === 'finished' ? '已结束' : '用量待核实'}` : ''}</div></td><td>{number(row.limit_tokens)}</td><td>{number(row.used_tokens)}</td><td>{number(scope === 'skill' ? row.output_tokens : row.reserved_tokens)}</td><td>{number(row.remaining_tokens)}</td></tr>)}
      {!data?.items.length && <tr><td colSpan={5} className="monitor-empty">{data ? '暂无预算记录；首次实际执行后产生，历史用量未猜测回填。' : '正在读取预算…'}</td></tr>}
    </tbody></table></div>
    <div className="monitor-pagination"><span>共 {data?.total ?? '—'} 条 · 第 {page + 1} 页</span><div><button aria-label="预算 上一页" disabled={!page} onClick={() => setPage(value => value - 1)}>上一页</button> <button aria-label="预算 下一页" disabled={!data || (page + 1) * 20 >= data.total} onClick={() => setPage(value => value + 1)}>下一页</button></div></div>
    <p className="muted">本账本从策略启用后开始记录，沿用已有 Agent 累计基线。压缩不清零累计用量；CLI原生输出与压缩控制按实际探测能力启用。</p>
  </section>;
}
