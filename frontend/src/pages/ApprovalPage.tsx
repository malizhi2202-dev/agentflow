import { useTranslation } from '../language';
import { useState, useEffect, useRef, useCallback } from 'react';
import { CheckCircle, XCircle, ShieldCheck, Loader2, X } from 'lucide-react';
import { safeFetch, invalidateCache } from '../utils/requestDedup';
import Pagination from '../components/ui/Pagination';

interface Approval {
  id: number;
  agent_id: number;
  owner_id: string;
  task_id: string | null;
  status: string;
  form_data: Record<string, any> | null;
  response_data: Record<string, any> | null;
  created_at: string;
  resolved_at: string | null;
}

export default function ApprovalPage() {
  const uiText = useTranslation();
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedApproval, setSelectedApproval] = useState<Approval | null>(null);
  const [detailId, setDetailId] = useState<number | null>(null);
  const [responseText, setResponseText] = useState('');
  const [responseStatus, setResponseStatus] = useState<'approved' | 'rejected'>('approved');
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; zh: string; en: string } | null>(null);
  const [loadError, setLoadError] = useState('');
  const [statusFilter, setStatusFilter] = useState('pending');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [pendingCount, setPendingCount] = useState(0);
  const pageSize = 20;
  const requestIdRef = useRef(0);

  const fetchApprovals = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setLoading(true);
    setLoadError('');
    const offset = (page - 1) * pageSize;
    const params = new URLSearchParams({ status: statusFilter, q: search.trim(), limit: String(pageSize), offset: String(offset) });
    const pendingParams = new URLSearchParams({ status: 'pending', limit: '1', offset: '0' });
    try {
      const [result, pendingResult] = await Promise.all([
        safeFetch(`/api/approvals?${params.toString()}`, { cache: 'no-store' }),
        safeFetch(`/api/approvals?${pendingParams.toString()}`, { cache: 'no-store' }),
      ]);
      if (requestId !== requestIdRef.current) return;
      if (result.ok && result.data) {
        const nextRows: Approval[] = result.data.approvals || [];
        setApprovals(nextRows);
        setTotal(Number(result.data.total) || 0);
        setSelectedApproval((prev) => {
          if (prev) {
            const updated = nextRows.find((r) => r.id === prev.id);
            if (updated) return updated;
          }
          return nextRows[0] || null;
        });
      } else {
        setApprovals([]);
        setTotal(0);
        setSelectedApproval(null);
        setLoadError(result.error || '审批请求读取失败');
      }
      if (pendingResult.ok && pendingResult.data) {
        setPendingCount(Number(pendingResult.data.total) || 0);
      } else {
        setPendingCount(0);
        setLoadError((current) => current || pendingResult.error || '待处理数量读取失败');
      }
    } finally {
      if (requestId === requestIdRef.current) setLoading(false);
    }
  }, [page, pageSize, search, statusFilter]);

  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  useEffect(() => {
    fetchApprovals();
    intervalRef.current = setInterval(fetchApprovals, 10000);
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, [fetchApprovals]);

  useEffect(() => {
    const onSync = (event: Event) => {
      const type = (event as CustomEvent<{ type?: string }>).detail?.type;
      if (type === 'approval:updated' || type === 'resync') void fetchApprovals();
    };
    window.addEventListener('agentflow:web-sync', onSync);
    return () => window.removeEventListener('agentflow:web-sync', onSync);
  }, [fetchApprovals]);

  const handleRespond = async (overrideStatus?: 'approved' | 'rejected', targetApproval?: Approval) => {
    const target = targetApproval || selectedApproval;
    if (!target) return;
    const finalStatus = overrideStatus || responseStatus;
    setSubmitting(true);
    setMessage(null);
    try {
      const res = await fetch(`/api/approvals/${target.id}/respond`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          status: finalStatus,
          confirm_run: target.form_data?.delivery_run,
          response_data: { comment: responseText, timestamp: new Date().toISOString() },
        }),
      });
      if (res.ok) {
        const receipt = await res.json();
        const resumed = receipt.approval?.response_data?.run_id;
        setMessage(finalStatus === 'approved' ? {
          ok: true,
          zh: resumed ? '已批准，原任务已入队 · 运行 #' + resumed : '✅ 已批准',
          en: resumed ? 'Approved, original task queued · Run #' + resumed : '✅ Approved',
        } : { ok: false, zh: '❌ 已拒绝', en: '❌ Rejected' });
        setDetailId(null);
        setResponseText('');
        invalidateCache();
        fetchApprovals();
      } else {
        const err = await res.json();
        setMessage({ ok: false, zh: '操作失败: ' + (err.detail || '未知错误'), en: 'Action failed: ' + (err.detail || 'Unknown error') });
      }
    } catch {
      setMessage({ ok: false, zh: '网络错误，请重试', en: 'Network error. Please try again.' });
    } finally {
      setSubmitting(false);
    }
  };

  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  const selectItem = (item: Approval, status: 'approved' | 'rejected' = 'approved') => {
    setResponseText('');
    setResponseStatus(status);
    setSelectedApproval(item);
    setDetailId(item.id);
  };

  const renderDetailPane = (item: Approval) => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <strong style={{ fontSize: 15 }}>{uiText('审批请求 #', 'Approval request #')}{item.id}</strong>
          <span className={`chip ${item.status === 'approved' ? 'ok' : item.status === 'rejected' ? 'bad' : 'warn'}`}>
            {item.status === 'pending' ? uiText('待审批', 'Pending') : item.status === 'approved' ? uiText('已批准', 'Approved') : uiText('已拒绝', 'Rejected')}
          </span>
        </div>
        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {new Date(item.created_at).toLocaleString(uiText('zh-CN', 'en'))}
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 8, padding: 10, borderRadius: 8, background: 'var(--bg-sidebar, #f9f8f5)', border: '1px solid var(--border)' }}>
        <div>
          <span style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block' }}>{uiText('发起 Agent', 'Requesting agent')}</span>
          <span style={{ fontSize: 13, fontWeight: 600 }}>Agent #{item.agent_id}</span>
        </div>
        <div>
          <span style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block' }}>{uiText('归属人', 'Owner')}</span>
          <span style={{ fontSize: 13 }} className="mono">{item.owner_id || '—'}</span>
        </div>
        {item.task_id && (
          <div>
            <span style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block' }}>{uiText('关联任务', 'Linked task')}</span>
            <span style={{ fontSize: 13 }} className="mono">{item.task_id}</span>
          </div>
        )}
      </div>

      <div>
        <span style={{ fontSize: 12, fontWeight: 600, display: 'block', marginBottom: 6 }}>{uiText('申请上下文与参数明细', 'Request context and parameters')}</span>
        {item.form_data?.delivery_run ? <div style={{display:'grid',gap:8,overflowWrap:'anywhere'}}>
          <strong>{String(item.form_data.summary)}</strong>
          <span>{uiText('项目 #', 'Project #')}{String(item.form_data.project)} {uiText('· 来源运行 #', '· Source run #')}{String(item.form_data.delivery_run)}</span>
          <span>{uiText('申请资源', 'Resource')}　{String(item.form_data.resource)}</span>
          <span>{uiText('操作', 'Actions')}　{String(item.form_data.action)}</span>
          <span>{uiText('原因', 'Reason')}　{String(item.form_data.reason)}</span>
          <small>{item.form_data.mode==='dependencies'?uiText('仅追加所列依赖，保留原有资源限制和验收条件。', 'Only the listed dependencies will be added. Resource limits and acceptance criteria stay unchanged.'):item.form_data.mode==='memory'?uiText('仅在本轮向原 Agent 提供该条记忆摘要。', 'Only the original agent can read this memory summary for this run.'):uiText('请先在对应系统处理权限，批准只会恢复原任务，不会修改系统权限。', 'Update permissions in the relevant system first. Approval resumes the task without changing permissions.')} {uiText('续跑会使用模型额度。', 'Resuming consumes model quota.')}</small>
        </div> : item.form_data && Object.keys(item.form_data).length > 0 ? (
          <pre style={{
            margin: 0, padding: 10, fontSize: 11.5, fontFamily: 'var(--font-mono)',
            background: 'var(--bg-sidebar, #f9f8f5)', border: '1px solid var(--border)', borderRadius: 8,
            color: 'var(--text)', whiteSpace: 'pre-wrap', maxHeight: 200, overflow: 'auto',
          }}>
            {JSON.stringify(item.form_data, null, 2)}
          </pre>
        ) : (
          <p className="page-note" style={{ margin: 0 }}>{uiText('该审批未附带额外结构化参数。', 'No additional parameters were provided.')}</p>
        )}
      </div>

      {item.status === 'pending' ? (
        <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'grid', gap: 10 }}>
          <div>
            <span style={{ fontSize: 12, fontWeight: 600, display: 'block', marginBottom: 6 }}>{uiText('审批决策', 'Decision')}</span>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                onClick={() => setResponseStatus('approved')}
                className={`btn btn-sm ${responseStatus === 'approved' ? 'btn-primary' : 'btn-ghost'}`}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
              >
                <CheckCircle size={14} /> {uiText('批准', 'Approve')}
              </button>
              <button
                type="button"
                onClick={() => setResponseStatus('rejected')}
                className={`btn btn-sm ${responseStatus === 'rejected' ? 'btn-primary' : 'btn-ghost'}`}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 4,
                  ...(responseStatus === 'rejected' ? { background: 'var(--red)', borderColor: 'var(--red)', color: '#fff' } : {}),
                }}
              >
                <XCircle size={14} /> {uiText('拒绝', 'Reject')}
              </button>
            </div>
          </div>

          <div>
            <label htmlFor="approval-comment-box" style={{ fontSize: 12, fontWeight: 600, display: 'block', marginBottom: 4 }}>
              {uiText('审批备注', 'Review notes')}
            </label>
            <textarea
              id="approval-comment-box"
              aria-label={uiText('审批备注', 'Review notes')}
              value={responseText}
              onChange={(e) => setResponseText(e.target.value)}
              placeholder={uiText('输入审批意见（选填）...', 'Add a review note (optional)…')}
              rows={3}
              className="input"
              style={{ width: '100%', resize: 'vertical' }}
            />
          </div>

          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void handleRespond()}
              disabled={submitting}
            >
              {submitting ? uiText('提交中...', 'Submitting…') : item.form_data?.delivery_run && responseStatus==='approved'
                ? (item.form_data.mode==='dependencies'?'追加依赖并排队':item.form_data.mode==='memory'?'授权读取并恢复一次':'已处理权限，恢复一次') : uiText('确认提交', 'Submit decision')}
            </button>
          </div>
        </div>
      ) : (
        <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }}>
          <span style={{ fontSize: 12, fontWeight: 600, display: 'block', marginBottom: 4 }}>{uiText('处理回执', 'Decision record')}</span>
          <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
            {item.resolved_at ? `${uiText('处理时间：', 'Reviewed: ')}${new Date(item.resolved_at).toLocaleString(uiText('zh-CN', 'en'))}` : uiText('已完成审批', 'Review complete')}
          </div>
          {item.response_data?.comment && (
            <div style={{ marginTop: 6, padding: '8px 10px', borderRadius: 8, background: 'var(--bg-sidebar, #f9f8f5)', fontSize: 12 }}>
              {uiText('备注：', 'Note:')}{String(item.response_data.comment)}
            </div>
          )}
        </div>
      )}
    </div>
  );

  return (
    <div className="page" style={{ gap: 12, height: '100%', overflow: 'auto' }}>
      {/* 原型顶部筛选条：状态下拉 + 搜索 + 请求计数 + 刷新 */}
      <div role="search" aria-label={uiText('筛选审批请求', 'Filter approval requests')} style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <select
          className="input"
          aria-label={uiText('审批状态', 'Approval status')}
          style={{ height: 32 }}
          value={statusFilter}
          onChange={(event) => { setStatusFilter(event.target.value); setPage(1); }}
        >
          <option value="pending">{uiText('待处理 (', 'Pending (')}{pendingCount})</option>
          <option value="all">{uiText('全部状态', 'All statuses')}</option>
          <option value="approved">{uiText('已批准', 'Approved')}</option>
          <option value="rejected">{uiText('已拒绝', 'Rejected')}</option>
        </select>
        <input
          className="input"
          aria-label={uiText('搜索审批请求', 'Search approval requests')}
          style={{ flex: 1, maxWidth: 320, height: 32 }}
          value={search}
          onChange={(event) => { setSearch(event.target.value); setPage(1); }}
          placeholder={uiText('搜索 Agent、任务或编号…', 'Search by agent, task, or ID…')}
        />
        <span className="pill pill-neutral">{total} {uiText('条请求', total === 1 ? 'request' : 'requests')}</span>
        <button
          type="button"
          className="btn btn-sm"
          style={{ marginLeft: 'auto' }}
          onClick={() => void fetchApprovals()}
        >
          <Loader2 size={12} style={{ animation: loading ? 'spin 1s linear infinite' : 'none' }} />
          {uiText('刷新', 'Refresh')}
        </button>
      </div>

      {message && (
        <div
          role="status"
          className={`pill ${message.ok ? 'pill-success' : 'pill-danger'}`}
          style={{ alignSelf: 'flex-start', padding: '6px 12px' }}
        >
          {uiText(message.zh, message.en)}
        </div>
      )}

      {loading ? (
        <div className="card card-pad" style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)' }}>
          <Loader2 size={22} style={{ animation: 'spin 1s linear infinite', marginBottom: 8 }} />
          <p style={{ margin: 0 }}>{uiText('加载中...', 'Loading…')}</p>
        </div>
      ) : loadError ? (
        <div className="task-detail-error" role="alert">
          {loadError === '审批请求读取失败' ? uiText(loadError, 'Could not load approval requests') : loadError === '待处理数量读取失败' ? uiText(loadError, 'Could not load pending count') : loadError}
          <button className="btn btn-sm" onClick={() => void fetchApprovals()}>{uiText('重试', 'Retry')}</button>
        </div>
      ) : approvals.length === 0 ? (
        <div className="card card-pad" style={{ textAlign: 'center', padding: 44, color: 'var(--text-muted)' }}>
          <ShieldCheck size={32} style={{ opacity: 0.35, marginBottom: 8 }} />
          <p style={{ fontSize: 13.5, margin: 0 }}>{total === 0 && !search.trim() ? uiText('暂无审批请求', 'No approval requests') : uiText('没有符合条件的审批请求', 'No matching approval requests')}</p>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {approvals.map((a) => {
            const titleText = (a.form_data && typeof a.form_data.summary === 'string' && a.form_data.summary)
              ? a.form_data.summary
              : `${uiText('审批 #', 'Approval #')}${a.id}`;
            const riskText = (a.form_data && typeof a.form_data.action === 'string')
              ? a.form_data.action
              : (a.task_id ? `${uiText('任务 ', 'Task ')}${a.task_id}` : `Agent #${a.agent_id}`);
            const borderColor = a.status === 'pending'
              ? 'var(--warning, #9A4E04)'
              : a.status === 'approved'
                ? 'var(--success, #0B6E47)'
                : 'var(--danger, #B91C2E)';
            const pillClass = a.status === 'pending'
              ? 'pill-warning'
              : a.status === 'approved'
                ? 'pill-success'
                : 'pill-danger';
            const statusText = a.status === 'pending' ? uiText('待审批', 'Pending') : a.status === 'approved' ? uiText('已批准', 'Approved') : uiText('已拒绝', 'Rejected');
            return (
              <div
                key={a.id}
                className="card card-pad"
                style={{ borderLeft: `3px solid ${borderColor}` }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ flex: 1, minWidth: 240 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 5 }}>
                      <span className="mono muted" style={{ fontSize: 12 }}>APR-{a.id}</span>
                      <span className={`pill ${pillClass}`}>{statusText}</span>
                      <span className="pill pill-neutral">{riskText}</span>
                      {a.task_id && <span className="pill pill-accent mono">{a.task_id}</span>}
                    </div>
                    <strong className="line-clamp-1" style={{ fontSize: 14, display: 'block' }} title={titleText}>
                      {titleText}
                    </strong>
                    <div className="secondary line-clamp-1" style={{ fontSize: 12, marginTop: 3 }}>
                      {uiText('发起：Agent #', 'Requested by agent #')}{a.agent_id} {uiText('· 归属：', '· Owner:')}{a.owner_id} · {new Date(a.created_at).toLocaleString(uiText('zh-CN', 'en'))}
                    </div>
                    {a.response_data?.comment && (
                      <div className="muted line-clamp-1" style={{ fontSize: 11.5, marginTop: 3 }}>
                        {uiText('意见：', 'Comment:')}{String(a.response_data.comment)}
                      </div>
                    )}
                  </div>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexShrink: 0, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => selectItem(a)}
                    >
                      {uiText('查看表单详情', 'View details')}
                    </button>
                    {a.status === 'pending' && (
                      <>
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          disabled={submitting}
                          onClick={() => a.form_data?.delivery_run ? selectItem(a) : void handleRespond('approved', a)}
                        >
                          {a.form_data?.delivery_run ? uiText('核对申请', 'Review request') : uiText('批准', 'Approve')}
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger-soft"
                          disabled={submitting}
                          onClick={() => selectItem(a, 'rejected')}
                        >
                          {uiText('拒绝', 'Reject')}
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
          <Pagination page={page} pageCount={pageCount} total={total} pageSize={pageSize} onPageChange={setPage} />
        </div>
      )}

      {/* 原型审批表单详情弹窗（支持桌面与移动端统一查看与审批） */}
      {selectedApproval && detailId === selectedApproval.id && (
        <div
          className="modal-mask open"
          role="dialog"
          aria-modal="true"
          aria-label={uiText('审批表单详情', 'Approval details')}
          style={{ position: 'fixed', inset: 0, background: 'rgba(20, 19, 17, 0.36)', backdropFilter: 'blur(2px)', zIndex: 90, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}
          onClick={() => setDetailId(null)}
        >
          <div
            className="card card-pad"
            style={{ width: 'min(620px, 94vw)', maxHeight: '86vh', overflow: 'auto', boxShadow: 'var(--shadow-lg)' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="section-header" style={{ marginBottom: 12, paddingBottom: 10, borderBottom: '1px solid var(--border-subtle)' }}>
              <span className="section-title">{uiText('审批表单详情 · APR-', 'Approval details · APR-')}{selectedApproval.id}</span>
              <button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('关闭审批详情', 'Close approval details')} onClick={() => setDetailId(null)}>
                <X size={15} /> {uiText('关闭', 'Close')}
              </button>
            </div>
            {renderDetailPane(selectedApproval)}
          </div>
        </div>
      )}
    </div>
  );
}
