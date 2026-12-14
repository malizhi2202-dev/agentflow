import { useTranslation } from '../../language';
import { useEffect, useState, useRef } from 'react';
import { createPortal } from 'react-dom';
import { utcTimestamp } from '../../utils/utcTimestamp';
type Status = { running: boolean; paused_reasons: string[]; interval_seconds: number; budget?: { used: number | null; limit: number; resumes_at: string | null }; memory_counts: Record<string, number>; recent_conversations: { conversation_id: number; kind: string; last_attempt_at: string | null; next_attempt_at: string | null; error_code: string | null }[] };
const reasonLabels: Record<string, string> = { scheduler_disabled: '自动调度已关闭', extractor_unconfigured: '尚未配置抽取模型', memory_switch_paused: '记忆自动化已暂停', daily_budget_exhausted: '今日预算已用尽', token_budget_wait: '等待执行额度或窗口恢复', daily_call_limit: '今日调用额度已用尽', model_timeout: '模型响应超时', direct: '单聊', group: '群聊', task_run: '任务运行' };
const readable = (value: string) => reasonLabels[value] || value;
export default function MemoryAutomaticOverview({ selectedLayer, onLayerChange }: { selectedLayer?: string; onLayerChange?: (layer: string) => void }) {
  const uiText = useTranslation();
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState('');
  const requestSequence = useRef(0);
  useEffect(() => { const controller = new AbortController();
    let busy = false;
    const refresh = () => {
      if (busy || document.hidden) return;
      busy = true;
      const sequence = ++requestSequence.current; return fetch('/api/rsi/automatic-status', { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error('自动处理状态读取失败');
      const data = await response.json(); if (sequence !== requestSequence.current || controller.signal.aborted) return; setStatus(data); setError('');
    }).catch(error => { if (!controller.signal.aborted && sequence === requestSequence.current) setError(error.message); }).finally(() => { busy = false; }); };
    queueMicrotask(() => { if (!controller.signal.aborted) void refresh(); });
    document.addEventListener('visibilitychange', refresh);
    const timer = setInterval(refresh, 30000);
    return () => { document.removeEventListener('visibilitychange', refresh); clearInterval(timer); controller.abort(); };
  }, []);
  const statusAnchor = typeof document === 'undefined' ? null : document.querySelector('.approved-design-shell .app-top');
  const statusHeader = <div className={statusAnchor ? 'approved-memory-top-status' : 'section-header'}><strong>自动沉淀</strong><span role="status">{error || (status ? status.running ? '自动处理运行中' : `已暂停：${status.paused_reasons.map(readable).join('、')}` : <span className="af-busy-label">状态加载中…</span>)}</span>{status && status.interval_seconds > 0 && <span className="muted">轮询间隔 {status.interval_seconds} 秒</span>}</div>;
  return <section className="approved-memory-auto-overview" aria-label="记忆自动处理" style={{ display: 'grid', gap: 12 }}>
    {statusAnchor ? createPortal(statusHeader, statusAnchor) : statusHeader}
    <div className="approved-memory-stages" role="tablist" aria-label={uiText('记忆层级', 'Memory level')}>
      {[['L0', '对话记忆', '原始对话与消息证据'], ['L1', '原子记忆', '单点经验与事实'], ['L2', '场景记忆', '面向场景的可执行策略'], ['L3', '核心记忆', '跨场景复用的原则']].map(([layer, title, description], index) => <button type="button" role="tab" aria-selected={selectedLayer === layer} onClick={() => onLayerChange?.(layer)} key={layer} className="card card-pad approved-memory-stage"><b className="approved-layer-badge">{layer}</b><strong>{title} {layer}</strong><span>{layer === 'L0' ? `${status?.memory_counts.L0 ?? '—'} 个对话` : status ? `${status.memory_counts[layer] ?? 0} 条（含候选）` : '—'}</span><p className="muted">{description}</p></button>)}
    </div>
    <p className="approved-memory-explanation muted" style={{ margin: 0 }}>后台自动从会话和任务提取候选；候选经验证后生效。发布 Skill 与晋升审核独立于抽取。</p>
    {status?.budget && <p className="muted" style={{ margin: 0 }}>每日抽取额度（UTC 计日）：{status.budget.used ?? '用量不可见'} / {status.budget.limit} {uiText('次', 'times')}{status.budget.resumes_at && `；预计自动恢复：${utcTimestamp(status.budget.resumes_at).toLocaleString('zh-CN')}`}</p>}
    {status && <details><summary>最近自动处理记录（{status.recent_conversations.length}）</summary>{status.recent_conversations.map(row => <div className="action-row" key={row.conversation_id}><span>{uiText('会话 #', 'Session #')}{row.conversation_id} · {readable(row.kind)}</span><span>{row.error_code ? readable(row.error_code) : '无错误记录'} · {row.last_attempt_at || '尚未处理'}{row.next_attempt_at ? ` · 下次 ${row.next_attempt_at}` : ''}</span></div>)}</details>}
  </section>;
}
