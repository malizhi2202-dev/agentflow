import { useTranslation } from '../../language';
import { useEffect, useMemo, useState } from 'react';
import type { RuntimeRegistryRow } from '../../stores/runtimes';
import { useAuth } from '../../stores/auth';
import '../../styles/runtime-usage.css';

type TokenRow = {
  input_tokens: number; output_tokens: number;
  cache_read_tokens: number; cache_write_tokens: number;
  cost_usd_ticks: number;
  uncosted_input_tokens: number; uncosted_output_tokens: number;
  uncosted_cache_read_tokens: number; uncosted_cache_write_tokens: number;
};
type DailyRow = TokenRow & { runtime_id: string; date: string; provider: string; model: string };
type AgentRow = TokenRow & { agent_id: string; provider: string; model: string; task_count: number };
type HourRow = TokenRow & { hour: number; model: string; task_count: number };
type Report = { daily: DailyRow[]; agents: AgentRow[]; hours: HourRow[] };
type Tab = keyof Report;

const EMPTY_REPORT: Report = { daily: [], agents: [], hours: [] };
const n = (value: number) => value.toLocaleString('zh-CN');
const usd = (ticks: number) => `$${(ticks / 1e10).toFixed(4)}`;

export default function RuntimeUsagePanel({ runtime, onClose }: {
  runtime: RuntimeRegistryRow; onClose: () => void;
}) {
  const uiText = useTranslation();
  const userTimezone = useAuth((state) => state.currentUser?.timezone);
  const timezone = userTimezone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const [days, setDays] = useState(30);
  const [tab, setTab] = useState<Tab>('daily');
  const [report, setReport] = useState<Report>(EMPTY_REPORT);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setReport(EMPTY_REPORT);
    const query = new URLSearchParams({ days: String(days), tz: timezone });
    const base = `/api/runtimes/${runtime.id}/usage`;
    const load = async <T,>(path: string): Promise<T[]> => {
      const response = await fetch(`${base}${path}?${query}`, { signal: controller.signal });
      if (!response.ok) throw new Error(response.status === 404 ? '运行时已不可见' : '运行时用量读取失败');
      return response.json();
    };
    void Promise.all([
      load<DailyRow>(''), load<AgentRow>('/by-agent'), load<HourRow>('/by-hour'),
    ]).then(([daily, agents, hours]) => {
      setReport({ daily, agents, hours });
    }).catch((cause) => {
      if (!controller.signal.aborted) setError(cause?.message || '运行时用量读取失败');
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [runtime.id, days, timezone]);

  const totals = useMemo(() => report.daily.reduce((total, row) => ({
    input: total.input + row.input_tokens, output: total.output + row.output_tokens,
    unc: total.unc + row.uncosted_input_tokens + row.uncosted_output_tokens
      + row.uncosted_cache_read_tokens + row.uncosted_cache_write_tokens,
    cost: total.cost + row.cost_usd_ticks,
  }), { input: 0, output: 0, unc: 0, cost: 0 }), [report.daily]);
  const rows = report[tab];
  return <section aria-label="运行时用量详情" className="runtime-usage-panel">
    <header className="toolbar">
      <div>
        <strong>{runtime.display_name || `${runtime.machine_name || runtime.machine_id} · ${runtime.cli}`}</strong>
        <div className="text-muted">远程任务回传用量 · {timezone}</div>
      </div>
      <div style={{ flex: 1 }} />
      <label>时间范围 <select aria-label="用量时间范围" className="input" value={days}
        onChange={(event) => setDays(Number(event.target.value))}>
        <option value={7}>{uiText('近 7 天', 'Last 7 days')}</option><option value={30}>近 30 天</option><option value={90}>近 90 天</option>
      </select></label>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>关闭详情</button>
    </header>
    <div className="runtime-usage-stats">
      <div><span>输入 token</span><strong>{n(totals.input)}</strong></div>
      <div><span>输出 token</span><strong>{n(totals.output)}</strong></div>
      <div><span>{uiText('已报告成本', 'Reported cost')}</span><strong>{usd(totals.cost)}</strong></div>
      <div><span>{uiText('未计价 token', 'Unpriced tokens')}</span><strong>{n(totals.unc)}</strong></div>
    </div>
    <p className="text-muted">只统计该运行时完成并回传用量的远程任务；未回传的运行不会被当作零成本。已报告成本与未计价 token 分开显示。</p>
    <div className="toolbar" role="tablist" aria-label="用量维度">
      {([['daily', '每日'], ['agents', '按 Agent'], ['hours', '按小时']] as const).map(([key, label]) =>
        <button type="button" key={key} role="tab" aria-selected={tab === key}
          className={`btn btn-sm ${tab === key ? 'btn-primary' : 'btn-ghost'}`}
          onClick={() => setTab(key)}>{label}</button>)}
    </div>
    {error && <p role="alert" className="error">{error}</p>}
    {loading ? <p>正在读取用量…</p> : !error && rows.length === 0 ?
      <p>这段时间没有已回传的用量。</p> : !error && <div className="runtime-usage-table-wrap">
        <table aria-label="运行时用量表格">
          <thead><tr>
            <th>{tab === 'daily' ? uiText('日期', 'Date') : tab === 'agents' ? 'Agent' : '小时'}</th>
            <th>{uiText('模型', 'Model')}</th><th>{uiText('输入', 'Input')}</th><th>{uiText('输出', 'Output')}</th><th>{uiText('缓存读取', 'Cache reads')}</th><th>{uiText('缓存写入', 'Cache writes')}</th>
            <th>{uiText('已报告成本', 'Reported cost')}</th><th>{uiText('未计价 token', 'Unpriced tokens')}</th>{tab !== 'daily' && <th>{uiText('运行数', 'Runs')}</th>}
          </tr></thead>
          <tbody>{rows.map((row) => <tr key={tab === 'daily'
            ? `${(row as DailyRow).date}:${(row as DailyRow).provider}:${row.model}`
            : tab === 'agents' ? `${(row as AgentRow).agent_id}:${(row as AgentRow).provider}:${row.model}`
              : `${(row as HourRow).hour}:${row.model}`}>
            <td>{tab === 'daily' ? (row as DailyRow).date : tab === 'agents'
              ? `Agent #${(row as AgentRow).agent_id}` : `${String((row as HourRow).hour).padStart(2, '0')}:00`}</td>
            <td>{'provider' in row ? `${row.provider} / ` : ''}{row.model || '未标记'}</td>
            <td>{n(row.input_tokens)}</td><td>{n(row.output_tokens)}</td>
            <td>{n(row.cache_read_tokens)}</td><td>{n(row.cache_write_tokens)}</td>
            <td>{usd(row.cost_usd_ticks)}</td>
            <td>{n(row.uncosted_input_tokens + row.uncosted_output_tokens
              + row.uncosted_cache_read_tokens + row.uncosted_cache_write_tokens)}</td>
            {tab !== 'daily' && <td>{(row as AgentRow | HourRow).task_count}</td>}
          </tr>)}</tbody>
        </table>
      </div>}
  </section>;
}
