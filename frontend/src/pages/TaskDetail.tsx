import { useTaskLabels } from '../components/task/useTaskLabels';
import { useTranslation } from '../language';
import { useAtMenu, type AtItem } from '../components/AtMenu';
import { useAtSources } from '../components/useAtSources';
import ReadableContent from '../components/ui/ReadableContent';
import ExpandableText from '../components/ui/ExpandableText';
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, BarChart3, Bell, BellOff, CalendarDays, Check, CheckCircle2, ChevronDown, CircleDot, Clock3, Coins, ExternalLink, Flag, History, Pin, RefreshCw, Reply, SlidersHorizontal, UserRound, X } from 'lucide-react';
import { TASK_STATUSES, taskIdentifier, type TaskStatus } from '../stores/collab';
import { taskStatusAllowsDispatch, taskStatusLabel, useTaskStatusCatalog } from '../stores/taskStatusCatalog';
import { useAgents } from '../stores/agents';
import { useAuth } from '../stores/auth';
import Pagination from '../components/ui/Pagination';
import ExecutionToolCalls, { type ExecutionToolCall } from '../components/ExecutionToolCalls';
import ConfirmDialog from '../components/ConfirmDialog';
import TaskMetadataPanel from '../components/task/TaskMetadataPanel';
import CommentReactions, { type CommentReactionGroup } from '../components/task/CommentReactions';
import TaskReactions from '../components/task/TaskReactions';
import TaskAttachments from '../components/task/TaskAttachments';
import RunGanttModal from '../components/task/RunGanttModal';
import TaskUsageModal from '../components/task/TaskUsageModal';
import TaskPrSection from '../components/task/TaskPrSection';
import TaskDiscussionMinimap from '../components/task/TaskDiscussionMinimap';
import TaskAiAssistantFab from '../components/task/TaskAiAssistantFab';
import TraceExplorer from '../components/TraceExplorer';
import { invalidateCache } from '../utils/requestDedup';

type TaskSubscriber = { user_id: string; source?: string; subscriber_type?: string };
type Task = {
  id: number; number?: number; identifier?: string; title: string; description?: string; project_id?: number | null; team_id?: string | null; status: TaskStatus; revision?: number; archived_at?: string | null;
  triage_state?: string; assignee_kind?: string | null; assignee_id?: string | null; priority?: number;
  priority_level?: 'urgent' | 'high' | 'medium' | 'low' | 'none';
  start_date?: string | null; due_date?: string | null; creator_id?: string; parent_id?: number | null; stage?: number | null; evidence?: { label?: string; ref?: string }[];
  metadata_scope_manageable?: boolean;
  labels?: { id: number; name: string; color: string; description?: string }[];
  properties?: { definition: { id: number; name: string; type: string; description?: string; config?: Record<string, any>; archived?: boolean }; value: unknown }[];
  source_context?: SourceContextDetail | null;
  pinned?: boolean;
  subscribed?: boolean;
  subscribers?: TaskSubscriber[];
  pull_requests_count?: number;
  created_at?: string | null; updated_at?: string | null;
};
type SourceContextDetail = {
  can_retry: boolean;
  display_state: 'unchanged' | 'changed' | 'deleted' | 'unavailable';
  source_task_state: string;
  comment_thread_state: string;
  attachment_copies?: Record<string, string>;
  snapshot: {
    source_task: { id: number; title: string; description?: string; attachments?: { id: string; filename: string }[] };
    anchor_comment_id: number;
    comment_thread: { id: number; parent_id?: number | null; author_kind: string; author_id: string; body: string; deleted?: boolean; attachments?: { id: string; filename: string; size_bytes: number }[] }[];
  };
  change_reasons: string[];
  change_details: {
    changed_comments: { id: number; captured_body: string; current_body: string; deleted: boolean; captured_attachments?: { id: string; filename: string; size_bytes: number }[]; current_attachments?: { id: string; filename: string; size_bytes: number }[] }[];
    added_comments: { id: number; body: string }[];
    removed_comment_ids: number[];
  };
  current_source_task?: { id: number; title: string; description?: string } | null;
  can_open_source: boolean;
};
type ChildStageCounts = { total: number; done: number; cancelled: number; open: number };
type ChildStages = { mode: 'implicit' | 'explicit'; total_visible: number; items: (ChildStageCounts & { stage: number })[]; ungrouped: ChildStageCounts };
type ChildGroup = { label: string; stage: number | null; counts?: ChildStageCounts; tasks: Task[] };
type Run = {
  id: number; run_id?: string; agent_id?: number | null; conversation_id?: number | null; status?: string; summary?: string;
  trigger_comment_ids?: number[];
  evidence?: { label?: string; ref?: string }[]; started_at?: string | null; finished_at?: string | null; cancel_requested_at?: string | null; created_at?: string | null;
  usage_input_tokens?: number | null; usage_output_tokens?: number | null; usage_cache_read_tokens?: number | null; usage_cache_write_tokens?: number | null; usage_cost_usd_ticks?: number | null; usage_provider?: string | null; usage_model?: string | null;
};
type CommentAttachment = { id: string; filename: string; content_type: string; size_bytes: number; download_url: string };
type Comment = { id: number; parent_id?: number | null; author_kind: 'member' | 'agent' | 'system'; author_id: string; body: string; revision?: number; deleted_at?: string | null; resolved?: boolean; resolved_at?: string | null; resolved_by?: string | null; agent_mentions?: number[] | null; attachments?: CommentAttachment[]; reactions?: CommentReactionGroup[]; created_at?: string | null };
type QuickAction = { id: number; name: string; prompt: string; target_agent_id: number; target_agent_name: string; visibility: 'private' | 'public'; usage_count: number };
type QuickActionPreview = { action: { id: number; name: string }; prompt: string; target_agent: { id: number; name: string } };
type CommentPreview = { agents: { agent_id: number; name: string; trigger: string; would_queue: boolean; queue_action?: 'queue' | 'coalesce' }[]; blocked?: { agent_id: number; status: string; reason: string }[]; reason: string; reopens_task: boolean; runtime_offline_policy: string; error?: boolean };
type RunMessage = { id: number; role: string; content: string; tool_calls?: ExecutionToolCall[]; created_at?: string | null };
type RunEvent = { id: number; sequence: number; type: string; data?: Record<string, unknown>; created_at?: string | null };
type TimelineEvent = {
  id: string;
  type: 'status' | 'comment' | 'run' | 'execution';
  occurred_at: string;
  actor?: { kind?: string | null; id?: string | null } | null;
  data: Record<string, unknown>;
};

const dateTime = (value?: string | null) => value ? new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) : '—';
const ALL_MENTION_MARKDOWN = '[@所有人](mention://all/all)';
const commentAttachmentDownloadUrl = (taskId: number, attachmentId: string) =>
  `/api/tasks/${taskId}/comment-attachments/${attachmentId}/download`;
const displayCommentBody = (body: string) => body.replace(/\[[^\]]+\]\(mention:\/\/all\/all\)/g, '@所有人')
  .replace(/\[([^\]]+)\]\(mention:\/\/member\/[^)]+\)/g, '$1');
const commentMemberMentions = (body: string) => Array.from(body.matchAll(/\[[^\]]+\]\(mention:\/\/member\/([^)]+)\)/g), (match) => {
  try { return decodeURIComponent(match[1]); } catch { return match[1]; }
});
const PRIORITY_LABEL: Record<NonNullable<Task['priority_level']>, string> = {
  urgent: '紧急', high: '高', medium: '中', low: '低', none: '无优先级',
};
const priorityLevel = (task?: Pick<Task, 'priority' | 'priority_level'> | null): NonNullable<Task['priority_level']> =>
  task?.priority_level || (task?.priority != null
    ? task.priority >= 70 ? 'high' : task.priority >= 30 ? 'medium' : 'low'
    : 'none');
const priorityLabel = (task?: Pick<Task, 'priority' | 'priority_level'> | null) => PRIORITY_LABEL[priorityLevel(task)];
const sourceContextStateLabel: Record<SourceContextDetail['display_state'], string> = {
  unchanged: '来源未变化', changed: '来源有变化', deleted: '来源已删除', unavailable: '当前来源不可见',
};
const sourceContextReasonLabel: Record<string, string> = {
  source_task_title: '来源任务标题已变化', source_task_description: '来源任务描述已变化',
  source_task_attachments: '来源任务附件已变化', comment_thread: '评论线程已变化',
  anchor_comment_deleted: '锚点评论已删除', source_task_deleted: '来源任务已删除',
};
const runLabels: Record<string, string> = { queued: '排队中', running: '运行中', succeeded: '成功', failed: '失败', cancelled: '已取消', success: '成功', error: '失败' };
const runTrigger = (run: Run) => run.run_id?.startsWith('retry-') ? '手动重试' : run.run_id?.startsWith('children-') ? '子任务汇总' : run.run_id?.startsWith('comment-replay-') ? '评论续办' : run.run_id?.startsWith('assignee-comment-') ? '负责人评论唤醒' : run.run_id?.startsWith('reply-') ? '回复唤醒' : run.run_id?.startsWith('mention-') ? '评论提及' : run.run_id?.startsWith('assign-') ? '手动指派' : '自动派发';
const runDuration = (run: Run) => {
  if (!run.started_at || !run.finished_at) return null;
  const seconds = Math.max(0, Math.floor((new Date(run.finished_at).getTime() - new Date(run.started_at).getTime()) / 1000));
  return seconds < 60 ? `${seconds} 秒` : `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
};
const timelineStatusLabel = (value: unknown) => {
  if (typeof value !== 'string') return '未知状态';
  return taskStatusLabel(value);
};
const timelineEventText = (event: Pick<TimelineEvent, 'type' | 'data'>) => {
  const data = event.data;
  if (event.type === 'status') return `状态：${timelineStatusLabel(data.from_status)} → ${timelineStatusLabel(data.to_status)}`;
  if (event.type === 'comment') return data.deleted_at ? '评论已删除' : displayCommentBody(String(data.body || ''));
  if (event.type === 'run') {
    const status = typeof data.status === 'string' ? (runLabels[data.status] || data.status) : '运行记录';
    return [status, typeof data.summary === 'string' ? data.summary : ''].filter(Boolean).join(' · ');
  }
  const eventType = typeof data.event_type === 'string' ? data.event_type : '执行输出';
  if (eventType === 'team_leader_evaluated') {
    const outcomes: Record<string, string> = { action: '已采取行动', no_action: '无需行动', failed: '评估失败' };
    return `领导者评估：${outcomes[String(data.outcome)] || '未知结论'} · ${String(data.reason || '')}`;
  }
  const text = [data.text, data.output, data.summary, data.name].find((value) => typeof value === 'string');
  return typeof text === 'string' ? text : eventType;
};

type TaskDetailProps = { taskId: number; onBack: () => void; onOpenTask?: (id: number) => void; onOpenProject?: (id: number) => void; onContinueChat?: (agentId: number) => void; onOpenConversation?: (id: number) => void };

export default function TaskDetail(props: TaskDetailProps) {
  const userId = useAuth((state) => state.currentUser?.id);
  return <TaskDetailContent key={`${userId}:${props.taskId}`} {...props} />;
}

function TaskDetailContent({ taskId, onBack, onOpenTask, onOpenProject, onContinueChat, onOpenConversation }: TaskDetailProps) {
  const uiText = useTranslation();
  const { priorityLabels } = useTaskLabels();
  const catalogStatuses = useTaskStatusCatalog((state) => state.statuses);
  const fetchStatusCatalog = useTaskStatusCatalog((state) => state.fetchStatuses);
  const statusKeys = useMemo(() => [...new Set([...TASK_STATUSES, ...catalogStatuses.map((status) => status.key)])], [catalogStatuses]);
  useEffect(() => { void fetchStatusCatalog(); }, [fetchStatusCatalog]);
  const { agents, fetchAgents } = useAgents();
  const currentUser = useAuth((s) => s.currentUser);
  const isAdmin = useAuth((s) => s.isAdmin);
  const [task, setTask] = useState<Task | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [availableTeams, setAvailableTeams] = useState<{ id: number; name: string; status?: string; leader_agent_id?: number | null; can_assign_tasks?: boolean }[]>([]);
  const [timelineEvents, setTimelineEvents] = useState<TimelineEvent[]>([]);
  const [timelineTotal, setTimelineTotal] = useState(0);
  const [timelineHasMore, setTimelineHasMore] = useState(false);
  const [timelineLoading, setTimelineLoading] = useState(true);
  const [timelineLoadingMore, setTimelineLoadingMore] = useState(false);
  const [timelineError, setTimelineError] = useState('');
  const [timelineReloadKey, setTimelineReloadKey] = useState(0);
  const [parentTask, setParentTask] = useState<Task | null>(null);
  const [projectName, setProjectName] = useState<string | null>(null);
  const [logOpen, setLogOpen] = useState(true);
  const [showPastRuns, setShowPastRuns] = useState(false);
  const [pastRunPage, setPastRunPage] = useState(1);
  const [expandedRunId, setExpandedRunId] = useState<number | null>(null);
  const [runMessages, setRunMessages] = useState<Record<number, RunMessage[]>>({});
  const [runEvents, setRunEvents] = useState<Record<number, RunEvent[]>>({});
  const [runMessageLoading, setRunMessageLoading] = useState<number | null>(null);
  const [children, setChildren] = useState<Task[]>([]);
  const [childTotal, setChildTotal] = useState(0);
  const [childStages, setChildStages] = useState<ChildStages | null>(null);
  const [childPage, setChildPage] = useState(1);
  const [comments, setComments] = useState<Comment[]>([]);
  const [commentTotal, setCommentTotal] = useState(0);
  const [commentPage, setCommentPage] = useState(1);
  const [commentDraft, setCommentDraft] = useState('');
  const [commentAttachments, setCommentAttachments] = useState<CommentAttachment[]>([]);
  const [commentAttachmentBusy, setCommentAttachmentBusy] = useState(false);
  const [replyTarget, setReplyTarget] = useState<Comment | null>(null);
  const [commentBusy, setCommentBusy] = useState(false);
  const [editingCommentId, setEditingCommentId] = useState<number | null>(null);
  const [sourceContextCommentId, setSourceContextCommentId] = useState<number | null>(null);
  const [editingCommentBody, setEditingCommentBody] = useState('');
  const [editingCommentMentions, setEditingCommentMentions] = useState<number[]>([]);
  const [commentPreview, setCommentPreview] = useState<CommentPreview | null>(null);
  const [commentPreviewLoading, setCommentPreviewLoading] = useState(false);
  const [quickActions, setQuickActions] = useState<QuickAction[]>([]);
  const [quickActionPreview, setQuickActionPreview] = useState<QuickActionPreview | null>(null);
  const [quickActionBusy, setQuickActionBusy] = useState(false);
  const [quickActionError, setQuickActionError] = useState('');
  const quickActionRunKey = useRef('');
  const commentKey = useRef(`${Date.now()}-${Math.random().toString(36).slice(2)}`);
  const commentInputRef = useRef<HTMLTextAreaElement | null>(null);
  const [teamRoster, setTeamRoster] = useState<{ ownerId: string; humans: string[]; agentIds: number[] } | null>(null);
  const [editingProperty, setEditingProperty] = useState<'status' | 'assignee' | 'priority' | 'start_date' | 'due_date' | null>(null);
  const [startDateDraft, setStartDateDraft] = useState('');
  const [dueDateDraft, setDueDateDraft] = useState('');
  const [childDraft, setChildDraft] = useState('');
  const [childStageDraft, setChildStageDraft] = useState('');
  const invalidateComments = () => invalidateCache(
    `/api/tasks/${taskId}/comments?limit=20&offset=${(commentPage - 1) * 20}`,
  );

  const uploadCommentFiles = async (files: FileList | null) => {
    if (!files?.length || commentAttachmentBusy) return;
    setCommentAttachmentBusy(true);
    setError('');
    try {
      for (const file of Array.from(files)) {
        const form = new FormData();
        form.append('file', file);
        const response = await fetch(`/api/tasks/${taskId}/comment-attachments`, { method: 'POST', body: form });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || `${file.name} 上传失败`);
        commentKey.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        setCommentAttachments((current) => [...current, data]);
      }
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : '评论附件上传失败');
    } finally {
      setCommentAttachmentBusy(false);
    }
  };

  const removeCommentAttachment = async (attachment: CommentAttachment) => {
    setCommentAttachmentBusy(true);
    setError('');
    try {
      const response = await fetch(`/api/tasks/${taskId}/comment-attachments/${attachment.id}`, { method: 'DELETE' });
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || '移除评论附件失败');
      }
      commentKey.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      setCommentAttachments((current) => current.filter((row) => row.id !== attachment.id));
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : '移除评论附件失败');
    } finally {
      setCommentAttachmentBusy(false);
    }
  };
  const [editingChildStageId, setEditingChildStageId] = useState<number | null>(null);
  const [editingChildStageDraft, setEditingChildStageDraft] = useState('');
  const [addingChild, setAddingChild] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [descriptionDraft, setDescriptionDraft] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revisionConflict, setRevisionConflict] = useState(false);
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [ganttOpen, setGanttOpen] = useState(false);
  const [usageOpen, setUsageOpen] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);
  const [hideSystemEvents, setHideSystemEvents] = useState(false);
  const [mobileInspectorOpen, setMobileInspectorOpen] = useState(false);

  const togglePin = async () => {
    if (!task || actionBusy) return;
    const nextPinned = !task.pinned;
    try {
      const response = await fetch(`/api/tasks/${taskId}/pin`, { method: nextPinned ? 'POST' : 'DELETE' });
      if (response.ok) {
        setTask((prev) => (prev ? { ...prev, pinned: nextPinned } : prev));
      }
    } catch { /* ignore */ }
  };

  const toggleSubscribe = async () => {
    if (!task || actionBusy) return;
    const nextSubscribed = !task.subscribed;
    try {
      const response = await fetch(`/api/tasks/${taskId}/${nextSubscribed ? 'subscribe' : 'unsubscribe'}`, { method: 'POST' });
      if (response.ok) {
        setTask((prev) => {
          if (!prev) return prev;
          const uid = currentUser?.id || '';
          const nextSubs = nextSubscribed
            ? [...(prev.subscribers || []).filter((s) => s.user_id !== uid), { user_id: uid, source: 'commenter', subscriber_type: 'member' }]
            : (prev.subscribers || []).filter((s) => s.user_id !== uid);
          return { ...prev, subscribed: nextSubscribed, subscribers: nextSubs };
        });
      }
    } catch { /* ignore */ }
  };

  const toggleResolveComment = async (comment: Comment) => {
    if (commentBusy) return;
    setCommentBusy(true);
    try {
      const nextResolved = !comment.resolved;
      const response = await fetch(`/api/tasks/${taskId}/comments/${comment.id}/resolve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ resolved: nextResolved }),
      });
      if (response.ok) {
        const data = await response.json().catch(() => ({}));
        setComments((prev) => prev.map((c) => (c.id === comment.id ? { ...c, ...(data.comment || {}), resolved: nextResolved } : c)));
      }
    } finally {
      setCommentBusy(false);
    }
  };

  const refreshRequest = useRef<AbortController | null>(null);
  const previousActiveRunIds = useRef<Set<number>>(new Set());
  const refresh = useCallback(async (silent = false) => {
    if (silent && refreshRequest.current) return;
    refreshRequest.current?.abort();
    const controller = new AbortController();
    refreshRequest.current = controller;
    const options = { signal: controller.signal };
    if (!silent) { setLoading(true); setError(''); }
    try {
      const [, runsResponse, commentsResponse, childrenResponse] = await Promise.all([
        fetch(`/api/tasks/${taskId}`, options).then(async response => {
          const data = await response.json();
          if (controller.signal.aborted) return data;
          if (response.status === 404 || response.status === 403) setTask(null);
          if (!response.ok) throw new Error(data.detail || '任务详情读取失败');
          setTask(data.task || null);
          setLoading(false);
          return data;
        }), fetch(`/api/tasks/${taskId}/runs`, options),
        fetch(`/api/tasks/${taskId}/comments?limit=20&offset=${(commentPage - 1) * 20}`, options),
        fetch(`/api/tasks/${taskId}/children?limit=20&offset=${(childPage - 1) * 20}`, options),
      ]);
      const runsData = await runsResponse.json();
      const commentsData = await commentsResponse.json();
      const childrenData = await childrenResponse.json();
      if (controller.signal.aborted) return;
      if (!runsResponse.ok) throw new Error(runsData.detail || '运行记录读取失败');
      if (!commentsResponse.ok) throw new Error(commentsData.detail || '评论读取失败');
      if (!childrenResponse.ok) throw new Error(childrenData.detail || '子任务读取失败');
      setRuns(runsData.runs || []);
      setChildren(childrenData.tasks || []);
      setChildTotal(childrenData.total || 0);
      setChildStages(childrenData.stages || null);
      setComments(commentsData.comments || []); setCommentTotal(commentsData.total || 0);
      if (!silent) setTimelineReloadKey((key) => key + 1);
    } catch (e: any) { if (!controller.signal.aborted) setError(e.message || '任务详情读取失败'); }
    finally { if (controller === refreshRequest.current) { refreshRequest.current = null; setLoading(false); } }
  }, [taskId, commentPage, childPage]);

  useEffect(() => {
    void refresh();
    return () => { refreshRequest.current?.abort(); refreshRequest.current = null; };
  }, [refresh]);
  useEffect(() => {
    let pending: number | undefined;
    const onSync = (event: Event) => {
      const type = (event as CustomEvent<{ type?: string }>).detail?.type;
      if (type !== 'task:updated' && type !== 'run:updated' && type !== 'resync') return;
      if (pending !== undefined) return;
      pending = window.setTimeout(() => {
        pending = undefined;
        void refresh(true);
        setTimelineReloadKey((key) => key + 1);
      }, 600);
    };
    window.addEventListener('agentflow:web-sync', onSync);
    return () => { window.clearTimeout(pending); window.removeEventListener('agentflow:web-sync', onSync); };
  }, [refresh]);
  useEffect(() => {
    const controller = new AbortController();
    setQuickActions([]); setQuickActionPreview(null); setQuickActionError('');
    fetch(`/api/tasks/${taskId}/quick-actions`, { signal: controller.signal })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || '快捷操作读取失败');
        if (!controller.signal.aborted) setQuickActions(Array.isArray(data) ? data : []);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setQuickActionError(error instanceof Error ? error.message : '快捷操作读取失败');
      });
    return () => controller.abort();
  }, [taskId]);
  useEffect(() => {
    const controller = new AbortController();
    setTimelineLoading(true);
    setTimelineError('');
    fetch(`/api/tasks/${taskId}/timeline?limit=50&offset=0`, { signal: controller.signal })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || '活动时间线读取失败');
        if (controller.signal.aborted) return;
        const firstPage = (data.events || []) as TimelineEvent[];
        setTimelineEvents((current) => {
          const firstIds = new Set(firstPage.map((event) => event.id));
          const loadedTail = current.slice(50).filter((event) => !firstIds.has(event.id));
          return [...firstPage, ...loadedTail];
        });
        setTimelineTotal(Number(data.total) || 0);
        setTimelineHasMore(Boolean(data.has_more));
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setTimelineError(error instanceof Error ? error.message : '活动时间线读取失败');
      })
      .finally(() => { if (!controller.signal.aborted) setTimelineLoading(false); });
    return () => controller.abort();
  }, [taskId, timelineReloadKey]);
  useEffect(() => { setChildPage(1); setCommentPage(1); }, [taskId]);
  useEffect(() => { if (!agents.length) void fetchAgents(); }, [agents.length, fetchAgents]);
  useEffect(() => {
    let cancelled = false;
    fetch('/api/teams').then((response) => response.ok ? response.json() : null)
      .then((data) => {
        if (!cancelled) setAvailableTeams((data?.teams || []).filter((team: any) =>
          team.status === 'active' && team.leader_agent_id && team.can_assign_tasks === true));
      })
      .catch(() => { if (!cancelled) setAvailableTeams([]); });
    return () => { cancelled = true; };
  }, [taskId]);
  const hasActiveRuns = runs.some((run) => run.status === 'queued' || run.status === 'running');
  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setInterval(() => { if (!document.hidden) void refresh(true); }, 2000);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns, refresh]);
  useEffect(() => {
    if (!task?.parent_id) { setParentTask(null); return; }
    let cancelled = false;
    fetch(`/api/tasks/${task.parent_id}`).then((response) => response.ok ? response.json() : null)
      .then((data) => { if (!cancelled) setParentTask(data?.task || null); })
      .catch(() => { if (!cancelled) setParentTask(null); });
    return () => { cancelled = true; };
  }, [task?.parent_id]);
  useEffect(() => {
    if (!task?.project_id) { setProjectName(null); return; }
    let cancelled = false;
    fetch(`/api/projects/${task.project_id}`).then((response) => response.ok ? response.json() : null)
      .then((data) => { if (!cancelled) setProjectName(data?.name || null); })
      .catch(() => { if (!cancelled) setProjectName(null); });
    return () => { cancelled = true; };
  }, [task?.project_id]);
  useEffect(() => {
    if (!task?.team_id) { setTeamRoster(null); return; }
    let cancelled = false;
    setTeamRoster(null);
    fetch(`/api/teams/${encodeURIComponent(task.team_id)}`).then((response) => response.ok ? response.json() : null).then((data) => {
      if (!cancelled && data) setTeamRoster({ ownerId: data.team.owner_user_id, humans: (data.members || []).map((member: { user_id: string }) => member.user_id), agentIds: (data.agent_members || []).map((member: { agent_id: number }) => member.agent_id) });
    }).catch(() => { if (!cancelled) setTeamRoster(null); });
    return () => { cancelled = true; };
  }, [task?.team_id]);
  const directory = useAtSources(!task?.team_id && /[@＠]/.test(commentDraft));
  const members: AtItem[] = teamRoster
    ? [...new Set([teamRoster.ownerId, ...teamRoster.humans].filter(Boolean))].map(id =>
      ({ kind: '成员', name: id, id, hint: '通知团队成员' }))
    : directory.items;
  const atItems: AtItem[] = [
    ...members.map(member => ({ ...member,
      payload: '[@' + member.name.replace(/[\[\]]/g, '') + '](mention://member/' +
        encodeURIComponent(String(member.id)).replace(/\)/g, '%29') + ')' })),
    ...(teamRoster?.agentIds || []).flatMap((id): AtItem[] => {
      const agent = agents.find(a => a.id === id);
      if (agent?.status === 'disabled' || agent?.status === 'archived') return [];
      return [{ kind: 'Agent', id, name: agent?.name || 'Agent #' + id, hint: '发送后唤醒 · #' + id }];
    }),
    { kind: '所有人', id: 'all', name: '所有人', hint: '阻止隐式续跑，不广播唤醒 Agent', payload: ALL_MENTION_MARKDOWN },
  ];
  const commentAt = useAtMenu(commentInputRef, commentDraft, value => {
    commentKey.current = Date.now() + '-' + Math.random().toString(36).slice(2);
    setCommentDraft(value);
  }, atItems, 5, directory.busy, directory.error || (!task?.team_id ? '非团队任务仅支持提及成员' : ''));
  const commentBody = commentAt.body.trim();
  const agentMentionIds = commentAt.agents;
  const mentionKey = agentMentionIds.join(',');
  useEffect(() => {
    const body = commentBody;
    if (!body || !task) {
      setCommentPreview(null);
      setCommentPreviewLoading(false);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setCommentPreviewLoading(true);
      try {
        const response = await fetch(`/api/tasks/${taskId}/comment-preview`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ body, ...(replyTarget ? { parent_id: replyTarget.id } : {}),
            agent_mentions: agentMentionIds }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || '评论触发预览不可用');
        if (!cancelled) setCommentPreview(data);
      } catch {
        if (!cancelled) setCommentPreview({ agents: [], reason: 'preview_unavailable',
          reopens_task: false, runtime_offline_policy: 'queue', error: true });
      } finally {
        if (!cancelled) setCommentPreviewLoading(false);
      }
    }, 250);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [taskId, task, commentBody, replyTarget?.id, mentionKey]);

  const chatAgentId = useMemo(() => {
    const fromRun = runs.find((run) => run.agent_id)?.agent_id;
    const assigned = task?.assignee_kind === 'agent' ? Number(task.assignee_id) : null;
    const candidate = assigned || fromRun;
    return candidate && Number.isFinite(candidate) ? Number(candidate) : null;
  }, [runs, task]);

  const status = task ? taskStatusLabel(task.status, uiText) : '';
  const taskStatusDefinition = task && catalogStatuses.find((row) => row.key === task.status);
  const taskStatusStyle = taskStatusDefinition && !taskStatusDefinition.is_system ? {
    color: taskStatusDefinition.color, borderColor: taskStatusDefinition.color,
    backgroundColor: `${taskStatusDefinition.color}22`,
  } : undefined;
  useEffect(() => {
    const activeIds = new Set(runs.filter((run) => run.status === 'queued' || run.status === 'running').map((run) => run.id));
    const completed = runs.find((run) => previousActiveRunIds.current.has(run.id) && !activeIds.has(run.id));
    if (completed) {
      setShowPastRuns(true);
      setExpandedRunId(completed.id);
    }
    previousActiveRunIds.current = activeIds;
  }, [runs]);
  const canManage = !!task && (isAdmin || (task.team_id
    ? teamRoster?.ownerId === currentUser?.id
    : task.creator_id === currentUser?.id || (task.assignee_kind === 'member' && task.assignee_id === currentUser?.id)));
  const checkTaskWriteResponse = async (response: Response, data: any, failure: string) => {
    if (response.ok) return;
    const detail = typeof data?.detail === 'string' ? data.detail : '';
    if (response.status === 409 && /revision|任务已被其他操作更新|任务已被其他操作修改/i.test(detail)) {
      await refresh(true);
      setRevisionConflict(true);
      throw new Error('任务已被其他操作更新，已加载最新内容，请核对后重试。');
    }
    throw new Error(detail || failure);
  };
  const withExpectedRevision = (body: Record<string, unknown>, target: Task | null = task) =>
    Number.isInteger(target?.revision) ? { ...body, expected_revision: target!.revision } : body;
  const previewQuickAction = async (action: QuickAction) => {
    setQuickActionError(''); setQuickActionBusy(true);
    try {
      const response = await fetch(`/api/tasks/${taskId}/quick-actions/${action.id}/render`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '快捷操作预览失败');
      setQuickActionPreview(data as QuickActionPreview);
      quickActionRunKey.current = '';
    } catch (error: any) { setQuickActionError(error.message || '快捷操作预览失败'); }
    finally { setQuickActionBusy(false); }
  };
  const runQuickAction = async () => {
    if (!quickActionPreview || quickActionBusy) return;
    if (!quickActionRunKey.current) quickActionRunKey.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    setQuickActionError(''); setQuickActionBusy(true);
    try {
      const response = await fetch(`/api/tasks/${taskId}/quick-actions/${quickActionPreview.action.id}/run`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ idempotency_key: quickActionRunKey.current }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '快捷操作运行失败');
      quickActionRunKey.current = '';
      setQuickActionPreview(null); setCommentPage(1);
      await refresh();
    } catch (error: any) { setQuickActionError(error.message || '快捷操作运行失败'); }
    finally { setQuickActionBusy(false); }
  };
  const saveTask = async () => {
    if (!titleDraft.trim() || actionBusy) return;
    setActionBusy(true); setError(''); setRevisionConflict(false);
    try {
      const response = await fetch(`/api/tasks/${taskId}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(withExpectedRevision({ title: titleDraft.trim(), description: descriptionDraft.trim() })) });
      const data = await response.json();
      await checkTaskWriteResponse(response, data, '保存任务失败');
      setTask(data.task); setEditing(false);
      await refresh();
    } catch (e: any) { setError(e.message || '保存任务失败'); }
    finally { setActionBusy(false); }
  };
  const acceptTask = async () => {
    setActionBusy(true); setError(''); setRevisionConflict(false);
    try {
      const response = await fetch(`/api/tasks/${taskId}/triage`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(withExpectedRevision({ triage_state: 'triaged' })) });
      const data = await response.json();
      await checkTaskWriteResponse(response, data, '受理失败');
      await refresh();
    } catch (e: any) { setError(e.message || '受理失败'); }
    finally { setActionBusy(false); }
  };
  const writeTaskAction = async (path: string, body: object, failure: string) => {
    setActionBusy(true); setError(''); setRevisionConflict(false);
    try {
      const writeBody = ['status', 'assign'].includes(path)
        ? withExpectedRevision(body as Record<string, unknown>) : body;
      const response = await fetch(`/api/tasks/${taskId}/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(writeBody) });
      const data = await response.json();
      await checkTaskWriteResponse(response, data, failure);
      setEditingProperty(null);
      await refresh();
    } catch (e: any) { setError(e.message || failure); }
    finally { setActionBusy(false); }
  };
  const updateProperty = async (body: object) => {
    setActionBusy(true); setError(''); setRevisionConflict(false);
    try {
      const response = await fetch(`/api/tasks/${taskId}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(withExpectedRevision(body as Record<string, unknown>)) });
      const data = await response.json();
      await checkTaskWriteResponse(response, data, '属性更新失败');
      setEditingProperty(null);
      await refresh();
    } catch (e: any) { setError(e.message || '属性更新失败'); }
    finally { setActionBusy(false); }
  };
  const deleteTask = async () => {
    setActionBusy(true); setError('');
    try {
      const response = await fetch(`/api/tasks/${taskId}`, { method: 'DELETE' });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || '删除任务失败');
      }
      setDeleteConfirmOpen(false);
      onBack();
    } catch (e: any) { setError(e.message || '删除任务失败'); }
    finally { setActionBusy(false); }
  };
  const createChild = async () => {
    if (!childDraft.trim() || actionBusy || !task) return;
    const stageValue = childStageDraft.trim() ? Number(childStageDraft) : null;
    if (stageValue !== null && (!Number.isInteger(stageValue) || stageValue < 1 || stageValue > 2147483647)) {
      setError('阶段必须是 1 到 2147483647 的正整数');
      return;
    }
    setActionBusy(true); setError('');
    try {
      const response = await fetch('/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        title: childDraft.trim(), parent_id: task.id, team_id: task.team_id || undefined, project_id: task.project_id || undefined,
        ...(stageValue !== null ? { stage: stageValue } : {}),
      }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '创建子任务失败');
      setChildDraft(''); setChildStageDraft(''); setAddingChild(false); setChildPage(1);
      await refresh();
    } catch (e: any) { setError(e.message || '创建子任务失败'); }
    finally { setActionBusy(false); }
  };
  const saveChildStage = async (childId: number, stage: number | null) => {
    if (actionBusy) return;
    setActionBusy(true); setError(''); setRevisionConflict(false);
    try {
      const response = await fetch(`/api/tasks/${childId}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(withExpectedRevision({ stage }, children.find((child) => child.id === childId) || null)) });
      const data = await response.json();
      await checkTaskWriteResponse(response, data, '阶段更新失败');
      setEditingChildStageId(null); setEditingChildStageDraft('');
      await refresh();
    } catch (e: any) { setError(e.message || '阶段更新失败'); }
    finally { setActionBusy(false); }
  };
  const childGroups = useMemo(() => {
    if (childStages?.mode === 'explicit') {
      const stages = [...new Set(children.filter((child) => child.stage != null).map((child) => child.stage as number))].sort((a, b) => a - b);
      const groups: ChildGroup[] = stages.map((stage) => ({ label: `${uiText('阶段', 'Phase')} ${stage}`, stage,
        counts: childStages.items.find((item) => item.stage === stage), tasks: children.filter((child) => child.stage === stage) }));
      const ungrouped = children.filter((child) => child.stage == null);
      if (ungrouped.length) groups.push({ label: uiText('未分阶段', 'No phase'), stage: null, counts: childStages.ungrouped, tasks: ungrouped });
      return groups;
    }
    return children.length ? [{ label: uiText('全部子任务', 'All subtasks'), stage: null, counts: childStages?.ungrouped, tasks: children }] : [];
  }, [children, childStages, uiText]);
  const assignableAgents = agents.filter((agent) => agent.status !== 'archived' && agent.status !== 'disabled' &&
    (teamRoster ? teamRoster.agentIds.includes(agent.id) : isAdmin || agent.owner_id === currentUser?.id || agent.visibility === 'public'));
  const assignableHumans = teamRoster?.humans || (currentUser ? [currentUser.id] : []);
  const activeRuns = runs.filter((run) => run.status === 'queued' || run.status === 'running');
  const pastRuns = runs.filter((run) => run.status !== 'queued' && run.status !== 'running');
  const expandedRun = runs.find((run) => run.id === expandedRunId);
  const expandedRunStatus = expandedRun?.status;
  const expandedRunConversationId = expandedRun?.conversation_id;
  useEffect(() => {
    if (!expandedRunId) return;
    let cancelled = false;
    const controller = new AbortController();
    const load = async () => {
      try {
        const response = await fetch(`/api/tasks/${taskId}/runs/${expandedRunId}/events`, { signal: controller.signal });
        const data = await response.json();
        if (!cancelled && response.ok) setRunEvents((current) => ({ ...current, [expandedRunId]: data.events || [] }));
      } catch { /* event history is polled quietly while a run is open */ }
    };
    void load();
    const timer = window.setInterval(() => { void load(); }, ['queued', 'running'].includes(expandedRunStatus || '') ? 2000 : 10000);
    return () => { cancelled = true; controller.abort(); window.clearInterval(timer); };
  }, [expandedRunId, expandedRunStatus, taskId]);
  useEffect(() => {
    if (!expandedRunId || !expandedRunConversationId || !['queued', 'running'].includes(expandedRunStatus || '')) return;
    let cancelled = false;
    const controller = new AbortController();
    const load = async () => {
      try {
        const response = await fetch(`/api/tasks/${taskId}/runs/${expandedRunId}/messages`, { signal: controller.signal });
        const data = await response.json();
        if (!cancelled && response.ok) setRunMessages((current) => ({ ...current, [expandedRunId]: data.messages || [] }));
      } catch { /* poll quietly; the manual open action reports request errors */ }
    };
    const timer = window.setInterval(() => { void load(); }, 2000);
    return () => { cancelled = true; controller.abort(); window.clearInterval(timer); };
  }, [expandedRunId, expandedRunConversationId, expandedRunStatus, taskId]);
  const expandRun = async (run: Run) => {
    if (expandedRunId === run.id) { setExpandedRunId(null); return; }
    setExpandedRunId(run.id);
    if (runEvents[run.id]) return;
    if (!run.conversation_id || runMessages[run.id]) return;
    setRunMessageLoading(run.id);
    try {
      const response = await fetch(`/api/tasks/${taskId}/runs/${run.id}/messages`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '执行过程读取失败');
      setRunMessages((current) => ({ ...current, [run.id]: data.messages || [] }));
    } catch (e: any) { setError(e.message || '执行过程读取失败'); }
    finally { setRunMessageLoading(null); }
  };
  const loadMoreTimeline = async () => {
    if (timelineLoadingMore || !timelineHasMore) return;
    setTimelineLoadingMore(true);
    setTimelineError('');
    try {
      const response = await fetch(`/api/tasks/${taskId}/timeline?limit=50&offset=${timelineEvents.length}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '加载活动记录失败');
      setTimelineEvents((current) => {
        const seen = new Set(current.map((event) => event.id));
        return [...current, ...((data.events || []) as TimelineEvent[]).filter((event: TimelineEvent) => !seen.has(event.id))];
      });
      setTimelineTotal(Number(data.total) || 0);
      setTimelineHasMore(Boolean(data.has_more));
    } catch (error: any) { setTimelineError(error.message || '加载活动记录失败'); }
    finally { setTimelineLoadingMore(false); }
  };
  const openTimelineTarget = (event: TimelineEvent) => {
    if (event.type === 'comment') {
      document.getElementById('task-comments-heading')?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
      return;
    }
    const run = event.type === 'run'
      ? runs.find((candidate) => candidate.id === Number(event.data.id))
      : runs.find((candidate) => candidate.run_id === event.data.run_id);
    if (!run) return;
    if (run.status !== 'queued' && run.status !== 'running') setShowPastRuns(true);
    setExpandedRunId(run.id);
    window.requestAnimationFrame(() => document.getElementById(`task-run-${run.id}`)?.scrollIntoView?.({ behavior: 'smooth', block: 'center' }));
  };
  const downloadRunDiff = async (runId: number) => {
    try {
      const response = await fetch(`/api/tasks/${taskId}/runs/${runId}/diff.patch`);
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || '下载代码差异失败');
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `task-${taskId}-run-${runId}.patch`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e: any) { setError(e.message || '下载代码差异失败'); }
  };
  const renderRun = (run: Run) => {
    const canRetryRun = task?.source_context ? task.source_context.can_retry : canManage;
    const isRetryable = run.status === 'failed' || run.status === 'cancelled';
    const isActive = run.status === 'queued' || run.status === 'running';
    return <li key={run.id} id={`task-run-${run.id}`}>
    {(canManage && isActive || canRetryRun && isRetryable) && <div className="task-detail-heading-actions">
      {(run.status === 'queued' || run.status === 'running') && <button type="button" className="btn btn-sm" disabled={actionBusy || !!run.cancel_requested_at} onClick={() => void writeTaskAction(`runs/${run.id}/stop`, {}, '停止运行失败')}>{run.cancel_requested_at ? uiText('停止中…', 'Stopping…') : uiText('停止运行', 'Stop run')}</button>}
      {isRetryable && canRetryRun && <button type="button" className="btn btn-sm" disabled={actionBusy || activeRuns.length > 0 || !taskStatusAllowsDispatch(task?.status || '') || task?.triage_state !== 'triaged'} onClick={() => void writeTaskAction(`runs/${run.id}/retry`, {}, '重试运行失败')}>{uiText('重试运行', 'Retry run')}</button>}
    </div>}
    <button type="button" className="task-log-row" aria-expanded={expandedRunId === run.id} onClick={() => void expandRun(run)} aria-label={`运行 #${run.id} · ${run.cancel_requested_at && run.status === 'running' ? '停止中' : runLabels[run.status || ''] || run.status || '未知状态'}`}>
      <span className={`task-run-marker run-${run.status || 'unknown'}`}>{run.status === 'succeeded' || run.status === 'success' ? <CheckCircle2 size={14} /> : <CircleDot size={14} />}</span>
      <span><strong>{agents.find((agent) => agent.id === run.agent_id)?.name || (run.agent_id ? `Agent ${run.agent_id}` : '运行')}</strong><small>{runTrigger(run)}{(run.trigger_comment_ids?.length || 0) > 1 ? ` · 合并 ${run.trigger_comment_ids!.length} 条评论` : ''} · {dateTime(run.started_at || run.created_at)}</small></span>
      <em>{run.cancel_requested_at && run.status === 'running' ? uiText('停止中', 'Stopping') : runLabels[run.status || ''] || run.status || '未知'}</em>
    </button>
    {expandedRunId === run.id && <div className="task-log-detail"><span>{uiText('触发：', 'Trigger: ')}{runTrigger(run)}</span><span>{uiText('运行标识：', 'Run ID: ')}{run.run_id || `#${run.id}`}</span>{run.finished_at && <span>{uiText('结束：', 'Ended: ')}{dateTime(run.finished_at)}{runDuration(run) ? ` · 用时 ${runDuration(run)}` : ''}</span>}{runMessageLoading === run.id && <span>{uiText('读取执行过程…', 'Loading execution history…')}</span>}{runMessages[run.id]?.map((message) => <div className="task-log-message" key={message.id}><strong>{message.role === 'agent' || message.role === 'assistant' ? uiText('Agent 输出', 'Agent output') : uiText('任务输入', 'Task input')}</strong><ExecutionToolCalls calls={message.tool_calls} />{message.content && <ReadableContent content={message.content}><p>{message.content}</p></ReadableContent>}</div>)}{runEvents[run.id]?.some((event) => event.type === 'workspace_diff') && <button type="button" className="btn btn-sm task-log-download-diff" onClick={() => void downloadRunDiff(run.id)}>{uiText('下载完整补丁', 'Download full patch')}</button>}{!!runEvents[run.id]?.length && <ol className="task-log-event-list">{runEvents[run.id].map((event) => { const data = event.data || {}; const text = event.type === 'team_leader_evaluated' ? timelineEventText({ type: 'execution', data: { ...data, event_type: event.type } }) : typeof data.text === 'string' ? data.text : typeof data.output === 'string' ? data.output : typeof data.summary === 'string' ? data.summary : ''; const labels: Record<string, string> = { team_leader_evaluated: '领导者评估', text: '执行输出', thinking: '思考进度', warning: '提示', tool_call: '调用工具', tool_result: '工具结果', workspace: '工作区', workspace_diff: '代码差异', usage: '用量', complete: '完成', failed: '失败' }; return <li key={event.id} className={`task-log-event is-${event.type}`}><span>{labels[event.type] || event.type}</span>{typeof data.name === 'string' && <strong>{data.name}</strong>}{text && (event.type === 'workspace_diff' ? <pre className="task-log-diff-preview">{text}</pre> : <ReadableContent content={text}><p>{text}</p></ReadableContent>)}{event.type === 'workspace' && <p>{Array.isArray(data.changed_files) ? `${data.changed_files.length} 个文件变更` : ''}{typeof data.branch === 'string' && data.branch ? ` · ${data.branch}` : ''}</p>}<time>{dateTime(event.created_at)}</time></li>; })}</ol>}{!runEvents[run.id]?.length && !run.conversation_id && <span>此运行尚无逐条执行事件；以下为运行摘要。</span>}{run.summary && !runMessages[run.id]?.length && <ReadableContent content={run.summary}><p>{run.summary}</p></ReadableContent>}{!!run.evidence?.length && <ul>{run.evidence.map((item, index) => <li key={index}>{item.label || item.ref}</li>)}</ul>}</div>}
  </li>;
  };
  return <section className="task-detail-page page" aria-label={uiText('任务详情', 'Task details')} style={{ gap: 12 }}>
    <header className="task-detail-topbar subpage-bar" style={{ marginBottom: 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-sm task-detail-back" onClick={onBack}><ArrowLeft size={14} />{uiText('返回', 'Back')}</button>
        <span className="task-detail-breadcrumb" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
          <span className="muted">{uiText('任务', 'Task')}</span>
          <span className="muted">›</span>
          <strong className="mono">{task ? taskIdentifier(task) : `TASK-${taskId}`}</strong>
        </span>
      </div>
      <div className="task-detail-top-actions" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        {task && (
          <>
            <button type="button" className={`btn btn-sm${task.pinned ? ' btn-soft' : ''}`} aria-pressed={Boolean(task.pinned)} onClick={() => void togglePin()}>
              <Pin size={13} /> {task.pinned ? uiText('已置顶', 'Pinned') : uiText('置顶', 'Pin')}
            </button>
            <button type="button" className={`btn btn-sm${task.subscribed ? ' btn-soft' : ''}`} aria-pressed={Boolean(task.subscribed)} onClick={() => void toggleSubscribe()}>
              {task.subscribed ? <><BellOff size={13} /> {uiText('已订阅', 'Subscribed')}</> : <><Bell size={13} /> {uiText('订阅', 'Subscribe')}</>}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => setGanttOpen(true)}>
              <BarChart3 size={13} /> {uiText('甘特图', 'Gantt chart')}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => setUsageOpen(true)}>
              <Coins size={13} /> {uiText('用量', 'Usage')}
            </button>
            <button type="button" className="btn btn-sm" aria-expanded={traceOpen} onClick={() => setTraceOpen(value => !value)}>{uiText('调用链', 'Trace')}</button>
            <button type="button" className={`btn btn-sm${mobileInspectorOpen ? ' btn-soft' : ''}`} onClick={() => setMobileInspectorOpen((v) => !v)} title={uiText('查看或编辑属性面板', 'View or edit properties')}>
              <SlidersHorizontal size={13} /> {uiText('属性面板', 'Properties panel')}
            </button>
          </>
        )}
        <button type="button" className="btn btn-sm" onClick={() => void refresh()} disabled={loading}><RefreshCw size={13} />{uiText('刷新', 'Refresh')}</button>
        {chatAgentId && onContinueChat && <button type="button" className="btn btn-sm btn-primary" onClick={() => onContinueChat(chatAgentId)}><ExternalLink size={13} />{uiText('继续对话', 'Continue chat')}</button>}
      </div>
    </header>

    {error && <div className="task-detail-error" role="alert">{error}<button className="btn btn-sm" onClick={() => {
      if (revisionConflict) {
        setEditing(false);
        setRevisionConflict(false);
      }
      void refresh();
    }}>{revisionConflict ? uiText('重新加载任务', 'Reload task') : uiText('重试', 'Retry')}</button></div>}
    {loading && !task ? <div className="task-detail-state"><span className="spinner" />{uiText('正在加载任务…', 'Loading task…')}</div> : task && <div className="task-detail-layout">
      <section className="task-detail-main">
        {traceOpen && <TraceExplorer taskId={taskId} onOpenTask={onOpenTask} onOpenConversation={onOpenConversation} />}
        <div className="task-detail-title-card">
          <nav className="af-detail-links" aria-label={uiText('任务内容', 'Task content')}>
            <strong>{status}</strong>
            {[['description',uiText('说明', 'Description')],['children',uiText('子任务', 'Subtasks')],['comments',uiText('讨论与进展', 'Discussion and progress')]].map(([key, label]) =>
              <button key={key} type="button" onClick={() => document.getElementById('task-'+key+'-heading')?.scrollIntoView({block:'start'})}>{label}</button>)}
          </nav>
          <h1
            onClick={() => {
              if (canManage && !editing) {
                setTitleDraft(task.title);
                setDescriptionDraft(task.description || '');
                setEditing(true);
              }
            }}
            style={canManage && !editing ? { cursor: 'pointer' } : undefined}
            title={canManage && !editing ? '点击标题直接编辑' : undefined}
          >
            {task.title}
          </h1>
          <div className="task-detail-meta"><span><Clock3 size={14} />{uiText('创建于', 'Created')} {dateTime(task.created_at)}</span><span><Clock3 size={14} />{uiText('更新于', 'Updated')} {dateTime(task.updated_at)}</span></div>
          {canManage && <div className="task-detail-quick-actions">
            <button type="button" className="btn btn-sm" onClick={() => { setTitleDraft(task.title); setDescriptionDraft(task.description || ''); setEditing(true); }}>{uiText('编辑任务', 'Edit task')}</button>
            <button type="button" className="btn btn-danger btn-sm" disabled={actionBusy} onClick={() => setDeleteConfirmOpen(true)}>{uiText('删除任务', 'Delete task')}</button>
          </div>}
          {editing && <form className="task-detail-edit-form" onSubmit={(event) => { event.preventDefault(); void saveTask(); }}>
            <label htmlFor="task-edit-title">{uiText('任务标题', 'Task title')}</label><input id="task-edit-title" value={titleDraft} onChange={(event) => setTitleDraft(event.target.value)} maxLength={255} required />
            <label htmlFor="task-edit-description">{uiText('任务说明', 'Description')}</label><textarea id="task-edit-description" rows={5} value={descriptionDraft} onChange={(event) => setDescriptionDraft(event.target.value)} />
            <div><button type="submit" className="btn btn-primary btn-sm" disabled={!titleDraft.trim() || actionBusy}>{uiText('保存任务', 'Save task')}</button><button type="button" className="btn btn-sm" onClick={() => setEditing(false)}>{uiText('取消', 'Cancel')}</button></div>
          </form>}
        </div>

        <section className="task-detail-section task-detail-description-section" aria-labelledby="task-description-heading">
          <div className="task-detail-section-heading"><h2 id="task-description-heading">{uiText('任务说明', 'Description')}</h2></div>
          {task.description ? (
            <ExpandableText key={task.id} content={task.description} />
          ) : (
            <p className="task-detail-description is-empty">{uiText('暂无任务说明', 'No description')}</p>
          )}
          <TaskReactions taskId={taskId} userId={currentUser?.id} />
        </section>

        <TaskAttachments taskId={taskId} userId={currentUser?.id} isAdmin={isAdmin} />

        <section className="task-detail-section" aria-labelledby="task-children-heading">
          <div className="task-detail-section-heading"><div><h2 id="task-children-heading">{uiText('子任务', 'Subtasks')}</h2></div><div className="task-detail-heading-actions"><span className="task-run-count">{childTotal}</span>{canManage && <button type="button" className="btn btn-sm" onClick={() => setAddingChild((open) => !open)}>{uiText('添加子任务', 'Add subtask')}</button>}</div></div>
          {childStages?.mode === 'explicit' && <div className="task-stage-overview" aria-label={uiText('全量阶段进度', 'Phase progress')}>
            {childStages.items.map((stage) => <div key={stage.stage} className="task-stage-chip"><strong>{uiText('阶段', 'Phase')} {stage.stage}</strong><span>{uiText('已完成', 'Completed')} {stage.done} {uiText('· 已取消', '· Cancelled')} {stage.cancelled} {uiText('· 未完成', '· Incomplete')} {stage.open}</span></div>)}
            {childStages.ungrouped.total > 0 && <div className="task-stage-chip is-muted"><strong>{uiText('未分阶段', 'No phase')}</strong><span>{childStages.ungrouped.total} {uiText('项 · 不参与阶段屏障', ' items · Outside phase gates')}</span></div>}
          </div>}
          {addingChild && <form className="task-child-create" onSubmit={(event) => { event.preventDefault(); void createChild(); }}>
            <label htmlFor="task-child-title">{uiText('子任务标题', 'Subtask title')}</label><input id="task-child-title" value={childDraft} onChange={(event) => setChildDraft(event.target.value)} placeholder={uiText('描述要完成的工作', 'Describe the work')} maxLength={255} required />
            <label htmlFor="task-child-stage">{uiText('子任务阶段（可选）', 'Subtask phase (optional)')}</label><input id="task-child-stage" aria-label={uiText('子任务阶段（可选）', 'Subtask phase (optional)')} type="number" min="1" max="2147483647" step="1" value={childStageDraft} onChange={(event) => setChildStageDraft(event.target.value)} placeholder={uiText('例如 1', 'e.g. 1')} />
            <button type="submit" className="btn btn-primary btn-sm" disabled={!childDraft.trim() || actionBusy}>{uiText('创建子任务', 'Create subtask')}</button>
          </form>}
          {childGroups.length ? <div className="task-child-groups">{childGroups.map((group) => <div className="task-child-group" key={group.label}>
            <div className="task-child-group-heading"><strong>{group.label}</strong>{group.counts && <span>{uiText('已完成', 'Completed')} {group.counts.done} {uiText('· 已取消', '· Cancelled')} {group.counts.cancelled} {uiText('· 未完成', '· Incomplete')} {group.counts.open}</span>}</div>
            {group.tasks.map((child) => <div key={child.id} className="task-child-row">
              <button className="task-child-open" type="button" onClick={() => onOpenTask?.(child.id)}><span className="team-task-number">{taskIdentifier(child)}</span><strong>{child.title}</strong><span>{child.assignee_kind === 'agent' ? `Agent #${child.assignee_id}` : uiText('待分配', 'Unassigned')}</span><span>{taskStatusLabel(child.status, uiText)}</span><ExternalLink size={14} /></button>
              {canManage && (editingChildStageId === child.id ? <form className="task-child-stage-editor" onSubmit={(event) => { event.preventDefault(); const value = editingChildStageDraft.trim(); const stage = value ? Number(value) : null; if (stage !== null && (!Number.isInteger(stage) || stage < 1 || stage > 2147483647)) { setError('阶段必须是 1 到 2147483647 的正整数'); return; } void saveChildStage(child.id, stage); }}>
                <label htmlFor={`child-stage-${child.id}`}>{uiText('阶段编号', 'Phase number')}</label><input id={`child-stage-${child.id}`} aria-label={uiText('阶段编号', 'Phase number')} type="number" min="1" max="2147483647" step="1" value={editingChildStageDraft} onChange={(event) => setEditingChildStageDraft(event.target.value)} placeholder={uiText('未分阶段', 'No phase')} />
                <button className="btn btn-sm btn-primary" type="submit" disabled={actionBusy}>{uiText('保存阶段', 'Save phase')}</button>{child.stage != null && <button className="btn btn-sm" type="button" disabled={actionBusy} onClick={() => void saveChildStage(child.id, null)}>{uiText('清除阶段', 'Clear phase')}</button>}
                <button className="btn btn-sm" type="button" disabled={actionBusy} onClick={() => setEditingChildStageId(null)}>{uiText('取消', 'Cancel')}</button>
              </form> : <button type="button" className="task-child-stage-tag" aria-label={`编辑阶段 · ${child.title}`} onClick={() => { setEditingChildStageId(child.id); setEditingChildStageDraft(child.stage == null ? '' : String(child.stage)); }}>{child.stage == null ? uiText('设置阶段', 'Set phase') : `阶段 ${child.stage} · 编辑`}</button>)}
            </div>)}
          </div>)}</div> : <p className="task-detail-inline-state">{uiText('暂无子任务。', 'No subtasks.')}</p>}
          <Pagination page={childPage} pageCount={Math.ceil(childTotal / 20)} total={childTotal} onPageChange={setChildPage} />
        </section>
        <section className="task-detail-section" aria-labelledby="task-comments-heading">
          <div className="task-detail-section-heading"><div><h2 id="task-comments-heading">{uiText('讨论与进展', 'Discussion and progress')}</h2></div><span className="task-run-count">{commentTotal}</span></div>
          <TaskDiscussionMinimap
            items={comments.filter((c) => !c.deleted_at).map((c) => ({
              id: c.id,
              author: c.author_kind === 'agent'
                ? (agents.find((a) => String(a.id) === c.author_id)?.name || `Agent#${c.author_id}`)
                : c.author_kind === 'system' ? '系统' : c.author_id,
              resolved: Boolean(c.resolved),
              kind: c.author_kind,
            }))}
            onJump={(cid) => document.getElementById(`task-comment-${cid}`)?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })}
          />
          {comments.length ? <ol className="task-comment-list">{comments.map((comment) => {
            const author = comment.author_kind === 'agent'
              ? agents.find((agent) => String(agent.id) === comment.author_id)?.name || `Agent #${comment.author_id}`
              : comment.author_kind === 'system' ? '系统' : comment.author_id;
            const canEditComment = isAdmin || (comment.author_kind === 'member' && comment.author_id === currentUser?.id);
            return <li key={comment.id} id={`task-comment-${comment.id}`} className={`task-run-card task-comment-card${comment.parent_id ? ' is-reply' : ''}`}>
              <div className="task-run-card-heading">
                <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  {author}
                  {comment.resolved && (
                    <span className="chip ok" style={{ fontSize: 10.5, padding: '1px 6px' }}>
                      <Check size={10} /> {uiText('已解决', 'Resolved')}
                    </span>
                  )}
                </strong>
                <span>{dateTime(comment.created_at)}</span>
              </div>
              {comment.parent_id && <div className="task-comment-reply-reference">{uiText('回复评论 #', 'Reply to comment #')}{comment.parent_id}</div>}
              {comment.deleted_at
                ? <p className="task-run-summary task-comment-deleted">{uiText('评论已删除', 'Comment deleted')}</p>
                : editingCommentId === comment.id
                  ? <div className="task-comment-edit-form"><textarea aria-label={uiText('编辑评论内容', 'Edit comment text')} rows={3} value={editingCommentBody} onChange={(event) => setEditingCommentBody(event.target.value)} maxLength={4000} />{teamRoster && <fieldset className="task-comment-mention-edit"><legend>{uiText('触发 Agent（可多选）', 'Trigger agents (select multiple)')}</legend><div>{teamRoster.agentIds.map((id) => <label key={id}><input type="checkbox" checked={editingCommentMentions.includes(id)} onChange={(event) => setEditingCommentMentions((current) => event.target.checked ? Array.from(new Set([...current, id])) : current.filter((value) => value !== id))} /><span>{agents.find((agent) => agent.id === id)?.name || `Agent #${id}`}</span></label>)}</div><small>修改提及对象会取消这条评论尚未完成的旧运行，并按新目标重新派发。</small></fieldset>}<div><button type="button" className="btn btn-primary btn-sm" disabled={!editingCommentBody.trim() || commentBusy} onClick={async () => { setCommentBusy(true); try { const response = await fetch(`/api/tasks/${taskId}/comments/${comment.id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ body: editingCommentBody.trim(), expected_revision: comment.revision || 1, agent_mentions: editingCommentMentions }) }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || '评论保存失败'); setEditingCommentId(null); setEditingCommentBody(''); setEditingCommentMentions([]); invalidateComments(); await refresh(); } catch (error: any) { setError(error.message || '评论保存失败'); } finally { setCommentBusy(false); } }}>{uiText('保存评论', 'Save comment')}</button><button type="button" className="btn btn-sm" onClick={() => { setEditingCommentId(null); setEditingCommentBody(''); setEditingCommentMentions([]); }}>{uiText('取消', 'Cancel')}</button></div></div>
                  : <div className="task-run-summary"><ReadableContent content={displayCommentBody(comment.body)} /></div>}
              {!comment.deleted_at && !!comment.attachments?.length && <ul className="task-comment-attachments" aria-label={uiText('评论附件', 'Comment attachments')}>{comment.attachments.map((attachment) => <li key={attachment.id}><a href={attachment.download_url}>{attachment.filename}</a><small>{attachment.size_bytes.toLocaleString()} {uiText('字节', 'bytes')}</small></li>)}</ul>}
              {!comment.deleted_at && editingCommentId !== comment.id && <div className="task-comment-actions"><button type="button" className="task-comment-reply-button" aria-label={`回复 ${author}`} onClick={() => setReplyTarget(comment)}><Reply size={13} />{uiText('回复', 'Reply')}</button><button type="button" className="task-comment-reply-button" disabled={commentBusy} onClick={() => void toggleResolveComment(comment)}>{comment.resolved ? uiText('重新打开', 'Reopen') : uiText('标记已解决', 'Mark resolved')}</button>{canManage && <button type="button" className="task-comment-reply-button" onClick={() => setSourceContextCommentId(comment.id)}>{uiText('从此评论创建子任务', 'Create subtask from this comment')}</button>}{canEditComment && <><button type="button" className="task-comment-reply-button" aria-label={uiText('编辑评论', 'Edit comment')} onClick={() => { setEditingCommentId(comment.id); setEditingCommentBody(comment.body); setEditingCommentMentions(comment.agent_mentions || []); }}>{uiText('编辑', 'Edit')}</button><button type="button" className="task-comment-reply-button" aria-label={uiText('删除评论', 'Delete comment')} disabled={commentBusy} onClick={async () => { if (!window.confirm('删除这条评论？已有回复会保留。')) return; setCommentBusy(true); try { const response = await fetch(`/api/tasks/${taskId}/comments/${comment.id}`, { method: 'DELETE' }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || '评论删除失败'); invalidateComments(); await refresh(); } catch (error: any) { setError(error.message || '评论删除失败'); } finally { setCommentBusy(false); } }}>{uiText('删除', 'Delete')}</button></>}</div>}
              {!comment.deleted_at && editingCommentId !== comment.id && <CommentReactions taskId={taskId} commentId={comment.id}
                reactions={comment.reactions || []} onChanged={() => void refresh(true)} />}
            </li>;
          })}</ol> : <p className="task-detail-inline-state">还没有评论，补充背景或执行进展。</p>}
          {commentTotal > 20 && <div className="pagination-controls"><button className="btn btn-sm" disabled={commentPage <= 1} onClick={() => setCommentPage(commentPage - 1)}>{uiText('上一页', 'Previous')}</button><span>{commentPage} / {Math.ceil(commentTotal / 20)}</span><button className="btn btn-sm" disabled={commentPage >= Math.ceil(commentTotal / 20)} onClick={() => setCommentPage(commentPage + 1)}>{uiText('下一页', 'Next')}</button></div>}
          <form className="task-comment-form" style={{ position: 'relative' }} onSubmit={async (event) => { event.preventDefault(); if (!commentDraft.trim() || commentBusy || commentAttachmentBusy) return; setCommentBusy(true); try { const response = await fetch(`/api/tasks/${taskId}/comment`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ body: commentBody, ...(replyTarget ? { parent_id: replyTarget.id } : {}), mentions: [...new Set(commentMemberMentions(commentBody))], agent_mentions: agentMentionIds, attachment_ids: commentAttachments.map((attachment) => attachment.id), idempotency_key: commentKey.current }) }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || '评论发送失败'); commentKey.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`; setCommentDraft(''); setCommentAttachments([]); setReplyTarget(null); commentAt.reset(); setCommentPage(1); invalidateComments(); await refresh(); } catch (e: any) { setError(e.message || '评论发送失败'); } finally { setCommentBusy(false); } }}>
            {quickActions.length > 0 && <div className="task-quick-action-picker" aria-label={uiText('任务快捷操作', 'Task shortcuts')}>
              <strong>{uiText('快捷操作', 'Quick actions')}</strong><span>先预览指令，运行后会以评论形式留下记录并唤醒目标 Agent。</span>
              <div>{quickActions.map((action) => <button type="button" className="btn btn-sm" key={action.id}
                disabled={quickActionBusy || !!task.archived_at || task.status === 'done' || task.status === 'cancelled' || task.triage_state !== 'triaged'}
                onClick={() => void previewQuickAction(action)}>{action.name} · {action.target_agent_name}</button>)}</div>
            </div>}
            {quickActionError && <p className="task-quick-action-error" role="alert">{quickActionError}</p>}
            {quickActionPreview && <section className="task-quick-action-preview" aria-label={uiText('快捷操作预览', 'Preview action')}>
              <header><strong>{quickActionPreview.action.name}</strong><span>{uiText('目标：', 'Target: ')}{quickActionPreview.target_agent.name}</span></header>
              <pre>{quickActionPreview.prompt}</pre>
              <div><button type="button" className="btn btn-primary btn-sm" disabled={quickActionBusy || !!task.archived_at || task.status === 'done' || task.status === 'cancelled' || task.triage_state !== 'triaged'} onClick={() => void runQuickAction()}>{quickActionBusy ? uiText('处理中…', 'Processing…') : uiText('运行快捷操作', 'Run action')}</button>
                <button type="button" className="btn btn-sm" disabled={quickActionBusy} onClick={() => { setQuickActionPreview(null); quickActionRunKey.current = ''; }}>{uiText('取消', 'Cancel')}</button></div>
            </section>}
            {replyTarget && <div className="task-comment-reply-target"><span>{uiText('回复', 'Reply')} {replyTarget.author_kind === 'agent' ? agents.find((agent) => String(agent.id) === replyTarget.author_id)?.name || `Agent #${replyTarget.author_id}` : replyTarget.author_id}：{displayCommentBody(replyTarget.body).slice(0, 120)}</span><button type="button" aria-label={uiText('取消回复', 'Cancel reply')} onClick={() => setReplyTarget(null)}><X size={14} /></button></div>}
            <label htmlFor="task-comment-input">{uiText('追加评论', 'Add comment')}</label>
            {commentAt.menu}
            <textarea ref={commentInputRef} id="task-comment-input" value={commentDraft} {...commentAt.props}
              onKeyDown={commentAt.keyDown} rows={3} placeholder="追加评论，输入 @ 提及成员或团队 Agent" />
            <label htmlFor="task-comment-attachment-input">{uiText('评论附件', 'Comment attachments')}</label>
            <input id="task-comment-attachment-input" aria-label={uiText('添加评论附件', 'Attach file')} type="file" multiple disabled={commentBusy || commentAttachmentBusy}
              onChange={(event) => { void uploadCommentFiles(event.target.files); event.target.value = ''; }} />
            {!!commentAttachments.length && <ul className="task-comment-attachments task-comment-pending-attachments" aria-label={uiText('待发送评论附件', 'Pending attachments')}>{commentAttachments.map((attachment) => <li key={attachment.id}><span>{attachment.filename}</span><small>{attachment.size_bytes.toLocaleString()} {uiText('字节', 'bytes')}</small><button type="button" className="task-comment-reply-button" disabled={commentBusy || commentAttachmentBusy} onClick={() => void removeCommentAttachment(attachment)}>{uiText('移除', 'Remove')}</button></li>)}</ul>}
            {commentDraft.trim() && <div className="task-comment-preview" role="status" aria-live="polite">
              {commentPreviewLoading ? uiText('正在检查评论会唤醒谁…', 'Checking which agents will respond…') : commentPreview?.error
                ? '触发预览暂不可用；提交后的服务端规则仍会决定是否派发。'
                : commentPreview
                  ? <>{commentPreview.agents.map((target) => <span key={`${target.agent_id}-${target.trigger}`}>{target.name} · {target.trigger === 'mention' ? uiText('明确提及', 'Direct mention') : target.trigger === 'reply_to_agent' ? uiText('回复该 Agent', 'Reply to agent') : target.trigger === 'assignee_fallback' ? uiText('任务负责人回落', 'Task assignee fallback') : uiText('延续线程 Agent', 'Thread agent')}，{target.queue_action === 'coalesce' ? uiText('将并入待运行批次', 'Will join the pending batch') : uiText('将排队运行', 'Will be queued')}</span>)}{commentPreview.blocked?.map((target) => <span key={`blocked-${target.agent_id}`}>Agent #{target.agent_id} 已不可调用或不在当前团队，不会运行</span>)}{commentPreview.agents.length === 0 && (commentPreview.blocked?.length || 0) === 0 && (commentPreview.reason === 'all_mention_suppresses_implicit_routes' ? '@所有人已阻止隐式续跑，不会自动唤醒 Agent。' : commentPreview.reason === 'member_mention_suppresses_implicit_routes' ? '已明确提及成员，不会自动唤醒任务负责人。' : commentPreview.reason === 'plain_top_level_comment_does_not_trigger' ? '普通顶层评论只记录，不会自动唤醒 Agent。' : '这个回复没有可继续的 Agent，不会产生运行。')}{commentPreview.reopens_task && commentPreview.agents.length > 0 && <span>任务会从待验收恢复为进行中</span>}{commentPreview.agents.length > 0 && <span>{uiText('运行时离线时保留排队', 'Keep queued while runtime is offline')}</span>}</>
                  : uiText('正在检查评论会唤醒谁…', 'Checking which agents will respond…')}
            </div>}
            <button className="btn btn-primary" type="submit" disabled={!commentDraft.trim() || commentBusy || commentAttachmentBusy}>{commentAttachmentBusy ? uiText('附件处理中…', 'Processing attachments…') : commentBusy ? uiText('发送中…', 'Sending…') : uiText('发表评论', 'Post comment')}</button>
          </form>
        </section>
      </section>

      <aside className={`task-detail-sidebar${mobileInspectorOpen ? ' is-mobile-open' : ''}`}>
        {mobileInspectorOpen && (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <strong style={{ fontSize: 13 }}>{uiText('属性与执行面板', 'Properties and execution')}</strong>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setMobileInspectorOpen(false)}><X size={14} /> {uiText('收起', 'Collapse')}</button>
          </div>
        )}
        <section className="task-properties-card"><h2>{uiText('属性', 'Properties')}</h2>
          <dl className="task-properties-list">
            <div><dt>{uiText('状态', 'Status')}</dt><dd>{editingProperty === 'status' ? <select autoFocus aria-label={uiText('更新状态', 'Update status')} value={task.status} disabled={actionBusy} onChange={(event) => { if (event.target.value !== task.status) void writeTaskAction('status', { status: event.target.value }, '状态更新失败'); }} onBlur={() => setEditingProperty(null)}>{statusKeys.map((next) => <option key={next} value={next}>{taskStatusLabel(next, uiText)}</option>)}</select> : <button type="button" className="task-property-value" disabled={!canManage} onClick={() => setEditingProperty('status')}><span className={`project-task-status status-${task.status}`} style={taskStatusStyle}>{status}</span></button>}</dd></div>
            <div><dt>{uiText('受理', 'Triage')}</dt><dd><button type="button" className="task-property-value" disabled={!canManage || task.triage_state === 'triaged' || actionBusy} onClick={() => void acceptTask()}><span className={`task-triage-chip ${task.triage_state === 'triaged' ? 'is-triaged' : ''}`}>{task.triage_state === 'triaged' ? uiText('已受理', 'Accepted') : uiText('待受理 · 点击受理', 'Pending · Click to accept')}</span></button></dd></div>
            <div><dt>{uiText('负责人', 'Assignee')}</dt><dd>{editingProperty === 'assignee' ? <select autoFocus aria-label={uiText('指派负责人', 'Assign owner')} defaultValue="" disabled={actionBusy} onChange={(event) => { const [kind, id] = event.target.value.split(':'); if (kind && id) void writeTaskAction('assign', { assignee_kind: kind, assignee_id: id }, '指派失败'); }} onBlur={() => setEditingProperty(null)}><option value="">{uiText('选择负责人…', 'Choose assignee…')}</option><optgroup label="人类成员">{assignableHumans.map((id) => <option key={`member:${id}`} value={`member:${id}`}>{id}</option>)}</optgroup><optgroup label="Agent 成员">{assignableAgents.map((agent) => <option key={`agent:${agent.id}`} value={`agent:${agent.id}`}>{agent.name}</option>)}</optgroup><optgroup label="团队">{availableTeams.map((team) => <option key={`team:${team.id}`} value={`team:${team.id}`}>{team.name}</option>)}</optgroup></select> : <button type="button" className="task-property-value" disabled={!canManage} onClick={() => setEditingProperty('assignee')}><UserRound size={14} />{task.assignee_id ? task.assignee_kind === 'agent' ? agents.find((agent) => String(agent.id) === String(task.assignee_id))?.name || `Agent ${task.assignee_id}` : task.assignee_kind === 'team' || task.assignee_kind === 'squad' ? availableTeams.find((team) => String(team.id) === String(task.assignee_id))?.name || `团队 ${task.assignee_id}` : `成员 ${task.assignee_id}` : uiText('未指派', 'Unassigned')}</button>}</dd></div>
            <div><dt>{uiText('优先级', 'Priority')}</dt><dd>{editingProperty === 'priority' ? <select autoFocus aria-label={uiText('设置优先级', 'Set priority')} defaultValue={priorityLevel(task)} disabled={actionBusy} onChange={(event) => void updateProperty({ priority_level: event.target.value })} onBlur={() => setEditingProperty(null)}><option value="urgent">{uiText('紧急', 'Urgent')}</option><option value="high">{uiText('高', 'High')}</option><option value="medium">{uiText('中', 'Medium')}</option><option value="low">{uiText('低', 'Low')}</option><option value="none">{uiText('无优先级', 'No priority')}</option></select> : <button type="button" className="task-property-value" disabled={!canManage} onClick={() => setEditingProperty('priority')}><Flag size={14} className={`priority-icon priority-${priorityLabel(task)}`} />{uiText(priorityLabel(task), priorityLabels[priorityLevel(task)])}</button>}</dd></div>
            <div><dt>{uiText('开始日期', 'Start date')}</dt><dd>{editingProperty === 'start_date' ? <span className="task-property-date-edit"><input autoFocus aria-label={uiText('设置开始日期', 'Set start date')} type="date" value={startDateDraft} disabled={actionBusy} onChange={(event) => setStartDateDraft(event.target.value)} /><button type="button" className="btn btn-sm" aria-label={uiText('保存开始日期', 'Save start date')} disabled={actionBusy} onClick={() => void updateProperty({ start_date: startDateDraft || null })}>{uiText('保存', 'Save')}</button><button type="button" className="btn btn-sm" aria-label={uiText('取消编辑开始日期', 'Cancel start date edit')} onClick={() => setEditingProperty(null)}>{uiText('取消', 'Cancel')}</button></span> : <button type="button" className="task-property-value" aria-label={`开始日期 ${task.start_date || '未设置'}`} disabled={!canManage} onClick={() => { setStartDateDraft(task.start_date || ''); setEditingProperty('start_date'); }}><CalendarDays size={14} />{task.start_date || '未设置'}</button>}</dd></div>
            <div><dt>{uiText('截止日期', 'Due date')}</dt><dd>{editingProperty === 'due_date' ? <span className="task-property-date-edit"><input autoFocus aria-label={uiText('设置截止日期', 'Set due date')} type="date" value={dueDateDraft} disabled={actionBusy} onChange={(event) => setDueDateDraft(event.target.value)} /><button type="button" className="btn btn-sm" disabled={actionBusy} onClick={() => void updateProperty({ due_date: dueDateDraft || null })}>{uiText('保存', 'Save')}</button><button type="button" className="btn btn-sm" onClick={() => setEditingProperty(null)}>{uiText('取消', 'Cancel')}</button></span> : <button type="button" className="task-property-value" disabled={!canManage} onClick={() => { setDueDateDraft(task.due_date || ''); setEditingProperty('due_date'); }}><CalendarDays size={14} />{task.due_date || '未设置'}</button>}</dd></div>
            <div><dt>{uiText('所属项目', 'Project')}</dt><dd>{task.project_id ? projectName && onOpenProject ? <button type="button" className="task-property-value" onClick={() => onOpenProject(task.project_id!)}>{projectName}<ExternalLink size={13} /></button> : <span>{projectName || `项目 #${task.project_id}`}</span> : <span className="task-property-muted">{uiText('未关联项目', 'No linked project')}</span>}</dd></div>
            {task.creator_id && <div><dt>{uiText('创建人', 'Created by')}</dt><dd>{task.creator_id}</dd></div>}
            <div>
              <dt>{uiText('订阅者', 'Subscribers')}</dt>
              <dd style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
                {(task.subscribers || []).length > 0 ? (
                  (task.subscribers || []).slice(0, 6).map((sub) => (
                    <span key={sub.user_id} className="chip" style={{ fontSize: 10.5, padding: '1px 6px' }} title={sub.source || '已订阅'}>
                      {sub.user_id.slice(0, 10)}
                    </span>
                  ))
                ) : (
                  <span className="task-property-muted">{uiText('暂无订阅者', 'No subscribers')}</span>
                )}
              </dd>
            </div>
          </dl>
        </section>
        <TaskPrSection taskId={taskId} initialCount={task.pull_requests_count || 0} canManage={canManage} />
        <TaskMetadataPanel task={task} canManageTask={canManage}
          canManageCatalog={Boolean(task.metadata_scope_manageable)} onUpdated={() => void refresh(true)} />
        {task.source_context && <section className="task-properties-card task-source-context" aria-label={uiText('来源上下文', 'Source context')}>
          <h2>{uiText('来源上下文', 'Source context')} <span className={`task-source-context-state is-${task.source_context.display_state}`}>{sourceContextStateLabel[task.source_context.display_state]}</span></h2>
          <p className="task-source-context-source">
            {task.source_context.can_open_source && onOpenTask
              ? <button type="button" className="task-property-value" onClick={() => onOpenTask(task.source_context!.snapshot.source_task.id)}>{task.source_context.snapshot.source_task.title}<ExternalLink size={13} /></button>
              : <strong>{task.source_context.snapshot.source_task.title}</strong>}
            <span>{uiText('评论 #', 'Comment #')}{task.source_context.snapshot.anchor_comment_id}</span>
          </p>
          {task.source_context.change_reasons.length > 0 && <ul className="task-source-context-changes">
            {task.source_context.change_reasons.map((reason) => <li key={reason}>{sourceContextReasonLabel[reason] || reason}</li>)}
          </ul>}
          {task.source_context.current_source_task && task.source_context.current_source_task.title !== task.source_context.snapshot.source_task.title
            && <p className="task-source-context-current">{uiText('当前标题：', 'Current title: ')}{task.source_context.current_source_task.title}</p>}
          {task.source_context.change_details.changed_comments.map((comment) => <details className="task-source-context-diff" key={comment.id}>
            <summary>{uiText('评论 #', 'Comment #')}{comment.id} {uiText('内容已变化', 'Content changed')}</summary>
            <div><small>{uiText('创建子任务时', 'At creation')}</small><p>{comment.captured_body || '（空内容或已删除）'}</p></div>
            <div><small>{uiText('当前来源', 'Current source')}</small><p>{comment.deleted ? uiText('评论已删除', 'Comment deleted') : comment.current_body || '（空内容）'}</p></div>
            {comment.captured_attachments?.length ? <div><small>{uiText('创建子任务时的附件', 'Attachments at creation')}</small><ul>{comment.captured_attachments.map((attachment) => {
              const copyId = task.source_context!.attachment_copies?.[attachment.id];
              return <li key={attachment.id}><a href={copyId ? `/api/tasks/${task.id}/attachments/${copyId}/download` : commentAttachmentDownloadUrl(task.source_context!.snapshot.source_task.id, attachment.id)}>{attachment.filename}</a></li>;
            })}</ul></div> : null}
            {comment.current_attachments?.length ? <div><small>{uiText('当前附件', 'Current attachments')}</small><ul>{comment.current_attachments.map((attachment) => <li key={attachment.id}><a href={commentAttachmentDownloadUrl(task.source_context!.snapshot.source_task.id, attachment.id)}>{attachment.filename}</a></li>)}</ul></div> : null}
          </details>)}
          {task.source_context.change_details.added_comments.map((comment) => <p className="task-source-context-current" key={comment.id}>{uiText('新增评论 #', 'New comment #')}{comment.id}：{comment.body}</p>)}
          {task.source_context.change_details.removed_comment_ids.map((id) => <p className="task-source-context-current" key={id}>{uiText('评论 #', 'Comment #')}{id} {uiText('已从当前线程移除', 'Removed from this thread')}</p>)}
          <details className="task-source-context-snapshot">
            <summary>{uiText('查看冻结内容（', 'View snapshot (')}{task.source_context.snapshot.comment_thread.length} {uiText('条评论）', ' comments)')}</summary>
            {task.source_context.snapshot.source_task.description && <p>{task.source_context.snapshot.source_task.description}</p>}
            {!!task.source_context.snapshot.source_task.attachments?.length && <ul className="task-source-dialog-comment-attachments" aria-label={uiText('冻结的来源任务附件', 'Source task attachments at creation')}>{task.source_context.snapshot.source_task.attachments.map((attachment) => {
              const copyId = task.source_context!.attachment_copies?.[attachment.id];
              return <li key={attachment.id}><a href={copyId ? `/api/tasks/${task.id}/attachments/${copyId}/download` : `/api/tasks/${task.source_context!.snapshot.source_task.id}/attachments/${attachment.id}/download`}>{attachment.filename}</a></li>;
            })}</ul>}
            <ol>{task.source_context.snapshot.comment_thread.map((comment) => <li key={comment.id}>
              <small>{comment.author_kind === 'agent' ? `Agent #${comment.author_id}` : comment.author_id}</small>
              <p>{comment.deleted ? uiText('评论已删除', 'Comment deleted') : comment.body || '（空内容）'}</p>
              {!!comment.attachments?.length && <ul className="task-source-dialog-comment-attachments">{comment.attachments.map((attachment) => {
                const copyId = task.source_context!.attachment_copies?.[attachment.id];
                return <li key={attachment.id}><a href={copyId ? `/api/tasks/${task.id}/attachments/${copyId}/download` : commentAttachmentDownloadUrl(task.source_context!.snapshot.source_task.id, attachment.id)}>{attachment.filename}</a><small>{attachment.size_bytes.toLocaleString()} {uiText('字节', 'bytes')}</small></li>;
              })}</ul>}
            </li>)}</ol>
          </details>
        </section>}
        <section className="task-properties-card task-parent-card"><h2>{uiText('父任务', 'Parent task')}</h2>{!task.parent_id ? <span className="task-property-muted">{uiText('无父任务', 'No parent task')}</span> : parentTask && onOpenTask ? <button type="button" className="task-parent-link" onClick={() => onOpenTask(parentTask.id)}><span>{taskIdentifier(parentTask)}</span><strong>{parentTask.title}</strong><ExternalLink size={14} /></button> : <span className="task-property-muted">TASK-{task.parent_id} · 暂无访问权限或读取失败</span>}</section>
        <section className="task-properties-card task-execution-log" aria-label={uiText('执行日志', 'Execution log')}>
          <button type="button" className="task-log-heading" aria-expanded={logOpen} onClick={() => setLogOpen((open) => !open)}><span><History size={15} />{uiText('执行日志', 'Execution log')} <small>{runs.length}{activeRuns.length ? ` · ${activeRuns.length} 进行中` : ''}</small></span><ChevronDown size={15} className={logOpen ? '' : 'is-closed'} /></button>
          {logOpen && <>
            <section className="task-timeline" aria-label={uiText('活动时间线', 'Activity timeline')}>
              <div className="task-timeline-heading">
                <strong>{uiText('活动时间线', 'Activity timeline')}</strong>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ fontSize: 10.5, padding: '1px 6px', height: 20 }}
                    onClick={() => setHideSystemEvents((v) => !v)}
                  >
                    {hideSystemEvents ? uiText('显示系统动态', 'Show system events') : uiText('折叠系统动态', 'Hide system events')}
                  </button>
                  <span>{timelineTotal} {uiText('条', 'records')}</span>
                </div>
              </div>
              {timelineError && <p className="task-timeline-error" role="alert">{timelineError}<button type="button" className="task-timeline-retry" onClick={() => setTimelineReloadKey((key) => key + 1)}>{uiText('重试', 'Retry')}</button></p>}
              {timelineLoading && !timelineEvents.length
                ? <p className="task-log-empty" role="status">{uiText('正在读取活动记录…', 'Loading activity…')}</p>
                : timelineEvents.length ? <ol className="task-timeline-list">{timelineEvents.filter((event) => !hideSystemEvents || event.type !== 'status').map((event) => {
                  const actor = event.actor?.kind === 'system' ? '系统'
                    : event.actor?.kind === 'agent'
                      ? agents.find((agent) => String(agent.id) === String(event.actor?.id))?.name || `Agent #${event.actor?.id}`
                      : event.actor?.id === currentUser?.id && currentUser?.name ? currentUser.name
                        : event.actor?.id || '运行记录';
                  const eventLabel = event.type === 'status' ? '状态变更'
                    : event.type === 'comment' ? '评论'
                      : event.type === 'run' ? '运行' : '执行';
                  const isLinkable = event.type === 'comment' || event.type === 'run' || event.type === 'execution';
                  return <li key={event.id} className={`task-timeline-item is-${event.type}`}>
                    <div className="task-timeline-item-heading"><span>{eventLabel}</span><time>{dateTime(event.occurred_at)}</time></div>
                    <small className="task-timeline-actor">{actor}</small>
                    {event.type === 'run' && typeof event.data.summary === 'string'
                      ? <><span>{runLabels[String(event.data.status)] || '运行记录'}</span><ReadableContent content={event.data.summary}><p>{event.data.summary}</p></ReadableContent></>
                      : <ReadableContent content={timelineEventText(event) || '（空内容）'}><p>{timelineEventText(event) || '（空内容）'}</p></ReadableContent>}
                    {isLinkable && <button type="button" className="task-timeline-link" onClick={() => openTimelineTarget(event)}>
                      {event.type === 'comment' ? uiText('查看讨论', 'View discussion') : uiText('查看执行记录', 'View runs')}
                    </button>}
                  </li>;
                })}</ol> : <p className="task-log-empty">{uiText('暂无活动记录。', 'No activity.')}</p>}
              {timelineHasMore && <button type="button" className="task-log-past-toggle" disabled={timelineLoadingMore} onClick={() => void loadMoreTimeline()}>
                {timelineLoadingMore ? uiText('加载中…', 'Loading…') : uiText('加载更多动态', 'Load more activity')}
              </button>}
            </section>
            <div className="task-timeline-run-divider"><span>{uiText('运行详情', 'Run details')}</span></div>
            {runs.length ? <>
            {!!activeRuns.length && <ol className="task-log-list">{activeRuns.map(renderRun)}</ol>}
            {!!pastRuns.length && <><button type="button" className="task-log-past-toggle" aria-expanded={showPastRuns} onClick={() => setShowPastRuns((open) => !open)}>{showPastRuns ? uiText('收起历史运行', 'Hide past runs') : `查看历史运行 (${pastRuns.length})`}</button>{showPastRuns && <><ol className="task-log-list">{pastRuns.slice(0, pastRunPage * 8).map(renderRun)}</ol>{pastRuns.length > pastRunPage * 8 && <button type="button" className="task-log-past-toggle" onClick={() => setPastRunPage((page) => page + 1)}>{uiText('加载更多', 'Load more')}</button>}</>}</>}
            </> : <p className="task-log-empty">暂无执行日志。任务被派发后会在这里留下运行记录。</p>}
          </>}
        </section>
        {!!task.evidence?.length && <section className="task-properties-card task-evidence-card"><h2>{uiText('验收依据', 'Acceptance criteria')}</h2><ul>{task.evidence.map((item, index) => <li key={`${item.ref || item.label}-${index}`}>{item.label || item.ref}</li>)}</ul></section>}
      </aside>
    </div>}
    {task && <ConfirmDialog open={deleteConfirmOpen} title={uiText('永久删除任务', 'Permanently delete task')}
      message="此操作不可撤销。评论和任务通知会被删除，未完成的运行会请求停止，未删除的子任务会解除父级关联。执行记录会等待运行停止后保留。"
      danger onCancel={() => setDeleteConfirmOpen(false)} onConfirm={() => void deleteTask()} />}
    {task && (
      <>
        <RunGanttModal
          open={ganttOpen}
          runs={runs}
          agentNameById={(agentId) => agents.find((a) => a.id === agentId)?.name || (agentId ? `Agent #${agentId}` : '运行')}
          onClose={() => setGanttOpen(false)}
        />
        <TaskUsageModal open={usageOpen} taskId={taskId} onClose={() => setUsageOpen(false)} />
        <TaskAiAssistantFab
          taskIdentifier={taskIdentifier(task)}
          taskTitle={task.title}
          taskStatus={taskStatusLabel(task.status, uiText)}
          runsCount={runs.length}
          unresolvedCommentsCount={comments.filter((c) => !c.deleted_at && !c.resolved).length}
          chatAgentId={chatAgentId}
          onInsertCommentDraft={(draft) => {
            commentKey.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
            setCommentDraft((prev) => (prev ? `${prev}\n${draft}` : draft));
            commentInputRef.current?.focus();
          }}
          onContinueChat={onContinueChat}
        />
      </>
    )}
    {sourceContextCommentId != null && <CommentSourceSubtaskDialog taskId={taskId} commentId={sourceContextCommentId}
      onCancel={() => setSourceContextCommentId(null)} onCreated={(childId) => {
        setSourceContextCommentId(null); setChildPage(1); void refresh(); onOpenTask?.(childId);
      }} />}
  </section>;
}

type CommentSourcePreview = {
  capture_token: string;
  source_task: { id: number; title: string; description: string; attachments: { id: string; filename: string; size_bytes: number }[] };
  anchor_comment_id: number;
  comment_thread: { id: number; author_kind: string; author_id: string; body: string; deleted: boolean; attachments?: { id: string; filename: string; size_bytes: number }[] }[];
};

function CommentSourceSubtaskDialog({ taskId, commentId, onCancel, onCreated }: {
  taskId: number; commentId: number; onCancel: () => void; onCreated: (childId: number) => void;
}) {
  const uiText = useTranslation();
  const [preview, setPreview] = useState<CommentSourcePreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    fetch(`/api/tasks/${taskId}/comments/${commentId}/subtask-preview`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}', signal: controller.signal,
    }).then(async (response) => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '来源预览读取失败');
      if (!controller.signal.aborted) setPreview(data);
    }).catch((caught: unknown) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : '来源预览读取失败');
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [taskId, commentId, reloadKey]);

  const create = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!preview || !title.trim() || busy) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/tasks/${taskId}/comments/${commentId}/subtasks`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ capture_token: preview.capture_token, title: title.trim(), description }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '创建子任务失败');
      onCreated(data.task.id);
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : '创建子任务失败');
    } finally { setBusy(false); }
  };

  return <div className="task-source-dialog-backdrop" role="presentation" onMouseDown={(event) => {
    if (event.target === event.currentTarget && !busy) onCancel();
  }}>
    <section className="task-source-dialog" role="dialog" aria-modal="true" aria-labelledby="task-source-dialog-title">
      <header><div><h2 id="task-source-dialog-title">{uiText('从评论创建子任务', 'Create subtask from comment')}</h2><p>先检查将要冻结到子任务中的来源，再创建。</p></div>
        <button type="button" className="btn btn-sm" aria-label={uiText('关闭来源预览', 'Close source preview')} disabled={busy} onClick={onCancel}>{uiText('关闭', 'Close')}</button></header>
      {loading ? <p role="status" className="task-source-dialog-state">{uiText('正在读取来源上下文…', 'Loading source context…')}</p>
        : error && !preview ? <div className="task-source-dialog-error" role="alert">{error}<button type="button" className="btn btn-sm" onClick={() => setReloadKey((key) => key + 1)}>{uiText('重试预览', 'Retry preview')}</button></div>
          : preview && <form onSubmit={create}>
            <div className="task-source-dialog-preview">
              <strong>{preview.source_task.title}</strong><span>{uiText('锚点评论 #', 'Anchor comment #')}{preview.anchor_comment_id} · {preview.comment_thread.length} {uiText('条评论', 'comments')}</span>
              {preview.source_task.description && <p>{preview.source_task.description}</p>}
              <ol>{preview.comment_thread.map((comment) => <li key={comment.id}>
                <small>{comment.author_kind === 'agent' ? `Agent #${comment.author_id}` : comment.author_id}</small>
                <p>{comment.deleted ? uiText('评论已删除', 'Comment deleted') : comment.body || '（空内容）'}</p>
                {!!comment.attachments?.length && <ul className="task-source-dialog-comment-attachments">{comment.attachments.map((attachment) => <li key={attachment.id}><a href={commentAttachmentDownloadUrl(taskId, attachment.id)}>{attachment.filename}</a><small>{attachment.size_bytes.toLocaleString()} {uiText('字节', 'bytes')}</small></li>)}</ul>}
              </li>)}</ol>
              {!!preview.source_task.attachments.length && <div className="task-source-dialog-attachments">
                <strong>{uiText('将复制', 'Will copy')} {preview.source_task.attachments.length} {uiText('个来源任务附件', 'source task attachments')}</strong>
                <ul>{preview.source_task.attachments.map((attachment) => <li key={attachment.id}>
                  <span>{attachment.filename}</span><small>{attachment.size_bytes.toLocaleString()} {uiText('字节', 'bytes')}</small>
                </li>)}</ul>
              </div>}
            </div>
            <label htmlFor="task-source-child-title">{uiText('子任务标题', 'Subtask title')}</label>
            <input id="task-source-child-title" autoFocus maxLength={255} required value={title} onChange={(event) => setTitle(event.target.value)} />
            <label htmlFor="task-source-child-description">{uiText('子任务说明（可选）', 'Subtask description (optional)')}</label>
            <textarea id="task-source-child-description" rows={3} value={description} onChange={(event) => setDescription(event.target.value)} />
            {error && <p className="task-source-dialog-error" role="alert">{error}<button type="button" className="btn btn-sm" onClick={() => setReloadKey((key) => key + 1)}>{uiText('重新预览', 'Refresh preview')}</button></p>}
            <footer><button type="button" className="btn btn-sm" disabled={busy} onClick={onCancel}>{uiText('取消', 'Cancel')}</button>
              <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !title.trim()}>{busy ? uiText('正在创建…', 'Creating…') : uiText('创建子任务并保存来源', 'Create subtask and save source')}</button>
            </footer>
          </form>}
    </section>
  </div>;
}
