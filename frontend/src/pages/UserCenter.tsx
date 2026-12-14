import { useTranslation } from '../language';
import { ArrowLeft, Shield, User, Calendar, Circle, Key, FolderOpen } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useAuth } from '../stores/auth';
import PersonalChannels from '../components/PersonalChannels';
import PersonalAccessTokens from '../components/PersonalAccessTokens';
import { clientUsageDisabled, setClientUsageDisabled } from '../components/ClientUsageReporter';

const PERM_LABELS: Record<string, string> = {
  'project:read': '查看项目', 'project:write': '编辑项目',
  'project:delete': '删除产物', 'workflow:stop': '停止流程',
  'user:manage': '管理用户', 'audit:view': '查看审计',
};

const DANGEROUS_PERMS = new Set(['project:delete', 'workflow:stop', 'user:manage', 'audit:view']);

export default function UserCenter({ onBack }: { onBack: () => void }) {
  const uiText = useTranslation();
  const { currentUser, isAdmin, rolePermissions, refreshMe } = useAuth();
  const [profile, setProfile] = useState({ name: '', language: 'zh-Hans', timezone: '', profile_description: '' });
  const [saving, setSaving] = useState(false);
  const [profileMessage, setProfileMessage] = useState('');
  const [usageDisabled, setUsageDisabled] = useState(clientUsageDisabled());
  const [usageMessage, setUsageMessage] = useState('');

  useEffect(() => {
    if (!currentUser) return;
    setProfile({
      name: currentUser.name || '', language: currentUser.language || 'zh-Hans',
      timezone: currentUser.timezone || '', profile_description: currentUser.profile_description || '',
    });
  }, [currentUser]);

  const saveProfile = async () => {
    setSaving(true);
    setProfileMessage('');
    try {
      const response = await fetch('/api/auth/me', {
        method: 'PATCH', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(profile),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '保存失败');
      await refreshMe();
      setProfileMessage('个人资料已保存');
    } catch (error) {
      setProfileMessage(error instanceof Error ? error.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const clearClientUsage = async () => {
    setUsageMessage('');
    try {
      const response = await fetch('/api/client-usage', { method: 'DELETE' });
      if (!response.ok) throw new Error('清除失败，请稍后重试');
      setUsageMessage('本账号已登记的客户端活跃记录已清除');
    } catch (error) {
      setUsageMessage(error instanceof Error ? error.message : '清除失败');
    }
  };

  if (!currentUser) {
    return (
      <div style={{ padding: 40, color: 'var(--text-muted)', textAlign: 'center' }}>
        {uiText('加载中...', 'Loading…')}
      </div>
    );
  }

  const u = currentUser;
  const basePerms = rolePermissions.filter(p => !DANGEROUS_PERMS.has(p));
  const dangerPerms = rolePermissions.filter(p => DANGEROUS_PERMS.has(p));
  const createdAt = u.created_at ? new Date(u.created_at).toLocaleString('zh-CN') : '—';

  const sectionStyle: React.CSSProperties = {
    background: 'var(--bg-card)',
    border: '1px solid var(--border)',
    borderRadius: 'var(--r-md)',
    padding: '20px 24px',
  };

  const labelStyle: React.CSSProperties = {
    fontSize: 10, color: 'var(--text-muted)', fontWeight: 700,
    textTransform: 'uppercase', letterSpacing: 0.05, marginBottom: 8,
  };

  return (
    <div style={{ padding: '24px 32px', maxWidth: 720, margin: '0 auto' }}>
      {/* 顶部 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 28 }}>
        <button onClick={onBack} className="btn btn-ghost btn-sm" aria-label={uiText('返回', 'Back')}>
          <ArrowLeft size={18} />
        </button>
        <h1 style={{ fontSize: 20, fontWeight: 700, margin: 0, color: 'var(--text)' }}>
          {uiText('用户中心', 'Profile')}
        </h1>
      </div>

      {/* 基本信息卡片 */}
      <div style={{ ...sectionStyle, marginBottom: 16 }}>
        <div style={labelStyle}>基本信息</div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 20 }}>
          <div style={{
            width: 56, height: 56, borderRadius: '50%',
            background: isAdmin ? 'var(--blue)' : 'var(--bg-selected)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            flexShrink: 0,
          }}>
            {isAdmin
              ? <Shield size={28} style={{ color: '#fff' }} />
              : <User size={28} style={{ color: 'var(--text-secondary)' }} />}
          </div>
          <div>
            <div style={{ fontSize: 18, fontWeight: 700, color: 'var(--text)' }}>{u.name}</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4 }}>
              <span style={{ fontSize: 12, fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>
                @{u.id}
              </span>
              <span style={{
                fontSize: 10, fontWeight: 600, padding: '2px 8px', borderRadius: 'var(--r-sm)',
                background: isAdmin ? 'var(--blue)' : 'var(--bg-selected)',
                color: isAdmin ? '#fff' : 'var(--text-muted)',
              }}>
                {isAdmin ? uiText('管理员', 'Admin') : uiText('用户', 'User')}
              </span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11, color: u.active ? 'var(--green)' : 'var(--text-muted)' }}>
                <Circle size={6} fill={u.active ? 'var(--green)' : 'var(--text-muted)'} />
                {u.active ? uiText('活跃', 'Active') : uiText('已禁用', 'Disabled')}
              </span>
            </div>
          </div>
        </div>

        {/* 详细信息行 */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <InfoRow icon={<Key size={12} />} label="用户 ID" value={u.id} mono />
          <InfoRow icon={<Calendar size={12} />} label="创建时间" value={createdAt} />
        </div>
      </div>

      <PersonalChannels uid={u.id} admin={isAdmin} />
      <PersonalAccessTokens permissions={rolePermissions} />

      <div style={{ ...sectionStyle, marginBottom: 16 }}>
        <div style={labelStyle}>客户端隐私</div>
        <p style={{ margin: '0 0 12px', color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.6 }}>
          开启时，仅在登录后登记本浏览器安装 ID 和 UTC 活跃日期，保存在本平台数据库并保留 90 天；不采集对话、页面内容、IP、运行时或工作区信息，也不会发送到外部服务。
        </p>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text-secondary)', fontSize: 12 }}>
          <input type="checkbox" checked={!usageDisabled} onChange={event => {
            const disabled = !event.target.checked;
            setClientUsageDisabled(disabled);
            setUsageDisabled(disabled);
            setUsageMessage(disabled ? '已关闭后续登记' : '已开启每日活跃登记');
          }} />
          允许登记此浏览器的每日活跃情况
        </label>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 12 }}>
          <button className="btn btn-ghost btn-sm" onClick={() => void clearClientUsage()}>清除已登记记录</button>
          <span role="status" style={{ color: 'var(--text-muted)', fontSize: 12 }}>{usageMessage}</span>
        </div>
      </div>

      {/* 权限卡片 */}
      <div style={{ ...sectionStyle, marginBottom: 16 }}>
        <div style={labelStyle}>个人资料与偏好</div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{uiText('显示名称', 'Display name')}
            <input className="input" maxLength={128} value={profile.name}
              onChange={event => setProfile({ ...profile, name: event.target.value })} />
          </label>
          <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>界面语言
            <select className="input" value={profile.language}
              onChange={event => setProfile({ ...profile, language: event.target.value })}>
              <option value="zh-Hans">简体中文</option><option value="en">English</option>
              <option value="ja">日本語</option><option value="ko">한국어</option><option value="fr">Français</option>
            </select>
          </label>
          <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>时区（IANA）
            <input className="input" placeholder="Asia/Shanghai；留空使用浏览器时区"
              value={profile.timezone} onChange={event => setProfile({ ...profile, timezone: event.target.value })} />
          </label>
          <label style={{ fontSize: 12, color: 'var(--text-secondary)', gridColumn: '1 / -1' }}>个人简介
            <textarea className="input" rows={3} maxLength={2000} value={profile.profile_description}
              onChange={event => setProfile({ ...profile, profile_description: event.target.value })} />
          </label>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 14 }}>
          <button className="btn btn-primary btn-sm" disabled={saving} onClick={() => void saveProfile()}>
            {saving ? uiText('保存中…', 'Saving…') : '保存资料'}
          </button>
          <span role="status" style={{ fontSize: 12, color: profileMessage.includes('已保存') ? 'var(--green)' : 'var(--red)' }}>
            {profileMessage}
          </span>
        </div>
      </div>

      {/* 权限卡片 */}
      <div style={{ ...sectionStyle, marginBottom: 16 }}>
        <div style={labelStyle}>权限信息</div>

        {/* 基础权限 */}
        <div style={{ marginBottom: 16 }}>
          <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>
            基础权限（角色自带）
          </div>
          {basePerms.length > 0 ? (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {basePerms.map(p => (
                <span key={p} style={{
                  fontSize: 11, padding: '3px 10px', borderRadius: 'var(--r-sm)',
                  background: 'var(--bg-selected)', color: 'var(--text-secondary)',
                  fontFamily: 'var(--font-mono)',
                }}>
                  {PERM_LABELS[p] || p}
                </span>
              ))}
            </div>
          ) : (
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{uiText('无', 'None')}</span>
          )}
        </div>

        {/* 危险权限 */}
        <div>
          <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>
            危险权限（显式授予）
          </div>
          {dangerPerms.length > 0 ? (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {dangerPerms.map(p => (
                <span key={p} style={{
                  fontSize: 11, padding: '3px 10px', borderRadius: 'var(--r-sm)',
                  background: 'rgba(239,68,68,0.1)', color: 'var(--red)',
                  border: '1px solid rgba(239,68,68,0.25)',
                  fontFamily: 'var(--font-mono)',
                }}>
                  {PERM_LABELS[p] || p}
                </span>
              ))}
            </div>
          ) : (
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>无额外危险权限</span>
          )}
        </div>
      </div>

      {/* 归属项目卡片 */}
      <div style={sectionStyle}>
        <div style={labelStyle}>{uiText('归属项目', 'Project')}</div>
        {isAdmin && (!u.project_ids || u.project_ids.length === 0) ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <FolderOpen size={14} style={{ color: 'var(--blue)' }} />
            <span style={{ fontSize: 13, color: 'var(--blue)', fontWeight: 600 }}>全部项目</span>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>（管理员可访问所有项目）</span>
          </div>
        ) : (u.project_ids || []).length > 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {u.project_ids.map(p => (
              <span key={p} style={{
                fontSize: 11, padding: '4px 12px', borderRadius: 'var(--r-sm)',
                background: 'var(--bg-selected)', color: 'var(--text)',
                fontFamily: 'var(--font-mono)',
              }}>
                {p}
              </span>
            ))}
          </div>
        ) : (
          <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>未分配任何项目</span>
        )}
      </div>
    </div>
  );
}

function InfoRow({ icon, label, value, mono }: {
  icon: React.ReactNode; label: string; value: string; mono?: boolean;
}) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <span style={{ color: 'var(--text-muted)', flexShrink: 0 }}>{icon}</span>
      <span style={{ fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }}>{label}</span>
      <span style={{
        fontSize: 12, color: 'var(--text)', fontWeight: 500,
        fontFamily: mono ? 'var(--font-mono)' : undefined,
      }}>
        {value}
      </span>
    </div>
  );
}
