import { useTranslation } from '../language';
import RuntimeExplorer from '../components/RuntimeExplorer';
/**
 * 运行时（v21 T-05 观测 + v22 §6.28 发现）
 *
 * 两块口径不混（DESIGN §6.10 ⟂ §6.28）：
 * - 「执行环境 · 自动发现」= daemon 上报的注册表（机器 × CLI × 协议族 × profile），本页新增；
 * - 「概览 / 会话」= 机器与会话的**观测**（summary / stats / sessions）。
 * 运行时注册信息可由 owner 重命名；凭据始终留成员本机。
 */
import { useEffect, useState } from 'react';
import { AlertCircle, Cloud, Copy, PauseCircle, PlayCircle, RefreshCw, RotateCcw, ShieldCheck, Smartphone } from 'lucide-react';
import { useRuntimes, type RuntimeRegistryRow } from '../stores/runtimes';
import { useAuth } from '../stores/auth';
import { detectClientPlatform, effectiveDaemonApiOrigin } from '../lib/apiClient';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import RuntimeUsagePanel from '../components/runtime/RuntimeUsagePanel';
import RuntimeLocalSkillsPanel from '../components/runtime/RuntimeLocalSkillsPanel';

const panel: React.CSSProperties = {
  background: 'var(--bg-panel)', border: '1px solid var(--border)',
  borderRadius: 'var(--r-sm)', padding: 10,
};

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div style={{ ...panel, minWidth: 120 }}>
      <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{label}</div>
      <div style={{ fontSize: 18, fontWeight: 600, fontFamily: 'var(--font-mono)' }}>{value ?? '—'}</div>
    </div>
  );
}

function ago(iso: string): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '—';
  const secs = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (secs < 60) return `${secs}s 前`;
  if (secs < 3600) return `${Math.round(secs / 60)}min 前`;
  const d = new Date(t);
  return `${d.toLocaleString('zh-CN', { hour12: false })}（>3 分钟）`;
}

function modelCell(row: RuntimeRegistryRow) {
  if (row.models.length === 0) {
    return row.models_error
      ? <span style={{ color: 'var(--orange, #c80)' }}>不可读：{row.models_error}</span>
      : <span style={{ color: 'var(--text-muted)' }}>—</span>;
  }
  const head = row.models.slice(0, 2).join(' · ');
  return <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
    {head}{row.models.length > 2 ? ` +${row.models.length - 2}` : ''}
  </span>;
}

function statusCell(row: RuntimeRegistryRow) {
  const online = row.status === 'online';
  return <span title="接入状态不代表正在执行" style={{ color: online ? 'var(--green)' : row.status === 'offline' ? 'var(--red)' : 'var(--text-muted)', fontSize: 12 }}>
    {online ? '● 在线' : row.status === 'offline' ? '○ 离线' : '状态未知'}
    <span style={{ color: 'var(--text-muted)', marginLeft: 4 }}>{ago(row.last_seen)}</span>
  </span>;
}

export default function Runtimes({ runtimeId }: { runtimeId?: number } = {}) {
  const uiText = useTranslation();
  const isAdmin = useAuth((state) => state.isAdmin);
  const {
    summary, sessions, error, loading, fetchAll, retry,
    registry, registryError, registryLoading, fetchRegistry, setVisibility, setAccepting,
    renameRuntime,
    executors, executorsError, fetchExecutors, createExecutor, rotateExecutor, revokeExecutor,
  } = useRuntimes();
  const [isMobileClient, setIsMobileClient] = useState(() => detectClientPlatform() === 'mobile');
  useEffect(() => {
    const syncPlatform = () => setIsMobileClient(detectClientPlatform() === 'mobile');
    window.addEventListener('resize', syncPlatform);
    return () => window.removeEventListener('resize', syncPlatform);
  }, []);
  const [actionError, setActionError] = useState<string | null>(null);
  const [executorName, setExecutorName] = useState('');
  const [executorSecret, setExecutorSecret] = useState<{ id: string; token: string } | null>(null);
  const [executorBusy, setExecutorBusy] = useState(false);
  const [executorMessage, setExecutorMessage] = useState<string | null>(null);
  const [registrySearch, setRegistrySearch] = useState('');
  const [usageRuntimeId, setUsageRuntimeId] = useState<number | null>(null);
  const [localSkillsRuntimeId, setLocalSkillsRuntimeId] = useState<number | null>(null);
  const [editingRuntimeId, setEditingRuntimeId] = useState<number | null>(null);
  const [runtimeName, setRuntimeName] = useState('');
  const [applyNameToMachine, setApplyNameToMachine] = useState(false);
  const [renameBusy, setRenameBusy] = useState(false);
  const [sessionSearch, setSessionSearch] = useState('');
  const taskExecutionReady = registry.some((runtime) => runtime.task_execution_ready);

  useEffect(() => {
    if (isAdmin) {
      fetchAll();
    } else {
      useRuntimes.setState({ summary: null, stats: null, sessions: [], error: null, loading: false });
    }
    fetchRegistry();
    fetchExecutors();
  }, [isAdmin, fetchAll, fetchRegistry, fetchExecutors]);

  async function saveExecutor(name = executorName) {
    setExecutorBusy(true);
    setExecutorMessage(null);
    const result = await createExecutor(name);
    setExecutorBusy(false);
    if (!result.ok) { setExecutorMessage(result.error || '执行器创建失败'); return; }
    setExecutorName('');
    setExecutorSecret({ id: result.data.executor.id, token: result.data.token });
  }

  async function rotateSecret(id: string) {
    setExecutorBusy(true);
    setExecutorMessage(null);
    const result = await rotateExecutor(id);
    setExecutorBusy(false);
    if (!result.ok) { setExecutorMessage(result.error || '凭据轮换失败'); return; }
    setExecutorSecret({ id, token: result.data.token });
  }

  async function copyText(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setExecutorMessage('已复制到剪贴板');
    } catch {
      setExecutorMessage('浏览器未授权剪贴板，请手动复制凭据');
    }
  }

  async function saveRuntimeName() {
    if (editingRuntimeId === null) return;
    setRenameBusy(true);
    setActionError(null);
    const result = await renameRuntime(editingRuntimeId, runtimeName, applyNameToMachine);
    setRenameBusy(false);
    if (!result.ok) { setActionError(result.error || '运行时重命名失败'); return; }
    setEditingRuntimeId(null);
  }

  const executorCommand = executorSecret
    ? `AF_DAEMON_API='${effectiveDaemonApiOrigin()}' AF_EXECUTOR_ID='${executorSecret.id}' AF_EXECUTOR_TOKEN='${executorSecret.token}' python scripts/runtime-daemon.py`
    : '';

  const safeSessions = Array.isArray(sessions) ? sessions : [];
  const safeRegistry = Array.isArray(registry) ? registry : [];
  const failed = safeSessions.filter((s) => s.status === 'failed' || s.error);
  const onlineEnvironmentCount = safeRegistry.filter(row => row.status === 'online').length;
  const runtimeTypeCount = new Set(safeRegistry.map(row => row.cli === 'claude_code' ? 'claude' : row.cli).filter(Boolean)).size;
  const reportedNumber = (value: unknown) => typeof value === 'number' && Number.isFinite(value) ? String(value) : '未知';
  const reportedSource = (value: unknown) => value === true ? '已发现' : value === false ? '未发现' : '未知';
  const filteredRegistry = safeRegistry.filter((row) =>
    [row.display_name, row.custom_name, row.machine_name, row.machine_id,
      row.cli, row.protocol_family, row.status]
      .some((value) => String(value || '').toLowerCase().includes(registrySearch.trim().toLowerCase())),
  );
  const filteredSessions = safeSessions.filter((session) =>
    [session.session_id, session.runtime, session.status, session.error]
      .some((value) => String(value || '').toLowerCase().includes(sessionSearch.trim().toLowerCase())),
  );
  const registryPagination = useClientPagination(filteredRegistry, 20, registrySearch);
  const usageRuntime = safeRegistry.find((row) => row.id === usageRuntimeId);
  const localSkillsRuntime = safeRegistry.find((row) => row.id === localSkillsRuntimeId);
  const sessionPagination = useClientPagination(filteredSessions, 20, sessionSearch);

  return (
    <div className="af-runtimes" style={{ padding: 16 }}>
      <header className="toolbar" style={{ marginBottom: 12 }}>

        <strong style={{ flex: 1 }}>执行环境</strong>
        <button className="btn btn-ghost btn-sm" onClick={() => isAdmin ? fetchAll() : fetchRegistry()} title={uiText('刷新', 'Refresh')}>
          <RefreshCw size={13} /> {uiText('刷新', 'Refresh')}
        </button>
      </header>

      {((isAdmin && error) || actionError) && (
        <div role="alert" style={{ color: 'var(--red)', fontSize: 12.5, marginBottom: 10, display: 'flex', gap: 6, alignItems: 'center' }}>
          <AlertCircle size={14} /> {actionError || (isAdmin ? error : null)}
        </div>
      )}

      <RuntimeExplorer key={runtimeId} rows={safeRegistry} runtimeId={runtimeId} onSkills={setLocalSkillsRuntimeId} onUsage={setUsageRuntimeId} />
      {/* v22 §6.28：执行环境 · 自动发现（daemon 注册表）——与上面的会话观测不是同一件事 */}
      <details><summary>管理实例与凭据</summary><section aria-label={uiText('执行环境 · 自动发现', 'Execution environments · Auto-discovery')} style={{ ...panel, marginBottom: 12 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
          <h3 style={{ fontSize: 12.5, margin: 0, color: 'var(--text-secondary)' }}>{uiText('执行环境 · 自动发现', 'Execution environments · Auto-discovery')}</h3>
          <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>daemon 心跳 15s</span>
          <div style={{ flex: 1 }} />
          <button className="btn btn-ghost btn-sm" onClick={() => fetchRegistry()} title="重新读取注册表">
            <RefreshCw size={12} /> {uiText('刷新', 'Refresh')}
          </button>
        </div>

        <p style={{ color: 'var(--text-muted)', fontSize: 12 }}>
          每条环境按机器 × CLI × 协议 × profile 注册；在线表示接入可用，不代表正在执行。
        </p>
        <p style={{ fontSize: 12 }}>{uiText('已注册环境', 'Registered environments')} {safeRegistry.length} 个 · 在线 {onlineEnvironmentCount} 个 · CLI 类型 {runtimeTypeCount} 种</p>

        {registryError && (
          <div role="alert" style={{ color: 'var(--red)', fontSize: 12, marginBottom: 6 }}>{registryError}</div>
        )}

        {isMobileClient ? (
          <section aria-label="移动端运行时说明" style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 12, margin: '10px 0', background: 'var(--bg-muted, var(--bg))' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Smartphone size={15} color="var(--accent, var(--blue))" />
              <strong style={{ fontSize: 12.5 }}>手机端远程控制模式</strong>
              <span style={{ flex: 1 }} />
              <span style={{ color: taskExecutionReady ? 'var(--green)' : 'var(--orange, #c80)', fontSize: 11 }}>
                {taskExecutionReady ? '远程任务执行已就绪' : '远程任务执行尚未就绪'}
              </span>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: 11.5, margin: '6px 0 0' }}>
              手机端不连接本机 CLI，可使用共享运行时或管理在线桌面节点。
            </p>
          </section>
        ) : (
        <section aria-label="本机执行器凭据" style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 12, margin: '10px 0', background: 'var(--bg)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <ShieldCheck size={15} color="var(--green)" />
            <strong style={{ fontSize: 12.5 }}>{uiText('本机执行器', 'Local runner')}</strong>
            <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>为每台运行 DSh / Codex 的机器单独注册凭据</span>
            <div style={{ flex: 1 }} />
            <span style={{ color: taskExecutionReady ? 'var(--green)' : 'var(--orange, #c80)', fontSize: 11 }}>
              {taskExecutionReady ? '远程任务执行已就绪' : '远程任务执行尚未就绪'}
            </span>
          </div>
          <p style={{ color: 'var(--text-muted)', fontSize: 11.5, margin: '0 0 10px' }}>
            在目标机器启动 daemon 并上报运行时后，即可绑定 Agent。令牌只在创建或轮换时显示一次。项目仓库隔离检出与 diff 审阅仍未接通。
          </p>
          <form onSubmit={(event) => { event.preventDefault(); void saveExecutor(); }} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <label style={{ fontSize: 11.5 }}>执行器名称
              <input aria-label="执行器名称" value={executorName} onChange={(event) => setExecutorName(event.target.value)} placeholder="例如：开发机 DSh" maxLength={128} style={{ marginLeft: 8 }} />
            </label>
            <button className="btn btn-primary btn-sm" type="submit" disabled={executorBusy || !executorName.trim()}>
              {executorBusy ? uiText('处理中…', 'Processing…') : '注册本机执行器'}
            </button>
          </form>
          {(executorMessage || executorsError) && <div role="alert" style={{ color: 'var(--red)', fontSize: 11.5, marginTop: 8 }}>{executorMessage || executorsError}</div>}
          {executorSecret && <div style={{ marginTop: 10, padding: 10, borderRadius: 6, border: '1px solid var(--orange, #c80)' }}>
            <div style={{ fontSize: 11.5, fontWeight: 600, marginBottom: 6 }}>请立即保存这条一次性凭据</div>
            <code style={{ display: 'block', overflowWrap: 'anywhere', fontSize: 11, userSelect: 'all' }}>{executorCommand}</code>
            <button className="btn btn-ghost btn-sm" style={{ marginTop: 6 }} onClick={() => void copyText(executorCommand)}><Copy size={12} />复制启动命令</button>
          </div>}
          {executors.length > 0 && <div style={{ display: 'grid', gap: 6, marginTop: 10 }}>
            {executors.map((executor) => <div key={executor.id} style={{ display: 'flex', alignItems: 'center', gap: 8, borderTop: '1px solid var(--border)', paddingTop: 7 }}>
              <span style={{ fontSize: 12, fontWeight: 600 }}>{executor.name}</span>
              <code style={{ color: 'var(--text-muted)', fontSize: 10.5 }}>{executor.machine_id}</code>
              <span style={{ color: executor.revoked ? 'var(--red)' : 'var(--text-muted)', fontSize: 10.5 }}>{executor.revoked ? uiText('已撤销', 'Revoked') : '凭据有效'}</span>
              <div style={{ flex: 1 }} />
              {!executor.revoked && <>
                <button className="btn btn-ghost btn-sm" disabled={executorBusy} onClick={() => void rotateSecret(executor.id)}><RotateCcw size={12} />轮换凭据</button>
                <button className="btn btn-ghost btn-sm" disabled={executorBusy} onClick={async () => {
                  setExecutorBusy(true);
                  const result = await revokeExecutor(executor.id);
                  setExecutorBusy(false);
                  setExecutorMessage(result.ok ? '执行器凭据已撤销' : result.error || '撤销失败');
                  if (result.ok && executorSecret?.id === executor.id) setExecutorSecret(null);
                }}>{uiText('撤销', 'Undo')}</button>
              </>}
            </div>)}
          </div>}
        </section>
        )}

        <div className="list-toolbar" role="search" aria-label="筛选运行环境">
          <label className="list-search"><input aria-label="搜索机器或运行时" value={registrySearch} onChange={(event) => setRegistrySearch(event.target.value)} placeholder="搜索机器、CLI 或状态" /></label>
          <span className="list-result-count">{filteredRegistry.length} 个运行环境</span>
        </div>

        {!registryLoading && filteredRegistry.length === 0 && !registryError && (
          <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>
            {registrySearch ? '没有匹配的运行环境。' : '还没有运行时上报。请在执行机器启动运行时服务，保持心跳后刷新。'}
          </p>
        )}

        {filteredRegistry.length > 0 && (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
            <thead>
              <tr style={{ color: 'var(--text-muted)', fontSize: 11, textAlign: 'left' }}>
                <th scope="col" style={{ padding: '4px 6px' }}>{uiText('机器 · CLI', 'Machine · CLI')}</th>
                <th scope="col" style={{ padding: '4px 6px' }}>{uiText('协议族', 'Protocol family')}</th>
                <th scope="col" style={{ padding: '4px 6px' }}>{uiText('状态 · 心跳', 'Status · Heartbeat')}</th>
                <th scope="col" style={{ padding: '4px 6px' }}>{uiText('模型目录', 'Model catalog')}</th>
                <th scope="col" style={{ padding: '4px 6px' }}>{uiText('可见性', 'Visibility')}</th>
                <th scope="col" style={{ padding: '4px 6px' }}>{uiText('绑定 Agent', 'Linked agents')}</th>
                <th scope="col" style={{ padding: '4px 6px', textAlign: 'right' }}>{uiText('操作', 'Actions')}</th>
              </tr>
            </thead>
            <tbody>
              {registryPagination.items.map((row) => (
                <tr key={row.id} style={{ borderTop: '1px solid var(--border)' }}>
                  <td style={{ padding: '6px' }}>
                    {editingRuntimeId === row.id ? <form onSubmit={(event) => {
                      event.preventDefault(); void saveRuntimeName();
                    }} style={{ display: 'grid', gap: 5, minWidth: 210 }}>
                      <input aria-label="运行时新名称" value={runtimeName} maxLength={100}
                        onChange={(event) => setRuntimeName(event.target.value)}
                        placeholder={`${row.machine_name || row.machine_id} · ${row.cli}`} />
                      <label style={{ fontSize: 11 }}><input type="checkbox"
                        aria-label="应用到此机器的所有运行时" checked={applyNameToMachine}
                        onChange={(event) => setApplyNameToMachine(event.target.checked)} /> 此机器的所有运行时</label>
                      <div style={{ display: 'flex', gap: 5 }}>
                        <button type="submit" className="btn btn-primary btn-sm" disabled={renameBusy}>保存名称</button>
                        <button type="button" className="btn btn-ghost btn-sm" disabled={renameBusy}
                          onClick={() => setEditingRuntimeId(null)}>{uiText('取消', 'Cancel')}</button>
                      </div>
                    </form> : <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11.5, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <span>{row.custom_name ? <><span>{row.custom_name}</span><span style={{ color: 'var(--text-muted)' }}> · {row.cli}</span></>
                        : row.display_name || `${row.machine_name || row.machine_id} · ${row.cli}`}</span>
                      {row.host_kind === 'server_shared' && (
                        <span className="chip" style={{ fontSize: 10, padding: '1px 6px', color: 'var(--accent, var(--blue))', borderColor: 'var(--accent-soft-border, var(--border))', background: 'var(--accent-soft, transparent)', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                          <Cloud size={10} /> 远端共享运行时 · 三端共享可用
                        </span>
                      )}
                      {row.accepting === false && (
                        <span className="chip" style={{ fontSize: 10, padding: '1px 6px', color: 'var(--orange, #c80)' }}>
                          已暂停接单
                        </span>
                      )}
                    </div>}
                    <div style={{ color: 'var(--text-muted)', fontSize: 10.5 }}>
                      {row.version || '版本未知'} · {row.source_file || '—'}
                    </div>
                  </td>
                  <td style={{ padding: '6px', fontFamily: 'var(--font-mono)', fontSize: 11 }}>{row.protocol_family}</td>
                  <td style={{ padding: '6px' }}>{statusCell(row)}</td>
                  <td style={{ padding: '6px' }}>{modelCell(row)}</td>
                  <td style={{ padding: '6px', fontSize: 11 }}>
                    {row.visibility === 'public'
                      ? <span style={{ color: 'var(--blue)' }}>公开 · 只共享路由权</span>
                      : <span style={{ color: 'var(--text-muted)' }}>私有 · 仅我</span>}
                  </td>
                  <td style={{ padding: '6px', fontFamily: 'var(--font-mono)' }}>{row.bound_agents}</td>
                  <td style={{ padding: '6px', textAlign: 'right' }}>
                    <button type="button" className="btn btn-ghost btn-sm" aria-label={`查看${row.machine_name || row.machine_id} ${row.cli}用量`}
                      onClick={() => setUsageRuntimeId(row.id)}>查看用量</button>
                    {(row.mine || (isAdmin && row.host_kind === 'server_shared')) && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        aria-label={`${row.accepting === false ? '恢复' : '暂停'}${row.machine_name || row.machine_id} ${row.cli}接单`}
                        onClick={async () => {
                          setActionError(null);
                          const nextAccepting = row.accepting === false;
                          const out = await setAccepting(row.id, nextAccepting);
                          if (!out.ok) setActionError(out.error || '接单状态更新失败');
                        }}
                      >
                        {row.accepting === false ? <><PlayCircle size={12} /> 恢复接单</> : <><PauseCircle size={12} /> 暂停接单</>}
                      </button>
                    )}
                    {row.mine && <button type="button" className="btn btn-ghost btn-sm"
                      aria-label={`扫描${row.machine_name || row.machine_id} ${row.cli}本机技能`}
                      disabled={row.status !== 'online'}
                      onClick={() => setLocalSkillsRuntimeId(row.id)}>本机技能</button>}
                    {row.mine && <button type="button" className="btn btn-ghost btn-sm"
                      aria-label={`重命名${row.machine_name || row.machine_id} ${row.cli}`}
                      onClick={() => {
                        setEditingRuntimeId(row.id);
                        setRuntimeName(row.custom_name || '');
                        setApplyNameToMachine(false);
                        setActionError(null);
                      }}>重命名</button>}
                    {row.mine ? (
                      <button
                        className="btn btn-ghost btn-sm"
                        aria-pressed={row.visibility === 'public'}
                        onClick={async () => {
                          setActionError(null);
                          const out = await setVisibility(row.id, row.visibility !== 'public');
                          if (!out.ok) setActionError(out.error || '可见性更新失败');
                        }}
                      >
                        {row.visibility === 'public' ? '收回私有' : '置为公开'}
                      </button>
                    ) : <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <Pagination {...registryPagination} pageSize={20} onPageChange={registryPagination.setPage} />
      </section>

      </details>
      {usageRuntime && <RuntimeUsagePanel key={usageRuntime.id} runtime={usageRuntime}
        onClose={() => setUsageRuntimeId(null)} />}
      {localSkillsRuntime && <RuntimeLocalSkillsPanel key={localSkillsRuntime.id} runtime={localSkillsRuntime}
        onClose={() => setLocalSkillsRuntimeId(null)} />}

      {isAdmin && <details><summary>历史导入执行记录 · {safeSessions.length} {uiText('条', 'records')}</summary>      <section aria-label="运行时概览" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
          <Stat label="导入日志分组" value={reportedNumber(summary?.sessions)} />
          <Stat label="导入日志 Token 合计" value={reportedNumber(summary?.total_output_tokens)} />
          <Stat label="埋点日志来源" value={reportedSource(summary?.has_instrumented)} />
          <Stat label="CLI 日志来源" value={reportedSource(summary?.has_adapter)} />
        </section>

<section aria-label="运行时会话">
        <p style={{ color: 'var(--text-muted)', fontSize: 12 }}>历史状态来自日志，不能反映进程是否仍在运行。</p>
        <div className="list-toolbar" role="search" aria-label="筛选运行时会话">
          <h3 style={{ fontSize: 12.5, margin: 0, color: 'var(--text-secondary)' }}>{uiText('导入日志记录', 'Imported logs')}</h3>
          <label className="list-search"><input aria-label="搜索会话" value={sessionSearch} onChange={(event) => setSessionSearch(event.target.value)} placeholder="搜索会话、运行时或状态" /></label>
          <span className="list-result-count">{filteredSessions.length} 条日志分组</span>
        </div>
        {!loading && filteredSessions.length === 0 && (
          <p style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>{sessionSearch ? '没有匹配的会话。' : '暂无导入日志记录。'}</p>
        )}
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
          {filteredSessions.length > 0 && (
            <thead>
              <tr style={{ color: 'var(--text-muted)', fontSize: 11, textAlign: 'left' }}>
                <th style={{ padding: '4px 6px' }}>{uiText('会话', 'Session')}</th>
                <th style={{ padding: '4px 6px' }}>{uiText('运行时', 'Runtime')}</th>
                <th style={{ padding: '4px 6px' }}>{uiText('日志标记', 'Log marker')}</th>
                <th style={{ padding: '4px 6px' }}>{uiText('错误', 'Error')}</th>
                <th style={{ padding: '4px 6px', textAlign: 'right' }}>{uiText('操作', 'Actions')}</th>
              </tr>
            </thead>
          )}
          <tbody>
            {sessionPagination.items.map((s) => (
              <tr key={s.session_id} style={{ borderTop: '1px solid var(--border)' }}>
                <td style={{ padding: '6px', fontFamily: 'var(--font-mono)', fontSize: 11 }}>{s.session_id}</td>
                <td style={{ padding: '6px' }}>{s.runtime && s.runtime !== 'unknown' ? s.runtime : '未知（日志未上报）'}</td>
                <td style={{ padding: '6px', color: s.status === 'failed' ? 'var(--red)' : 'var(--text)' }}>{s.status === 'running' ? '日志标记：进行中（实时状态未知）' : s.status === 'success' ? '日志标记：成功' : ['error', 'failed'].includes(s.status || '') ? '日志标记：失败' : '日志状态未知'}</td>
                <td style={{ padding: '6px', color: 'var(--text-muted)', fontSize: 11 }}>{s.error || '—'}</td>
                <td style={{ padding: '6px', textAlign: 'right' }}>
                  <button className="btn btn-ghost btn-sm" title="重试该会话"
                          onClick={async () => {
                            setActionError(null);
                            const out = await retry(s.session_id);
                            if (!out.ok) setActionError(out.error || '重试失败');
                          }}>
                    <RotateCcw size={12} /> {uiText('重试', 'Retry')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <Pagination {...sessionPagination} pageSize={20} onPageChange={sessionPagination.setPage} />
      </section></details>}
    </div>
  );
}



