import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { Bell } from 'lucide-react';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface Alert {
  id: string;
  alert_type: string;
  severity: string;
  title: string;
  message: string;
  entity_type: string;
  entity_id: number;
  metadata: Record<string, any>;
  timestamp: string;
  acknowledged: boolean;
}

const ALERT_TYPE_NAMES: Record<string, string> = {
  token_exceeded: 'Token 超限',
  agent_dead: 'Agent 宕机',
  execution_failed: '执行失败',
};

export default function AlertsPage() {
  const uiText = useTranslation();
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [unackCount, setUnackCount] = useState(0);
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [loading, setLoading] = useState(true);
  const pagination = useClientPagination(alerts, 20, typeFilter);

  const fetchAlerts = () => {
    let url = '/api/alerts?limit=100';
    if (typeFilter !== 'all') url += `&alert_type=${typeFilter}`;
    fetch(url)
      .then((r) => r.json())
      .then((d) => {
        setAlerts(d.alerts || []);
        setUnackCount(d.unacknowledged_count ?? (d.alerts || []).filter((a: Alert) => !a.acknowledged).length);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  };

  useEffect(() => {
    fetchAlerts();
    const t = setInterval(fetchAlerts, 15000);
    return () => clearInterval(t);
  }, [typeFilter]);

  const acknowledgeOne = (id: string) => {
    fetch(`/api/alerts/${id}/acknowledge`, { method: 'POST' })
      .then((r) => r.json())
      .then(() => fetchAlerts());
  };

  const acknowledgeAll = () => {
    fetch('/api/alerts/acknowledge-all', { method: 'POST' })
      .then((r) => r.json())
      .then(() => fetchAlerts());
  };

  if (loading) {
    return (
      <div className="card card-pad muted" style={{ textAlign: 'center', padding: 36 }}>
        <Bell size={28} style={{ opacity: 0.25, marginBottom: 8 }} />
        <div>加载告警中…</div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="card card-pad">
        <div className="section-header" style={{ marginBottom: 6 }}>
          <span className="section-title">告警中心（未确认 {unackCount}）</span>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <select
              aria-label="告警类型筛选"
              className="input"
              style={{ height: 28, fontSize: 12 }}
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
            >
              <option value="all">全部类型</option>
              <option value="token_exceeded">Token 超限</option>
              <option value="agent_dead">Agent 宕机</option>
              <option value="execution_failed">执行失败</option>
            </select>
            <button
              className="btn btn-sm"
              disabled={unackCount === 0}
              onClick={acknowledgeAll}
            >
              全部确认
            </button>
          </div>
        </div>

        {alerts.length === 0 ? (
          <div className="muted" style={{ textAlign: 'center', padding: '32px 0', fontSize: 12.5 }}>
            暂无告警 · 系统运行正常
          </div>
        ) : (
          <>
            {pagination.items.map((al) => {
              const isHigh = al.severity === 'critical' || al.severity === 'high';
              const sevLabel = al.acknowledged
                ? '已确认'
                : isHigh
                  ? 'HIGH'
                  : al.severity === 'warning' || al.severity === 'medium'
                    ? 'WARN'
                    : al.severity.toUpperCase();
              const sevCls = al.acknowledged
                ? 'pill-neutral'
                : isHigh
                  ? 'pill-danger'
                  : 'pill-warning';
              const sourceLabel = ALERT_TYPE_NAMES[al.alert_type] || al.entity_type || al.alert_type;
              const timeStr = al.timestamp ? new Date(al.timestamp).toLocaleString('zh-CN') : '';
              return (
                <div className="action-row" key={al.id} style={{ paddingInline: 0, opacity: al.acknowledged ? 0.72 : 1 }}>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                      <span className={`pill ${sevCls}`}>{sevLabel}</span>
                      <strong>{al.title}</strong>
                    </div>
                    <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>
                      {sourceLabel}{al.message ? ` · ${al.message}` : ''}{timeStr ? ` · ${timeStr}` : ''}
                    </div>
                  </div>
                  {!al.acknowledged && (
                    <button className="btn btn-sm btn-soft" onClick={() => acknowledgeOne(al.id)}>
                      {uiText('确认', 'Confirm')}
                    </button>
                  )}
                </div>
              );
            })}
            <Pagination {...pagination} pageSize={20} onPageChange={pagination.setPage} />
          </>
        )}
      </div>
    </div>
  );
}
