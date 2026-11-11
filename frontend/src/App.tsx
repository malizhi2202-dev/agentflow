import { useState, useEffect } from 'react';
import { Users, ChevronLeft, PanelLeft, Shield, FileSearch, AlertCircle, Wrench, Bot, Network, FolderKanban, BarChart3, MessageSquare, Radio, Bell, BookOpen, ListTodo, Inbox as InboxIcon, Brain, Timer, Boxes, LayoutDashboard } from 'lucide-react';
import UserManagement from './pages/UserManagement';
import Workbench from './pages/Workbench';
import AuditLog from './pages/AuditLog';
import LoginPage from './pages/LoginPage';
import UserCenter from './pages/UserCenter';
import ToolMarket from './pages/ToolMarket';
import ToolDetail from './pages/ToolDetail';
import RoleMarket from './pages/RoleMarket';
import RoleDetail from './pages/RoleDetail';
import AgentBuilder from './pages/AgentBuilder';
import AgentDetail from './pages/AgentDetail';
import OrchestrationPage from './pages/OrchestrationPage';
import OrchestrationListPage from './pages/OrchestrationListPage';
import AgentControlPlane from './pages/AgentControlPlane';
import OrchDocPage from './pages/OrchDocPage';
import MonitoringDashboard from './pages/MonitoringDashboard';
import ConversationCenter from './pages/ConversationCenter';
import ProjectManager from './pages/ProjectManager';
import ProjectDetail from './pages/ProjectDetail';
import AlertsPage from './pages/AlertsPage';
import KnowledgeBase from './pages/KnowledgeBase';
import ApprovalPage from './pages/ApprovalPage';
import Tasks from './pages/Tasks';
import Inbox from './pages/Inbox';
import Teams from './pages/Teams';
import Memory from './pages/Memory';
import DecisionModels from './pages/DecisionModels';
import Finetune from './pages/Finetune';
import Isolation from './pages/Isolation';
import Integration from './pages/Integration';
import EnvAdvisor from './pages/EnvAdvisor';
import Automations from './pages/Automations';
import Runtimes from './pages/Runtimes';
import TaskDetail from './pages/TaskDetail';
import UserArea from './components/UserSelect';
import ForcePasswordChange from './components/ForcePasswordChange';
import ErrorBoundary from './components/ErrorBoundary';
import { useAuth } from './stores/auth';
import { useStageConfig } from './stores/stageConfig';
import { safeFetch } from './utils/requestDedup';
import AppTopBar from './components/ui/AppTopBar';
import { useChat } from './stores/chat';
import { useTeams } from './stores/teams';
import { useAgents } from './stores/agents';

function EmptyPerm() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--text-muted)', gap: 12 }}>
      <AlertCircle size={40} style={{ opacity: 0.3 }} />
      <p style={{ fontSize: 14 }}>暂无此功能权限</p>
      <p style={{ fontSize: 11 }}>请联系管理员分配相应权限</p>
    </div>
  );
}

type NavItem = { id: string; label: string; icon: React.ReactNode; perm?: string; badge?: 'alerts' };
type NavGroup = { key: string; title: string; items: NavItem[] };

/**
 * 侧栏信息架构（v22-nav-groups）：父级标题 = 业务链的一段，组内顺序即使用顺序。
 * 阅读顺序：造（构建）→ 跑（运行）→ 一起干（协作）→ 沉淀（知识）→ 看（观测）→ 管（治理）。
 * `id` 与下方视图分发分支对应：分组只改变呈现，不改权限语义
 * （治理组两项仍由 `user:manage` / `audit:view` 过滤，`perm` 不填 = 登录即可见）。
 */
const NAV_GROUPS: NavGroup[] = [
  {
    key: 'workspace', title: '工作区', items: [
      { id: 'home', label: '工作台', icon: <LayoutDashboard size={16} /> },
      { id: 'projects', label: '项目', icon: <FolderKanban size={16} /> },
      { id: 'tasks', label: '任务', icon: <ListTodo size={16} /> },
      { id: 'inbox', label: '收件箱', icon: <InboxIcon size={16} /> },
      { id: 'teams', label: '团队', icon: <Users size={16} /> },
      { id: 'chat', label: '💬 对话中心', icon: <MessageSquare size={16} /> },
    ],
  },
  {
    key: 'build', title: '构建', items: [
      { id: 'agents', label: 'Agent', icon: <Bot size={16} /> },
      { id: 'tools', label: '工具库', icon: <Wrench size={16} /> },
      { id: 'roles-page', label: '角色', icon: <Users size={16} /> },
    ],
  },
  {
    key: 'run', title: '运行', items: [
      { id: 'orchestration', label: '场景', icon: <Network size={16} /> },
      { id: 'control-plane', label: 'Agent 管控', icon: <Radio size={16} /> },
      { id: 'automations', label: '自动化', icon: <Timer size={16} /> },
      { id: 'runtimes', label: '运行时', icon: <Boxes size={16} /> },
    ],
  },
  {
    key: 'observe', title: '观测', items: [
      { id: 'monitor', label: '监控', icon: <BarChart3 size={16} /> },
      { id: 'alerts', label: '告警中心', icon: <Bell size={16} />, badge: 'alerts' },
    ],
  },
  {
    key: 'knowledge', title: '知识', items: [
      { id: 'knowledge', label: '知识库', icon: <BookOpen size={16} /> },
      { id: 'memory', label: '记忆中心', icon: <Brain size={16} /> },
    ],
  },
  {
    key: 'settings', title: '平台配置', items: [
      { id: 'decision-models', label: '决策模型目录', icon: <Brain size={16} /> },
      { id: 'finetune', label: '微调工厂', icon: <Wrench size={16} /> },
      { id: 'isolation', label: '执行隔离', icon: <Shield size={16} /> },
      { id: 'env-advisor', label: '环境参谋', icon: <Network size={16} /> },
    ],
  },
  {
    key: 'govern', title: '治理', items: [
      { id: 'approvals', label: '审批', icon: <Shield size={16} /> },
      { id: 'users', label: '用户管理', icon: <Shield size={16} />, perm: 'user:manage' },
      { id: 'audit', label: '审计日志', icon: <FileSearch size={16} />, perm: 'audit:view' },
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
  const [projectDetailId, setProjectDetailId] = useState<number | null>(null);
  const [taskDetailId, setTaskDetailId] = useState<number | null>(null);
  const [roleDetail, setRoleDetail] = useState<any>(null);
  const [toolDetail, setToolDetail] = useState<any>(null);
  const [agentDetail, setAgentDetail] = useState<any>(null);
  const [agentSaveError, setAgentSaveError] = useState<string | null>(null);
  const [agentAttachment, setAgentAttachment] = useState<{ kind: 'team' | 'squad'; ref: string } | null>(null);
  const [teamFocus, setTeamFocus] = useState<{ kind: 'team' | 'squad'; ref: string } | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const { isAdmin, rolePermissions, fetchMe, fetchUsers, loaded, currentUser, mustChangePassword } = useAuth();
  const [alertCount, setAlertCount] = useState(0);

  // 身份真相源：服务端会话（cookie）。挂载时问一次 /api/auth/me
  useEffect(() => {
    fetchMe().then(() => {
      const state = useAuth.getState();
      if (state.isAdmin) fetchUsers();
    });
  }, []);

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
  if (!loaded) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', width: '100vw', background: 'var(--bg-app)' }}>
        <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>正在确认登录状态...</p>
      </div>
    );
  }
  if (!currentUser) return <LoginPage />;
  if (mustChangePassword) return <ForcePasswordChange />;

  const perm = (p: string) => isAdmin || rolePermissions.includes(p);

  const navigate = (id: string) => {
    if (id !== 'teams') setTeamFocus(null);
    // 页面级详情覆盖主导航渲染；切换侧栏时必须先清掉旧详情态，否则旧页面会盖住新 nav。
    setTaskDetailId(null);
    setProjectDetailId(null);
    setRoleDetail(null);
    setToolDetail(null);
    setAgentDetail(null);
    setAgentSaveError(null);
    setAgentAttachment(null);
    setNav(id);
  };

  const renderContent = () => {
    if (taskDetailId !== null) return <TaskDetail taskId={taskDetailId} onBack={() => setTaskDetailId(null)} onContinueChat={async (agentId) => {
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
      var handleSaveTool = function(data: any) {
        if (data.id) {
          fetch('/api/tools/' + data.id, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then(function() { setToolDetail(null); });
        } else {
          fetch('/api/tools', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then(function() { setToolDetail(null); });
        }
      };
      var handleDeleteTool = function() {
        if (toolDetail.id) { fetch('/api/tools/' + toolDetail.id, { method: 'DELETE' }).then(function() { setToolDetail(null); }); }
      };
      return <ToolDetail tool={toolDetail} onBack={() => setToolDetail(null)} onSave={handleSaveTool} onDelete={toolDetail.id ? handleDeleteTool : undefined} />;
    }
    if (roleDetail) {
      var builtinTemplates = [
        { id: 'architect', name: '架构师' }, { id: 'senior-pm', name: '高级产品经理' },
        { id: 'user-evaluator', name: '资深用户评测员' }, { id: 'security-auditor', name: '安全审计师' },
        { id: 'domain-expert', name: '领域专家' }, { id: 'ui-designer', name: '资深UI设计师' },
        { id: 'ux-officer', name: '资深用户体验官' }, { id: 'frontend-architect', name: '前端架构师' },
        { id: 'a11y-expert', name: '无障碍专家' }, { id: 'eng-efficiency', name: '工程效能专家' },
        { id: 'dev-lead', name: '研发负责人' }, { id: 'test-engineer', name: '资深测试工程师' },
      ];
      var handleSaveRole = function(data: any) {
        if (data.id) {
          fetch('/api/roles/custom/' + data.id, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then(function() { setRoleDetail(null); });
        } else {
          fetch('/api/roles/custom', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then(function() { setRoleDetail(null); });
        }
      };
      var handleDeleteRole = function() {
        if (roleDetail.id) {
          fetch('/api/roles/custom/' + roleDetail.id, { method: 'DELETE' }).then(function() { setRoleDetail(null); });
        }
      };
      return <RoleDetail role={roleDetail} templates={builtinTemplates} onBack={() => setRoleDetail(null)} onSave={handleSaveRole} onDelete={roleDetail.id ? handleDeleteRole : undefined} />;
    }
    if (projectDetailId) return <ProjectDetail projectId={projectDetailId} onBack={() => setProjectDetailId(null)} onSelectTask={(id) => setTaskDetailId(id)} onNavigateAgent={(agent) => {
      setProjectDetailId(null); setNav('agents'); setAgentDetail(agent);
    }} />;
    switch (nav) {
      case 'users': return perm('user:manage') ? <UserManagement /> : <EmptyPerm />;
      case 'audit': return perm('audit:view') ? <AuditLog /> : <EmptyPerm />;
      case 'tools': return perm('project:read') ? <ToolMarket onSelect={(t) => setToolDetail(t)} /> : <EmptyPerm />;
      case 'roles-page': return perm('project:read') ? <RoleMarket onSelectRole={(r) => setRoleDetail(r)} /> : <EmptyPerm />;
      case 'agents': return perm('project:read') ? <AgentBuilder onSelect={(a) => setAgentDetail(a)} /> : <EmptyPerm />;
      case 'chat': return perm('project:read') ? <ConversationCenter /> : <EmptyPerm />;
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
      case 'monitor': return perm('project:read') ? <MonitoringDashboard /> : <EmptyPerm />;
      case 'home': return <Workbench onNavigate={navigate} />;
      case 'projects': return perm('project:read') ? <ProjectManager onSelect={(id) => setProjectDetailId(id)} /> : <EmptyPerm />;
      case 'profile': return <UserCenter onBack={() => navigate('projects')} />;
      case 'alerts': return <AlertsPage />;
      case 'knowledge': return perm('project:read') ? <KnowledgeBase /> : <EmptyPerm />;
      case 'approvals': return perm('project:read') ? <ApprovalPage /> : <EmptyPerm />;
      case 'tasks': return perm('project:read') ? <Tasks onOpenTask={(id) => setTaskDetailId(id)} /> : <EmptyPerm />;
      case 'inbox': return <Inbox />;
      case 'automations': return perm('project:read') ? <Automations /> : <EmptyPerm />;
      case 'runtimes': return perm('project:read') ? <Runtimes /> : <EmptyPerm />;
      case 'teams': return perm('project:read') ? <Teams
        initialFocus={teamFocus}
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
      case 'isolation': return perm('project:read') ? <Isolation /> : <EmptyPerm />;
      case 'integration': return perm('project:read') ? <Integration /> : <EmptyPerm />;
      case 'env-advisor': return perm('project:read') ? <EnvAdvisor /> : <EmptyPerm />;
      default: return <ProjectManager onSelect={(id) => setProjectDetailId(id)} />;
    }
  };

  return (
    <div className="app-shell" style={{ display: 'flex', height: '100vh', width: '100vw' }}>
      {/* ── 左侧边栏 ── */}
      <aside className="app-sidebar" style={{
        width: collapsed ? 48 : 200,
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

        {/* 导航：条目多于视口高度时必须可滚动——aside 是 overflow:hidden，
            不在这里给滚动容器，底部分组会被裁掉看不见。 */}
        <nav style={{ flex: 1, minHeight: 0, overflowY: 'auto', padding: '8px' }}>
          {NAV_GROUPS.map(group => {
            // 先按权限过滤，组空则整组不渲染（普通成员不会看到空的「治理」之外的空壳）
            const items = group.items.filter(item => !item.perm || perm(item.perm));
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
          context={projectDetailId || agentDetail || toolDetail || roleDetail
            ? '详情' : undefined}
        />
        <div style={{ flex: 1, minHeight: 0, overflow: nav === 'chat' ? 'hidden' : 'auto', display: 'flex', flexDirection: 'column' }}>
          <ErrorBoundary>{renderContent()}</ErrorBoundary>
        </div>
      </main>
    </div>
  );
}
