import { useTranslation, LanguageSelect } from './language';
import { Layers, ChevronsDownUp, ChevronsUpDown } from 'lucide-react';
import { lazy, Suspense, useState, useEffect, useRef } from 'react';
import LoginPage from './pages/LoginPage';
import CliAuthorization from './components/CliAuthorization';
import { Users, Settings2, ChevronLeft, PanelLeft, Shield, FileSearch, AlertCircle, Wrench, Bot, Network, FolderKanban, BarChart3, MessageSquare, Radio, Bell, BookOpen, ListTodo, Inbox as InboxIcon, Brain, Timer, Boxes, LayoutDashboard, Plus, Tags, Mail, MessageSquareText, Search, Cloud } from 'lucide-react';
import CommandPalette from './components/shell/CommandPalette';
import SyncServerModal from './components/shell/SyncServerModal';
import GlobalAiAssistantFab from './components/ui/GlobalAiAssistantFab';
import MobileBottomTabs from './components/shell/MobileBottomTabs';
import MobileMoreSheet from './components/shell/MobileMoreSheet';
import { useSyncStore } from './stores/syncStore';
import { subscribeToWebSync } from './utils/webSyncEvents';
import { useCollab } from './stores/collab';
import { useRuntimes } from './stores/runtimes';
const UserManagement = lazy(() => import('./pages/UserManagement'));
const Workbench = lazy(() => import('./pages/Workbench'));
const AuditLog = lazy(() => import('./pages/AuditLog'));
const UserCenter = lazy(() => import('./pages/UserCenter'));
const ToolMarket = lazy(() => import('./pages/ToolMarket'));
const ToolDetail = lazy(() => import('./pages/ToolDetail'));
const AgentBuilder = lazy(() => import('./pages/AgentBuilder'));
const AgentDetail = lazy(() => import('./pages/AgentDetail'));
const OrchestrationPage = lazy(() => import('./pages/OrchestrationPage'));
const OrchestrationListPage = lazy(() => import('./pages/OrchestrationListPage'));
const AgentControlPlane = lazy(() => import('./pages/AgentControlPlane'));
const OrchDocPage = lazy(() => import('./pages/OrchDocPage'));
const MonitoringDashboard = lazy(() => import('./pages/MonitoringDashboard'));
const ConversationCenter = lazy(() => import('./pages/ConversationCenter'));
const ProjectManager = lazy(() => import('./pages/ProjectManager'));
const ProjectDetail = lazy(() => import('./pages/ProjectDetail'));
const AlertsPage = lazy(() => import('./pages/AlertsPage'));
const KnowledgeBase = lazy(() => import('./pages/KnowledgeBase'));
const ApprovalPage = lazy(() => import('./pages/ApprovalPage'));
const Tasks = lazy(() => import('./pages/Tasks'));
const TaskStatuses = lazy(() => import('./pages/TaskStatuses'));
const Inbox = lazy(() => import('./pages/Inbox'));
const Teams = lazy(() => import('./pages/Teams'));
const Memory = lazy(() => import('./pages/Memory'));
const DecisionModels = lazy(() => import('./pages/DecisionModels'));
const Finetune = lazy(() => import('./pages/Finetune'));
const Integration = lazy(() => import('./pages/Integration'));
const Automations = lazy(() => import('./pages/Automations'));
const Runtimes = lazy(() => import('./pages/Runtimes'));
const TaskDetail = lazy(() => import('./pages/TaskDetail'));
const SecurityPage = lazy(() => import('./pages/SecurityPage'));
import UserArea from './components/UserSelect';
import WorkspaceMemberDialog from './components/workspace/WorkspaceMemberDialog';
import WorkspaceSettingsDialog from './components/workspace/WorkspaceSettingsDialog';
import WorkspaceInvitationsDialog from './components/workspace/WorkspaceInvitationsDialog';
import FeedbackDialog from './components/FeedbackDialog';
import ClientUsageReporter from './components/ClientUsageReporter';
const WorkspaceShareJoinPage = lazy(() => import('./components/workspace/WorkspaceShareJoinPage'));
const Onboarding = lazy(() => import('./components/Onboarding'));
import { setActiveWorkspaceId } from './lib/workspaceContext';

interface WorkspaceOption {
  id: number;
  name: string;
  slug: string;
  issue_prefix: string;
  role: string;
}
import ForcePasswordChange from './components/ForcePasswordChange';
import ErrorBoundary from './components/ErrorBoundary';
import { startAuthSynchronization, useAuth } from './stores/auth';
import { useStageConfig } from './stores/stageConfig';
import { safeFetch } from './utils/requestDedup';
import AppTopBar from './components/ui/AppTopBar';
import { useChat } from './stores/chat';
import { useTeams } from './stores/teams';
import { useAgents } from './stores/agents';
import { identify, initAnalytics } from './lib/analytics';
import { installFreezeWatchdog } from './lib/freezeWatchdog';

function EmptyPerm() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--text-muted)', gap: 12 }}>
      <AlertCircle size={40} style={{ opacity: 0.3 }} />
      <p style={{ fontSize: 14 }}>暂无此功能权限</p>
      <p style={{ fontSize: 11 }}>请联系管理员分配相应权限</p>
    </div>
  );
}

type NavItem = { id: string; label: string; icon: React.ReactNode; perm?: string; adminOnly?: boolean; badge?: 'alerts' };
type NavGroup = { key: string; title: string; items: NavItem[] };

/** 冻结 v1.1 Web IA：六个业务域、23 个一级页。权限仍由各页面和后端校验。 */
const navigation = (t: ReturnType<typeof useTranslation>): NavGroup[] => [
  {
    key: 'collaboration', title: t('协同交付', 'Delivery'), items: [
      { id: 'home', label: t('工作台', 'Workspace'), icon: <LayoutDashboard size={16} /> },
      { id: 'chat', label: t('对话中心', 'Chat'), icon: <MessageSquare size={16} /> },
      { id: 'inbox', label: t('收件箱', 'Inbox'), icon: <InboxIcon size={16} /> },
      { id: 'approvals', label: t('审批', 'Approvals'), icon: <Shield size={16} /> },
      { id: 'teams', label: t('团队', 'Teams'), icon: <Users size={16} /> },
    ],
  },
  {
    key: 'projects', title: t('项目与任务', 'Projects & tasks'), items: [
      { id: 'projects', label: t('项目', 'Projects'), icon: <FolderKanban size={16} /> },
      { id: 'tasks', label: t('任务', 'Tasks'), icon: <ListTodo size={16} /> },
      { id: 'task-statuses', label: t('任务状态', 'Task statuses'), icon: <Tags size={16} /> },
    ],
  },
  {
    key: 'capabilities', title: t('智能体与能力', 'Agents & tools'), items: [
      { id: 'agents', label: 'Agent', icon: <Bot size={16} /> },
      { id: 'tools', label: t('工具库', 'Tools'), icon: <Wrench size={16} /> },
      { id: 'knowledge', label: t('知识库', 'Knowledge'), icon: <BookOpen size={16} /> },
      { id: 'memory', label: t('记忆中心', 'Memory'), icon: <Brain size={16} /> },
    ],
  },
  {
    key: 'execution', title: t('编排与执行', 'Execution'), items: [
      { id: 'orchestration', label: t('场景', 'Scenarios'), icon: <Network size={16} /> },
      { id: 'automations', label: t('自动化', 'Automation'), icon: <Timer size={16} /> },
      { id: 'control-plane', label: t('Agent 管控', 'Agent control'), icon: <Radio size={16} /> },
      { id: 'runtimes', label: t('运行时', 'Runtimes'), icon: <Boxes size={16} /> },
    ],
  },
  {
    key: 'models', title: t('模型与微调', 'Models & training'), items: [
      { id: 'decision-models', label: t('决策模型目录', 'Decision models'), icon: <Brain size={16} /> },
      { id: 'finetune', label: t('微调工厂', 'Fine-tuning'), icon: <Wrench size={16} /> },
    ],
  },
  {
    key: 'governance', title: t('观测与系统治理', 'Governance'), items: [
      { id: 'monitor', label: t('监控', 'Monitoring'), icon: <BarChart3 size={16} />, adminOnly: true },
      { id: 'alerts', label: t('告警中心', 'Alerts'), icon: <Bell size={16} />, badge: 'alerts' },
      { id: 'users', label: t('用户管理', 'Users'), icon: <Shield size={16} />, perm: 'user:manage' },
      { id: 'audit', label: t('审计日志', 'Audit log'), icon: <FileSearch size={16} />, perm: 'audit:view' },
      { id: 'security', label: t('安全策略', 'Security'), icon: <Shield size={16} />, adminOnly: true },
    ],
  },
];

/** 壳层面包屑文案（v22-ui-align W1）：页面名只在这里出现一次，页面内不再写大字标题。 */
export default function App() {
  const t = useTranslation();
  const NAV_GROUPS = navigation(t);
  const getInitialNav = () => {
    const path = window.location.pathname;
    if (path.startsWith('/orchestration')) return 'orchestration';
    if (path.startsWith('/agents')) return 'agents';
    if (path.startsWith('/tasks')) return 'tasks';
    if (path.startsWith('/task-statuses')) return 'task-statuses';
    if (path.startsWith('/inbox')) return 'inbox';
    if (path.startsWith('/approvals')) return 'approvals';
    if (path.startsWith('/chat')) return 'chat';
    if (path.startsWith('/teams')) return 'teams';
    if (path.startsWith('/knowledge')) return 'knowledge';
    if (path.startsWith('/memory')) return 'memory';
    if (path.startsWith('/tools')) return 'tools';
    if (path.startsWith('/automations')) return 'automations';
    if (path.startsWith('/control-plane') || path.startsWith('/agent-control')) return 'control-plane';
    if (path.startsWith('/runtimes')) return 'runtimes';
    if (path.startsWith('/decision-models')) return 'decision-models';
    if (path.startsWith('/finetune')) return 'finetune';
    if (path.startsWith('/monitor')) return 'monitor';
    if (path.startsWith('/alerts')) return 'alerts';
    if (path.startsWith('/audit')) return 'audit';
    if (path.startsWith('/replay')) return 'replay';
    if (path.startsWith('/security')) return 'security';
    if (path.startsWith('/isolation')) return 'isolation';
    if (path.startsWith('/users')) return 'users';
    if (path.startsWith('/projects')) return 'projects';
    // 原型口径：登录后默认首页 = 工作台；已知旧路径仍回落到项目页
    if (path === '/' || path === '' || path === '/login') return 'home';
    return 'projects';
  };
  const [nav, setNav] = useState(getInitialNav);
  const activeNav = useRef(nav);
  activeNav.current = nav;
  const [folded, setFolded] = useState(() =>
    NAV_GROUPS.filter(group => !group.items.some(item => item.id === nav)).map(group => group.key)
  );
  useEffect(() => {
    const active = NAV_GROUPS.find(group => group.items.some(item => item.id === nav));
    if (active) setFolded(prev => prev.includes(active.key) ? NAV_GROUPS.map(group => group.key).filter(key => key !== active.key) : prev);
  }, [nav]);
  const [, setNavTick] = useState(0);
  const [commandOpen, setCommandOpen] = useState(false);
  const [syncOpen, setSyncOpen] = useState(false);
  const [mobileMoreOpen, setMobileMoreOpen] = useState(false);
  const [isMobileViewport, setIsMobileViewport] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 768);
  const syncConnection = useSyncStore((state) => state.connection);
  const syncServerUrl = useSyncStore((state) => state.serverUrl);
  const refreshSyncStatus = useSyncStore((state) => state.refreshStatus);
  const refreshSyncPlatform = useSyncStore((state) => state.refreshPlatform);
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommandOpen(true);
      } else if (event.key === 'Escape') {
        setCommandOpen(false);
        setSyncOpen(false);
        setMobileMoreOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);
  const [onboardingConversationId, setOnboardingConversationId] = useState<number | null>(null);
  const [automationFocusId, setAutomationFocusId] = useState<number | null>(null);
  const [projectDetailId, setProjectDetailId] = useState<number | null>(null);
  const [taskDetailId, setTaskDetailId] = useState<number | null>(null);
  const [toolDetail, setToolDetail] = useState<any>(null);
  const [agentDetail, setAgentDetail] = useState<any>(null);
  const [agentSaveError, setAgentSaveError] = useState<string | null>(null);
  const [agentAttachment, setAgentAttachment] = useState<{ kind: 'team' | 'squad'; ref: string } | null>(null);
  const [teamFocus, setTeamFocus] = useState<{ kind: 'team' | 'squad'; ref: string } | null>(null);
  const [collapsed, setCollapsed] = useState(() => window.innerWidth <= 720);
  useEffect(() => {
    const compactNavigation = () => {
      const mobile = window.innerWidth <= 768;
      setIsMobileViewport(mobile);
      if (!mobile) setMobileMoreOpen(false);
      if (window.innerWidth <= 720) setCollapsed(true);
      refreshSyncPlatform();
    };
    window.addEventListener('resize', compactNavigation);
    return () => window.removeEventListener('resize', compactNavigation);
  }, [refreshSyncPlatform]);
  const { isAdmin, rolePermissions, fetchMe, fetchUsers, loaded, currentUser, mustChangePassword } = useAuth();
  const [alertCount, setAlertCount] = useState(0);
  const [workspaces, setWorkspaces] = useState<WorkspaceOption[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceIdState] = useState<number | null>(null);
  const [unreadWorkspaceIds, setUnreadWorkspaceIds] = useState<Set<number>>(() => new Set());
  const [workspaceManagerOpen, setWorkspaceManagerOpen] = useState(false);
  const [workspaceSettingsOpen, setWorkspaceSettingsOpen] = useState(false);
  const [workspaceInvitationsOpen, setWorkspaceInvitationsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [workspaceError, setWorkspaceError] = useState(false);
  const [workspaceReady, setWorkspaceReady] = useState(false);
  const [workspaceReadyUserId, setWorkspaceReadyUserId] = useState<string | null>(null);
  const [workspaceCreationDisabled, setWorkspaceCreationDisabled] = useState(false);

  useEffect(() => {
    installFreezeWatchdog();
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetch('/api/config', { cache: 'no-store' })
      .then(async (response) => response.ok ? response.json() : null)
      .then((publicConfig) => {
        initAnalytics(publicConfig ? {
          key: publicConfig.posthog_key || '',
          host: publicConfig.posthog_host || '',
          environment: publicConfig.analytics_environment || '',
        } : null);
        if (!cancelled && typeof publicConfig?.workspace_creation_disabled === 'boolean') {
          setWorkspaceCreationDisabled(publicConfig.workspace_creation_disabled);
        }
      })
      .catch(() => { initAnalytics(null); /* keep the UI available if public config is temporarily unreachable */ });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (currentUser) identify(currentUser.id, {
      email: currentUser.email || '',
      name: currentUser.name,
    });
  }, [currentUser?.id, currentUser?.email, currentUser?.name]);

  useEffect(() => {
    if (!currentUser) return;
    void refreshSyncStatus();
  }, [currentUser?.id, syncServerUrl, refreshSyncStatus]);

  useEffect(() => {
    if (!currentUser || !workspaceReady || activeWorkspaceId === null) return;
    const timers = new Map<string, number>();
    const unsubscribe = subscribeToWebSync((type) => {
      // A single committed update can produce many hints. Fetch once per resource.
      if (timers.has(type)) return;
      timers.set(type, window.setTimeout(() => {
        timers.delete(type);
        handleUpdate(type);
      }, 350));
    });
    function handleUpdate(type: string) {
      if (type === 'task:updated' || type === 'run:updated' || type === 'resync') {
        if (activeNav.current !== 'tasks') void useCollab.getState().fetchTasks();
      }
      if (type === 'inbox:updated' || type === 'resync') {
        const inbox = useCollab.getState();
        void inbox.fetchInbox({ includeArchived: inbox.inboxIncludeArchived, offset: inbox.inboxOffset });
      }
      if (type === 'runtime:updated' || type === 'resync') {
        const runtimes = useRuntimes.getState();
        void Promise.all([
          ...(useAuth.getState().isAdmin ? [runtimes.fetchAll()] : []),
          runtimes.fetchRegistry(),
          runtimes.fetchExecutors(),
          runtimes.fetchAgentOptions(),
        ]);
      }
      window.dispatchEvent(new CustomEvent('agentflow:web-sync', { detail: { type } }));
    }
    return () => { unsubscribe(); timers.forEach(timer => window.clearTimeout(timer)); };
  }, [currentUser?.id, workspaceReady, activeWorkspaceId, syncServerUrl]);

  // 身份真相源：服务端会话（cookie）。挂载时问一次 /api/auth/me
  useEffect(() => {
    const stopAuthSynchronization = startAuthSynchronization();
    fetchMe().then(() => {
      const state = useAuth.getState();
      if (state.isAdmin) fetchUsers();
    });
    return stopAuthSynchronization;
  }, []);

  useEffect(() => {
    if (!loaded || !currentUser) {
      setActiveWorkspaceId(null);
      setActiveWorkspaceIdState(null);
      setWorkspaces([]);
      setWorkspaceReady(false);
      setWorkspaceReadyUserId(null);
      return;
    }
    let cancelled = false;
    const storageKey = `agentflow:workspace:${currentUser.id}`;
    const stored = Number(localStorage.getItem(storageKey));
    setActiveWorkspaceId(Number.isInteger(stored) && stored > 0 ? stored : null);
    setWorkspaceReady(false);
    setWorkspaceError(false);
    fetch('/api/workspaces')
      .then(async (response) => {
        if (!response.ok) throw new Error('工作区列表加载失败');
        return response.json() as Promise<{ workspaces?: WorkspaceOption[] }>;
      })
      .then((body) => {
        if (cancelled) return;
        const rows = Array.isArray(body.workspaces) ? body.workspaces : [];
        const selected = rows.find((row) => row.id === stored)
          || rows.find((row) => row.slug === 'default')
          || rows[0]
          || null;
        setWorkspaces(rows);
        setActiveWorkspaceIdState(selected?.id ?? null);
        setActiveWorkspaceId(selected?.id ?? null);
        if (selected) localStorage.setItem(storageKey, String(selected.id));
        else localStorage.removeItem(storageKey);
      })
      .catch(() => {
        if (cancelled) return;
        setWorkspaceError(true);
        setWorkspaces([]);
        setActiveWorkspaceIdState(null);
        setActiveWorkspaceId(null);
      })
      .finally(() => {
        if (!cancelled) {
          setWorkspaceReadyUserId(currentUser.id);
          setWorkspaceReady(true);
        }
      });
    return () => { cancelled = true; };
  }, [loaded, currentUser?.id]);

  useEffect(() => {
    if (!workspaceReady || activeWorkspaceId === null || !currentUser) {
      setUnreadWorkspaceIds(new Set());
      return;
    }
    let cancelled = false;
    const refreshUnreadSummary = async () => {
      try {
        const response = await fetch('/api/inbox/unread-summary', { cache: 'no-store' });
        if (!response.ok) throw new Error('收件箱摘要暂不可用');
        const rows = await response.json() as Array<{ workspace_id?: string | number; count?: number }>;
        if (cancelled) return;
        const ids = Array.isArray(rows)
          ? rows.filter((row) => Number(row.count) > 0)
            .map((row) => Number(row.workspace_id))
            .filter((id) => Number.isInteger(id) && id > 0)
          : [];
        setUnreadWorkspaceIds(new Set(ids));
      } catch {
        if (!cancelled) setUnreadWorkspaceIds(new Set());
      }
    };
    void refreshUnreadSummary();
    const interval = window.setInterval(() => { void refreshUnreadSummary(); }, 30_000);
    window.addEventListener('focus', refreshUnreadSummary);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
      window.removeEventListener('focus', refreshUnreadSummary);
    };
  }, [workspaceReady, activeWorkspaceId, currentUser?.id]);

  // 阶段模型：登录后再拉（后端单一事实源，失败回退默认表）
  const fetchStageConfig = useStageConfig((st) => st.fetchStageConfig);
  useEffect(() => { if (currentUser) fetchStageConfig(); }, [currentUser, fetchStageConfig]);

  // 轮询告警数量（接入去重层，降低频率 15s → 30s）；未登录不轮询
  useEffect(() => {
    if (!currentUser) return;
    const pollAlerts = () => {
      safeFetch('/api/alerts/count').then(result => {
        if (result.ok && result.data) {
          setAlertCount(result.data.unacknowledged || 0);
        }
      });
    };
    pollAlerts();
    const t = setInterval(pollAlerts, 30000);
    return () => clearInterval(t);
  }, [currentUser]);

  useEffect(() => {
    if (loaded && currentUser && window.location.pathname === '/login') {
      window.history.replaceState(null, '', '/');
    }
  }, [loaded, currentUser]);

  // 所有 hook 之后再决定渲染哪个壳（不能像旧代码那样在 hook 之间 return）
  if (loaded && window.location.pathname === '/join' && !mustChangePassword) {
    return <Suspense fallback={<div>正在读取邀请…</div>}>
      <WorkspaceShareJoinPage currentUser={currentUser ? { id: currentUser.id, name: currentUser.name } : null} />
    </Suspense>;
  }
  if (!loaded) {
    return (
      <div className="flow-session" role="status">
        <span className="af-busy-label">正在确认登录状态…</span>
      </div>
    );
  }
  if (!currentUser) return <LoginPage />;
  if (mustChangePassword) return <ForcePasswordChange />;
  if (window.location.pathname === '/auth/cli') {
    return <CliAuthorization user={currentUser} />;
  }
  if (!workspaceReady || workspaceReadyUserId !== currentUser.id) {
    return <div style={{ display: 'grid', placeItems: 'center', height: '100vh', color: 'var(--text-muted)' }}>
      <span className="af-busy-label">正在加载工作区…</span>
    </div>;
  }

  if (workspaceError) return (
    <div className="flow-session" role="alert">
      <div>工作区加载失败，请检查服务连接。 <button className="btn" onClick={() => window.location.reload()}>重新连接</button></div>
    </div>
  );

  const switchWorkspace = (value: string) => {
    const workspaceId = Number(value);
    const workspace = workspaces.find((row) => row.id === workspaceId);
    if (!workspace) return;
    localStorage.setItem(`agentflow:workspace:${currentUser.id}`, String(workspace.id));
    setActiveWorkspaceId(workspace.id);
    setActiveWorkspaceIdState(workspace.id);
    window.location.reload();
  };

  const createWorkspace = async () => {
    const name = window.prompt('工作区名称');
    if (!name?.trim()) return;
    const response = await fetch('/api/workspaces', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: name.trim() }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body.workspace) {
      window.alert(body.detail || '创建工作区失败');
      return;
    }
    const created = body.workspace as WorkspaceOption;
    localStorage.setItem(`agentflow:workspace:${currentUser.id}`, String(created.id));
    setActiveWorkspaceId(created.id);
    window.location.reload();
  };

  const finishWorkspaceLeave = (workspaceId: number) => {
    const remaining = workspaces.filter((workspace) => workspace.id !== workspaceId);
    const storageKey = `agentflow:workspace:${currentUser.id}`;
    if (remaining[0]) localStorage.setItem(storageKey, String(remaining[0].id));
    else localStorage.removeItem(storageKey);
    setWorkspaceManagerOpen(false);
    window.location.reload();
  };

  const acceptWorkspaceInvitation = (workspaceId: number) => {
    localStorage.setItem(`agentflow:workspace:${currentUser.id}`, String(workspaceId));
    setActiveWorkspaceId(workspaceId);
    window.location.reload();
  };

  if (currentUser.onboarded_at === null) {
    return <Suspense fallback={<div>正在加载首次使用引导…</div>}><Onboarding
      key={currentUser.id} user={currentUser} workspaces={workspaces} workspaceId={activeWorkspaceId}
      creationDisabled={workspaceCreationDisabled}
      onFinished={(updatedUser, workspaceId, conversationId) => {
        if (workspaceId) {
          localStorage.setItem(`agentflow:workspace:${currentUser.id}`, String(workspaceId));
          window.location.reload();
        } else {
          useAuth.setState({ currentUser: updatedUser });
          if (conversationId) {
            setOnboardingConversationId(conversationId);
            setNav('chat');
          }
        }
      }} />
    </Suspense>;
  }

  if (workspaces.length === 0) {
    return <main style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 24,
      background: 'var(--bg-app)', color: 'var(--text-primary)' }}>
      <section style={{ maxWidth: 460, padding: 32, border: '1px solid var(--border)',
        borderRadius: 18, background: 'var(--bg-panel)', textAlign: 'center' }}>
        <Boxes size={30} color="var(--blue)" />
        <h1 style={{ margin: '14px 0 8px', fontSize: 22 }}>{workspaceCreationDisabled ? '加入一个工作区' : '先创建或加入一个工作区'}</h1>
        <p style={{ margin: '0 0 20px', color: 'var(--text-secondary)', lineHeight: 1.6 }}>
          {workspaceCreationDisabled
            ? '当前部署已关闭工作区创建，请接受邀请加入现有工作区。'
            : '工作区成员资格决定任务、运行记录和协作数据的访问范围。'}
        </p>
        {!workspaceCreationDisabled && <button type="button" className="btn btn-primary" onClick={() => void createWorkspace()}>
          <Plus size={15} /> 创建工作区
        </button>}
        <button type="button" className="btn btn-ghost" style={{ marginLeft: 8 }}
          onClick={() => setWorkspaceInvitationsOpen(true)}><Mail size={15} /> 查看邀请</button>
      </section>
      {workspaceInvitationsOpen && <WorkspaceInvitationsDialog
        onClose={() => setWorkspaceInvitationsOpen(false)} onAccepted={acceptWorkspaceInvitation} />}
    </main>;
  }

  const perm = (p: string) => isAdmin || rolePermissions.includes(p);

  const navigate = (id: string) => {
    if (id !== 'teams') setTeamFocus(null);
    // 页面级详情覆盖主导航渲染；切换侧栏时必须先清掉旧详情态，否则旧页面会盖住新 nav。
    setTaskDetailId(null);
    setProjectDetailId(null);
    setToolDetail(null);
    setAgentDetail(null);
    setAgentSaveError(null);
    setAgentAttachment(null);
    setNav(id);
    if (typeof window !== 'undefined' && window.history?.pushState) {
      const targetPath = id === 'home' ? '/' : `/${id}`;
      if (window.location.pathname !== targetPath) {
        window.history.pushState(null, '', targetPath);
      }
    }
    setNavTick((n) => n + 1);
  };

  const renderContent = () => {
    if (taskDetailId !== null) return <TaskDetail taskId={taskDetailId} onOpenConversation={id => { setOnboardingConversationId(id); setTaskDetailId(null); setNav('chat'); }} onBack={() => setTaskDetailId(null)} onOpenTask={(id) => setTaskDetailId(id)} onOpenProject={(id) => { setTaskDetailId(null); setProjectDetailId(id); setNav('projects'); }} onContinueChat={async (agentId) => {
      const chat = useChat.getState();
      await chat.loadConversations();
      const existing = useChat.getState().conversations
        .filter((conversation) => conversation.agent_id === agentId && !conversation.archived_at)
        .sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime())[0];
      if (existing) useChat.getState().selectConversation(existing);
      else await useChat.getState().createConversation(agentId);
      setTaskDetailId(null);
      setNav('chat');
    }} />;
    if (agentDetail) {
      var handleSaveAgent = async function(data: any) {
        setAgentSaveError(null);
        var savedAgent = data;
        if (!data._alreadySaved) {
          var targetId = data.id || agentDetail?.id;
          var url = targetId ? '/api/agents/' + targetId : '/api/agents';
          var method = targetId ? 'PUT' : 'POST';
          var res = await fetch(url, { method: method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
          if (!res.ok) {
            var err = await res.json().catch(function() { return { detail: '保存失败 (' + res.status + ')' }; });
            setAgentSaveError(err.detail || '保存失败');
            return;
          }
          savedAgent = await res.json().catch(function() { return data; });
        }
        if (savedAgent?.id) {
          useAgents.setState(function(state) {
            return { agents: [savedAgent, ...state.agents.filter(function(agent) { return agent.id !== savedAgent.id; })] };
          });
        }
        if (agentAttachment) {
          var membership = agentAttachment.kind === 'team'
            ? await useTeams.getState().claimAsset(agentAttachment.ref, 'agents', Number(savedAgent.id))
            : await useTeams.getState().addSquadMember(agentAttachment.ref, 'agent', String(savedAgent.id));
          if (!membership.ok) {
            setAgentDetail(savedAgent);
            setAgentSaveError('Agent 已保存，但加入目标失败：' + (membership.error || '请重试保存'));
            return;
          }
          setTeamFocus(agentAttachment);
          setAgentAttachment(null);
        }
        setAgentDetail(null);
      };
      var handleDeleteAgent = async function() {
        if (!agentDetail.id) throw new Error('Agent 编号无效');
        const response = await fetch('/api/agents/' + agentDetail.id, { method: 'DELETE' });
        const result = await response.json().catch(function() { return {}; });
        if (!response.ok) throw new Error(result.detail || '删除 Agent 失败 (' + response.status + ')');
        useAgents.setState((state) => ({ agents: state.agents.filter((agent) => agent.id !== agentDetail.id) }));
        setAgentDetail(null);
      };
      return <AgentDetail key={agentDetail?.id || 'new-agent'} agent={agentDetail} onBack={() => { setAgentDetail(null); setAgentSaveError(null); setAgentAttachment(null); }} onSave={handleSaveAgent} onDelete={agentDetail.id ? handleDeleteAgent : undefined} saveError={agentSaveError} onOpenBoard={() => { setAgentDetail(null); setAgentAttachment(null); navigate('tasks'); }} />;
    }
    if (toolDetail) {
      var handleSaveTool = async function(data: any) {
        const response = await fetch(data.id ? '/api/tools/' + data.id : '/api/tools', {
          method: data.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
        });
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(body.detail || `保存工具失败 (${response.status})`);
        }
        setToolDetail(null);
      };
      var handleDeleteTool = async function() {
        if (!toolDetail.id) throw new Error('工具编号无效');
        const response = await fetch('/api/tools/' + toolDetail.id, { method: 'DELETE' });
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(body.detail || `删除工具失败 (${response.status})`);
        }
        setToolDetail(null);
      };
      return <ToolDetail tool={toolDetail} onBack={() => setToolDetail(null)} onSave={handleSaveTool} onDelete={toolDetail.id ? handleDeleteTool : undefined} />;
    }
    if (projectDetailId) return <ProjectDetail projectId={projectDetailId} onBack={() => setProjectDetailId(null)} onSelectTask={(id) => setTaskDetailId(id)} onNavigateAgent={(agent) => {
      setProjectDetailId(null); setNav('agents'); setAgentDetail(agent);
    }} />;
    switch (nav) {
      case 'users': return perm('user:manage') ? <UserManagement /> : <EmptyPerm />;
      case 'audit': return perm('audit:view') ? <AuditLog /> : <EmptyPerm />;
      case 'security': return isAdmin ? <SecurityPage /> : <EmptyPerm />;
      case 'tools': return perm('project:read') ? <ToolMarket onSelect={(t) => setToolDetail(t)} /> : <EmptyPerm />;
      case 'agents': return perm('project:read') ? <AgentBuilder onSelect={(a) => setAgentDetail(a)} /> : <EmptyPerm />;
      case 'chat': return <ConversationCenter initialConversationId={onboardingConversationId}
        onInitialConversationSelected={() => setOnboardingConversationId(null)} />;
      case 'control-plane': return <AgentControlPlane />;
      case 'orchestration': {
        if (!perm('project:write')) return <EmptyPerm />;
        const path = window.location.pathname;
        if (path === '/orchestration/new' || path.match(/\/orchestration\/\d+\/edit/)) {
          return <OrchestrationPage />;
        }
        if (path.match(/\/orchestration\/\d+\/(md|yaml)/)) {
          return <OrchDocPage />;
        }
        return <OrchestrationListPage />;
      }
      case 'monitor': return isAdmin ? <MonitoringDashboard onOpenTask={id => setTaskDetailId(id)} onOpenConversation={id => { setOnboardingConversationId(id); setNav('chat'); }} /> : <EmptyPerm />;
      case 'home': return <Workbench onOpenProject={setProjectDetailId} canMonitor={isAdmin} onNavigate={navigate} onOpenTask={(id) => setTaskDetailId(id)} />;
      case 'projects': return perm('project:read') ? <ProjectManager onSelect={(id) => setProjectDetailId(id)} /> : <EmptyPerm />;
      case 'profile': return <UserCenter onBack={() => navigate('projects')} />;
      case 'alerts': return <AlertsPage />;
      case 'knowledge': return perm('project:read') ? <KnowledgeBase onOpenProject={(id) => { setProjectDetailId(id); setNav('projects'); }} /> : <EmptyPerm />;
      case 'approvals': return perm('project:read') ? <ApprovalPage /> : <EmptyPerm />;
      case 'tasks': return perm('project:read') ? <Tasks workspaceId={activeWorkspaceId} onOpenTask={(id) => setTaskDetailId(id)} /> : <EmptyPerm />;
      case 'task-statuses': return perm('project:read') ? <TaskStatuses canManage={['owner', 'admin'].includes(workspaces.find((workspace) => workspace.id === activeWorkspaceId)?.role || '')} /> : <EmptyPerm />;
      case 'inbox': return <Inbox
        onOpenTask={(id) => setTaskDetailId(id)}
        onNavigate={navigate}
        onOpenAutomation={(id) => { setAutomationFocusId(id); navigate('automations'); }}
      />;
      case 'automations': return perm('project:read') ? <Automations focusId={automationFocusId} onFocusHandled={() => setAutomationFocusId(null)} onOpenTask={(id) => setTaskDetailId(id)} /> : <EmptyPerm />;
      case 'runtimes': return perm('project:read') ? <Runtimes runtimeId={Number(window.location.pathname.match(/^\/runtimes\/(\d+)\/?$/)?.[1]) || undefined} /> : <EmptyPerm />;
      case 'teams': return perm('project:read') ? <Teams
        initialFocus={teamFocus}
        onOpenTask={(id) => setTaskDetailId(id)}
        onCreateAgent={(target) => {
          setAgentAttachment(target);
          if (target) setTeamFocus(target);
          setAgentSaveError(null);
          setAgentDetail({ name: '', description: '' });
        }}
      /> : <EmptyPerm />;
      case 'memory': return perm('project:read') ? <Memory /> : <EmptyPerm />;
      case 'decision-models': return perm('project:read') ? <DecisionModels /> : <EmptyPerm />;
      case 'finetune': return perm('project:read') ? <Finetune /> : <EmptyPerm />;
      case 'integration': return perm('project:read') ? <Integration /> : <EmptyPerm />;
      default: return <ProjectManager onSelect={(id) => setProjectDetailId(id)} />;
    }
  };

  const workspaceSwitcher = (
    <select
      id="workspace-switcher"
      value={activeWorkspaceId ?? ''}
      onChange={(event) => switchWorkspace(event.target.value)}
      aria-label={t('当前工作区', 'Current workspace')}
      style={{ width: '100%', height: 31, fontSize: 12.5, fontWeight: 600 }}
    >
      {workspaces.map((workspace) => (
        <option key={workspace.id} value={workspace.id}>
          {workspace.name}
        </option>
      ))}
    </select>
  );
  const currentItem = NAV_GROUPS.flatMap(group => group.items).find(item => item.id === nav);
  const detailLabel = taskDetailId ? t('任务详情', 'Task details') : projectDetailId ? t('项目详情', 'Project details')
    : agentDetail ? t('Agent 详情', 'Agent details') : toolDetail ? t('工具详情', 'Tool details') : undefined;
  const approvedDesign = ['monitor', 'memory', 'knowledge', 'inbox', 'runtimes'].includes(nav) && !projectDetailId && !taskDetailId;
  return (
    <div className="app-shell" style={{ display: 'flex', height: '100vh', width: '100vw' }}>
      <ClientUsageReporter userId={currentUser.id} />
      {/* ── 左侧边栏（桌面/Web 端显示；手机端 <=768px 切换为底部 5 Tab + 全部抽屉） ── */}
      {!isMobileViewport && <aside className="app-sidebar" aria-label={t('主导航侧栏', 'Main navigation')} style={{
        width: collapsed ? 58 : 238,
        background: 'var(--bg-sidebar)',
        borderRight: '1px solid var(--border-default)',
        display: 'flex', flexDirection: 'column',
        transition: 'width var(--normal) var(--ease)',
        flexShrink: 0, overflow: 'hidden' }}>
        {/* 顶部工作区卡片（严格对齐冻结原型 renderWorkspaceCard：标题+折叠 / 工作区下拉框 / 4 列动作按钮） */}
        {collapsed ? (
          <div style={{ padding: '8px 6px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'center' }}>
            <button type="button" className="btn btn-ghost btn-icon"
              title={`${workspaces.find((row) => row.id === activeWorkspaceId)?.name || t('工作区', 'Workspace')}${[...unreadWorkspaceIds].some((id) => id !== activeWorkspaceId) ? ' · 其他工作区有未读通知' : ''}`}
              aria-label={t('展开侧边栏', 'Expand sidebar')}
              onClick={() => setCollapsed(false)}>
              <Layers size={21} />
            </button>
            <button type="button" className="btn btn-ghost btn-icon" title={t('搜索页面/任务 (⌘K)', 'Search pages/tasks (⌘K)')} aria-label={t('打开全局命令面板', 'Open command palette')}
              onClick={() => setCommandOpen(true)}><Search size={14} /></button>
            <button type="button" className="btn btn-ghost btn-icon" title={t('查看和管理工作区成员', 'Manage workspace members')} aria-label={t('管理工作区成员', 'Manage members')}
              onClick={() => setWorkspaceManagerOpen(true)}><Users size={14} /></button>
          </div>
        ) : (
          <>
            <div className="ws-card-proto">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 2px' }}>
                <span style={{ fontSize: 10.5, fontWeight: 700, color: 'var(--text-muted)', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  <span className="flow-brand"><Layers size={21} />AgentFlow</span>
                  {[...unreadWorkspaceIds].some((id) => id !== activeWorkspaceId) && (
                    <span role="img" aria-label={t('其他工作区有未读通知', 'Unread notifications in other workspaces')} title={t('其他工作区有未读通知', 'Unread notifications in other workspaces')} className="status-dot dot-danger" />
                  )}
                </span>
                <button
                  type="button"
                  onClick={() => setCollapsed(true)}
                  className="btn btn-ghost btn-icon"
                  title={t('收起侧边栏', 'Collapse sidebar')}
                  aria-label={t('收起侧边栏', 'Collapse sidebar')}
                  style={{ width: 24, height: 24, minHeight: 24, color: 'var(--text-muted)' }}
                >
                  <ChevronLeft size={14} />
                </button>
              </div>
              <label htmlFor="workspace-switcher" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0,0,0,0)' }}>{t('当前工作区', 'Current workspace')}</label>
              {workspaceSwitcher}
              <div className="ws-card-actions">
                {!workspaceCreationDisabled ? (
                  <button type="button" className="btn btn-sm" onClick={() => void createWorkspace()}
                    style={{ height: 26, minHeight: 26, fontSize: 11.5, padding: '0 6px' }}>
                    <Plus size={13} /> {t('新建', 'New')}
                  </button>
                ) : <span />}
                <button type="button" className="btn btn-sm btn-icon" title={t('查看工作区邀请', 'View invitations')} aria-label={t('查看工作区邀请', 'View invitations')}
                  onClick={() => setWorkspaceInvitationsOpen(true)} style={{ width: 26, height: 26, minHeight: 26 }}><Mail size={13} /></button>
                <button type="button" className="btn btn-sm btn-icon"
                  onClick={() => setWorkspaceManagerOpen(true)}
                  title={t('查看和管理工作区成员', 'Manage workspace members')} aria-label={t('管理工作区成员', 'Manage members')}
                  style={{ width: 26, height: 26, minHeight: 26, color: 'var(--accent)', background: 'var(--accent-soft)', borderColor: 'var(--accent-border)' }}>
                  <Users size={13} />
                </button>
                {(workspaces.find((row) => row.id === activeWorkspaceId)?.role === 'owner'
                  || workspaces.find((row) => row.id === activeWorkspaceId)?.role === 'admin') && (
                  <button type="button" className="btn btn-sm btn-icon"
                    onClick={() => setWorkspaceSettingsOpen(true)}
                    title={t('编辑工作区资料和行为设置', 'Edit workspace settings')} aria-label={t('工作区设置', 'Workspace settings')}
                    style={{ width: 26, height: 26, minHeight: 26 }}><Settings2 size={13} /></button>
                )}
              </div>
            </div>

            <div className="flow-search">
              <button type="button" className="sidebar-search" onClick={() => setCommandOpen(true)} aria-label={t('打开全局命令面板', 'Open command palette')}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <Search size={13} /> {t('搜索页面/任务…', 'Search pages/tasks…')}
                </span>
                <span className="cmdk-kbd">⌘K</span>
              </button>
              <button type="button" className="btn btn-icon"
                title={folded.length ? t('展开全部分组', 'Expand all groups') : '折叠全部分组'}
                onClick={() => setFolded(folded.length ? [] : NAV_GROUPS.map(group => group.key))}>
                {folded.length ? <ChevronsUpDown size={16} /> : <ChevronsDownUp size={16} />}
              </button>
            </div>
          </>
        )}

        {/* 导航：条目多于视口高度时必须可滚动——aside 是 overflow:hidden，
            不在这里给滚动容器，底部分组会被裁掉看不见。 */}
        <nav style={{ flex: 1, minHeight: 0, overflowY: 'auto', padding: '6px 10px 14px' }}>
          {NAV_GROUPS.map(group => {
            // 先按权限过滤，组空则整组不渲染（普通成员不会看到空的「治理」之外的空壳）
            const items = group.items.filter(item => item.adminOnly ? isAdmin : (!item.perm || perm(item.perm)));
            if (items.length === 0) return null;
            const open = collapsed || !folded.includes(group.key);
            const active = items.some(item => item.id === nav);
            return (
              <div key={group.key} className="app-nav-group">
                {!collapsed && (
                  <button type="button" className="app-nav-heading" aria-expanded={open} data-active={active || undefined}
                    onClick={() => setFolded(prev => open ? [...prev, group.key] : prev.filter(key => key !== group.key))}>
                    {group.title}
                    {!open && active && <span className="flow-current" aria-label={t('当前分组', 'Current group')} />}
                    {!open && alertCount > 0 && items.some(item => item.badge) && <span>{t('告警', 'Alerts')} {alertCount}</span>}
                    <span className="flow-count">{items.length}</span>
                    <ChevronLeft size={13} />
                  </button>
                )}
                {open && <div role="group" aria-label={group.title} className={collapsed ? '' : 'flow-links'}>
                  {items.map(item => (
                    <button
                      key={item.id}
                      data-alert={item.badge && alertCount > 0 ? true : undefined}
                      className="app-nav-link" title={collapsed ? item.label : undefined}
                      onClick={() => navigate(item.id)}
                      aria-label={item.label}
                      aria-current={nav === item.id ? 'page' : undefined}
                      style={{
                        display: 'flex', alignItems: 'center', gap: 9,
                        width: '100%', padding: collapsed ? '8px 0' : '7px 10px',
                        marginBottom: 1, borderRadius: 8,
                        background: nav === item.id ? 'var(--bg-selected)' : 'transparent',
                        border: 'none',
                        color: nav === item.id ? 'var(--accent)'
                          : item.badge === 'alerts' && alertCount > 0 ? 'var(--danger)' : 'var(--text-secondary)',
                        cursor: 'pointer', fontSize: 13, fontWeight: nav === item.id ? 600 : 500,
                        justifyContent: collapsed ? 'center' : 'flex-start',
                        position: 'relative' as const }}
                    >
                      {item.icon}
                      {!collapsed && <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.label}</span>}
                      {item.badge === 'alerts' && alertCount > 0 && (
                        <span style={{
                          marginLeft: collapsed ? 0 : 'auto',
                          position: collapsed ? 'absolute' : 'static',
                          top: collapsed ? 2 : undefined,
                          right: collapsed ? 4 : undefined,
                          background: 'var(--danger)', color: '#fff', borderRadius: 999,
                          padding: '0 5px', fontSize: 11, fontWeight: 600,
                          minWidth: 18, height: 18, display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}>
                          {alertCount > 99 ? '99+' : alertCount}
                        </span>
                      )}
                    </button>
                  ))}
                </div>}
              </div>
            );
          })}
        </nav>

        {/* 底部：单行紧凑用户信息栏（对齐冻结原型 .sidebar-footer） */}
        <div className="sidebar-footer">
          <UserArea collapsed={collapsed} onNavigateProfile={() => navigate('profile')} />
          {collapsed && (
            <button
              type="button"
              onClick={() => setCollapsed(false)}
              className="btn btn-ghost btn-icon"
              title={t('展开侧边栏', 'Expand sidebar')}
              aria-label={t('展开侧边栏', 'Expand sidebar')}
              style={{ display: 'none' }}
            >
              <PanelLeft size={14} />
            </button>
          )}
        </div>
      </aside>}

      {/* ── 右侧内容区 ── */}
      <main data-page={nav} data-detail={detailLabel} className={`app-workspace ${approvedDesign ? 'approved-design-shell' : ''}`} style={{ flex: 1, minWidth: 0, minHeight: 0, height: '100vh', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* 壳层顶栏（对齐冻结原型 .topbar：左侧面包屑 + 右侧同步状态胶囊 / 工作区成员 / 反馈 / 新建） */}
        <AppTopBar
          icon={currentItem?.icon}
          crumb={nav === 'profile' ? t('用户中心', 'Profile') : currentItem?.label || nav}
          context={detailLabel}
          chips={isMobileViewport && nav === 'home' && !mobileMoreOpen ? workspaceSwitcher : null}
          actions={<>
            <LanguageSelect />
            <button
              type="button"
              className={`pill ${syncConnection === 'online' ? 'pill-success' : syncConnection === 'connecting' ? 'pill-warning' : 'pill-neutral'}`}
              onClick={() => setSyncOpen(true)}
              aria-label={t('同步服务端连接配置', 'Sync settings')}
              style={{ height: 27, padding: '0 10px', fontSize: 12 }}
            >
              <Cloud size={13} />
              <span>{syncServerUrl ? syncServerUrl.replace(/^https?:\/\//, '') : t('本地同源', 'Local')} · {syncConnection === 'online' ? t('已同步', 'Synced') : syncConnection === 'connecting' ? t('连接中', 'Connecting') : t('未连接', 'Offline')}</span>
            </button>
            <button type="button" className="btn btn-sm"
              onClick={() => setWorkspaceManagerOpen(true)} aria-label={t('顶栏工作区成员', 'Workspace members')}>
              <Users size={13} /> {t('工作区成员', 'Members')}
            </button>
            <button type="button" className="btn btn-ghost btn-sm"
              onClick={() => setFeedbackOpen(true)} aria-label={t('提交产品反馈', 'Send feedback')}>
              <MessageSquareText size={14} /> {t('反馈', 'Feedback')}
            </button>
            <button type="button" className="btn btn-primary btn-sm"
              onClick={() => navigate('tasks')} aria-label={t('快速新建任务', 'Create task')}>
              <Plus size={13} /> {t('新建', 'New')}
            </button>
          </>}
        />
        <div className="approved-page-content" style={{ flex: 1, minHeight: 0, overflow: nav === 'chat' ? 'hidden' : 'auto', display: 'flex', flexDirection: 'column' }}>
          <ErrorBoundary key={`${nav}:${projectDetailId ?? ''}:${taskDetailId ?? ''}`}><Suspense fallback={<div role="status" style={{ margin: 24, color: 'var(--text-muted)' }}><span className="af-busy-label">{t('加载中…', 'Loading…')}</span></div>}>{renderContent()}</Suspense></ErrorBoundary>
        </div>
      </main>
      {workspaceManagerOpen && workspaces.find((workspace) => workspace.id === activeWorkspaceId) &&
        <WorkspaceMemberDialog
          workspace={workspaces.find((workspace) => workspace.id === activeWorkspaceId)!}
          currentUserId={currentUser.id}
          onClose={() => setWorkspaceManagerOpen(false)}
          onLeave={finishWorkspaceLeave}
          onWorkspaceChanged={() => window.location.reload()}
        />}
      {workspaceSettingsOpen && workspaces.find((workspace) => workspace.id === activeWorkspaceId) &&
        <WorkspaceSettingsDialog
          workspaceId={activeWorkspaceId!}
          onClose={() => setWorkspaceSettingsOpen(false)}
          onSaved={() => window.location.reload()}
        />}
      {workspaceInvitationsOpen && <WorkspaceInvitationsDialog
        onClose={() => setWorkspaceInvitationsOpen(false)} onAccepted={acceptWorkspaceInvitation} />}
      {feedbackOpen && <FeedbackDialog workspaceId={activeWorkspaceId} onClose={() => setFeedbackOpen(false)} />}
      <CommandPalette open={commandOpen}
        items={NAV_GROUPS.flatMap((group) => group.items
          .filter((item) => item.adminOnly ? isAdmin : (!item.perm || perm(item.perm)))
          .map((item) => ({ id: item.id, label: item.label, group: group.title })))}
        onClose={() => setCommandOpen(false)} onSelect={navigate} />
      <SyncServerModal open={syncOpen} onClose={() => setSyncOpen(false)} />
      {!isMobileViewport && taskDetailId === null && (
        <GlobalAiAssistantFab
          pageLabel={NAV_GROUPS.flatMap((g) => g.items).find((i) => i.id === nav)?.label || nav}
        />
      )}
      {isMobileViewport && (
        <>
          <MobileBottomTabs
            activeNav={nav}
            moreOpen={mobileMoreOpen}
            alertCount={alertCount}
            onNavigate={(id) => { setMobileMoreOpen(false); navigate(id); }}
            onOpenMore={() => setMobileMoreOpen((prev) => !prev)}
          />
          <MobileMoreSheet
            open={mobileMoreOpen}
            activeNav={nav}
            groups={NAV_GROUPS.map((group) => ({
              key: group.key,
              title: group.title,
              items: group.items.filter((item) => item.adminOnly ? isAdmin : (!item.perm || perm(item.perm))),
            })).filter((group) => group.items.length > 0)}
            workspaceSwitcher={workspaceSwitcher}
            onClose={() => setMobileMoreOpen(false)}
            onSelect={navigate}
            onOpenSync={() => setSyncOpen(true)}
            onOpenInvitations={() => setWorkspaceInvitationsOpen(true)}
            onOpenMembers={() => setWorkspaceManagerOpen(true)}
            onOpenSettings={['owner', 'admin'].includes(workspaces.find((w) => w.id === activeWorkspaceId)?.role || '')
              ? () => setWorkspaceSettingsOpen(true)
              : undefined}
            onCreateWorkspace={!workspaceCreationDisabled ? () => void createWorkspace() : undefined}
          />
        </>
      )}
    </div>
  );
}
