import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, FileText, Bot, Clock, MessageSquare, ExternalLink, ChevronDown, ChevronRight, Network, Plus, ClipboardList, Search, CalendarDays, Flag, RefreshCw } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { useProjects } from '../stores/projects';
import { useAgents } from '../stores/agents';
import ChatWindow from '../components/ChatWindow';
import EntityBreakdownPanel from '../components/EntityBreakdownPanel';
import Pagination from '../components/ui/Pagination';
import { useClientPagination } from '../components/ui/useClientPagination';
import { STATUS_LABEL, type TaskStatus } from '../stores/collab';

interface Props { projectId: number; onBack: () => void; onSelectTask?: (id: number) => void; onNavigateAgent?: (agent: any) => void; }

const PROJECT_TABS = ['overview', 'tasks', 'chat', 'agent', 'orchestration', 'monitor', 'history'] as const;
const PROJECT_TAB_LABELS: Record<(typeof PROJECT_TABS)[number], string> = {
  overview: '概览', tasks: '项目任务', chat: '对话', agent: 'Agent', orchestration: '场景', monitor: '监控', history: '历史',
};

export default function ProjectDetail({ projectId, onBack, onSelectTask, onNavigateAgent }: Props) {
  const { projects, fetchProjects } = useProjects();
  const { agents, fetchAgents } = useAgents();
  const [projectSquads, setProjectSquads] = useState<any[]>([]);
  const [projectTeams, setProjectTeams] = useState<any[]>([]);

  const [tab, setTab] = useState<(typeof PROJECT_TABS)[number]>('overview');
  const loadedAgentDetails = useRef(new Set<number>());

  // 衍生：项目 + 绑定 Agent（提前计算，供 useEffect 使用）
  const project = projects.find(p => p.id === projectId);
  const projectLeadAgentId = project?.lead_kind === 'agent' ? Number(project.lead_id)
    : project?.lead_kind === 'team' ? Number(projectTeams.find((team) => String(team.id) === String(project.lead_id))?.leader_agent_id)
    : project?.lead_kind === 'squad' ? Number(projectSquads.find((s) => String(s.id) === String(project.lead_id))?.leader_agent_id)
      : null;
  const boundAgent = project ? agents.find(a => a.id === (project.agent_id || projectLeadAgentId)) : undefined;
  const orchId = project?.orchestration_id ?? null;          // 闭包内重新收窄用

  // Agent tab: 消耗数据 + 会话
  const [breakdown, setBreakdown] = useState<any>(null);
  const [sessions, setSessions] = useState<any[]>([]);
  const [orchInfo, setOrchInfo] = useState<any>(null);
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
  const [projectTasks, setProjectTasks] = useState<any[]>([]);
  const [taskTitle, setTaskTitle] = useState('');
  const [taskDescription, setTaskDescription] = useState('');
  const [taskSaving, setTaskSaving] = useState(false);
  const [taskError, setTaskError] = useState('');
  const [taskLoading, setTaskLoading] = useState(false);
  const [showTaskComposer, setShowTaskComposer] = useState(false);
  const [taskSearch, setTaskSearch] = useState('');
  const [taskStatusFilter, setTaskStatusFilter] = useState('all');
  const filteredProjectTasks = useMemo(() => projectTasks.filter((task: any) => {
    const query = taskSearch.trim().toLowerCase();
    const matchesText = !query || [task.title, task.description, task.assignee_id]
      .some((value) => String(value || '').toLowerCase().includes(query));
    return matchesText && (taskStatusFilter === 'all' || task.status === taskStatusFilter);
  }), [projectTasks, taskSearch, taskStatusFilter]);
  const taskPagination = useClientPagination(filteredProjectTasks, 10, `${projectId}:${taskSearch}:${taskStatusFilter}`);

  const refreshProjectTasks = () => {
    setTaskError('');
    setTaskLoading(true);
    return fetch(`/api/tasks?project_id=${projectId}&limit=500`)
    .then((r) => r.ok ? r.json() : Promise.reject(new Error('项目任务读取失败')))
    .then((d) => setProjectTasks(d.tasks || []))
    .catch((e) => setTaskError(e.message || '项目任务读取失败'))
    .finally(() => setTaskLoading(false));
  };

  useEffect(() => { if (tab === 'tasks') void refreshProjectTasks(); }, [tab, projectId]);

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
    fetch('/api/squads').then((r) => r.json()).then((d) => setProjectSquads(d.squads || [])).catch(() => setProjectSquads([]));
    fetch('/api/teams').then((r) => r.json()).then((d) => setProjectTeams(d.teams || [])).catch(() => setProjectTeams([]));
  }, []);

  const sendChatMessage = (content: string) => {
    if (!boundAgent) { setChatError('项目未指定默认 Agent 或团队负责人。可从项目任务中选择负责人执行。'); return; }
    setChatLoading(true); setChatError(null);
    const tempMsg = { id: Date.now(), role: 'user', content, status: 'done', created_at: new Date().toISOString() };
    setChatMessages(prev => [...prev, tempMsg]);
    fetch('/api/agents/' + boundAgent.id + '/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content, conversation_id: chatConversationId, project_id: projectId }),
    }).then(r => r.json()).then(d => {
      if (d.ok) {
        setChatMessages(prev => prev.filter(m => m.id !== tempMsg.id).concat([d.user_message, d.agent_message]));
        setChatConversationId(d.conversation_id);
        if (d.agent_message?.status === 'error') setChatError(d.agent_message.content);
      } else {
        setChatMessages(prev => prev.filter(m => m.id !== tempMsg.id));
        setChatError(d.detail || '发送失败');
      }
      setChatLoading(false);
    }).catch(() => { setChatLoading(false); setChatError('网络错误'); });
  };

  if (!project) return <div style={{ padding: 40, color: 'var(--text-weak)' }}>加载中...</div>;

  return (
    <div style={{ padding: 24, height: '100%', overflow: 'auto' }}>
      {/* 头部 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16 }}>
        <button onClick={onBack} style={{ padding: 6, background: 'none', border: 'none', cursor: 'pointer', color: 'var(--color-text-secondary)' }}><ArrowLeft size={18} /></button>
        <FileText size={20} color="var(--color-primary)" />
        <h1 style={{ fontFamily: 'var(--font-display)', fontSize: 22, fontWeight: 600, margin: 0, flex: 1 }}>{project.name}</h1>
        <span className="chip">负责人 · {project.lead_name || boundAgent?.name || (project.lead_kind && project.lead_id ? `${project.lead_kind} ${project.lead_id}` : '未设置')}</span>
      </div>

      {/* Tab 导航 */}
      <div role="tablist" aria-label="项目详情分区" style={{ display: 'flex', gap: 4, marginBottom: 12, borderBottom: '1px solid var(--border)', overflowX: 'auto' }}>
        {PROJECT_TABS.map((t, index) => (
          <button key={t} id={`project-tab-${t}`} role="tab" aria-controls={`project-panel-${t}`}
                  aria-selected={tab === t} tabIndex={tab === t ? 0 : -1}
                  className={`btn btn-ghost btn-sm${tab === t ? ' active' : ''}`}
                  style={{ color: tab === t ? 'var(--blue)' : 'var(--text-secondary)',
                    fontWeight: tab === t ? 600 : 400, borderBottom: tab === t ? '2px solid var(--blue)' : '2px solid transparent', borderRadius: 0 }}
                  onClick={() => setTab(t)}
                  onKeyDown={(event) => {
                    let next: number | null = null;
                    if (event.key === 'ArrowRight') next = (index + 1) % PROJECT_TABS.length;
                    else if (event.key === 'ArrowLeft') next = (index + PROJECT_TABS.length - 1) % PROJECT_TABS.length;
                    else if (event.key === 'Home') next = 0;
                    else if (event.key === 'End') next = PROJECT_TABS.length - 1;
                    if (next === null) return;
                    event.preventDefault();
                    setTab(PROJECT_TABS[next]);
                    document.getElementById(`project-tab-${PROJECT_TABS[next]}`)?.focus();
                  }}>
            {PROJECT_TAB_LABELS[t]}
          </button>
        ))}
      </div>

      {/* Tab 内容 */}
      {tab === 'overview' && (
        <div id="project-panel-overview" role="tabpanel" aria-labelledby="project-tab-overview" style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 640 }}>
          {/* 需求 */}
          <div style={{ background: 'var(--bg-card, #181a1f)', borderRadius: 8, padding: 16, border: '1px solid var(--border-normal, #2a2d35)' }}>
            <h3 style={{ fontSize: 13, fontWeight: 600, margin: '0 0 8px 0', display: 'flex', alignItems: 'center', gap: 6 }}><FileText size={14} /> 需求文档</h3>
            <div style={{ fontSize: 13, color: 'var(--color-text)', lineHeight: 1.6, whiteSpace: 'pre-wrap', maxHeight: 200, overflow: 'auto' }}>
              {project.parsed_summary || project.requirement_raw || '暂无需求'}
            </div>
          </div>

          {/* 项目负责人与默认执行 Agent（可选） */}
          <div style={{ background: 'var(--bg-card, #181a1f)', borderRadius: 8, padding: 16, border: '1px solid var(--border-normal, #2a2d35)' }}>
            <h3 style={{ fontSize: 13, fontWeight: 600, margin: '0 0 12px 0', display: 'flex', alignItems: 'center', gap: 6 }}><Bot size={14} /> 默认执行 Agent</h3>
            {boundAgent ? (
              <>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
                  <Bot size={16} color="var(--color-primary)" />
                  <div>
                    <div style={{ fontSize: 14, fontWeight: 600, fontFamily: 'var(--font-mono)', color: 'var(--color-text)' }}>{boundAgent.name}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-dim)', marginTop: 2 }}>{boundAgent.model_name} · {boundAgent.runtime} · token 上限: {(boundAgent.token_hard_limit || 0).toLocaleString()}</div>
                  </div>
                </div>

              </>
            ) : (
              <div style={{ fontSize: 12, color: 'var(--text-dim)', textAlign: 'center', padding: 12 }}>项目可以不设默认执行 Agent；任务可单独指派给成员、Agent 或团队。</div>
            )}
          </div>

          {/* 时间 */}
          <div style={{ fontSize: 11, color: 'var(--color-text-dim)', display: 'flex', alignItems: 'center', gap: 4 }}><Clock size={12} /> 创建于 {project.created_at?.slice(0, 19)}</div>
        </div>
      )}

      {tab === 'tasks' && (
        <section id="project-panel-tasks" role="tabpanel" aria-labelledby="project-tab-tasks" className="project-task-page">
          <header className="project-task-heading">
            <div className="project-task-title">
              <div><h2>项目任务</h2><p>任务、负责人和执行进度集中在这里。</p></div>
            </div>
            <div className="project-task-actions">
              <span className="project-task-total">共 {projectTasks.length} 项</span>
              <button type="button" className="btn project-task-refresh" onClick={() => void refreshProjectTasks()} disabled={taskLoading} aria-label="刷新项目任务"><RefreshCw size={14} />刷新</button>
              <button type="button" className="btn btn-primary" onClick={() => setShowTaskComposer((value) => !value)} aria-expanded={showTaskComposer}>
                <Plus size={14} /> {showTaskComposer ? '收起' : '新建任务'}
              </button>
            </div>
          </header>

          {showTaskComposer && <div className="project-task-composer">
            <div className="project-task-composer-copy"><strong>新建项目任务</strong><span>创建后可在任务详情中查看运行记录与相关属性。</span></div>
            <div className="project-task-composer-fields">
              <input className="input" aria-label="任务标题" placeholder="任务标题" value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
              <input className="input" aria-label="任务说明" placeholder="补充说明（可选）" value={taskDescription} onChange={(e) => setTaskDescription(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') void createProjectTask(); }} />
              <button type="button" className="btn btn-primary" onClick={() => void createProjectTask()} disabled={!taskTitle.trim() || taskSaving}>{taskSaving ? '创建中…' : '创建任务'}</button>
            </div>
          </div>}

          {taskError && <p role="alert" className="project-task-error">{taskError}</p>}
          <div className="project-task-toolbar">
            <label className="project-task-search"><Search size={15} /><input aria-label="搜索项目任务" placeholder="搜索标题、说明或负责人" value={taskSearch} onChange={(e) => setTaskSearch(e.target.value)} /></label>
            <label className="project-task-status-filter"><span>状态</span><select className="input" aria-label="按状态筛选任务" value={taskStatusFilter} onChange={(e) => setTaskStatusFilter(e.target.value)}>
              <option value="all">全部状态</option>
              {(Object.entries(STATUS_LABEL) as [TaskStatus, string][]).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            <span className="project-task-result-count">显示 {filteredProjectTasks.length} 项</span>
          </div>

          {taskLoading ? <div className="project-task-empty"><span className="spinner" /> 正在加载项目任务…</div>
            : filteredProjectTasks.length === 0 ? <div className="project-task-empty"><ClipboardList size={26} /><strong>{projectTasks.length ? '没有符合条件的任务' : '这个项目还没有任务'}</strong><span>{projectTasks.length ? '调整搜索词或状态筛选。' : '点击“新建任务”添加第一项工作。'}</span></div>
            : <div className="project-task-table-wrap"><table className="project-task-table">
              <thead><tr><th>任务</th><th>状态</th><th>负责人</th><th>优先级</th><th>截止日期</th><th>最近更新</th><th><span className="sr-only">打开</span></th></tr></thead>
              <tbody>{taskPagination.items.map((task: any) => <tr key={task.id}>
                <td><button type="button" className="project-task-open" onClick={() => onSelectTask?.(task.id)}><span className="project-task-number">TASK-{task.id}</span><strong>{task.title}</strong>{task.description && <small>{task.description}</small>}</button></td>
                <td><span className={`project-task-status status-${task.status}`}>{STATUS_LABEL[task.status as TaskStatus] || task.status}</span></td>
                <td><span className={`project-task-assignee${task.assignee_id ? '' : ' is-unassigned'}`}>{task.assignee_kind === 'agent' ? (agents.find((agent) => String(agent.id) === String(task.assignee_id))?.name || `Agent ${task.assignee_id}`) : task.assignee_kind === 'team' ? (projectTeams.find((team) => String(team.id) === String(task.assignee_id))?.name || `团队 ${task.assignee_id}`) : task.assignee_kind === 'member' ? `成员 ${task.assignee_id}` : task.assignee_kind === 'squad' ? `小队 ${task.assignee_id}` : '未指派'}</span></td>
                <td><span className={`project-task-priority priority-${task.priority >= 70 ? 'high' : task.priority < 30 ? 'low' : 'normal'}`}><Flag size={12} />{task.priority >= 70 ? '高' : task.priority < 30 ? '低' : '普通'}</span></td>
                <td><span className="project-task-date">{task.due_date ? <><CalendarDays size={13} />{task.due_date}</> : '—'}</span></td>
                <td><span className="project-task-date">{task.updated_at ? new Date(task.updated_at).toLocaleDateString() : '—'}</span></td>
                <td><button type="button" className="project-task-arrow" aria-label={`打开任务 ${task.title}`} onClick={() => onSelectTask?.(task.id)}>↗</button></td>
              </tr>)}</tbody>
            </table></div>}
          {!taskLoading && filteredProjectTasks.length > 0 && <Pagination {...taskPagination} pageSize={10} onPageChange={taskPagination.setPage} />}
        </section>
      )}

      <div id="project-panel-chat" role="tabpanel" aria-labelledby="project-tab-chat"
           hidden={tab !== 'chat'} style={{ height: 'calc(100vh - 200px)', minHeight: 400 }}>
          {boundAgent ? (
            <ChatWindow
              agentId={boundAgent.id}
              agentName={boundAgent.name}
              messages={chatMessages}
              loading={chatLoading}
              error={chatError}
              onSend={sendChatMessage}
              onRetry={() => setChatError(null)}
              extraHeader={
                <span style={{ fontSize: 11, color: 'var(--text-dim)', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <MessageSquare size={12} /> 项目专属对话 · Agent: {boundAgent.name}
                </span>
              }
            />
          ) : (
            <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-dim)' }}>
              <MessageSquare size={48} style={{ marginBottom: 16, opacity: 0.3 }} />
              <p style={{ fontSize: 14, margin: '0 0 8px' }}>项目没有默认对话 Agent</p>
              <p style={{ fontSize: 12, margin: 0 }}>项目任务可单独设置负责人；项目负责人可作为默认派发目标。</p>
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
                      {boundAgent.model_name} · {boundAgent.runtime} · token 上限: {(boundAgent.token_hard_limit || 0).toLocaleString()}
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
                  <div><span style={metricLabel}>总消耗</span><span style={metricVal}>{breakdown.total_tokens?.toLocaleString()} tokens</span></div>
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
                        {expanded.has('agent-' + ag.entity_id) ? <><ChevronDown size={14} /> 收起</> : <><ChevronRight size={14} /> 展开</>}
                      </div>
                    </div>
                    {expanded.has('agent-' + ag.entity_id) && ag.buckets?.length > 0 && (
                      <div style={{ marginTop: 8, height: 160 }}>
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={ag.buckets.map((b: any) => ({ time: new Date(b.ts * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }), tokens: b.tokens }))}>
                            <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#888' }} />
                            <YAxis tick={{ fontSize: 10, fill: '#888' }} />
                            <Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151', borderRadius: 6, fontSize: 12, color: '#f1f5f9' }} />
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
                            {expanded.has('subagent-' + ag.entity_id) ? <><ChevronDown size={14} /> 收起</> : <><ChevronRight size={14} /> 展开</>}
                          </div>
                        </div>
                        {expanded.has('subagent-' + ag.entity_id) && ag.buckets?.length > 0 && (
                          <div style={{ marginTop: 8, height: 140 }}>
                            <ResponsiveContainer width="100%" height="100%">
                              <BarChart data={ag.buckets.map((b: any) => ({ time: new Date(b.ts * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }), tokens: b.tokens }))}>
                                <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#888' }} />
                                <YAxis tick={{ fontSize: 10, fill: '#888' }} />
                                <Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151', borderRadius: 6, fontSize: 12, color: '#f1f5f9' }} />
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
                <div style={{ textAlign: 'center', padding: 20, color: 'var(--text-dim)', fontSize: 12 }}>暂无消耗数据</div>
              )}
            </div>

            {/* 会话记录 */}
            <div style={panel}>
              <h3 style={sectionTitle}>📜 本项目会话记录（{sessions.length} 条）</h3>
              {sessions.length > 0 ? (
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                  <thead><tr style={{ borderBottom: '1px solid var(--color-border)' }}>
                    <th style={th}>时间</th><th style={th}>模型</th><th style={{ ...th, textAlign: 'right' }}>Token</th><th style={th}>状态</th>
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
        <div id="project-panel-orchestration" role="tabpanel" aria-labelledby="project-tab-orchestration" style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 700 }}>
          {orchId ? (
            <>
              {orchInfo && (
                <div style={panel}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <h3 style={{ ...sectionTitle, margin: 0 }}>
                      <Network size={14} color="#a855f7" style={{ marginRight: 6 }} />
                      {orchInfo.name}
                    </h3>
                    <a href={`/orchestration/${orchId}/edit`} style={{ padding: '6px 14px', fontSize: 11, background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 4 }}>
                      <ExternalLink size={12} /> 查看详情
                    </a>
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--text-dim)', marginTop: 8 }}>
                    {orchInfo.status} · {orchInfo.agent_count} Agents · 优先级 {orchInfo.priority}
                  </div>
                </div>
              )}
              <EntityBreakdownPanel entityType="orchestration" entityId={orchId} entityName={orchInfo?.name || '编排组'} />
            </>
          ) : (
            <div style={{ textAlign: 'center', padding: 60, color: 'var(--text-dim)' }}>
              <Network size={48} style={{ marginBottom: 16, opacity: 0.3 }} />
              <p style={{ fontSize: 14, margin: '0 0 8px' }}>项目未绑定编排组</p>
              <p style={{ fontSize: 12, margin: 0 }}>创建项目时可选择绑定编排组，或联系管理员绑定</p>
            </div>
          )}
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

const btn1: React.CSSProperties = { padding: '6px 14px', background: 'var(--color-primary)', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 12, display: 'flex', alignItems: 'center', gap: 4 };
const btnDanger: React.CSSProperties = { padding: '6px 14px', background: 'var(--color-danger)', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', fontSize: 12, display: 'flex', alignItems: 'center', gap: 4 };

// Agent tab styles
const panel: React.CSSProperties = { background: 'var(--bg-card, #181a1f)', borderRadius: 8, padding: 16, border: '1px solid var(--border-normal, #2a2d35)' };
const sectionTitle: React.CSSProperties = { fontSize: 13, fontWeight: 600, margin: '0 0 12px 0', color: 'var(--color-text)' };
const metricLabel: React.CSSProperties = { fontSize: 10, color: 'var(--text-dim)', display: 'block', marginBottom: 2 };
const metricVal: React.CSSProperties = { fontSize: 18, fontFamily: 'var(--font-mono)', fontWeight: 600, color: 'var(--color-text)', display: 'block' };
const tag: React.CSSProperties = { fontSize: 10, padding: '3px 8px', borderRadius: 3, background: 'var(--bg-input)', color: 'var(--text-secondary)', border: '1px solid var(--color-border)' };
const th: React.CSSProperties = { padding: '6px 8px', textAlign: 'left', color: 'var(--text-dim)', fontWeight: 500, fontSize: 10 };
const td: React.CSSProperties = { padding: '4px 8px', fontSize: 11, color: 'var(--text-secondary)' };
