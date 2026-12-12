import FlowWave from '../components/ui/FlowWave';
import { useEffect, useState } from 'react';
import { Layers, Users, Zap, ChartNoAxesColumn, Shield, User, ArrowRight, Lock, AlertCircle } from 'lucide-react';
import { notifyAuthenticationChanged } from '../stores/auth';

interface SimpleUser { id: string; name: string; role: string; }

export default function LoginPage() {
  const [users, setUsers] = useState<SimpleUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<SimpleUser | null>(null);
  const [manualId, setManualId] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [logging, setLogging] = useState(false);

  useEffect(() => {
    const { pathname, search, hash } = window.location;
    if (pathname !== '/login') {
      // Keep deep links in this history entry, including across a login-page refresh.
      window.history.replaceState({ returnTo: pathname + search + hash }, '', '/login');
    }
    const previousTitle = document.title;
    document.title = '登录 · AgentFlow';
    let cancelled = false;
    const loadLoginOptions = async () => {
      try {
        const configResponse = await fetch('/api/config', { cache: 'no-store' });
        const publicConfig = configResponse.ok ? await configResponse.json() : {};
        if (cancelled) return;
        if (!publicConfig.feature_flags?.anonymous_user_directory) return;
        const usersResponse = await fetch('/api/auth/list', { credentials: 'same-origin' });
        const data = usersResponse.ok ? await usersResponse.json() : { users: [] };
        if (!cancelled) setUsers(data.users || []);
      } catch {
        // Config failure is fail-closed: ask for an ID rather than probing a public user directory.
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void loadLoginOptions();
    return () => { cancelled = true; document.title = previousTitle; };
  }, []);

  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    if (!unavailable) return;
    let stopped = false;
    let timer: number;
    const check = async () => {
      try {
        const response = await fetch('/api/config', { cache: 'no-store' });
        if (!stopped && response.ok && (await response.json()) && !stopped) {
          setUnavailable(false);
          setError('');
          return;
        }
      } catch { /* Retry the public health check only, never the password. */ }
      if (!stopped) timer = window.setTimeout(check, 3500);
    };
    timer = window.setTimeout(check, 2500);
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [unavailable]);

  const handleLogin = async () => {
    const userId = selected?.id || manualId.trim();
    if (!userId || !password || logging) return;
    setUnavailable(false);
    setLogging(true);
    setError('');
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ user_id: userId, password }) });
      const data = await res.json().catch(() => ({}));
      if (res.status >= 500) {
        setUnavailable(true);
        setError('登录服务暂时不可用，正在检查连接…');
      } else if (res.ok && data.ok) {
        notifyAuthenticationChanged();
        // 身份由服务端 cookie 携带；整页刷新让所有 store 用新身份重载
        const returnTo = sessionStorage.getItem('agentflow:auth-return-to');
        if (returnTo?.startsWith('/join?')) {
          sessionStorage.removeItem('agentflow:auth-return-to');
          window.location.replace(returnTo);
        } else {
          const path = window.history.state?.returnTo;
          const destination = new URL(typeof path === 'string' ? path : '/', window.location.origin);
          window.location.replace(destination.origin === window.location.origin ? destination.href : '/');
        }
      } else {
        setError(data.detail || `登录失败 (${res.status})`);
      }
    } catch {
      setUnavailable(true);
      setError('无法连接登录服务，正在检查连接…');
    }
    setLogging(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleLogin();
  };

  const goBack = () => { setUnavailable(false); setSelected(null); setPassword(''); setError(''); };

  if (loading) {
    return (
      <div className="flow-session" role="status">
        <div style={{ textAlign: 'center' }}>
          <div style={{ width: 32, height: 32, borderRadius: '50%', border: '2px solid #31435d', borderTopColor: 'var(--flow-mint)', animation: 'spin 0.7s linear infinite', margin: '0 auto 16px' }} />
          <p>加载中…</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flow-login">
      <FlowWave />
      <div className="flow-brand"><Layers size={30} />AgentFlow</div>
      <div className="flow-intro">
        <h1>智能协作空间</h1>
        <p>与 Agent 一起，从需求走到交付</p>
        <div><span><Zap />智能分工</span><span><Users />团队协作</span><span><ChartNoAxesColumn />进度追踪</span></div>
      </div>
      <div className="flow-auth">
        <h2>欢迎回来</h2>
        <p>{selected ? '输入密码以登录' : users.length ? '选择用户以继续' : '登录 AgentFlow'}</p>
        {/* 用户列表 */}
        {!selected ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {users.length === 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <p style={{ fontSize: 12, color: 'var(--text-muted)', margin: 0 }}>
                  当前部署不公开用户列表，请输入用户 ID
                </p>
                <input aria-label="用户 ID" placeholder="用户 ID（如 admin）" value={manualId}
                  onChange={e => setManualId(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === 'Enter' && manualId.trim()) {
                      setSelected({ id: manualId.trim(), name: manualId.trim(), role: 'user' });
                    }
                  }}
                  autoFocus style={{ width: '100%', fontSize: 14 }} />
                <button className="btn btn-primary" disabled={!manualId.trim()}
                  onClick={() => setSelected({ id: manualId.trim(), name: manualId.trim(), role: 'user' })}
                  style={{ width: '100%', padding: '10px 0', justifyContent: 'center' }}>
                  继续 <ArrowRight size={16} />
                </button>
              </div>
            )}
            {users.map(u => (
              <button key={u.id} onClick={() => setSelected(u)}
                style={{
                  display: 'flex', alignItems: 'center', gap: 12, width: '100%',
                  padding: '12px 16px', border: '1px solid var(--border)',
                  borderRadius: 'var(--r-md)', background: 'var(--bg-main)',
                  cursor: 'pointer', transition: 'all var(--fast)' }}
                onMouseEnter={e => { e.currentTarget.style.borderColor = 'var(--blue)'; e.currentTarget.style.background = 'var(--bg-selected)'; }}
                onMouseLeave={e => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.background = 'var(--bg-main)'; }}
              >
                {u.role === 'admin' ? <Shield size={20} style={{ color: 'var(--blue)', flexShrink: 0 }} /> : <User size={20} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />}
                <div style={{ flex: 1, textAlign: 'left' }}>
                  <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--text)' }}>{u.name}</div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>{u.id} · {u.role === 'admin' ? '管理员' : '用户'}</div>
                </div>
                <ArrowRight size={16} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
              </button>
            ))}
          </div>
        ) : (
          /* 密码输入 */
          <div>
            {/* 选中的用户 */}
            <div style={{
              display: 'flex', alignItems: 'center', gap: 8, padding: '8px 12px',
              background: 'var(--bg-selected)', borderRadius: 'var(--r-md)', marginBottom: 16 }}>
              {selected.role === 'admin' ? <Shield size={16} style={{ color: 'var(--blue)' }} /> : <User size={16} />}
              <span style={{ fontWeight: 600, fontSize: 14 }}>{selected.name}</span>
              <span style={{ fontSize: 11, color: 'var(--text-muted)', marginLeft: 'auto' }}>{selected.role === 'admin' ? '管理员' : '用户'}</span>
              <button onClick={goBack} className="btn btn-ghost btn-xs" style={{ fontSize: 11, color: 'var(--text-muted)' }}>更换</button>
            </div>

            {/* 密码框 */}
            <div style={{ position: 'relative', marginBottom: 12 }}>
              <Lock size={14} style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
              <input
                type="password" aria-label="密码" placeholder="密码" value={password}
                onChange={e => setPassword(e.target.value)} onKeyDown={handleKeyDown}
                autoFocus
                style={{ width: '100%', paddingLeft: 36, fontSize: 14 }} />
            </div>

            {/* 错误提示 */}
            {error && (
              <div role="alert" style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--red)', fontSize: 12, marginBottom: 12 }}>
                <AlertCircle size={14} />{error}
              </div>
            )}

            <button onClick={handleLogin} disabled={!password || logging}
              className="btn btn-primary" style={{ width: '100%', padding: '10px 0', fontSize: 14, justifyContent: 'center' }}>
              {logging ? '登录中...' : '登录'}
            </button>
          </div>
        )}


      </div>
    </div>
  );
}
