import { useTranslation } from '../../language';
import { BarChart3, Clock3, X } from 'lucide-react';

export interface GanttRunItem {
  id: number;
  run_id?: string;
  agent_id?: number | null;
  status?: string;
  summary?: string;
  started_at?: string | null;
  finished_at?: string | null;
  created_at?: string | null;
  usage_input_tokens?: number | null;
  usage_output_tokens?: number | null;
  usage_model?: string | null;
}

interface Props {
  open: boolean;
  runs: GanttRunItem[];
  agentNameById: (agentId?: number | null) => string;
  onClose: () => void;
}

export default function RunGanttModal({ open, runs, agentNameById, onClose }: Props) {
  const uiText = useTranslation();
  if (!open) return null;

  const parsed = runs.map((run) => {
    const startMs = Date.parse(run.started_at || run.created_at || '') || Date.now();
    const endMs = run.finished_at ? (Date.parse(run.finished_at) || startMs + 1000) : Math.max(startMs + 2000, Date.now());
    return { run, startMs, endMs: Math.max(startMs + 500, endMs), durationSec: Math.max(1, Math.round((endMs - startMs) / 1000)) };
  }).sort((a, b) => a.startMs - b.startMs);

  const minStart = parsed.length ? Math.min(...parsed.map((p) => p.startMs)) : 0;
  const maxEnd = parsed.length ? Math.max(...parsed.map((p) => p.endMs)) : 1;
  const totalSpan = Math.max(1000, maxEnd - minStart);

  return (
    <div className="af-overlay" role="dialog" aria-modal="true" aria-label={uiText('运行甘特时序图', 'Run timeline')} onClick={onClose}>
      <div className="af-modal" style={{ width: 'min(760px, 95vw)' }} onClick={(e) => e.stopPropagation()}>
        <div className="af-modal-head">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <BarChart3 size={16} color="var(--accent)" />
            <h2>{uiText('运行甘特时序图', 'Run timeline')}</h2>
            <span className="chip mono">{runs.length} 次运行</span>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭甘特图" onClick={onClose}>
            <X size={15} />
          </button>
        </div>

        {parsed.length === 0 ? (
          <p className="page-note" style={{ margin: '12px 0' }}>当前任务暂无运行记录，派发执行后可在此查看并行与串行耗时甘特条。</p>
        ) : (
          <div style={{ display: 'grid', gap: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              <span>起点 0s</span>
              <span>总跨度 {Math.round(totalSpan / 1000)}s</span>
            </div>
            {parsed.map(({ run, startMs, endMs, durationSec }) => {
              const leftPct = Math.min(92, Math.max(0, ((startMs - minStart) / totalSpan) * 100));
              const widthPct = Math.max(6, Math.min(100 - leftPct, ((endMs - startMs) / totalSpan) * 100));
              const barColor =
                run.status === 'failed' || run.status === 'error'
                  ? 'var(--danger, #b91c1c)'
                  : run.status === 'running' || run.status === 'queued'
                  ? 'var(--accent, #1d4ed8)'
                  : 'var(--success, #15803d)';
              return (
                <div key={run.id} style={{ border: '1px solid var(--border)', borderRadius: 8, padding: '8px 10px', background: 'var(--bg-surface, #fff)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, marginBottom: 6 }}>
                    <strong className="mono">#{run.id}</strong>
                    <span>{agentNameById(run.agent_id)}</span>
                    <span className="chip">{run.status || 'unknown'}</span>
                    {run.usage_model && <span className="chip mono">{run.usage_model}</span>}
                    <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 11, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      <Clock3 size={12} /> {durationSec}s
                    </span>
                  </div>
                  <div style={{ position: 'relative', height: 12, borderRadius: 6, background: 'var(--bg-muted, #e6e4dd)', overflow: 'hidden' }}>
                    <div
                      style={{
                        position: 'absolute',
                        left: `${leftPct}%`,
                        width: `${widthPct}%`,
                        top: 0,
                        bottom: 0,
                        borderRadius: 6,
                        background: barColor,
                      }}
                    />
                  </div>
                  {(run.usage_input_tokens != null || run.usage_output_tokens != null) && (
                    <div style={{ marginTop: 4, fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      {uiText('输入', 'Input')} {(run.usage_input_tokens || 0).toLocaleString()} · 输出 {(run.usage_output_tokens || 0).toLocaleString()} tokens
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
