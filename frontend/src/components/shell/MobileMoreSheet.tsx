import { Cloud, Mail, Plus, Settings2, Users, X } from 'lucide-react';
import type React from 'react';

export interface MobileNavGroup {
  key: string;
  title: string;
  items: { id: string; label: string; icon: React.ReactNode }[];
}

interface Props {
  open: boolean;
  activeNav: string;
  groups: MobileNavGroup[];
  workspaceName: string;
  onClose: () => void;
  onSelect: (id: string) => void;
  onOpenSync: () => void;
  onOpenInvitations: () => void;
  onOpenMembers: () => void;
  onOpenSettings?: () => void;
  onCreateWorkspace?: () => void;
}

export default function MobileMoreSheet({
  open,
  activeNav,
  groups,
  workspaceName,
  onClose,
  onSelect,
  onOpenSync,
  onOpenInvitations,
  onOpenMembers,
  onOpenSettings,
  onCreateWorkspace,
}: Props) {
  if (!open) return null;

  return (
    <div className="af-drawer-overlay" role="dialog" aria-modal="true" aria-label="全部功能与工作区" onClick={onClose}>
      <div className="af-drawer" onClick={(e) => e.stopPropagation()}>
        <div className="af-modal-head" style={{ padding: '12px 16px', marginBottom: 0 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 15 }}>全部功能</h3>
            <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>当前工作区：{workspaceName}</div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-label="关闭全部菜单" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="af-drawer-body">
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 14 }}>
            <button type="button" className="btn btn-sm" onClick={() => { onClose(); onOpenSync(); }}>
              <Cloud size={13} /> 同步服务端
            </button>
            {onCreateWorkspace && (
              <button type="button" className="btn btn-sm" onClick={() => { onClose(); onCreateWorkspace(); }}>
                <Plus size={13} /> 新建工作区
              </button>
            )}
            <button type="button" className="btn btn-sm" onClick={() => { onClose(); onOpenInvitations(); }}>
              <Mail size={13} /> 邀请
            </button>
            <button type="button" className="btn btn-sm" onClick={() => { onClose(); onOpenMembers(); }}>
              <Users size={13} /> 成员
            </button>
            {onOpenSettings && (
              <button type="button" className="btn btn-sm" onClick={() => { onClose(); onOpenSettings(); }}>
                <Settings2 size={13} /> 设置
              </button>
            )}
          </div>

          {groups.map((group) => (
            <section key={group.key} className="mobile-more-group">
              <div className="mobile-more-group-title">{group.title}</div>
              <div className="mobile-more-grid">
                {group.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`mobile-more-item${activeNav === item.id ? ' active' : ''}`}
                    onClick={() => { onSelect(item.id); onClose(); }}
                  >
                    {item.icon}
                    <span className="line-clamp-1">{item.label}</span>
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
