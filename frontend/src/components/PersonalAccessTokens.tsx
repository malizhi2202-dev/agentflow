import { useTranslation } from '../language';
import { useCallback, useEffect, useState } from 'react';
import { Check, Copy, KeyRound, Plus, ShieldAlert, Trash2 } from 'lucide-react';
import ConfirmDialog from './ConfirmDialog';

type PersonalAccessToken = {
  id: number;
  name: string;
  token_prefix: string;
  scopes: string[];
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
};

const SCOPE_LABELS: Record<string, string> = {
  'project:read': '查看项目',
  'project:write': '编辑项目',
  'project:delete': '删除项目内容',
  'workflow:stop': '停止运行',
  'user:manage': '管理用户',
  'audit:view': '查看审计',
};

function dateLabel(value: string | null) {
  return value ? new Date(value).toLocaleString('zh-CN') : '—';
}

export default function PersonalAccessTokens({ permissions }: { permissions: string[] }) {
  const uiText = useTranslation();
  const [tokens, setTokens] = useState<PersonalAccessToken[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [name, setName] = useState('');
  const [expiresDays, setExpiresDays] = useState(90);
  const [scopes, setScopes] = useState<string[]>(() => {
    const initial = permissions.includes('project:read') ? 'project:read' : permissions[0];
    return initial ? [initial] : [];
  });
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [issuedToken, setIssuedToken] = useState('');
  const [copied, setCopied] = useState(false);
  const [storedConfirmed, setStoredConfirmed] = useState(false);
  const [revokeTarget, setRevokeTarget] = useState<PersonalAccessToken | null>(null);
  const [revoking, setRevoking] = useState(false);
  const [revokeError, setRevokeError] = useState('');

  useEffect(() => {
    setScopes(current => {
      const retained = current.filter(scope => permissions.includes(scope));
      if (retained.length) return retained;
      const initial = permissions.includes('project:read') ? 'project:read' : permissions[0];
      return initial ? [initial] : [];
    });
  }, [permissions]);

  const loadTokens = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const response = await fetch('/api/auth/tokens', { credentials: 'same-origin' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '令牌列表读取失败');
      setTokens(Array.isArray(data.tokens) ? data.tokens : []);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : '令牌列表读取失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void loadTokens(); }, [loadTokens]);

  const createToken = async () => {
    if (creating || !name.trim()) return;
    setCreating(true);
    setCreateError('');
    try {
      const response = await fetch('/api/auth/tokens', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), scopes, expires_days: expiresDays }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '令牌创建失败');
      setIssuedToken(data.token.token);
      setName('');
      setStoredConfirmed(false);
      setCopied(false);
      await loadTokens();
    } catch (error) {
      setCreateError(error instanceof Error ? error.message : '令牌创建失败');
    } finally {
      setCreating(false);
    }
  };

  const copyToken = async () => {
    try {
      await navigator.clipboard.writeText(issuedToken);
      setCopied(true);
    } catch {
      setCreateError('复制失败，请手动复制令牌并安全保存');
    }
  };

  const closeIssuedToken = () => {
    if (!storedConfirmed) return;
    setIssuedToken('');
    setStoredConfirmed(false);
    setCopied(false);
  };

  const revokeToken = async () => {
    if (!revokeTarget || revoking) return;
    setRevoking(true);
    setRevokeError('');
    try {
      const response = await fetch(`/api/auth/tokens/${revokeTarget.id}`, {
        method: 'DELETE', credentials: 'same-origin',
      });
      const data = response.status === 204 ? {} : await response.json();
      if (!response.ok) throw new Error(data.detail || '令牌吊销失败');
      setRevokeTarget(null);
      await loadTokens();
    } catch (error) {
      setRevokeError(error instanceof Error ? error.message : '令牌吊销失败');
    } finally {
      setRevoking(false);
    }
  };

  const sectionStyle: React.CSSProperties = {
    background: 'var(--bg-card)', border: '1px solid var(--border)',
    borderRadius: 'var(--r-md)', padding: '20px 24px', marginBottom: 16,
  };
  const inputStyle: React.CSSProperties = { minWidth: 0, width: '100%', boxSizing: 'border-box' };

  return (
    <>
      <section style={sectionStyle} aria-labelledby="pat-heading">
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12, marginBottom: 16 }}>
          <KeyRound size={18} style={{ color: 'var(--blue)', marginTop: 2 }} />
          <div>
            <h2 id="pat-heading" style={{ margin: 0, fontSize: 15, color: 'var(--text)' }}>{uiText('个人访问令牌', 'Personal access tokens')}</h2>
            <p style={{ margin: '5px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>
              用于 CLI 和自动化调用。令牌只在创建时显示一次；权限不会超过当前账号，且会在每次请求时重新核对。
            </p>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(180px, 1.5fr) minmax(130px, .7fr)', gap: 10 }}>
          <label style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{uiText('令牌名称', 'Token name')}
            <input className="input" aria-label={uiText('令牌名称', 'Token name')} autoComplete="off" maxLength={128}
              style={inputStyle} value={name} onChange={event => setName(event.target.value)} />
          </label>
          <label style={{ fontSize: 11, color: 'var(--text-secondary)' }}>有效期
            <select className="input" aria-label="令牌有效期" style={inputStyle}
              value={expiresDays} onChange={event => setExpiresDays(Number(event.target.value))}>
              <option value={30}>30 天</option><option value={90}>90 天</option><option value={365}>365 天</option>
            </select>
          </label>
        </div>

        <div style={{ marginTop: 12 }}>
          <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 7 }}>权限范围（按需选择）</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 7 }}>
            {permissions.map(permission => (
              <label key={permission} style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 12,
                color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: '7px 9px' }}>
                <input type="checkbox" aria-label={SCOPE_LABELS[permission] || permission}
                  checked={scopes.includes(permission)}
                  onChange={event => setScopes(current => event.target.checked
                    ? [...new Set([...current, permission])]
                    : current.filter(scope => scope !== permission))} />
                <span>{SCOPE_LABELS[permission] || permission}</span>
                <code style={{ marginLeft: 'auto', fontSize: 9, color: 'var(--text-muted)' }}>{permission}</code>
              </label>
            ))}
            {permissions.length === 0 && <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>当前账号没有全局权限，可创建仅身份令牌访问自己有权使用的资源。</span>}
          </div>
          {scopes.length === 0 && <p style={{ fontSize: 12, color: 'var(--text-muted)', margin: '8px 0 0' }}>
            仅身份访问：不授予全局权限；每次请求仍按当前账号和资源权限检查。
          </p>}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 14 }}>
          <button className="btn btn-primary btn-sm" disabled={creating || !name.trim()}
            onClick={() => void createToken()}>
            <Plus size={13} /> {creating ? uiText('创建中…', 'Creating…') : '创建令牌'}
          </button>
          <span role="status" style={{ fontSize: 12, color: 'var(--red)' }}>{createError}</span>
        </div>
      </section>

      <section style={sectionStyle} aria-label="已创建的个人访问令牌">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <h2 style={{ margin: 0, fontSize: 14, color: 'var(--text)' }}>{uiText('已创建的令牌', 'Existing tokens')}</h2>
          <button className="btn btn-ghost btn-sm" onClick={() => void loadTokens()} disabled={loading}>{uiText('刷新', 'Refresh')}</button>
        </div>
        {loading ? <div role="status" style={{ fontSize: 12, color: 'var(--text-muted)' }}>正在读取令牌…</div>
          : loadError ? <div role="alert" style={{ fontSize: 12, color: 'var(--red)' }}>{loadError}</div>
          : tokens.length === 0 ? <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>暂无访问令牌</div>
          : <div style={{ display: 'grid', gap: 8 }}>
            {tokens.map(token => (
              <article key={token.id} style={{ display: 'flex', alignItems: 'center', gap: 12,
                border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: '10px 12px' }}>
                <KeyRound size={15} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ fontSize: 12, fontWeight: 650, color: 'var(--text)' }}>{token.name}</div>
                  <div style={{ marginTop: 3, fontSize: 10, color: 'var(--text-muted)', overflowWrap: 'anywhere' }}>
                    <code>{token.token_prefix}</code> · 创建于 {dateLabel(token.created_at)} · 到期 {dateLabel(token.expires_at)}
                    <br />最近使用：{dateLabel(token.last_used_at)}
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                    {token.scopes.length === 0
                      ? <span className="chip">仅身份访问</span>
                      : token.scopes.map(scope => <span key={scope} className="chip">{SCOPE_LABELS[scope] || scope}</span>)}
                  </div>
                </div>
                <button type="button" className="btn btn-danger btn-sm" aria-label={`吊销令牌 ${token.name}`}
                  onClick={() => { setRevokeError(''); setRevokeTarget(token); }}>
                  <Trash2 size={13} /> 吊销
                </button>
              </article>
            ))}
          </div>}
        {revokeError && <div role="alert" style={{ color: 'var(--red)', fontSize: 12, marginTop: 8 }}>{revokeError}</div>}
      </section>

      {issuedToken && <div role="dialog" aria-modal="true" aria-label={uiText('新令牌只显示一次', 'This token is shown only once')}
        style={{ position: 'fixed', inset: 0, zIndex: 1100, display: 'grid', placeItems: 'center', padding: 20,
          background: 'rgba(0,0,0,.48)' }}>
        <div style={{ width: 'min(520px, 100%)', padding: 22, borderRadius: 'var(--r-lg)',
          background: 'var(--bg-card)', border: '1px solid var(--border-strong)', boxShadow: 'var(--shadow-md)' }}>
          <div style={{ display: 'flex', gap: 9, alignItems: 'center', color: 'var(--yellow)', fontSize: 14, fontWeight: 700 }}>
            <ShieldAlert size={18} /> {uiText('新令牌只显示一次', 'This token is shown only once')}
          </div>
          <p style={{ color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.6 }}>
            请立即复制并保存在安全位置。关闭此窗口后将无法再次查看完整令牌。
          </p>
          <code style={{ display: 'block', padding: 12, borderRadius: 'var(--r-sm)', border: '1px solid var(--border)',
            color: 'var(--text)', overflowWrap: 'anywhere', userSelect: 'all' }}>{issuedToken}</code>
          <button className="btn btn-ghost btn-sm" style={{ marginTop: 10 }} onClick={() => void copyToken()}>
            {copied ? <Check size={13} /> : <Copy size={13} />}{copied ? uiText('已复制', 'Copied') : '复制令牌'}
          </button>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 15, fontSize: 12, color: 'var(--text)' }}>
            <input type="checkbox" checked={storedConfirmed} onChange={event => setStoredConfirmed(event.target.checked)} />
            我已安全保存这个令牌
          </label>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 14 }}>
            <button className="btn btn-primary btn-sm" disabled={!storedConfirmed} onClick={closeIssuedToken}>我已安全保存</button>
          </div>
        </div>
      </div>}

      <ConfirmDialog open={Boolean(revokeTarget)} title="确认吊销令牌"
        message={revokeTarget ? `吊销“${revokeTarget.name}”后，使用该令牌的 CLI 和自动化将立即失去访问权限。` : ''}
        danger onCancel={() => { if (!revoking) setRevokeTarget(null); }} onConfirm={() => void revokeToken()} />
    </>
  );
}
