import { lazy, Suspense, useState, useEffect } from 'react';
import LoginPage from './pages/LoginPage';
import CliAuthorization from './components/CliAuthorization';
import { Users, Settings2, ChevronLeft, PanelLeft, Shield, FileSearch, AlertCircle, Wrench, Bot, Network, FolderKanban, BarChart3, MessageSquare, Radio, Bell, BookOpen, ListTodo, Inbox as InboxIcon, Brain, Timer, Boxes, LayoutDashboard, Plus, Tags, Mail, MessageSquareText, Search, Cloud } from 'lucide-react';
import CommandPalette from './components/shell/CommandPalette';
import SyncServerModal from './components/shell/SyncServerModal';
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
const NAV_GROUPS: NavGroup[] = [
  {
    key: 'collaboration', title: '协同交付', items: [
      { id: 'home', label: '工作台', icon: <LayoutDashboard size={16} /> },
      { id: 'chat', label: '对话中心', icon: <MessageSquare size={16} /> },
      { id: 'inbox', label: '收件箱', icon: <InboxIcon size={16} /> },
      { id: 'approvals', label: '审批', icon: <Shield size={16} /> },
      { id: 'teams', label: '团队', icon: <Users size={16} /> },
    ],
  },
  {
    key: 'projects', title: '项目与任务', items: [
      { id: 'projects', label: '项目', icon: <FolderKanban size={16} /> },
      { id: 'tasks', label: '任务', icon: <ListTodo size={16} /> },
      { id: 'task-statuses', label: '任务状态', icon: <Tags size={16} /> },
    ],
  },
  {
    key: 'capabilities', title: '智能体与能力', items: [
      { id: 'agents', label: 'Agent', icon: <Bot size={16} /> },
      { id: 'tools', label: '工具库', icon: <Wrench size={16} /> },
      { id: 'knowledge', label: '知识库', icon: <BookOpen size={16} /> },
      { id: 'memory', label: '记忆中心', icon: <Brain size={16} /> },
    ],
  },
  {
    key: 'execution', title: '编排与执行', items: [
      { id: 'orchestration', label: '场景', icon: <Network size={16} /> },
      { id: 'automations', label: '自动化', icon: <Timer size={16} /> },
      { id: 'control-plane', label: 'Agent 管控', icon: <Radio size={16} /> },
      { id: 'runtimes', label: '运行时', icon: <Boxes size={16} /> },
    ],
  },
  {
    key: 'models', title: '模型与微调', items: [
      { id: 'decision-models', label: '决策模型目录', icon: <Brain size={16} /> },
      { id: 'finetune', label: '微调工厂', icon: <Wrench size={16} /> },
    ],
  },
  {
    key: 'governance', title: '观测与系统治理', items: [
      { id: 'monitor', label: '监控', icon: <BarChart3 size={16} />, adminOnly: true },
      { id: 'alerts', label: '告警中心', icon: <Bell size={16} />, badge: 'alerts' },
      { id: 'users', label: '用户管理', icon: <Shield size={16} />, perm: 'user:manage' },
      { id: 'audit', label: '审计日志', icon: <FileSearch size={16} />, perm: 'audit:view' },
      { id: 'security', label: '安全策略', icon: <Shield size={16} />, adminOnly: true },
    ],
  },
];

/** 壳层面包屑文案（v22-ui-align W1）：页面名只在这里出现一次，页面内不再写大字标题。 */
const PAGE_LABELS: Record<string, string> = {
  profile: '用户中心',
};

export default function App() {
  const getInitialNav = () => {
    const path = window.location.pathname;
    if (path.startsWith('/orchestration')) return 'orchestration';
    if (path.startsWith('/agents')) return 'agents';
    if (path.startsWith('/tasks')) return 'tasks';
    if (path.startsWith('/inbox')) return 'inbox';
    if (path.startsWith('/teams')) return 'teams';
    if (path.startsWith('/memory')) return 'memory';
    if (path.startsWith('/projects')) return 'projects';
    // 原型口径：登录后默认首页 = 工作台；已知旧路径仍回落到项目页
    if (path === '/' || path === '') return 'home';
    return 'projects';
  };
  const [nav, setNav] = useState(getInitialNav);
  const [commandOpen, setCommandOpen] = useState(false);
  const [syncOpen, setSyncOpen] = useState(false);
  const syncConnection = useSyncStore((state) => state.connection);
  const syncServerUrl = useSyncStore((state) => state.serverUrl);
  const refreshSyncStatus = useSyncStore((state) => state.refreshStatus);
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommandOpen(true);
      } else if (event.key === 'Escape') {
        setCommandOpen(false);
        setSyncOpen(false);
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
    const compactNavigation = () => { if (window.innerWidth <= 720) setCollapsed(true); };
    window.addEventListener('resize', compactNavigation);
    return () => window.removeEventListener('resize', compactNavigation);
  }, []);
  const { isAdmin, rolePermissions, fetchMe, fetchUsers, loaded, currentUser, mustChangePassword } = useAuth();
  const [alertCount, setAlertCount] = useState(0);
  const [workspaces, setWorkspaces] = useState<WorkspaceOption[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceIdState] = useState<number | null>(null);
  const [unreadWorkspaceIds, setUnreadWorkspaceIds] = useState<Set<number>>(() => new Set());
  const [workspaceManagerOpen, setWorkspaceManagerOpen] = useState(false);
  const [workspaceSettingsOpen, setWorkspaceSettingsOpen] = useState(false);
  const [workspaceInvitationsOpen, setWorkspaceInvitationsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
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
    return subscribeToWebSync((type) => {
      if (type === 'task:updated' || type === 'run:updated' || type === 'resync') {
        void useCollab.getState().fetchTasks();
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
    });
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

  // 所有 hook 之后再决定渲染哪个壳（不能像旧代码那样在 hook 之间 return）
  if (loaded && window.location.pathname === '/join' && !mustChangePassword) {
    return <Suspense fallback={<div>正在读取邀请…</div>}>
      <WorkspaceShareJoinPage currentUser={currentUser ? { id: currentUser.id, name: currentUser.name } : null} />
    </Suspense>;
  }
  if (!loaded) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', width: '100vw', background: 'var(--bg-app)' }}>
        <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>正在确认登录状态...</p>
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
      正在加载工作区…
    </div>;
  }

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
  };

  const renderContent = () => {
    if (taskDetailId !== null) return <TaskDetail taskId={taskDetailId} onBack={() => setTaskDetailId(null)} onOpenTask={(id) => setTaskDetailId(id)} onOpenProject={(id) => { setTaskDetailId(null); setProjectDetailId(id); setNav('projects'); }} onContinueChat={async (agentId) => {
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
        var url = data.id ? '/api/agents/' + data.id : '/api/agents';
        var method = data.id ? 'PUT' : 'POST';
        var res = await fetch(url, { method: method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
        if (!res.ok) {
          var err = await res.json().catch(function() { return { detail: '保存失败 (' + res.status + ')' }; });
          setAgentSaveError(err.detail || '保存失败');
          return;
        }
        var savedAgent = await res.json().catch(function() { return data; });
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
      case 'monitor': return isAdmin ? <MonitoringDashboard /> : <EmptyPerm />;
      case 'home': return <Workbench onNavigate={navigate} />;
      case 'projects': return perm('project:read') ? <ProjectManager onSelect={(id) => setProjectDetailId(id)} /> : <EmptyPerm />;
      case 'profile': return <UserCenter onBack={() => navigate('projects')} />;
      case 'alerts': return <AlertsPage />;
      case 'knowledge': return perm('project:read') ? <KnowledgeBase /> : <EmptyPerm />;
      case 'approvals': return perm('project:read') ? <ApprovalPage /> : <EmptyPerm />;
      case 'tasks': return perm('project:read') ? <Tasks workspaceId={activeWorkspaceId} onOpenTask={(id) => setTaskDetailId(id)} /> : <EmptyPerm />;
      case 'task-statuses': return perm('project:read') ? <TaskStatuses canManage={['owner', 'admin'].includes(workspaces.find((workspace) => workspace.id === activeWorkspaceId)?.role || '')} /> : <EmptyPerm />;
      case 'inbox': return <Inbox onOpenAutomation={(id) => { setAutomationFocusId(id); navigate('automations'); }} />;
      case 'automations': return perm('project:read') ? <Automations focusId={automationFocusId} onFocusHandled={() => setAutomationFocusId(null)} onOpenTask={(id) => setTaskDetailId(id)} /> : <EmptyPerm />;
      case 'runtimes': return perm('project:read') ? <Runtimes /> : <EmptyPerm />;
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

  return (
    <div className="app-shell" style={{ display: 'flex', height: '100vh', width: '100vw' }}>
      <ClientUsageReporter userId={currentUser.id} />
      {/* ── 左侧边栏 ── */}
      <aside className="app-sidebar" style={{
        width: collapsed ? 48 : 236,
        background: 'var(--bg-sidebar)',
        borderRight: '1px solid var(--border)',
        display: 'flex', flexDirection: 'column',
        transition: 'width var(--normal) var(--ease)',
        flexShrink: 0, overflow: 'hidden' }}>
        {/* Logo */}
        <div style={{ padding: collapsed ? '12px 10px' : '12px 16px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="brand-mark" style={{ fontWeight: 800, fontSize: 16, flexShrink: 0 }}>◈</span>
          {!collapsed && <span style={{ fontWeight: 600, fontSize: 14, whiteSpace: 'nowrap' }}>AI 开发平台</span>}
        </div>

        <div style={{ padding: collapsed ? '8px 6px' : '10px 10px', borderBottom: '1px solid var(--border)' }}>
          {collapsed ? (
            <>
              <button type="button" className="btn btn-ghost btn-sm" title={`${workspaces.find((row) => row.id === activeWorkspaceId)?.name || '工作区'}${[...unreadWorkspaceIds].some((id) => id !== activeWorkspaceId) ? ' · 其他工作区有未读通知' : ''}`}
                onClick={() => setCollapsed(false)} style={{ width: '100%', justifyContent: 'center' }}>
                <Boxes size={16} />
              </button>
              <button type="button" className="btn btn-ghost btn-sm" title="工作区邀请" aria-label="工作区邀请"
                onClick={() => setWorkspaceInvitationsOpen(true)} style={{ width: '100%', justifyContent: 'center', marginTop: 4 }}>
                <Mail size={15} />
              </button>
            </>
          ) : <>
            <label htmlFor="workspace-switcher" style={{ display: 'flex', alignItems: 'center', gap: 5, padding: '0 4px 5px', fontSize: 10, color: 'var(--text-muted)', fontWeight: 700 }}>
              <span>当前工作区</span>
              {[...unreadWorkspaceIds].some((id) => id !== activeWorkspaceId) &&
                <span role="img" aria-label="其他工作区有未读通知" title="其他工作区有未读通知"
                  style={{ color: 'var(--danger, #ef4444)', fontSize: 12, lineHeight: 1 }}>●</span>}
            </label>
            <select id="workspace-switcher" value={activeWorkspaceId ?? ''}
              onChange={(event) => switchWorkspace(event.target.value)}
              style={{ width: '100%', minWidth: 0, height: 34, padding: '0 8px', border: '1px solid var(--border)', borderRadius: 8, background: 'var(--bg-panel)', color: 'var(--text-primary)', fontSize: 12 }}>
              {workspaces.map((workspace) => <option key={workspace.id} value={workspace.id}>{workspace.name}</option>)}
            </select>
            <div style={{ display: 'flex', gap: 4, marginTop: 6 }}>
              {!workspaceCreationDisabled && <button type="button" className="btn btn-ghost btn-sm" onClick={() => void createWorkspace()}
                style={{ flex: 1, justifyContent: 'center', fontSize: 11 }}><Plus size={13} /> 新建</button>
              }
              <button type="button" className="btn btn-ghost btn-sm" title="查看工作区邀请" aria-label="查看工作区邀请"
                onClick={() => setWorkspaceInvitationsOpen(true)} style={{ padding: '0 8px' }}><Mail size={14} /></button>
              <button type="button" className="btn btn-ghost btn-sm"
                onClick={() => setWorkspaceManagerOpen(true)}
                title="查看和管理工作区成员" aria-label="管理工作区成员"
                style={{ padding: '0 8px' }}><Users size={14} /></button>
              {(workspaces.find((row) => row.id === activeWorkspaceId)?.role === 'owner'
                || workspaces.find((row) => row.id === activeWorkspaceId)?.role === 'admin') &&
                <button type="button" className="btn btn-ghost btn-sm"
                  onClick={() => setWorkspaceSettingsOpen(true)}
                  title="编辑工作区资料和行为设置" aria-label="工作区设置"
                  style={{ padding: '0 8px' }}><Settings2 size={14} /></button>}
            </div>
          </>}
        </div>

        {/* 导航：条目多于视口高度时必须可滚动——aside 是 overflow:hidden，
            不在这里给滚动容器，底部分组会被裁掉看不见。 */}
        <nav style={{ flex: 1, minHeight: 0, overflowY: 'auto', padding: '8px' }}>
          {NAV_GROUPS.map(group => {
            // 先按权限过滤，组空则整组不渲染（普通成员不会看到空的「治理」之外的空壳）
            const items = group.items.filter(item => item.adminOnly ? isAdmin : (!item.perm || perm(item.perm)));
            if (items.length === 0) return null;
            return (
                  <div key={group.key} role="group" aria-label={group.title} className="app-nav-group" style={{ marginBottom: 8 }}>
                {!collapsed && (
                  <div className="app-nav-heading" style={{
                    padding: '4px 10px', marginBottom: 2, fontSize: 9.5, color: 'var(--text-muted)',
                    fontWeight: 700, letterSpacing: 0.06 }}>
                    {group.title}
                  </div>
                )}
                {items.map(item => (
                  <button
                    key={item.id}
                    className="app-nav-link"
                    onClick={() => navigate(item.id)}
                    aria-label={item.label}
                    aria-current={nav === item.id ? 'page' : undefined}
                    style={{
                      display: 'flex', alignItems: 'center', gap: 8,
                      width: '100%', padding: collapsed ? '8px 0' : '7px 10px',
                      marginBottom: 2, borderRadius: 'var(--r-sm)',
                      background: nav === item.id ? 'var(--bg-selected)' : 'transparent',
                      border: 'none',
                      color: nav === item.id ? 'var(--blue)'
                        : item.badge === 'alerts' && alertCount > 0 ? 'var(--red)' : 'var(--text-secondary)',
                      cursor: 'pointer', fontSize: 13, fontWeight: nav === item.id ? 600 : 400,
                      transition: 'all var(--fast)',
                      justifyContent: collapsed ? 'center' : 'flex-start',
                      position: 'relative' as const }}
                  >
                    {item.icon}
                    {!collapsed && <span>{item.label}</span>}
                    {item.badge === 'alerts' && alertCount > 0 && (
                      <span style={{
                        position: 'absolute', top: 2, right: collapsed ? -2 : 8,
                        background: 'var(--red)', color: '#fff', borderRadius: 10,
                        padding: '0px 5px', fontSize: 10, fontWeight: 700,
                        minWidth: 16, textAlign: 'center', lineHeight: '16px' }}>
                        {alertCount > 99 ? '99+' : alertCount}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            );
          })}
        </nav>

        {/* 底部：用户信息 + 登出 + 折叠（告警已移入「观测」组，角标随之） */}
        <div style={{ padding: '8px', borderTop: '1px solid var(--border)' }}>
          <UserArea collapsed={collapsed} onNavigateProfile={() => navigate('profile')} />
          <button
            onClick={() => setCollapsed(!collapsed)}
            className="btn btn-ghost btn-sm"
            style={{ width: '100%', marginTop: 6, justifyContent: collapsed ? 'center' : 'flex-start' }}
          >
            {collapsed ? <PanelLeft size={14} /> : <><ChevronLeft size={14} />{!collapsed && ' 收起'}</>}
          </button>
        </div>
      </aside>

      {/* ── 右侧内容区 ── */}
      <main className="app-workspace" style={{ flex: 1, minWidth: 0, minHeight: 0, height: '100vh', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* 壳层顶栏（原型 .app-top）：页面名 + 上下文 + 右侧 chip/动作。页面自己的动作留在页面工具栏。 */}
        <AppTopBar
          crumb={PAGE_LABELS[nav] || (NAV_GROUPS.flatMap(g => g.items).find(i => i.id === nav)?.label ?? nav)}
          context={projectDetailId || agentDetail || toolDetail
            ? '详情' : undefined}
          actions={<>
            <button type="button" className="cmdk-trigger" onClick={() => setCommandOpen(true)} aria-label="打开全局命令面板">
              <Search size={14} /><span className="cmdk-label">搜索页面</span><span className="cmdk-kbd">⌘ K</span>
            </button>
            <button type="button" className="sync-status-pill" onClick={() => setSyncOpen(true)} aria-label="同步服务端连接配置">
              <span className={`sync-dot ${syncConnection}`} /><Cloud size={14} />
              <span>{syncConnection === 'online' ? '已同步' : syncConnection === 'connecting' ? '连接中' : '未连接'}</span>
            </button>
            <button type="button" className="btn btn-ghost btn-sm"
              onClick={() => setFeedbackOpen(true)} aria-label="提交产品反馈">
              <MessageSquareText size={15} /> 反馈
            </button>
          </>}
        />
        <div style={{ flex: 1, minHeight: 0, overflow: nav === 'chat' ? 'hidden' : 'auto', display: 'flex', flexDirection: 'column' }}>
          <ErrorBoundary><Suspense fallback={<div role="status" style={{ margin: 24, color: 'var(--text-muted)' }}>正在加载页面…</div>}>{renderContent()}</Suspense></ErrorBoundary>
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
    </div>
  );
}
