import { useTranslation } from '../language';
import { useState } from 'react';
import { KeyRound, ShieldCheck } from 'lucide-react';

function privateIpv4(host: string): boolean {
  const parts = host.split('.');
  if (parts.length !== 4 || parts.some(part => !/^\d{1,3}$/.test(part) || Number(part) > 255)) return false;
  const [first, second] = parts.map(Number);
  return first === 10 || (first === 172 && second >= 16 && second <= 31)
    || (first === 192 && second === 168);
}

export function validCliCallback(value: string): boolean {
  try {
    const url = new URL(value);
    const host = url.hostname;
    return url.protocol === 'http:' && !!url.port && url.pathname === '/callback'
      && !url.username && !url.password && !url.search && !url.hash
      && (host === 'localhost' || host === '127.0.0.1' || privateIpv4(host));
  } catch { return false; }
}

export function cliCallbackDestination(callback: string, code: string, state: string): string {
  if (!validCliCallback(callback) || !/^[0-9a-f]{32,128}$/.test(state) || !code) {
    throw new Error('CLI 回调地址或授权码无效');
  }
  const destination = new URL(callback);
  destination.searchParams.set('code', code);
  destination.searchParams.set('state', state);
  return destination.toString();
}

export default function CliAuthorization({ user }: { user: { id: string; name: string } }) {
  const uiText = useTranslation();
  const params = new URLSearchParams(window.location.search);
  const callback = params.get('callback_url') || '';
  const state = params.get('state') || '';
  const valid = validCliCallback(callback) && /^[0-9a-f]{32,128}$/.test(state);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const approve = async () => {
    if (!valid || busy) return;
    setBusy(true);
    setError('');
    try {
      const response = await fetch('/api/auth/cli-grants', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ callback_url: callback, state }),
      });
      const body = await response.json();
      if (!response.ok || typeof body.code !== 'string') throw new Error(body.detail || '授权失败');
      window.location.assign(cliCallbackDestination(callback, body.code, state));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '授权失败');
      setBusy(false);
    }
  };

  return <main style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 24,
    background: 'var(--bg-app)' }}>
    <section style={{ width: 'min(460px, 100%)', padding: 28, borderRadius: 'var(--r-lg)',
      background: 'var(--bg-card)', border: '1px solid var(--border-strong)', boxShadow: 'var(--shadow-md)' }}>
      <KeyRound size={24} style={{ color: 'var(--blue)' }} />
      <h1 style={{ fontSize: 21, margin: '14px 0 8px' }}>{uiText('授权 AgentFlow CLI', 'Authorize AgentFlow CLI')}</h1>
      {valid ? <>
        <p style={{ color: 'var(--text-secondary)', lineHeight: 1.6 }}>
          允许本机 CLI 以 <strong>{user.name}</strong> 的身份创建仅身份访问令牌。CLI 只能使用你当前有权访问的资源。
        </p>
        <p style={{ fontSize: 12, color: 'var(--text-muted)', overflowWrap: 'anywhere' }}>回调地址：{callback}</p>
        <p style={{ fontSize: 12, color: 'var(--text-muted)' }}>确认后授权码将在五分钟内由 CLI 使用一次。</p>
      </> : <p role="alert" style={{ color: 'var(--red)' }}>CLI 回调地址或随机校验值无效。请从 CLI 重新发起登录。</p>}
      {error && <p role="alert" style={{ color: 'var(--red)' }}>{error}</p>}
      <div style={{ display: 'flex', gap: 10, marginTop: 20 }}>
        <button className="btn btn-primary" disabled={!valid || busy} onClick={() => void approve()}>
          <ShieldCheck size={16} /> {busy ? '授权中…' : '确认授权'}
        </button>
        <button className="btn btn-ghost" onClick={() => window.location.assign('/')}>{uiText('取消', 'Cancel')}</button>
      </div>
    </section>
  </main>;
}
