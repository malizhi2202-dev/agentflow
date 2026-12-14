import { useTranslation } from '../language';
import { useEffect, useState, useCallback } from 'react';
import { Shield, RefreshCw } from 'lucide-react';
import { useAuth, authHeaders } from '../stores/auth';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';

interface AuditEntry {
  id?: string | number;
  timestamp: string;
  user_id: string;
  user_name: string;
  action: string;
  target: string;
  target_type: string;
  detail: string;
  ip: string;
  result: string;
  payload?: Record<string, any>;
}

interface AuditStats {
  total: number;
  today: number;
  by_action: { action: string; count: number }[];
  by_user: { user: string; count: number }[];
}

const ACTION_LABELS: Record<string, string> = {
  'user:create': '创建用户',
  'user:update': '更新用户',
  'user:delete': '删除用户',
  'permission:grant': '授予权限',
  'permission:revoke': '撤销权限',
  'project:delete': '删除项目',
  'project:write': '修改配置',
  'project:read': '切换项目',
  'workflow:stop': '停止流程',
};

export default function AuditLog() {
  const uiText = useTranslation();
  const { isAdmin } = useAuth();
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [stats, setStats] = useState<AuditStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState({ userId: '', action: '', days: '7' });
  const [diffEntry, setDiffEntry] = useState<AuditEntry | null>(null);
  const pagination = useClientPagination(entries, 25, `${filter.userId}:${filter.action}:${filter.days}`);

  const fetchData = useCallback(async () => {
    setLoading(true);
    const h = authHeaders();
    const params = new URLSearchParams();
    if (filter.userId) params.set('user_id', filter.userId);
    if (filter.action) params.set('action', filter.action);
    if (filter.days) params.set('days', filter.days);
    params.set('limit', '200');

    try {
      const [resEntries, resStats] = await Promise.all([
        fetch(`/api/audit?${params}`, { headers: h }),
        fetch(`/api/audit/stats?days=${filter.days}`, { headers: h }),
      ]);
      const d1 = await resEntries.json();
      const d2 = await resStats.json();
      setEntries(d1.entries || []);
      setStats(d2);
    } catch { /* ignore */ }
    setLoading(false);
  }, [filter]);

  useEffect(() => { fetchData(); }, [fetchData]);

  if (!isAdmin) {
    return (
      <div className="card card-pad muted" style={{ padding: 60, textAlign: 'center' }}>
        <Shield size={40} style={{ marginBottom: 12, opacity: 0.2 }} />
        <p style={{ fontSize: 14 }}>{uiText('需要管理员权限', 'Admin access required')}</p>
      </div>
    );
  }

  const dangerCount = stats
    ? (Array.isArray(stats.by_action) ? stats.by_action : [])
        .filter((a) => ['user:delete', 'project:delete', 'workflow:stop'].includes(a.action))
        .reduce((sum, a) => sum + a.count, 0)
    : entries.filter((a) => a.action.includes('delete') || a.action === 'workflow:stop').length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* 顶部 3 张语义色 KPI 卡片（对齐原型 renderAuditPage） */}
      <div className="grid-3">
        <div className="kpi-card" style={{ borderTop: '3px solid var(--accent)' }}>
          <div className="kpi-label">总操作数（近 {filter.days} 天）</div>
          <div className="kpi-value" style={{ color: 'var(--accent)' }}>{stats?.total ?? entries.length}</div>
        </div>
        <div className="kpi-card" style={{ borderTop: '3px solid var(--success)' }}>
          <div className="kpi-label">今日操作</div>
          <div className="kpi-value" style={{ color: 'var(--success)' }}>{stats?.today ?? 0}</div>
        </div>
        <div className="kpi-card" style={{ borderTop: '3px solid var(--danger)' }}>
          <div className="kpi-label">危险操作</div>
          <div className="kpi-value" style={{ color: 'var(--danger)' }}>{dangerCount}</div>
        </div>
      </div>

      {/* 过滤栏 */}
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <select
          aria-label="操作类型筛选"
          className="input"
          style={{ height: 30, fontSize: 12 }}
          value={filter.action}
          onChange={(e) => setFilter({ ...filter, action: e.target.value })}
        >
          <option value="">全部操作类型</option>
          {Object.entries(ACTION_LABELS).map(([k, v]) => (
            <option key={k} value={k}>{v}</option>
          ))}
        </select>
        <select
          aria-label="时间范围筛选"
          className="input"
          style={{ height: 30, fontSize: 12 }}
          value={filter.days}
          onChange={(e) => setFilter({ ...filter, days: e.target.value })}
        >
          <option value="1">今天</option>
          <option value="7">最近 7 天</option>
          <option value="30">最近 30 天</option>
          <option value="90">最近 90 天</option>
        </select>
        <span className="pill pill-neutral mono">{entries.length} 条记录</span>
        <button onClick={fetchData} className="btn btn-sm" style={{ marginLeft: 'auto' }} disabled={loading}>
          <RefreshCw size={13} style={{ animation: loading ? 'spin 0.7s linear infinite' : 'none' }} /> {uiText('刷新', 'Refresh')}
        </button>
      </div>

      {/* 6 列审计日志表 */}
      <div className="card table-wrap">
        <table className="clean-table" aria-label="审计日志列表">
          <thead>
            <tr>
              <th>{uiText('时间', 'Time')}</th>
              <th>{uiText('用户', 'User')}</th>
              <th>{uiText('操作', 'Actions')}</th>
              <th>{uiText('目标', 'Target')}</th>
              <th>{uiText('详情', 'Details')}</th>
              <th>{uiText('结果 / 载荷', 'Result / payload')}</th>
            </tr>
          </thead>
          <tbody>
            {pagination.items.length === 0 && (
              <tr>
                <td colSpan={6} className="muted" style={{ textAlign: 'center', padding: 32 }}>
                  暂无审计记录 · 危险操作将自动记录到审计日志
                </td>
              </tr>
            )}
            {pagination.items.map((e, i) => {
              const isDanger = e.action.includes('delete') || e.action === 'workflow:stop';
              const isWarn = e.action.includes('permission');
              return (
                <tr key={e.id || `${e.timestamp}-${i}`}>
                  <td className="mono muted">{e.timestamp?.replace('T', ' ').substring(0, 19) || '—'}</td>
                  <td style={{ fontWeight: 500 }}>{e.user_name || e.user_id}</td>
                  <td>
                    <span className={`pill ${isDanger ? 'pill-danger' : isWarn ? 'pill-warning' : 'pill-accent'}`}>
                      {ACTION_LABELS[e.action] || e.action}
                    </span>
                  </td>
                  <td className="mono">{e.target || '—'}</td>
                  <td>
                    <span className="cell-clamp secondary" style={{ fontSize: 12 }} title={e.detail}>
                      {e.detail || '—'}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <span
                        className={`status-dot ${e.result === 'success' ? 'dot-success' : 'dot-danger'}`}
                        title={e.result === 'success' ? '成功' : '失败'}
                      />
                      <button className="btn btn-sm" onClick={() => setDiffEntry(e)}>Diff ▸</button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Pagination {...pagination} pageSize={25} onPageChange={pagination.setPage} />

      {/* 审计载荷 Diff 弹窗 */}
      {diffEntry && (
        <div
          className="modal-mask open"
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'rgba(15,23,42,0.42)' }}
          onClick={() => setDiffEntry(null)}
          role="dialog" aria-modal="true" aria-label={uiText('审计载荷详情', 'Audit payload')}
        >
          <div className="modal" style={{ maxWidth: 560, width: '92%' }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="modal-title">{uiText('审计载荷详情', 'Audit payload')}</span>
                <span className="pill pill-accent">{ACTION_LABELS[diffEntry.action] || diffEntry.action}</span>
              </div>
              <button className="icon-btn" onClick={() => setDiffEntry(null)} aria-label={uiText('关闭', 'Close')}>×</button>
            </div>
            <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, padding: 10, borderRadius: 8, background: 'var(--bg-canvas)', fontSize: 12 }}>
                <div><span className="muted">操作者：</span><strong>{diffEntry.user_name || diffEntry.user_id}</strong></div>
                <div><span className="muted">时间：</span><span className="mono">{diffEntry.timestamp?.replace('T', ' ').substring(0, 19)}</span></div>
                <div><span className="muted">{uiText('目标：', 'Target: ')}</span><span className="mono">{diffEntry.target}</span></div>
                <div><span className="muted">来源 IP：</span><span className="mono">{diffEntry.ip || '127.0.0.1'}</span></div>
              </div>
              <div style={{ fontSize: 12.5 }}>{diffEntry.detail}</div>
              <pre
                className="mono"
                style={{
                  margin: 0,
                  padding: 12,
                  borderRadius: 8,
                  background: 'var(--bg-subtle)',
                  border: '1px solid var(--border-subtle)',
                  fontSize: 11.5,
                  overflowX: 'auto',
                }}
              >
                {JSON.stringify(
                  diffEntry.payload || {
                    action: diffEntry.action,
                    target: diffEntry.target,
                    target_type: diffEntry.target_type,
                    result: diffEntry.result,
                    detail: diffEntry.detail,
                  },
                  null,
                  2,
                )}
              </pre>
            </div>
            <div className="modal-footer">
              <button className="btn btn-sm btn-primary" onClick={() => setDiffEntry(null)}>{uiText('关闭', 'Close')}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
