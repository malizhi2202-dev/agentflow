import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Coins, RefreshCw, X } from 'lucide-react';

interface ModelBucket {
  provider: string;
  model: string;
  runs: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd_ticks: number;
}

interface UsageSummary {
  task_id: number;
  total_runs: number;
  reported_runs: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  total_tokens: number;
  cache_hit_ratio: number;
  cost_usd_ticks: number;
  cost_usd: number;
  by_model: ModelBucket[];
}

interface Props {
  open: boolean;
  taskId: number;
  onClose: () => void;
}

export default function TaskUsageModal({ open, taskId, onClose }: Props) {
  const uiText = useTranslation();
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetch(`/api/tasks/${taskId}/usage-summary`, { cache: 'no-store' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || '读取任务用量汇总失败');
      setSummary(data as UsageSummary);
    } catch (err: any) {
      setError(err?.message || '读取任务用量汇总失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) void load();
  }, [open, taskId]);

  if (!open) return null;

  return (
    <div className="af-overlay" role="dialog" aria-modal="true" aria-label="任务 Token 与缓存用量明细" onClick={onClose}>
      <div className="af-modal" style={{ width: 'min(680px, 95vw)' }} onClick={(e) => e.stopPropagation()}>
        <div className="af-modal-head">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Coins size={16} color="var(--accent)" />
            <h2>{uiText('Token / 缓存命中与成本明细', 'Token usage, cache hits and costs')}</h2>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()} disabled={loading}>
              <RefreshCw size={13} /> {uiText('刷新', 'Refresh')}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭用量弹窗" onClick={onClose}>
              <X size={15} />
            </button>
          </div>
        </div>

        {loading && !summary ? (
          <p className="page-note">正在汇总运行 Token 与缓存统计…</p>
        ) : error ? (
          <div role="alert" style={{ color: 'var(--danger, #b91c1c)', fontSize: 12.5 }}>{error}</div>
        ) : summary ? (
          <div style={{ display: 'grid', gap: 12 }}>
            <div className="grid g4">
              <div className="stat">
                <div className="stat-label">{uiText('总 Token', 'Total tokens')}</div>
                <div className="stat-value mono" style={{ fontSize: 18 }}>{summary.total_tokens.toLocaleString()}</div>
                <div className="stat-sub">{summary.reported_runs}/{summary.total_runs} 次运行上报</div>
              </div>
              <div className="stat">
                <div className="stat-label">输入 / 输出</div>
                <div className="stat-value mono" style={{ fontSize: 15 }}>
                  {summary.input_tokens.toLocaleString()} / {summary.output_tokens.toLocaleString()}
                </div>
                <div className="stat-sub">Prompt / Completion</div>
              </div>
              <div className="stat">
                <div className="stat-label">缓存命中率</div>
                <div className="stat-value mono" style={{ fontSize: 18 }}>{(summary.cache_hit_ratio * 100).toFixed(1)}%</div>
                <div className="stat-sub">读 {summary.cache_read_tokens.toLocaleString()} · 写 {summary.cache_write_tokens.toLocaleString()}</div>
              </div>
              <div className="stat">
                <div className="stat-label">估算成本</div>
                <div className="stat-value mono" style={{ fontSize: 18 }}>${summary.cost_usd.toFixed(4)}</div>
                <div className="stat-sub">{summary.cost_usd_ticks.toLocaleString()} μUSD</div>
              </div>
            </div>

            {summary.by_model.length > 0 ? (
              <table className="tbl compact" style={{ width: '100%', fontSize: 12 }}>
                <thead>
                  <tr>
                    <th>{uiText('模型', 'Model')}</th>
                    <th>{uiText('运行次数', 'Run count')}</th>
                    <th>{uiText('输入', 'Input')}</th>
                    <th>{uiText('输出', 'Output')}</th>
                    <th>{uiText('缓存读取', 'Cache reads')}</th>
                    <th>{uiText('费用 (USD)', 'Cost (USD)')}</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_model.map((row) => (
                    <tr key={`${row.provider}:${row.model}`}>
                      <td className="mono">{row.provider} · {row.model}</td>
                      <td className="mono">{row.runs}</td>
                      <td className="mono">{row.input_tokens.toLocaleString()}</td>
                      <td className="mono">{row.output_tokens.toLocaleString()}</td>
                      <td className="mono">{row.cache_read_tokens.toLocaleString()}</td>
                      <td className="mono">${(row.cost_usd_ticks / 1_000_000).toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="page-note" style={{ margin: 0 }}>暂无模型粒度计费记录（守护进程完成远程执行上报后自动汇总）。</p>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
