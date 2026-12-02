import { useEffect, useState } from 'react';
import { Shield, User, ArrowRight, Lock, AlertCircle } from 'lucide-react';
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
    return () => { cancelled = true; };
  }, []);

  const handleLogin = async () => {
    const userId = selected?.id || manualId.trim();
    if (!userId || !password) return;
    setLogging(true);
    setError('');
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ user_id: userId, password }) });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        notifyAuthenticationChanged();
        // 身份由服务端 cookie 携带；整页刷新让所有 store 用新身份重载
        const returnTo = sessionStorage.getItem('agentflow:auth-return-to');
        if (returnTo?.startsWith('/join?')) {
          sessionStorage.removeItem('agentflow:auth-return-to');
          window.location.replace(returnTo);
        } else {
          window.location.reload();
        }
      } else {
        setError(data.detail || `登录失败 (${res.status})`);
      }
    } catch {
      setError('网络错误');
    }
    setLogging(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleLogin();
  };

  const goBack = () => { setSelected(null); setPassword(''); setError(''); };

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', width: '100vw', background: 'var(--bg-app)' }}>
        <div style={{ textAlign: 'center' }}>
          <div style={{ width: 32, height: 32, borderRadius: '50%', border: '2px solid var(--border)', borderTopColor: 'var(--blue)', animation: 'spin 0.7s linear infinite', margin: '0 auto 16px' }} />
          <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>加载中...</p>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', width: '100vw', background: 'var(--bg-app)' }}>
      <div style={{
        background: 'var(--bg-card)', border: '1px solid var(--border-strong)',
        borderRadius: 'var(--r-lg)', padding: '32px 40px', maxWidth: 420, width: '90%',
        boxShadow: 'var(--shadow-md)' }}>
        {/* Logo */}
        <div style={{ textAlign: 'center', marginBottom: 28 }}>
          <span style={{ color: 'var(--blue)', fontWeight: 800, fontSize: 28 }}>◈</span>
          <h1 style={{ fontFamily: 'var(--font-mono)', fontSize: 18, fontWeight: 700, margin: '8px 0 4px', color: 'var(--text)' }}>
            AgentFlow
          </h1>
          <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
            {selected ? `输入密码以「${selected.name}」登录` : '选择用户以继续'}
          </p>
        </div>

        {/* 用户列表 */}
        {!selected ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {users.length === 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <p style={{ fontSize: 12, color: 'var(--text-muted)', margin: 0 }}>
                  当前部署不公开用户列表，请输入用户 ID
                </p>
                <input placeholder="用户 ID（如 admin）" value={manualId}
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
                type="password" placeholder="密码" value={password}
                onChange={e => setPassword(e.target.value)} onKeyDown={handleKeyDown}
                autoFocus
                style={{ width: '100%', paddingLeft: 36, fontSize: 14 }} />
            </div>

            {/* 错误提示 */}
            {error && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--red)', fontSize: 12, marginBottom: 12 }}>
                <AlertCircle size={14} />{error}
              </div>
            )}

            <button onClick={handleLogin} disabled={!password || logging}
              className="btn btn-primary" style={{ width: '100%', padding: '10px 0', fontSize: 14, justifyContent: 'center' }}>
              {logging ? '登录中...' : '登录'}
            </button>
          </div>
        )}

        <p style={{ textAlign: 'center', marginTop: 20, fontSize: 11, color: 'var(--text-muted)' }}>
          会话由服务端签发 · 初始口令见启动日志或部署配置
        </p>
      </div>
    </div>
  );
}
