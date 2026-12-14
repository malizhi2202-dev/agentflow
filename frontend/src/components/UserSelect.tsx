import { useTranslation } from '../language';
import { useAuth } from '../stores/auth';
import { User, Shield, LogOut } from 'lucide-react';

interface Props {
  collapsed: boolean;
  onNavigateProfile: () => void;
}

export default function UserArea({ collapsed, onNavigateProfile }: Props) {
  const uiText = useTranslation();
  const { currentUser, isAdmin, logout } = useAuth();
  const curName = currentUser?.name || '...';
  const initial = curName.trim().slice(0, 1).toUpperCase() || 'U';

  if (collapsed) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, width: '100%' }}>
        <button
          type="button"
          onClick={onNavigateProfile}
          className="btn btn-ghost btn-icon"
          aria-label={uiText('用户中心', 'Profile')}
          title={`${curName} · ${uiText('用户中心', 'Profile')}`}
        >
          <span className="avatar-human" style={{ width: 24, height: 24, fontSize: 11 }}>{initial}</span>
        </button>
        <button
          type="button"
          onClick={logout}
          className="btn btn-ghost btn-icon"
          style={{ color: 'var(--text-muted)' }}
          aria-label={uiText('登出', 'Sign out')}
          title={uiText('登出', 'Sign out')}
        >
          <LogOut size={14} />
        </button>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, width: '100%', minWidth: 0 }}>
      <button
        type="button"
        onClick={onNavigateProfile}
        className="btn btn-ghost"
        style={{
          flex: 1,
          minWidth: 0,
          height: 36,
          padding: '0 6px',
          justifyContent: 'flex-start',
          gap: 8,
        }}
        aria-label={uiText('用户中心', 'Profile')}
        title={uiText('用户中心', 'Profile')}
      >
        <span className="avatar-human">{initial}</span>
        <span style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', minWidth: 0, flex: 1, lineHeight: 1.25 }}>
          <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', width: '100%', textAlign: 'left' }}>
            {curName}
          </span>
          <span style={{ fontSize: 10.5, color: isAdmin ? 'var(--accent)' : 'var(--text-muted)', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
            {isAdmin ? <Shield size={10} /> : <User size={10} />}
            {isAdmin ? uiText('管理员', 'Admin') : uiText('成员', 'Member')}
          </span>
        </span>
      </button>

      <button
        type="button"
        onClick={logout}
        className="btn btn-ghost btn-icon"
        style={{ color: 'var(--text-muted)', flexShrink: 0 }}
        aria-label={uiText('登出', 'Sign out')}
        title={uiText('登出', 'Sign out')}
      >
        <LogOut size={14} />
      </button>
    </div>
  );
}
