import { taskStatusLabel } from '../stores/taskStatusCatalog';
import { useTranslation } from '../language';
import ReadableContent from '../components/ui/ReadableContent';
import DeliveryPanel from './DeliveryPanel';
import ExpandableText from '../components/ui/ExpandableText';
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, FileText, Bot, Clock, MessageSquare, ExternalLink, ChevronDown, ChevronRight, Network, Plus, ClipboardList, Search, CalendarDays, Flag, RefreshCw, Pencil, GitBranch } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { useProjects, type ProjectPlanningStatus, type ProjectPriority } from '../stores/projects';
import { useAgents } from '../stores/agents';
import { useAuth } from '../stores/auth';
import { useRuntimes } from '../stores/runtimes';
import ChatWindow from '../components/ChatWindow';
import EntityBreakdownPanel from '../components/EntityBreakdownPanel';

import ProjectMembers from '../components/project/ProjectMembers';
import Pagination from '../components/ui/Pagination';
import { STATUS_LABEL, taskIdentifier, type TaskStatus } from '../stores/collab';
import { invalidateCache } from '../utils/requestDedup';
import { subscribeToChatEvents } from '../utils/chatEvents';
import { subscribeToProjectUpdates } from '../utils/projectEvents';
import '../styles/project-resources.css';

interface Props { projectId: number; onBack: () => void; onSelectTask?: (id: number) => void; onNavigateAgent?: (agent: any) => void; }

const PROJECT_TABS = ['overview', 'tasks', 'resources', 'members', 'memory', 'chat', 'agent', 'orchestration', 'monitor', 'history'] as const;
type ProjectPlanningDraft = {
  description: string;
  icon: string;
  priority: ProjectPriority;
  planning_status: ProjectPlanningStatus;
  start_date: string;
  due_date: string;
};
const SCENE_RUN_LABELS: Record<string, string> = {
  queued: '已排队', running: '运行中', succeeded: '执行结束',
  failed: '失败', cancelled: '已取消',
};

export default function ProjectDetail({ projectId, onBack, onSelectTask, onNavigateAgent }: Props) {
  const uiText = useTranslation();
  const PROJECT_TAB_LABELS: Record<(typeof PROJECT_TABS)[number], string> = {
    overview: uiText('概览', 'Overview'), tasks: uiText('项目任务', 'Project tasks'), resources: uiText('代码资源', 'Code resources'), members: uiText('成员', 'Members'), memory: uiText('知识空间', 'Knowledge space'), chat: uiText('对话', 'Chat'), agent: uiText('Agent', 'Agent'), orchestration: uiText('场景', 'Scenarios'), monitor: uiText('监控', 'Monitoring'), history: uiText('历史', 'History'),
  };
  const PROJECT_PLANNING_LABELS: Record<ProjectPlanningStatus, string> = {
    planned: uiText('计划中', 'Planned'), in_progress: uiText('进行中', 'In progress'), paused: uiText('已暂停', 'Paused'), completed: uiText('已完成', 'Completed'), cancelled: uiText('已取消', 'Cancelled'),
  };
  const PROJECT_PRIORITY_LABELS: Record<ProjectPriority, string> = {
    urgent: uiText('紧急', 'Urgent'), high: uiText('高', 'High'), medium: uiText('中', 'Medium'), low: uiText('低', 'Low'), none: uiText('未设置', 'Not set'),
  };
  const { projects, fetchProjects } = useProjects();
  const { agents, fetchAgents } = useAgents();
  const { registry: runtimeRegistry, executors, fetchRegistry, fetchExecutors } = useRuntimes();
  const currentUser = useAuth((state) => state.currentUser);
  const [projectTeams, setProjectTeams] = useState<any[]>([]);
  const [projectUsers, setProjectUsers] = useState<{ id: string; name: string }[]>([]);
  const [editingAssignment, setEditingAssignment] = useState(false);
  const [assignmentLead, setAssignmentLead] = useState('');
  const [assignmentAgent, setAssignmentAgent] = useState('');
  const [assignmentVisibility, setAssignmentVisibility] = useState<'private' | 'public'>('private');
  const [assignmentBusy, setAssignmentBusy] = useState(false);
  const [assignmentError, setAssignmentError] = useState('');
  const [editingPlanning, setEditingPlanning] = useState(false);
  const [planningDraft, setPlanningDraft] = useState<ProjectPlanningDraft>({
    description: '', icon: '', priority: 'none', planning_status: 'planned', start_date: '', due_date: '',
  });
  const [planningBusy, setPlanningBusy] = useState(false);
  const [planningError, setPlanningError] = useState('');

  const [tab, setTab] = useState<(typeof PROJECT_TABS)[number]>('overview');
  const [projectResources, setProjectResources] = useState<any[]>([]);
  const [resourceLabel, setResourceLabel] = useState('');
  const [editingResourceDisplayId, setEditingResourceDisplayId] = useState<number | null>(null);
  const [resourceDisplayLabel, setResourceDisplayLabel] = useState('');
  const [resourceDisplayPosition, setResourceDisplayPosition] = useState('0');
  const [resourceUrl, setResourceUrl] = useState('');
  const [resourceRef, setResourceRef] = useState('');
  const [resourceBranchHint, setResourceBranchHint] = useState('');
  const [resourceKind, setResourceKind] = useState<'github_repo' | 'local_directory'>('github_repo');
  const [resourceLocalPath, setResourceLocalPath] = useState('');
  const [resourceExecutorId, setResourceExecutorId] = useState('');
  const [resourceExecutionMode, setResourceExecutionMode] = useState<'in_place' | 'worktree'>('in_place');
  const [editingRepoResourceId, setEditingRepoResourceId] = useState<number | null>(null);
  const [editingLocalResourceId, setEditingLocalResourceId] = useState<number | null>(null);
  const [resourceBusy, setResourceBusy] = useState(false);
  const [resourceError, setResourceError] = useState('');
  const loadedAgentDetails = useRef(new Set<number>());

  // 衍生：项目 + 绑定 Agent（提前计算，供 useEffect 使用）
  const project = projects.find(p => p.id === projectId);
  const projectTabs = PROJECT_TABS.filter((item) => item !== 'memory' || Boolean(project?.memory_space));
  const projectLeadAgentId = project?.lead_kind === 'agent' ? Number(project.lead_id)
    : (project?.lead_kind === 'team' || project?.lead_kind === 'squad')
      ? Number(projectTeams.find((team) => String(team.id) === String(project.lead_id) || String(team.legacy_squad_id ?? '') === String(project.lead_id))?.leader_agent_id)
      : null;
  const boundAgent = project ? agents.find(a => a.id === (project.agent_id || projectLeadAgentId)) : undefined;
  const localDirectoryExecutors = executors.filter((executor) => !executor.revoked && runtimeRegistry.some((runtime) =>
    runtime.executor_id === executor.id && runtime.status === 'online' && runtime.task_execution_ready
    && runtime.capabilities?.includes('local_directory_v1')));
  const selectedExecutorSupportsWorktree = runtimeRegistry.some((runtime) =>
    runtime.executor_id === resourceExecutorId && runtime.status === 'online'
    && runtime.task_execution_ready && runtime.capabilities?.includes('local_directory_worktree_v1'));
  const orchId = project?.orchestration_id ?? null;          // 闭包内重新收窄用
  const openAssignment = () => {
    setAssignmentLead(project?.lead_kind && project?.lead_id ? `${project.lead_kind}:${project.lead_id}` : '');
    setAssignmentAgent(project?.agent_id ? String(project.agent_id) : '');
    setAssignmentVisibility(project?.visibility === 'public' ? 'public' : 'private');
    setAssignmentError('');
    setEditingAssignment(true);
  };
  const saveAssignment = async () => {
    if (!project || assignmentBusy) return;
    setAssignmentBusy(true); setAssignmentError('');
    try {
      const [lead_kind, ...leadParts] = assignmentLead.split(':');
      const response = await fetch(`/api/projects/${projectId}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lead_kind: assignmentLead ? lead_kind : null, lead_id: assignmentLead ? leadParts.join(':') : null,
          agent_id: assignmentAgent ? Number(assignmentAgent) : null,
          ...(project.owner_id === currentUser?.id ? { visibility: assignmentVisibility } : {}) }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '项目分配保存失败');
      invalidateCache('/api/projects');
      await fetchProjects();
      setEditingAssignment(false);
    } catch (error: any) { setAssignmentError(error.message || '项目分配保存失败'); }
    finally { setAssignmentBusy(false); }
  };
  const openPlanningEditor = () => {
    setPlanningDraft({
      description: project?.description || '', icon: project?.icon || '',
      priority: project?.priority || 'none', planning_status: project?.planning_status || 'planned',
      start_date: project?.start_date || '', due_date: project?.due_date || '',
    });
    setPlanningError('');
    setEditingPlanning(true);
  };
  const savePlanning = async () => {
    if (!project || planningBusy) return;
    setPlanningBusy(true); setPlanningError('');
    try {
      const response = await fetch(`/api/projects/${projectId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          planning_status: planningDraft.planning_status, priority: planningDraft.priority,
          description: planningDraft.description, icon: planningDraft.icon,
          start_date: planningDraft.start_date || null, due_date: planningDraft.due_date || null,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '项目规划保存失败');
      invalidateCache('/api/projects');
      await fetchProjects();
      setEditingPlanning(false);
    } catch (error: any) { setPlanningError(error.message || '项目规划保存失败'); }
    finally { setPlanningBusy(false); }
  };

  useEffect(() => {
    if (tab === 'memory' && !project?.memory_space) setTab('overview');
  }, [projectId, project?.memory_space, tab]);

  const refreshProjectResources = async () => {
    const response = await fetch(`/api/projects/${projectId}/resources`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '项目代码资源读取失败');
    setProjectResources(Array.isArray(data.resources) ? data.resources : []);
  };
  useEffect(() => {
    if (tab === 'resources') {
      setResourceError('');
      void refreshProjectResources().catch((error: any) => setResourceError(error.message || '项目代码资源读取失败'));
      void fetchExecutors();
      void fetchRegistry();
    }
  }, [tab, projectId, fetchExecutors, fetchRegistry]);
  const addProjectResource = async () => {
    if (resourceBusy) return;
    if (resourceKind === 'github_repo' && !resourceUrl.trim()) return;
    if (resourceKind === 'local_directory' && (!resourceLocalPath.trim() || !resourceExecutorId)) return;
    setResourceBusy(true); setResourceError('');
    try {
      const editingLocal = resourceKind === 'local_directory' && editingLocalResourceId !== null;
      const editingRepo = resourceKind === 'github_repo' && editingRepoResourceId !== null;
      const editingResourceId = editingLocal ? editingLocalResourceId : editingRepo ? editingRepoResourceId : null;
      const url = `/api/projects/${projectId}/resources${editingResourceId !== null ? `/${editingResourceId}` : ''}`;
      const body = editingLocal
        ? { type: 'local_directory', local_path: resourceLocalPath.trim(),
          executor_id: resourceExecutorId, execution_mode: resourceExecutionMode }
        : resourceKind === 'github_repo'
          ? { ...(editingRepo ? {} : { type: 'github_repo' }), url: resourceUrl.trim(), ref: resourceRef.trim(), default_branch_hint: resourceBranchHint.trim(), label: resourceLabel.trim() || null }
          : { type: 'local_directory', local_path: resourceLocalPath.trim(), executor_id: resourceExecutorId, execution_mode: resourceExecutionMode, label: resourceLabel.trim() || null };
      const response = await fetch(url, {
        method: editingResourceId !== null ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '关联仓库失败');
      setProjectResources((rows) => editingResourceId !== null
        ? rows.map((row) => row.id === editingResourceId ? data.resource : row)
        : [...rows, data.resource]);
      setResourceUrl(''); setResourceRef(''); setResourceBranchHint(''); setResourceLocalPath(''); setResourceLabel('');
      setEditingLocalResourceId(null); setEditingRepoResourceId(null);
      invalidateCache('/api/projects');
      await fetchProjects();
    } catch (error: any) { setResourceError(error.message || '项目资源保存失败'); }
    finally { setResourceBusy(false); }
  };
  const saveResourceDisplay = async (resourceId: number) => {
    if (resourceBusy) return;
    const position = Number(resourceDisplayPosition);
    if (!Number.isInteger(position) || position < 0) {
      setResourceError('显示顺序必须是大于等于 0 的整数');
      return;
    }
    setResourceBusy(true); setResourceError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/resources/${resourceId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ label: resourceDisplayLabel.trim() || null, position }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '资源显示设置保存失败');
      setProjectResources((rows) => rows.map((row) => row.id === resourceId ? data.resource : row));
      setEditingResourceDisplayId(null);
      invalidateCache('/api/projects');
      await fetchProjects();
    } catch (error: any) { setResourceError(error.message || '资源显示设置保存失败'); }
    finally { setResourceBusy(false); }
  };
  const removeProjectResource = async (resourceId: number) => {
    if (resourceBusy) return;
    setResourceBusy(true); setResourceError('');
    try {
      const response = await fetch(`/api/projects/${projectId}/resources/${resourceId}`, { method: 'DELETE' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '移除仓库失败');
      setProjectResources((rows) => rows.filter((row) => row.id !== resourceId));
      if (editingLocalResourceId === resourceId) setEditingLocalResourceId(null);
      if (editingRepoResourceId === resourceId) setEditingRepoResourceId(null);
      invalidateCache('/api/projects');
      await fetchProjects();
    } catch (error: any) { setResourceError(error.message || '移除仓库失败'); }
    finally { setResourceBusy(false); }
  };

  // Agent tab: 消耗数据 + 会话
  const [breakdown, setBreakdown] = useState<any>(null);
  const [sessions, setSessions] = useState<any[]>([]);
  const [orchInfo, setOrchInfo] = useState<any>(null);
  const [sceneOptions, setSceneOptions] = useState<any[]>([]);
  const [projectSceneId, setProjectSceneId] = useState<number | null>(orchId);
  const [sceneCanUseProject, setSceneCanUseProject] = useState(false);
  const [sceneInput, setSceneInput] = useState('{}');
  const [sceneBusy, setSceneBusy] = useState(false);
  const [sceneError, setSceneError] = useState('');
  const [sceneRun, setSceneRun] = useState<any>(null);
  const [sceneRuns, setSceneRuns] = useState<any[]>([]);
  const isProjectManager = project?.owner_id === currentUser?.id || currentUser?.role === 'admin';

  useEffect(() => {
    setProjectSceneId(orchId == null ? null : Number(orchId));
  }, [projectId, orchId]);

  const refreshSceneRuns = async (sceneId: number, signal?: AbortSignal) => {
    const response = await fetch(`/api/orchestration/${sceneId}/runs?limit=10&offset=0`, {signal});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '场景运行历史读取失败');
    if (signal?.aborted) return;
    const rows = (Array.isArray(data.runs) ? data.runs : []).filter((row:any) => row.project_id == null || row.project_id === projectId);
    setSceneRuns(rows);
    setSceneRun((current:any) => rows.find((row:any)=>row.id === (current?.run_id ?? current?.id))
      ?? rows.find((row:any)=>row.project_id === projectId) ?? current);
  };

  useEffect(() => {
    setSceneRun(null);
    setSceneRuns([]);
  }, [projectId,projectSceneId]);

  useEffect(() => {
    if (tab !== 'orchestration' || projectSceneId == null || sceneBusy ||
        !['running','queued'].includes(sceneRun?.status)) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        if (!document.hidden) await refreshSceneRuns(projectSceneId, controller.signal);
      } catch {
        if (!controller.signal.aborted) setSceneError('运行记录同步失败，稍后自动重试');
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 5000);
    };
    timer = setTimeout(poll, 5000);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [projectId,projectSceneId,tab,sceneRun?.status,sceneBusy]);

  useEffect(() => {
    if (tab !== 'orchestration') return;
    let cancelled = false;
    const controller = new AbortController();
    setSceneError('');
    fetch('/api/orchestration').then(async (response) => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '场景列表读取失败');
      return Array.isArray(data) ? data : (data.instances || []);
    }).then((rows) => { if (!cancelled) setSceneOptions(rows); })
      .catch((error: any) => { if (!cancelled) setSceneError(error.message || '场景列表读取失败'); });
    fetch(`/api/projects/${projectId}/members?limit=1&offset=0`).then((response) => {
      if (!cancelled) setSceneCanUseProject(response.ok);
    }).catch(() => { if (!cancelled) setSceneCanUseProject(false); });
    if (projectSceneId != null) {
      refreshSceneRuns(projectSceneId,controller.signal).catch((error: any) => {
        if (!cancelled) setSceneError(error.message || '场景运行历史读取失败');
      });
    } else setSceneRuns([]);
    return () => { cancelled = true; controller.abort(); };
  }, [tab, projectId, projectSceneId]);

  const saveProjectScene = async () => {
    if (!isProjectManager || sceneBusy) return;
    setSceneBusy(true); setSceneError('');
    try {
      const response = await fetch(`/api/projects/${projectId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ orchestration_id: projectSceneId }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '场景关联保存失败');
      setProjectSceneId(data.orchestration_id == null ? null : Number(data.orchestration_id));
      invalidateCache('/api/projects');
      await fetchProjects();
    } catch (error: any) { setSceneError(error.message || '场景关联保存失败'); }
    finally { setSceneBusy(false); }
  };

  const invokeProjectScene = async () => {
    if (projectSceneId == null || sceneBusy || !sceneCanUseProject) return;
    setSceneBusy(true); setSceneError('');
    try {
      let input: unknown;
      try { input = JSON.parse(sceneInput); }
      catch { throw new Error('场景输入必须是有效 JSON'); }
      if (!input || Array.isArray(input) || typeof input !== 'object') throw new Error('场景输入必须是 JSON 对象');
      const response = await fetch(`/api/projects/${projectId}/invoke-scene`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ input }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '场景运行失败');
      setSceneRun(data);
      await refreshSceneRuns(projectSceneId);
    } catch (error: any) { setSceneError(error.message || '场景运行失败'); }
    finally { setSceneBusy(false); }
  };
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [sessPage, setSessPage] = useState(1);

  const toggleExpand = (key: string) => setExpanded(prev => { const n = new Set(prev); n.has(key) ? n.delete(key) : n.add(key); return n; });

  useEffect(() => {
    if (tab === 'agent' && boundAgent && !loadedAgentDetails.current.has(projectId)) {
      loadedAgentDetails.current.add(projectId);
      fetch('/api/metrics/project/' + projectId + '/breakdown?minutes=60')
        .then(r => r.json()).then(d => setBreakdown(d)).catch(() => setBreakdown(null));
      // 编排组信息
      if (orchId) {
        fetch('/api/orchestration')
          .then(r => r.json()).then(d => {
            const orch = (Array.isArray(d) ? d : (d.instances || [])).find((o: any) => o.id === orchId);
            setOrchInfo(orch || null);
          }).catch(() => setOrchInfo(null));
      }
      fetch('/api/metrics/sessions?entity_type=agent&limit=50&minutes=1440')
        .then(r => r.json()).then(d => {
          const all = (d.sessions || []).filter((s: any) => s.entity_type === 'agent' && s.owner_id === (project?.owner_id));
          setSessions(all);
        }).catch(() => setSessions([]));
    }
  }, [tab, boundAgent, projectId, orchId, project?.owner_id]);

  // 项目对话
  const [chatMessages, setChatMessages] = useState<any[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [chatConversationId, setChatConversationId] = useState<number | null>(null);
  const [chatArchived, setChatArchived] = useState(false);
  const [chatAgentId, setChatAgentId] = useState('');
  const chatAgent = agents.find((agent) => String(agent.id) === chatAgentId) || boundAgent;
  const chatScope = `${projectId}:${chatAgent?.id || ''}`;
  const activeChatScope = useRef(chatScope);
  activeChatScope.current = chatScope;
  useEffect(() => {
    let cancelled = false;
    setChatMessages([]); setChatConversationId(null); setChatArchived(false); setChatError(null); setChatLoading(false);
    if (!chatAgent?.id) return;
    setChatLoading(true);
    fetch(`/api/chat/conversations?agent_id=${chatAgent.id}&project_id=${projectId}`)
      .then(async (response) => {
        if (!response.ok) throw new Error('会话读取失败');
        const sessions = await response.json();
        const latest = (Array.isArray(sessions) ? sessions : []).find((session: any) => session.channel_type === 'web');
        if (!latest || cancelled) return;
        const history = await fetch(`/api/chat/${latest.id}/messages`);
        if (!history.ok) throw new Error('历史消息读取失败');
        const messages = await history.json();
        if (!cancelled) { setChatConversationId(latest.id); setChatArchived(Boolean(latest.archived_at));
          setChatMessages(Array.isArray(messages) ? messages.filter((message: any) => message.status !== 'cancelled') : []); }
      }).catch((error) => { if (!cancelled) setChatError(error.message); })
      .finally(() => { if (!cancelled) setChatLoading(false); });
    return () => { cancelled = true; };
  }, [projectId, chatAgent?.id]);
  useEffect(() => {
    if (tab !== 'chat' || !chatConversationId || chatLoading) return;
    const scope = chatScope;
    const refreshMessages = async () => {
      try {
        const response = await fetch(`/api/chat/${chatConversationId}/messages?limit=100`);
        if (!response.ok) return;
        const rows = await response.json();
        if (activeChatScope.current === scope && Array.isArray(rows)) {
          setChatMessages(rows.filter((message: any) => message.status !== 'cancelled'));
        }
      } catch { /* 下一轮继续读取 */ }
    };
    const interval = setInterval(() => { void refreshMessages(); }, 2000);
    const unsubscribe = subscribeToChatEvents(chatConversationId, () => { void refreshMessages(); });
    return () => { clearInterval(interval); unsubscribe(); };
  }, [tab, chatConversationId, chatLoading, chatScope]);
  const [projectTasks, setProjectTasks] = useState<any[]>([]);
  const [taskTitle, setTaskTitle] = useState('');
  const [taskDescription, setTaskDescription] = useState('');
  const [taskSaving, setTaskSaving] = useState(false);
  const [taskError, setTaskError] = useState('');
  const [taskLoading, setTaskLoading] = useState(false);
  const [showTaskComposer, setShowTaskComposer] = useState(false);
  const [taskSearch, setTaskSearch] = useState('');
  const [taskStatusFilter, setTaskStatusFilter] = useState('all');
  const [taskPage, setTaskPage] = useState(1);
  const [taskTotal, setTaskTotal] = useState(0);
  const taskRequestId = useRef(0);

  const refreshProjectTasks = () => {
    const requestId = ++taskRequestId.current;
    const params = new URLSearchParams({ project_id: String(projectId), limit: '10', offset: String((taskPage - 1) * 10) });
    if (taskSearch.trim()) params.set('q', taskSearch.trim());
    if (taskStatusFilter !== 'all') params.set('status', taskStatusFilter);
    setTaskError('');
    setTaskLoading(true);
    return fetch(`/api/tasks?${params.toString()}`)
    .then((r) => r.ok ? r.json() : Promise.reject(new Error('项目任务读取失败')))
    .then((d) => {
      if (requestId !== taskRequestId.current) return;
      setProjectTasks(d.tasks || []);
      setTaskTotal(Number(d.total ?? d.tasks?.length ?? 0));
    })
    .catch((e) => { if (requestId === taskRequestId.current) setTaskError(e.message || '项目任务读取失败'); })
    .finally(() => { if (requestId === taskRequestId.current) setTaskLoading(false); });
  };

  useEffect(() => {
    if (tab !== 'tasks') return;
    const timer = window.setTimeout(() => { void refreshProjectTasks(); }, 180);
    return () => window.clearTimeout(timer);
  }, [tab, projectId, taskSearch, taskStatusFilter, taskPage]);

  const createProjectTask = async () => {
    const title = taskTitle.trim();
    if (!title || taskSaving) return;
    setTaskSaving(true); setTaskError('');
    try {
      const response = await fetch('/api/tasks', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title, description: taskDescription.trim(), project_id: projectId,
          assignee_kind: project?.lead_kind || (project?.agent_id ? 'agent' : undefined),
          assignee_id: project?.lead_id || (project?.agent_id ? String(project.agent_id) : undefined),
          status: 'todo', triage_state: 'triaged',
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '创建任务失败');
      setTaskTitle(''); setTaskDescription('');
      await refreshProjectTasks();
    } catch (e: any) { setTaskError(e.message || '创建任务失败'); }
    finally { setTaskSaving(false); }
  };

  useEffect(() => {
    fetchProjects(); fetchAgents();
    fetch('/api/teams').then((r) => r.json()).then((d) => setProjectTeams(d.teams || [])).catch(() => setProjectTeams([]));
    fetch('/api/auth/list').then((r) => r.ok ? r.json() : Promise.reject()).then((d) => setProjectUsers(d.users || [])).catch(() => setProjectUsers([]));
  }, []);

  useEffect(() => subscribeToProjectUpdates((updatedProjectId) => {
    void fetchProjects();
    if (updatedProjectId === projectId) {
      void refreshProjectResources().catch((error: any) => setResourceError(error.message || '项目代码资源读取失败'));
    }
  }), [fetchProjects, projectId]);

  const sendChatMessage = (content: string) => {
    if (!chatAgent || chatLoading) { setChatError('请选择对话 Agent，等待当前操作完成。'); return; }
    const scope = chatScope;
    setChatLoading(true); setChatError(null);
    const tempMsg = { id: Date.now(), role: 'user', content, status: 'done', created_at: new Date().toISOString() };
    setChatMessages(prev => [...prev, tempMsg]);
    fetch('/api/agents/' + chatAgent.id + '/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content, conversation_id: chatConversationId, project_id: projectId, async: true }),
    }).then(r => r.json()).then(d => {
      if (activeChatScope.current !== scope) return;
      if (d.ok) {
        setChatMessages(prev => prev.filter(m => m.id !== tempMsg.id).concat([d.user_message, d.agent_message]));
        setChatConversationId(d.conversation_id);
        if (d.agent_message?.status === 'error') setChatError(d.agent_message.content);
      } else {
        setChatMessages(prev => prev.filter(m => m.id !== tempMsg.id));
        setChatError(d.detail || '发送失败');
      }
      setChatLoading(false);
    }).catch(() => { if (activeChatScope.current === scope) { setChatLoading(false); setChatError('网络错误'); } });
  };

  const stopProjectChatRun = async (agentMessageId: number) => {
    const scope = chatScope;
    try {
      const response = await fetch(`/api/chat/runs/${agentMessageId}/stop`, { method: 'POST' });
      const data = await response.json();
      if (activeChatScope.current !== scope) return null;
      if (!response.ok) { setChatError(data.detail || '停止运行失败'); return null; }
      if (data.restore_to_input) {
        const removed = new Set<number>(data.removed_message_ids || []);
        setChatMessages(prev => prev.filter(message => !removed.has(message.id)));
      }
      return { restore_to_input: data.restore_to_input === true, content: String(data.content || '') };
    } catch (error: any) {
      if (activeChatScope.current === scope) setChatError(error.message || '停止运行失败');
      return null;
    }
  };

  if (!project) return <div style={{ padding: 40, color: 'var(--text-weak)' }}>{uiText('加载中...', 'Loading…')}</div>;

  return (
    <div className="flow-project" style={{ padding: 24, height: '100%', minHeight: 0, overflow: 'auto', ...(tab === 'chat' ? { display: 'flex', flexDirection: 'column' as const } : {}) }}>
      {/* 头部 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexShrink: 0, flexWrap: 'wrap' }}>
        <button className="btn btn-icon" aria-label={uiText('返回', 'Back')} onClick={onBack}><ArrowLeft size={18} /></button>
        <FileText size={20} color="var(--color-primary)" />
        <h1 style={{ fontFamily: 'var(--font-display)', fontSize: 22, fontWeight: 600, margin: 0, flex: '1 1 160px', minWidth: 0, overflowWrap: 'anywhere' }}>{project.name}</h1>
        <span className="chip">负责人 · {project.lead_name || boundAgent?.name || (project.lead_kind && project.lead_id ? `${project.lead_kind} ${project.lead_id}` : '未设置')}</span>
        <button type="button" className="btn btn-ghost btn-sm" aria-label="管理项目代码资源" onClick={() => setTab('resources')}>
          <GitBranch size={14} /> 代码资源{projectResources.length ? ` · ${projectResources.length}` : ''}
        </button>
      </div>

      {/* Tab 导航 */}
      <div role="tablist" aria-label="项目详情分区" style={{ display: 'flex', gap: 4, marginBottom: 12, borderBottom: '1px solid var(--border)', overflowX: 'auto', flexShrink: 0 }}>
        {projectTabs.map((t, index) => (
          <button key={t} id={`project-tab-${t}`} role="tab" aria-controls={`project-panel-${t}`}
                  aria-selected={tab === t} tabIndex={tab === t ? 0 : -1}
                  className={`btn btn-ghost btn-sm${tab === t ? ' active' : ''}`}
                  style={{ color: tab === t ? 'var(--blue)' : 'var(--text-secondary)',
                    fontWeight: tab === t ? 600 : 400, borderBottom: tab === t ? '2px solid var(--blue)' : '2px solid transparent', borderRadius: 0 }}
                  onClick={() => { if (t === 'memory') window.location.assign(`/knowledge?scope=spaces&project=${projectId}`); else setTab(t); }}
                  onKeyDown={(event) => {
                    let next: number | null = null;
                    if (event.key === 'ArrowRight') next = (index + 1) % projectTabs.length;
                    else if (event.key === 'ArrowLeft') next = (index + projectTabs.length - 1) % projectTabs.length;
                    else if (event.key === 'Home') next = 0;
                    else if (event.key === 'End') next = projectTabs.length - 1;
                    if (next === null) return;
                    event.preventDefault();
                    setTab(projectTabs[next]);
                    document.getElementById(`project-tab-${projectTabs[next]}`)?.focus();
                  }}>
            {PROJECT_TAB_LABELS[t]}
          </button>
        ))}
      </div>

      {/* Tab 内容 */}
      {tab === 'overview' && (
        <div id="project-panel-overview" role="tabpanel" aria-labelledby="project-tab-overview">
          {/* 需求 */}
          <div style={{ background: 'var(--bg-surface, #ffffff)', borderRadius: 12, padding: 16, border: '1px solid var(--border-default, #d2cec3)' }}>
            <h3 style={{ fontSize: 13, fontWeight: 600, margin: '0 0 8px 0', display: 'flex', alignItems: 'center', gap: 6 }}><FileText size={14} /> {uiText('需求文档', 'Requirements')}</h3>
            <ExpandableText content={project.parsed_summary || project.requirement_raw || '暂无需求'} />
          </div>

          {/* Planning lifecycle is separate from runtime execution status. */}
          <section aria-labelledby="project-planning-title" style={{ background: 'var(--bg-surface, #ffffff)', borderRadius: 12, padding: 16, border: '1px solid var(--border-default, #d2cec3)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 12 }}>
              <h3 id="project-planning-title" style={{ fontSize: 13, fontWeight: 600, margin: 0, display: 'flex', alignItems: 'center', gap: 6 }}><Flag size={14} /> {uiText('项目规划', 'Project plan')}</h3>
              {(project.owner_id === currentUser?.id || currentUser?.role === 'admin') && !editingPlanning && <button type="button" className="btn btn-sm" onClick={openPlanningEditor}>编辑规划</button>}
            </div>
            {!editingPlanning ? <>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 10, fontSize: 12 }}>
                <div><span style={{ color: 'var(--text-secondary)' }}>{uiText('规划状态', 'Planning status')}</span><strong style={{ display: 'block', marginTop: 4 }}>{PROJECT_PLANNING_LABELS[project.planning_status || 'planned']}</strong></div>
                <div><span style={{ color: 'var(--text-secondary)' }}>{uiText('优先级', 'Priority')}</span><strong style={{ display: 'block', marginTop: 4 }}>{PROJECT_PRIORITY_LABELS[project.priority || 'none']}</strong></div>
                <div><span style={{ color: 'var(--text-secondary)' }}>{uiText('运行状态', 'Run status')}</span><strong style={{ display: 'block', marginTop: 4 }}>{project.status}</strong></div>
                <div><span style={{ color: 'var(--text-secondary)' }}>{uiText('开始日期', 'Start date')}</span><strong style={{ display: 'block', marginTop: 4 }}>{project.start_date || '—'}</strong></div>
                <div><span style={{ color: 'var(--text-secondary)' }}>{uiText('截止日期', 'Due date')}</span><strong style={{ display: 'block', marginTop: 4 }}>{project.due_date || '—'}</strong></div>
              </div>
              {project.icon && <div style={{ marginTop: 12, fontSize: 18 }} aria-label={uiText('项目图标', 'Project icon')}>{project.icon}</div>}
              <p style={{ margin: '12px 0 0', fontSize: 12, lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>{project.description || '暂无项目描述'}</p>
            </> : <div style={{ display: 'grid', gap: 12 }}>
              <label>{uiText('规划状态', 'Planning status')}<select aria-label={uiText('规划状态', 'Planning status')} className="input" value={planningDraft.planning_status} onChange={(event) => setPlanningDraft({ ...planningDraft, planning_status: event.target.value as ProjectPlanningStatus })}>
                {Object.entries(PROJECT_PLANNING_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>
              <label>{uiText('优先级', 'Priority')}<select aria-label="项目优先级" className="input" value={planningDraft.priority} onChange={(event) => setPlanningDraft({ ...planningDraft, priority: event.target.value as ProjectPriority })}>
                {Object.entries(PROJECT_PRIORITY_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>
              <label>项目描述<textarea aria-label="项目描述" className="input" rows={3} maxLength={10000} value={planningDraft.description} onChange={(event) => setPlanningDraft({ ...planningDraft, description: event.target.value })} /></label>
              <label>{uiText('项目图标', 'Project icon')}<input aria-label={uiText('项目图标', 'Project icon')} className="input" maxLength={64} value={planningDraft.icon} onChange={(event) => setPlanningDraft({ ...planningDraft, icon: event.target.value })} /></label>
              <label>{uiText('开始日期', 'Start date')}<input aria-label="项目开始日期" className="input" type="date" value={planningDraft.start_date} onChange={(event) => setPlanningDraft({ ...planningDraft, start_date: event.target.value })} /></label>
              <label>{uiText('截止日期', 'Due date')}<input aria-label="项目截止日期" className="input" type="date" value={planningDraft.due_date} onChange={(event) => setPlanningDraft({ ...planningDraft, due_date: event.target.value })} /></label>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingPlanning(false)}>{uiText('取消', 'Cancel')}</button>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => void savePlanning()} disabled={planningBusy}>{planningBusy ? uiText('保存中…', 'Saving…') : '保存规划'}</button>
              </div>
              {planningError && <p role="alert" className="form-error">{planningError}</p>}
            </div>}
          </section>

          {/* 项目负责人与默认执行 Agent（可选） */}
          <div style={{ background: 'var(--bg-surface, #ffffff)', borderRadius: 12, padding: 16, border: '1px solid var(--border-default, #d2cec3)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 12 }}>
              <h3 style={{ fontSize: 13, fontWeight: 600, margin: 0, display: 'flex', alignItems: 'center', gap: 6 }}><Bot size={14} /> {uiText('项目分配', 'Project assignments')}</h3>
              <button type="button" className="btn btn-sm" onClick={openAssignment}>{project.lead_id || project.agent_id ? '重新选择' : '设置负责人 / Agent'}</button>
            </div>
            <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>负责人：{project.lead_name || '未设置'}</p>
            {boundAgent ? (
              <>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
                  <Bot size={16} color="var(--color-primary)" />
                  <div>
                    <div style={{ fontSize: 14, fontWeight: 600, fontFamily: 'var(--font-mono)', color: 'var(--color-text)' }}>{boundAgent.name}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-dim)', marginTop: 2 }}>{boundAgent.model_name} · {boundAgent.runtime} · Token 日上限  {(boundAgent.token_hard_limit || 0).toLocaleString()}</div>
                  </div>
                </div>

              </>
            ) : (
              <div style={{ fontSize: 12, color: 'var(--text-dim)', textAlign: 'center', padding: 12 }}>项目可以不设默认执行 Agent；任务可单独指派给成员、Agent 或团队。</div>
            )}
            {editingAssignment && <div className="project-assignment-editor">
              <label>项目负责人<select aria-label="选择项目负责人" className="input" value={assignmentLead} onChange={(event) => setAssignmentLead(event.target.value)}>
                <option value="">不指定</option>
                <optgroup label="用户">{projectUsers.map((user) => <option key={user.id} value={`member:${user.id}`}>{user.name || user.id}</option>)}</optgroup>
                <optgroup label="Agent">{agents.map((agent) => <option key={agent.id} value={`agent:${agent.id}`}>{agent.name}</option>)}</optgroup>
                <optgroup label="团队">{projectTeams.filter((team) => team.status === 'active' && team.leader_agent_id).map((team) => <option key={team.id} value={`team:${team.id}`}>{team.name}</option>)}</optgroup>
              </select></label>
              <label>默认执行 Agent<select aria-label="选择默认执行 Agent" className="input" value={assignmentAgent} onChange={(event) => setAssignmentAgent(event.target.value)}>
                <option value="">不指定</option>
                {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
              </select></label>
              {project.owner_id === currentUser?.id && <label>公开范围<select aria-label="项目公开范围" className="input" value={assignmentVisibility} onChange={(event) => setAssignmentVisibility(event.target.value as 'private' | 'public')}><option value="private">仅自己与授权协作者</option><option value="public">{uiText('登录用户可查看', 'Visible to signed-in users')}</option></select></label>}
              <div className="project-assignment-actions"><button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingAssignment(false)}>{uiText('取消', 'Cancel')}</button><button type="button" className="btn btn-primary btn-sm" onClick={() => void saveAssignment()} disabled={assignmentBusy}>{assignmentBusy ? uiText('保存中…', 'Saving…') : '保存分配'}</button></div>
              {assignmentError && <p role="alert">{assignmentError}</p>}
            </div>}
          </div>

          {/* 时间 */}
          <div style={{ fontSize: 11, color: 'var(--color-text-dim)', display: 'flex', alignItems: 'center', gap: 4 }}><Clock size={12} /> {uiText('创建于', 'Created')} {project.created_at?.slice(0, 19)}</div>
        </div>
      )}

      {tab === 'tasks' && (
        <section id="project-panel-tasks" role="tabpanel" aria-labelledby="project-tab-tasks" className="project-task-page">
          <header className="project-task-heading">
            <div className="project-task-title">
              <div><h2>{uiText('项目任务', 'Project tasks')}</h2><p>查看负责人和进度。</p></div>
            </div>
            <div className="project-task-actions">
              <span className="project-task-total">符合条件 {taskTotal} {uiText('项', 'items')}</span>
              <button type="button" className="btn project-task-refresh" onClick={() => void refreshProjectTasks()} disabled={taskLoading} aria-label="刷新项目任务"><RefreshCw size={14} />{uiText('刷新', 'Refresh')}</button>
              <button type="button" className="btn btn-primary" onClick={() => setShowTaskComposer((value) => !value)} aria-expanded={showTaskComposer}>
                <Plus size={14} /> {showTaskComposer ? uiText('收起', 'Collapse') : uiText('新建任务', 'New task')}
              </button>
            </div>
          </header>

          {showTaskComposer && <div className="project-task-composer">
            <div className="project-task-composer-copy"><strong>新建项目任务</strong><span>创建后可查看运行记录。</span></div>
            <div className="project-task-composer-fields">
              <input className="input" aria-label={uiText('任务标题', 'Task title')} placeholder={uiText('任务标题', 'Task title')} value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
              <input className="input" aria-label={uiText('任务说明', 'Description')} placeholder="补充说明（可选）" value={taskDescription} onChange={(e) => setTaskDescription(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') void createProjectTask(); }} />
              <button type="button" className="btn btn-primary" onClick={() => void createProjectTask()} disabled={!taskTitle.trim() || taskSaving}>{taskSaving ? uiText('创建中…', 'Creating…') : uiText('创建任务', 'Create task')}</button>
            </div>
          </div>}

          {taskError && <p role="alert" className="project-task-error">{taskError}</p>}
          <div className="project-task-toolbar">
            <label className="project-task-search"><Search size={15} /><input aria-label={uiText('搜索项目任务', 'Search project tasks')} placeholder={uiText('搜索标题、说明或负责人', 'Search title, description or assignee')} value={taskSearch} onChange={(e) => { setTaskSearch(e.target.value); setTaskPage(1); }} /></label>
            <label className="project-task-status-filter"><span>{uiText('状态', 'Status')}</span><select className="input" aria-label={uiText('按状态筛选任务', 'Filter tasks by status')} value={taskStatusFilter} onChange={(e) => { setTaskStatusFilter(e.target.value); setTaskPage(1); }}>
              <option value="all">{uiText('全部状态', 'All statuses')}</option>
              {Object.keys(STATUS_LABEL).map(value => <option key={value} value={value}>{taskStatusLabel(value, uiText)}</option>)}
            </select></label>
            <span className="project-task-result-count">匹配 {taskTotal} {uiText('项', 'items')}</span>
          </div>

          {taskLoading ? <div className="project-task-empty"><span className="spinner" /> 正在加载项目任务…</div>
            : projectTasks.length === 0 ? <div className="project-task-empty"><ClipboardList size={26} /><strong>{taskTotal ? '没有符合条件的任务' : '这个项目还没有任务'}</strong><span>{taskTotal ? '调整搜索词或状态筛选。' : '点击“新建任务”添加第一项工作。'}</span></div>
            : <div className="project-task-table-wrap"><table className="project-task-table">
              <thead><tr><th>{uiText('任务', 'Task')}</th><th>{uiText('状态', 'Status')}</th><th>{uiText('负责人', 'Assignee')}</th><th>{uiText('优先级', 'Priority')}</th><th>{uiText('截止日期', 'Due date')}</th><th>{uiText('最近更新', 'Recently updated')}</th><th><span className="sr-only">打开</span></th></tr></thead>
              <tbody>{projectTasks.map((task: any) => <tr key={task.id}>
                <td><button type="button" className="project-task-open" onClick={() => onSelectTask?.(task.id)}><span className="project-task-number">{taskIdentifier(task)}</span><strong>{task.title}</strong>
                  {task.description && !(taskSearch.trim() && task.match_source === 'description') && <small>{task.description}</small>}
                  {taskSearch.trim() && task.match_source && (() => {
                    const excerpt = task.match_source === 'comment' ? task.matched_comment_snippet
                      : task.match_source === 'description' ? task.matched_description_snippet : task.matched_snippet;
                    if (!excerpt) return null;
                    const sourceLabels: Record<string, string> = { title: '标题', description: '说明', comment: '讨论', creator: '创建者', assignee: '负责人' };
                    const sourceLabel = sourceLabels[task.match_source] || '内容';
                    return <small className="project-task-search-match"><b>{uiText('命中', 'Hits')}{sourceLabel}</b>{excerpt}</small>;
                  })()}
                </button></td>
                <td><span className={`project-task-status status-${task.status}`}>{taskStatusLabel(task.status, uiText)}</span></td>
                <td><span className={`project-task-assignee${task.assignee_id ? '' : ' is-unassigned'}`}>{task.assignee_kind === 'agent' ? (agents.find((agent) => String(agent.id) === String(task.assignee_id))?.name || `Agent ${task.assignee_id}`) : (task.assignee_kind === 'team' || task.assignee_kind === 'squad') ? (projectTeams.find((team) => String(team.id) === String(task.assignee_id) || String(team.legacy_squad_id ?? '') === String(task.assignee_id))?.name || `团队 ${task.assignee_id}`) : task.assignee_kind === 'member' ? `成员 ${task.assignee_id}` : uiText('未指派', 'Unassigned')}</span></td>
                <td><span className={`project-task-priority priority-${task.priority >= 70 ? 'high' : task.priority < 30 ? 'low' : 'normal'}`}><Flag size={12} />{task.priority >= 70 ? uiText('高', 'High') : task.priority < 30 ? uiText('低', 'Low') : '普通'}</span></td>
                <td><span className="project-task-date">{task.due_date ? <><CalendarDays size={13} />{task.due_date}</> : '—'}</span></td>
                <td><span className="project-task-date">{task.updated_at ? new Date(task.updated_at).toLocaleDateString() : '—'}</span></td>
                <td><button type="button" className="project-task-arrow" aria-label={`打开任务 ${task.title}`} onClick={() => onSelectTask?.(task.id)}>↗</button></td>
              </tr>)}</tbody>
            </table></div>}
          {!taskLoading && taskTotal > 0 && <Pagination page={taskPage} pageCount={Math.max(1, Math.ceil(taskTotal / 10))} total={taskTotal} pageSize={10} onPageChange={setTaskPage} />}
        </section>
      )}

      {tab === 'members' && (
        <div id="project-panel-members" role="tabpanel" aria-labelledby="project-tab-members">
          <ProjectMembers projectId={projectId} workspaceId={project.workspace_id} projectName={project.name}
            onOwnershipChanged={fetchProjects}
            canManage={project.owner_id === currentUser?.id || currentUser?.role === 'admin'} />
        </div>
      )}

      {tab === 'resources' && (
        <section id="project-panel-resources" role="tabpanel" aria-labelledby="project-tab-resources"
                 className="project-resources-panel" style={{ display: 'grid', gap: 16 }}>
          <header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
            <div><h2 style={{ margin: 0, fontSize: 18 }}>{uiText('项目代码资源', 'Project code resources')}</h2>
              <p style={{ margin: '5px 0 0', color: 'var(--text-secondary)', fontSize: 12 }}>关联 Git 仓库，或将某台执行器上的本地目录绑定到项目。</p></div>
            <span className="chip">{projectResources.length} 个资源</span>
          </header>
          {resourceError && <div role="alert" className="alert alert-error">{resourceError}</div>}
          {projectResources.length ? <div className="project-resource-list">
            {[...projectResources].sort((left, right) => (left.position ?? 0) - (right.position ?? 0) || left.id - right.id).map((resource) => <article key={resource.id} data-testid={`project-resource-card-${resource.id}`} className="project-resource-card">
              <div className="project-resource-card-header">
                <div className="project-resource-heading"><strong style={{ display: 'block', fontSize: 14 }}>{resource.label?.trim() || (resource.type === 'local_directory' ? '本机目录' : 'Git 仓库')}</strong>
                  <span className="chip" style={{ marginTop: 6, display: 'inline-flex' }}>{uiText('顺序', 'Order')} {resource.position ?? 0}</span>
                </div>
                {(project.owner_id === currentUser?.id || currentUser?.role === 'admin') && <div className="project-resource-actions" role="group" aria-label={`${resource.label?.trim() || '代码资源'}操作`}>
                  <button type="button" className="btn btn-ghost btn-sm" disabled={resourceBusy} onClick={() => {
                    setEditingResourceDisplayId(resource.id); setResourceDisplayLabel(resource.label || '');
                    setResourceDisplayPosition(String(resource.position ?? 0)); setResourceError('');
                  }}>编辑名称与顺序</button>
                  {resource.type === 'github_repo' && <button type="button" className="btn btn-ghost btn-sm" disabled={resourceBusy} onClick={() => {
                    setResourceKind('github_repo'); setResourceUrl(resource.url || ''); setResourceRef(resource.ref || '');
                    setResourceBranchHint(resource.default_branch_hint || ''); setResourceLabel(resource.label || '');
                    setEditingRepoResourceId(resource.id); setEditingLocalResourceId(null); setResourceError('');
                  }}><Pencil size={13} />编辑 Git 仓库</button>}
                  {resource.type === 'local_directory' && <button type="button" className="btn btn-ghost btn-sm" disabled={resourceBusy || !resource.url} onClick={() => {
                    setResourceKind('local_directory'); setResourceLocalPath(resource.url); setResourceExecutorId(resource.executor_id || '');
                    setResourceExecutionMode(resource.execution_mode === 'worktree' ? 'worktree' : 'in_place');
                    setEditingLocalResourceId(resource.id); setEditingRepoResourceId(null); setResourceError('');
                  }}><Pencil size={13} />编辑本机目录</button>}
                  <button type="button" className="btn btn-ghost btn-sm" disabled={resourceBusy} onClick={() => void removeProjectResource(resource.id)}>{uiText('移除', 'Remove')}</button>
                </div>}
              </div>
              <div className="project-resource-details">
                {resource.type === 'local_directory' ? <>
                  <code className="project-resource-url">{resource.url || (resource.path_configured ? '目录路径仅项目拥有者可见' : '未配置路径')}</code>
                  <div className="project-resource-meta">
                    <span>执行器 · {executors.find((item) => item.id === resource.executor_id)?.name || resource.executor_id || '未知'}</span>
                    <span>模式 · {resource.execution_mode === 'worktree' ? '并行 worktree' : '原地执行'}</span>
                  </div>
                </> : <>
                  <a className="project-resource-url" href={resource.url} target="_blank" rel="noreferrer" title={resource.url}>{resource.url}</a>
                  <div className="project-resource-meta">
                    <span>执行 ref · {resource.ref || '运行时默认'}</span>
                    {resource.default_branch_hint && <span>默认分支提示 · {resource.default_branch_hint}</span>}
                  </div>
                </>}
              </div>
              {editingResourceDisplayId === resource.id && <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 120px auto', gap: 8, alignItems: 'end', marginTop: 12 }}>
                <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>资源名称<input className="input" aria-label="资源名称" value={resourceDisplayLabel} onChange={(event) => setResourceDisplayLabel(event.target.value)} /></label>
                <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>显示顺序<input className="input" aria-label="显示顺序" type="number" min="0" step="1" value={resourceDisplayPosition} onChange={(event) => setResourceDisplayPosition(event.target.value)} /></label>
                <button type="button" className="btn btn-primary btn-sm" disabled={resourceBusy} onClick={() => void saveResourceDisplay(resource.id)}>保存资源显示设置</button>
              </div>}
            </article>)}
          </div> : <div style={{ border: '1px dashed var(--border)', borderRadius: 12, padding: '28px 18px', textAlign: 'center', color: 'var(--text-secondary)' }}>
            <div style={{ fontSize: 14, fontWeight: 600 }}>项目还没有代码资源</div>
            <p style={{ fontSize: 12, margin: '6px 0 0' }}>添加仓库，或绑定某台执行器能访问的本地目录。</p>
          </div>}
          {(project.owner_id === currentUser?.id || currentUser?.role === 'admin') && <form onSubmit={(event) => { event.preventDefault(); void addProjectResource(); }} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10, alignItems: 'end', padding: 16, border: '1px solid var(--border)', borderRadius: 12, background: 'var(--bg-card, var(--surface))' }}>
            <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>资源类型<select aria-label="项目资源类型" className="input" value={resourceKind} onChange={(event) => { setResourceKind(event.target.value as 'github_repo' | 'local_directory'); setEditingLocalResourceId(null); setEditingRepoResourceId(null); }}><option value="github_repo">Git 仓库</option><option value="local_directory">本机目录</option></select></label>
            {resourceKind === 'github_repo' ? <>
            <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>{uiText('资源显示名称', 'Display name')}<input className="input" aria-label={uiText('资源显示名称', 'Display name')} placeholder="可选，例如：前端应用" value={resourceLabel} onChange={(event) => setResourceLabel(event.target.value)} /></label>
            <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>仓库 URL<input className="input" aria-label="项目仓库 URL" placeholder="https://github.com/org/repo.git" value={resourceUrl} onChange={(event) => setResourceUrl(event.target.value)} /></label>
            <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>固定 ref<input className="input" aria-label="仓库 ref" placeholder={uiText('可留空', 'Optional')} value={resourceRef} onChange={(event) => setResourceRef(event.target.value)} /></label>
            <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>{uiText('默认分支提示', 'Default branch hint')}<input className="input" aria-label={uiText('默认分支提示', 'Default branch hint')} placeholder={uiText('可留空', 'Optional')} value={resourceBranchHint} onChange={(event) => setResourceBranchHint(event.target.value)} /></label>
            </> : <>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>{uiText('资源显示名称', 'Display name')}<input className="input" aria-label={uiText('资源显示名称', 'Display name')} placeholder="可选，例如：开发目录" value={resourceLabel} onChange={(event) => setResourceLabel(event.target.value)} /></label>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>执行器<select aria-label="本地目录执行器" className="input" disabled={editingLocalResourceId !== null} value={resourceExecutorId} onChange={(event) => setResourceExecutorId(event.target.value)}><option value="">选择在线执行器</option>{localDirectoryExecutors.map((executor) => <option key={executor.id} value={executor.id}>{executor.name}</option>)}</select></label>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>执行器上的绝对路径<input className="input" aria-label="执行器本地目录" placeholder="/home/user/project" value={resourceLocalPath} onChange={(event) => setResourceLocalPath(event.target.value)} /></label>
              <label style={{ display: 'grid', gap: 5, fontSize: 12 }}>执行方式<select aria-label="本地目录执行方式" className="input" value={resourceExecutionMode} onChange={(event) => setResourceExecutionMode(event.target.value as 'in_place' | 'worktree')}><option value="in_place">原地执行（串行修改源目录）</option><option value="worktree" disabled={!selectedExecutorSupportsWorktree}>隔离 worktree（并行执行）</option></select></label>
            </>}
            {resourceKind === 'local_directory' && editingLocalResourceId !== null && <div style={{ gridColumn: '1 / -1', color: 'var(--text-secondary)', fontSize: 12 }}>本机目录绑定的执行器不可直接更换；需要换机时，请移除资源后重新绑定。</div>}
            <button type="submit" className="btn btn-primary" disabled={resourceBusy || (resourceKind === 'github_repo' ? !resourceUrl.trim() : !resourceExecutorId || !resourceLocalPath.trim() || (resourceExecutionMode === 'worktree' && !selectedExecutorSupportsWorktree))}>{resourceBusy ? uiText('保存中…', 'Saving…') : resourceKind === 'github_repo' ? editingRepoResourceId !== null ? '保存仓库' : uiText('关联仓库', 'Linked repository') : editingLocalResourceId ? '保存本机目录' : '绑定本机目录'}</button>
            {resourceKind === 'local_directory' && resourceExecutionMode === 'worktree' && !selectedExecutorSupportsWorktree && <div role="status" style={{ gridColumn: '1 / -1', color: 'var(--amber)', fontSize: 12 }}>所选执行器尚未声明 worktree 能力。升级并重新连接执行器后才能启用隔离模式。</div>}
          </form>}
          {project.owner_id === currentUser?.id && <div style={{ borderLeft: '3px solid var(--amber, #d99b32)', padding: '8px 12px', color: 'var(--text-secondary)', fontSize: 12, background: 'var(--bg-subtle, transparent)' }}>
            {resourceExecutionMode === 'in_place' ? '原地模式会让 Agent 直接读写所选目录，不会自动切换分支、暂存或清理文件。' : '隔离 worktree 会把当前 Git 状态复制到任务分支，Agent 不会直接改动源目录；未提交与未跟踪内容会一并带入。'}路径由目标执行器验证；网页服务器不会访问该路径。{localDirectoryExecutors.length === 0 && <span> 当前没有在线且支持任务执行的执行器。</span>}
          </div>}
        </section>
      )}

      {tab === 'memory' && project?.memory_space && (
        <div id="project-panel-memory" role="tabpanel" aria-labelledby="project-tab-memory">
          <a className="btn btn-primary" href={`/knowledge?scope=spaces&project=${projectId}`}>打开项目知识空间</a>
        </div>
      )}

      <div id="project-panel-chat" role="tabpanel" aria-labelledby="project-tab-chat"
           hidden={tab !== 'chat'} style={{ flex: 1, minHeight: 0, ...(tab === 'chat' ? { display: 'flex', flexDirection: 'column' as const } : {}) }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>对话对象<select aria-label="项目对话 Agent" className="input" value={chatAgent?.id || ''} onChange={(event) => setChatAgentId(event.target.value)}><option value="">{uiText('选择 Agent', 'Select agent')}</option>{agents.filter((agent) => !['archived', 'disabled'].includes(agent.status)).map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}</select></label>
          {chatAgent ? (
            <ChatWindow
              key={chatScope}
              agentId={chatAgent.id}
              agentName={chatAgent.name}
              messages={chatMessages}
              loading={chatLoading}
              error={chatError}
              onSend={sendChatMessage}
              onStop={stopProjectChatRun}
              readOnly={chatArchived}
              agent={chatAgent}
              onRetry={() => setChatError(null)}
              extraHeader={
                <span style={{ fontSize: 11, color: 'var(--text-dim)', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <MessageSquare size={12} /> 项目对话 · 会话仅自己可见 · {chatAgent.name}
                </span>
              }
            />
          ) : (
            <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-dim)' }}>
              <MessageSquare size={48} style={{ marginBottom: 16, opacity: 0.3 }} />
              <p style={{ fontSize: 14, margin: '0 0 8px' }}>选择 Agent 开始项目对话</p>
              <p style={{ fontSize: 12, margin: 0 }}>可直接使用有权调用的 Agent，无需先绑定项目。</p>
            </div>
          )}
      </div>

      {tab === 'agent' && (
        <div id="project-panel-agent" role="tabpanel" aria-labelledby="project-tab-agent" style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 700 }}>
          {boundAgent ? (<>
            {/* Agent 基本信息 */}
            <div style={panel}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <Bot size={20} color="var(--color-primary)" />
                  <div>
                    <div style={{ fontSize: 16, fontWeight: 600, color: 'var(--color-text)' }}>{boundAgent.name}</div>
                    <div style={{ fontSize: 11, fontFamily: 'var(--font-mono)', color: 'var(--text-dim)', marginTop: 2 }}>
                      {boundAgent.model_name} · {boundAgent.runtime} · Token 日上限  {(boundAgent.token_hard_limit || 0).toLocaleString()}
                    </div>
                  </div>
                </div>
                <button onClick={() => { if (onNavigateAgent) onNavigateAgent(boundAgent); }} style={{ padding: '6px 14px', fontSize: 11, background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <ExternalLink size={12} /> 查看详情
                </button>
              </div>
              {boundAgent.description && <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 10 }}>
                {boundAgent.description}
              </div>}
              {/* 角色标签 */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 10 }}>
                {boundAgent.role_def && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span style={{ fontSize: 11, color: 'var(--text-dim)', minWidth: 50 }}>👥 角色</span>
                    <span style={tag}>{boundAgent.role_def.slice(0, 80)}{boundAgent.role_def.length > 80 ? '...' : ''}</span>
                  </div>
                )}
                {boundAgent.system_prompt && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span style={{ fontSize: 11, color: 'var(--text-dim)', minWidth: 50 }}>🔧 工具</span>
                    <span style={tag}>系统 Prompt 已配置 ({boundAgent.system_prompt.length} 字符)</span>
                  </div>
                )}
              </div>
            </div>

            {/* 消耗监控 */}
            <div style={panel}>
              <h3 style={sectionTitle}>💰 本项目消耗（最近 60 分钟）</h3>
              {breakdown ? (<>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 12 }}>
                  <div><span style={metricLabel}>{uiText('总消耗', 'Total usage')}</span><span style={metricVal}>{breakdown.total_tokens?.toLocaleString()} tokens</span></div>
                  <div><span style={metricLabel}>平均/min</span><span style={metricVal}>{breakdown.avg_tokens_per_min?.toLocaleString()}</span></div>
                </div>

                {/* 主 Agent 柱状图 */}
                {breakdown.agents?.map((ag: any, i: number) => (
                  <div key={i} style={{ marginBottom: 10 }}>
                    <div onClick={() => toggleExpand('agent-' + ag.entity_id)} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 12px', background: 'var(--bg-input)', borderRadius: 6, cursor: 'pointer', border: '1px solid var(--color-border)' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <Bot size={14} color="#5cb878" />
                        <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text)' }}>{ag.name}</span>
                        <span style={{ fontSize: 11, fontFamily: 'var(--font-mono)', color: '#5cb878' }}>{ag.total_tokens?.toLocaleString()} tokens</span>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11, color: 'var(--text-dim)' }}>
                        {expanded.has('agent-' + ag.entity_id) ? <><ChevronDown size={14} /> {uiText('收起', 'Collapse')}</> : <><ChevronRight size={14} /> {uiText('展开', 'Expand')}</>}
                      </div>
                    </div>
                    {expanded.has('agent-' + ag.entity_id) && ag.buckets?.length > 0 && (
                      <div style={{ marginTop: 8, height: 160 }}>
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={ag.buckets.map((b: any) => ({ time: new Date(b.ts * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }), tokens: b.tokens }))}>
                            <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#888' }} />
                            <YAxis tick={{ fontSize: 10, fill: '#888' }} />
                            <Tooltip contentStyle={{ background: '#ffffff', border: '1px solid #d2cec3', borderRadius: 8, fontSize: 12, color: '#141311' }} />
                            <Bar dataKey="tokens" fill="#5cb878" radius={[3, 3, 0, 0]} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </div>
                ))}

                {/* 子 Agent 消耗 */}
                {breakdown.agents?.length > 1 && (
                  <div style={{ borderTop: '1px solid var(--color-border)', paddingTop: 12, marginTop: 8 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-dim)', marginBottom: 8 }}>🤖 其他 Agent 消耗（本项目内）</div>
                    {breakdown.agents.filter((ag: any) => ag.entity_id !== boundAgent.id).map((ag: any) => (
                      <div key={ag.entity_id} style={{ marginBottom: 8 }}>
                        <div onClick={() => toggleExpand('subagent-' + ag.entity_id)} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '8px 12px', background: 'var(--bg-input)', borderRadius: 6, cursor: 'pointer', border: '1px solid var(--color-border)' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            <Bot size={14} color="#f59e0b" />
                            <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-text)' }}>{ag.name}</span>
                            <span style={{ fontSize: 11, fontFamily: 'var(--font-mono)', color: '#f59e0b' }}>{ag.total_tokens?.toLocaleString()} tokens</span>
                          </div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 11, color: 'var(--text-dim)' }}>
                            {expanded.has('subagent-' + ag.entity_id) ? <><ChevronDown size={14} /> {uiText('收起', 'Collapse')}</> : <><ChevronRight size={14} /> {uiText('展开', 'Expand')}</>}
                          </div>
                        </div>
                        {expanded.has('subagent-' + ag.entity_id) && ag.buckets?.length > 0 && (
                          <div style={{ marginTop: 8, height: 140 }}>
                            <ResponsiveContainer width="100%" height="100%">
                              <BarChart data={ag.buckets.map((b: any) => ({ time: new Date(b.ts * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }), tokens: b.tokens }))}>
                                <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#888' }} />
                                <YAxis tick={{ fontSize: 10, fill: '#888' }} />
                                <Tooltip contentStyle={{ background: '#ffffff', border: '1px solid #d2cec3', borderRadius: 8, fontSize: 12, color: '#141311' }} />
                                <Bar dataKey="tokens" fill="#f59e0b" radius={[3, 3, 0, 0]} />
                              </BarChart>
                            </ResponsiveContainer>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </>) : (
                <div style={{ textAlign: 'center', padding: 20, color: 'var(--text-dim)', fontSize: 12 }}>{uiText('暂无消耗数据', 'No usage data')}</div>
              )}
            </div>

            {/* 会话记录 */}
            <div style={panel}>
              <h3 style={sectionTitle}>{uiText('📜 本项目会话记录（', '📜 Project sessions (')}{sessions.length} {uiText('条）', ' records)')}</h3>
              {sessions.length > 0 ? (
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                  <thead><tr style={{ borderBottom: '1px solid var(--color-border)' }}>
                    <th style={th}>{uiText('时间', 'Time')}</th><th style={th}>{uiText('模型', 'Model')}</th><th style={{ ...th, textAlign: 'right' }}>Token</th><th style={th}>{uiText('状态', 'Status')}</th>
                  </tr></thead>
                  <tbody>
                    {sessions.slice(0, sessPage * 20).map((s: any, i: number) => (
                      <tr key={i} style={{ borderBottom: '1px solid var(--color-border)' }}>
                        <td style={td}>{s.timestamp?.slice(5, 19) || '-'}</td>
                        <td style={{ ...td, fontFamily: 'var(--font-mono)' }}>{s.model_name}</td>
                        <td style={{ ...td, fontFamily: 'var(--font-mono)', textAlign: 'right' }}>{s.total_tokens?.toLocaleString()}</td>
                        <td style={td}><span style={{ padding: '2px 6px', borderRadius: 3, fontSize: 9, background: s.status === 'success' ? 'rgba(92,184,120,0.15)' : 'rgba(220,38,38,0.15)', color: s.status === 'success' ? '#5cb878' : '#dc2626' }}>{s.status === 'success' ? 'OK' : 'ERR'}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div style={{ textAlign: 'center', padding: 20, color: 'var(--text-dim)', fontSize: 12 }}>暂无会话记录</div>
              )}
              {sessions.length > sessPage * 20 && (
                <div style={{ textAlign: 'center', marginTop: 10 }}>
                  <button onClick={() => setSessPage(p => p + 1)} style={{ padding: '6px 16px', fontSize: 11, background: 'var(--bg-input)', color: 'var(--text-secondary)', border: '1px solid var(--color-border)', borderRadius: 4, cursor: 'pointer' }}>
                    加载更多（{sessions.length - sessPage * 20} 条剩余）
                  </button>
                </div>
              )}
            </div>
          </>) : (
            <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-dim)' }}>
              <Bot size={48} style={{ marginBottom: 16, opacity: 0.3 }} />
              <p style={{ fontSize: 14, margin: '0 0 8px' }}>项目未绑定 Agent</p>
              <p style={{ fontSize: 12, margin: 0 }}>Agent 在创建项目时选择，不可在此更改</p>
            </div>
          )}
        </div>
      )}

      {tab === 'orchestration' && (
        <div id="project-panel-orchestration" role="tabpanel" aria-labelledby="project-tab-orchestration" style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 900 }}>
          {project.owner_id === currentUser?.id && <DeliveryPanel key={projectId} projectId={projectId} />}
          <section style={{ ...panel, display: 'grid', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
              <div>
                <h3 style={{ ...sectionTitle, margin: 0 }}><Network size={15} color="#a855f7" style={{ marginRight: 7 }} />{uiText('项目场景', 'Project scenarios')}</h3>
                <div style={{ color: 'var(--text-dim)', fontSize: 12, marginTop: 5 }}>场景只在你明确运行时启动；每次运行记录到当前项目和工作区。</div>
              </div>
              {projectSceneId != null && sceneOptions.some((scene) => Number(scene.id) === projectSceneId) && (
                <a href={`/orchestration/${projectSceneId}/edit`} style={{ fontSize: 12, color: 'var(--color-primary)', textDecoration: 'none', display: 'inline-flex', gap: 5, alignItems: 'center' }}>
                  <ExternalLink size={13} /> 打开场景
                </a>
              )}
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'end', flexWrap: 'wrap' }}>
              <label style={{ display: 'grid', gap: 5, flex: '1 1 280px', fontSize: 12, color: 'var(--text-secondary)' }}>
                关联场景
                <select aria-label="项目关联场景" className="input" value={projectSceneId ?? ''}
                  disabled={!isProjectManager || sceneBusy}
                  onChange={(event) => setProjectSceneId(event.target.value ? Number(event.target.value) : null)}>
                  <option value="">不关联场景</option>
                  {sceneOptions.map((scene) => <option key={scene.id} value={scene.id}>{scene.name}{scene.visibility === 'public' ? ' · 公开' : ''}</option>)}
                </select>
              </label>
              {isProjectManager && <button type="button" className="btn btn-primary btn-sm" onClick={() => void saveProjectScene()} disabled={sceneBusy}>
                {sceneBusy ? uiText('处理中…', 'Processing…') : uiText('保存场景关联', 'Save scenario link')}
              </button>}
            </div>
            {!isProjectManager && <div style={{ fontSize: 12, color: 'var(--text-dim)' }}>只有项目拥有者或管理员可以更改场景关联。</div>}
          </section>

          {projectSceneId != null && <>
            <section style={{ ...panel, display: 'grid', gap: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <div>
                  <h3 style={{ ...sectionTitle, marginBottom: 4 }}>{sceneOptions.find((scene) => Number(scene.id) === projectSceneId)?.name || orchInfo?.name || '已关联场景'}</h3>
                  <div style={{ color: 'var(--text-dim)', fontSize: 11 }}>运行以当前用户和项目成员权限执行，不会借用 Agent 所有者权限。</div>
                </div>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => void invokeProjectScene()} disabled={sceneBusy || !sceneCanUseProject}>
                  {sceneBusy ? '运行中…' : '运行场景'}
                </button>
              </div>
              <label style={{ display: 'grid', gap: 5, fontSize: 12, color: 'var(--text-secondary)' }}>
                场景输入 JSON
                <textarea aria-label="场景输入 JSON" className="input" rows={5} value={sceneInput} onChange={(event) => setSceneInput(event.target.value)}
                  disabled={!sceneCanUseProject || sceneBusy} style={{ fontFamily: 'var(--font-mono)', resize: 'vertical' }} />
              </label>
              {!sceneCanUseProject && <div role="status" style={{ color: 'var(--text-dim)', fontSize: 12 }}>当前账号只有项目查看权限，不能启动项目场景。</div>}
              {sceneRun && <div aria-live="polite" style={{ border: '1px solid var(--color-border)', borderRadius: 8, padding: 12, background: 'var(--bg-subtle, transparent)' }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8, fontSize: 12 }}>
                  <strong>最近运行</strong><span style={tag}>{SCENE_RUN_LABELS[sceneRun.status] || sceneRun.status || '状态未知'}</span><span style={{ color: 'var(--text-dim)' }}>{uiText('运行 #', 'Run #')}{sceneRun.run_id ?? sceneRun.id ?? '—'}</span>
                </div>
                <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 12, color: 'var(--color-text)' }}>
                  {sceneRun.output != null
                    ? <ReadableContent content={typeof sceneRun.output === 'string' ? sceneRun.output : JSON.stringify(sceneRun.output, null, 2)} />
                    : sceneRun.error || (sceneRun.status === 'queued'
                      ? '场景已排队，正在等待调度。'
                      : sceneRun.status === 'running' ? '场景正在执行，完成后会显示结果。' : '本次运行没有返回文本结果。')}
                </div>
              </div>}
            </section>
            <section style={panel}>
              <h3 style={sectionTitle}>{uiText('最近运行记录', 'Recent runs')}</h3>
              {sceneRuns.length ? <div style={{ display: 'grid', gap: 8 }}>
                {sceneRuns.map((run) => <div key={run.run_id ?? run.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', borderBottom: '1px solid var(--color-border)', padding: '7px 0', fontSize: 12 }}>
                  <span>{uiText('运行 #', 'Run #')}{run.run_id ?? run.id}</span><span style={tag}>{SCENE_RUN_LABELS[run.status] || run.status || '状态未知'}</span><span style={{ color: 'var(--text-dim)' }}>{run.started_at || run.created_at || ''}</span>
                </div>)}
              </div> : <div style={{ color: 'var(--text-dim)', fontSize: 12 }}>此场景暂无当前账号可见的运行记录。</div>}
            </section>
          </>}
          {sceneError && <div role="alert" style={{ color: 'var(--color-danger, #dc2626)', fontSize: 12 }}>{sceneError}</div>}
        </div>
      )}

      {tab === 'monitor' && (
        <div id="project-panel-monitor" role="tabpanel" aria-labelledby="project-tab-monitor" style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 700 }}>
          <EntityBreakdownPanel entityType="project" entityId={projectId} entityName={project?.name || '项目'} />
        </div>
      )}

      {tab === 'history' && (
        <div id="project-panel-history" role="tabpanel" aria-labelledby="project-tab-history" style={{ color: 'var(--color-text-dim)', fontSize: 13, padding: 20, textAlign: 'center' }}>
          执行历史将在 Agent 运行后自动记录
        </div>
      )}
    </div>
  );
}

// Agent tab styles
const panel: React.CSSProperties = { background: 'var(--bg-surface, #ffffff)', borderRadius: 12, padding: 16, border: '1px solid var(--border-default, #d2cec3)' };
const sectionTitle: React.CSSProperties = { fontSize: 13, fontWeight: 600, margin: '0 0 12px 0', color: 'var(--color-text)' };
const metricLabel: React.CSSProperties = { fontSize: 10, color: 'var(--text-dim)', display: 'block', marginBottom: 2 };
const metricVal: React.CSSProperties = { fontSize: 18, fontFamily: 'var(--font-mono)', fontWeight: 600, color: 'var(--color-text)', display: 'block' };
const tag: React.CSSProperties = { fontSize: 10, padding: '3px 8px', borderRadius: 3, background: 'var(--bg-input)', color: 'var(--text-secondary)', border: '1px solid var(--color-border)' };
const th: React.CSSProperties = { padding: '6px 8px', textAlign: 'left', color: 'var(--text-dim)', fontWeight: 500, fontSize: 10 };
const td: React.CSSProperties = { padding: '4px 8px', fontSize: 11, color: 'var(--text-secondary)' };
