import { useTranslation } from '../../language';
import { useControlPlane } from '../../stores/controlPlane';

export const NOT_PROVIDED = '未接入';

const LEASE_NAMES: Record<string, string> = {
  'cron-scheduler': '定时任务循环',
  'runtime-watcher': '运行时监控',
  'reconcile-loop': '调和循环',
};

export default function SchedulerBaseCard() {
  const uiText = useTranslation();
  const cluster = useControlPlane((state) => state.cluster);
  const leases = Object.entries(cluster?.leases || {});

  return <section className="panel" aria-label="调度底座">
    <div className="toolbar">
      <span className="section-title">调度概况</span>
      {cluster && <span className="chip mono">{cluster.deploy_mode}</span>}
    </div>
    {!cluster ? <p role="alert" className="page-note">暂无调度信息，请刷新重试。</p> : <>
      <dl style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 180px), 1fr))', gap: 12, margin: '12px 0' }}>
        {[
          ['当前副本', cluster.instance_id],
          ['队列深度', `${cluster.queue.total} 条（执行中 ${cluster.queue.leased}）`],
          ['租约有效期', `${cluster.lease_ttl_seconds} 秒`],
          ['活跃循环', `${leases.filter(([, lease]) => lease.active).length} 个`],
          ['调和退避', `${cluster.reconcile_backoff_rows} 行`],
          ['采样时间', new Date(cluster.checked_at).toLocaleString('zh-CN')],
        ].map(([label, value]) => <div key={label} style={{ background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 8, padding: 12, minWidth: 0 }}>
          <dt style={{ color: 'var(--text-muted)', fontSize: 12 }}>{label}</dt>
          <dd style={{ margin: '6px 0 0', fontSize: 14, overflowWrap: 'anywhere' }}>{value}</dd>
        </div>)}
      </dl>
      {Object.keys(cluster.queue.by_label || {}).length > 0 && <div className="toolbar" aria-label="按标签的队列数量">
        {Object.entries(cluster.queue.by_label).map(([label, count]) => <span className="chip" key={label}>{label || '未分类'} · {count}</span>)}
      </div>}
      {leases.length ? <div style={{ overflowX: 'auto', marginTop: 12 }}>
        <table className="tbl compact" aria-label="循环租约">
          <thead><tr><th>{uiText('循环', 'Loop')}</th><th>{uiText('持有副本', 'Replica holder')}</th><th>{uiText('状态', 'Status')}</th><th>{uiText('到期时间', 'Expires at')}</th></tr></thead>
          <tbody>{leases.map(([name, lease]) => <tr key={name}>
            <td>{LEASE_NAMES[name] || name}</td>
            <td>{lease.owner || '—'}</td>
            <td><span className={`chip ${lease.active ? 'ok' : 'warn'}`}>{lease.active ? '有效' : '已过期'}</span></td>
            <td>{lease.expires_at ? new Date(lease.expires_at).toLocaleString('zh-CN') : '—'}</td>
          </tr>)}</tbody>
        </table>
      </div> : <p className="page-note">暂无循环租约。</p>}
    </>}
  </section>;
}
