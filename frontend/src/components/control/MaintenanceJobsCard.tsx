import { useControlPlane } from '../../stores/controlPlane';

function lastReconcile(reconcile: any[]): { at: string; text: string; who: string } | null {
  if (!Array.isArray(reconcile) || reconcile.length === 0) return null;
  const row: any = reconcile[0] || {};
  const at = row.timestamp || row.created_at || '';
  const text = row.detail || row.message || row.action || '';
  const who = row.user_name || row.user_id || '';
  if (!at && !text) return null;
  return { at, text, who };
}

export default function MaintenanceJobsCard() {
  const { reconcile } = useControlPlane();
  const last = lastReconcile(reconcile as any[]);

  return (
    <section className="panel" aria-label="维护作业">
      <div className="toolbar">
        <span className="section-title">维护作业</span>
        <span className="chip warn">暂不可用</span>
      </div>
      <p className="page-note">维护作业暂不可用。</p>

      <div className="section-title" style={{ marginTop: 10 }}>最近一次调和结果</div>
      {last ? (
        <p className="page-note" role="status">
          {last.at || '—'}{last.who ? ` · ${last.who}` : ''}{last.text ? ` · ${last.text}` : ''}
        </p>
      ) : (
        <p className="page-note" role="status">暂无调和记录。</p>
      )}
    </section>
  );
}
