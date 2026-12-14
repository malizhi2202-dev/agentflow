import { useTranslation } from '../../language';
import { useEffect, useState } from 'react';
import { Cloud, Laptop, RefreshCw, Smartphone, X } from 'lucide-react';
import { useSyncStore } from '../../stores/syncStore';
import type { RuntimePreference } from '../../lib/apiClient';
import { normalizeBaseUrl } from '../../lib/apiClient';

interface Props {
  open: boolean;
  onClose: () => void;
}

export default function SyncServerModal({ open, onClose }: Props) {
  const uiText = useTranslation();
  const {
    serverUrl,
    runtimePreference,
    clientPlatform,
    connection,
    latencyMs,
    statusInfo,
    lastError,
    refreshStatus,
    updateServerUrl,
    updateRuntimePreference,
  } = useSyncStore();

  const [draftUrl, setDraftUrl] = useState(serverUrl);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setDraftUrl(serverUrl);
      setNotice(null);
      void refreshStatus();
    }
  }, [open, serverUrl, refreshStatus]);

  if (!open) return null;

  const isMobile = clientPlatform === 'mobile';

  const handleSave = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setNotice(null);
    const ok = await updateServerUrl(draftUrl);
    setSaving(false);
    if (ok && normalizeBaseUrl(draftUrl) !== serverUrl) {
      window.location.reload();
      return;
    }
    setNotice(ok ? '已连接到同步服务端' : '连接未切换，请检查服务端地址、登录状态与跨域配置');
  };

  return (
    <div className="af-overlay" role="dialog" aria-modal="true" aria-label="同步服务端与运行时连接配置" onClick={onClose}>
      <div className="af-modal" onClick={(e) => e.stopPropagation()}>
        <div className="af-modal-head">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Cloud size={16} color="var(--accent)" />
            <h2>{uiText('同步服务端与三端运行时配置', 'Sync server and runtime settings')}</h2>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭同步配置" onClick={onClose}>
            <X size={15} />
          </button>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
          <span className={`chip ${connection === 'online' ? 'ok' : connection === 'offline' ? 'bad' : 'warn'}`}>
            <span className={`sync-dot ${connection}`} style={{ display: 'inline-block', marginRight: 5 }} />
            {connection === 'online' ? `已连接${latencyMs ? ` · ${latencyMs}ms` : ''}` : connection === 'connecting' ? '检测中…' : '未连通'}
          </span>
          <span className="chip info">
            {isMobile ? <><Smartphone size={12} style={{ verticalAlign: -2, marginRight: 3 }} />手机端（无本机 CLI）</> : <><Laptop size={12} style={{ verticalAlign: -2, marginRight: 3 }} />Web 端（双源运行时）</>}
          </span>
          {statusInfo && (
            <span className="chip mono">
              服务端共享 {statusInfo.server_shared_runtimes} · 在线桥接 {statusInfo.online_executors}
            </span>
          )}
          <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 'auto' }} onClick={() => void refreshStatus()}>
            <RefreshCw size={12} /> 测速
          </button>
        </div>

        <form onSubmit={(e) => void handleSave(e)} style={{ display: 'grid', gap: 12 }}>
          <div>
            <label htmlFor="sync-server-url-input" style={{ display: 'block', fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
              独立同步服务端地址（留空默认当前同源后端）
            </label>
            <input
              id="sync-server-url-input"
              className="input"
              style={{ width: '100%', fontFamily: 'var(--font-mono)', fontSize: 12 }}
              placeholder="例如：https://sync.agentflow.internal 或留空使用同源"
              value={draftUrl}
              onChange={(e) => setDraftUrl(e.target.value)}
            />
          </div>

          <div>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>执行运行时偏好</div>
            <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr 1fr' : 'repeat(3, 1fr)', gap: 8 }}>
              {(
                [
                  { id: 'auto', label: '自动调度', desc: '优先服务端共享与在线节点' },
                  { id: 'server_shared', label: '远端服务端运行时', desc: '三端直连共享池，无需装 CLI' },
                  ...(!isMobile ? [{ id: 'local_cli', label: '优先本机 CLI 桥接', desc: '使用本机目录与 Daemon 节点' }] : []),
                ] as { id: RuntimePreference; label: string; desc: string }[]
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => updateRuntimePreference(opt.id)}
                  style={{
                    textAlign: 'left',
                    padding: '8px 10px',
                    borderRadius: 10,
                    border: `1px solid ${runtimePreference === opt.id ? 'var(--accent)' : 'var(--border-default)'}`,
                    background: runtimePreference === opt.id ? 'var(--accent-soft)' : 'var(--bg-subtle)',
                    color: 'var(--text-primary)',
                    cursor: 'pointer',
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 600 }}>{opt.label}</div>
                  <div className="line-clamp-2" style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>{opt.desc}</div>
                </button>
              ))}
            </div>
          </div>

          {isMobile && (
            <div style={{ padding: '8px 10px', borderRadius: 8, background: 'var(--info-bg)', color: 'var(--info)', fontSize: 12 }}>
              手机端严禁连接手机本机 CLI，仅从同步服务端获取状态并调度远端服务端共享运行时或在线桌面端桥接节点。
            </div>
          )}

          {lastError && <div role="alert" style={{ fontSize: 12, color: 'var(--danger)' }}>{lastError}</div>}
          {notice && <div role="status" style={{ fontSize: 12, color: 'var(--success)' }}>{notice}</div>}

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 4 }}>
            {draftUrl && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDraftUrl('')}>
                恢复同源默认
              </button>
            )}
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>{uiText('关闭', 'Close')}</button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
              {saving ? '连接中…' : '保存并检测连通'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
