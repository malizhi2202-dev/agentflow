import { LayoutDashboard, ListTodo, Menu, MessageSquare, Shield } from 'lucide-react';

interface Props {
  activeNav: string;
  moreOpen: boolean;
  alertCount?: number;
  onNavigate: (id: string) => void;
  onOpenMore: () => void;
}

const TABS = [
  { id: 'home', label: '工作台', icon: LayoutDashboard },
  { id: 'chat', label: '对话', icon: MessageSquare },
  { id: 'tasks', label: '任务', icon: ListTodo },
  { id: 'approvals', label: '审批', icon: Shield },
] as const;

export default function MobileBottomTabs({ activeNav, moreOpen, alertCount = 0, onNavigate, onOpenMore }: Props) {
  const isPrimaryTab = TABS.some((t) => t.id === activeNav);

  return (
    <nav className="mobile-bottom-tabs" aria-label="移动端主导航">
      {TABS.map((tab) => {
        const Icon = tab.icon;
        const active = !moreOpen && activeNav === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            className={`mobile-tab-btn${active ? ' active' : ''}`}
            aria-current={active ? 'page' : undefined}
            onClick={() => onNavigate(tab.id)}
          >
            <Icon size={18} />
            <span>{tab.label}</span>
          </button>
        );
      })}
      <button
        type="button"
        className={`mobile-tab-btn${moreOpen || !isPrimaryTab ? ' active' : ''}`}
        aria-expanded={moreOpen}
        onClick={onOpenMore}
      >
        <Menu size={18} />
        <span>全部</span>
        {alertCount > 0 && <span className="mobile-tab-badge">{alertCount > 99 ? '99+' : alertCount}</span>}
      </button>
    </nav>
  );
}
