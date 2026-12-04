/* ==========================================================================
   AgentFlow Tri-Platform Interactive Prototype — 100% Feature Parity Edition
   Style: 明亮清爽协作风 (Notion × 飞书 Warm Alabaster)
   Navigation: Exact 7 Groups · 23 Independent Pages + 4 Workspace Controls
   Platforms: Web | Desktop (Tabs + Split View + Daemon Bar) | Mobile (390×812)
   ========================================================================== */

(function () {
  'use strict';

  const ICONS = {
    home: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>',
    projects: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/></svg>',
    tasks: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><line x1="9" y1="4" x2="9" y2="20"/><line x1="15" y1="4" x2="15" y2="20"/></svg>',
    tags: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>',
    inbox: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/></svg>',
    teams: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
    chat: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    agents: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/><line x1="8" y1="16" x2="8" y2="16"/><line x1="16" y1="16" x2="16" y2="16"/></svg>',
    tools: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>',
    orch: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><circle cx="5" cy="6" r="3"/><circle cx="19" cy="6" r="3"/><circle cx="12" cy="18" r="3"/><path d="M8 6h8"/><path d="M6.5 8.5 10.5 15.5"/><path d="M17.5 8.5 13.5 15.5"/></svg>',
    radio: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="2"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49m-8.48-.01a6 6 0 0 1 0-8.49m11.31-2.82a10 10 0 0 1 0 14.14m-14.14 0a10 10 0 0 1 0-14.14"/></svg>',
    auto: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 15"/></svg>',
    runtime: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="7" rx="2"/><rect x="2" y="13" width="20" height="7" rx="2"/><line x1="6" y1="7.5" x2="6.01" y2="7.5"/><line x1="6" y1="16.5" x2="6.01" y2="16.5"/></svg>',
    monitor: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
    bell: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>',
    knowledge: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    memory: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a7 7 0 0 0-7 7c0 2.5 1.3 4.7 3.3 6 .4.3.7.8.7 1.3V18h6v-1.7c0-.5.3-1 .7-1.3 2-1.3 3.3-3.5 3.3-6a7 7 0 0 0-7-7z"/><line x1="9" y1="22" x2="15" y2="22"/></svg>',
    approval: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/></svg>',
    audit: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><circle cx="11.5" cy="14.5" r="2.5"/><path d="M13.25 16.25 15 18"/></svg>',
    security: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
    mail: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><rect x="2" y="4" width="20" height="16" rx="2"/><polyline points="22,6 12,13 2,6"/></svg>',
    settings: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    search: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    plus: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>',
    mic: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg>',
    split: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="12" y1="3" x2="12" y2="21"/></svg>',
    grid: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/></svg>',
    send: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>',
    close: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
    back: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="15 18 9 12 15 6"/></svg>',
    panel: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="15" y1="3" x2="15" y2="21"/></svg>',
    terminal: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>',
    paperclip: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>',
    more: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/></svg>'
  };

  // ── RE-ARCHITECTED 6 Cohesive Business Groups · Exact 23 Independent Pages ──
  const NAV_GROUPS = [
    { key: 'collab', title: '协同交付', items: [
      { id: 'home', label: '工作台', icon: 'home' },
      { id: 'chat', label: '对话中心', icon: 'chat', badgeKey: 'unreadChat' },
      { id: 'inbox', label: '收件箱', icon: 'inbox', badgeKey: 'unreadInbox' },
      { id: 'approvals', label: '审批', icon: 'approval', badgeKey: 'pendingApprovals' },
      { id: 'teams', label: '团队', icon: 'teams' }
    ]},
    { key: 'delivery', title: '项目与任务', items: [
      { id: 'projects', label: '项目', icon: 'projects' },
      { id: 'tasks', label: '任务', icon: 'tasks' },
      { id: 'task-statuses', label: '任务状态', icon: 'tags' }
    ]},
    { key: 'capabilities', title: '智能体与能力', items: [
      { id: 'agents', label: 'Agent', icon: 'agents' },
      { id: 'tools', label: '工具库', icon: 'tools' },
      { id: 'knowledge', label: '知识库', icon: 'knowledge' },
      { id: 'memory', label: '记忆中心', icon: 'memory' }
    ]},
    { key: 'execution', title: '编排与执行', items: [
      { id: 'orchestration', label: '场景', icon: 'orch' },
      { id: 'automations', label: '自动化', icon: 'auto' },
      { id: 'control-plane', label: 'Agent 管控', icon: 'radio' },
      { id: 'runtimes', label: '运行时', icon: 'runtime' }
    ]},
    { key: 'models', title: '模型与微调', items: [
      { id: 'decision-models', label: '决策模型目录', icon: 'memory' },
      { id: 'finetune', label: '微调工厂', icon: 'tools' }
    ]},
    { key: 'govern', title: '观测与系统治理', items: [
      { id: 'monitor', label: '监控', icon: 'monitor' },
      { id: 'alerts', label: '告警中心', icon: 'bell', badgeKey: 'alerts' },
      { id: 'users', label: '用户管理', icon: 'teams' },
      { id: 'audit', label: '审计日志', icon: 'audit' },
      { id: 'security', label: '安全策略', icon: 'security' }
    ]}
  ];

  const ALL_PERMISSIONS = [
    { key: 'project:read', label: '查看项目', desc: '查看项目列表、变更、文档内容', danger: false },
    { key: 'project:write', label: '编辑项目', desc: '修改配置、文件、门禁、工作流', danger: false },
    { key: 'project:delete', label: '删除产物/角色', desc: '允许删除变更、产物文件和专家角色', danger: true },
    { key: 'workflow:stop', label: '停止流程', desc: '允许中断正在执行的工作流', danger: true },
    { key: 'user:manage', label: '管理用户', desc: '允许创建、编辑、删除其他用户', danger: true },
    { key: 'audit:view', label: '查看审计日志', desc: '允许查看所有操作的审计记录', danger: true }
  ];

  const state = {
    platform: 'web',
    workspace: 'agentflow',
    workspaces: [
      { slug: 'agentflow', name: 'agentflow', prefix: 'WS', role: 'owner', desc: '研发协作工作区', unreadOther: false },
      { slug: 'multica-parity', name: 'multica-parity', prefix: 'MP', role: 'admin', desc: '功能对齐验收区', unreadOther: true },
      { slug: 'personal-lab', name: 'personal-lab', prefix: 'PL', role: 'owner', desc: '个人沙箱实验区', unreadOther: false }
    ],
    wsMembers: [
      { id: 'admin', name: 'Alex（你）', email: 'alex@company.dev', role: 'owner' },
      { id: 'linyue', name: '林悦', email: 'linyue@company.dev', role: 'admin' },
      { id: 'zhang', name: '张工', email: 'zhang@company.dev', role: 'member' },
      { id: 'wang', name: '王敏', email: 'wang@company.dev', role: 'member' }
    ],
    page: 'home',
    subpage: null, // { type: 'change'|'project'|'task-full'|'team-detail'|'squad-detail'|'agent-detail'|'agent-delete'|'tool'|'orch-canvas'|'apply-diff'|'trace'|'finetune-label', id? }
    sidebarCollapsed: false,
    desktopSplit: false,
    desktopSplitPage: 'tasks',
    daemonPopoverOpen: false,
    mobileChatInThread: false,
    mobileMoreOpen: false,

    // Projects
    projectSearch: '',
    projectDetailTab: 'overview', // overview|tasks|resources|members|memory|chat|agent|orchestration|monitor|history

    // Tasks
    taskView: 'board', // board|list|swimlane
    taskSwimlaneBy: 'project', // parent|project|assignee
    taskFilterAssignee: 'all',
    taskOnlyMine: false,
    taskHasAgent: false,
    taskScheduledOnly: false,
    taskSavedView: 'all',
    taskDetailTab: 'overview', // overview|runs|timeline|source

    // Teams (Unified Team — Squad 已彻底融合至团队)
    teamSearch: '',
    teamDetailSection: 'tasks', // tasks|members|execution|assets|settings
    teamActivityMode: 'members', // members|activity
    teamTaskStatusF: '',
    teamTaskAssigneeF: '',
    teamConfirmArchive: false,
    // Project Detail interactive state
    projEditAssign: false,
    projEditPlanning: false,
    projTransferOpen: false,
    projMemTab: 'entries', // entries|documents
    projMemShowForm: false,
    projMemPreviewDocId: null,
    // Knowledge Base (KnowledgeBase.tsx Parity + 4-Entity ACL Simulator)
    kbScope: 'external', // external|spaces|public
    kbAgentId: 'ag-codex',
    kbSearch: '',
    kbSelectedTag: '',
    aclViewKind: 'user', // user|project|team|agent
    aclViewId: 'admin',
    aclMatrixOpen: false,
    // Memory Center (Memory.tsx RSI Parity)
    memMainTab: 'memories', // memories|proposals
    memGovOpen: false,
    memShowWrite: false,
    memLayerF: '',
    memStatusF: '',
    memDomainF: '',
    memLifeF: '',
    memSelectedId: 101,
    memDecayDays: 90,
    propShowSurface: false,
    propShowCreate: false,
    propConfirmPublishId: null,

    // Agents (Exact 6 top tabs: overview|work|cap|set|memory|chat; Cap 5 sub; Set 7 sub)
    agentSearch: '',
    agentTab: 'overview',
    agentCapSub: 'prompt', // prompt|skills|mcp|integrations|knowledge
    agentSetSub: 'general', // general|access|env|cli|gates|probe|danger
    agentDirty: false,
    showPlatformPrompt: false,
    revealEnvSecret: false,

    // Chat (Strictly separate 1:1 DM with Decision Model options vs Group Chat with Group Voice)
    activeChatId: 'dm-codex',
    chatFilter: 'all',
    groupTab: 'chat', // chat|work|files|todo
    chatContextOpen: false,
    chatContextTab: 'settings',
    replyQuote: null, // { author, text }
    continuousVoice: false,
    consentResolved: false,
    groupTriggerMode: 'auto',
    decisionModelDefault: true,
    decisionModelOverride: null, // null | boolean

    // Control Plane (Exact 7 tabs)
    cpTab: 'agents', // agents|queue|reconcile|domains|scheduler|improvement|golden-sets

    // Orchestration
    orchSubView: 'canvas', // canvas|yaml
    selectedNodeId: 'n-review',
    selectedCanvas: '审查流水线 v3',

    // Tools / Approvals / Users / Monitor / Finetune / Security / Audit
    toolFilter: 'all',
    selectedSkillFile: 'SKILL.md',
    approvalFilter: 'pending',
    approvalSearch: '',
    monitorTab: 'all', // all|tools|agents|models|hits|projects
    monitorSessionFilter: 'all',
    ftDomain: 'core-engineering',
    ftDomainEnabled: true,
    ftTab: 'recipe', // recipe|batches|consents|history|evalsets|versions
    decisionOrchestrator: {
      agentId: 'ag-sys-orch',
      name: '内置 · 决策调度 Agent',
      enabled: true,
      editOpen: false,
      strategy: 'capability_first', // capability_first|latency_first|cost_first
      timeoutMs: 300,
      purpose: '平台内置元调度 Agent：在确定性权限与并发过滤后，读取各健康决策模型的「职责说明、作用域与阈值」，自动选择最匹配的决策模型执行推理；超时（>300ms）或低置信时自动级联云端模型或回退最低负载。',
      simInput: '把 WS-104 分派给当前最合适且空闲的 Agent 执行隔离 MySQL 回归',
      simResult: null
    },
    ftBaseModels: [
      { id: 'qwen3-4b-base', name: 'Qwen3-4B-Base', params: '4B', vram: '10 GB (LoRA)', fit: '推荐 · 路由与通用分诊', dest: '决策模型候选版' },
      { id: 'qwen3-1.7b', name: 'Qwen3-1.7B-Instruct', params: '1.7B', vram: '5 GB (LoRA)', fit: '超低延迟 · 私聊分诊 / 简单任务', dest: '决策模型候选版' },
      { id: 'qwen2.5-coder-7b', name: 'Qwen2.5-Coder-7B', params: '7B', vram: '16 GB (QLoRA)', fit: '功能与工具调用 / SQL 与代码规范内化', dest: 'Agent 专属微调模型' },
      { id: 'deepseek-r1-7b', name: 'DeepSeek-R1-Distill-7B', params: '7B', vram: '18 GB (QLoRA)', fit: '复杂门禁与高风险审核裁决', dest: '决策模型候选版' }
    ],
    ftCapabilities: [
      { id: 'cap-dispatch', name: '任务三轨派发与状态流转 Tool-Use 规范', kind: '功能轨迹', samples: 180, desc: '将状态变更触发入队、负责人三轨切换与证据闭环内化为结构化工具调用' },
      { id: 'cap-mysql', name: 'MySQL 幂等迁移与只读 SQL 安全检查', kind: '技能 SOP', samples: 120, desc: '禁止 DROP/ALTER，优先走 migrations.py 幂等迁移号与隔离库校验' },
      { id: 'cap-receipt', name: '多人多 Agent 群聊结构化回执卡输出', kind: '功能轨迹', samples: 95, desc: '严格区分 queued / running / succeeded 回执语义，杜绝假完成' },
      { id: 'cap-route-json', name: '决策路由归一化概率分布输出契约', kind: '路由协议', samples: 240, desc: '严格限定在 ≤26 个已授权候选 Agent ID 内输出总和为 1 的分布' }
    ],
    ftRecipe: {
      baseModelId: 'qwen3-4b-base',
      method: 'lora',
      rank: 16,
      epochs: 3,
      lr: '2e-4',
      targetKind: 'decision_model',
      taskName: 'agentflow_cap_kb_mem_v1',
      capIds: ['cap-dispatch', 'cap-mysql', 'cap-route-json'],
      kbIds: ['ks-1', 'ks-2', 'ms:proj-core'],
      memIds: [101, 102]
    },
    auditActionFilter: '',
    auditDaysFilter: '7',
    wsSettingsTab: 'basic',
    unreadInbox: 3,
    unackedAlerts: 2,
    // Rich Task Detail State (Multica × AgentFlow Parity)
    tdInspectorOpen: true,
    tdInspCollapsed: { props: false, parent: false, pr: false, runs: false, details: false },
    tdShowHistRuns: false,
    tdExpandedRuns: {},
    tdSysEventsOpen: false,
    tdCollapsedThreads: {},
    tdEditingTitle: false,
    tdEditingDesc: false,
    tdPinnedTasks: ['WS-104'],
    tdRunLogSearch: '',
    tdRunLogFilter: 'all',
    fabAiOpen: false,
    fabAiAgent: '架构师 · Codex',
    fabAiMsgs: [
      { role: 'agent', text: '我是你的 AgentFlow 上下文助手。打开任意任务详情页时，我可直接为你总结进展、诊断失败运行或拆分子任务。' }
    ],
    securityConfig: {
      taskPrefix: 'WS',
      tokenSoft: 80000,
      tokenHard: 100000,
      gatePre: '输入必须包含 workspace_id 与有效授权上下文',
      gatePost: '输出不得包含未脱敏密钥或越权数据',
      ioFilter: 'sanitize',
      auditEnabled: true
    },

    // Overlays
    drawer: null,
    modal: null,
    popover: null,
    cmdOpen: false,
    cmdQuery: '',

    // Datasets (100% DB-backed & Distributed — zero local .specs/ binding!)
    changes: [
      {
        id: 'CHG-204', title: '群任务派发与跨节点并发锁收敛', phase: '4-dev', nextPhase: '5-test', status: 'active',
        progress: '6/8', updated: '10 分钟前', gate: 'G2a 通过 4/4', revision: 'rev-14', leaseNode: 'api-cn-01 (Leader)',
        rawReq: '支持多人多 Agent 群聊内按任务编号派发给团队，在多副本 API 与远程执行器并发领取时通过数据库分布式锁保证不重复入队、不重复回执。',
        parsedTasks: [
          { id: 'T1', title: '任务派发幂等键与 run 级 MySQL 命名锁', mode: '自动 · Codex', status: 'done' },
          { id: 'T2', title: '跨节点 Redis SSE 群回执事件扇出', mode: '自动 · Hermes', status: 'in_progress' },
          { id: 'T3', title: '生产库迁移 209 人工门禁验收', mode: '人工 · Alex', status: 'waiting' }
        ],
        dbArtifacts: [
          { name: '需求解析结构树 (JSON)', ver: 'v4 · MySQL', etag: 'etag:9a4f1c' },
          { name: '分布式并发与锁设计方案', ver: 'v3 · 对象存储', etag: 'etag:7b2e80' },
          { name: '隔离集群回归验收报告', ver: 'v2 · MySQL', etag: 'etag:31c8d4' }
        ]
      },
      {
        id: 'CHG-209', title: '决策小模型分诊与多节点缓存失效', phase: '5-test', nextPhase: '6-review', status: 'blocked',
        progress: '11/14', updated: '4 分钟前', gate: 'G3 未过 3/4', revision: 'rev-22', leaseNode: 'api-cn-02 (Worker)',
        rawReq: '为 1:1 私聊接入轻量决策模型分诊，用户撤回授权或修改模型绑定后，所有分布式 API 副本须在 1 秒内失效缓存并 fail-closed。',
        parsedTasks: [
          { id: 'T1', title: 'chat_triage 绑定变更广播至 Redis 频道', mode: '自动 · Claude', status: 'done' },
          { id: 'T2', title: '多副本并发撤权压测验证', mode: '自动 · Codex', status: 'blocked' }
        ],
        dbArtifacts: [
          { name: '任务解析清单 (14 项)', ver: 'v5 · MySQL', etag: 'etag:c812aa' },
          { name: '撤权 Fencing 压测记录', ver: 'v1 · 对象存储', etag: 'etag:f0912b' }
        ]
      },
      {
        id: 'CHG-212', title: '三端明亮清爽协作界面与分布式态势升级', phase: '2a-ui-design', nextPhase: '3-task', status: 'active',
        progress: '4/4', updated: '刚刚', gate: '三端走查中', revision: 'rev-08', leaseNode: 'api-cn-01 (Leader)',
        rawReq: '按 Notion × 飞书暖白低噪美学重做 Web / 桌面 / 手机三端界面，完整保留 23 个独立页面并体现分布式集群与任务解析流程。',
        parsedTasks: [
          { id: 'T1', title: '全站 7 组 23 页功能零删减对齐', mode: '自动 · Codex', status: 'done' },
          { id: 'T2', title: '移除本地文件假设并补齐分布式态势视图', mode: '自动 · Codex', status: 'in_progress' }
        ],
        dbArtifacts: [
          { name: '三端设计 Token 与容器规范', ver: 'v6 · MySQL', etag: 'etag:4e8810' }
        ]
      }
    ],

    projects: [
      {
        id: 'proj-core', name: 'AgentFlow Core', slug: 'agentflow', ownerId: 'admin', owner: 'Alex（你）',
        leadKind: 'team', leadId: 'team-core', leadName: '核心研发团队',
        boundAgentId: 'ag-codex', boundAgent: '架构师 · Codex', visibility: 'public', planningStatus: 'in_progress', priority: 'urgent',
        startDate: '2026-10-20', dueDate: '2026-12-15',
        desc: '通用 Agent 编排引擎、MySQL 分布式迁移账本、权限门禁与群任务派发核心服务。',
        members: [
          { userId: 'linyue', name: '林悦', role: '项目成员' },
          { userId: 'zhang', name: '张工', role: '项目成员' }
        ],
        resources: [
          { id: 'res-1', type: 'github_repo', label: '主代码仓（任意执行器可检出）', position: 1, url: 'https://github.com/org/agentflow.git', ref: 'main', branch: 'main' },
          { id: 'res-2', type: 'local_directory', label: '远程构建节点工作区', position: 2, executor: 'exec-sh-gpu-01', path: '/srv/workspaces/agentflow', mode: 'worktree' }
        ],
        memorySpace: {
          id: 'MS-CORE', visibility: 'private',
          mountedAgents: ['ag-codex', 'ag-hermes'],
          mountedKnowledgeIds: ['ks-1', 'ks-2'],
          entries: [
            { id: 'me-1', title: '分布式锁与 MySQL 迁移纪律', updated: '2026-12-02', content: '所有 schema 变更必须经 migrations.py 幂等迁移；禁止修改已执行迁移脚本；运行期通过 MySQL 命名锁与 revision 乐观锁防重入。' },
            { id: 'me-2', title: '权限四键模型与越权 404 口径', updated: '2026-12-01', content: '跨工作区与未授权资源统一返回 404，写接口须同时做路由入口鉴权与中间件在途撤权复核。' }
          ],
          documents: [
            { id: 'md-1', name: '分布式执行器契约规范', filename: 'executor_contract_v2.pdf', sizeKb: 428.5, chunks: 14, status: 'indexed', desc: '远程执行器心跳、租约、worktree 隔离规范', preview: ['[片段 #1] 远程执行器通过一次性注册 Token 接入，在线心跳周期 5s，任务租约超时 90s 自动回收。', '[片段 #2] 每次 Agent 检索挂载项目记忆空间时，均实时复核当前调用方对空间的 owner/public 可见性，撤权立即生效。'] },
            { id: 'md-2', name: 'MySQL 迁移账本清单', filename: 'migration_ledger.md', sizeKb: 18.2, chunks: 4, status: 'indexed', desc: '001–209 迁移号台账与回滚说明', preview: ['[片段 #1] Migration 209：为群聊任务回执表增加唯一幂等键 uq_group_task_run，并补充索引。'] }
          ]
        }
      },
      {
        id: 'proj-ui', name: 'UI Redesign 三端重设计', slug: 'ui-redesign', ownerId: 'linyue', owner: '林悦',
        leadKind: 'agent', leadId: 'ag-codex', leadName: '架构师 · Codex',
        boundAgentId: 'ag-codex', boundAgent: '架构师 · Codex', visibility: 'public', planningStatus: 'in_progress', priority: 'high',
        startDate: '2026-11-28', dueDate: '2026-12-10',
        desc: '统一 Web / 桌面客户端 / 手机移动端视觉规范为 Notion × 飞书明亮清爽协作风，零功能遗漏。',
        members: [{ userId: 'admin', name: 'Alex（你）', role: '项目成员' }],
        resources: [{ id: 'res-3', type: 'github_repo', label: '前端仓库', position: 1, url: 'https://github.com/org/agentflow-web.git', ref: 'ui-v29', branch: 'main' }],
        memorySpace: {
          id: 'MS-UI', visibility: 'public',
          mountedAgents: ['ag-codex'],
          mountedKnowledgeIds: ['ks-1'],
          entries: [
            { id: 'me-3', title: '三端信息架构与四容器规范', updated: '2026-12-03', content: '全站保持 6 组 23 个独立页面，下钻详情页/抽屉/弹窗/轻浮层严格分层，移动端 390px 零横向溢出。' }
          ],
          documents: [
            { id: 'md-3', name: '暖白视觉 Token 表', filename: 'tokens_v29.json', sizeKb: 6.4, chunks: 2, status: 'indexed', desc: 'Warm Alabaster 颜色与圆角规范', preview: ['[片段 #1] canvas=#F7F6F3, sidebar=#FBFBF9, surface=#FFFFFF, accent=#245BDB'] }
          ]
        }
      },
      {
        id: 'proj-collab', name: '多 Agent 协作与微调闭环', slug: 'agent-collab', ownerId: 'admin', owner: 'Alex（你）',
        leadKind: 'member', leadId: 'admin', leadName: 'Alex（你）',
        boundAgentId: 'ag-claude', boundAgent: '评审员 · Claude', visibility: 'private', planningStatus: 'planned', priority: 'medium',
        startDate: '2026-12-01', dueDate: '2026-12-30',
        desc: 'Codex / Claude Code / Hermes / DSh 跨运行时接力、决策小模型分诊与经授权微调评测。',
        members: [{ userId: 'linyue', name: '林悦', role: '项目成员' }],
        resources: [{ id: 'res-4', type: 'github_repo', label: '评测数据集仓', position: 1, url: 'https://github.com/org/agentflow-evals.git', ref: 'v2', branch: 'main' }],
        memorySpace: {
          id: 'MS-COLLAB', visibility: 'private',
          mountedAgents: ['ag-claude'],
          mountedKnowledgeIds: [],
          entries: [
            { id: 'me-4', title: '决策小模型分类标签规范', updated: '2026-12-01', content: '三分类标签：direct_answer（直接问答）、workspace_action（工作区操作）、scene_invocation（场景调用）。' }
          ],
          documents: []
        }
      }
    ],

    clusterNodes: [
      { id: 'api-cn-01', zone: '华东-1a', role: 'Leader（持有调度租约）', status: 'healthy', cpu: '28%', sseClients: 42, lease: '82s' },
      { id: 'api-cn-02', zone: '华东-1b', role: 'Standby（无状态 API）', status: 'healthy', cpu: '24%', sseClients: 38, lease: '待命' },
      { id: 'api-cn-03', zone: '华北-2a', role: 'Standby（无状态 API）', status: 'healthy', cpu: '19%', sseClients: 27, lease: '待命' }
    ],

    executors: [
      { id: 'exec-sh-gpu-01', region: '上海集群（服务端）', hostType: 'server', cli: 'Codex CLI · Claude Code', models: 'gpt-5.2-codex · claude-4-sonnet', slots: '2 / 6', heartbeat: '3s 前', status: 'online', accepting: true },
      { id: 'exec-bj-build-02', region: '北京构建池（服务端）', hostType: 'server', cli: 'Hermes CLI · DSh CLI', models: 'hermes-3-pro · dsh-agent-fast', slots: '1 / 8', heartbeat: '5s 前', status: 'online', accepting: true },
      { id: 'exec-us-edge-03', region: '美西边缘节点（服务端）', hostType: 'server', cli: 'Claude Code', models: 'claude-4-sonnet', slots: '0 / 4', heartbeat: '9s 前', status: 'online', accepting: true },
      { id: 'exec-desktop-01', region: '桌面客户端节点（Alex Mac）', hostType: 'desktop', cli: 'Codex CLI', models: 'gpt-5.2-codex', slots: '1 / 2', heartbeat: '4s 前', status: 'online', accepting: true }
    ],
    syncLog: [
      { id: 'sy-1', origin: '手机移动端', text: '通过独立同步服务端向 exec-sh-gpu-01 查询在途运行 → Web/桌面已同步', time: '刚刚' },
      { id: 'sy-2', origin: '桌面客户端版', text: '连接同步服务端并桥接本机 CLI 节点 exec-desktop-01', time: '6 分钟前' }
    ],
    syncServer: {
      url: 'https://sync.agentflow.local:8000',
      connected: true,
      latencyMs: 22,
      localCliBridge: true,
      localDaemonUrl: 'http://127.0.0.1:17890',
      mobileServerActive: true,
      serverProvidesRuntime: true,
      runtimeMode: 'auto', // auto|server_only|local_first
      preferredExecId: 'exec-sh-gpu-01'
    },
    parserDraft: '',
    parserPreview: null,

    stageCatalog: [
      { id: 'st-0', key: 'backlog', name: '待整理', anchor: 'unstarted', color: '#A39F95', dispatch: false },
      { id: 'st-1', key: 'todo', name: '待开始', anchor: 'unstarted', color: '#7A776F', dispatch: false },
      { id: 'st-2', key: 'in_progress', name: '执行中', anchor: 'started', color: '#245BDB', dispatch: true },
      { id: 'st-3', key: 'in_review', name: '待验收 / 审核中', anchor: 'started', color: '#C26B0A', dispatch: false },
      { id: 'st-4', key: 'done', name: '已完成（建议附证据）', anchor: 'done', color: '#138A5C', dispatch: false }
    ],

    tasks: [
      {
        id: 'WS-104', title: '完成群内任务派发与团队回执闭环', status: 'in_progress', triage: 'accepted', priority: 'urgent',
        project: 'AgentFlow Core', projectId: 'proj-core', stage: '阶段 4', assignee: '发布交付团队', assigneeType: 'team', runtime: 'Hermes + Codex',
        startDate: '2026-11-28', dueDate: '2026-12-05', scheduled: true, progress: 78, tags: ['群协作', 'MySQL'], updated: '刚刚', createdAt: '11月28日',
        creator: { name: '交付总调度', abbr: '调', type: 'agent' },
        parent: { id: 'WS-100', title: '分布式交付主线 · Q4 收敛', done: 6, total: 12 },
        workdir: '/srv/workspaces/agentflow/worktrees/ws-104',
        visibleOptFields: ['priority', 'dates', 'tags'],
        subscribed: true,
        subscribers: [
          { name: 'Alex（你）', abbr: 'AL', type: 'human', online: true },
          { name: '林悦', abbr: 'LY', type: 'human', online: true },
          { name: '架构师 · Codex', abbr: 'CX', type: 'agent', online: true },
          { name: '发布助手 · Hermes', abbr: 'HM', type: 'agent', online: true },
          { name: '评审员 · Claude', abbr: 'CL', type: 'agent', online: false }
        ],
        prs: [
          { id: 'PR #418', title: 'feat(group): 群任务派发幂等锁与回执闭环', branch: 'agent/ws-104', status: 'open', ci: 'passed', diff: '+148 -32' }
        ],
        sysEvents: [
          { actor: '交付总调度', text: '创建任务并写入 MySQL 分布式队列', time: '4 天前' },
          { actor: 'Alex（你）', text: '将状态从「待开始」切换为「执行中」', time: '2 天前' },
          { actor: '发布助手 · Hermes', text: '在远程节点 exec-sh-gpu-01 持有执行租约', time: '3 小时前' }
        ],
        desc: '目标：支持在多人多 Agent 群聊中识别 `WS-104` 编号、校验权限交集并真实入队执行，完成后向群内回写结构化回执卡。\n\n基线：通过 MySQL 分布式命名锁与 `revision` 乐观锁防重入，所有产物均持久化于数据库与对象存储，跨节点经 Redis Pub/Sub 扇出回执。',
        props: [{ name: '风险等级', value: '高' }, { name: '目标迁移号', value: '209' }],
        children: [
          { id: 'WS-104-1', title: '非团队群成员撤权实时隐藏回归', status: 'done', stage: 1, assignee: '评审员 · Claude' },
          { id: 'WS-104-2', title: '群内回执卡并发锁防重复写入', status: 'in_progress', stage: 2, assignee: '发布助手 · Hermes' }
        ],
        reactions: { '👍': 3, '🚀': 2, '👀': 1 },
        attachments: [{ name: 'migration_209_plan.sql', size: '4.2 KB' }, { name: 'group_receipt_spec.md', size: '8.9 KB' }],
        comments: [
          {
            id: 'cm-1', author: '林悦', abbr: 'LY', type: 'human', online: true, time: '16:20', resolved: false,
            reactions: { '👍': 2 },
            text: '隔离 MySQL 核心 3 场景已通过，注意补充非团队群成员撤权后的实时隐藏测试。',
            replies: [
              { id: 'rp-1', author: '发布助手 · Hermes', abbr: 'HM', type: 'agent', time: '16:24', text: '收到，已在隔离 MySQL 集群补充多副本撤权 Fencing 用例。' }
            ]
          },
          {
            id: 'cm-2', author: '发布助手 · Hermes', abbr: 'HM', type: 'agent', online: true, time: '16:35', resolved: false,
            reactions: { '🚀': 1 },
            runId: 'run-8824',
            text: '此前在远程工作树执行回归时遇到锁超时（详见下方 run-8824），随后在 run-8839 重试并已进入最终校验阶段。',
            replies: []
          }
        ],
        runs: [
          {
            id: 'run-8839', trigger: 'Alex · 直接指派', agent: '发布助手 · Hermes', abbr: 'HM', model: 'hermes-3-pro',
            status: 'running', duration: '1m 42s', modelTime: '1m 35s', toolTime: '7s', stepsCount: 14,
            tokens: '1.2M', totalTokensNum: 1200000, inputTok: '140K', outputTok: '22.4K', cacheRead: '1.03M', cacheWrite: '8.1K', cost: '$0.00',
            filesDiff: '3 个文件 +25 -10', cmdsCount: 9, branch: 'agent/ws-104', time: '刚刚',
            tools: ['mysql_readonly(SELECT)', 'task_enqueue(WS-104)'],
            steps: [
              { ts: '+00:08', kind: 'thought', label: '分析群任务并发派发锁状态', detail: '校验 workspace_id=agentflow 权限交集与幂等键' },
              { ts: '+00:34', kind: 'cmd', label: 'exec_command · pytest tests/test_group_dispatch.py', detail: '29 passed in 4.82s (isolated MySQL 8.0)' },
              { ts: '+01:12', kind: 'patch', label: 'patch_apply · backend/services/group_receipt.py (+25 -10)', detail: '增加 FOR UPDATE SKIP LOCKED 分布式队列保护' }
            ]
          },
          {
            id: 'run-8824', trigger: '自动派发', agent: '架构师 · Codex', abbr: 'CX', model: 'gpt-5.2-codex',
            status: 'failed', duration: '7m 10s', modelTime: '7m 01s', toolTime: '9s', stepsCount: 30,
            tokens: '1.9M', totalTokensNum: 1900000, inputTok: '210K', outputTok: '34.2K', cacheRead: '1.64M', cacheWrite: '15.8K', cost: '$0.00',
            filesDiff: '3 个文件 +25 -10', cmdsCount: 22, branch: 'agent/ws-104', errorReason: '远程工作树锁冲突', time: '42 分钟前',
            tools: ['git_status', 'pytest_mysql(failed)', 'patch_apply'],
            steps: [
              { ts: '+00:15', kind: 'thought', label: '核对目标分支与隔离库迁移版本', detail: '目标迁移号 209，当前隔离库位于 208' },
              { ts: '+02:04', kind: 'cmd', label: 'exec_command · alembic upgrade head', detail: 'Applying 209_group_receipt_lock.py ... OK' },
              { ts: '+04:08', kind: 'patch', label: 'patch_apply · 3 个文件 (+25 -10)', detail: '更新 group_dispatch.py / receipt_card.py / test_lock.py' },
              { ts: '+06:58', kind: 'cmd', label: 'exec_command · git worktree verify', detail: 'ERROR: 远程工作树锁冲突（exec-sh-gpu-01 租约已过期）' }
            ]
          },
          {
            id: 'run-8812', trigger: '评论提及', agent: '架构师 · Codex', abbr: 'CX', model: 'gpt-5.2-codex',
            status: 'succeeded', duration: '3m 08s', modelTime: '2m 56s', toolTime: '12s', stepsCount: 18,
            tokens: '2.8M', totalTokensNum: 2800000, inputTok: '280K', outputTok: '41.5K', cacheRead: '2.46M', cacheWrite: '18.5K', cost: '$0.00',
            filesDiff: '5 个文件 +123 -22', cmdsCount: 15, branch: 'agent/ws-104', time: '2 小时前',
            tools: ['git_diff', 'pytest_mysql(29/29)'],
            steps: [
              { ts: '+00:22', kind: 'thought', label: '设计回执卡去重唯一索引', detail: 'UNIQUE KEY uq_group_task_run(group_id, task_id, run_id)' },
              { ts: '+01:45', kind: 'patch', label: 'patch_apply · 5 个文件 (+123 -22)', detail: '完成索引迁移与服务层幂等校验' },
              { ts: '+02:55', kind: 'cmd', label: 'exec_command · pytest tests/test_mysql_isolation.py', detail: '29/29 passed · 0 warnings' }
            ]
          }
        ]
      },
      {
        id: 'WS-108', title: '三端界面重设计 100% 功能对齐（零删减）', status: 'in_progress', triage: 'accepted', priority: 'high',
        project: 'UI Redesign 三端重设计', projectId: 'proj-ui', stage: '阶段 2', assignee: '架构师 · Codex', assigneeType: 'agent', runtime: 'Codex CLI',
        startDate: '2026-12-02', dueDate: '2026-12-06', scheduled: true, progress: 92, tags: ['Web', '桌面/手机'], updated: '刚刚', createdAt: '12月2日',
        creator: { name: 'Alex（你）', abbr: 'AL', type: 'human' },
        parent: { id: 'WS-100', title: '分布式交付主线 · Q4 收敛', done: 6, total: 12 },
        workdir: '/srv/workspaces/agentflow-web/worktrees/ws-108',
        visibleOptFields: ['priority', 'dates', 'tags'],
        subscribed: true,
        subscribers: [
          { name: 'Alex（你）', abbr: 'AL', type: 'human', online: true },
          { name: '架构师 · Codex', abbr: 'CX', type: 'agent', online: true }
        ],
        prs: [
          { id: 'PR #421', title: 'ui(tri-platform): Warm Alabaster 三端原型与任务详情增强', branch: 'agent/ws-108', status: 'open', ci: 'running', diff: '+612 -94' }
        ],
        sysEvents: [
          { actor: 'Alex（你）', text: '创建任务并指派给 架构师 · Codex', time: '1 天前' }
        ],
        desc: '恢复全部 6 组 23 个独立页面、工作区成员/邀请/设置、10 栏项目详情、5 区团队详情、6 栏 Agent 详情及对话决策模型开关，并补齐任务详情 3 级执行可观测性与用量明细。',
        props: [{ name: '端态覆盖', value: 'Web / Desktop / Mobile' }],
        children: [{ id: 'WS-108-1', title: '拆分项目与任务独立一级页面', status: 'done', stage: 1, assignee: '架构师 · Codex' }],
        reactions: { '👍': 4, '👀': 1 }, attachments: [{ name: 'DESIGN-SYSTEM.md', size: '18.2 KB' }],
        comments: [{ id: 'cm-3', author: 'Alex（你）', abbr: 'AL', type: 'human', online: true, time: '02:16', resolved: false, reactions: {}, text: '项目和任务不能合并，用户管理、工作区成员、决策模型开关都要保留，私聊不能出现群语音。', replies: [] }],
        runs: [{
          id: 'run-8840', trigger: '自动派发', agent: '架构师 · Codex', abbr: 'CX', model: 'gpt-5.2-codex',
          status: 'running', duration: '2m 15s', modelTime: '2m 04s', toolTime: '11s', stepsCount: 12,
          tokens: '1.1M', totalTokensNum: 1100000, inputTok: '120K', outputTok: '19.6K', cacheRead: '960K', cacheWrite: '4.2K', cost: '$0.00',
          filesDiff: '3 个文件 +420 -68', cmdsCount: 8, branch: 'agent/ws-108', time: '刚刚',
          tools: ['read_file(App.tsx)', 'write_file(app.js)'],
          steps: [
            { ts: '+00:19', kind: 'thought', label: '对比原版与参考端任务详情差距', detail: '补充 5 区检视栏、甘特运行日志与用量核算弹窗' },
            { ts: '+01:40', kind: 'patch', label: 'patch_apply · prototype/app.js (+420 -68)', detail: '升级 task-full 子页面交互' }
          ]
        }]
      },
      {
        id: 'WS-109', title: '审核 migration 209 生产放行门禁', status: 'in_review', triage: 'accepted', priority: 'urgent',
        project: 'AgentFlow Core', projectId: 'proj-core', stage: '阶段 5', assignee: 'Alex（你）', assigneeType: 'human', runtime: '人工验收',
        startDate: '2026-12-02', dueDate: '2026-12-03', scheduled: true, progress: 90, tags: ['HITL审批', '数据库'], updated: '4 分钟前', createdAt: '12月2日',
        creator: { name: '林悦', abbr: 'LY', type: 'human' }, parent: null, workdir: '/srv/workspaces/agentflow/worktrees/ws-109',
        visibleOptFields: ['priority', 'dates', 'tags'], subscribed: true,
        subscribers: [{ name: 'Alex（你）', abbr: 'AL', type: 'human', online: true }, { name: '林悦', abbr: 'LY', type: 'human', online: true }],
        prs: [], sysEvents: [{ actor: '林悦', text: '提交生产放行门禁审核', time: '4 分钟前' }],
        desc: '核对隔离 MySQL 回归证据与回滚脚本，批准后由发布助手自动执行。',
        props: [], children: [], reactions: { '👀': 2 }, attachments: [], comments: [], runs: []
      },
      {
        id: 'WS-112', title: '决策小模型分类标签人工复核（36 条）', status: 'todo', triage: 'pending', priority: 'medium',
        project: '多 Agent 协作与微调闭环', projectId: 'proj-collab', stage: '无阶段', assignee: '林悦', assigneeType: 'human', runtime: '人工标注',
        startDate: '', dueDate: '2026-12-12', scheduled: false, progress: 50, tags: ['微调', '授权红线'], updated: '25 分钟前', createdAt: '12月1日',
        creator: { name: 'Alex（你）', abbr: 'AL', type: 'human' }, parent: null, workdir: '/srv/workspaces/agentflow-evals/worktrees/ws-112',
        visibleOptFields: ['priority'], subscribed: false,
        subscribers: [{ name: '林悦', abbr: 'LY', type: 'human', online: true }],
        prs: [], sysEvents: [{ actor: 'Alex（你）', text: '创建任务', time: '2 天前' }],
        desc: '逐条确认 `direct_answer` / `workspace_action` / `scene_invocation` 分类标签。',
        props: [], children: [], reactions: {}, attachments: [], comments: [], runs: []
      },
      {
        id: 'WS-101', title: '会话列表按 Agent 分组折叠与工作区隔离', status: 'done', triage: 'accepted', priority: 'high',
        project: '多 Agent 协作与微调闭环', projectId: 'proj-collab', stage: '阶段 1', assignee: '核心研发团队', assigneeType: 'team', runtime: 'Codex CLI',
        startDate: '2026-11-26', dueDate: '2026-11-30', scheduled: true, progress: 100, tags: ['对话中心', '已终验'], updated: '昨天', createdAt: '11月26日',
        creator: { name: '交付总调度', abbr: '调', type: 'agent' }, parent: { id: 'WS-100', title: '分布式交付主线 · Q4 收敛', done: 6, total: 12 },
        workdir: '/srv/workspaces/agentflow-web/worktrees/ws-101',
        visibleOptFields: ['priority', 'dates', 'tags'], subscribed: true,
        subscribers: [{ name: 'Alex（你）', abbr: 'AL', type: 'human', online: true }],
        prs: [{ id: 'PR #392', title: 'feat(chat): 会话列表按 Agent 分组与隔离校验', branch: 'agent/ws-101', status: 'merged', ci: 'passed', diff: '+284 -51' }],
        sysEvents: [{ actor: 'Alex（你）', text: '验收通过并切为已完成', time: '昨天' }],
        desc: 'A1 验收项已通过离线/在线 Chromium 全量检查。',
        props: [], children: [], reactions: { '🚀': 5 }, attachments: [{ name: 'A1-evidence.png', size: '240 KB' }], comments: [], runs: []
      }
    ],

    teams: [
      {
        id: 'team-core', slug: 'agentflow-core', name: '核心研发团队', status: 'active', visibility: 'public',
        ownerId: 'admin', leaderAgentId: 'ag-codex', maxMembers: 20, maxAgents: 10,
        desc: '负责 AgentFlow 编排引擎、数据库迁移、权限门禁与多端界面。',
        instructions: '所有涉及 schema 变更的任务必须先在隔离 MySQL 跑通回归并登记迁移号；禁止私自绕过 HITL 审批。',
        humanMembers: [{ id: 'admin', name: 'Alex（你）', role: 'owner' }, { id: 'linyue', name: '林悦', role: 'member' }, { id: 'zhang', name: '张工', role: 'member' }],
        agentMembers: [
          { agentId: 'ag-codex', role: 'leader' },
          { agentId: 'ag-claude', role: 'expert-reviewer' }
        ],
        assetItems: [
          { id: 7, kind: 'agents', name: '架构师 · Codex' },
          { id: 1, kind: 'projects', name: 'AgentFlow Core' },
          { id: 2, kind: 'projects', name: 'UI Redesign 三端重设计' },
          { id: 101, kind: 'knowledge', name: '架构决策与数据库规范源' },
          { id: 301, kind: 'workflows', name: '审查流水线 v3' }
        ],
        membersStatus: [
          { type: 'agent', id: 'ag-codex', name: '架构师 · Codex', status: 'working', lastActive: '刚刚', activeIssues: [{ id: 'WS-108', title: '三端界面重设计 100% 功能对齐' }] },
          { type: 'agent', id: 'ag-claude', name: '评审员 · Claude', status: 'idle', lastActive: '8 分钟前', activeIssues: [] },
          { type: 'member', id: 'admin', name: 'Alex（你）', status: null, lastActive: '刚刚', activeIssues: [{ id: 'WS-109', title: '审核 migration 209 生产放行门禁' }] }
        ],
        leaderEvals: [
          { id: 1, agentName: '架构师 · Codex', outcome: 'action', taskId: 'WS-108', time: '14 分钟前', reason: '检测到项目分配与记忆空间存在缺口，已拆解子任务并开始执行对齐。' },
          { id: 2, agentName: '架构师 · Codex', outcome: 'no_action', taskId: 'WS-109', time: '1 小时前', reason: '任务当前处于人工门禁审核状态，等待人类拥有者批准，不重复入队。' }
        ]
      },
      {
        id: 'team-release', slug: 'release-delivery', name: '发布交付团队', status: 'active', visibility: 'public',
        ownerId: 'admin', leaderAgentId: 'ag-hermes', maxMembers: 15, maxAgents: 8,
        desc: '统一承接群内派单、版本验收、迁移门禁与回执闭环（已融合原发布编组）。',
        instructions: '收到任务后由领导者自动拆解并校验群成员权限交集，所有迁移必须等待 HITL 审批通过后方可执行。',
        humanMembers: [{ id: 'admin', name: 'Alex（你）', role: 'owner' }, { id: 'linyue', name: '林悦', role: 'member' }],
        agentMembers: [
          { agentId: 'ag-hermes', role: 'leader' },
          { agentId: 'ag-codex', role: 'member' }
        ],
        assetItems: [
          { id: 12, kind: 'agents', name: '发布助手 · Hermes' },
          { id: 302, kind: 'workflows', name: '群派单自动路由 v2' },
          { id: 201, kind: 'tools', name: '飞书 / 钉钉 渠道中继' }
        ],
        membersStatus: [
          { type: 'agent', id: 'ag-hermes', name: '发布助手 · Hermes', status: 'working', lastActive: '刚刚', activeIssues: [{ id: 'WS-104', title: '完成群内任务派发与团队回执闭环' }] },
          { type: 'member', id: 'linyue', name: '林悦', status: null, lastActive: '12 分钟前', activeIssues: [{ id: 'WS-112', title: '决策小模型分类标签人工复核' }] }
        ],
        leaderEvals: [
          { id: 3, agentName: '发布助手 · Hermes', outcome: 'action', taskId: 'WS-104', time: '刚刚', reason: '校验群成员与工作区权限交集通过，已持有 run 级并发锁并启动隔离 MySQL 回归。' }
        ]
      },
      {
        id: 'team-sec', slug: 'security-governance', name: '安全与治理团队', status: 'active', visibility: 'private',
        ownerId: 'linyue', leaderAgentId: 'ag-claude', maxMembers: 10, maxAgents: 6,
        desc: '负责 ACL 撤权矩阵、RSI 治理开关、执行隔离契约与审计合规。',
        instructions: '越权与资源不存在统一返回 404；写操作需入口与中间件双校验。',
        humanMembers: [{ id: 'linyue', name: '林悦', role: 'owner' }, { id: 'admin', name: 'Alex（你）', role: 'member' }],
        agentMembers: [{ agentId: 'ag-claude', role: 'leader' }],
        assetItems: [
          { id: 9, kind: 'agents', name: '评审员 · Claude' },
          { id: 102, kind: 'knowledge', name: '安全基线与撤权矩阵源' }
        ],
        membersStatus: [
          { type: 'agent', id: 'ag-claude', name: '评审员 · Claude', status: 'idle', lastActive: '20 分钟前', activeIssues: [] }
        ],
        leaderEvals: [
          { id: 4, agentName: '评审员 · Claude', outcome: 'action', taskId: 'WS-109', time: '2 小时前', reason: '完成 T15 撤权矩阵 25/25 验收并输出审计报告。' }
        ]
      }
    ],

    // Knowledge Base Data (KnowledgeBase.tsx Parity)
    kbTags: [
      { id: 'kt-1', name: '规范' },
      { id: 'kt-2', name: '接口' },
      { id: 'kt-3', name: '安全' },
      { id: 'kt-4', name: '运维' }
    ],
    kbSources: [
      { id: 'ks-1', agentId: 'ag-codex', name: '架构决策与数据库规范（Confluence）', sourceType: 'http_api', url: 'https://wiki.internal/api/arch-adr', status: 'indexed', enabled: true, visibility: 'public', hasCred: true, tags: ['kt-1', 'kt-2'], lastTestOk: true, lastTestAt: '2026-12-03 15:20', refreshable: false },
      { id: 'ks-2', agentId: 'ag-codex', name: 'MySQL Schema 索引字典.md', sourceType: 'local_file', url: '', status: 'indexed', enabled: true, visibility: 'public', hasCred: false, tags: ['kt-1'], lastTestOk: true, lastTestAt: '2026-12-03 11:05', refreshable: true },
      { id: 'ks-3', agentId: 'ag-codex', name: '旧版网关接口文档.pdf', sourceType: 'local_file', url: '', status: 'stale', enabled: true, visibility: 'private', hasCred: false, tags: ['kt-2'], lastTestOk: null, lastTestAt: '', refreshable: true },
      { id: 'ks-4', agentId: 'ag-claude', name: '安全合规与 ACL 撤权规则库', sourceType: 'rag_api', url: 'https://rag.internal/v1/security', status: 'indexed', enabled: true, visibility: 'public', hasCred: true, tags: ['kt-3'], lastTestOk: true, lastTestAt: '2026-12-03 14:10', refreshable: false },
      { id: 'ks-5', agentId: 'ag-hermes', name: '发布值班与飞书告警 SOP', sourceType: 'url_crawl', url: 'https://docs.internal/release-sop', status: 'indexed', enabled: true, visibility: 'private', hasCred: false, tags: ['kt-4'], lastTestOk: true, lastTestAt: '2026-12-02 19:30', refreshable: false }
    ],

    // Memory Center Data (Memory.tsx RSI Parity: GovernanceFold + Memories + Reviews + Quarantine + Decay + Proposals + Surfaces)
    rsiBreakers: [
      { name: 'budget', status: 'closed', detail: '单提案预算上限 50 步 / 200K tok' },
      { name: 'pollution', status: 'closed', detail: '污染扫描门禁正常' },
      { name: 'regression', status: 'open', detail: '因昨日影子回放低于基线自动熔断' }
    ],
    rsiMemories: [
      {
        id: 101, layer: 'L2', kind: 'positive', domain: 'procedural', lifeStatus: 'active', status: 'promoted',
        visibility: 'public', ownerId: 'admin', confidence: 0.94, confounded: false, pollutionFlagged: false, sourceSeq: 209, citesSeq: 204,
        cue: '当涉及 MySQL 新增表或列变更时', lesson: '必须写入 migrations.py 幂等迁移号并在隔离库验证', content: '所有分布式节点启动时严格依赖幂等迁移账本。',
        sourceRef: 'conv:dm-codex#209', decayScore: 0.08,
        reviews: [
          { id: 'rv-1', verdict: 'helped', fieldsComplete: true, causalCheck: true, pollutionScan: false, reviewer: '评审员 · Claude', note: '经隔离 MySQL 29/29 强证据复核，因果链清晰。' }
        ]
      },
      {
        id: 102, layer: 'L3', kind: 'negative', domain: 'semantic', lifeStatus: 'active', status: 'promoted',
        visibility: 'public', ownerId: 'admin', confidence: 0.98, confounded: false, pollutionFlagged: false, sourceSeq: 198, citesSeq: 191,
        cue: '当跨工作区请求访问任务或记忆空间时', lesson: '绝不返回 403 暴露存在性，统一 fail-closed 返回 404', content: '防止通过状态码探测私有工作区资源 ID。',
        sourceRef: 'conv:dm-claude#198', decayScore: 0.02,
        reviews: [
          { id: 'rv-2', verdict: 'helped', fieldsComplete: true, causalCheck: true, pollutionScan: false, reviewer: 'Alex（你）', note: '已纳入安全不变量 L3 共识。' }
        ]
      },
      {
        id: 103, layer: 'L1', kind: 'positive', domain: 'episodic', lifeStatus: 'active', status: 'confounded',
        visibility: 'private', ownerId: 'admin', confidence: 0.61, confounded: true, pollutionFlagged: false, sourceSeq: 215, citesSeq: 212,
        cue: '当远程执行器并发领取群聊任务时', lesson: '短租约 30s 可能导致长测试误抢占', content: '尚未在多区集群完成对照实验，暂标 confounded。',
        sourceRef: 'run:8824', decayScore: 0.42,
        reviews: []
      },
      {
        id: 104, layer: 'L1', kind: 'negative', domain: 'preference', lifeStatus: 'superseded', status: 'quarantined',
        visibility: 'private', ownerId: 'linyue', confidence: 0.45, confounded: false, pollutionFlagged: true, sourceSeq: 180, citesSeq: 175,
        cue: '群聊自动接单默认提示语', lesson: '旧版模板未区分排队与完成状态', content: '已由 v2 回执卡规范替代。',
        sourceRef: 'conv:grp-legacy#180', decayScore: 0.76,
        reviews: [
          { id: 'rv-3', verdict: 'rejected', fieldsComplete: true, causalCheck: false, pollutionScan: true, reviewer: '自动巡检', note: '检测到旧模板污染信号，已按来源检疫。' }
        ]
      }
    ],
    rsiSurfaces: [
      { id: 1, name: 'agent-prompts', allowEdit: ['prompts/agents/', 'prompts/routing/'] },
      { id: 2, name: 'sop-templates', allowEdit: ['templates/sop/', 'templates/receipts/'] }
    ],
    rsiProposals: [
      {
        id: 'PR-11', title: '优化群聊分诊提示词以降低低置信误判', dimension: 'domain', surfaceName: 'agent-prompts',
        target: 'prompts/routing/chat_triage.md', status: 'awaiting_approval',
        budget: { steps: 15, tokens: 40000 }, used: { steps: 9, tokens: 24800 },
        domainSignoffs: ['林悦'], gateEvidence: 'platform_validated'
      },
      {
        id: 'PR-12', title: '强化任务回执卡队列与完成态文案区分', dimension: 'invariant', surfaceName: 'sop-templates',
        target: 'templates/receipts/group_card.md', status: 'probed',
        budget: { steps: 10, tokens: 20000 }, used: { steps: 4, tokens: 8200 },
        domainSignoffs: [], gateEvidence: ''
      },
      {
        id: 'PR-13', title: '缩短代码审阅系统提示冗余段', dimension: 'invariant', surfaceName: 'agent-prompts',
        target: 'prompts/agents/reviewer.md', status: 'generated',
        budget: { steps: 12, tokens: 30000 }, used: { steps: 0, tokens: 0 },
        domainSignoffs: [], gateEvidence: ''
      }
    ],

    agents: [
      {
        id: 'ag-codex', name: '架构师 · Codex', slug: 'agent-7', ver: 'v3', runtime: 'Codex CLI', model: 'gpt-5.2-codex',
        team: '核心研发团队', domain: 'core-engineering', status: 'running', tasks: 14,
        tokenSoft: 800000, tokenHard: 1000000, ioFilter: 'pii_mask', concurrency: 2, timeout: 300,
        accessVis: '全工作区', accessRun: '指定成员',
        tools: ['git-worktree', 'mysql-readonly', 'spec-reader'],
        openers: ['帮我核对当前项目的迁移与权限门禁', '按三端规范审阅本次 UI 改动'],
        prompt: '你是 AgentFlow 首席架构师，优先遵循数据库规格与 MySQL 分布式幂等迁移纪律。',
        roleDef: '职责：方案设计、代码实现与构建验收；边界：不得修改生产库，不得跳过审阅门。',
        sop: '1. 先读 STATE.md 核对现状\n2. 隔离 MySQL 验证变更\n3. 产出证据并更新台账',
        cliArgs: ['--sandbox', 'workspace-write', '--json-output'],
        memories: ['新增列一律写 migrations.py 幂等迁移号（L2）', '前端样式统一复用 tokens.css 暖白变量（L2）']
      },
      {
        id: 'ag-claude', name: '评审员 · Claude', slug: 'agent-9', ver: 'v2', runtime: 'Claude Code', model: 'claude-4-sonnet',
        team: '安全与治理团队', domain: 'security-audit', status: 'healthy', tasks: 29,
        tokenSoft: 500000, tokenHard: 800000, ioFilter: 'strict_secret', concurrency: 3, timeout: 180,
        accessVis: '全工作区', accessRun: '全工作区',
        tools: ['acl-audit', 'diff-review'],
        openers: ['扫描本次变更的跨工作区 ACL 与撤权边界'],
        prompt: '你是安全审阅员，任何跨工作区越权均需返回 404，严格检查写前鉴权。',
        roleDef: '职责：只读安全审查与权限矩阵核验；边界：禁止直接写库或放行高危操作。',
        sop: '1. 检查入口与中间件双校验\n2. 核对 Cookie/PAT 在途撤权',
        cliArgs: ['--safe-mode', '--no-session-persistence'],
        memories: ['Mutica mdt_ workspace-only 凭据语义不可复制，必须 fail-closed（L3）']
      },
      {
        id: 'ag-hermes', name: '发布助手 · Hermes', slug: 'agent-12', ver: 'v4', runtime: 'Hermes CLI', model: 'hermes-3-pro',
        team: '发布交付团队', domain: 'release-ops', status: 'healthy', tasks: 42,
        tokenSoft: 600000, tokenHard: 900000, ioFilter: 'none', concurrency: 4, timeout: 240,
        accessVis: '全工作区', accessRun: '发布交付团队成员',
        tools: ['task-dispatch', 'feishu-relay', 'migration-check'],
        openers: ['查看当前发布队列与待审批项'],
        prompt: '你是发布交付团队领导者，负责任务拆解、群内回执与 HITL 审批衔接。',
        roleDef: '职责：团队任务编排、进度回执与渠道通知。',
        sop: '1. 校验群成员权限交集\n2. 写运行收据并加 run 级锁',
        cliArgs: ['--structured-receipt', '--timeout=240'],
        memories: ['入队不等于任务产物完成，回执须明确区分 queued 与 succeeded（L2）']
      },
      {
        id: 'ag-sys-orch', name: '内置 · 决策调度 Agent', slug: 'system-decision-orchestrator', ver: 'sys-v1', runtime: 'Internal Meta-Router', model: 'deterministic + selector',
        team: '平台系统内置', domain: 'system-orchestration', status: 'healthy', tasks: 128, systemBuiltin: true,
        tokenSoft: 200000, tokenHard: 400000, ioFilter: 'strict_secret', concurrency: 16, timeout: 1,
        accessVis: '全工作区只读', accessRun: '平台自动调用',
        tools: ['decision-model-registry', 'health-probe-reader', 'acl-candidate-filter'],
        openers: ['解释当前多个决策模型的自动选择优先级', '模拟一条路由请求看命中哪个决策模型'],
        prompt: '你是平台内置的决策调度 Agent。读取所有已健康探测的决策模型职责说明，结合当前意图、作用域与延迟约束自动调用最合适的决策模型；低置信时级联云模型或回退确定性路由。',
        roleDef: '职责：在多决策模型并存时自动化决定调用哪一个决策模型；边界：不得越权扩大候选集，不得调用未探测/未绑定模型。',
        sop: '1. 先执行确定性 ACL 与并发过滤\n2. 匹配各决策模型职责描述与域作用域\n3. 超时 300ms 或低置信立即触发级联/回退并记审计',
        cliArgs: ['--internal-system-agent', '--max-latency-ms=300'],
        memories: ['登记 ≠ 启用，未健康探测的模型绝不自动调用（L3）']
      }
    ],

    chats: [
      {
        id: 'dm-codex', type: 'direct', agentId: 'ag-codex', agentGroup: '架构师 · Codex', runtime: 'Codex CLI',
        title: '三端功能对齐与界面重构', subtitle: '私聊 · Codex CLI · 仅本人可见', unread: 0, pinned: true, archived: false,
        suggestions: ['帮我核对 10 栏项目详情的手机端适配', '检查决策小模型回退策略'],
        messages: [
          { id: 'd1', author: 'Alex（你）', type: 'human', self: true, abbr: 'AL', time: '02:10', text: '把原版 1:1 私聊里的决策模型分诊开关完整保留下来，同时去掉私聊里多余的群语音按钮。' },
          {
            id: 'd2', author: '架构师 · Codex', type: 'agent', runtime: 'Codex', abbr: 'CX', time: '02:11',
            triage: '分诊：工作区操作 96%', runtimeBadge: '运行时 · Codex',
            text: '已核对 ChatWindow.tsx 真实代码并完成对齐：\n1. 私聊输入区上方已恢复「默认在此会话使用决策模型」与「本轮使用决策模型」双勾选框及「恢复会话默认」。\n2. 消息行保留分诊意图、置信度与运行时追踪芯片。\n3. 「群语音」按钮现已严格限定仅在多人协作群显示，1:1 私聊不再出现。'
          }
        ]
      },
      {
        id: 'dm-claude', type: 'direct', agentId: 'ag-claude', agentGroup: '评审员 · Claude', runtime: 'Claude Code',
        title: '安全边界与撤权矩阵复核', subtitle: '私聊 · Claude Code · 安全只读模式', unread: 1, pinned: false, archived: false,
        suggestions: ['生成 T15 撤权验收摘要'],
        messages: [
          { id: 'c1', author: '评审员 · Claude', type: 'agent', runtime: 'Claude', abbr: 'CL', time: '14:22', triage: '分诊：直接问答 92%', runtimeBadge: '运行时 · Claude Code', text: '已完成 T15 任务读取与评论写接口的 Cookie/PAT 在途撤权检查，25/25 用例均返回 401 且无副作用。' }
        ]
      },
      {
        id: 'grp-release', type: 'group', title: 'WS-104 发布协同群', subtitle: '协作群 · 2 人 · 3 Agent · 自动接单',
        unread: 2, pinned: true,
        members: [
          { name: 'Alex（你）', role: 'Owner', type: 'human', abbr: 'AL' },
          { name: '林悦', role: '产品/验收', type: 'human', abbr: '林' },
          { name: '架构师 · Codex', role: '方案与代码', type: 'agent', runtime: 'Codex', abbr: 'CX' },
          { name: '评审员 · Claude', role: '安全与审阅', type: 'agent', runtime: 'Claude', abbr: 'CL' },
          { name: '发布助手 · Hermes', role: '派单与回执', type: 'agent', runtime: 'Hermes', abbr: 'HM' }
        ],
        files: [
          { id: 'f-1', type: 'PDF', name: '试用版需求.pdf', meta: '12 页 · 可引用页码', author: '林悦', version: 'v2' },
          { id: 'f-2', type: 'IMG', name: '移动端底栏草图.png', meta: '390×844 · 已解析', author: 'Alex', version: 'v1' },
          { id: 'f-3', type: 'VIDEO', name: '群派单实测录屏.mp4', meta: '00:00–01:20', author: '发布助手', version: 'v1' },
          { id: 'f-4', type: 'MD', name: 'DESIGN-SYSTEM.md', meta: '三端设计规范', author: 'Codex', version: 'v4' }
        ],
        decisions: [
          { id: 'D12', title: '全站三端统一采用明亮清爽协作风（Notion × 飞书）', by: 'Alex', time: '昨天' },
          { id: 'D14', title: '100% 保留原版 7 组 23 个独立页面与所有二级配置项，绝不合并删减', by: 'Alex', time: '刚刚' }
        ],
        messages: [
          { id: 'm1', author: '林悦', type: 'human', abbr: '林', time: '16:38', text: '大家好，WS-104 群内任务派发已通过隔离 MySQL 验收，需求文档已上传，@发布助手 跟踪进度。', attachment: '试用版需求.pdf · 12 页' },
          {
            id: 'm2', author: '发布助手 · Hermes', type: 'agent', runtime: 'Hermes', abbr: 'HM', time: '16:39',
            text: '已校验群成员与工作区权限交集，工作进度已同步：',
            receipt: { taskId: 'WS-104', title: '完成群内任务派发与团队回执闭环', squad: '发布交付团队' }
          },
          {
            id: 'm3', author: '架构师 · Codex', type: 'agent', runtime: 'Codex', abbr: 'CX', time: '16:42',
            text: '需要邀请 @评审员-Claude 一起做 1 轮设计走查吗？',
            consent: { title: '多 Agent 协作讨论确认（本轮有效，不跨轮沿用）', agents: ['架构师 · Codex', '评审员 · Claude'], summary: '只读核对 23 个页面与二级弹窗功能完整性，预计 20s。' }
          }
        ]
      }
    ],

    tools: [
      { id: 'tl-mysql', name: 'MySQL 隔离只读查询', kind: 'MCP', scope: '工作区已挂载', status: 'healthy', endpoint: 'stdio://mcp-mysql-readonly --safe', mountedAgents: ['架构师 · Codex', '评审员 · Claude'], desc: '仅允许 SELECT 与 EXPLAIN，受工作区角色与运行期撤权保护。', files: { 'mcp.json': '{\n  "name": "mysql-readonly",\n  "mode": "read_only",\n  "fencing": "per_request_acl"\n}', 'policy.yaml': 'allow:\n  - SELECT\n  - EXPLAIN\ndeny:\n  - ALTER\n  - DROP' } },
      { id: 'tl-skill', name: '任务解析与迁移校验技能包', kind: 'Skill', scope: '对象存储同步 (3 文件)', status: 'healthy', endpoint: 's3://agentflow-skills/validator-v2', mountedAgents: ['架构师 · Codex', '发布助手 · Hermes'], desc: '托管于平台对象存储的多文件技能包，由各分布式执行器按版本哈希拉取缓存。', files: { 'SKILL.md': '# Distributed Validator\n1. 检查 MySQL 迁移号连续且幂等\n2. 校验数据库任务解析树与验收证据链', 'check.py': 'def verify_migration(path):\n    return {"ok": True}', 'schema.json': '{"version":"2.4","distributed":true}' } },
      { id: 'tl-feishu', name: '飞书 / 钉钉 渠道中继', kind: 'Plugin', scope: 'OAuth 已绑定', status: 'healthy', endpoint: 'https://relay.internal/feishu/webhook', mountedAgents: ['发布助手 · Hermes'], desc: '将审批通知与群聊任务回执同步到外部 IM，支持 HMAC-SHA256 签名。', files: { 'manifest.json': '{"id":"im-relay","channels":["feishu","dingtalk"],"hmac":"sha256"}' } }
    ],

    scenes: [
      { id: 'sc-1', name: '审查流水线 v3', domain: 'core-engineering', status: 'deployed', nodes: 4, runsToday: 18, desc: '需求分诊 → Codex + Claude 并行审查 → 人工发布审批门' },
      { id: 'sc-2', name: '群派单自动路由 v2', domain: 'release-ops', status: 'deployed', nodes: 3, runsToday: 31, desc: '识别 WS 任务编号 → 权限交集校验 → 团队入队回执' },
      { id: 'sc-3', name: '夜间回归巡检 v1', domain: 'core-engineering', status: 'draft', nodes: 5, runsToday: 0, desc: '定时拉取变更并执行隔离 MySQL 与前端 Vitest 门禁' }
    ],

    dagNodes: [
      { id: 'n-intake', x: 24, y: 145, title: '需求分诊路由', role: '决策小模型 · v2', runtime: 'Local Router', status: 'healthy', policy: 'condition', timeout: '15s', tokenLimit: '4k', desc: '识别意图：直接回复 / 工作区操作 / 场景调用。' },
      { id: 'n-arch', x: 274, y: 50, title: '架构师 · Codex', role: '方案与代码生成', runtime: 'Codex CLI', status: 'running', policy: 'parallel', timeout: '300s', tokenLimit: '64k', desc: '在隔离 worktree 中生成设计与代码修改。' },
      { id: 'n-review', x: 274, y: 240, title: '评审员 · Claude', role: '安全与权限审查', runtime: 'Claude Code', status: 'healthy', policy: 'retry-fallback', timeout: '180s', tokenLimit: '48k', desc: '并行扫描 ACL、数据隔离与迁移幂等性。' },
      { id: 'n-gate', x: 540, y: 145, title: '人工发布审批门', role: 'HITL 强门禁', runtime: 'Human Gate', status: 'waiting', policy: 'human-approval', timeout: '24h', tokenLimit: '—', gate: true, desc: '状态转换层强制拦截：必须由域 Owner 人工批准。' }
    ],

    dagEdges: [
      { id: 'e-1', from: '需求分诊路由', to: '架构师 · Codex', label: 'fan-out', x: 196, y: 88, strategy: 'fan-out', retry: '0', timeout: '300s', softTok: '48k', hardTok: '64k', fence: '只读脱敏' },
      { id: 'e-2', from: '需求分诊路由', to: '评审员 · Claude', label: 'retry-fallback', x: 146, y: 248, strategy: 'retry-fallback', retry: '2 次指数退避', timeout: '180s', softTok: '32k', hardTok: '48k', fence: '严格凭据剥离' },
      { id: 'e-3', from: '架构师 · Codex', to: '人工发布审批门', label: 'human-approval', x: 458, y: 90, strategy: 'human-approval', retry: '禁止绕过', timeout: '24h', softTok: '—', hardTok: '—', fence: '需域 Owner 签字' }
    ],

    rsiSwitches: [
      { id: 'global', name: '自动体总闸（Global Master）', desc: '关闭后立即暂停所有自动抽取、提案与自愈动作', on: true, critical: true },
      { id: 'l0', name: 'L0 → L1 记忆定时抽取', desc: '仅针对已授权会话按批次抽取候选规则', on: true },
      { id: 'shadow', name: '提案影子重放门禁', desc: '新策略必须先通过冻结金标集离线重放', on: true },
      { id: 'reconcile', name: 'Reconcile 自动漂移修复', desc: '检测 Agent 离线或队列卡死后按安全等级自愈', on: true }
    ],

    automations: [
      { id: 'aut-1', name: '每日 09:00 跨项目进展晨报', trigger: 'Cron · 0 9 * * 1-5', target: '群聊 · WS-104 发布协同群', lastRun: '今天 09:00 · 成功', on: true },
      { id: 'aut-2', name: 'PR 合并后触发回归验收团队', trigger: 'Webhook · GitHub HMAC', target: '团队 · 发布交付团队', lastRun: '28 分钟前 · 成功', on: true },
      { id: 'aut-3', name: '高耗时任务超时人工升级（HITL）', trigger: '事件 · run.waiting > 15m', target: '审批中心 + 飞书通知', lastRun: '1 小时前 · 触发 1 次', on: true }
    ],

    approvals: [
      { id: 'APR-204', title: '生产库迁移 209：新增群任务成员共享表', requester: '发布助手 · Hermes', project: 'AgentFlow Core', taskId: 'WS-104', risk: '高风险 · 数据库 DDL', time: '4 分钟前', status: 'pending', reason: '', summary: '已在随机隔离 MySQL 跑通 29/29 用例，无锁表 DDL；申请在生产主库执行 migration 209。' },
      { id: 'APR-205', title: '允许微调工厂导出 36 条已标注对话样本', requester: '林悦（域 Owner）', project: '多 Agent 协作与微调闭环', taskId: 'WS-112', risk: '中风险 · 数据授权', time: '18 分钟前', status: 'pending', reason: '', summary: '仅包含已签署同意书且人工复核标签的会话记录，不含私密通道消息。' },
      { id: 'APR-201', title: '放行 Claude Code CLI 挂载工作区 MCP 文档检索', requester: '架构师 · Codex', project: 'UI Redesign 三端重设计', taskId: 'WS-108', risk: '低风险 · 只读权限', time: '2 小时前', status: 'approved', reason: '只读范围明确', summary: '只读访问工作区数据库知识空间与 Git 文档仓，禁止写操作。' }
    ],

    alerts: [
      { id: 'ALT-01', severity: 'high', title: '审批单 APR-204 等待超 4 分钟，阻塞 WS-104 发布', source: 'HITL 调度器', time: '4 分钟前', acked: false },
      { id: 'ALT-02', severity: 'medium', title: 'Notion 外部知识源返回 HTTP 401，需更新 OAuth 凭据', source: '知识索引器', time: '32 分钟前', acked: false },
      { id: 'ALT-03', severity: 'low', title: 'Hermes 探针偶发超时已由 Reconcile 自动恢复', source: 'Reconcile Loop', time: '2 小时前', acked: true }
    ],

    decisionModels: [
      {
        id: 'dm-1', name: 'qwen-triage-4b-v2', track: 'local', kind: 'Q4_K_M · 2.4GB', domain: 'core-engineering',
        purpose: '根据候选 Agent 能力标签与负载做任务派发路由（route），并判定私聊消息意图属于直接问答 / 工作区操作 / 场景调用（chat_triage）。',
        baseUrl: 'http://llm-pool.internal:8080/v1', health: 'healthy', probeMs: 42, p95Ms: 68,
        bindings: ['route', 'chat_triage'], threshold: 0.75, escalated: 6, fallback: 2,
        versions: [
          { id: 'v-101', name: 'qwen-triage-4b-baseline', kind: 'baseline', state: 'retired', batch: null, fp: 'baseline_001', acc: 89.4, ece: 0.062 },
          { id: 'v-102', name: 'qwen-triage-4b-ft-12', kind: 'ft', state: 'production', batch: 12, fp: '88ac1e4f90b2', acc: 94.2, ece: 0.031 },
          { id: 'v-103', name: 'qwen-triage-4b-ft-15', kind: 'ft', state: 'candidate', batch: 15, fp: '9c71d23a441e', acc: 95.6, ece: 0.028 }
        ]
      },
      {
        id: 'dm-2', name: 'qwen-simple-task-v1', track: 'local', kind: 'Q4_K_M · 1.3GB', domain: '当前用户所有域',
        purpose: '专用于白名单内的单句润色、改写与中英互译（simple_task），低延迟直出，超范围自动交回 Agent 运行时。',
        baseUrl: 'http://llm-pool.internal:8081/v1', health: 'healthy', probeMs: 56, p95Ms: 112,
        bindings: ['simple_task'], threshold: 0.80, escalated: 3, fallback: 1,
        versions: [
          { id: 'v-201', name: 'qwen-simple-baseline', kind: 'baseline', state: 'production', batch: null, fp: 'baseline_002', acc: 91.8, ece: 0.041 }
        ]
      },
      {
        id: 'dm-3', name: 'cloud-escalate-mini', track: 'cloud', kind: 'API · HTTPS', domain: '当前用户所有域',
        purpose: '高置信云端兜底与复杂风险门禁裁决模型：当本地决策模型置信度低于阈值或遇到高风险变更审批时由内部调度 Agent 自动级联调用。',
        baseUrl: 'https://api.cloud-llm.example/v1', health: 'healthy', probeMs: 118, p95Ms: 210,
        bindings: ['route'], threshold: 0.85, escalated: 11, fallback: 0,
        versions: []
      }
    ],

    ftBatches: [
      { id: 15, taskName: 'chat_triage_v3', baseModel: 'Qwen3-4B-Base', method: 'LoRA (r=16)', caps: 2, kb: 2, sessions: 14, memories: 9, fp: '9c71d23a441e', engine: 'LLaMA-Factory LoRA', hwOk: true, status: 'evaluated', acc: 95.6, ece: 0.028, agree: 93.8, verdict: 'promote', reason: '准确率 ≥ 90% 且 ECE ≤ 0.05，固定集 BoolQ 64 条 + 冒烟 12 条 + 个人回放 18 条全部通过' },
      { id: 16, taskName: 'route_dispatch_v4', baseModel: 'Qwen2.5-Coder-7B', method: 'QLoRA 4-bit', caps: 3, kb: 3, sessions: 8, memories: 4, fp: '41ab99e01c2d', engine: 'LLaMA-Factory QLoRA', hwOk: true, status: 'trained', acc: null, ece: null, agree: null, verdict: 'pending', reason: '训练产物已就绪（含功能轨迹 + 知识库 + 记忆），待运行三指标评测' }
    ],

    ftSources: {
      conversations: [
        { id: 1, title: '三端功能对齐与界面重构', agent: '架构师 · Codex', turns: 12, labels: 6, allowed: true },
        { id: 2, title: '安全边界与撤权矩阵复核', agent: '评审员 · Claude', turns: 8, labels: 4, allowed: true },
        { id: 3, title: '个人草稿实验会话（默认关闭）', agent: '发布助手 · Hermes', turns: 5, labels: 0, allowed: false }
      ],
      memories: [
        { id: 11, key: 'MySQL 幂等迁移纪律', agent: '架构师 · Codex', kind: 'L2 规则', allowed: true },
        { id: 12, key: '跨工作区越权统一返回 404', agent: '评审员 · Claude', kind: 'L3 核心知识', allowed: false }
      ]
    },

    ftEvalSets: [
      { id: 'es-1', name: '核心路由回放金标 v2', cases: 18, frozen: true, selected: true },
      { id: 'es-2', name: '群派单边界回放集 v1', cases: 12, frozen: true, selected: false }
    ],

    monitorSessions: [
      { time: '17:48:12', model: 'gpt-5.2-codex', entity: 'agent', tool: 'mysql-readonly', tokens: 12480, ms: 1820, status: 'success' },
      { time: '17:45:03', model: 'claude-4-sonnet', entity: 'agent', tool: 'acl-audit', tokens: 9640, ms: 2340, status: 'success' },
      { time: '17:41:29', model: 'hermes-3-pro', entity: 'squad', tool: 'task-dispatch', tokens: 6120, ms: 940, status: 'success' },
      { time: '17:36:50', model: 'qwen-triage-4b-v2', entity: 'triage', tool: 'chat_triage', tokens: 420, ms: 68, status: 'success' },
      { time: '17:29:14', model: 'claude-4-sonnet', entity: 'agent', tool: 'notion-connector', tokens: 3180, ms: 6120, status: 'error' }
    ],

    labelSamples: [
      { id: 'S-01', text: '把 WS-104 转派给发布交付团队并启动隔离验收', label: 'workspace_action', verified: true },
      { id: 'S-02', text: '解释一下 AgentFlow 里项目记忆空间与知识库的挂载关系', label: 'direct_answer', verified: true },
      { id: 'S-03', text: '启动发布与双审流水线，先并行跑 Codex 和 Claude 审查', label: '', verified: false },
      { id: 'S-04', text: '帮我查一下今天还有几条待人工批准的 DDL 请求', label: '', verified: false }
    ],

    users: [
      { id: 'admin', name: 'Alex', email: 'alex@company.dev', role: 'admin', active: true, projects: ['全部项目'], perms: ALL_PERMISSIONS.map(p => p.key) },
      { id: 'linyue', name: '林悦', email: 'linyue@company.dev', role: 'user', active: true, projects: ['AgentFlow Core', 'UI Redesign 三端重设计'], perms: ['project:read', 'project:write', 'audit:view'] },
      { id: 'zhang', name: '张工', email: 'zhang@company.dev', role: 'user', active: true, projects: ['AgentFlow Core'], perms: ['project:read', 'project:write'] }
    ],

    pats: [
      { id: 'pat-1', name: 'CLI 本机开发令牌', prefix: 'af_pat_92a4…', scope: 'tasks:write · runtime:read', expires: '86 天后过期' },
      { id: 'pat-2', name: 'CI 只读巡检', prefix: 'af_pat_41c9…', scope: 'metrics:read · audit:read', expires: '24 天后过期' }
    ],

    audits: [
      { id: 'AUD-901', time: '2026-12-03 17:42:08', actor: 'Alex', action: 'permission:grant', actionLabel: '授予权限', resource: 'linyue · audit:view', detail: '为用户 林悦 授予查看审计日志权限', result: 'success', diff: { before: 'perms: [project:read, project:write]', after: 'perms: [project:read, project:write, audit:view]' } },
      { id: 'AUD-900', time: '2026-12-03 16:39:11', actor: '发布助手 · Hermes', action: 'project:write', actionLabel: '修改配置', resource: 'WS-104', detail: '任务状态切为执行中并自动入队 run-8839', result: 'success', diff: { before: 'status: todo', after: 'status: in_progress · run-8839 queued' } },
      { id: 'AUD-899', time: '2026-12-03 15:18:45', actor: 'Alex', action: 'workflow:stop', actionLabel: '停止流程', resource: '审查流水线 v3', detail: '手动中断异常重试节点并切回人工审批', result: 'success', diff: { before: 'run: running', after: 'run: cancelled (manual stop)' } },
      { id: 'AUD-898', time: '2026-12-02 21:05:12', actor: 'Alex', action: 'user:create', actionLabel: '创建用户', resource: 'zhang (张工)', detail: '新增普通用户并分配 AgentFlow Core 项目', result: 'success', diff: { before: 'null', after: 'user: zhang · role: user' } }
    ]
  };

  // ── Utilities ──
  function esc(str) { return String(str == null ? '' : str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
  function pendingApprovalCount() { return state.approvals.filter(a => a.status === 'pending').length; }
  function unreadChatCount() { return state.chats.reduce((s, c) => s + (c.unread || 0), 0); }
  function unackedAlertCount() { return state.alerts.filter(a => !a.acked).length; }
  function getBadgeCount(k) { return k === 'pendingApprovals' ? pendingApprovalCount() : k === 'unreadChat' ? unreadChatCount() : k === 'unreadInbox' ? state.unreadInbox : k === 'alerts' ? unackedAlertCount() : 0; }
  function platformLabel() {
    return state.platform === 'mobile' ? '手机移动端' : state.platform === 'desktop' ? '桌面客户端版' : 'Web 浏览器版';
  }
  function recordCrossPlatformSync(text) {
    state.syncLog.unshift({ id: 'sy-' + Date.now(), origin: platformLabel(), text, time: '刚刚' });
    if (state.syncLog.length > 6) state.syncLog.pop();
  }
  function showToast(msg) {
    const root = document.getElementById('toastRoot');
    const el = document.createElement('div');
    el.className = 'toast';
    el.innerHTML = `<span class="status-dot dot-success"></span><span>${esc(msg)}</span>`;
    root.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity 180ms'; setTimeout(() => el.remove(), 200); }, 2300);
  }
  function assigneeAvatar(type, name) {
    const cls = type === 'agent' ? 'avatar-agent' : type === 'team' ? 'avatar-squad' : 'avatar-human';
    return `<span class="avatar avatar-sm ${cls}">${esc((name||'U').slice(0,2))}${type==='agent'?'<span class="avatar-ai-dot"></span>':''}</span>`;
  }
  function pageTitle(id) {
    const found = NAV_GROUPS.flatMap(g => g.items).find(i => i.id === id);
    return found ? found.label : id;
  }
  function subpageBar(parentLabel, title, rightHtml) {
    return `<div class="subpage-bar"><div style="display:flex;align-items:center;gap:8px;min-width:0;"><button class="btn btn-sm" data-action="close-subpage">${ICONS.back} 返回${esc(parentLabel)}</button><span class="crumb-sep">/</span><strong class="truncate" style="font-size:14px;">${esc(title)}</strong></div><div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">${rightHtml||''}</div></div>`;
  }

  function taskDisplayId(tOrId) {
    const raw = typeof tOrId === 'string' ? tOrId : (tOrId && tOrId.id) || '';
    const num = String(raw).replace(/^[A-Z0-9]+-/, '');
    return `${state.securityConfig.taskPrefix || 'WS'}-${num}`;
  }

  function renderRichText(raw) {
    return esc(raw || '').replace(/`([^`]+)`/g, '<code class="td-inline-code">$1</code>').replace(/\n/g, '<br/>');
  }

  function taskUsageSummary(t) {
    const runs = t.runs || [];
    const total = runs.reduce((s, r) => s + (r.totalTokensNum || 120000), 0);
    const tokLabel = total >= 1000000 ? `${(total / 1000000).toFixed(1)}M` : total >= 1000 ? `${Math.round(total / 1000)}K` : String(total);
    return { total, tokLabel, cost: '$0.00', count: runs.length };
  }

  function renderStatusSelect(t) {
    return `<select class="input" data-task-status="${t.id}" style="height:24px;font-size:11.5px;padding:0 6px;max-width:128px;" title="切换状态将立即触发对应动作">
      ${state.stageCatalog.map(st => `<option value="${st.key}" ${t.status===st.key?'selected':''}>${esc(st.name)}</option>`).join('')}
    </select>`;
  }

  function renderAssigneeSelect(t) {
    const curVal = t.assigneeType ? `${t.assigneeType}|${t.assignee}|${t.runtime}` : 'none|未指派|未指派';
    const opts = [
      { v: 'none|未指派|未指派', l: '未指派' },
      ...state.wsMembers.map(m => ({ v: `human|${m.name}|人工处理`, l: `人 · ${m.name}` })),
      ...state.agents.map(a => ({ v: `agent|${a.name}|${a.runtime}`, l: `Agent · ${a.name}` })),
      ...state.teams.filter(tm => tm.status === 'active').map(tm => {
        const ld = state.agents.find(a => a.id === tm.leaderAgentId);
        return { v: `team|${tm.name}|${ld ? ld.name : '团队协同'}`, l: `团队 · ${tm.name}` };
      })
    ];
    return `<select class="input" data-task-assignee="${t.id}" style="height:24px;font-size:11.5px;padding:0 6px;max-width:142px;" title="随意切换任务负责人（人 / Agent / 团队）">
      ${opts.map(o => `<option value="${esc(o.v)}" ${o.v===curVal || (o.v.split('|')[1]===t.assignee)?'selected':''}>${esc(o.l)}</option>`).join('')}
    </select>`;
  }

  function applyTaskStatusChange(taskId, nextStatus) {
    const t = state.tasks.find(x => x.id === taskId);
    if (!t) return;
    if (nextStatus === 'done') {
      state.modal = { type: 'mark-done', id: t.id };
      renderModal();
      return;
    }
    t.status = nextStatus;
    t.updated = '刚刚';
    recordCrossPlatformSync(`将 ${taskDisplayId(t)} 状态切为 ${nextStatus} → 经服务端同步三端`);
    const stObj = state.stageCatalog.find(s => s.key === nextStatus);
    if (stObj && stObj.dispatch && (t.assigneeType === 'agent' || t.assigneeType === 'team')) {
      const runId = 'run-' + String(Date.now()).slice(-4);
      t.runs.unshift({ id: runId, trigger: '状态触发自动派发', agent: t.assignee, status: 'running', duration: '运行中', tokens: '—', time: '刚刚', tools: ['lease_claim(MySQL)', 'dispatch_worker'] });
      t.progress = Math.max(t.progress, 25);
      showToast(`状态→「${stObj.name}」：已自动向 ${t.assignee} 派发并启动 ${runId}`);
    } else if (nextStatus === 'in_review') {
      t.runs.forEach(r => { if (r.status === 'running') r.status = 'succeeded'; });
      t.progress = Math.max(t.progress, 90);
      showToast(`状态→「待验收 / 审核中」：已暂停在途运行，等待人工验收`);
    } else if (nextStatus === 'todo' || nextStatus === 'backlog') {
      t.runs.forEach(r => { if (r.status === 'running') r.status = 'cancelled'; });
      showToast(`状态→「${stObj ? stObj.name : nextStatus}」：已停止排队/运行中的执行`);
    } else {
      showToast(`任务 ${taskDisplayId(t)} 状态已更新为「${stObj ? stObj.name : nextStatus}」`);
    }
    render();
  }

  function applyTaskAssigneeChange(taskId, encoded) {
    const t = state.tasks.find(x => x.id === taskId);
    if (!t) return;
    const [aType, aName, aRt] = encoded.split('|');
    t.assigneeType = aType === 'none' ? '' : aType;
    t.assignee = aName;
    t.runtime = aRt;
    t.updated = '刚刚';
    const stObj = state.stageCatalog.find(s => s.key === t.status);
    if (stObj && stObj.dispatch && (t.assigneeType === 'agent' || t.assigneeType === 'team')) {
      const runId = 'run-' + String(Date.now()).slice(-4);
      t.runs.unshift({ id: runId, trigger: '改派自动启动', agent: aName, status: 'running', duration: '运行中', tokens: '—', time: '刚刚', tools: ['handoff_enqueue'] });
      showToast(`负责人改为 ${aName}（当前为执行态）→ 已自动入队 ${runId}`);
    } else {
      showToast(`已将 ${taskDisplayId(t)} 负责人设置为 ${aName}`);
    }
    render();
  }

  // ══════════════════════════════════════════════════════════════════════════
  // DRILL-DOWN SUB-PAGES (Full Parity with Real React Detail Pages)
  // ══════════════════════════════════════════════════════════════════════════
  function renderSubpage(sp, compact) {
    // 1. Project Detail (EXACT 10 Tabs from ProjectDetail.tsx + ProjectMembers + 1:1 ProjectMemorySpace + Mutual Mounts!)
    if (sp.type === 'project') {
      const p = state.projects.find(x => x.id === sp.id) || state.projects[0];
      const pTasks = state.tasks.filter(t => t.projectId === p.id || t.project === p.name);
      const boundAg = state.agents.find(a => a.id === p.boundAgentId) || null;
      const ms = p.memorySpace || { id: 'MS-NEW', visibility: 'private', mountedAgents: [], mountedKnowledgeIds: [], entries: [], documents: [] };
      const pTabs = [
        ['overview','概览'],['tasks',`项目任务 (${pTasks.length})`],['resources',`代码资源 (${p.resources.length})`],
        ['members',`成员 (${(p.members||[]).length + 1})`],['memory',`记忆空间 (${ms.entries.length + ms.documents.length})`],
        ['chat','对话'],['agent','Agent'],['orchestration','场景'],['monitor','监控'],['history','历史']
      ];
      const knownMemberIds = new Set([p.ownerId || 'admin', ...(p.members || []).map(m => m.userId)]);
      const memberCandidates = state.users.filter(u => !knownMemberIds.has(u.id));
      const ownerCandidates = state.users.filter(u => u.id !== (p.ownerId || 'admin'));
      const mountableKb = state.kbSources.filter(ks => ks.status === 'indexed' && !ms.mountedKnowledgeIds.includes(ks.id));
      const previewDoc = state.projMemPreviewDocId ? ms.documents.find(d => d.id === state.projMemPreviewDocId) : null;
      return `
        ${subpageBar('项目', p.name, `
          <span class="pill pill-accent">负责人 · ${esc(p.leadName || '未设置')}</span>
          <span class="pill pill-ai">关联 Agent · ${esc(boundAg ? boundAg.name : '未指定')}</span>
          <button class="btn btn-sm" data-action="proj-toggle-assign">切换负责人 / Agent</button>
          <button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-task">+ 新建项目任务</button>
        `)}
        <div class="underline-tabs" style="overflow-x:auto;white-space:nowrap;">
          ${pTabs.map(([k, l]) => `<button class="utab ${state.projectDetailTab===k?'active':''}" data-action="proj-tab" data-val="${k}">${l}</button>`).join('')}
        </div>
        ${state.projectDetailTab === 'overview' ? `
          <div class="${compact ? '' : 'grid-main-side'}" style="${compact ? 'display:flex;flex-direction:column;gap:12px;' : ''}">
            <div style="display:flex;flex-direction:column;gap:12px;">
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
                <div class="section-header" style="margin:0;">
                  <span class="section-title">项目规划与需求</span>
                  <button class="btn btn-sm" data-action="proj-toggle-planning">${state.projEditPlanning?'收起':'编辑规划'}</button>
                </div>
                ${!state.projEditPlanning ? `
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <span class="pill pill-accent">规划状态：${p.planningStatus==='in_progress'?'进行中':p.planningStatus==='completed'?'已完成':'计划中'}</span>
                    <span class="pill ${p.priority==='urgent'?'pill-danger':'pill-warning'}">优先级：${p.priority}</span>
                    <span class="pill pill-neutral">${p.visibility==='public'?'登录用户可查看':'仅自己与授权协作者'}</span>
                  </div>
                  <div style="font-size:13.5px;line-height:1.6;">${esc(p.desc)}</div>
                  <div style="display:flex;gap:16px;font-size:12px;color:var(--text-muted);padding-top:6px;border-top:1px solid var(--border-subtle);flex-wrap:wrap;">
                    <span>开始：${p.startDate||'未设置'}</span><span>截止：${p.dueDate||'未设置'}</span><span>Slug：<span class="mono">${p.slug}</span></span><span>1:1 记忆空间：<span class="mono">${ms.id}</span></span>
                  </div>
                ` : `
                  <div class="grid-2">
                    <div class="field"><label class="field-label">规划状态</label><select class="input" id="projPlanSt"><option value="planned" ${p.planningStatus==='planned'?'selected':''}>计划中</option><option value="in_progress" ${p.planningStatus==='in_progress'?'selected':''}>进行中</option><option value="completed" ${p.planningStatus==='completed'?'selected':''}>已完成</option></select></div>
                    <div class="field"><label class="field-label">优先级</label><select class="input" id="projPlanPri"><option value="urgent" ${p.priority==='urgent'?'selected':''}>紧急</option><option value="high" ${p.priority==='high'?'selected':''}>高</option><option value="medium" ${p.priority==='medium'?'selected':''}>中</option><option value="low" ${p.priority==='low'?'selected':''}>低</option></select></div>
                  </div>
                  <div class="field"><label class="field-label">项目描述</label><textarea class="textarea" id="projPlanDesc">${esc(p.desc)}</textarea></div>
                  <div style="display:flex;justify-content:flex-end;gap:6px;">
                    <button class="btn btn-sm" data-action="proj-toggle-planning">取消</button>
                    <button class="btn btn-sm btn-primary" data-action="proj-save-planning" data-id="${p.id}">保存规划</button>
                  </div>
                `}
              </div>
            </div>

            <!-- Project Assignment Card (Lead Switcher + Bound Agent + Visibility — Exact ProjectDetail.tsx Parity!) -->
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;font-size:12.5px;">
              <div class="section-header" style="margin:0;">
                <span class="section-title">项目分配（负责人 / 关联 Agent）</span>
                <button class="btn btn-sm btn-soft" data-action="proj-toggle-assign">${state.projEditAssign?'取消':'重新选择'}</button>
              </div>
              <div style="display:flex;justify-content:space-between;"><span class="muted">项目拥有者</span><strong>${esc(p.owner)}</strong></div>
              <div style="display:flex;justify-content:space-between;"><span class="muted">项目负责人（Lead）</span><span class="pill pill-accent">${p.leadKind==='team'?'团队':p.leadKind==='agent'?'Agent':'成员'} · ${esc(p.leadName || '未设置')}</span></div>
              <div style="display:flex;justify-content:space-between;align-items:center;"><span class="muted">默认关联 Agent</span>${boundAg ? `<button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="agent-detail" data-id="${boundAg.id}">🤖 ${esc(boundAg.name)} ▸</button>` : '<span class="muted">未指定</span>'}</div>
              ${boundAg ? `<div class="mono muted" style="font-size:11px;padding:6px 8px;border-radius:6px;background:#FAF9F6;">${boundAg.model} · ${boundAg.runtime} · token 上限 ${(boundAg.tokenHard||0).toLocaleString()}</div>` : ''}
              ${state.projEditAssign ? `
                <div style="border-top:1px solid var(--border-subtle);padding-top:10px;display:flex;flex-direction:column;gap:8px;">
                  <div class="field"><label class="field-label">切换项目负责人（用户 / Agent / 团队）</label>
                    <select class="input" id="projLeadSel">
                      <option value="">不指定</option>
                      <optgroup label="用户">${state.users.map(u => `<option value="member|${u.id}|${esc(u.name)}" ${p.leadKind==='member'&&p.leadId===u.id?'selected':''}>${esc(u.name)} (${u.id})</option>`).join('')}</optgroup>
                      <optgroup label="Agent">${state.agents.map(a => `<option value="agent|${a.id}|${esc(a.name)}" ${p.leadKind==='agent'&&p.leadId===a.id?'selected':''}>${esc(a.name)}</option>`).join('')}</optgroup>
                      <optgroup label="团队">${state.teams.filter(tm=>tm.status==='active'&&tm.leaderAgentId).map(tm => `<option value="team|${tm.id}|${esc(tm.name)}" ${p.leadKind==='team'&&p.leadId===tm.id?'selected':''}>${esc(tm.name)}</option>`).join('')}</optgroup>
                    </select>
                  </div>
                  <div class="field"><label class="field-label">设置项目默认关联 Agent</label>
                    <select class="input" id="projAgentSel">
                      <option value="">不指定</option>
                      ${state.agents.map(a => `<option value="${a.id}" ${p.boundAgentId===a.id?'selected':''}>${esc(a.name)} (${a.runtime})</option>`).join('')}
                    </select>
                  </div>
                  <div class="field"><label class="field-label">公开范围</label>
                    <select class="input" id="projVisSel">
                      <option value="private" ${p.visibility==='private'?'selected':''}>仅自己与授权协作者</option>
                      <option value="public" ${p.visibility==='public'?'selected':''}>登录用户可查看</option>
                    </select>
                  </div>
                  <div style="display:flex;justify-content:flex-end;gap:6px;">
                    <button class="btn btn-sm" data-action="proj-toggle-assign">取消</button>
                    <button class="btn btn-sm btn-primary" data-action="proj-save-assign" data-id="${p.id}">保存分配</button>
                  </div>
                </div>
              ` : ''}
            </div>
          </div>
        ` : state.projectDetailTab === 'tasks' ? `
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${pTasks.map(t => `<div class="task-card" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}"><div style="display:flex;justify-content:space-between;"><span class="mono muted">${taskDisplayId(t)}</span><span class="pill pill-accent">${esc(t.assignee)}</span></div><div style="font-weight:600;">${esc(t.title)}</div></div>`).join('') || '<div class="muted">本项目下暂无任务</div>'}
          </div>
        ` : state.projectDetailTab === 'resources' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-header" style="margin:0;"><span class="section-title">项目代码资源（Git 仓库 / 远程目录执行器）</span><button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="proj-add-res" data-id="${p.id}">+ 添加代码资源</button></div>
            ${p.resources.map(r => `
              <div class="action-row" style="padding-inline:0;">
                <div>
                  <div style="display:flex;align-items:center;gap:6px;"><span class="pill ${r.type==='github_repo'?'pill-accent':'pill-ai'}">${r.type==='github_repo'?'Git 仓库':'远程工作区'}</span><strong>${esc(r.label)}</strong><span class="mono muted">#${r.position}</span></div>
                  <div class="mono muted" style="font-size:11.5px;margin-top:3px;">${r.type==='github_repo'?`${r.url} (${r.ref})`:`${r.executor} · ${r.path} · mode=${r.mode}`}</div>
                </div>
                <button class="btn btn-sm" data-action="open-modal" data-modal="proj-add-res" data-id="${p.id}">编辑</button>
              </div>
            `).join('')}
          </div>
        ` : state.projectDetailTab === 'members' ? `
          <!-- Exact ProjectMembers.tsx Parity: Add Member + Remove Member + Owner Transfer -->
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
            <div class="section-header" style="margin:0;">
              <div class="section-title">项目成员</div>
              <span class="pill pill-neutral mono">${(p.members||[]).length + 1} 人</span>
            </div>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 12px;border:1px solid var(--border-subtle);border-radius:10px;background:#FAF9F6;">
              <select class="input" id="projAddMemberSel" style="flex:1;min-width:200px;height:30px;font-size:12px;">
                <option value="">选择用户添加到项目…</option>
                ${memberCandidates.map(u => `<option value="${u.id}">${esc(u.name)} · ${u.id}</option>`).join('')}
              </select>
              <button class="btn btn-sm btn-primary" data-action="proj-add-member" data-id="${p.id}">+ 添加成员</button>
            </div>
            <!-- Owner Card with Ownership Transfer -->
            <div style="padding:10px 12px;border:1px solid var(--accent-border);background:var(--accent-soft);border-radius:10px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
              <div><strong>👑 ${esc(p.owner)}</strong> <span class="mono muted">${p.ownerId || 'admin'}</span> <span class="pill pill-accent" style="margin-left:6px;">项目拥有者</span></div>
              ${!state.projTransferOpen ? `<button class="btn btn-sm" data-action="proj-toggle-transfer">转移项目所有权</button>` : `
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                  <select class="input" id="projTransferSel" style="height:28px;font-size:12px;">
                    <option value="">选择新项目拥有者…</option>
                    ${ownerCandidates.map(u => `<option value="${u.id}">${esc(u.name)} · ${u.id}</option>`).join('')}
                  </select>
                  <button class="btn btn-sm" data-action="proj-toggle-transfer">取消</button>
                  <button class="btn btn-sm btn-danger-soft" data-action="proj-transfer-owner" data-id="${p.id}">确认转移</button>
                </div>
              `}
            </div>
            <!-- Collaborator List with Remove -->
            ${(p.members || []).map(m => `
              <div class="action-row" style="padding-inline:6px;">
                <div><strong>${esc(m.name)}</strong> <span class="mono muted">${m.userId}</span></div>
                <div style="display:flex;gap:8px;align-items:center;">
                  <span class="pill pill-neutral">项目成员</span>
                  <button class="btn btn-sm btn-danger-soft" data-action="proj-rem-member" data-id="${p.id}" data-val="${m.userId}">✕ 移除</button>
                </div>
              </div>
            `).join('') || '<div class="muted" style="font-size:12.5px;text-align:center;padding:16px;border:1px dashed var(--border-default);border-radius:8px;">还没有添加协作者，从上方选择用户添加。</div>'}
          </div>
        ` : state.projectDetailTab === 'memory' ? `
          <!-- Exact 1:1 ProjectMemorySpace.tsx + KnowledgeSourceMounts.tsx Parity (Mutual Mounting!) -->
          <div style="display:flex;flex-direction:column;gap:12px;">
            <div class="card card-pad" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;background:#FAF9F6;">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;"><strong style="font-size:14.5px;">📚 项目记忆空间</strong><span class="pill pill-accent mono">${ms.id} · 1:1 专属</span><span class="pill ${ms.visibility==='public'?'pill-success':'pill-neutral'}">${ms.visibility==='public'?'公开可读':'仅授权可读'}</span></div>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <select class="input" data-proj-ms-vis="${p.id}" style="height:28px;font-size:12px;">
                  <option value="private" ${ms.visibility==='private'?'selected':''}>仅授权可读</option>
                  <option value="public" ${ms.visibility==='public'?'selected':''}>登录用户可查看</option>
                </select>
                <button class="btn btn-sm btn-primary" data-action="proj-mem-toggle-form">+ 添加资料</button>
              </div>
            </div>

            <!-- Mutual Mounting Grid: (A) Agents Mounting This Space + (B) Knowledge Sources Mounted Into This Space -->
            <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:10px;':''}">
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
                <div class="section-header" style="margin:0;"><span class="section-title">双向挂载 · Agent</span><span class="pill pill-ai mono">${ms.mountedAgents.length} 个</span></div>
                ${state.agents.map(ag => {
                  const mounted = ms.mountedAgents.includes(ag.id);
                  return `<label style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;border:1px solid var(--border-subtle);border-radius:8px;font-size:12px;cursor:pointer;">
                    <span class="truncate"><strong>🤖 ${esc(ag.name)}</strong> <span class="mono muted">${ag.runtime}</span></span>
                    <input type="checkbox" ${mounted?'checked':''} data-action="proj-ms-toggle-agent" data-id="${p.id}" data-val="${ag.id}" />
                  </label>`;
                }).join('')}
              </div>
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
                <div class="section-header" style="margin:0;"><span class="section-title">双向挂载 · 外部知识源</span><span class="pill pill-neutral mono">${ms.mountedKnowledgeIds.length} 个</span></div>
                <div style="display:flex;gap:6px;">
                  <select class="input" id="projMountKbSel" style="flex:1;height:28px;font-size:12px;">
                    <option value="">${mountableKb.length ? '选择已索引知识源…' : '暂无更多可挂载源'}</option>
                    ${mountableKb.map(ks => `<option value="${ks.id}">${esc(ks.name)} · ${ks.visibility==='public'?'公开':'本人'}</option>`).join('')}
                  </select>
                  <button class="btn btn-sm btn-primary" ${mountableKb.length?'':'disabled'} data-action="proj-ms-mount-kb" data-id="${p.id}">🔗 挂载</button>
                </div>
                ${ms.mountedKnowledgeIds.map(kid => {
                  const ks = state.kbSources.find(x => x.id === kid);
                  if (!ks) return '';
                  return `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 8px;border:1px solid var(--border-subtle);border-radius:8px;font-size:12px;">
                    <span class="truncate" title="${esc(ks.name)}"><strong>${esc(ks.name)}</strong> <span class="pill pill-neutral" style="font-size:10.5px;">${ks.visibility==='public'?'公开':'本人'}</span></span>
                    <button class="btn btn-sm btn-danger-soft" data-action="proj-ms-unmount-kb" data-id="${p.id}" data-val="${ks.id}">卸载</button>
                  </div>`;
                }).join('') || '<div class="muted" style="font-size:11.5px;">尚未挂载外部知识资料。</div>'}
              </div>
            </div>

            <!-- Entries vs Documents Sub-tabs -->
            <div class="tabs">
              <button class="tab-btn ${state.projMemTab==='entries'?'active':''}" data-action="proj-mem-tab" data-val="entries">📖 文本资料（${ms.entries.length}）</button>
              <button class="tab-btn ${state.projMemTab==='documents'?'active':''}" data-action="proj-mem-tab" data-val="documents">📄 文件资料（${ms.documents.length}）</button>
            </div>

            ${state.projMemTab === 'entries' ? `
              ${state.projMemShowForm ? `
                <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;border-color:var(--accent-border);">
                  <div style="display:flex;justify-content:space-between;"><strong>新增文本资料条目</strong><span class="muted" style="font-size:11.5px;">最多 50,000 字</span></div>
                  <input class="input" id="projMemTitleInp" placeholder="例如：发布流程 / 预算规则" />
                  <textarea class="textarea" id="projMemContentInp" placeholder="添加可供项目成员和已挂载 Agent 查阅的资料…"></textarea>
                  <div style="display:flex;justify-content:flex-end;gap:6px;"><button class="btn btn-sm" data-action="proj-mem-toggle-form">取消</button><button class="btn btn-sm btn-primary" data-action="proj-mem-save-entry" data-id="${p.id}">保存资料</button></div>
                </div>
              ` : ''}
              <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:8px;':''}">
                ${ms.entries.map(en => `
                  <div class="card card-pad" style="display:flex;flex-direction:column;gap:6px;">
                    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                      <div><strong>${esc(en.title)}</strong><div class="muted" style="font-size:11px;">更新于 ${en.updated}</div></div>
                      <button class="btn btn-sm btn-danger-soft" data-action="proj-mem-del-entry" data-id="${p.id}" data-val="${en.id}">删除</button>
                    </div>
                    <div class="secondary line-clamp-2" style="font-size:12.5px;line-height:1.55;" title="${esc(en.content)}">${esc(en.content)}</div>
                  </div>
                `).join('') || '<div class="muted">暂无文本资料</div>'}
              </div>
            ` : `
              <div class="card card-pad" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div><strong>项目文件资料</strong><div class="muted" style="font-size:11.5px;">支持 PDF、DOCX、TXT、MD、PY、JS、JSON · 单文件 ≤ 10 MB · 自动切分索引片段</div></div>
                <button class="btn btn-sm btn-primary" data-action="proj-mem-upload-doc" data-id="${p.id}">⬆ 上传演示文件</button>
              </div>
              <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:8px;':''}">
                ${ms.documents.map(doc => `
                  <div class="card card-pad" style="display:flex;flex-direction:column;gap:6px;">
                    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:6px;">
                      <div><strong>${esc(doc.name)}</strong><div class="mono muted" style="font-size:11px;">${esc(doc.filename)} · ${doc.sizeKb} KB · ${doc.chunks} 个索引片段</div></div>
                      <span class="pill pill-success">已索引</span>
                    </div>
                    <div class="secondary" style="font-size:12px;">${esc(doc.desc || '')}</div>
                    <div style="display:flex;justify-content:space-between;margin-top:4px;">
                      <button class="btn btn-sm btn-soft" data-action="proj-mem-preview-doc" data-val="${doc.id}">👁 查看内容片段</button>
                      <button class="btn btn-sm btn-danger-soft" data-action="proj-mem-del-doc" data-id="${p.id}" data-val="${doc.id}">删除</button>
                    </div>
                  </div>
                `).join('') || '<div class="muted">还没有上传文件</div>'}
              </div>
              ${previewDoc ? `
                <div class="card card-pad" style="border-color:var(--accent-border);background:#FAF9F6;">
                  <div class="section-header" style="margin-bottom:8px;"><span class="section-title">${esc(previewDoc.name)} · 索引片段预览</span><button class="btn btn-sm" data-action="proj-mem-preview-doc" data-val="">关闭预览</button></div>
                  ${(previewDoc.preview || []).map(ch => `<div style="padding:8px 10px;background:#FFFFFF;border:1px solid var(--border-subtle);border-radius:8px;font-size:12px;margin-bottom:6px;line-height:1.6;">${esc(ch)}</div>`).join('')}
                </div>
              ` : ''}
            `}
          </div>
        ` : state.projectDetailTab === 'chat' ? `
          <div class="card card-pad">
            <div class="section-title" style="margin-bottom:8px;">项目内嵌对话（带本项目代码资源与记忆空间上下文）</div>
            <div class="secondary" style="font-size:12.5px;margin-bottom:10px;">直接向关联 Agent（${esc(boundAg ? boundAg.name : '请先设置默认 Agent')}）提问，自动注入项目描述、挂载代码仓与 1:1 记忆空间。</div>
            <button class="btn btn-primary btn-sm" data-action="go" data-page="chat">在对话中心打开完整会话 →</button>
          </div>
        ` : state.projectDetailTab === 'agent' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
            <div class="section-header" style="margin:0;">
              <span class="section-title">项目关联 Agent 设置</span>
              ${boundAg ? `<button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="agent-detail" data-id="${boundAg.id}">进入 Agent 详情 →</button>` : ''}
            </div>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 12px;background:#FAF9F6;border-radius:8px;border:1px solid var(--border-subtle);">
              <span class="muted" style="font-size:12px;">默认关联执行 Agent：</span>
              <select class="input" data-proj-bound-agent="${p.id}" style="flex:1;min-width:200px;height:30px;font-size:12.5px;">
                <option value="">不指定默认 Agent</option>
                ${state.agents.map(a => `<option value="${a.id}" ${p.boundAgentId===a.id?'selected':''}>🤖 ${esc(a.name)} · ${a.runtime} (${a.model})</option>`).join('')}
              </select>
            </div>
            ${boundAg ? `<div class="grid-3"><div class="kpi-card"><div class="kpi-label">模型与运行时</div><div class="kpi-value" style="font-size:15px;">${esc(boundAg.runtime)}</div><div class="kpi-trend mono">${boundAg.model}</div></div><div class="kpi-card"><div class="kpi-label">Token 硬上限</div><div class="kpi-value mono" style="font-size:18px;">${(boundAg.tokenHard||0).toLocaleString()}</div><div class="kpi-trend">软限 ${(boundAg.tokenSoft||0).toLocaleString()}</div></div><div class="kpi-card"><div class="kpi-label">记忆空间挂载</div><div class="kpi-value" style="font-size:15px;color:var(--success);">${ms.mountedAgents.includes(boundAg.id)?'已双向挂载':'未挂载'}</div><div class="kpi-trend mono">${ms.id}</div></div></div>` : '<div class="muted" style="font-size:12.5px;">尚未设置项目默认关联 Agent；可在上方下拉框直接选择。</div>'}
          </div>
        ` : state.projectDetailTab === 'orchestration' ? `
          <div class="card card-pad"><div class="section-header"><span class="section-title">关联编排场景：审查流水线 v3</span><button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="orch-canvas">打开画布 →</button></div><div class="muted" style="font-size:12.5px;">最近一次运行状态：已完成（4.2s · 18.6k tokens）。</div></div>
        ` : state.projectDetailTab === 'monitor' ? `
          <div class="grid-3"><div class="kpi-card"><div class="kpi-label">项目总运行</div><div class="kpi-value">46</div></div><div class="kpi-card"><div class="kpi-label">成功率</div><div class="kpi-value" style="color:var(--success);">95.6%</div></div><div class="kpi-card"><div class="kpi-label">本月 Token</div><div class="kpi-value">312k</div></div></div>
        ` : `
          <div class="card card-pad"><div class="section-title" style="margin-bottom:8px;">项目执行与变更历史</div><div class="action-row" style="padding-inline:0;"><span>今天 16:39 · 发布助手更新 ${taskDisplayId('WS-104')} 状态为执行中</span><span class="pill pill-accent">运行</span></div><div class="action-row" style="padding-inline:0;"><span>昨天 19:20 · Alex 绑定远程 worktree 执行器</span><span class="pill pill-neutral">配置</span></div></div>
        `}
      `;
    }

    // 2. Team Detail (100% Teams.tsx + TeamActivity.tsx Parity — Squad 已融合至统一团队!)
    if (sp.type === 'team-detail') {
      const tm = state.teams.find(x => x.id === sp.id) || state.teams[0];
      const leaderAg = state.agents.find(a => a.id === tm.leaderAgentId) || null;
      const ownerMem = tm.humanMembers.find(m => m.role === 'owner') || tm.humanMembers[0];
      const otherMems = tm.humanMembers.filter(m => m.role !== 'owner');
      const archived = tm.status === 'archived';
      const stLabel = tm.status === 'active' ? '运行中' : tm.status === 'paused' ? '已暂停' : '已归档';
      const stPill = tm.status === 'active' ? 'pill-success' : tm.status === 'paused' ? 'pill-warning' : 'pill-neutral';
      const assetKinds = [['agents','Agent'],['projects','项目'],['knowledge','知识'],['tools','工具'],['workflows','场景']];
      const tmTasks = state.tasks.filter(t => {
        if (state.teamTaskStatusF && t.status !== state.teamTaskStatusF) return false;
        if (state.teamTaskAssigneeF && t.assigneeType !== state.teamTaskAssigneeF) return false;
        return true;
      });
      const availUsers = state.users.filter(u => !tm.humanMembers.some(m => m.id === u.id));
      const availAgents = state.agents.filter(a => !tm.agentMembers.some(am => am.agentId === a.id));
      return `
        ${subpageBar('团队', `${tm.name} (${tm.slug})`, `
          <span class="pill ${stPill}">${stLabel}</span>
          <select class="input" data-team-vis="${tm.id}" style="height:27px;font-size:12px;">
            <option value="private" ${tm.visibility==='private'?'selected':''}>仅成员可查看</option>
            <option value="public" ${tm.visibility==='public'?'selected':''}>登录用户可查看</option>
          </select>
          <button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-agent" data-id="${tm.slug}">+ 创建 Agent 并加入团队</button>
        `)}

        <!-- Hero Identity Card (Teams.tsx team-detail-hero) -->
        <div class="card card-pad" style="display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap;background:#FAF9F6;">
          <div style="flex:1;min-width:220px;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">
              <strong style="font-size:17px;">${esc(tm.name)}</strong>
              <span class="pill pill-neutral mono">${tm.slug}</span>
              <span class="pill ${stPill}">${stLabel}</span>
              <span class="pill pill-accent">${tm.visibility==='public'?'公开':'私有'}</span>
            </div>
            <div class="secondary" style="font-size:13px;">${esc(tm.desc)}</div>
          </div>
          <div style="display:flex;gap:12px;flex-wrap:wrap;font-size:12px;align-items:center;">
            <div class="card card-pad" style="padding:8px 12px;"><div class="muted">拥有者</div><strong>👑 ${esc(ownerMem ? ownerMem.name : tm.ownerId)}</strong></div>
            <div class="card card-pad" style="padding:8px 12px;"><div class="muted">领导者 Agent</div><strong>🤖 ${esc(leaderAg ? leaderAg.name : '未设置')}</strong></div>
            <div class="card card-pad" style="padding:8px 12px;"><div class="muted">规模</div><strong>${tm.humanMembers.length} 人 · ${tm.agentMembers.length} Agent</strong></div>
          </div>
        </div>

        <div class="underline-tabs" style="overflow-x:auto;white-space:nowrap;">
          ${[['tasks','团队任务'],['members',`成员与 Agent (${tm.humanMembers.length + tm.agentMembers.length})`],['execution','任务执行'],['assets',`资源与配额 (${tm.assetItems.length})`],['settings','团队设置']].map(([k,l]) =>
            `<button class="utab ${state.teamDetailSection===k?'active':''}" data-action="team-sec" data-val="${k}">${l}</button>`
          ).join('')}
        </div>

        ${state.teamDetailSection === 'tasks' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-header" style="margin:0;">
              <span class="section-title">团队任务（协作工作台）</span>
              <span class="pill pill-neutral mono">${tmTasks.length} 项</span>
            </div>
            ${!archived ? `
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <input class="input" id="teamQuickTaskInp" style="flex:1;min-width:200px;" placeholder="为团队快速创建任务（将直接关联到 ${esc(tm.name)}）…" />
                <button class="btn btn-sm btn-primary" data-action="team-create-task" data-id="${tm.id}">+ 创建任务</button>
              </div>
            ` : ''}
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
              <select class="input" id="teamTaskStSel" style="height:28px;font-size:12px;">
                <option value="">全部状态</option>
                ${state.stageCatalog.map(s => `<option value="${s.key}" ${state.teamTaskStatusF===s.key?'selected':''}>${esc(s.name)}</option>`).join('')}
              </select>
              <select class="input" id="teamTaskAsgSel" style="height:28px;font-size:12px;">
                <option value="">全部执行者</option>
                <option value="agent" ${state.teamTaskAssigneeF==='agent'?'selected':''}>Agent</option>
                <option value="human" ${state.teamTaskAssigneeF==='human'?'selected':''}>人</option>
                <option value="team" ${state.teamTaskAssigneeF==='team'?'selected':''}>团队</option>
              </select>
            </div>
            ${tmTasks.map(t => `<div class="action-row" style="padding-inline:4px;cursor:pointer;" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}"><div style="display:flex;align-items:center;gap:8px;min-width:0;"><span class="mono muted">${taskDisplayId(t)}</span><strong class="truncate">${esc(t.title)}</strong><span class="pill pill-neutral" style="font-size:11px;">${esc(t.project)}</span></div><div style="display:flex;gap:6px;align-items:center;flex-shrink:0;"><span class="pill pill-accent">${esc(t.assignee)}</span><span class="pill pill-neutral">${t.status}</span></div></div>`).join('') || '<div class="muted" style="font-size:12.5px;">当前筛选下没有团队任务。</div>'}
          </div>
        ` : state.teamDetailSection === 'members' ? `
          <div style="display:flex;flex-direction:column;gap:12px;">
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
              <div class="section-header" style="margin:0;"><span class="section-title">团队成员（人员与角色）</span><span class="pill pill-neutral mono">${tm.humanMembers.length} / ${tm.maxMembers}</span></div>
              ${ownerMem ? `
                <div style="padding:10px 12px;border:1px solid var(--accent-border);background:var(--accent-soft);border-radius:10px;display:flex;justify-content:space-between;align-items:center;">
                  <div><strong>👑 ${esc(ownerMem.name)}</strong><div class="muted" style="font-size:11.5px;">团队拥有者 · 管理团队、成员与任务（只能通过转让变更）</div></div>
                  <span class="pill pill-accent">拥有者</span>
                </div>
              ` : ''}
              ${otherMems.map(m => `
                <div class="action-row" style="padding-inline:4px;">
                  <div><strong>${esc(m.name)}</strong> <span class="mono muted">${m.id}</span><div class="muted" style="font-size:11.5px;">团队成员 · 可查看资料和参与评论</div></div>
                  <div style="display:flex;gap:6px;align-items:center;"><span class="pill pill-neutral">成员</span><button class="btn btn-sm btn-danger-soft" ${archived?'disabled':''} data-action="team-rem-human" data-id="${tm.id}" data-val="${m.id}">移除</button></div>
                </div>
              `).join('') || '<div class="muted" style="font-size:12px;">暂无其他协作者</div>'}
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding-top:8px;border-top:1px solid var(--border-subtle);">
                <select class="input" id="teamAddHumanSel" style="flex:1;min-width:180px;height:30px;font-size:12px;">
                  <option value="">选择用户加入团队…</option>
                  ${availUsers.map(u => `<option value="${u.id}">${esc(u.name)} · ${u.id}</option>`).join('')}
                </select>
                <button class="btn btn-sm btn-primary" ${archived?'disabled':''} data-action="team-add-human" data-id="${tm.id}">+ 添加成员</button>
              </div>
            </div>

            <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
              <div class="section-header" style="margin:0;"><span class="section-title">Agent 成员（执行成员）</span><button class="btn btn-sm btn-primary" ${archived?'disabled':''} data-action="open-drawer" data-drawer="new-agent" data-id="${tm.slug}">+ 创建 Agent 并加入团队</button></div>
              <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:8px;':''}">
                ${tm.agentMembers.map(am => {
                  const ag = state.agents.find(a => a.id === am.agentId);
                  if (!ag) return '';
                  const isLeader = ag.id === tm.leaderAgentId;
                  return `<div class="card card-pad" style="padding:10px 12px;display:flex;justify-content:space-between;align-items:center;gap:8px;">
                    <div style="min-width:0;cursor:pointer;" data-action="open-subpage" data-subpage="agent-detail" data-id="${ag.id}">
                      <strong>🤖 ${esc(ag.name)}</strong>
                      <div class="mono muted" style="font-size:11.5px;">${ag.runtime} · ${ag.model}</div>
                    </div>
                    <div style="display:flex;gap:5px;align-items:center;flex-shrink:0;">
                      <span class="pill ${isLeader?'pill-ai':'pill-neutral'}">${isLeader?'领导者':am.role==='expert-reviewer'?'评审':'成员'}</span>
                      <button class="btn btn-sm btn-danger-soft" ${archived||isLeader?'disabled':''} title="${isLeader?'领导者不可直接移出，请先更换领导者':'移出团队'}" data-action="team-rem-agent" data-id="${tm.id}" data-val="${ag.id}">移出</button>
                    </div>
                  </div>`;
                }).join('') || '<div class="muted" style="font-size:12px;">团队还没有 Agent</div>'}
              </div>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding-top:8px;border-top:1px solid var(--border-subtle);">
                <select class="input" id="teamAddAgentSel" style="flex:1;min-width:180px;height:30px;font-size:12px;">
                  <option value="">添加已有 Agent 加入团队…</option>
                  ${availAgents.map(a => `<option value="${a.id}">${esc(a.name)} · ${a.runtime}</option>`).join('')}
                </select>
                <button class="btn btn-sm btn-soft" ${archived?'disabled':''} data-action="team-add-agent" data-id="${tm.id}">+ 加入</button>
              </div>
            </div>
          </div>
        ` : state.teamDetailSection === 'execution' ? `
          <div style="display:flex;flex-direction:column;gap:12px;">
            <!-- TeamActivity.tsx Dual-Mode Panel -->
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
              <div class="section-header" style="margin:0;">
                <span class="section-title">团队活动（TeamActivity）</span>
                <div class="tabs">
                  <button class="tab-btn ${state.teamActivityMode==='members'?'active':''}" data-action="team-act-mode" data-val="members">成员运行状态</button>
                  <button class="tab-btn ${state.teamActivityMode==='activity'?'active':''}" data-action="team-act-mode" data-val="activity">领导者评估</button>
                </div>
              </div>
              ${state.teamActivityMode === 'members' ? `
                <div style="display:flex;flex-direction:column;gap:8px;">
                  ${(tm.membersStatus || []).map(ms => `
                    <div style="padding:10px 12px;border:1px solid var(--border-subtle);border-radius:8px;background:#FAF9F6;">
                      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                        <strong>${esc(ms.name)}</strong>
                        <span class="pill ${ms.status==='working'?'pill-success':ms.status?'pill-neutral':'pill-accent'}">${ms.status==='working'?'执行中':ms.status==='idle'?'空闲':ms.status||'人类成员'} · ${ms.lastActive}</span>
                      </div>
                      ${ms.activeIssues.length ? ms.activeIssues.map(iss => `<button class="btn btn-sm btn-ghost" style="color:var(--accent);padding-left:0;" data-action="open-subpage" data-subpage="task-full" data-id="${iss.id}">▸ ${taskDisplayId(iss.id)} · ${esc(iss.title)}</button>`).join('') : '<div class="muted" style="font-size:11.5px;">当前无活跃在途任务</div>'}
                    </div>
                  `).join('')}
                </div>
              ` : `
                <div style="display:flex;flex-direction:column;gap:8px;">
                  ${(tm.leaderEvals || []).map(ev => `
                    <div style="padding:10px 12px;border:1px solid var(--border-subtle);border-radius:8px;background:#FAF9F6;">
                      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                        <strong>${esc(ev.agentName)}</strong>
                        <span class="pill ${ev.outcome==='action'?'pill-accent':ev.outcome==='failed'?'pill-danger':'pill-neutral'}">${ev.outcome==='action'?'已采取行动':ev.outcome==='failed'?'评估失败':'无需行动'} · ${ev.time}</span>
                      </div>
                      <div class="secondary" style="font-size:12.5px;margin-bottom:6px;">${esc(ev.reason)}</div>
                      <button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="task-full" data-id="${ev.taskId}">查看任务 ${taskDisplayId(ev.taskId)} →</button>
                    </div>
                  `).join('') || '<div class="muted" style="font-size:12px;">暂无领导者评估记录</div>'}
                </div>
              `}
            </div>

            <!-- Leader & Instructions & Dispatch to Leader -->
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
              <div class="section-title">领导者与工作规约</div>
              <div class="field"><label class="field-label">领导者 Agent（负责拆解、派发与汇总，须为本团队 Agent 成员）</label>
                <select class="input" id="teamLeaderSel" ${archived?'disabled':''}>
                  <option value="">不设置领导者</option>
                  ${tm.agentMembers.map(am => { const ag = state.agents.find(a => a.id === am.agentId); return ag ? `<option value="${ag.id}" ${ag.id===tm.leaderAgentId?'selected':''}>${esc(ag.name)} (${ag.runtime})</option>` : ''; }).join('')}
                </select>
              </div>
              <div class="field"><label class="field-label">团队职责与协作规约（Team Instructions）</label><textarea class="textarea" id="teamInstrInp" ${archived?'disabled':''}>${esc(tm.instructions)}</textarea></div>
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <span class="muted" style="font-size:11.5px;">设置领导者后，团队即可直接承接任务；加入团队不会改变 Agent 的资产归属。</span>
                <button class="btn btn-sm btn-primary" ${archived?'disabled':''} data-action="team-save-exec" data-id="${tm.id}">保存执行配置</button>
              </div>
              <div style="padding:10px 12px;border:1px solid var(--border-subtle);border-radius:8px;background:#FAF9F6;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                <div><strong style="font-size:12.5px;">交给领导者协调</strong><div class="muted" style="font-size:11.5px;">选定任务后生成领导者子任务，结果留在原任务树。</div></div>
                <div style="display:flex;gap:6px;align-items:center;">
                  <select class="input" id="teamDispatchTaskSel" style="height:28px;font-size:12px;" ${!tm.leaderAgentId||archived?'disabled':''}>
                    <option value="">选择任务指派给团队…</option>
                    ${state.tasks.map(t => `<option value="${t.id}">${taskDisplayId(t)} · ${esc(t.title)}</option>`).join('')}
                  </select>
                  <button class="btn btn-sm btn-soft" ${!tm.leaderAgentId||archived?'disabled':''} data-action="team-dispatch-task" data-id="${tm.id}">派发</button>
                </div>
              </div>
            </div>
          </div>
        ` : state.teamDetailSection === 'assets' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
            <div class="section-header" style="margin:0;"><span class="section-title">资产与配额</span><span class="pill pill-neutral mono">配额：Agent ${tm.maxAgents || 10} · 成员 ${tm.maxMembers}</span></div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${assetKinds.map(([k,l]) => `<span class="pill pill-neutral">${l} ${(tm.assetItems || []).filter(a=>a.kind===k).length}</span>`).join('')}
            </div>
            <div>
              ${(tm.assetItems || []).map(a => {
                const kl = (assetKinds.find(x => x[0] === a.kind) || [a.kind, a.kind])[1];
                return `<div class="action-row" style="padding-inline:4px;"><div><span class="pill pill-neutral" style="margin-right:6px;">${kl}</span><strong>${esc(a.name)}</strong> <span class="mono muted">#${a.id}</span></div><button class="btn btn-sm btn-danger-soft" ${archived?'disabled':''} data-action="team-release-asset" data-id="${tm.id}" data-val="${a.kind}|${a.id}">释放</button></div>`;
              }).join('') || '<div class="muted" style="font-size:12px;">暂无已挂载资产</div>'}
            </div>
            <div style="display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;padding-top:8px;border-top:1px solid var(--border-subtle);">
              <div class="field" style="width:130px;"><label class="field-label">资产类型</label><select class="input" id="teamAssetKindSel">${assetKinds.map(([k,l])=>`<option value="${k}">${l}</option>`).join('')}</select></div>
              <div class="field" style="flex:1;min-width:140px;"><label class="field-label">资产 ID 或名称</label><input class="input" id="teamAssetIdInp" placeholder="例如：42 或 支付对账工具"/></div>
              <button class="btn btn-sm btn-primary" ${archived?'disabled':''} data-action="team-claim-asset" data-id="${tm.id}">+ 挂载</button>
            </div>
          </div>
        ` : `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:14px;border-left:3px solid var(--danger);">
            <div class="section-title" style="color:var(--danger);">危险区（状态切换与 Owner 转让）</div>
            <div>
              <div class="muted" style="font-size:12px;margin-bottom:6px;">当前状态：<strong>${stLabel}</strong></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                ${[['active','运行中'],['paused','已暂停'],['archived','已归档']].filter(([k])=>k!==tm.status).map(([k,l])=>`<button class="btn btn-sm ${k==='archived'?'btn-danger-soft':''}" data-action="team-set-status" data-id="${tm.id}" data-val="${k}">${k==='archived'&&state.teamConfirmArchive?'确认归档团队':`切换到 ${l}`}</button>`).join('')}
              </div>
            </div>
            <div style="padding-top:10px;border-top:1px solid var(--border-subtle);display:flex;flex-direction:column;gap:8px;">
              <div class="field"><label class="field-label">转让 Owner 给团队成员</label>
                <select class="input" id="teamTransferSel" style="max-width:300px;">
                  <option value="">选择新 Owner…</option>
                  ${otherMems.map(m => `<option value="${m.id}">${esc(m.name)} (${m.id})</option>`).join('')}
                </select>
              </div>
              <label style="display:flex;align-items:center;gap:6px;font-size:12px;"><input type="checkbox" id="teamTransferChk"/> 我确认转让后自己降为成员</label>
              <div><button class="btn btn-sm btn-danger-soft" data-action="team-transfer-owner" data-id="${tm.id}">转让 owner</button></div>
            </div>
          </div>
        `}
      `;
    }

    // 4. Agent Detail (EXACT 6 Top Tabs + 5 Cap Sub-tabs + 7 Set Sub-tabs from AgentDetail.tsx!)
    if (sp.type === 'agent-detail') {
      const a = state.agents.find(x => x.id === sp.id) || state.agents[0];
      return `
        ${subpageBar('Agent', `${a.name} (${a.slug} · ${a.ver})`, `
          <button class="pill pill-success" data-action="open-drawer" data-drawer="agent-health" data-id="${a.id}">● 探活 pass ▸</button>
          <button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="assign-confirm" data-id="WS-108">＋ 指派工作</button>
          <button class="btn btn-icon btn-sm" data-action="open-popover" data-pop="agent-more" data-id="${a.id}">${ICONS.more}</button>
        `)}
        <div class="underline-tabs" style="overflow-x:auto;white-space:nowrap;">
          ${[['overview','概览'],['work','工作'],['cap','能力 (5 子栏)'],['set','设置 (7 子栏)'],['memory','记忆'],['chat','对话']].map(([k,l]) =>
            `<button class="utab ${state.agentTab===k?'active':''}" data-action="agent-tab" data-val="${k}">${l}</button>`
          ).join('')}
        </div>

        ${state.agentTab === 'overview' ? `
          <div class="${compact ? '' : 'grid-main-side'}" style="${compact ? 'display:flex;flex-direction:column;gap:12px;' : ''}">
            <div style="display:flex;flex-direction:column;gap:12px;">
              <div class="${compact ? 'grid-2' : 'grid-3'}">
                <div class="kpi-card"><div class="kpi-label">累计交付任务</div><div class="kpi-value">${a.tasks}</div></div>
                <div class="kpi-card"><div class="kpi-label">近 30 天成功率</div><div class="kpi-value" style="color:var(--success);">96%</div></div>
                <div class="kpi-card"><div class="kpi-label">Token 软/硬上限</div><div class="kpi-value" style="font-size:15px;">${Math.round(a.tokenSoft/1000)}k/${Math.round(a.tokenHard/1000)}k</div></div>
              </div>
              <div class="card card-pad">
                <div class="section-header"><span class="section-title">Now · 当前活跃运行</span><button class="btn btn-sm" data-action="open-subpage" data-subpage="trace">查看 Transcript ▸</button></div>
                <div class="action-row" style="padding-inline:0;"><div><span class="mono">run-8840</span> · WS-108 三端界面重设计</div><span class="pill pill-accent">运行中</span></div>
              </div>
            </div>
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;font-size:12.5px;">
              <div class="section-title">只读配置摘要（点击「去编辑」直跳目标子栏）</div>
              <div style="display:flex;justify-content:space-between;"><span>运行时 / 模型</span><span><span class="pill pill-ai">${a.runtime}</span> <span class="mono">${a.model}</span></span></div>
              <div style="display:flex;justify-content:space-between;"><span>Access 范围</span><span>${a.accessVis} / ${a.accessRun} <button class="btn btn-sm btn-ghost" style="color:var(--accent);" data-action="agent-goto" data-top="set" data-sub="access">去编辑 ▸</button></span></div>
              <div style="display:flex;justify-content:space-between;"><span>归属域 / 团队</span><span>${a.domain} · ${a.team}</span></div>
              <div style="display:flex;justify-content:space-between;"><span>技能与 MCP</span><span>${a.tools.length} 项 <button class="btn btn-sm btn-ghost" style="color:var(--accent);" data-action="agent-goto" data-top="cap" data-sub="mcp">去编辑 ▸</button></span></div>
            </div>
          </div>
        ` : state.agentTab === 'work' ? `
          <div class="card card-pad">
            <div class="section-header"><span class="section-title">负责的任务与定时任务</span><button class="btn btn-sm btn-soft" data-action="go" data-page="tasks">打开看板同款视图 →</button></div>
            ${state.tasks.slice(0,3).map(t => `<div class="action-row" style="padding-inline:0;cursor:pointer;" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}"><div><span class="mono muted">${t.id}</span> <strong>${esc(t.title)}</strong></div><span class="pill pill-accent">${t.status}</span></div>`).join('')}
          </div>
        ` : state.agentTab === 'cap' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
            <div class="tabs" style="flex-wrap:wrap;">
              ${[['prompt','指令与 SOP'],['skills','技能包'],['mcp','MCP 挂载'],['integrations','IM 集成'],['knowledge','知识源与编排']].map(([k,l]) =>
                `<button class="tab-btn ${state.agentCapSub===k?'active':''}" data-action="agent-cap-sub" data-val="${k}">${l}</button>`
              ).join('')}
            </div>
            ${state.agentCapSub === 'prompt' ? `
              <div class="card" style="padding:10px;background:#FAF9F6;">
                <div style="display:flex;justify-content:space-between;font-size:12px;"><strong>平台维护层（只读）</strong><button class="btn btn-sm btn-ghost" data-action="toggle-plat-prompt">${state.showPlatformPrompt?'收起':'展开'}</button></div>
                ${state.showPlatformPrompt ? '<div class="mono muted" style="margin-top:6px;font-size:11.5px;">[Platform Guard] 越权统一返回 404；写动作受状态转换层门禁约束。</div>' : ''}
              </div>
              <div class="field"><label class="field-label">系统提示词（System Prompt）</label><textarea class="textarea">${esc(a.prompt)}</textarea></div>
              <div class="field"><label class="field-label">角色定义（Role Def）</label><textarea class="textarea" style="min-height:52px;">${esc(a.roleDef)}</textarea></div>
              <div class="field"><label class="field-label">标准作业流程（SOP）</label><textarea class="textarea" style="min-height:56px;">${esc(a.sop)}</textarea></div>
              <div class="field"><label class="field-label">会话开场白（最多 3 条）</label><div style="display:flex;gap:6px;flex-wrap:wrap;">${a.openers.map(o => `<span class="pill pill-neutral">${esc(o)}</span>`).join('')}</div></div>
            ` : state.agentCapSub === 'skills' ? `
              <div style="display:flex;flex-direction:column;gap:8px;">
                ${a.tools.map(tl => `<div class="action-row" style="padding-inline:0;"><span class="mono">${tl}</span><span class="pill pill-success">workspace 层已绑定</span></div>`).join('')}
              </div>
            ` : state.agentCapSub === 'mcp' ? `
              <div class="section-header" style="margin:0;"><span class="section-title">工作区 MCP 服务器挂载</span><button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="mcp-edit">+ 添加 / 编辑 Form/JSON</button></div>
              <div class="action-row" style="padding-inline:0;"><span class="mono">mysql-readonly · stdio</span><button class="btn btn-sm" data-action="open-modal" data-modal="mcp-edit">编辑</button></div>
            ` : state.agentCapSub === 'integrations' ? `
              <div class="${compact ? '' : 'grid-3'}" style="${compact ? 'display:flex;flex-direction:column;gap:8px;' : ''}">
                ${[['飞书','已连接','pill-success'],['钉钉','未连接','pill-neutral'],['Slack','已绑定','pill-success'],['企业微信','未配置','pill-neutral'],['自托管 IM','可用','pill-accent'],['Telegram','未启用','pill-neutral']].map(([im,st,cl]) => `
                  <div class="card card-pad"><div style="display:flex;justify-content:space-between;margin-bottom:6px;"><strong>${im}</strong><span class="pill ${cl}">${st}</span></div><button class="btn btn-sm" data-action="open-modal" data-modal="channel-qr">配置 / 扫码</button></div>
                `).join('')}
              </div>
            ` : `
              <div class="action-row" style="padding-inline:0;"><span>工作区产品与架构知识库（MySQL + 对象存储）</span><span class="pill pill-success">只读挂载 · Fencing</span></div>
              <div class="action-row" style="padding-inline:0;"><span>编排引用：审查流水线 v3 · 节点 #2</span><button class="btn btn-sm" data-action="open-subpage" data-subpage="orch-canvas">查看画布</button></div>
            `}
          </div>
        ` : state.agentTab === 'set' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
            <div class="tabs" style="flex-wrap:wrap;">
              ${[['general','通用'],['access','Access'],['env','环境变量'],['cli','CLI 参数'],['gates','闸门'],['probe','探活'],['danger','危险区']].map(([k,l]) =>
                `<button class="tab-btn ${state.agentSetSub===k?'active':''}" data-action="agent-set-sub" data-val="${k}">${l}</button>`
              ).join('')}
            </div>
            ${state.agentSetSub === 'general' ? `
              <div class="grid-2">
                <div class="field"><label class="field-label">自动发现运行时（不收 API Key）</label><select class="input"><option selected>${a.runtime}</option><option>Codex CLI</option><option>Claude Code</option><option>Hermes CLI</option><option>DSh CLI</option></select></div>
                <div class="field"><label class="field-label">模型（运行时发现列表）</label><input class="input mono" value="${a.model}" /></div>
                <div class="field"><label class="field-label">Token 软上限 / 硬上限</label><input class="input mono" value="${a.tokenSoft} / ${a.tokenHard}" /></div>
                <div class="field"><label class="field-label">IO 脱敏过滤（io_filter）</label><select class="input"><option ${a.ioFilter==='none'?'selected':''}>none</option><option ${a.ioFilter==='pii_mask'?'selected':''}>pii_mask</option><option ${a.ioFilter==='strict_secret'?'selected':''}>strict_secret</option></select></div>
              </div>
            ` : state.agentSetSub === 'access' ? `
              <div class="grid-2">
                <div class="field"><label class="field-label">可见范围（Visibility）</label><select class="input"><option selected>${a.accessVis}</option><option>仅我</option><option>指定成员</option></select></div>
                <div class="field"><label class="field-label">可运行范围（Runnable）</label><select class="input"><option selected>${a.accessRun}</option><option>全工作区</option><option>仅我</option></select></div>
              </div>
            ` : state.agentSetSub === 'env' ? `
              <div style="display:flex;justify-content:space-between;align-items:center;"><span class="mono">WORKSPACE_MODE = ${state.revealEnvSecret?'isolated_worktree':'********'}</span><button class="btn btn-sm" data-action="toggle-env-reveal">${state.revealEnvSecret?'隐藏':'👁 30s 临时查看'}</button></div>
            ` : state.agentSetSub === 'cli' ? `
              <div class="yaml-box">launch preview:\n${a.runtime.toLowerCase().replace(' ','-')} ${a.cliArgs.join(' ')}</div>
            ` : state.agentSetSub === 'gates' ? `
              <div class="action-row" style="padding-inline:0;"><span>写生产库与破坏性工具调用</span><span class="pill pill-warning">强制 HITL 人工审批</span></div>
            ` : state.agentSetSub === 'probe' ? `
              <div style="display:flex;justify-content:space-between;align-items:center;"><span>最近 8 次探活：7 pass / 1 recovered</span><button class="btn btn-sm" data-action="open-drawer" data-drawer="agent-health" data-id="${a.id}">打开探活全量抽屉 ▸</button></div>
            ` : `
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button class="btn btn-sm" data-action="open-modal" data-modal="confirm-delete" data-payload="归档 Agent ${a.name}">归档（软删除）</button>
                <button class="btn btn-sm btn-danger-soft" data-action="open-subpage" data-subpage="agent-delete" data-id="${a.id}">彻底删除（前置检查 ▸）</button>
              </div>
            `}
          </div>
        ` : state.agentTab === 'memory' ? `
          <div class="card card-pad">
            <div class="section-header"><span class="section-title">Agent 专属与同域能力组共享记忆</span><button class="btn btn-sm btn-soft" data-action="open-drawer" data-drawer="memory-detail" data-id="L2">查看来源链</button></div>
            ${a.memories.map(m => `<div class="action-row" style="padding-inline:0;"><span>${esc(m)}</span><span class="pill pill-ai">同域共享</span></div>`).join('')}
          </div>
        ` : `
          <div class="card card-pad">
            <div class="section-header"><span class="section-title">与 ${esc(a.name)} 直接对话测试（内嵌 ChatWindow）</span><button class="btn btn-sm btn-primary" data-action="go" data-page="chat">在对话中心全屏继续 →</button></div>
            <div class="secondary" style="font-size:12.5px;">切栏不丢会话显示，一条消息对应一条独立 Run。</div>
          </div>
        `}

        <div style="margin-top:12px;display:flex;justify-content:flex-end;gap:8px;padding:10px 14px;background:#FFFFFF;border:1px solid var(--border-default);border-radius:10px;">
          <span class="muted" style="margin-right:auto;font-size:12px;align-self:center;">草稿容器驻留壳层 · 跨栏切换不丢修改 · 保存恰一次 PUT</span>
          <button class="btn btn-sm" data-action="close-subpage">放弃</button>
          <button class="btn btn-sm btn-primary" data-action="toast-save" data-msg="已一次 PUT 保存 ${esc(a.name)} 全部配置">保存全部配置</button>
        </div>
      `;
    }

    // 5. Task Full Detail (Multica Issue Detail × AgentFlow Distributed Parity)
    if (sp.type === 'task-full') {
      const t = state.tasks.find(x => x.id === sp.id) || state.tasks[0];
      const isPinned = state.tdPinnedTasks.includes(t.id);
      const usage = taskUsageSummary(t);
      const optFields = t.visibleOptFields || ['priority', 'dates', 'tags'];
      const subs = t.subscribers || [];
      const sysEvts = t.sysEvents || [];
      const prs = t.prs || [];
      const renderRunCard = (r) => {
        const exp = Boolean(state.tdExpandedRuns[r.id]);
        const isFail = r.status === 'failed';
        const isRun = r.status === 'running';
        const stLabel = isFail ? '失败' : isRun ? '运行中' : '已完成';
        const stPill = isFail ? 'pill-danger' : isRun ? 'pill-accent' : 'pill-success';
        const steps = r.steps || [];
        return `
          <div class="td-run-box ${isFail ? 'failed' : ''}" id="run-card-${r.id}">
            <div class="td-run-head">
              <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
                <span class="pill ${stPill}">${stLabel}</span>
                <strong class="mono">${r.id}</strong>
                <span>${esc(r.agent)}</span>
                <span class="muted">· ${esc(r.trigger || '自动派发')}</span>
                ${r.errorReason ? `<span class="pill pill-danger">${esc(r.errorReason)}</span>` : ''}
              </div>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="mono muted">${r.duration || '1m 10s'} · ${r.tokens || '120K'}</span>
                ${isFail ? `<button class="btn btn-sm btn-primary" data-action="td-retry-run" data-id="${t.id}" data-val="${r.id}">↻ 重试运行</button>` : ''}
                <button class="btn btn-sm" data-action="td-toggle-run-steps" data-val="${r.id}">${exp ? '▾ 收起过程' : `▸ 查看执行过程 (${r.stepsCount || steps.length} 步)`}</button>
                <button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="run-log" data-id="${t.id}" data-payload="${r.id}">打开完整日志</button>
              </div>
            </div>
            ${r.filesDiff || r.branch ? `
              <div style="padding:0 11px 8px;display:flex;gap:6px;flex-wrap:wrap;font-size:11.5px;">
                ${r.filesDiff ? `<span class="pill pill-neutral mono">📄 ${esc(r.filesDiff)}</span>` : ''}
                ${r.cmdsCount ? `<span class="pill pill-neutral mono">⌘ ${r.cmdsCount} 条命令</span>` : ''}
                ${r.branch ? `<span class="pill pill-ai mono">⎇ ${esc(r.branch)}</span>` : ''}
              </div>
            ` : ''}
            ${exp ? `
              <div class="td-run-steps">
                ${(r.stepsCount || 0) > steps.length ? `<button class="btn btn-sm btn-ghost" style="align-self:flex-start;font-size:11.5px;" data-action="open-modal" data-modal="run-log" data-id="${t.id}" data-payload="${r.id}">显示前面的 ${(r.stepsCount || 0) - steps.length} 个步骤（完整日志 ↗）</button>` : ''}
                ${steps.map(st => `
                  <div class="td-step-row">
                    <div style="display:flex;align-items:center;gap:7px;min-width:0;">
                      <span class="mono muted">${st.ts}</span>
                      <span class="pill ${st.kind==='cmd'?'pill-accent':st.kind==='patch'?'pill-success':'pill-ai'}" style="font-size:10.5px;">${st.kind==='cmd'?'命令':st.kind==='patch'?'补丁':'思考'}</span>
                      <span class="truncate" style="font-weight:500;">${esc(st.label)}</span>
                    </div>
                    <span class="muted truncate" style="max-width:220px;font-size:11px;">${esc(st.detail)}</span>
                  </div>
                `).join('') || '<div class="muted" style="font-size:12px;">暂无步骤明细</div>'}
                <div style="display:flex;justify-content:flex-end;margin-top:4px;">
                  <button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="run-log" data-id="${t.id}" data-payload="${r.id}">查看甘特时间轴与完整日志 ↗</button>
                </div>
              </div>
            ` : ''}
          </div>
        `;
      };

      const standaloneRuns = (t.runs || []).filter(r => !(t.comments || []).some(c => c.runId === r.id));
      const mmItems = [
        { id: 'td-sec-desc', tip: '任务描述', cls: '' },
        { id: 'td-sec-sub', tip: `子任务 (${t.children.length})`, cls: '' },
        ...t.comments.map((c, idx) => ({ id: `td-cm-${c.id}`, tip: `${c.author}：${c.text.slice(0, 18)}`, cls: c.runId ? 'run-fail' : '' })),
        ...standaloneRuns.map(r => ({ id: `run-card-${r.id}`, tip: `${r.id} · ${r.agent}`, cls: r.status==='failed'?'run-fail':r.status==='succeeded'?'run-ok':'' }))
      ];

      return `
        <div class="subpage-bar">
          <div style="display:flex;align-items:center;gap:6px;min-width:0;flex-wrap:wrap;">
            <button class="btn btn-sm" data-action="close-subpage">${ICONS.back} 任务</button>
            ${t.parent ? `<span class="crumb-sep">/</span><button class="btn btn-sm btn-ghost mono" style="padding:0 5px;" data-action="toast-save" data-msg="已定位父任务 ${taskDisplayId(t.parent.id)} ${t.parent.title}">${taskDisplayId(t.parent.id)}</button>` : ''}
            <span class="crumb-sep">›</span>
            <strong class="truncate" style="font-size:13.5px;">${taskDisplayId(t)} ${esc(t.title)}</strong>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <button class="btn btn-sm ${isPinned?'btn-soft':''}" data-action="td-toggle-pin" data-id="${t.id}" title="${isPinned?'取消固定到侧边栏':'固定到侧边栏'}">📌 ${isPinned?'已固定':'固定'}</button>
            <button class="btn btn-sm btn-soft" data-action="go" data-page="chat">💬 继续对话</button>
            <button class="btn btn-sm" data-action="open-modal" data-modal="quick-action" data-id="${t.id}">⚡ 快捷动作</button>
            <button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="mark-done" data-id="${t.id}">完成（需证据）</button>
            <button class="btn btn-sm btn-icon" data-action="open-popover" data-pop="task-more" data-id="${t.id}" title="更多任务操作">⋯</button>
            ${!compact ? `<button class="btn btn-sm btn-icon ${state.tdInspectorOpen?'btn-soft':''}" data-action="td-toggle-insp" title="切换右侧属性检视栏">◧</button>` : ''}
          </div>
        </div>

        <div class="td-shell ${compact ? 'compact' : (!state.tdInspectorOpen ? 'insp-hidden' : '')}">
          <!-- Main Scroll Column -->
          <div class="td-main-wrap">
            ${!compact ? `
              <nav class="td-minimap" aria-label="快速跳转到讨论" title="快速跳转到讨论">
                ${mmItems.map((m, i) => `<button class="td-mm-tick ${m.cls} ${i===0?'active':''}" data-action="td-jump" data-val="${m.id}" title="${esc(m.tip)}"></button>`).join('')}
              </nav>
            ` : ''}

            <!-- Title, Parent Progress Pill, Inline-Editable Rich Description -->
            <div class="card card-pad" id="td-sec-desc" style="overflow:hidden;">
              ${state.tdEditingTitle ? `
                <div style="display:flex;gap:6px;margin-bottom:8px;align-items:center;flex-wrap:wrap;min-width:0;">
                  <input class="input" id="tdTitleInput" style="flex:1 1 220px;min-width:0;width:100%;font-size:16px;font-weight:700;height:36px;" value="${esc(t.title)}" />
                  <div style="display:flex;gap:6px;flex-shrink:0;">
                    <button class="btn btn-sm btn-primary" data-action="td-save-title" data-id="${t.id}">保存</button>
                    <button class="btn btn-sm" data-action="td-cancel-edit">取消</button>
                  </div>
                </div>
              ` : `<div class="td-inline-title" data-action="td-edit-title" title="点击直接编辑标题">${esc(t.title)}</div>`}

              ${t.parent ? `
                <div class="td-parent-pill" data-action="toast-save" data-msg="父任务 ${taskDisplayId(t.parent.id)} · ${t.parent.title}（${t.parent.done}/${t.parent.total} 已完成）">
                  <span class="muted">属于父任务</span>
                  <span class="status-dot dot-accent"></span>
                  <strong class="mono">${taskDisplayId(t.parent.id)}</strong>
                  <span>${esc(t.parent.title)}</span>
                  <span class="pill pill-accent mono" style="padding:1px 6px;font-size:11px;">◐ ${t.parent.done}/${t.parent.total}</span>
                </div>
              ` : ''}

              ${state.tdEditingDesc ? `
                <div style="display:flex;flex-direction:column;gap:8px;margin-bottom:10px;">
                  <textarea class="textarea" id="tdDescInput" style="min-height:110px;font-size:13px;">${esc(t.desc)}</textarea>
                  <div style="display:flex;gap:6px;justify-content:flex-end;">
                    <button class="btn btn-sm" data-action="td-cancel-edit">取消</button>
                    <button class="btn btn-sm btn-primary" data-action="td-save-desc" data-id="${t.id}">保存描述</button>
                  </div>
                </div>
              ` : `<div class="td-desc-view" data-action="td-edit-desc" title="点击直接编辑描述（支持行内代码）">${renderRichText(t.desc)}</div>`}

              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding-top:6px;border-top:1px solid var(--border-subtle);">
                ${['👍','🚀','👀','✅','🎉'].map(em => `<button class="reaction-chip ${t.reactions[em]?'active':''}" data-action="react-task" data-id="${t.id}" data-emoji="${em}">${em} ${t.reactions[em]||0}</button>`).join('')}
                <button class="btn btn-sm" style="margin-left:auto;" data-action="add-mock-att" data-id="${t.id}">${ICONS.paperclip} 添加附件 (${t.attachments.length})</button>
              </div>
              ${t.attachments.length ? `
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
                  ${t.attachments.map(at => `<span class="pill pill-neutral mono" style="font-size:11px;">📎 ${esc(at.name)} (${at.size})</span>`).join('')}
                </div>
              ` : ''}
            </div>

            <!-- Sub-Issues Section -->
            <div class="card card-pad" id="td-sec-sub">
              <div class="section-header" style="margin-bottom:8px;">
                <span class="section-title">子任务（Sub-Issues · ${t.children.length}）</span>
                <button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="create-subtask" data-id="${t.id}">+ 添加子任务</button>
              </div>
              ${t.children.length ? t.children.map(ch => `
                <div class="action-row" style="padding-inline:4px;">
                  <div style="display:flex;align-items:center;gap:8px;min-width:0;">
                    <span class="status-dot ${ch.status==='done'?'dot-success':'dot-accent'}"></span>
                    <span class="mono muted">${taskDisplayId(ch.id)}</span>
                    <strong class="truncate" style="font-size:13px;">${esc(ch.title)}</strong>
                  </div>
                  <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
                    ${ch.assignee ? `<span class="pill pill-neutral">${esc(ch.assignee)}</span>` : ''}
                    <span class="pill ${ch.status==='done'?'pill-success':'pill-accent'}">阶段 ${ch.stage || 1} · ${ch.status==='done'?'已完成':'进行中'}</span>
                  </div>
                </div>
              `).join('') : '<div class="muted" style="font-size:12.5px;">暂无子任务，点击右上角「+ 添加子任务」创建并可自动触发 Agent 执行。</div>'}
            </div>

            <!-- Activity & Threaded Comments Section -->
            <div style="display:flex;flex-direction:column;gap:10px;">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;padding:2px 2px;">
                <strong style="font-size:14.5px;">动态</strong>
                <div style="display:flex;align-items:center;gap:8px;">
                  <button class="btn btn-sm ${t.subscribed?'btn-soft':''}" data-action="td-toggle-sub" data-id="${t.id}">🔔 ${t.subscribed?'已订阅':'订阅'}</button>
                  <button class="avatar-stack" style="background:none;padding:2px;cursor:pointer;" data-action="open-popover" data-pop="task-subscribers" data-id="${t.id}" title="查看订阅者列表 (${subs.length})">
                    ${subs.slice(0, 4).map(s => `<span class="avatar avatar-sm ${s.type==='agent'?'avatar-agent':'avatar-human'}">${esc(s.abbr)}</span>`).join('')}
                    ${subs.length > 4 ? `<span class="pill pill-neutral mono" style="margin-left:4px;font-size:11px;">+${subs.length - 4}</span>` : ''}
                  </button>
                </div>
              </div>

              <!-- Collapsed System Events Group -->
              ${sysEvts.length ? `
                <div>
                  <button class="td-sys-fold" style="width:100%;justify-content:space-between;" data-action="td-toggle-sysevents">
                    <span>${state.tdSysEventsOpen ? '▾' : '▸'} ${sysEvts.length} 条系统动态（创建 / 状态流转 / 租约记录）</span>
                    <span class="muted">${sysEvts[sysEvts.length - 1].time}</span>
                  </button>
                  ${state.tdSysEventsOpen ? `
                    <div class="card card-pad" style="margin-top:6px;padding:10px 14px;display:flex;flex-direction:column;gap:6px;font-size:12px;">
                      ${sysEvts.map(ev => `<div style="display:flex;justify-content:space-between;gap:8px;"><span><strong>${esc(ev.actor)}</strong> ${esc(ev.text)}</span><span class="muted">${ev.time}</span></div>`).join('')}
                    </div>
                  ` : ''}
                </div>
              ` : ''}

              <!-- Threaded Comments (with embedded Run Cards + Nested Replies + Resolve/Collapse) -->
              ${t.comments.map(cm => {
                const collapsed = Boolean(state.tdCollapsedThreads[cm.id]);
                const linkedRun = cm.runId ? (t.runs || []).find(r => r.id === cm.runId) : null;
                return `
                  <div class="td-thread-card ${cm.resolved?'resolved':''}" id="td-cm-${cm.id}">
                    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                      <div style="display:flex;align-items:center;gap:8px;">
                        <span class="avatar avatar-sm ${cm.type==='agent'?'avatar-agent':'avatar-human'}">${esc(cm.abbr || cm.author.slice(0,2))}${cm.online?'<span class="avatar-ai-dot"></span>':''}</span>
                        <strong style="font-size:13px;">${esc(cm.author)}</strong>
                        <span class="muted" style="font-size:11.5px;">${cm.time}</span>
                        ${cm.resolved ? '<span class="pill pill-success">✓ 已解决</span>' : ''}
                      </div>
                      <div style="display:flex;align-items:center;gap:4px;">
                        <button class="btn btn-sm btn-ghost" data-action="td-toggle-thread" data-val="${cm.id}" title="收起/展开讨论">${collapsed?'▸ 展开':'▾ 收起'}</button>
                        <button class="btn btn-sm btn-ghost" data-action="td-react-cm" data-id="${t.id}" data-val="${cm.id}">👍 ${(cm.reactions&&cm.reactions['👍'])||0}</button>
                        <button class="btn btn-sm btn-ghost" data-action="td-resolve-cm" data-id="${t.id}" data-val="${cm.id}">${cm.resolved?'重开':'✓ 解决'}</button>
                        <button class="btn btn-sm btn-ghost" style="color:var(--accent);" data-action="open-modal" data-modal="scx-child" data-id="${t.id}" data-payload="${esc(cm.text)}">↗ SCX-01 建子任务</button>
                      </div>
                    </div>
                    ${!collapsed ? `
                      <div style="font-size:13px;line-height:1.6;margin-top:8px;">${renderRichText(cm.text)}</div>
                      ${linkedRun ? renderRunCard(linkedRun) : ''}
                      ${(cm.replies || []).length ? `
                        <div class="td-reply-list">
                          ${cm.replies.map(rp => `
                            <div style="font-size:12.5px;">
                              <div style="display:flex;align-items:center;gap:6px;margin-bottom:2px;">
                                <span class="avatar avatar-sm ${rp.type==='agent'?'avatar-agent':'avatar-human'}">${esc(rp.abbr || rp.author.slice(0,2))}</span>
                                <strong>${esc(rp.author)}</strong>
                                <span class="muted" style="font-size:11px;">${rp.time}</span>
                              </div>
                              <div class="secondary" style="padding-left:28px;">${esc(rp.text)}</div>
                            </div>
                          `).join('')}
                        </div>
                      ` : ''}
                      <div class="td-inline-reply">
                        <span class="avatar avatar-sm avatar-human">AL</span>
                        <input class="input" id="replyInp-${cm.id}" style="flex:1;height:28px;font-size:12px;" placeholder="回复 ${esc(cm.author)}…" />
                        <button class="btn btn-sm btn-soft" data-action="td-post-reply" data-id="${t.id}" data-val="${cm.id}">回复</button>
                      </div>
                    ` : ''}
                  </div>
                `;
              }).join('')}

              <!-- Standalone Agent Run Cards in Timeline -->
              ${standaloneRuns.length ? `
                <div class="card card-pad">
                  <div class="section-header" style="margin-bottom:6px;">
                    <span class="section-title">智能体执行记录（支持展开步骤与完整甘特日志）</span>
                    <button class="btn btn-sm" data-action="open-subpage" data-subpage="trace" data-id="${t.id}">Trace 瀑布流 →</button>
                  </div>
                  <div style="display:flex;flex-direction:column;gap:8px;">
                    ${standaloneRuns.map(renderRunCard).join('')}
                  </div>
                </div>
              ` : ''}
            </div>

            <!-- Sticky Bottom Comment Composer -->
            <div class="td-sticky-composer">
              <textarea class="textarea" id="taskCommentInput" style="min-height:46px;border:none;padding:2px 4px;box-shadow:none;resize:none;" placeholder="留下评论… 支持 @所有人 / @Agent，提交将同步通知订阅者"></textarea>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                <div style="display:flex;gap:6px;">
                  <button class="btn btn-sm btn-ghost" data-action="insert-comment-all">@所有人</button>
                  <button class="btn btn-sm btn-ghost" data-action="add-mock-att" data-id="${t.id}">${ICONS.paperclip} 添加附件</button>
                </div>
                <button class="btn btn-sm btn-primary" data-action="post-task-comment" data-id="${t.id}">↑ 发表评论</button>
              </div>
            </div>
          </div>

          <!-- Right 5-Section Collapsible Inspector Sidebar -->
          ${(compact || state.tdInspectorOpen) ? `
            <aside class="td-inspector">
              <!-- Section 1: 属性 -->
              <div class="td-insp-sec">
                <button class="td-insp-head" data-action="td-toggle-insp-sec" data-val="props">
                  <span>属性</span><span>${state.tdInspCollapsed.props?'▸':'▾'}</span>
                </button>
                ${!state.tdInspCollapsed.props ? `
                  <div class="td-insp-body">
                    <div class="td-insp-row"><span class="td-insp-label">状态</span>${renderStatusSelect(t)}</div>
                    <div class="td-insp-row"><span class="td-insp-label">负责人</span>${renderAssigneeSelect(t)}</div>
                    <div class="td-insp-row">
                      <span class="td-insp-label">项目</span>
                      <select class="input" data-task-project="${t.id}" style="height:24px;font-size:11.5px;padding:0 6px;max-width:142px;">
                        <option value="">无项目</option>
                        ${state.projects.map(p => `<option value="${p.id}" ${t.projectId===p.id?'selected':''}>${esc(p.name)}</option>`).join('')}
                      </select>
                    </div>
                    <div class="td-insp-row">
                      <span class="td-insp-label">阶段</span>
                      <select class="input" data-task-stage="${t.id}" style="height:24px;font-size:11.5px;padding:0 6px;max-width:142px;">
                        ${['无阶段','阶段 1','阶段 2','阶段 3','阶段 4','阶段 5','阶段 6'].map(sg => `<option value="${sg}" ${(t.stage||'无阶段')===sg?'selected':''}>${sg}</option>`).join('')}
                      </select>
                    </div>
                    ${optFields.includes('priority') ? `
                      <div class="td-insp-row">
                        <span class="td-insp-label">优先级</span>
                        <select class="input" data-task-priority="${t.id}" style="height:24px;font-size:11.5px;padding:0 6px;max-width:142px;">
                          ${[['none','无优先级'],['urgent','紧急'],['high','高'],['medium','中'],['low','低']].map(([k,l]) => `<option value="${k}" ${t.priority===k?'selected':''}>${l}</option>`).join('')}
                        </select>
                      </div>
                    ` : ''}
                    ${optFields.includes('dates') ? `
                      <div class="td-insp-row"><span class="td-insp-label">起止日期</span><span class="mono" style="font-size:11.5px;">${t.startDate||'—'} → ${t.dueDate||'—'}</span></div>
                    ` : ''}
                    ${optFields.includes('tags') ? `
                      <div class="td-insp-row" style="align-items:flex-start;"><span class="td-insp-label">标签</span><div style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end;">${t.tags.map(g => `<span class="pill pill-neutral" style="font-size:11px;">${esc(g)}</span>`).join('') || '<span class="muted">无</span>'}</div></div>
                    ` : ''}
                    ${t.props.map(pr => `<div class="td-insp-row"><span class="td-insp-label">${esc(pr.name)}</span><strong>${esc(pr.value)}</strong></div>`).join('')}
                    <button class="btn btn-sm btn-ghost" style="align-self:flex-start;color:var(--accent);padding-left:2px;" data-action="open-popover" data-pop="task-add-field" data-id="${t.id}">+ 添加字段</button>
                  </div>
                ` : ''}
              </div>

              <!-- Section 2: 父任务 -->
              <div class="td-insp-sec">
                <button class="td-insp-head" data-action="td-toggle-insp-sec" data-val="parent">
                  <span>父任务</span><span>${state.tdInspCollapsed.parent?'▸':'▾'}</span>
                </button>
                ${!state.tdInspCollapsed.parent ? `
                  <div class="td-insp-body">
                    ${t.parent ? `
                      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
                        <span class="truncate" style="font-size:12px;"><span class="status-dot dot-accent" style="margin-right:5px;"></span><strong class="mono">${taskDisplayId(t.parent.id)}</strong> ${esc(t.parent.title)}</span>
                        <button class="btn btn-sm btn-ghost" style="height:22px;padding:0 5px;color:var(--danger);" data-action="td-remove-parent" data-id="${t.id}" title="移除父任务">✕</button>
                      </div>
                    ` : `<div style="display:flex;align-items:center;justify-content:space-between;"><span class="muted" style="font-size:12px;">暂无父任务</span><button class="btn btn-sm" data-action="td-set-parent" data-id="${t.id}">+ 关联父任务</button></div>`}
                  </div>
                ` : ''}
              </div>

              <!-- Section 3: Pull Request -->
              <div class="td-insp-sec">
                <button class="td-insp-head" data-action="td-toggle-insp-sec" data-val="pr">
                  <span>Pull Request</span><span>${state.tdInspCollapsed.pr?'▸':'▾'}</span>
                </button>
                ${!state.tdInspCollapsed.pr ? `
                  <div class="td-insp-body">
                    ${prs.length ? prs.map(pr => `
                      <div style="padding:7px 9px;border:1px solid var(--border-subtle);border-radius:8px;background:#FAF9F6;">
                        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:3px;">
                          <strong class="mono" style="font-size:12px;">${pr.id}</strong>
                          <span class="pill ${pr.status==='merged'?'pill-ai':pr.ci==='passed'?'pill-success':'pill-warning'}" style="font-size:10.5px;">${pr.status==='merged'?'Merged':pr.ci==='passed'?'CI ✓':'CI 运行中'}</span>
                        </div>
                        <div style="font-size:12px;margin-bottom:4px;">${esc(pr.title)}</div>
                        <div class="mono muted" style="font-size:11px;">⎇ ${esc(pr.branch)} · ${pr.diff}</div>
                      </div>
                    `).join('') : '<div class="muted" style="font-size:12px;">暂无关联 PR。</div>'}
                  </div>
                ` : ''}
              </div>

              <!-- Section 4: 执行日志 & 聚合用量 -->
              <div class="td-insp-sec">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
                  <button class="td-insp-head" style="width:auto;" data-action="td-toggle-insp-sec" data-val="runs">
                    <span>执行日志</span><span>${state.tdInspCollapsed.runs?'▸':'▾'}</span>
                  </button>
                  <button class="pill pill-ai mono" style="cursor:pointer;font-size:11px;" data-action="open-modal" data-modal="usage-breakdown" data-id="${t.id}" title="点击查看用量与缓存节省明细">${usage.tokLabel} · ${usage.cost}</button>
                </div>
                ${!state.tdInspCollapsed.runs ? `
                  <div class="td-insp-body">
                    <button class="btn btn-sm btn-ghost" style="justify-content:flex-start;padding-left:2px;font-size:12px;" data-action="td-toggle-histruns">
                      ${state.tdShowHistRuns ? '▾' : '▸'} 显示历史运行（${t.runs.length}）
                    </button>
                    ${state.tdShowHistRuns ? `
                      <div style="display:flex;flex-direction:column;gap:5px;">
                        ${t.runs.map(r => `
                          <button class="td-step-row" style="width:100%;text-align:left;cursor:pointer;" data-action="open-modal" data-modal="run-log" data-id="${t.id}" data-payload="${r.id}">
                            <div style="display:flex;align-items:center;gap:6px;min-width:0;">
                              <span class="status-dot ${r.status==='failed'?'dot-danger':r.status==='running'?'dot-accent':'dot-success'}"></span>
                              <span class="truncate" style="font-weight:500;">${esc(r.agent)}</span>
                            </div>
                            <span class="mono muted" style="flex-shrink:0;">${r.tokens}</span>
                          </button>
                        `).join('') || '<div class="muted" style="font-size:12px;">暂无历史运行</div>'}
                      </div>
                    ` : ''}
                  </div>
                ` : ''}
              </div>

              <!-- Section 5: 详情 -->
              <div class="td-insp-sec">
                <button class="td-insp-head" data-action="td-toggle-insp-sec" data-val="details">
                  <span>详情</span><span>${state.tdInspCollapsed.details?'▸':'▾'}</span>
                </button>
                ${!state.tdInspCollapsed.details ? `
                  <div class="td-insp-body">
                    <div class="td-insp-row"><span class="td-insp-label">创建者</span><span style="display:inline-flex;align-items:center;gap:5px;"><span class="avatar avatar-sm ${(t.creator&&t.creator.type==='agent')?'avatar-agent':'avatar-human'}">${esc((t.creator&&t.creator.abbr)||'AL')}</span>${esc((t.creator&&t.creator.name)||'Alex（你）')}</span></div>
                    <div class="td-insp-row"><span class="td-insp-label">创建时间</span><span class="muted">${t.createdAt || '11月28日'}</span></div>
                    <div class="td-insp-row"><span class="td-insp-label">更新时间</span><span class="muted">${t.updated || '刚刚'}</span></div>
                    <div class="td-insp-row"><span class="td-insp-label">执行工作目录</span><button class="btn btn-sm btn-ghost mono" style="height:22px;padding:0 5px;font-size:10.5px;" data-action="toast-save" data-msg="已复制远程工作目录：${esc(t.workdir||'/srv/workspaces/agentflow')}">复制路径</button></div>
                  </div>
                ` : ''}
              </div>
            </aside>
          ` : ''}
        </div>
      `;
    }

    // 6. Change Detail, Agent Delete Precheck, Tool Detail, Orch Canvas, Apply Diff, Trace, Finetune Labeling
    if (sp.type === 'change') {
      const c = state.changes.find(x => x.id === sp.id) || state.changes[0];
      const stages = ['0-change','1-req','2-design','2a-ui-design','3-task','4-dev','5-test','6-review','7-integration'];
      return `
        ${subpageBar('工作台', `数据库变更与任务解析 · ${c.id}`, `
          <span class="pill pill-neutral mono">${c.revision} · ${c.leaseNode}</span>
          <button class="btn btn-sm" data-action="open-modal" data-modal="stage-rollback" data-id="${c.id}">回退阶段</button>
          <button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="stage-advance" data-id="${c.id}">进入下一阶段 (${c.nextPhase})</button>
          <button class="btn btn-sm btn-danger-soft" data-action="open-modal" data-modal="confirm-delete" data-payload="删除变更 ${c.id}">删除</button>
        `)}
        <div class="card card-pad" style="margin-bottom:12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
            <strong style="font-size:14.5px;">${esc(c.title)}</strong>
            <span class="pill pill-accent">持久化于 MySQL · 分布式多副本同步</span>
          </div>
          <div class="secondary" style="font-size:13px;">原始需求：${esc(c.rawReq)}</div>
        </div>
        <div class="${compact ? '' : 'grid-2'}" style="${compact ? 'display:flex;flex-direction:column;gap:12px;' : ''}">
          <div class="card card-pad">
            <div class="section-header"><span class="section-title">任务解析结果（已落库子任务）</span><button class="btn btn-sm btn-soft" data-action="open-drawer" data-drawer="task-parser">重新解析需求</button></div>
            ${c.parsedTasks.map(pt => `<div class="action-row" style="padding-inline:0;"><div><span class="mono muted">${pt.id}</span> <strong>${esc(pt.title)}</strong><div class="muted" style="font-size:11.5px;">${esc(pt.mode)}</div></div><span class="pill ${pt.status==='done'?'pill-success':pt.status==='blocked'?'pill-danger':'pill-accent'}">${pt.status}</span></div>`).join('')}
            <div class="section-title" style="margin:12px 0 6px;">9 阶段流转（数据库状态机）</div>
            ${stages.map((st, idx) => `<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--border-subtle);font-size:12px;"><span class="mono">${st}</span><span class="pill ${idx<stages.indexOf(c.phase)?'pill-success':st===c.phase?'pill-accent':'pill-neutral'}">${idx<stages.indexOf(c.phase)?'已通过':st===c.phase?'当前':'未到达'}</span></div>`).join('')}
          </div>
          <div class="card card-pad">
            <div class="section-header"><span class="section-title">版本化交付物（DB / 对象存储）</span><button class="btn btn-sm" data-action="open-drawer" data-drawer="new-task">+ 按门禁建卡</button></div>
            <div class="muted" style="font-size:12px;margin-bottom:8px;">与本地目录无关，所有 API 副本通过 ETag / 乐观锁版本一致读取。</div>
            ${c.dbArtifacts.map(f => `<div style="display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid var(--border-subtle);"><div><strong>${esc(f.name)}</strong><div class="mono muted" style="font-size:11px;">${f.ver} · ${f.etag}</div></div><button class="btn btn-sm" data-action="open-drawer" data-drawer="artifact-preview" data-id="${c.id}/${f.name}">只读查看</button></div>`).join('')}
          </div>
        </div>
      `;
    }

    if (sp.type === 'agent-delete') {
      const a = state.agents.find(x => x.id === sp.id) || state.agents[0];
      return `${subpageBar('Agent', `彻底删除前置检查 · ${a.name}`, '')}
        <div class="card card-pad" style="border-left:3px solid var(--danger);display:flex;flex-direction:column;gap:12px;">
          <div style="font-weight:600;color:var(--danger);">删除前必须核对关联影响（不可撤销）：</div>
          <div class="grid-3"><div class="kpi-card"><div class="kpi-label">在途任务</div><div class="kpi-value" style="color:var(--warning);">2</div></div><div class="kpi-card"><div class="kpi-label">编排连线</div><div class="kpi-value">5</div></div><div class="kpi-card"><div class="kpi-label">知识/MCP 挂载</div><div class="kpi-value">3</div></div></div>
          <div class="field"><label class="field-label">审计原因（必填）</label><input class="input" id="delAgentReason" placeholder="说明删除原因…" /></div>
          <div style="display:flex;justify-content:flex-end;gap:8px;"><button class="btn" data-action="close-subpage">取消</button><button class="btn btn-danger-soft" data-action="confirm-agent-delete">确认彻底删除</button></div>
        </div>`;
    }

    if (sp.type === 'tool') {
      const tl = state.tools.find(x => x.id === sp.id) || state.tools[0];
      const fks = Object.keys(tl.files);
      const af = fks.includes(state.selectedSkillFile) ? state.selectedSkillFile : fks[0];
      return `${subpageBar('工具库', `${tl.name} (${tl.kind})`, `<button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="tool-mount" data-id="${tl.id}">配置挂载 Agent</button>`)}
        <div class="card card-pad" style="margin-bottom:12px;"><div>${esc(tl.desc)}</div><div class="mono muted" style="font-size:12px;margin-top:6px;">${tl.endpoint} · 已挂载：${tl.mountedAgents.join(' · ')}</div></div>
        <div class="${compact ? '' : 'file-split'}"><div class="file-tree"><div class="nav-group-title">包内文件</div>${fks.map(fk=>`<button class="file-btn ${fk===af?'active':''}" data-action="pick-skill-file" data-val="${fk}">${fk}</button>`).join('')}</div><div class="yaml-box" style="border:none;border-radius:0;">${esc(tl.files[af])}</div></div>`;
    }

    if (sp.type === 'orch-canvas') {
      const selNode = state.dagNodes.find(n => n.id === state.selectedNodeId) || state.dagNodes[0];
      return `${subpageBar('场景', `编排画布 · ${state.selectedCanvas}`, `
          <div class="tabs"><button class="tab-btn ${state.orchSubView==='canvas'?'active':''}" data-action="orch-sub" data-val="canvas">DAG 画布</button><button class="tab-btn ${state.orchSubView==='yaml'?'active':''}" data-action="orch-sub" data-val="yaml">YAML 双栏</button></div>
          <button class="btn btn-sm" data-action="open-subpage" data-subpage="trace">Trace</button>
          <button class="btn btn-sm btn-primary" data-action="open-subpage" data-subpage="apply-diff">Apply 部署 (Diff)</button>
        `)}
        ${compact ? `<div class="card card-pad"><div class="pill pill-accent" style="margin-bottom:6px;">移动端降级视图</div>${state.dagNodes.map(n=>`<div class="action-row" style="padding-inline:0;"><div><strong>${esc(n.title)}</strong><div class="muted" style="font-size:11.5px;">${n.runtime} · ${n.policy}</div></div><span class="pill ${n.gate?'pill-warning':'pill-success'}">${n.gate?'待人批':'健康'}</span></div>`).join('')}</div>`
        : state.orchSubView === 'yaml' ? `<div class="grid-2"><div class="card card-pad"><div class="yaml-box">apiVersion: agentflow.io/v1\nkind: OrchestrationScene\nmetadata:\n  name: release-dual-review\nspec:\n  nodes:\n    - id: architect-codex\n      runtime: codex_cli\n    - id: reviewer-claude\n      retry: { maxAttempts: 2 }\n    - id: release-human-gate\n      strategy: human-approval</div></div><div class="card card-pad">${renderDagCanvasMarkup(selNode)}</div></div>`
        : `<div class="grid-main-side">${renderDagCanvasMarkup(selNode)}<div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;"><div class="section-header" style="margin:0;"><span class="section-title">选中节点属性</span><span class="pill pill-accent mono">${selNode.policy}</span></div><strong>${esc(selNode.title)}</strong><div class="secondary" style="font-size:12.5px;">${esc(selNode.desc)}</div><button class="btn btn-sm btn-soft" data-action="open-drawer" data-drawer="edge-editor" data-id="e-2">✎ 编辑关联连线策略（13 种）</button></div></div>`}`;
    }

    if (sp.type === 'apply-diff') {
      return `${subpageBar('场景', 'Apply 部署前漂移预检（v3 → v4）', '')}
        <div class="card card-pad" style="display:flex;flex-direction:column;gap:12px;">
          <table class="clean-table"><thead><tr><th>对象</th><th>已部署 v3</th><th>草稿 v4</th><th>变化</th></tr></thead><tbody><tr><td class="mono">edge: review-claude</td><td>retry: 1</td><td>retry: 2 + fallback: codex</td><td><span class="pill pill-accent">变更</span></td></tr><tr><td class="mono">node: release-gate</td><td>approvers: 1</td><td>domain-owner</td><td><span class="pill pill-warning">强门禁</span></td></tr></tbody></table>
          <div class="field"><label class="field-label">部署原因（必填 · 写审计 orch:apply）</label><input class="input" id="applyReason" placeholder="输入部署原因…" /></div>
          <div style="display:flex;justify-content:flex-end;gap:8px;"><button class="btn" data-action="close-subpage">取消</button><button class="btn btn-primary" data-action="confirm-apply-diff">确认部署</button></div>
        </div>`;
    }

    if (sp.type === 'trace') {
      return `${subpageBar('运行', `跨 Agent 调用链追踪（TraceViewer）· ${sp.id||'run-8839'}`, '<span class="pill pill-success mono">4.2s · 18.6k tokens</span>')}
        <div class="card card-pad">${[{ n:'1. 决策小模型分诊',l:0,w:12,d:'0.4s',c:'' },{ n:'2. 架构师 · Codex',l:12,w:48,d:'2.1s',c:'ai' },{ n:'3. 评审员 · Claude',l:12,w:36,d:'1.5s',c:'ai' },{ n:'4. 人工审批门禁等待',l:60,w:38,d:'等待中',c:'warn' }].map(tr=>`<div class="trace-row"><div class="truncate">${tr.n}</div><div class="trace-track"><div class="trace-bar ${tr.c}" style="left:${tr.l}%;width:${tr.w}%;"></div></div><div class="mono muted" style="text-align:right;">${tr.d}</div></div>`).join('')}</div>`;
    }

    if (sp.type === 'finetune-label') {
      const done = state.labelSamples.filter(s => s.verified).length;
      return `${subpageBar('微调工厂', `微调样本人工标注台（${done}/${state.labelSamples.length}）`, `<button class="btn btn-sm" data-action="open-modal" data-modal="finetune-cmd">预览训练命令</button>`)}
        <div style="display:flex;flex-direction:column;gap:10px;">${state.labelSamples.map(s=>`<div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;"><div style="display:flex;justify-content:space-between;"><span class="mono muted">${s.id} · 已授权会话</span><span class="pill ${s.verified?'pill-success':'pill-warning'}">${s.verified?'✓ 已确认':'待标注'}</span></div><div style="font-weight:500;">「${esc(s.text)}」</div><div style="display:flex;gap:6px;flex-wrap:wrap;">${['direct_answer','workspace_action','scene_invocation'].map(lb=>`<button class="btn btn-sm ${s.label===lb?'btn-primary':''}" data-action="set-sample-label" data-id="${s.id}" data-val="${lb}">${lb}</button>`).join('')}</div></div>`).join('')}</div>`;
    }
    return '';
  }

  // ══════════════════════════════════════════════════════════════════════════
  // ALL 23 INDEPENDENT TOP-LEVEL PAGES
  // ══════════════════════════════════════════════════════════════════════════
  function renderPageContent(pageId, compact) {
    if (state.subpage && (!compact || state.platform === 'mobile')) return renderSubpage(state.subpage, compact);
    switch (pageId) {
      case 'home': return renderWorkbench(compact);
      case 'projects': return renderProjectsPage(compact);
      case 'tasks': return renderTasksPage(compact);
      case 'task-statuses': return renderTaskStatusesPage();
      case 'inbox': return renderInbox(compact);
      case 'teams': return renderTeamsPage(compact);
      case 'chat': return renderChat(compact);
      case 'agents': return renderAgentsPage(compact);
      case 'tools': return renderTools(compact);
      case 'orchestration': return renderOrchestrationList(compact);
      case 'control-plane': return renderControlPlane(compact);
      case 'automations': return renderAutomations();
      case 'runtimes': return renderRuntimes(compact);
      case 'monitor': return renderMonitor(compact);
      case 'alerts': return renderAlerts();
      case 'knowledge': return renderKnowledge(compact);
      case 'memory': return renderMemory(compact);
      case 'decision-models': return renderDecisionModels(compact);
      case 'finetune': return renderFinetune(compact);
      case 'approvals': return renderApprovals();
      case 'users': return renderUsersPage(compact);
      case 'audit': return renderAuditPage();
      case 'security': return renderSecurityPage(compact);
      default: return renderWorkbench(compact);
    }
  }

  function renderWorkbench(compact) {
    const pending = state.approvals.filter(a => a.status === 'pending');
    return `
      <div style="display:flex;flex-direction:column;gap:${compact?'12px':'16px'};">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <div>
            <div style="font-size:${compact?'16px':'18px'};font-weight:600;">下午好，Alex</div>
            <div class="muted" style="font-size:12.5px;">工作区 <strong>${esc(state.workspace)}</strong> · 数据库持久化 · 分布式集群 ${state.clusterNodes.length} API 副本 + ${state.executors.length} 执行器在线。</div>
          </div>
          ${compact ? '' : `<div style="display:flex;gap:8px;"><button class="btn" data-action="open-drawer" data-drawer="task-parser">✦ 需求任务解析</button><button class="btn" data-action="go" data-page="chat">${ICONS.chat} 对话中心</button><button class="btn btn-primary" data-action="open-drawer" data-drawer="new-task">${ICONS.plus} 新建任务</button></div>`}
        </div>
        <div class="${compact ? 'grid-2' : 'grid-4'}">
          <div class="kpi-card" style="cursor:pointer;" data-action="go" data-page="projects"><div class="kpi-label"><span>活跃项目</span><span class="status-dot dot-ai"></span></div><div class="kpi-value">${state.projects.length}</div><div class="kpi-sub">查看全部项目 →</div></div>
          <div class="kpi-card" style="cursor:pointer;" data-action="open-drawer" data-drawer="kpi" data-id="doing"><div class="kpi-label"><span>待处理任务 / 变更</span><span class="status-dot dot-accent"></span></div><div class="kpi-value">${state.tasks.filter(t=>t.status!=='done').length}</div><div class="kpi-sub">数据库持久化 · 点击下钻 ▸</div></div>
          <div class="kpi-card" style="cursor:pointer;" data-action="open-drawer" data-drawer="kpi" data-id="blocked"><div class="kpi-label"><span>待我审批</span><span class="status-dot ${pending.length?'dot-warning':'dot-success'}"></span></div><div class="kpi-value" style="color:${pending.length?'var(--warning)':'var(--success)'};">${pending.length}</div><div class="kpi-sub">HITL 强门禁 ▸</div></div>
          <div class="kpi-card" style="cursor:pointer;" data-action="go" data-page="monitor"><div class="kpi-label"><span>分布式集群</span><span class="status-dot dot-success"></span></div><div class="kpi-value">${state.clusterNodes.length}<span style="font-size:13px;color:var(--text-muted);">+${state.executors.length}</span></div><div class="kpi-sub">3 API 副本 · 4 远程执行器</div></div>
        </div>
        <div class="${compact ? '' : 'grid-main-side'}" style="${compact ? 'display:flex;flex-direction:column;gap:12px;' : ''}">
          <div class="card">
            <div class="section-header" style="padding:14px 16px 10px;margin:0;border-bottom:1px solid var(--border-subtle);"><span class="section-title">待我处理</span><button class="btn btn-ghost btn-sm" data-action="go" data-page="approvals">审批中心</button></div>
            ${pending.map(a=>`<div class="action-row"><div style="min-width:0;flex:1;"><div style="display:flex;gap:6px;flex-wrap:wrap;"><span class="pill pill-warning">HITL</span><strong>${esc(a.title)}</strong></div><div class="muted" style="font-size:12px;">${esc(a.requester)} · ${a.risk}</div></div><div style="display:flex;gap:6px;"><button class="btn btn-sm btn-success" data-action="approve-item" data-id="${a.id}">批准</button><button class="btn btn-sm" data-action="open-modal" data-modal="reject-approval" data-id="${a.id}">拒绝</button></div></div>`).join('')}
            <div class="action-row"><div><span class="pill pill-ai">群讨论确认</span> <strong>WS-104 发布协同群请求设计走查</strong></div><button class="btn btn-sm btn-soft" data-action="go" data-page="chat">去处理</button></div>
          </div>
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
            <div class="section-header" style="margin:0;">
              <span class="section-title">任务解析与变更队列（数据库）</span>
              <button class="btn btn-sm btn-soft" data-action="open-drawer" data-drawer="task-parser">+ 解析新需求</button>
            </div>
            ${state.changes.map(c=>`<div style="padding:10px;border:1px solid var(--border-subtle);border-radius:10px;cursor:pointer;background:#FCFCFA;" data-action="open-subpage" data-subpage="change" data-id="${c.id}"><div style="display:flex;justify-content:space-between;gap:6px;"><span class="mono muted">${c.id} · ${c.revision}</span><span class="pill ${c.status==='blocked'?'pill-danger':'pill-accent'}">${c.gate}</span></div><div style="font-weight:600;margin-top:2px;">${esc(c.title)}</div><div class="muted" style="font-size:11.5px;">已解析 ${c.parsedTasks.length} 子任务 · 租约 ${c.leaseNode} · 详情 →</div></div>`).join('')}
          </div>
        </div>
        <!-- Real Workbench.tsx Flow Strip -->
        <div class="card card-pad" style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
          <span style="font-size:12.5px;font-weight:600;color:var(--text-secondary);">工作路径：</span>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;flex:1;">
            <button class="btn btn-sm" data-action="go" data-page="agents">1. 配置 Agent</button><span class="muted">→</span>
            <button class="btn btn-sm" data-action="go" data-page="orchestration">2. 创建场景</button><span class="muted">→</span>
            <button class="btn btn-sm" data-action="open-drawer" data-drawer="task-parser">3. 解析并派发任务</button><span class="muted">→</span>
            <button class="btn btn-sm" data-action="go" data-page="monitor">4. 分布式集群监控</button>
          </div>
        </div>
      </div>
    `;
  }

  // INDEPENDENT PROJECTS PAGE (ProjectManager.tsx Parity)
  function renderProjectsPage(compact) {
    const q = state.projectSearch.trim().toLowerCase();
    const list = state.projects.filter(p => !q || p.name.toLowerCase().includes(q) || p.desc.toLowerCase().includes(q));
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:8px;flex:1;min-width:200px;">
            <input class="input" id="projSearchInput" style="flex:1;max-width:340px;" value="${esc(state.projectSearch)}" placeholder="搜索项目名称、说明、目标或摘要…" />
            <span class="pill pill-neutral">${list.length} 个项目</span>
          </div>
          <button class="btn btn-primary" data-action="open-drawer" data-drawer="new-project">${ICONS.plus} 创建项目</button>
        </div>
        <div class="${compact ? '' : 'grid-3'}" style="${compact ? 'display:flex;flex-direction:column;gap:10px;' : ''}">
          ${list.map(p => `
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;cursor:pointer;" data-action="open-subpage" data-subpage="project" data-id="${p.id}">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:6px;">
                <strong style="font-size:14.5px;">${esc(p.name)}</strong>
                <span class="pill ${p.visibility==='public'?'pill-accent':'pill-neutral'}">${p.visibility==='public'?'公开':'私有'}</span>
              </div>
              <div class="secondary line-clamp-2" style="font-size:12.5px;" title="${esc(p.desc)}">${esc(p.desc)}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <span class="pill pill-neutral">负责人：${esc(p.leadName)}</span>
                <span class="pill pill-ai">资源 ${p.resources.length}</span>
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;margin-top:auto;padding-top:6px;border-top:1px solid var(--border-subtle);font-size:12px;">
                <span class="muted">截止 ${p.dueDate||'—'}</span>
                <div style="display:flex;gap:6px;">
                  <button class="btn btn-sm btn-ghost" style="color:var(--accent);" data-action="open-subpage" data-subpage="project" data-id="${p.id}">10 栏详情 →</button>
                  <button class="btn btn-sm btn-ghost" style="color:var(--danger);" data-action="open-modal" data-modal="confirm-delete" data-payload="删除项目 ${p.name}">删除</button>
                </div>
              </div>
            </div>
          `).join('')}
        </div>
      </div>
    `;
  }

  // INDEPENDENT TASKS PAGE (Tasks.tsx Parity: BoardFilters + Saved Views + Board/List/3D Swimlane)
  function renderTasksPage(compact) {
    const filtered = state.tasks.filter(t => {
      if (state.taskFilterAssignee !== 'all' && t.assigneeType !== state.taskFilterAssignee) return false;
      if (state.taskOnlyMine && t.assignee !== 'Alex（你）') return false;
      if (state.taskHasAgent && t.assigneeType === 'human') return false;
      if (state.taskScheduledOnly && !t.scheduled) return false;
      return true;
    });
    const cols = [{ key:'todo',label:'待开始',dot:'dot-muted' },{ key:'in_progress',label:'执行中',dot:'dot-accent' },{ key:'in_review',label:'待验收 / 审核',dot:'dot-warning' },{ key:'done',label:'已完成',dot:'dot-success' }];

    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <!-- BoardFilters Toolbar -->
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${!compact ? `<div class="tabs">${[['board','看板'],['list','列表'],['swimlane','泳道']].map(([k,l])=>`<button class="tab-btn ${state.taskView===k?'active':''}" data-action="task-view" data-val="${k}">${l}</button>`).join('')}</div>` : ''}
            <button class="btn btn-sm ${state.taskOnlyMine?'btn-soft':''}" data-action="toggle-task-mine">需我处理</button>
            <button class="btn btn-sm ${state.taskHasAgent?'btn-soft':''}" data-action="toggle-task-agent">负责人含 Agent</button>
            <button class="btn btn-sm ${state.taskScheduledOnly?'btn-soft':''}" data-action="toggle-task-sched">已排期</button>
            ${!compact ? `<button class="btn btn-sm" data-action="open-modal" data-modal="saved-view">★ 保存视图</button>` : ''}
          </div>
          <div style="display:flex;gap:6px;">
            <button class="btn btn-sm" data-action="go" data-page="task-statuses">任务状态</button>
            <button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-task">${ICONS.plus} 新建任务</button>
          </div>
        </div>

        ${compact ? filtered.map(t=>`
          <div class="task-card" data-action="open-drawer" data-drawer="task" data-id="${t.id}">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span class="mono muted">${taskDisplayId(t)} · ${esc(t.project)}</span><span class="pill ${t.priority==='urgent'?'pill-danger':'pill-neutral'}" style="font-size:10.5px;">${t.priority}</span></div>
            <div style="font-weight:600;">${esc(t.title)}</div>
            <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center;" data-stop="1">${renderStatusSelect(t)} ${renderAssigneeSelect(t)}</div>
            <div style="display:flex;justify-content:space-between;align-items:center;"><span class="muted" style="font-size:11.5px;">截止 ${t.dueDate||'—'} · Run ${t.runs.length}</span><button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}">完整详情</button></div>
          </div>
        `).join('') : state.taskView === 'board' ? `
          <div class="kanban-board">
            ${cols.map(col => {
              const items = filtered.filter(t => t.status === col.key);
              return `<div class="kanban-col"><div class="kanban-col-head"><span style="display:flex;align-items:center;gap:6px;"><span class="status-dot ${col.dot}"></span>${col.label}</span><span class="pill pill-neutral">${items.length}</span></div>
                ${items.map(t => `<div class="task-card" data-action="open-drawer" data-drawer="task" data-id="${t.id}">
                  <div style="display:flex;justify-content:space-between;align-items:center;"><span class="mono muted">${taskDisplayId(t)}</span><span class="pill ${t.priority==='urgent'?'pill-danger':'pill-neutral'}" style="font-size:10.5px;">${t.priority}</span></div>
                  <div style="font-weight:600;font-size:13px;">${esc(t.title)}</div>
                  <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center;" data-stop="1">${renderStatusSelect(t)} ${renderAssigneeSelect(t)}</div>
                  <div style="display:flex;align-items:center;justify-content:space-between;padding-top:2px;"><span class="muted" style="font-size:11px;">${t.dueDate?`止 ${t.dueDate.slice(5)}`:'无截止'} · Run ${t.runs.length}</span><button class="btn btn-sm btn-ghost" style="height:22px;padding:0 6px;font-size:11px;color:var(--accent);" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}">详情 ↗</button></div>
                </div>`).join('')}
              </div>`;
            }).join('')}
          </div>
        ` : state.taskView === 'list' ? `
          <div class="card table-wrap"><table class="clean-table"><thead><tr><th>编号</th><th>任务</th><th>状态（即改即动）</th><th>负责人（随意切换）</th><th>优先级</th><th>项目</th><th>起止日期</th></tr></thead><tbody>
            ${filtered.map(t=>`<tr><td class="mono muted">${taskDisplayId(t)}</td><td style="font-weight:600;cursor:pointer;color:var(--accent);" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}">${esc(t.title)}</td><td>${renderStatusSelect(t)}</td><td>${renderAssigneeSelect(t)}</td><td>${t.priority}</td><td class="muted">${esc(t.project)}</td><td class="mono muted">${t.startDate||'—'}→${t.dueDate||'—'}</td></tr>`).join('')}
          </tbody></table></div>
        ` : `
          <div style="display:flex;gap:6px;align-items:center;"><span class="muted" style="font-size:12px;">泳道分组维度：</span>${[['project','按项目'],['assignee','按负责人'],['parent','按父任务']].map(([k,l])=>`<button class="btn btn-sm ${state.taskSwimlaneBy===k?'btn-soft':''}" data-action="swimlane-by" data-val="${k}">${l}</button>`).join('')}</div>
          ${(state.taskSwimlaneBy === 'project' ? state.projects.map(p => ({ title: p.name, items: filtered.filter(t => t.project === p.name) }))
            : state.taskSwimlaneBy === 'assignee' ? [['agent','AI Agent'],['team','团队'],['human','人类']].map(([tp, lb]) => ({ title: lb, items: filtered.filter(t => t.assigneeType === tp) }))
            : [{ title: '父任务：WS-104 群任务闭环', items: filtered.slice(0,2) }, { title: '独立任务（无父任务）', items: filtered.slice(2) }]
          ).map(g => `<div class="card card-pad"><div class="section-title" style="margin-bottom:8px;">${esc(g.title)} <span class="pill pill-neutral">${g.items.length}</span></div><div class="grid-3">${g.items.map(t=>`<div class="task-card" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}"><span class="mono muted">${taskDisplayId(t)}</span><strong>${esc(t.title)}</strong></div>`).join('')||'<span class="muted">无匹配任务</span>'}</div></div>`).join('')}
        `}
      </div>
    `;
  }

  // INDEPENDENT TASK STATUSES PAGE (TaskStatuses.tsx with ↑↓ reorder & inline creator!)
  function renderTaskStatusesPage() {
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div class="card card-pad">
          <div class="section-header"><span class="section-title">工作区自定义任务状态与 4 语义锚（支持排序）</span><span class="pill pill-neutral mono">${state.stageCatalog.length} 个状态</span></div>
          ${state.stageCatalog.map((st, idx) => `<div class="action-row" style="padding-inline:0;"><div style="display:flex;align-items:center;gap:10px;"><span class="status-dot" style="background:${st.color};width:10px;height:10px;"></span><strong>${esc(st.name)}</strong><span class="mono muted">${st.key}</span></div><div style="display:flex;gap:6px;align-items:center;"><span class="pill pill-neutral mono">${st.anchor}</span><span class="pill ${st.dispatch?'pill-accent':'pill-neutral'}">${st.dispatch?'自动派发':'仅标记'}</span><button class="btn btn-sm" ${idx===0?'disabled':''} data-action="move-stage" data-id="${st.id}" data-val="-1">↑</button><button class="btn btn-sm" ${idx===state.stageCatalog.length-1?'disabled':''} data-action="move-stage" data-id="${st.id}" data-val="1">↓</button></div></div>`).join('')}
        </div>
        <div class="card card-pad" style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end;">
          <div class="field" style="flex:1;min-width:140px;"><label class="field-label">新状态名称</label><input class="input" id="inlineStName" placeholder="例如：待发版" /></div>
          <div class="field" style="width:130px;"><label class="field-label">Key</label><input class="input mono" id="inlineStKey" placeholder="ready_release" /></div>
          <div class="field" style="width:130px;"><label class="field-label">语义锚</label><select class="input" id="inlineStAnchor"><option value="unstarted">unstarted</option><option value="started" selected>started</option><option value="done">done</option><option value="cancelled">cancelled</option></select></div>
          <button class="btn btn-primary" data-action="add-inline-stage">+ 添加状态</button>
        </div>
      </div>
    `;
  }

  // UNIFIED TEAMS PAGE (100% Teams.tsx Parity — 团队已融合原小队，一个团队同时管理负责人、人员、Agent 与执行规约)
  function renderTeamsPage(compact) {
    const q = (state.teamSearch || '').trim().toLowerCase();
    const list = state.teams.filter(tm => !q || `${tm.name} ${tm.slug} ${tm.desc}`.toLowerCase().includes(q));
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div>
            <div style="font-size:15px;font-weight:700;">团队空间</div>
            <div class="muted" style="font-size:12px;">一个团队同时管理负责人、人员、Agent 与执行规约。</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <input class="input" id="teamSearchInp" style="width:200px;height:30px;font-size:12px;" value="${esc(state.teamSearch)}" placeholder="搜索团队名称或 slug…" />
            <button class="btn btn-sm" data-action="toast-save" data-msg="已刷新团队列表">↻ 刷新</button>
            <button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-team">${ICONS.plus} 新建团队</button>
          </div>
        </div>
        <div class="${compact ? '' : 'grid-3'}" style="${compact ? 'display:flex;flex-direction:column;gap:10px;' : ''}">
          ${list.map(tm => {
            const ld = state.agents.find(a => a.id === tm.leaderAgentId);
            const stLabel = tm.status === 'active' ? '运行中' : tm.status === 'paused' ? '已暂停' : '已归档';
            const stPill = tm.status === 'active' ? 'pill-success' : tm.status === 'paused' ? 'pill-warning' : 'pill-neutral';
            return `
              <div class="card card-pad" style="cursor:pointer;display:flex;flex-direction:column;gap:9px;border-top:3px solid ${tm.status==='archived'?'var(--border-strong)':'var(--accent)'};" data-action="open-subpage" data-subpage="team-detail" data-id="${tm.id}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                  <span class="muted" style="font-size:11px;font-weight:600;">协作团队</span>
                  <div style="display:flex;gap:4px;"><span class="pill ${stPill}">${stLabel}</span><span class="pill pill-neutral">${tm.visibility==='public'?'公开':'私有'}</span></div>
                </div>
                <div>
                  <strong style="font-size:14.5px;">${esc(tm.name)}</strong>
                  <div class="mono muted" style="font-size:11.5px;">${tm.slug}</div>
                </div>
                <div style="padding:8px 10px;border-radius:8px;background:#FAF9F6;display:flex;justify-content:space-between;align-items:center;">
                  <div style="font-size:12px;"><span class="muted">👑 领导者：</span><strong>${esc(ld ? ld.name : '未设置')}</strong></div>
                  <span class="pill pill-ai mono">${tm.humanMembers.length + tm.agentMembers.length} 成员</span>
                </div>
                <div class="secondary line-clamp-2" style="font-size:12px;line-height:1.5;" title="${esc(tm.instructions || tm.desc)}">${esc(tm.instructions || tm.desc)}</div>
                <div style="color:var(--accent);font-size:12px;font-weight:500;padding-top:4px;border-top:1px solid var(--border-subtle);">打开团队详情 →</div>
              </div>
            `;
          }).join('') || '<div class="muted">没有匹配的团队。</div>'}
        </div>
      </div>
    `;
  }

  // INDEPENDENT AGENTS PAGE (AgentBuilder.tsx -> 6-Tab AgentDetail.tsx)
  function renderAgentsPage(compact) {
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <input class="input" id="agentSearchInput" style="max-width:300px;" value="${esc(state.agentSearch)}" placeholder="搜索 Agent 名称、运行时或域…" />
          <button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-agent">${ICONS.plus} 创建 Agent</button>
        </div>
        <div class="${compact ? '' : 'grid-3'}" style="${compact ? 'display:flex;flex-direction:column;gap:10px;' : ''}">
          ${state.agents.filter(a => !state.agentSearch || a.name.includes(state.agentSearch) || a.runtime.toLowerCase().includes(state.agentSearch.toLowerCase())).map(a => `
            <div class="card card-pad" style="cursor:pointer;display:flex;flex-direction:column;gap:8px;" data-action="open-subpage" data-subpage="agent-detail" data-id="${a.id}">
              <div style="display:flex;align-items:center;justify-content:space-between;">
                <div style="display:flex;align-items:center;gap:9px;">
                  <span class="avatar avatar-lg avatar-agent">${esc(a.name.slice(0,2))}<span class="avatar-ai-dot"></span></span>
                  <div><div style="font-weight:600;">${esc(a.name)}</div><div class="mono muted" style="font-size:11.5px;">${a.slug} · ${a.model}</div></div>
                </div>
                <span class="pill ${a.status==='running'?'pill-accent':'pill-success'}">${a.status==='running'?'运行中':'就绪'}</span>
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap;"><span class="pill pill-ai">${a.runtime}</span><span class="pill pill-neutral">${a.team}</span><span class="pill pill-neutral">交付 ${a.tasks}</span></div>
              <div style="display:flex;justify-content:space-between;align-items:center;padding-top:4px;border-top:1px solid var(--border-subtle);">
                <span style="color:var(--accent);font-size:12px;">6 栏详情 →</span>
                <div style="display:flex;gap:5px;">
                  <button class="btn btn-sm btn-soft" data-action="go" data-page="chat">▶ 运行</button>
                  <button class="btn btn-sm btn-danger-soft" data-action="open-subpage" data-subpage="agent-delete" data-id="${a.id}">删除</button>
                </div>
              </div>
            </div>
          `).join('')}
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;color:var(--text-muted);">
          <span>显示 1–${state.agents.length} / 共 ${state.agents.length} 个 Agent</span>
          <div style="display:flex;gap:4px;"><button class="btn btn-sm" disabled>上一页</button><button class="btn btn-sm" disabled>下一页</button></div>
        </div>
      </div>
    `;
  }

  // CONVERSATION CENTER (STRICT 1:1 DM WITH DECISION MODEL OPTIONS vs GROUP CHAT WITH GROUP VOICE!)
  function renderChat(compact) {
    const activeChat = state.chats.find(c => c.id === state.activeChatId) || state.chats[0];
    const filtered = state.chats.filter(c => state.chatFilter === 'all' || c.type === state.chatFilter);
    if (compact) {
      if (!state.mobileChatInThread) {
        return `<div style="display:flex;flex-direction:column;height:100%;background:#FFFFFF;">
          <div style="padding:10px 12px;border-bottom:1px solid var(--border-subtle);display:flex;gap:6px;align-items:center;">
            ${['all:全部','direct:私聊','group:协作群'].map(s=>{const [k,l]=s.split(':');return `<button class="btn btn-sm ${state.chatFilter===k?'btn-soft':''}" data-action="chat-filter" data-val="${k}">${l}</button>`;}).join('')}
            <button class="btn btn-sm btn-primary" style="margin-left:auto;" data-action="open-modal" data-modal="new-group">+ 建群</button>
          </div>
          <div style="flex:1;overflow-y:auto;padding:8px;">
            ${filtered.map(c=>`<div class="chat-item ${c.id===activeChat.id?'active':''}" data-action="select-chat-mobile" data-id="${c.id}"><span class="avatar ${c.type==='group'?'avatar-squad':'avatar-agent'}">${c.type==='group'?'群':c.title.slice(0,2)}</span><div style="flex:1;min-width:0;"><div style="display:flex;justify-content:space-between;"><strong class="truncate" style="font-size:13.5px;">${esc(c.title)}</strong>${c.unread?`<span class="badge-count">${c.unread}</span>`:''}</div><div class="truncate muted" style="font-size:12px;">${esc(c.subtitle)}</div></div></div>`).join('')}
          </div>
        </div>`;
      }
      return renderChatThread(activeChat, true);
    }

    return `
      <div class="chat-layout">
        <aside class="chat-list-col">
          <div style="padding:12px;border-bottom:1px solid var(--border-subtle);display:flex;flex-direction:column;gap:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><strong style="font-size:13.5px;">会话与协作群</strong><div style="display:flex;gap:4px;"><button class="btn btn-sm" data-action="open-modal" data-modal="channel-qr">渠道</button><button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="new-group">+ 建群</button></div></div>
            <div class="tabs" style="width:100%;">${['all:全部','direct:按 Agent','group:协作群'].map(s=>{const [k,l]=s.split(':');return `<button class="tab-btn ${state.chatFilter===k?'active':''}" style="flex:1;justify-content:center;" data-action="chat-filter" data-val="${k}">${l}</button>`;}).join('')}</div>
          </div>
          <div style="flex:1;overflow-y:auto;padding:8px;">
            ${state.chatFilter !== 'group' ? `<div class="nav-group-title" style="padding:4px 8px;">1:1 私聊（按 Agent 分组 · 支持决策模型）</div>` : ''}
            ${filtered.filter(c=>c.type==='direct').map(c=>`<div class="chat-item ${c.id===activeChat.id?'active':''}" data-action="select-chat" data-id="${c.id}"><span class="avatar avatar-sm avatar-agent">${esc(c.agentGroup.slice(0,2))}<span class="avatar-ai-dot"></span></span><div style="flex:1;min-width:0;"><div style="display:flex;justify-content:space-between;"><span class="truncate" style="font-weight:600;font-size:12.5px;">${esc(c.title)}</span>${c.unread?`<span class="badge-count">${c.unread}</span>`:''}</div><div class="truncate muted" style="font-size:11px;">${esc(c.subtitle)}</div></div></div>`).join('')}
            ${state.chatFilter !== 'direct' ? `<div class="nav-group-title" style="padding:10px 8px 4px;">多人多 Agent 协作群</div>` : ''}
            ${filtered.filter(c=>c.type==='group').map(c=>`<div class="chat-item ${c.id===activeChat.id?'active':''}" data-action="select-chat" data-id="${c.id}"><span class="avatar avatar-squad">群</span><div style="flex:1;min-width:0;"><div style="display:flex;justify-content:space-between;"><span class="truncate" style="font-weight:600;font-size:13px;">${esc(c.title)}</span>${c.unread?`<span class="badge-count">${c.unread}</span>`:''}</div><div class="truncate muted" style="font-size:11.5px;">${esc(c.subtitle)}</div></div></div>`).join('')}
          </div>
        </aside>
        ${renderChatThread(activeChat, false)}
        ${state.chatContextOpen && !state.desktopSplit && activeChat.type === 'group' ? renderChatContext(activeChat) : ''}
      </div>
    `;
  }

  function renderChatThread(chat, isMobile) {
    const isGroup = chat.type === 'group';
    const effectiveDecision = state.decisionModelOverride !== null ? state.decisionModelOverride : state.decisionModelDefault;

    return `
      <section class="chat-thread-col">
        <div class="chat-thread-header">
          <div style="display:flex;align-items:center;gap:8px;min-width:0;">
            ${isMobile ? `<button class="btn btn-icon btn-ghost" data-action="chat-back-mobile">${ICONS.back}</button>` : ''}
            <span class="avatar ${isGroup?'avatar-squad':'avatar-agent'}">${isGroup?'群':chat.title.slice(0,2)}</span>
            <div style="min-width:0;"><div class="truncate" style="font-weight:600;font-size:13.5px;">${esc(chat.title)}</div><div class="truncate muted" style="font-size:11.5px;">${esc(chat.subtitle)}</div></div>
          </div>
          <div style="display:flex;align-items:center;gap:5px;flex-shrink:0;">
            ${isGroup ? `
              ${!isMobile ? `<button class="btn btn-sm" data-action="open-modal" data-modal="group-members">成员 ${(chat.members||[]).length}</button>` : ''}
              <button class="btn btn-sm" data-action="open-popover" data-pop="chat-queue">队列</button>
              <button class="btn btn-sm" data-action="${isMobile?'open-drawer':'toggle-chat-ctx'}" data-drawer="group-workspace">群详情</button>
              ${!isMobile ? `<button class="btn btn-sm btn-danger-soft" data-action="open-modal" data-modal="confirm-delete" data-payload="删除协作群 ${chat.title}">删除群</button>` : ''}
            ` : `
              <button class="btn btn-sm btn-soft" data-action="open-popover" data-pop="runtime-handoff">接力：${esc(chat.runtime)} ▾</button>
              <button class="btn btn-sm" data-action="open-popover" data-pop="chat-queue">待处理运行 1</button>
              ${!isMobile ? `<button class="btn btn-sm" data-action="toast-save" data-msg="已切换置顶收藏状态">★ 收藏</button>` : ''}
            `}
          </div>
        </div>

        ${isGroup ? `
          <div style="padding:0 16px;border-bottom:1px solid var(--border-subtle);background:#FFFFFF;display:flex;gap:16px;overflow-x:auto;white-space:nowrap;flex-shrink:0;">
            ${[['chat',`群聊 ${chat.messages.length}`],['work','工作 3'],['files',`资料 ${(chat.files||[]).length}`],['todo',`待我处理 ${pendingApprovalCount()}`]].map(([k,l])=>`<button class="utab ${state.groupTab===k?'active':''}" style="padding:8px 2px;font-size:12.5px;" data-action="group-tab" data-val="${k}">${l}</button>`).join('')}
          </div>
        ` : ''}

        ${isGroup && state.groupTab !== 'chat' ? renderGroupSubTab(chat) : `
          <div class="chat-messages" id="chatMessages">
            ${chat.messages.map(m => `
              <div class="msg-row ${m.self?'self':''}">
                <span class="avatar avatar-sm ${m.type==='agent'?'avatar-agent':'avatar-human'}">${esc(m.abbr)}${m.type==='agent'?'<span class="avatar-ai-dot"></span>':''}</span>
                <div class="msg-body">
                  <div class="msg-meta">
                    <span class="msg-author">${esc(m.author)}</span>
                    ${m.runtimeBadge ? `<span class="pill pill-neutral mono" style="padding:0 6px;font-size:10.5px;">${esc(m.runtimeBadge)}</span>` : m.runtime ? `<span class="pill pill-ai" style="padding:0 6px;font-size:10.5px;">${esc(m.runtime)}</span>` : ''}
                    ${m.triage ? `<span class="pill pill-accent mono" style="padding:0 6px;font-size:10.5px;">${esc(m.triage)}</span>` : ''}
                    <span>${m.time}</span>
                    ${isGroup ? `<button class="btn btn-sm btn-ghost" style="height:18px;padding:0 5px;font-size:11px;" data-action="reply-msg" data-val="${esc(m.author)}|${esc(m.text.slice(0,28))}">回复</button>` : ''}
                  </div>
                  <div class="msg-bubble">${esc(m.text).replace(/\n/g,'<br/>')}${m.attachment?`<div style="margin-top:6px;"><button class="btn btn-sm" data-action="open-drawer" data-drawer="file-version" data-id="f-1">${ICONS.paperclip} ${esc(m.attachment)}</button></div>`:''}</div>
                  ${m.receipt ? `<div class="inline-card receipt"><div style="display:flex;justify-content:space-between;margin-bottom:4px;"><span class="pill pill-success">✓ 群任务已同步</span><span class="mono muted">${m.receipt.taskId}</span></div><div style="font-weight:600;margin-bottom:6px;">${esc(m.receipt.title)}</div><div style="display:flex;gap:6px;"><button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="task-full" data-id="${m.receipt.taskId}">查看任务</button><button class="btn btn-sm" data-action="open-modal" data-modal="assign-confirm" data-id="${m.receipt.taskId}">改派</button></div></div>` : ''}
                  ${m.consent ? `<div class="inline-card consent"><div style="font-weight:600;font-size:12.5px;color:var(--ai-accent);margin-bottom:4px;">✦ ${esc(m.consent.title)}</div><div style="font-size:12px;color:var(--text-secondary);margin-bottom:8px;">${esc(m.consent.summary)}</div>${state.consentResolved?'<div class="pill pill-success">✓ 已同意本轮讨论</div>':`<div style="display:flex;gap:8px;"><button class="btn btn-sm btn-primary" data-action="consent-approve">同意本轮讨论</button><button class="btn btn-sm" data-action="consent-single">仅架构师回复</button></div>`}</div>` : ''}
                </div>
              </div>
            `).join('')}
          </div>

          <div class="chat-composer">
            ${state.continuousVoice ? `<div class="voice-wave-bar"><div style="display:flex;align-items:center;gap:8px;"><span class="wave-bars"><span></span><span></span><span></span><span></span></span><span><strong>持续语音通话中</strong> · 随时开口可插话打断</span></div><button class="btn btn-sm btn-danger-soft" data-action="toggle-continuous-voice">挂断</button></div>` : ''}

            <!-- RESTORED: Exact Decision Model Options in 1:1 DM (ChatWindow.tsx lines 552-572) -->
            ${!isGroup ? `
              <div style="display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-bottom:8px;font-size:11.5px;color:var(--text-secondary);">
                <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;">
                  <input type="checkbox" ${state.decisionModelDefault?'checked':''} data-action="toggle-dm-default" />
                  默认在此会话使用决策模型
                </label>
                <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;">
                  <input type="checkbox" ${effectiveDecision?'checked':''} data-action="toggle-dm-turn" />
                  本轮使用决策模型
                </label>
                ${state.decisionModelOverride !== null ? `<button class="btn btn-sm btn-ghost" style="height:22px;font-size:11px;color:var(--accent);" data-action="reset-dm-override">恢复会话默认</button>` : ''}
                ${!isMobile ? `<span class="muted" style="font-size:11px;">无健康 chat_triage 绑定时会跳过分诊</span>` : ''}
              </div>
              ${!isMobile && chat.suggestions?.length ? `<div style="display:flex;gap:6px;margin-bottom:8px;overflow-x:auto;"><span class="muted" style="font-size:11.5px;align-self:center;">快捷建议：</span>${chat.suggestions.map(sg=>`<button class="btn btn-sm" data-action="quick-send" data-val="${esc(sg)}">${esc(sg)}</button>`).join('')}</div>` : ''}
            ` : ''}

            <div class="composer-box">
              ${state.replyQuote ? `<div style="display:flex;justify-content:space-between;align-items:center;padding:4px 8px;background:var(--bg-hover);border-radius:6px;font-size:11.5px;"><span>回复 <strong>${esc(state.replyQuote.author)}</strong>：${esc(state.replyQuote.text)}…</span><button class="btn btn-sm btn-ghost" style="height:18px;padding:0 4px;" data-action="clear-reply">✕</button></div>` : ''}
              <textarea class="composer-input" id="chatInput" rows="1" placeholder="${isGroup ? '群消息，输入或点 @ 提及成员 / Agent / 团队…' : '给 ' + chat.agentGroup + ' 发送消息…（输入 /help 查看命令）'}"></textarea>
              <div class="composer-toolbar">
                <div style="display:flex;gap:4px;flex-wrap:wrap;">
                  ${isGroup ? `
                    <button class="btn btn-sm btn-ghost" data-action="open-popover" data-pop="mention">@ 提及</button>
                    <button class="btn btn-sm btn-ghost" data-action="open-modal" data-modal="mount-knowledge">${ICONS.paperclip} 附件</button>
                    ${!isMobile ? `<button class="btn btn-sm btn-ghost" data-action="open-modal" data-modal="group-voice">${ICONS.mic} 群语音</button>` : ''}
                    <button class="btn btn-sm ${state.continuousVoice?'btn-soft':'btn-ghost'}" data-action="toggle-continuous-voice">${ICONS.mic} 持续语音</button>
                  ` : `
                    <!-- 1:1 DM strictly NO "群语音" button! -->
                    <button class="btn btn-sm btn-ghost" data-action="open-modal" data-modal="mount-knowledge">${ICONS.paperclip} 附件</button>
                    <button class="btn btn-sm ${state.continuousVoice?'btn-soft':'btn-ghost'}" data-action="toggle-continuous-voice">${ICONS.mic} 与 Agent 语音</button>
                    ${!isMobile ? `<span class="muted mono" style="font-size:11px;align-self:center;margin-left:4px;">/help 查看命令</span>` : ''}
                  `}
                </div>
                <button class="btn btn-sm btn-primary" data-action="send-chat">${ICONS.send} 发送</button>
              </div>
            </div>
          </div>
        `}
      </section>
    `;
  }

  function renderGroupSubTab(chat) {
    if (state.groupTab === 'work') {
      return `<div class="chat-messages"><div style="display:flex;justify-content:space-between;"><span class="pill pill-accent">群关联工作 3</span><button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-task">+ 创建群工作</button></div>${state.tasks.slice(0,3).map(t=>`<div class="card card-pad"><div style="display:flex;justify-content:space-between;margin-bottom:4px;"><span class="mono muted">${t.id}</span><span class="pill pill-accent">${esc(t.assignee)}</span></div><div style="font-weight:600;margin-bottom:8px;">${esc(t.title)}</div><button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}">查看执行</button></div>`).join('')}</div>`;
    }
    if (state.groupTab === 'files') {
      return `<div class="chat-messages"><div style="display:flex;justify-content:space-between;"><strong>群共享资料</strong><button class="btn btn-sm btn-soft" data-action="open-modal" data-modal="mount-knowledge">+ 添加资料</button></div>${(chat.files||[]).map(f=>`<div class="card card-pad" style="display:flex;justify-content:space-between;align-items:center;"><div><span class="pill pill-neutral mono">${f.type}</span> <strong>${esc(f.name)}</strong> <span class="muted">${f.version}</span><div class="muted" style="font-size:12px;">${esc(f.meta)}</div></div><button class="btn btn-sm" data-action="open-drawer" data-drawer="file-version" data-id="${f.id}">来源与版本</button></div>`).join('')}</div>`;
    }
    return `<div class="chat-messages">${state.approvals.filter(a=>a.status==='pending').map(a=>`<div class="card card-pad" style="border-left:3px solid var(--warning);"><strong>${esc(a.title)}</strong><div class="muted" style="font-size:12px;margin:4px 0 8px;">${esc(a.summary)}</div><div style="display:flex;gap:6px;"><button class="btn btn-sm btn-primary" data-action="approve-item" data-id="${a.id}">批准</button><button class="btn btn-sm" data-action="open-modal" data-modal="reject-approval" data-id="${a.id}">拒绝</button></div></div>`).join('')||'<div class="muted">暂无待我处理项</div>'}</div>`;
  }

  function renderChatContext(chat) {
    return `<aside class="chat-context-col"><div style="padding:12px 12px 0;border-bottom:1px solid var(--border-subtle);"><div style="font-weight:600;font-size:13px;margin-bottom:8px;">群工作空间</div><div class="underline-tabs" style="gap:12px;margin-bottom:0;">${[['settings','群设置'],['members','成员'],['files','资料'],['decisions','决定']].map(([k,l])=>`<button class="utab ${state.chatContextTab===k?'active':''}" style="padding:6px 0;font-size:12px;" data-action="chat-ctx-tab" data-val="${k}">${l}</button>`).join('')}</div></div><div style="flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:10px;">
      ${state.chatContextTab === 'settings' ? `<div class="field"><label class="field-label">群接单方式</label><select class="input"><option>自动接单</option><option>仅 @ 响应</option><option>建议后确认</option></select></div><button class="btn btn-sm" data-action="open-modal" data-modal="group-decisions">管理群内决定 (${(chat.decisions||[]).length})</button><button class="btn btn-sm" data-action="open-modal" data-modal="channel-qr">飞书 / 钉钉扫码同步</button>`
      : state.chatContextTab === 'members' ? (chat.members||[]).map(m=>`<div style="display:flex;align-items:center;gap:8px;"><span class="avatar avatar-sm ${m.type==='agent'?'avatar-agent':'avatar-human'}">${m.abbr}</span><div><div style="font-weight:500;font-size:12.5px;">${esc(m.name)}</div><div class="muted" style="font-size:11px;">${m.role}</div></div></div>`).join('')
      : state.chatContextTab === 'files' ? (chat.files||[]).map(f=>`<div class="card" style="padding:9px;cursor:pointer;" data-action="open-drawer" data-drawer="file-version" data-id="${f.id}"><strong>${esc(f.name)}</strong><div class="muted" style="font-size:11px;">${esc(f.meta)}</div></div>`).join('')
      : (chat.decisions||[]).map(d=>`<div class="card" style="padding:9px;border-left:3px solid var(--accent);"><span class="pill pill-accent">${d.id}</span><div style="font-size:12.5px;margin-top:4px;">${esc(d.title)}</div></div>`).join('')}
    </div></aside>`;
  }

  function renderInbox(compact) {
    return `<div class="card"><div class="section-header" style="padding:14px 16px;margin:0;border-bottom:1px solid var(--border-subtle);"><span class="section-title">收件箱（指针而非副本）</span><button class="btn btn-sm" data-action="mark-inbox-read">全部已读</button></div>${[{ k:'审批',b:'pill-warning',t:'APR-204：生产库迁移 209 等待你放行',p:'approvals' },{ k:'群 @我',b:'pill-ai',t:'WS-104 发布协同群 · 多 Agent 讨论确认',p:'chat' },{ k:'任务',b:'pill-success',t:'WS-104 评论更新 · 隔离 MySQL 已通过',p:'tasks' }].map(i=>`<div class="action-row" style="cursor:pointer;" data-action="go" data-page="${i.p}"><div><span class="pill ${i.b}">${i.k}</span> <strong style="margin-left:6px;">${i.t}</strong></div>${compact?'':'<button class="btn btn-sm">前往 →</button>'}</div>`).join('')}</div>`;
  }

  function renderTools(compact) {
    const list = state.tools.filter(t => state.toolFilter === 'all' || t.kind === state.toolFilter);
    return `<div style="display:flex;flex-direction:column;gap:12px;"><div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;"><div class="tabs">${[['all','全部'],['Plugin','Plugin'],['Skill','Skill 多文件包'],['MCP','MCP']].map(([k,l])=>`<button class="tab-btn ${state.toolFilter===k?'active':''}" data-action="tool-filter" data-val="${k}">${l}</button>`).join('')}</div><button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="new-tool">${ICONS.plus} 发布工具 / Skill 包</button></div><div class="${compact?'':'grid-3'}" style="${compact?'display:flex;flex-direction:column;gap:10px;':''}">${list.map(tl=>`<div class="card card-pad" style="cursor:pointer;display:flex;flex-direction:column;gap:8px;" data-action="open-subpage" data-subpage="tool" data-id="${tl.id}"><div style="display:flex;justify-content:space-between;"><strong>${esc(tl.name)}</strong><span class="pill pill-ai">${tl.kind}</span></div><div class="secondary line-clamp-2" style="font-size:12.5px;" title="${esc(tl.desc)}">${esc(tl.desc)}</div><div style="display:flex;justify-content:space-between;align-items:center;margin-top:auto;padding-top:6px;border-top:1px solid var(--border-subtle);"><span class="pill pill-success">${tl.scope}</span><button class="btn btn-sm" data-action="open-drawer" data-drawer="tool-mount" data-id="${tl.id}">配置挂载</button></div></div>`).join('')}</div></div>`;
  }

  function renderOrchestrationList(compact) {
    return `<div style="display:flex;flex-direction:column;gap:12px;"><div style="display:flex;justify-content:space-between;align-items:center;"><span class="muted" style="font-size:12.5px;">点击任意场景进入 YAML ↔ DAG 可视化编排画布与连线策略编辑器</span><button class="btn btn-sm btn-primary" data-action="open-subpage" data-subpage="orch-canvas">+ 新建 / 打开画布</button></div><div class="${compact?'':'grid-3'}" style="${compact?'display:flex;flex-direction:column;gap:10px;':''}">${state.scenes.map(sc=>`<div class="card card-pad" style="cursor:pointer;display:flex;flex-direction:column;gap:8px;" data-action="open-scene" data-val="${sc.name}"><div style="display:flex;justify-content:space-between;"><strong>${esc(sc.name)}</strong><span class="pill ${sc.status==='deployed'?'pill-success':'pill-neutral'}">${sc.status==='deployed'?'已部署':'草稿'}</span></div><div class="secondary" style="font-size:12.5px;">${esc(sc.desc)}</div><div class="muted" style="font-size:12px;">域 <span class="mono">${sc.domain}</span> · ${sc.nodes} 节点 · 今日 ${sc.runsToday} 次</div></div>`).join('')}</div></div>`;
  }

  function renderDagCanvasMarkup(selNode) {
    return `<div class="dag-canvas"><div class="dag-inner"><svg width="780" height="400" style="position:absolute;inset:0;pointer-events:none;"><defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#9E9A8E"/></marker></defs><path d="M 216 182 C 245 182, 245 92, 274 92" fill="none" stroke="#9E9A8E" stroke-width="1.8" marker-end="url(#arrow)"/><path d="M 216 182 C 245 182, 245 275, 274 275" fill="none" stroke="#9E9A8E" stroke-width="1.8" marker-end="url(#arrow)"/><path d="M 466 92 C 502 92, 502 182, 540 182" fill="none" stroke="#245BDB" stroke-width="1.8" stroke-dasharray="5 4" marker-end="url(#arrow)"/><path d="M 466 275 C 502 275, 502 182, 540 182" fill="none" stroke="#9E9A8E" stroke-width="1.8" marker-end="url(#arrow)"/></svg>${state.dagEdges.map(ed=>`<button class="dag-edge-label" style="left:${ed.x}px;top:${ed.y}px;" data-action="open-drawer" data-drawer="edge-editor" data-id="${ed.id}">${ed.label}</button>`).join('')}${state.dagNodes.map(n=>`<div class="dag-node ${n.id===selNode.id?'selected':''} ${n.gate?'gate':''}" style="left:${n.x}px;top:${n.y}px;" data-action="select-node" data-id="${n.id}"><div style="display:flex;justify-content:space-between;margin-bottom:4px;"><span class="pill ${n.gate?'pill-warning':'pill-ai'}" style="font-size:10.5px;">${n.runtime}</span><span class="status-dot ${n.gate?'dot-warning':'dot-success'}"></span></div><div style="font-weight:600;font-size:13px;">${esc(n.title)}</div><div class="muted" style="font-size:11.5px;">${esc(n.role)}</div></div>`).join('')}</div></div>`;
  }

  // INDEPENDENT CONTROL PLANE PAGE (Exact 7 tabs from AgentControlPlane.tsx!)
  function renderControlPlane(compact) {
    const cpTabs = [['agents','Agent 探活'],['queue','调度队列'],['reconcile','Reconcile'],['domains','隔离域'],['scheduler','调度配置'],['improvement','RSI 改进提案'],['golden-sets','冻结金标集']];
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div class="${compact?'grid-2':'grid-4'}">
          <div class="kpi-card"><div class="kpi-label">Agent 总数</div><div class="kpi-value">${state.agents.length}</div></div>
          <div class="kpi-card"><div class="kpi-label">健康</div><div class="kpi-value" style="color:var(--success);">${state.agents.length}</div></div>
          <div class="kpi-card"><div class="kpi-label">异常</div><div class="kpi-value">0</div></div>
          <div class="kpi-card"><div class="kpi-label">队列任务</div><div class="kpi-value" style="color:var(--warning);">2</div></div>
        </div>
        <div class="underline-tabs" style="overflow-x:auto;white-space:nowrap;">${cpTabs.map(([k,l])=>`<button class="utab ${state.cpTab===k?'active':''}" data-action="cp-tab" data-val="${k}">${l}</button>`).join('')}</div>
        <div class="${compact?'':'grid-main-side'}" style="${compact?'display:flex;flex-direction:column;gap:12px;':''}">
          <div class="card card-pad">
            ${state.cpTab === 'domains' ? `<div class="section-title" style="margin-bottom:8px;">域归因双列策略（originator ⟂ accountable）</div><div class="action-row" style="padding-inline:0;"><span class="mono">core-engineering</span><button class="btn btn-sm" data-action="open-drawer" data-drawer="domain-policy">编辑域策略</button></div><div class="action-row" style="padding-inline:0;"><span class="mono">release-ops</span><button class="btn btn-sm" data-action="open-drawer" data-drawer="domain-policy">编辑域策略</button></div>`
            : state.cpTab === 'improvement' ? `<div class="section-header"><span class="section-title">RSI 改进提案（三权分离）</span><button class="btn btn-sm btn-soft" data-action="open-drawer" data-drawer="rsi-proposal">打开两拍评估 ▸</button></div><div class="action-row" style="padding-inline:0;"><strong>PROP-18 · 调整 Claude 审阅退避策略</strong><span class="pill pill-ai">影子重放 96.4%</span></div>`
            : state.cpTab === 'golden-sets' ? `<div class="section-header"><span class="section-title">冻结金标评测集（GoldenSets）</span><button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="golden-shadow">运行影子重放</button></div><div class="action-row" style="padding-inline:0;"><span class="mono">#GS-04 · 核心发布审阅金标 (48 例)</span><span class="pill pill-success">已冻结</span></div>`
            : `<div class="section-title" style="margin-bottom:8px;">当前视图：${cpTabs.find(x=>x[0]===state.cpTab)?.[1]}</div>${state.agents.map(a=>`<div class="action-row" style="padding-inline:0;"><div><strong>${esc(a.name)}</strong> <span class="mono muted">${a.domain}</span></div><button class="btn btn-sm" data-action="open-drawer" data-drawer="agent-health" data-id="${a.id}">探针详情</button></div>`).join('')}`}
          </div>
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
            <div class="section-title">RSI 自动体总闸与开关</div>
            ${state.rsiSwitches.map(sw=>`<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:6px 0;border-bottom:1px solid var(--border-subtle);"><div><strong style="font-size:12.5px;">${esc(sw.name)}</strong><div class="muted" style="font-size:11px;">${esc(sw.desc)}</div></div><button class="switch ${sw.on?'on':''} ${sw.critical?'danger':''}" data-action="toggle-rsi" data-id="${sw.id}"></button></div>`).join('')}
          </div>
        </div>
      </div>
    `;
  }

  function renderAutomations() {
    return `<div class="card card-pad"><div class="section-header"><span class="section-title">自动化规则（Cron / Webhook / 事件）</span><button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-auto">+ 新建自动化</button></div>${state.automations.map(a=>`<div class="action-row" style="padding-inline:0;"><div style="cursor:pointer;" data-action="open-drawer" data-drawer="auto-history" data-id="${a.id}"><strong>${esc(a.name)}</strong><div class="muted" style="font-size:12px;"><span class="mono">${esc(a.trigger)}</span> → ${esc(a.target)} · ${a.lastRun}</div></div><div style="display:flex;gap:8px;align-items:center;"><button class="btn btn-sm btn-ghost" data-action="open-drawer" data-drawer="auto-history" data-id="${a.id}">历史</button><button class="switch ${a.on?'on':''}" data-action="toggle-auto" data-id="${a.id}"></button></div></div>`).join('')}</div>`;
  }

  function renderRuntimes(compact) {
    const isMobile = state.platform === 'mobile';
    const ss = state.syncServer;
    const visibleExecs = state.executors.filter(e => e.hostType !== 'desktop' || ss.localCliBridge);
    const activeExecCount = visibleExecs.filter(e => e.accepting).length;
    return `<div style="display:flex;flex-direction:column;gap:12px;">
      <!-- Decoupled Sync & Storage Server Card (All 3 Platforms) -->
      <div class="card card-pad" style="border-left:3px solid var(--accent);background:#FCFCFA;display:flex;flex-direction:column;gap:8px;padding:12px 14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
            <strong style="font-size:13.5px;">🔗 独立同步服务端（数据存储 · 三端通信）</strong>
            <span class="pill ${ss.connected?'pill-success':'pill-danger'}">${ss.connected?`已连接 · ${ss.latencyMs}ms`:'未连接'}</span>
            <span class="pill pill-neutral mono">${esc(ss.url.replace(/^https?:\/\//,''))}</span>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${isMobile
              ? `<button class="btn btn-sm btn-soft" data-action="sync-wake-server">▶ 启动 / 同步服务端</button>`
              : `<label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;cursor:pointer;"><button class="switch ${ss.localCliBridge?'on':''}" data-action="sync-toggle-local-cli"></button><span>本机 CLI 桥接：<strong>${ss.localCliBridge?'已启用':'已断开'}</strong></span></label>`}
            <button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="server-connect">⚙ 配置服务端</button>
          </div>
        </div>
        <div class="muted" style="font-size:11.5px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
          <span>
            ${isMobile
              ? '📱 手机端无本机 CLI；可直接使用远端服务端提供的运行时（三端共享）及桌面在线桥接节点。'
              : `💻 ${state.platform==='desktop'?'桌面客户端':'Web 端'}双轨可用：既可使用远端服务端提供的运行时，也可桥接使用本机 CLI（${ss.localDaemonUrl}）。`}
          </span>
          <span class="pill pill-accent mono">执行策略：${ss.runtimeMode==='server_only'?'远端服务端运行时优先':ss.runtimeMode==='local_first'&&!isMobile?'本机 CLI 桥接优先':'自动（服务端 + 本机）'}</span>
        </div>
      </div>

      <div class="card card-pad">
        <div class="section-header">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="section-title">${isMobile ? '可用运行时（服务端提供 · 桌面桥接）' : '执行器池（服务端提供 · 三端共享 + 本机桥接）'}</span>
            <span class="pill pill-success mono">${activeExecCount}/${visibleExecs.length} 接单中</span>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${isMobile
              ? '<span class="pill pill-neutral">仅服务端 / 桌面端可注册 CLI</span>'
              : '<button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="new-executor">+ 注册远程执行器</button>'}
          </div>
        </div>
        ${visibleExecs.map(r => `
          <div class="action-row" style="padding-inline:0;flex-wrap:wrap;gap:8px;">
            <div style="min-width:0;flex:1;">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <strong class="mono">${r.id}</strong>
                <span class="pill ${r.hostType==='desktop'?'pill-accent':'pill-success'}">${r.hostType==='desktop'?'💻 桌面/Web 本机桥接':'☁ 服务端提供 · 三端可用'}</span>
                <span class="pill pill-neutral">${r.region}</span>
                <span class="pill pill-ai">${r.cli}</span>
                <span class="pill ${r.accepting?'pill-success':'pill-warning'}">${r.accepting ? `在线 · ${r.heartbeat}` : '已暂停接单'}</span>
                ${ss.preferredExecId===r.id ? '<span class="pill pill-accent">★ 当前默认执行节点</span>' : ''}
              </div>
              <div class="mono muted" style="font-size:11.5px;margin-top:3px;">模型：${r.models} · 并发槽位 ${r.slots}</div>
            </div>
            <div style="display:flex;gap:6px;align-items:center;flex-shrink:0;">
              ${ss.preferredExecId!==r.id && r.accepting ? `<button class="btn btn-sm btn-soft" data-action="exec-set-preferred" data-id="${r.id}">设为默认</button>` : ''}
              <button class="btn btn-sm ${r.accepting?'btn-danger-soft':'btn-success'}" data-action="exec-toggle-accept" data-id="${r.id}">${r.accepting ? '⏸ 暂停接单' : '▶ 恢复接单'}</button>
              <button class="btn btn-sm" data-action="open-drawer" data-drawer="runtime-detail" data-id="${r.id}">详情 ▸</button>
            </div>
          </div>
        `).join('')}
      </div>
      <div class="card card-pad" style="padding:12px 14px;">
        <div class="section-header" style="margin-bottom:6px;"><span class="section-title" style="font-size:13px;">🔄 三端同源后端同步流（Web ↔ 桌面 ↔ 手机）</span><span class="pill pill-neutral mono">SSE 实时广播</span></div>
        ${state.syncLog.slice(0, 4).map(ev => `<div style="display:flex;justify-content:space-between;gap:8px;padding:5px 0;border-top:1px solid var(--border-subtle);font-size:12px;"><span class="truncate"><span class="pill pill-accent" style="font-size:10.5px;margin-right:6px;">${ev.origin}</span>${esc(ev.text)}</span><span class="muted" style="flex-shrink:0;">${ev.time}</span></div>`).join('')}
      </div>
    </div>`;
  }

  // FULL 5173 PARITY MONITORING DASHBOARD + DISTRIBUTED CLUSTER TOPOLOGY
  function renderMonitor(compact) {
    const toolsData = [
      { name: 'mysql-readonly', tokens: 128400, calls: 64, avg: '1.12s' },
      { name: 'task-dispatch', tokens: 84200, calls: 41, avg: '0.86s' },
      { name: 'acl-audit', tokens: 61800, calls: 29, avg: '1.74s' },
      { name: 'git-worktree', tokens: 43900, calls: 18, avg: '2.45s' }
    ];
    const agentsData = [
      { name: '架构师 · Codex', tokens: 194200, calls: 52, avg: '2.18s' },
      { name: '评审员 · Claude', tokens: 122600, calls: 38, avg: '1.92s' },
      { name: '发布助手 · Hermes', tokens: 89400, calls: 47, avg: '1.15s' }
    ];
    const modelsData = [
      { name: 'gpt-5.2-codex', tokens: 218000, calls: 58, avg: '2.05s' },
      { name: 'claude-4-sonnet', tokens: 131400, calls: 42, avg: '1.88s' },
      { name: 'hermes-3-pro', tokens: 89400, calls: 47, avg: '1.15s' },
      { name: 'qwen-triage-4b-v2', tokens: 19200, calls: 96, avg: '0.07s' }
    ];
    const hitsData = [
      { name: 'mysql-readonly', tokens: 64, calls: 63, avg: '98.4%' },
      { name: 'task-dispatch', tokens: 41, calls: 41, avg: '100%' },
      { name: 'notion-connector', tokens: 14, calls: 11, avg: '78.6%' }
    ];
    const projectsData = [
      { name: 'AgentFlow Core', tokens: 248600, calls: 89, avg: '1.84s' },
      { name: 'UI Redesign 三端重设计', tokens: 124200, calls: 44, avg: '1.62s' },
      { name: '多 Agent 协作与微调闭环', tokens: 85200, calls: 31, avg: '1.45s' }
    ];

    const renderEntityTable = (title, items, color, col2, col3, col4) => {
      const total = items.reduce((s, x) => s + x.tokens, 0) || 1;
      return `<div class="card card-pad"><div class="section-header" style="margin-bottom:8px;"><span class="section-title" style="color:${color};">${title}</span><span class="pill pill-neutral mono">${items.length} 项 · ${total.toLocaleString()}</span></div>
        <div class="table-wrap"><table class="clean-table"><thead><tr><th>名称</th><th style="text-align:right;">${col2||'Token 消耗'}</th><th style="text-align:right;">${col3||'调用次数'}</th><th style="text-align:right;">${col4||'平均耗时'}</th></tr></thead><tbody>
        ${items.map(it => {
          const pct = Math.min(100, Math.round(it.tokens / total * 100));
          return `<tr><td style="font-weight:500;">${esc(it.name)}</td><td class="mono" style="text-align:right;min-width:120px;"><div class="progress-track" style="height:4px;margin-bottom:3px;"><div class="progress-fill" style="width:${pct}%;background:${color};"></div></div>${it.tokens.toLocaleString()}</td><td class="mono" style="text-align:right;">${it.calls}</td><td class="mono muted" style="text-align:right;">${it.avg}</td></tr>`;
        }).join('')}
        </tbody></table></div></div>`;
    };

    const filteredSessions = state.monitorSessions.filter(s => state.monitorSessionFilter === 'all' || s.status === state.monitorSessionFilter);

    return `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <!-- Top 4 KPI Cards (exact 5173 MonitoringDashboard) -->
        <div class="${compact?'grid-2':'grid-4'}">
          <div class="kpi-card"><div class="kpi-label"><span>📊 总 Token 消耗</span></div><div class="kpi-value" style="color:var(--accent);">458,000</div><div class="kpi-sub">10 个活跃实体</div></div>
          <div class="kpi-card"><div class="kpi-label"><span>⏱ 平均执行时间</span></div><div class="kpi-value" style="color:var(--success);">1.64s</div><div class="kpi-sub">总 243 次调用</div></div>
          <div class="kpi-card"><div class="kpi-label"><span>🎯 工具命中数</span></div><div class="kpi-value" style="color:var(--warning);">243</div><div class="kpi-sub">4 种高频工具</div></div>
          <div class="kpi-card"><div class="kpi-label"><span>🤖 活跃模型</span></div><div class="kpi-value" style="color:var(--ai-accent);">4</div><div class="kpi-sub">${state.monitorSessions.length} 条近期会话</div></div>
        </div>

        <!-- Latency Percentile Card + Distributed Cluster Topology -->
        <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:12px;':''}">
          <div class="card card-pad">
            <div class="section-header" style="margin-bottom:10px;"><span class="section-title">⏱ 延迟百分位分析（243 样本）</span><span class="pill pill-neutral mono">近 7 天</span></div>
            <div class="grid-4" style="gap:8px;margin-bottom:12px;">
              ${[['P50','1.12s','var(--success)'],['P95','2.84s','var(--warning)'],['P99','5.92s','var(--danger)'],['平均','1.64s','var(--accent)']].map(([l,v,c])=>`<div style="background:var(--bg-canvas);border-radius:8px;padding:10px 6px;text-align:center;"><div class="muted" style="font-size:11px;">${l}</div><div class="mono" style="font-size:16px;font-weight:700;color:${c};">${v}</div></div>`).join('')}
            </div>
            <div style="display:flex;align-items:center;gap:8px;font-size:11px;color:var(--text-muted);">
              <span>最小 0.06s</span>
              <div style="flex:1;height:8px;background:var(--bg-hover);border-radius:4px;position:relative;">
                <div style="position:absolute;left:50%;top:0;bottom:0;width:2px;background:var(--success);" title="P50"></div>
                <div style="position:absolute;left:88%;top:0;bottom:0;width:2px;background:var(--warning);" title="P95"></div>
                <div style="position:absolute;left:97%;top:0;bottom:0;width:2px;background:var(--danger);" title="P99"></div>
              </div>
              <span>最大 6.12s</span>
            </div>
          </div>

          <div class="card card-pad">
            <div class="section-header" style="margin-bottom:8px;"><span class="section-title">分布式多副本集群拓扑</span><span class="pill pill-success">3/3 API 健康</span></div>
            ${state.clusterNodes.map(n=>`<div class="action-row" style="padding:7px 0;"><div><strong class="mono">${n.id}</strong> <span class="muted">(${n.zone})</span><div class="muted" style="font-size:11.5px;">${n.role} · SSE ${n.sseClients} · CPU ${n.cpu}</div></div><span class="pill ${n.lease!=='待命'?'pill-accent':'pill-success'} mono">${n.lease!=='待命'?'Lease '+n.lease:'在线'}</span></div>`).join('')}
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;"><span class="pill pill-info">Redis Pub/Sub SSE 扇出</span><span class="pill pill-neutral">MySQL 分布式租约选主</span></div>
          </div>
        </div>

        <!-- 5 Breakdown Ranking Tables (Tabbed or All) -->
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div class="tabs" style="flex-wrap:wrap;">
            ${[['all','全部 5 榜'],['tools','🔧 工具排行'],['agents','🤖 Agent 排行'],['models','🎯 模型统计'],['hits','📈 命中率'],['projects','📁 项目排行']].map(([k,l])=>`<button class="tab-btn ${state.monitorTab===k?'active':''}" data-action="mon-tab" data-val="${k}">${l}</button>`).join('')}
          </div>
          <button class="btn btn-sm" data-action="toast-save" data-msg="已刷新实时指标与延迟百分位">刷新指标</button>
        </div>

        <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:12px;':''}">
          ${(state.monitorTab==='all'||state.monitorTab==='tools') ? renderEntityTable('🔧 工具消耗排行', toolsData, '#245BDB') : ''}
          ${(state.monitorTab==='all'||state.monitorTab==='agents') ? renderEntityTable('🤖 Agent 消耗排行', agentsData, '#C26B0A') : ''}
          ${(state.monitorTab==='all'||state.monitorTab==='models') ? renderEntityTable('🎯 模型消耗统计', modelsData, '#6D4AFF') : ''}
          ${(state.monitorTab==='all'||state.monitorTab==='hits') ? renderEntityTable('📈 命中率统计（总调用 / 成功）', hitsData, '#0E7490', '总调用', '成功数', '命中率') : ''}
          ${(state.monitorTab==='all'||state.monitorTab==='projects') ? renderEntityTable('📁 项目消耗排行', projectsData, '#D13B4B') : ''}
        </div>

        <!-- Recent Session Audit Table with Status Filter -->
        <div class="card card-pad">
          <div class="section-header" style="margin-bottom:8px;">
            <span class="section-title">📜 最近会话审计日志（${filteredSessions.length} 条）</span>
            <select class="input" id="monSessionFilter" style="height:28px;font-size:12px;">
              <option value="all" ${state.monitorSessionFilter==='all'?'selected':''}>全部状态</option>
              <option value="success" ${state.monitorSessionFilter==='success'?'selected':''}>✅ 成功</option>
              <option value="error" ${state.monitorSessionFilter==='error'?'selected':''}>❌ 失败</option>
            </select>
          </div>
          <div class="table-wrap"><table class="clean-table"><thead><tr><th>时间</th><th>模型</th><th>实体</th><th>工具</th><th style="text-align:right;">Token</th><th style="text-align:right;">耗时(ms)</th><th>状态</th></tr></thead><tbody>
            ${filteredSessions.map(s=>`<tr><td class="mono muted">${s.time}</td><td class="mono">${s.model}</td><td>${s.entity}</td><td class="mono">${s.tool}</td><td class="mono" style="text-align:right;">${s.tokens.toLocaleString()}</td><td class="mono" style="text-align:right;color:${s.ms>5000?'var(--danger)':'inherit'};font-weight:${s.ms>5000?700:400};">${s.ms}ms</td><td><span class="pill ${s.status==='success'?'pill-success':'pill-danger'}">${s.status==='success'?'OK':'ERR'}</span></td></tr>`).join('')}
          </tbody></table></div>
        </div>
      </div>
    `;
  }

  function renderAlerts() {
    return `<div class="card card-pad"><div class="section-header"><span class="section-title">告警中心（未确认 ${unackedAlertCount()}）</span><button class="btn btn-sm" data-action="ack-all-alerts">全部确认</button></div>${state.alerts.map(al=>`<div class="action-row" style="padding-inline:0;"><div><div style="display:flex;gap:6px;align-items:center;"><span class="pill ${al.acked?'pill-neutral':al.severity==='high'?'pill-danger':'pill-warning'}">${al.acked?'已确认':al.severity.toUpperCase()}</span><strong>${esc(al.title)}</strong></div><div class="muted" style="font-size:12px;">${al.source} · ${al.time}</div></div>${!al.acked?`<button class="btn btn-sm btn-soft" data-action="ack-alert" data-id="${al.id}">确认</button>`:''}</div>`).join('')}</div>`;
  }

  // 4-ENTITY ACL PERSPECTIVE HELPER (Grounded in docs/resource-relationships.md §3)
  function getAclEntityOptions(kind) {
    if (kind === 'user') return state.users.map(u => ({ id: u.id, label: `${u.name} (${u.role==='admin'?'管理员':'普通用户'})` }));
    if (kind === 'project') return state.projects.map(p => ({ id: p.id, label: p.name }));
    if (kind === 'team') return state.teams.map(tm => ({ id: tm.id, label: `${tm.name} (${tm.visibility==='public'?'公开':'私有'})` }));
    return state.agents.map(a => ({ id: a.id, label: `${a.name} (${a.runtime})` }));
  }

  function evalAclAccess(resKind, item) {
    const k = state.aclViewKind || 'user', id = state.aclViewId;
    if (resKind === 'kb_source') {
      if (k === 'user') {
        if (id === 'admin') return { allow: true, text: '管理员 · 可读写', cls: 'pill-success' };
        if (item.visibility === 'public') return { allow: true, text: '公开源 · 只读可挂载', cls: 'pill-accent' };
        return { allow: false, text: '404 私有隔离', cls: 'pill-danger' };
      }
      if (k === 'project') {
        const p = state.projects.find(x => x.id === id) || state.projects[0];
        const mounted = p && p.memorySpace && p.memorySpace.mountedKnowledgeIds.includes(item.id);
        if (mounted && item.visibility === 'public') return { allow: true, text: '项目已挂载 · 实时引用', cls: 'pill-success' };
        if (mounted) return { allow: false, text: '来源已撤权 · 停止读取', cls: 'pill-warning' };
        if (item.visibility === 'public') return { allow: true, text: '公开源 · 可申请挂载', cls: 'pill-neutral' };
        return { allow: false, text: '未挂载且私有 · 不可用', cls: 'pill-danger' };
      }
      if (k === 'team') {
        const tm = state.teams.find(x => x.id === id) || state.teams[0];
        const viaAgent = tm && tm.agentMembers.some(am => am.agentId === item.agentId);
        if (viaAgent || item.visibility === 'public') return { allow: true, text: viaAgent ? '团队 Agent 归属 · 可用' : '公开源 · 只读引用', cls: 'pill-accent' };
        return { allow: false, text: '非团队资产 · 404 隔离', cls: 'pill-danger' };
      }
      if (item.agentId === id) return { allow: true, text: 'Agent 自有源 · 可检索', cls: 'pill-success' };
      if (item.visibility === 'public') return { allow: true, text: '公开源 · 显式挂载可读', cls: 'pill-accent' };
      return { allow: false, text: '跨 Agent 私有 · 拒绝', cls: 'pill-danger' };
    }
    if (resKind === 'proj_space') {
      const ms = item.memorySpace || { visibility: 'private', mountedAgents: [] };
      if (k === 'user') {
        if (id === (item.ownerId || 'admin') || id === 'admin') return { allow: true, text: '空间拥有者 · 可读写', cls: 'pill-success' };
        const isMem = (item.members || []).some(m => m.userId === id);
        if (isMem || ms.visibility === 'public') return { allow: true, text: isMem ? '项目成员 · 只读' : '公开空间 · 只读', cls: 'pill-accent' };
        return { allow: false, text: '404 私有空间不可见', cls: 'pill-danger' };
      }
      if (k === 'project') {
        if (item.id === id) return { allow: true, text: '本项目 1:1 专属空间', cls: 'pill-success' };
        if (ms.visibility === 'public') return { allow: true, text: '跨项目公开空间 · 可引用', cls: 'pill-accent' };
        return { allow: false, text: '跨项目私有 · 隔离', cls: 'pill-danger' };
      }
      if (k === 'team') {
        const tm = state.teams.find(x => x.id === id) || state.teams[0];
        const linked = item.leadKind === 'team' && item.leadId === (tm && tm.id);
        if (linked) return { allow: true, text: '团队负责项目 · 成员可读', cls: 'pill-success' };
        if (ms.visibility === 'public') return { allow: true, text: '公开空间 · 只读', cls: 'pill-accent' };
        return { allow: false, text: '未授团队角色 · 404', cls: 'pill-danger' };
      }
      const mounted = ms.mountedAgents.includes(id);
      if (mounted) return { allow: true, text: '已双向挂载 · 实时检索', cls: 'pill-success' };
      if (ms.visibility === 'public') return { allow: true, text: '未挂载（公开可挂）', cls: 'pill-neutral' };
      return { allow: false, text: '未挂载且私有 · 拒绝', cls: 'pill-danger' };
    }
    // rsi_memory
    if (item.status === 'quarantined') return { allow: false, text: '已检疫 · 禁止注入', cls: 'pill-danger' };
    if (k === 'user') {
      if (id === item.ownerId || id === 'admin') return { allow: true, text: '拥有者 · 可读写/评审', cls: 'pill-success' };
      if (item.visibility === 'public') return { allow: true, text: '公开记忆 · 只读（不泄源对话）', cls: 'pill-accent' };
      return { allow: false, text: '404 私有记忆隔离', cls: 'pill-danger' };
    }
    if (k === 'project') {
      if (item.visibility === 'public') return { allow: true, text: '公开规则 · 项目可引用', cls: 'pill-accent' };
      return { allow: false, text: '私有记忆 · 需显式授权', cls: 'pill-warning' };
    }
    if (k === 'team') {
      if (item.visibility === 'public') return { allow: true, text: '公开共识 · 团队可读', cls: 'pill-accent' };
      return { allow: false, text: '私有记忆 · 团队不可越权读', cls: 'pill-danger' };
    }
    if (item.visibility === 'public' || item.layer === 'L3') return { allow: true, text: 'Agent 可挂载检索（实时鉴权）', cls: 'pill-success' };
    return { allow: false, text: '私有记忆 · 仅拥有者调用可读', cls: 'pill-warning' };
  }

  function renderAclPerspectiveBar(scopeTitle) {
    const opts = getAclEntityOptions(state.aclViewKind);
    const curId = opts.some(o => o.id === state.aclViewId) ? state.aclViewId : (opts[0] && opts[0].id) || '';
    return `
      <div class="card card-pad" style="background:#FAF9F6;display:flex;flex-direction:column;gap:8px;padding:11px 14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <strong style="font-size:12.5px;">🔐 四主体权限访问视角（${scopeTitle}）：</strong>
            <div class="tabs">
              ${[['user','👤 用户'],['project','📁 项目'],['team','👥 团队'],['agent','🤖 Agent']].map(([k,l])=>`<button class="tab-btn ${state.aclViewKind===k?'active':''}" style="padding:3px 8px;font-size:11.5px;" data-action="acl-kind" data-val="${k}">${l}</button>`).join('')}
            </div>
            <select class="input" id="aclEntitySel" style="height:26px;font-size:11.5px;min-width:160px;">
              ${opts.map(o => `<option value="${o.id}" ${o.id===curId?'selected':''}>${esc(o.label)}</option>`).join('')}
            </select>
          </div>
          <button class="btn btn-sm btn-soft" data-action="acl-toggle-matrix">${state.aclMatrixOpen?'▾ 收起权限矩阵':'📋 文档权限矩阵 (docs §3)'}</button>
        </div>
        ${state.aclMatrixOpen ? `
          <div class="table-wrap" style="background:#FFFFFF;border:1px solid var(--border-subtle);border-radius:8px;">
            <table class="clean-table" style="font-size:11.5px;">
              <thead><tr><th>访问主体</th><th>公共知识分类</th><th>外部知识源</th><th>项目 1:1 记忆空间</th><th>RSI 记忆中心</th><th>权限撤回 / 边界</th></tr></thead>
              <tbody>
                <tr><td><strong>👤 用户</strong></td><td>全局只读</td><td>本人读写 · 公开只读</td><td>拥有者读写 · 成员/公开只读</td><td>本人读写 · 公开只读（不泄源对话）</td><td>越权统一 404 · 公开不授写权</td></tr>
                <tr><td><strong>📁 项目</strong></td><td>全局只读</td><td>显式挂载已索引源（不共享凭据）</td><td>1:1 专属空间（不跨项目复用）</td><td>引用已授权 L2/L3 规则</td><td>来源撤回公开后挂载立即失效</td></tr>
                <tr><td><strong>👥 团队</strong></td><td>全局只读</td><td>团队认领资产 & 公开源</td><td>按项目授予的明确团队角色访问</td><td>按公开范围与域归属只读</td><td>退出团队后对应项目权限立即失效</td></tr>
                <tr><td><strong>🤖 Agent</strong></td><td>全局只读</td><td>自有源 + 显式挂载公开源</td><td>仅读取显式挂载且调用者有权空间</td><td>按当前调用者身份实时鉴权检索</td><td>撤权在工具/写回边界触发取消</td></tr>
              </tbody>
            </table>
          </div>
        ` : ''}
      </div>
    `;
  }

  // FULL 5173 PARITY KNOWLEDGE BASE (KnowledgeBase.tsx: 外部知识源 + 项目空间 1:1 + 公共分类口径 + 四主体权限视角)
  function renderKnowledge(compact) {
    const scope = state.kbScope || 'external';
    const q = (state.kbSearch || '').trim().toLowerCase();
    const curAgent = state.agents.find(a => a.id === state.kbAgentId) || state.agents[0];
    const agentSources = state.kbSources.filter(s => (!state.kbAgentId || s.agentId === state.kbAgentId)
      && (!state.kbSelectedTag || (s.tags || []).includes(state.kbSelectedTag))
      && (!q || s.name.toLowerCase().includes(q)));
    const typeMap = { http_api:'HTTP API', rag_api:'RAG API', mysql:'MySQL', postgres:'PostgreSQL', redis:'Redis', url_crawl:'URL 抓取', local_file:'本地文件' };
    const statusMap = { indexed:['已索引','pill-success'], stale:['索引已过期','pill-warning'], processing:['解析中','pill-accent'], failed:['处理失败','pill-danger'] };
    const pubCats = [
      { name:'公司规范', scope:'全工作区只读', maintainer:'平台管理员', tag:'规范', note:'研发纪律、代码评审与发布基线（只读口径，不伪造示例文档行）。' },
      { name:'API 契约', scope:'全工作区只读', maintainer:'平台管理员', tag:'接口', note:'统一鉴权头、错误码与 Webhook HMAC-SHA256 验签约定。' },
      { name:'安全基线', scope:'全工作区只读', maintainer:'安全管理员', tag:'安全', note:'越权统一 404、凭据只写不读、跨节点撤权即时失效。' },
      { name:'入职引导', scope:'全工作区只读', maintainer:'平台管理员', tag:'引导', note:'新成员工作区加入、PAT 令牌与远程执行器接入指南。' }
    ];
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        ${renderAclPerspectiveBar('知识库')}
        <!-- Toolbar -->
        <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong style="font-size:14.5px;">知识库</strong>
              <span class="pill pill-neutral mono">${scope==='external'?`${agentSources.length} 个外部源`:scope==='spaces'?`${state.projects.length} 个项目空间（1:1 映射）`:'4 项公共知识分类'}</span>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${scope==='external' ? `
                <button class="btn btn-sm" data-action="open-modal" data-modal="kb-add-tag">🏷 新建标签</button>
                <button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="kb-add-source">+ 添加外部源</button>
              ` : ''}
            </div>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <div class="tabs">
              ${[['external','外部知识源'],['spaces','项目空间'],['public','公共分类']].map(([k,l]) => `<button class="tab-btn ${scope===k?'active':''}" data-action="kb-scope" data-val="${k}">${l}</button>`).join('')}
            </div>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
              <input class="input" id="kbSearchInp" style="width:180px;height:28px;font-size:12px;" value="${esc(state.kbSearch)}" placeholder="${scope==='spaces'?'搜索项目空间…':'搜索外部源名称…'}" />
              ${scope==='external' ? `
                <select class="input" id="kbAgentSel" style="height:28px;font-size:12px;min-width:165px;">
                  ${state.agents.map(a => `<option value="${a.id}" ${state.kbAgentId===a.id?'selected':''}>Agent：${esc(a.name)}</option>`).join('')}
                </select>
              ` : ''}
            </div>
          </div>
        </div>

        ${scope === 'external' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <span class="section-title">外部知识源</span>
                <span class="pill pill-ai">Agent：${esc(curAgent ? curAgent.name : '未选')}</span>
                <span class="pill pill-neutral">凭据只写不读</span>
              </div>
              <button class="btn btn-sm btn-soft" data-action="kb-upload-mock" data-id="${curAgent?curAgent.id:'ag-codex'}">⬆ 上传本地文件</button>
            </div>

            <!-- Tag Filter Chips -->
            <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap;">
              <span class="muted" style="font-size:11.5px;">标签筛选：</span>
              <button class="btn btn-sm ${!state.kbSelectedTag?'btn-soft':''}" style="height:23px;font-size:11.5px;" data-action="kb-tag-filter" data-val="">全部</button>
              ${state.kbTags.map(tg => `<button class="btn btn-sm ${state.kbSelectedTag===tg.id?'btn-soft':''}" style="height:23px;font-size:11.5px;" data-action="kb-tag-filter" data-val="${tg.id}">${esc(tg.name)}</button>`).join('')}
            </div>

            <!-- Drag & Drop Upload Zone -->
            <div data-action="kb-upload-mock" data-id="${curAgent?curAgent.id:'ag-codex'}" style="border:1.5px dashed var(--border-strong);border-radius:8px;padding:12px;text-align:center;background:#FAF9F6;cursor:pointer;font-size:12px;color:var(--text-secondary);">
              拖拽或点击上传文件 · 支持 PDF、DOCX、TXT、MD、PY、JS、JSON · 单文件不超过 10 MB
            </div>

            <!-- 8-Column External Sources Table -->
            <div class="table-wrap">
              <table class="clean-table">
                <thead><tr><th>源名称</th><th>来源类型</th><th>状态</th><th>可见范围（可挂载）</th><th>凭据</th><th>标签</th><th>最近测试</th><th>操作</th></tr></thead>
                <tbody>
                  ${agentSources.map(src => {
                    const [stTxt, stCls] = statusMap[src.status] || ['已启用','pill-success'];
                    const acl = evalAclAccess('kb_source', src);
                    const srcTags = (src.tags || []).map(tid => state.kbTags.find(t => t.id === tid)).filter(Boolean);
                    const addableTags = state.kbTags.filter(t => !(src.tags || []).includes(t.id));
                    return `<tr style="${acl.allow?'':'opacity:0.62;'}">
                      <td>
                        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;"><span style="font-weight:600;">${esc(src.name)}</span><span class="pill ${acl.cls}" style="font-size:10.5px;">${acl.text}</span></div>
                        ${src.url ? `<div class="mono muted" style="font-size:11px;">${esc(src.url)}</div>` : ''}
                        ${src.status==='stale' ? `<div style="font-size:11px;color:var(--warning);">旧索引已停用 · ${src.refreshable?'可刷新索引':'请上传替换文件'}</div>` : ''}
                      </td>
                      <td><span class="pill pill-neutral">${typeMap[src.sourceType] || src.sourceType}</span></td>
                      <td><span class="pill ${stCls}">${stTxt}</span></td>
                      <td>
                        <select class="input" data-kb-vis="${src.id}" style="height:25px;font-size:11.5px;" ${src.status!=='indexed'?'disabled':''}>
                          <option value="private" ${src.visibility==='private'?'selected':''}>仅自己</option>
                          <option value="public" ${src.visibility==='public'?'selected':''}>公开可挂载</option>
                        </select>
                      </td>
                      <td><span class="pill pill-neutral mono" style="font-size:11px;">${src.hasCred?'已配置（只写不读）':'未配置'}</span></td>
                      <td>
                        <div style="display:flex;gap:3px;flex-wrap:wrap;align-items:center;">
                          ${srcTags.map(tg => `<span class="pill pill-neutral" style="font-size:10.5px;">${esc(tg.name)} <button style="border:none;background:none;cursor:pointer;color:var(--text-muted);padding:0 2px;" data-action="kb-rem-tag" data-id="${src.id}" data-val="${tg.id}">×</button></span>`).join('')}
                          ${addableTags.length ? `<select class="input" data-kb-add-tag="${src.id}" style="height:22px;font-size:10.5px;padding:0 4px;width:66px;"><option value="">+ 标签</option>${addableTags.map(tg=>`<option value="${tg.id}">${esc(tg.name)}</option>`).join('')}</select>` : ''}
                        </div>
                      </td>
                      <td class="mono muted" style="font-size:11px;">${src.lastTestAt || '未测试'}</td>
                      <td>
                        <div style="display:flex;gap:4px;flex-wrap:wrap;">
                          ${src.status==='stale' ? `<button class="btn btn-sm btn-soft" data-action="kb-refresh" data-id="${src.id}">↻ 刷新索引</button>` : ''}
                          <button class="btn btn-sm" data-action="kb-test" data-id="${src.id}">测试连接</button>
                          <button class="btn btn-sm btn-danger-soft" data-action="kb-delete" data-id="${src.id}">删除</button>
                        </div>
                      </td>
                    </tr>`;
                  }).join('') || '<tr><td colspan="8" class="muted" style="text-align:center;padding:18px;">该 Agent 当前筛选下暂无外部知识源。</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>
        ` : scope === 'spaces' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-header" style="margin:0;"><span class="section-title">项目空间（1 项目 : 1 专属知识/记忆空间）</span><span class="muted" style="font-size:12px;">每个项目唯一对应一个记忆空间，支持双向挂载 Agent 与外部公开源</span></div>
            ${state.projects.filter(p => !q || p.name.toLowerCase().includes(q)).map(p => {
              const ms = p.memorySpace || { id:'MS', visibility:'private', mountedAgents:[], mountedKnowledgeIds:[], entries:[], documents:[] };
              const acl = evalAclAccess('proj_space', p);
              return `<div class="action-row" style="padding-inline:6px;cursor:pointer;${acl.allow?'':'opacity:0.62;'}" data-action="kb-open-proj-ms" data-id="${p.id}">
                <div>
                  <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;"><strong>${esc(p.name)}</strong><span class="pill pill-accent mono">${ms.id}</span><span class="pill ${ms.visibility==='public'?'pill-success':'pill-neutral'}">${ms.visibility==='public'?'公开可读':'仅授权可读'}</span><span class="pill ${acl.cls}">${acl.text}</span></div>
                  <div class="muted" style="font-size:11.5px;margin-top:2px;">文本资料 ${ms.entries.length} 条 · 索引文件 ${ms.documents.length} 个 · 已挂载 Agent ${ms.mountedAgents.length} 个 · 引用外部源 ${ms.mountedKnowledgeIds.length} 个</div>
                </div>
                <button class="btn btn-sm btn-soft">进入项目记忆空间 →</button>
              </div>`;
            }).join('')}
          </div>
        ` : `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-header" style="margin:0;"><span class="section-title">公共知识分类</span><span class="pill pill-neutral">全局只读 · 平台管理员维护</span></div>
            <div class="table-wrap"><table class="clean-table"><thead><tr><th>分类</th><th>适用范围</th><th>维护者</th><th>标签</th><th>说明</th></tr></thead><tbody>
              ${pubCats.map(c => `<tr><td style="font-weight:600;white-space:nowrap;">${c.name}</td><td style="white-space:nowrap;">${c.scope}</td><td style="white-space:nowrap;">${c.maintainer}</td><td><span class="pill pill-neutral">${c.tag}</span></td><td><span class="cell-clamp secondary" style="font-size:12px;" title="${esc(c.note)}">${c.note}</span></td></tr>`).join('')}
            </tbody></table></div>
          </div>
        `}
      </div>
    `;
  }

  // FULL 5173 PARITY MEMORY CENTER (Memory.tsx: RSI 记忆 + 治理折页 + 评审/检疫/衰减 + 提案/可改面/影子门禁)
  function renderMemory(compact) {
    const tab = state.memMainTab || 'memories';
    const pausedCnt = state.rsiSwitches.filter(s => !s.on).length;
    const trippedCnt = state.rsiBreakers.filter(b => b.status === 'open').length;
    const filteredMems = state.rsiMemories.filter(m =>
      (!state.memLayerF || m.layer === state.memLayerF) &&
      (!state.memStatusF || m.status === state.memStatusF) &&
      (!state.memDomainF || m.domain === state.memDomainF) &&
      (!state.memLifeF || m.lifeStatus === state.memLifeF)
    );
    const selMem = state.rsiMemories.find(m => m.id === state.memSelectedId) || filteredMems[0] || null;
    const decayCands = state.rsiMemories.filter(m => m.decayScore >= 0.35);
    const propTone = { generated:'pill-accent', probed:'pill-accent', awaiting_approval:'pill-warning', published:'pill-success', collapsed:'pill-danger', blocked:'pill-danger', rejected:'pill-danger' };

    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        ${renderAclPerspectiveBar('记忆中心')}
        <!-- Top Dual Tabs: 记忆 | 提案 -->
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div class="tabs">
            <button class="tab-btn ${tab==='memories'?'active':''}" data-action="mem-main-tab" data-val="memories">🧠 记忆（${state.rsiMemories.length}）</button>
            <button class="tab-btn ${tab==='proposals'?'active':''}" data-action="mem-main-tab" data-val="proposals">📜 提案（${state.rsiProposals.length}）</button>
          </div>
          <button class="btn btn-sm" data-action="toast-save" data-msg="已刷新记忆与提案账本">↻ 刷新</button>
        </div>

        ${tab === 'memories' ? `
          <!-- Collapsible GovernanceFold (4 Switches + Circuit Breakers + Manual Trip) -->
          <div class="card card-pad" style="padding:10px 14px;">
            <button class="td-insp-head" data-action="mem-toggle-gov">
              <span>🛡 自动化治理（已暂停 ${pausedCnt} · 熔断 ${trippedCnt} · 噪声地板 0.02）</span>
              <span>${state.memGovOpen?'▾ 收起':'▸ 展开'}</span>
            </button>
            ${state.memGovOpen ? `
              <div style="margin-top:10px;display:flex;flex-direction:column;gap:10px;border-top:1px solid var(--border-subtle);padding-top:10px;">
                <div>
                  <div class="muted" style="font-size:11.5px;margin-bottom:5px;">四类自动化开关（关闭 = 自动体已暂停，停用操作入审计）</div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    ${state.rsiSwitches.map(sw => `<button class="btn btn-sm ${sw.on?'btn-soft':'btn-danger-soft'}" data-action="toggle-rsi" data-id="${sw.id}">${esc(sw.name)}：${sw.on?'运行中':'已暂停'}</button>`).join('')}
                  </div>
                </div>
                <div>
                  <div class="muted" style="font-size:11.5px;margin-bottom:5px;">熔断器状态（噪声地板 0.02）</div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                    ${state.rsiBreakers.map(b => `<span class="pill ${b.status==='open'?'pill-danger':'pill-neutral'} mono">${b.name} · ${b.status}${b.status==='open'?` <button class="btn btn-sm" style="height:18px;font-size:10.5px;margin-left:4px;padding:0 5px;" data-action="rsi-reset-breaker" data-val="${b.name}">复位</button>`:''}</span>`).join('')}
                  </div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  <select class="input" id="rsiTripSel" style="height:28px;font-size:12px;width:130px;">${state.rsiBreakers.map(b=>`<option value="${b.name}">${b.name}</option>`).join('')}</select>
                  <input class="input" id="rsiTripReason" style="flex:1;min-width:160px;height:28px;font-size:12px;" placeholder="手动熔断原因（必填，入审计）…" />
                  <button class="btn btn-sm btn-danger-soft" data-action="rsi-trip-breaker">手动熔断</button>
                </div>
              </div>
            ` : ''}
          </div>

          <!-- 4 Orthogonal Filters + Write Memory Button -->
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <select class="input" id="memLayerSel" style="height:28px;font-size:12px;"><option value="">全部层级</option>${['L0','L1','L2','L3'].map(l=>`<option value="${l}" ${state.memLayerF===l?'selected':''}>${l}</option>`).join('')}</select>
            <select class="input" id="memStatusSel" style="height:28px;font-size:12px;"><option value="">全部状态</option>${['promoted','confounded','quarantined','no_entry'].map(s=>`<option value="${s}" ${state.memStatusF===s?'selected':''}>${s}</option>`).join('')}</select>
            <select class="input" id="memDomainSel" style="height:28px;font-size:12px;"><option value="">全部内容域</option>${['semantic','episodic','procedural','preference'].map(d=>`<option value="${d}" ${state.memDomainF===d?'selected':''}>${d}</option>`).join('')}</select>
            <select class="input" id="memLifeSel" style="height:28px;font-size:12px;"><option value="">全部生命周期</option>${['active','superseded','archived','invalidated'].map(ls=>`<option value="${ls}" ${state.memLifeF===ls?'selected':''}>${ls}</option>`).join('')}</select>
            <button class="btn btn-sm btn-primary" style="margin-left:auto;" data-action="mem-toggle-write">${state.memShowWrite?'收起表单':'+ 写入记忆'}</button>
          </div>

          <!-- Inline WriteForm (exact Memory.tsx fields) -->
          ${state.memShowWrite ? `
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;border-color:var(--accent-border);">
              <div class="grid-4">
                <div class="field"><label class="field-label">层级</label><select class="input" id="mwLayer"><option>L1</option><option>L2</option><option>L3</option><option>L0</option></select></div>
                <div class="field"><label class="field-label">kind</label><select class="input" id="mwKind"><option value="positive">positive（正知识）</option><option value="negative">negative（负知识）</option></select></div>
                <div class="field"><label class="field-label">内容域（与层正交）</label><select class="input" id="mwDomain"><option>semantic</option><option>procedural</option><option>episodic</option><option>preference</option></select></div>
                <div class="field"><label class="field-label">confidence (0–1 可空)</label><input class="input mono" id="mwConf" type="number" step="0.01" min="0" max="1" placeholder="如 0.88" /></div>
              </div>
              <div class="grid-2">
                <div class="field"><label class="field-label">cue（什么场景下想起来）</label><input class="input" id="mwCue" placeholder="例如：当审批迁移号超过 200 时" /></div>
                <div class="field"><label class="field-label">lesson（学到什么）</label><input class="input" id="mwLesson" placeholder="例如：必须核对隔离 MySQL 29 条核心回归" /></div>
              </div>
              <div class="field"><label class="field-label">内容摘要 content（可选）</label><input class="input" id="mwContent" placeholder="列表页展示用摘要…" /></div>
              <div class="field"><label class="field-label">evidence（一行一条证据 ref）</label><textarea class="textarea mono" id="mwEvidence" style="min-height:54px;" placeholder="run:8839&#10;conv:dm-codex#209"></textarea></div>
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <label style="display:flex;align-items:center;gap:5px;font-size:12px;"><input type="checkbox" id="mwConfChk" /> 拿不准（confounded：宁可标不确定也不假装成立）</label>
                <div style="display:flex;gap:6px;"><button class="btn btn-sm" data-action="mem-toggle-write">取消</button><button class="btn btn-sm btn-primary" data-action="mem-submit-write">写入记忆</button></div>
              </div>
            </div>
          ` : ''}

          <!-- Master-Detail Split: Left Memory List | Right Reviews + Quarantine + Decay -->
          <div class="${compact?'':'grid-main-side'}" style="${compact?'display:flex;flex-direction:column;gap:12px;':''}">
            <div style="display:flex;flex-direction:column;gap:8px;">
              ${filteredMems.map(m => {
                const acl = evalAclAccess('rsi_memory', m);
                return `
                <div class="card card-pad" style="padding:12px 14px;border-color:${selMem&&selMem.id===m.id?'var(--accent)':'var(--border-default)'};${acl.allow?'':'opacity:0.65;'}">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                    <strong class="line-clamp-1" style="font-size:13px;flex:1;min-width:140px;" title="${esc(m.cue)}">${esc(m.cue)}</strong>
                    <div style="display:flex;gap:4px;align-items:center;flex-shrink:0;"><span class="pill ${acl.cls}" style="font-size:10.5px;">${acl.text}</span><span class="pill ${m.status==='promoted'?'pill-success':m.status==='quarantined'?'pill-danger':'pill-warning'} mono">${m.status}</span></div>
                  </div>
                  <div class="secondary line-clamp-1" style="font-size:12px;margin:4px 0 8px;" title="${esc(m.lesson)}${m.content?' · '+esc(m.content):''}">${esc(m.lesson)}${m.content ? ` · ${esc(m.content)}` : ''}</div>
                  <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;">
                    <span class="pill pill-accent mono">${m.layer}</span>
                    <span class="pill pill-neutral mono">${m.kind}</span>
                    <span class="pill pill-ai mono">${m.domain}</span>
                    ${m.lifeStatus!=='active'?`<span class="pill pill-warning mono">${m.lifeStatus}</span>`:''}
                    ${m.confidence!=null?`<span class="pill pill-neutral mono">置信 ${m.confidence}</span>`:''}
                    ${m.confounded?`<span class="pill pill-warning mono">confounded</span>`:''}
                    ${m.pollutionFlagged?`<span class="pill pill-danger">污染标记</span>`:''}
                    <span class="pill pill-neutral mono">seq ${m.citesSeq}→${m.sourceSeq}</span>
                    <select class="input" data-mem-vis="${m.id}" style="height:22px;font-size:11px;padding:0 5px;">
                      <option value="private" ${m.visibility==='private'?'selected':''}>私有</option>
                      <option value="public" ${m.visibility==='public'?'selected':''}>公开</option>
                    </select>
                    <button class="btn btn-sm btn-soft" style="margin-left:auto;height:23px;font-size:11.5px;" data-action="mem-pick-review" data-id="${m.id}">看评审</button>
                  </div>
                </div>
              `; }).join('') || '<div class="muted">当前筛选下暂无记忆条目。</div>'}
            </div>

            <div style="display:flex;flex-direction:column;gap:10px;">
              <!-- Promotion Reviews Ledger -->
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:6px;">
                <div class="section-title" style="font-size:13px;">晋升评审账${selMem?`（记忆 #${selMem.id}）`:''}</div>
                ${selMem && selMem.reviews.length ? selMem.reviews.map(rv => `
                  <div style="padding:8px;border:1px solid var(--border-subtle);border-radius:8px;background:#FAF9F6;font-size:12px;">
                    <div style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:4px;">
                      <span class="pill ${rv.verdict==='helped'?'pill-success':'pill-danger'} mono">${rv.verdict}</span>
                      <span class="pill pill-neutral">字段完整 ${rv.fieldsComplete?'✓':'✗'}</span>
                      <span class="pill pill-neutral">因果 ${rv.causalCheck?'✓':'✗'}</span>
                      <span class="pill ${rv.pollutionScan?'pill-danger':'pill-neutral'}">污染 ${rv.pollutionScan?'有':'无'}</span>
                    </div>
                    <div class="muted">${esc(rv.reviewer)} · ${esc(rv.note)}</div>
                  </div>
                `).join('') : '<div class="muted" style="font-size:12px;">该记忆暂无晋升评审记录。</div>'}
              </div>

              <!-- Quarantine by source_ref -->
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
                <div class="section-title" style="font-size:13px;">按来源检疫（撤回）</div>
                <div style="display:flex;gap:6px;">
                  <input class="input mono" id="memQuarInp" style="flex:1;height:28px;font-size:11.5px;" placeholder="输入 source_ref 如 run:8824" />
                  <button class="btn btn-sm btn-danger-soft" data-action="mem-quarantine">检疫</button>
                </div>
              </div>

              <!-- Decay Queue (List only, never auto-delete) -->
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:6px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <span class="section-title" style="font-size:13px;">衰减候选（只列不删）</span>
                  <span class="pill pill-neutral mono">近 ${state.memDecayDays} 天</span>
                </div>
                ${decayCands.map(c => `<div style="font-size:12px;padding:5px 0;border-top:1px solid var(--border-subtle);display:flex;justify-content:space-between;gap:6px;"><span class="truncate">#${c.id} ${esc(c.cue)}</span><span class="mono muted">衰减分 ${c.decayScore}</span></div>`).join('') || '<div class="muted" style="font-size:12px;">暂无候选。</div>'}
              </div>
            </div>
          </div>
        ` : `
          <!-- PROPOSALS TAB (exact Memory.tsx ProposalTab: Surfaces + Create Proposal + Probe + Shadow Replay + Signoff + Publish) -->
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <span class="pill pill-neutral mono">共 ${state.rsiProposals.length} 条自我演化提案</span>
            <div style="display:flex;gap:6px;">
              <button class="btn btn-sm" data-action="prop-toggle-surface">${state.propShowSurface?'收起可改面':'新建可改面'}</button>
              <button class="btn btn-sm btn-primary" data-action="prop-toggle-create">${state.propShowCreate?'收起提案表单':'+ 新建提案'}</button>
            </div>
          </div>

          ${state.propShowSurface ? `
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;border-color:var(--accent-border);">
              <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end;">
                <div class="field" style="width:170px;"><label class="field-label">surface 名称</label><input class="input mono" id="sfNameInp" placeholder="如 eval-prompts" /></div>
                <div class="field" style="flex:1;min-width:180px;"><label class="field-label">白名单路径前缀（逗号分隔）</label><input class="input mono" id="sfPathsInp" value="prompts/" /></div>
                <button class="btn btn-sm btn-primary" data-action="prop-create-surface">创建可改面</button>
              </div>
              <div class="muted" style="font-size:11px;">scripts/、plugins/、hooks/ 永久禁改；代码层（backend/、frontend/src/）提案一律拒绝。</div>
            </div>
          ` : ''}

          <!-- Existing Editable Surfaces Table -->
          <div class="card card-pad">
            <div class="section-title" style="font-size:13px;margin-bottom:6px;">已有可改面白名单（Editable Surfaces）</div>
            <div class="table-wrap"><table class="clean-table"><thead><tr><th>Surface</th><th>允许白名单路径前缀</th><th>操作</th></tr></thead><tbody>
              ${state.rsiSurfaces.map(sf => `<tr><td class="mono" style="font-weight:600;">${esc(sf.name)}</td><td class="mono muted">${sf.allowEdit.join(', ')}</td><td><button class="btn btn-sm btn-danger-soft" data-action="prop-del-surface" data-id="${sf.id}">删除</button></td></tr>`).join('')}
            </tbody></table></div>
          </div>

          ${state.propShowCreate ? `
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;border-color:var(--accent-border);">
              <div class="grid-3">
                <div class="field"><label class="field-label">提案标题</label><input class="input" id="prTitleInp" placeholder="描述要改进的提示或模板…" /></div>
                <div class="field"><label class="field-label">维度（INV⟂DOM）</label><select class="input" id="prDimSel"><option value="invariant">不变量类</option><option value="domain">领域类</option></select></div>
                <div class="field"><label class="field-label">可改面</label><select class="input" id="prSfSel">${state.rsiSurfaces.map(s=>`<option value="${s.name}">${s.name}</option>`).join('')}</select></div>
                <div class="field"><label class="field-label">目标路径（须在白名单内）</label><input class="input mono" id="prTargetInp" placeholder="prompts/agents/architect.md" /></div>
                <div class="field"><label class="field-label">budget_steps (≤50)</label><input class="input mono" id="prStepsInp" type="number" value="10" /></div>
                <div class="field"><label class="field-label">budget_tokens (≤200000)</label><input class="input mono" id="prTokInp" type="number" value="20000" /></div>
              </div>
              <div style="display:flex;justify-content:flex-end;gap:6px;"><button class="btn btn-sm" data-action="prop-toggle-create">取消</button><button class="btn btn-sm btn-primary" data-action="prop-create-submit">创建提案</button></div>
            </div>
          ` : ''}

          <!-- Proposal Cards with Probe / Shadow Replay (Golden Set) / Domain Signoff / Human Publish -->
          <div style="display:flex;flex-direction:column;gap:10px;">
            ${state.rsiProposals.map(p => `
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  <strong style="font-size:13.5px;">${esc(p.title)}</strong>
                  <span class="pill ${propTone[p.status]||'pill-neutral'} mono">${p.status}</span>
                  <span class="pill pill-ai">${p.dimension==='domain'?'领域类':'不变量类'}</span>
                  <span class="pill pill-neutral mono">${p.surfaceName} · ${p.target}</span>
                  <span class="pill pill-neutral mono">预算 ${p.used.steps}/${p.budget.steps} 步 · ${p.used.tokens}/${p.budget.tokens} tok</span>
                </div>
                ${p.status==='generated' ? `
                  <div style="padding-top:6px;border-top:1px solid var(--border-subtle);display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                    <span class="muted" style="font-size:12px;">探针录入：</span>
                    <input class="input mono" id="probeSteps-${p.id}" style="width:76px;height:26px;font-size:11.5px;" value="4" title="steps" />
                    <input class="input mono" id="probeTok-${p.id}" style="width:96px;height:26px;font-size:11.5px;" value="6400" title="tokens" />
                    <button class="btn btn-sm btn-soft" data-action="prop-record-probe" data-id="${p.id}">记录探针（弱证据）</button>
                  </div>
                ` : ''}
                ${(p.status==='probed' || p.status==='generated') ? `
                  <div style="padding-top:6px;border-top:1px solid var(--border-subtle);display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                    <span class="muted" style="font-size:12px;">影子重放：</span>
                    <input class="input" id="shJudge-${p.id}" style="width:135px;height:26px;font-size:11.5px;" value="claude-4-sonnet" placeholder="异厂系 judge" />
                    <select class="input" id="shGolden-${p.id}" style="height:26px;font-size:11.5px;">
                      ${state.ftEvalSets.filter(e=>e.frozen).map(e=>`<option value="${e.id}">金标集：${esc(e.name)} (${e.cases}例 · 平台校验)</option>`).join('')}
                      <option value="">不引用（自报 self_declared）</option>
                    </select>
                    <input class="input mono" id="shPass-${p.id}" style="width:68px;height:26px;font-size:11.5px;" value="0.94" title="pass_rate" />
                    <input class="input mono" id="shBase-${p.id}" style="width:68px;height:26px;font-size:11.5px;" value="0.88" title="baseline" />
                    <button class="btn btn-sm btn-primary" data-action="prop-record-shadow" data-id="${p.id}">记录影子重放</button>
                  </div>
                ` : ''}
                ${p.status==='awaiting_approval' ? `
                  <div style="padding-top:6px;border-top:1px solid var(--border-subtle);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                    <div style="font-size:12px;">
                      ${p.dimension==='domain' ? `<span style="color:var(--warning);">领域类提案需域成员会签（当前 ${(p.domainSignoffs||[]).length} 人：${(p.domainSignoffs||[]).join('、')||'无'}）</span> <button class="btn btn-sm" data-action="prop-signoff" data-id="${p.id}">我会签</button>` : '<span class="muted">已过影子门禁（platform_validated），等待管理员人批发布。</span>'}
                    </div>
                    <button class="btn btn-sm btn-primary" data-action="prop-publish" data-id="${p.id}">${state.propConfirmPublishId===p.id?'确认发布（人批）':'人批发布'}</button>
                  </div>
                ` : ''}
                ${p.status==='published' ? `<div class="muted" style="font-size:11.5px;">✓ 已发布（实际应用仍走既有 Apply 门禁）。</div>` : ''}
              </div>
            `).join('')}
          </div>
        `}
      </div>
    `;
  }

  // FULL 5173 PARITY + INTERNAL DECISION ORCHESTRATOR AGENT (Auto-Selecting Among Multiple Decision Models)
  function renderDecisionModels(compact) {
    const bindingsDef = [{ k:'route',l:'路由决策' },{ k:'chat_triage',l:'对话分诊' },{ k:'simple_task',l:'简单任务' }];
    const orch = state.decisionOrchestrator;
    const sim = orch.simResult;
    return `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <!-- Internal Built-in Decision Orchestrator Agent Card (Compact by Default, Expandable Spec) -->
        <div class="card card-pad" style="border-left:3px solid var(--ai-accent);display:flex;flex-direction:column;gap:10px;background:#FCFCFA;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
              <strong style="font-size:14px;">🤖 ${esc(orch.name)}</strong>
              <span class="pill pill-ai">系统内置 · 自动选模</span>
              <span class="pill ${orch.enabled?'pill-success':'pill-neutral'}">${orch.enabled?'已开启':'已暂停'}</span>
              <span class="pill pill-neutral mono">超时 ${orch.timeoutMs}ms</span>
            </div>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
              <button class="switch ${orch.enabled?'on':''}" data-action="dm-orch-toggle" title="开启/关闭内部自动选模 Agent"></button>
              <button class="btn btn-sm" data-action="dm-orch-toggle-edit">${orch.editOpen?'收起规约':'⚙ 编辑规约'}</button>
              <button class="btn btn-sm btn-soft" data-action="open-subpage" data-subpage="agent-detail" data-id="${orch.agentId}">内置 Agent 详情 →</button>
            </div>
          </div>

          ${orch.editOpen ? `
            <div style="display:flex;flex-direction:column;gap:8px;padding:10px 12px;border-radius:8px;background:#FFFFFF;border:1px solid var(--border-subtle);">
              <div class="field">
                <label class="field-label">内部调度 Agent 职责与选模规约</label>
                <textarea class="textarea" id="dmOrchPurpose" style="min-height:60px;font-size:12px;">${esc(orch.purpose)}</textarea>
              </div>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <select class="input" id="dmOrchStrat" style="height:28px;font-size:12px;flex:1;min-width:150px;">
                  <option value="capability_first" ${orch.strategy==='capability_first'?'selected':''}>策略：职责语义优先 → 低置信级联云端</option>
                  <option value="latency_first" ${orch.strategy==='latency_first'?'selected':''}>策略：超低延迟优先（≤100ms）</option>
                  <option value="cost_first" ${orch.strategy==='cost_first'?'selected':''}>策略：零成本本地优先</option>
                </select>
                <button class="btn btn-sm btn-primary" data-action="dm-orch-save">保存规约</button>
              </div>
            </div>
          ` : ''}

          <!-- Compact Live Auto-Selection Sandbox -->
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <span class="muted" style="font-size:12px;white-space:nowrap;">⚡ 演练：</span>
            ${[
              ['路由派发','把 WS-104 分派给当前最合适的 Agent 执行隔离回归'],
              ['文本润色','润色一下这句话：接口已经上线可以验收了'],
              ['高危门禁','高风险生产库迁移 209 需做复杂风险门禁裁决']
            ].map(([lb,ex]) => `<button class="btn btn-sm" style="height:24px;font-size:11px;" data-action="dm-orch-preset" data-val="${esc(ex)}">${lb}</button>`).join('')}
            <input class="input" id="dmOrchSimInp" style="flex:1;min-width:180px;height:28px;font-size:12px;" value="${esc(orch.simInput)}" placeholder="输入测试请求验证自动选模…" />
            <button class="btn btn-sm btn-primary" data-action="dm-orch-sim">自动选模</button>
          </div>
          ${sim ? `
            <div style="padding:7px 10px;border-radius:8px;background:var(--accent-soft);border:1px solid var(--accent-border);font-size:12px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <span>命中 <strong class="mono">${esc(sim.modelName)}</strong> <span class="pill pill-accent mono">${sim.intent}</span> <span class="secondary line-clamp-1" style="display:inline;" title="${esc(sim.reason)}">· ${esc(sim.reason)}</span></span>
              <span class="pill pill-success mono" style="flex-shrink:0;">置信 ${sim.confidence} · ${sim.latency}</span>
            </div>
          ` : ''}
        </div>

        <!-- Inline Model Registration Bar (with Capability Purpose Description!) -->
        <div class="card card-pad" style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end;">
          <div class="field" style="flex:1;min-width:130px;"><label class="field-label">模型名称</label><input class="input" id="dmRegName" placeholder="如 qwen3-4b-guard"/></div>
          <div class="field" style="width:90px;"><label class="field-label">轨道</label><select class="input" id="dmRegTrack"><option value="local">local</option><option value="cloud">cloud</option></select></div>
          <div class="field" style="width:120px;"><label class="field-label">类型/量化</label><input class="input mono" id="dmRegKind" placeholder="Q4_K_M"/></div>
          <div class="field" style="flex:1;min-width:150px;"><label class="field-label">调用地址 (base_url)</label><input class="input mono" id="dmRegUrl" placeholder="http://llm-pool:8080/v1"/></div>
          <div class="field" style="flex:1.2;min-width:160px;"><label class="field-label">职责说明（1 句话）</label><input class="input" id="dmRegPurpose" placeholder="例：越权与安全风险判定"/></div>
          <button class="btn btn-primary" data-action="dm-register">+ 登记模型</button>
        </div>

        <!-- Full Model Catalog Table (Single-Line Clamped Cells!) -->
        <div class="card table-wrap">
          <table class="clean-table">
            <thead><tr><th>模型 / 轨道</th><th>职责说明</th><th>健康态 / 延迟</th><th>用途绑定</th><th>置信阈值 · 统计</th><th>操作</th></tr></thead>
            <tbody>
              ${state.decisionModels.map(m => `
                <tr>
                  <td><strong class="mono">${esc(m.name)}</strong><div><span class="pill pill-neutral mono" style="font-size:10.5px;">${m.track}</span> <span class="muted" style="font-size:11px;">${esc(m.domain)}</span></div></td>
                  <td><span class="cell-clamp secondary" style="font-size:12px;" title="${esc(m.purpose || '')}">${esc(m.purpose || '未填写')}</span><div class="mono muted line-clamp-1" style="font-size:10.5px;max-width:240px;" title="${esc(m.baseUrl||'')}">${esc(m.baseUrl||'—')}</div></td>
                  <td><span class="pill ${m.health==='healthy'?'pill-success':m.health==='unprobed'?'pill-warning':'pill-danger'}">${m.health==='unprobed'?'未探测':m.health}</span><div class="mono muted" style="font-size:11px;">探 ${m.probeMs!=null?m.probeMs+'ms':'—'} · P95 ${m.p95Ms!=null?m.p95Ms+'ms':'未测'}</div></td>
                  <td>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;min-width:190px;">
                      ${bindingsDef.map(b => `<label style="display:inline-flex;align-items:center;gap:3px;font-size:11.5px;cursor:pointer;white-space:nowrap;"><input type="checkbox" ${m.bindings.includes(b.k)?'checked':''} data-action="dm-toggle-bind" data-id="${m.id}" data-val="${b.k}"/>${b.l}</label>`).join('')}
                    </div>
                  </td>
                  <td>
                    <div style="display:flex;gap:4px;align-items:center;">
                      <input class="input mono" id="dmThr-${m.id}" type="number" min="0" max="1" step="0.05" value="${m.threshold}" style="width:66px;height:26px;font-size:11.5px;"/>
                      <button class="btn btn-sm" data-action="dm-save-thr" data-id="${m.id}">保存</button>
                    </div>
                    <div class="mono muted" style="font-size:10.5px;">escalated ${m.escalated} · fallback ${m.fallback}</div>
                  </td>
                  <td><button class="btn btn-sm btn-soft" data-action="dm-reprobe" data-id="${m.id}">重探</button></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>

        <!-- Model Version History Cards (Promote / Rollback) -->
        <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:10px;':''}">
          ${state.decisionModels.filter(m => m.versions.length).map(m => `
            <div class="card card-pad">
              <div class="section-header" style="margin-bottom:8px;"><span class="section-title">${esc(m.name)} · 版本历史</span><span class="pill pill-neutral">${m.versions.length} 版</span></div>
              ${m.versions.map(v => `
                <div class="action-row" style="padding:8px 0;">
                  <div>
                    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;"><strong class="mono" style="font-size:12.5px;">${esc(v.name)}</strong><span class="pill ${v.state==='production'?'pill-success':v.state==='candidate'?'pill-accent':'pill-neutral'}">${v.kind==='baseline'?'初始基线':v.state==='production'?'生产中':v.state==='candidate'?'候选':'历史版本'}</span></div>
                    <div class="muted mono" style="font-size:11px;">${v.batch?`批次 #${v.batch} · `:''}指纹 ${v.fp.slice(0,10)} · 准确 ${v.acc}% · ECE ${v.ece}</div>
                  </div>
                  ${v.state==='candidate'?`<button class="btn btn-sm btn-primary" data-action="dm-ver-act" data-id="${m.id}|${v.id}|promote">切为生产</button>`:v.state==='retired'?`<button class="btn btn-sm" data-action="dm-ver-act" data-id="${m.id}|${v.id}|rollback">回滚到此版</button>`:''}
                </div>
              `).join('')}
            </div>
          `).join('')}
        </div>
      </div>
    `;
  }

  // UPGRADED FINETUNE FACTORY (Base Model Selection + 3-Source Fusion: 功能 × 知识库 × 记忆 + Full 5173 Eval/Consent/Versions!)
  function renderFinetune(compact) {
    const rec = state.ftRecipe;
    const selBase = state.ftBaseModels.find(m => m.id === rec.baseModelId) || state.ftBaseModels[0];
    const capSamples = state.ftCapabilities.filter(c => rec.capIds.includes(c.id)).reduce((s, c) => s + c.samples, 0);
    const kbChoices = [
      ...state.kbSources.filter(s => s.status === 'indexed').map(s => ({ id: s.id, name: s.name, kind: '外部知识源', samples: 160, vis: s.visibility })),
      ...state.projects.map(p => ({ id: 'ms:' + p.id, name: `${p.name} · 记忆空间 (${p.memorySpace?.id || 'MS'})`, kind: '项目 1:1 记忆空间', samples: ((p.memorySpace?.entries.length||0)*35 + (p.memorySpace?.documents.length||0)*90), vis: p.memorySpace?.visibility || 'private' }))
    ];
    const kbSamples = kbChoices.filter(k => rec.kbIds.includes(k.id)).reduce((s, k) => s + k.samples, 0);
    const eligibleMems = state.rsiMemories.filter(m => m.status !== 'quarantined' && m.lifeStatus === 'active');
    const memSamples = eligibleMems.filter(m => rec.memIds.includes(m.id)).length * 85;
    const totalSamples = Math.max(1, capSamples + kbSamples + memSamples);
    const capPct = Math.round((capSamples / totalSamples) * 100);
    const kbPct = Math.round((kbSamples / totalSamples) * 100);
    const memPct = Math.max(0, 100 - capPct - kbPct);

    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <!-- Top Domain Policy + Hardware Preflight Bar -->
        <div class="card card-pad" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <strong style="font-size:13.5px;">训练所属域：</strong>
            <select class="input" style="height:28px;font-size:12px;"><option selected>core-engineering（我是域 Owner）</option><option>release-ops</option></select>
            <label style="display:inline-flex;align-items:center;gap:6px;font-size:12.5px;cursor:pointer;">
              <button class="switch ${state.ftDomainEnabled?'on':''}" data-action="ft-toggle-domain"></button>
              <span>域微调开关：<strong>${state.ftDomainEnabled?'已显式开启':'已关闭'}</strong></span>
            </label>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <span class="pill pill-success">硬件预检：GPU 24GB · LLaMA-Factory 可用</span>
            <button class="btn btn-sm" data-action="open-modal" data-modal="finetune-cmd">命令预览</button>
          </div>
        </div>

        <!-- 6 Sub-Tabs: New 3-Source Recipe Studio + All 5 Original 5173 Tabs -->
        <div class="underline-tabs" style="overflow-x:auto;white-space:nowrap;">
          ${[
            ['recipe','🎯 选择模型与三源配方'],
            ['batches',`微调批次与三指标门禁 (${state.ftBatches.length})`],
            ['consents','会话与记忆授权红线'],
            ['history','历史样例与人工金标'],
            ['evalsets',`冻结评测集 (${state.ftEvalSets.length})`],
            ['versions','决策模型版本切换']
          ].map(([k,l])=>`<button class="utab ${state.ftTab===k?'active':''}" data-action="ft-tab" data-val="${k}">${l}</button>`).join('')}
        </div>

        ${state.ftTab === 'recipe' ? `
          <div style="display:flex;flex-direction:column;gap:12px;">
            <!-- Step 1: Select Target Base Model & Training Method -->
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
              <div class="section-header" style="margin:0;">
                <span class="section-title">第一步 · 选择要微调的目标基座模型与训练方式</span>
                <span class="pill pill-ai mono">当前选定：${esc(selBase.name)} (${selBase.params})</span>
              </div>
              <div class="${compact?'':'grid-4'}" style="${compact?'display:flex;flex-direction:column;gap:8px;':''}">
                ${state.ftBaseModels.map(bm => `
                  <div class="card card-pad" style="padding:10px 12px;cursor:pointer;border-color:${bm.id===rec.baseModelId?'var(--accent)':'var(--border-default)'};background:${bm.id===rec.baseModelId?'var(--accent-soft)':'#FFFFFF'};" data-action="ft-pick-base" data-val="${bm.id}">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                      <strong class="mono" style="font-size:12.5px;">${esc(bm.name)}</strong>
                      <span class="pill pill-neutral mono" style="font-size:10.5px;">${bm.params}</span>
                    </div>
                    <div class="muted" style="font-size:11.5px;">${esc(bm.fit)}</div>
                    <div class="mono muted" style="font-size:10.5px;margin-top:4px;">显存 ${bm.vram} · → ${bm.dest}</div>
                  </div>
                `).join('')}
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end;padding-top:6px;border-top:1px solid var(--border-subtle);">
                <div class="field" style="flex:1;min-width:150px;"><label class="field-label">微调批次名称</label><input class="input mono" id="ftRecipeName" value="${esc(rec.taskName)}"/></div>
                <div class="field" style="width:130px;"><label class="field-label">微调方法</label><select class="input" id="ftRecipeMethod"><option value="lora" ${rec.method==='lora'?'selected':''}>LoRA (推荐)</option><option value="qlora" ${rec.method==='qlora'?'selected':''}>QLoRA 4-bit</option><option value="dpo" ${rec.method==='dpo'?'selected':''}>DPO 偏好对齐</option><option value="sft" ${rec.method==='sft'?'selected':''}>全量 SFT</option></select></div>
                <div class="field" style="width:90px;"><label class="field-label">LoRA Rank</label><input class="input mono" id="ftRecipeRank" type="number" value="${rec.rank}"/></div>
                <div class="field" style="width:85px;"><label class="field-label">Epochs</label><input class="input mono" id="ftRecipeEp" type="number" value="${rec.epochs}"/></div>
                <div class="field" style="width:165px;"><label class="field-label">产物注册去向</label><select class="input" id="ftRecipeDest"><option value="decision_model" ${rec.targetKind==='decision_model'?'selected':''}>决策模型候选版本</option><option value="agent_runtime" ${rec.targetKind==='agent_runtime'?'selected':''}>Agent 专属微调模型</option></select></div>
              </div>
            </div>

            <!-- Step 2: 3-Source Fusion (功能 + 知识库 + 记忆 — Crisp Compact Cards) -->
            <div class="${compact?'':'grid-3'}" style="${compact?'display:flex;flex-direction:column;gap:10px;':''}">
              <div class="card card-pad" style="display:flex;flex-direction:column;gap:7px;">
                <div class="section-header" style="margin:0;"><span class="section-title">① 功能与技能</span><span class="pill pill-accent mono">${rec.capIds.length} · ${capSamples}</span></div>
                ${state.ftCapabilities.map(c => `
                  <label style="display:flex;gap:7px;align-items:center;padding:6px 8px;border:1px solid var(--border-subtle);border-radius:8px;font-size:12px;cursor:pointer;background:${rec.capIds.includes(c.id)?'#FAF9F6':'#FFFFFF'};" title="${esc(c.desc)}">
                    <input type="checkbox" ${rec.capIds.includes(c.id)?'checked':''} data-action="ft-rec-toggle" data-val="cap|${c.id}"/>
                    <div style="min-width:0;flex:1;"><strong class="line-clamp-1">${esc(c.name)}</strong><div class="muted" style="font-size:11px;">${c.kind} · ${c.samples} 条</div></div>
                  </label>
                `).join('')}
              </div>

              <div class="card card-pad" style="display:flex;flex-direction:column;gap:7px;">
                <div class="section-header" style="margin:0;"><span class="section-title">② 知识库与空间</span><span class="pill pill-ai mono">${rec.kbIds.length} · ${kbSamples}</span></div>
                ${kbChoices.map(k => `
                  <label style="display:flex;gap:7px;align-items:center;padding:6px 8px;border:1px solid var(--border-subtle);border-radius:8px;font-size:12px;cursor:pointer;background:${rec.kbIds.includes(k.id)?'#FAF9F6':'#FFFFFF'};" title="${esc(k.name)}">
                    <input type="checkbox" ${rec.kbIds.includes(k.id)?'checked':''} data-action="ft-rec-toggle" data-val="kb|${k.id}"/>
                    <div style="min-width:0;flex:1;"><strong class="line-clamp-1">${esc(k.name)}</strong><div class="muted" style="font-size:11px;">${k.kind} · ${k.samples} 对</div></div>
                  </label>
                `).join('')}
              </div>

              <div class="card card-pad" style="display:flex;flex-direction:column;gap:7px;">
                <div class="section-header" style="margin:0;"><span class="section-title">③ RSI 记忆</span><span class="pill pill-success mono">${rec.memIds.length} · ${memSamples}</span></div>
                ${eligibleMems.map(m => `
                  <label style="display:flex;gap:7px;align-items:center;padding:6px 8px;border:1px solid var(--border-subtle);border-radius:8px;font-size:12px;cursor:pointer;background:${rec.memIds.includes(m.id)?'#FAF9F6':'#FFFFFF'};" title="${esc(m.cue)} · ${esc(m.lesson)}">
                    <input type="checkbox" ${rec.memIds.includes(m.id)?'checked':''} data-action="ft-rec-toggle" data-val="mem|${m.id}"/>
                    <div style="min-width:0;flex:1;"><strong class="line-clamp-1">${esc(m.cue)}</strong><div class="muted" style="font-size:11px;">${m.layer} · ${m.domain}</div></div>
                  </label>
                `).join('')}
              </div>
            </div>

            <!-- Step 3: Live Composition Bar + ACL Redline Preflight + Launch -->
            <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;background:#FAF9F6;">
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div>
                  <strong style="font-size:13px;">三源融合语料配比（总计 ${capSamples + kbSamples + memSamples} 条训练样本）</strong>
                  <div class="muted" style="font-size:11.5px;">功能轨迹 ${capPct}%（${capSamples}） · 知识库蒸馏 ${kbPct}%（${kbSamples}） · 记忆规则 ${memPct}%（${memSamples}）</div>
                </div>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                  <span class="pill pill-success">✓ 权限红线预检通过（零越权/零检疫污染）</span>
                  <button class="btn btn-primary" ${state.ftDomainEnabled?'':'disabled'} data-action="ft-launch-recipe">🚀 启动 ${esc(selBase.name)} 微调批次</button>
                </div>
              </div>
              <div style="height:10px;border-radius:999px;background:#E8E5DC;overflow:hidden;display:flex;">
                <div style="width:${capPct}%;background:var(--accent);" title="功能轨迹"></div>
                <div style="width:${kbPct}%;background:var(--ai-accent);" title="知识库蒸馏"></div>
                <div style="width:${memPct}%;background:var(--success);" title="记忆规则"></div>
              </div>
            </div>
          </div>
        ` : state.ftTab === 'batches' ? `
          <div class="card table-wrap">
            <table class="clean-table"><thead><tr><th>任务 / 目标基座模型</th><th>三源数据台账（功能 · 知识库 · 记忆）</th><th>引擎 / 方法</th><th>状态与操作</th><th>准确 / ECE / 一致率</th><th>生产门禁（BoolQ 64 + 冒烟 12）</th></tr></thead><tbody>
              ${state.ftBatches.map(b => `<tr>
                <td><strong>${esc(b.taskName)}</strong><div class="mono muted" style="font-size:11px;">基座：${esc(b.baseModel)}</div></td>
                <td class="mono" style="font-size:11.5px;">功能 ${b.caps||0} · 知识库 ${b.kb||0} · 记忆 ${b.memories} · 会话 ${b.sessions}<div class="muted">指纹 ${b.fp}</div></td>
                <td><span class="pill pill-neutral">${esc(b.method || b.engine)}</span> <span class="pill pill-success">预检✓</span></td>
                <td>
                  <span class="pill ${b.status==='evaluated'?'pill-success':'pill-accent'}">${b.status==='evaluated'?'已评测':b.status==='trained'?'待评测':'待启动'}</span>
                  <div style="margin-top:4px;">${b.status==='registered'?`<button class="btn btn-sm btn-soft" data-action="ft-run-batch" data-id="${b.id}">启动微调</button>`:b.status==='trained'?`<button class="btn btn-sm btn-primary" data-action="ft-eval-batch" data-id="${b.id}">运行三指标评测</button>`:`<button class="btn btn-sm" data-action="ft-eval-batch" data-id="${b.id}">重新评测</button>`}</div>
                </td>
                <td class="mono">${b.acc!=null?`${b.acc}%`:'—'} / <span style="color:${b.ece!=null&&b.ece<=0.05?'var(--success)':'var(--danger)'};">${b.ece??'—'}</span> / ${b.agree!=null?`${b.agree}%`:'—'}</td>
                <td><span class="pill ${b.verdict==='promote'?'pill-success':'pill-warning'}">${b.verdict==='promote'?'门禁通过':'待判定'}</span><div class="cell-clamp muted" style="font-size:11px;margin-top:3px;" title="${esc(b.reason)}">${esc(b.reason)}</div>${b.verdict==='promote'?`<button class="btn btn-sm btn-soft" style="margin-top:4px;" data-action="ft-reg-candidate" data-id="${b.id}">登记候选</button>`:''}</td>
              </tr>`).join('')}
            </tbody></table>
          </div>
        ` : state.ftTab === 'consents' ? `
          <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:12px;':''}">
            <div class="card card-pad">
              <div class="section-title" style="margin-bottom:6px;">会话训练授权（默认关闭 · 逐条授权）</div>
              ${state.ftSources.conversations.map(s=>`<label class="action-row" style="padding-inline:0;cursor:pointer;"><span><input type="checkbox" ${s.allowed?'checked':''} ${state.ftDomainEnabled?'':'disabled'} data-action="ft-toggle-src" data-id="conv|${s.id}"/> <strong>${esc(s.title)}</strong><div class="muted" style="font-size:11.5px;margin-left:18px;">${esc(s.agent)} · ${s.turns} 轮次 · ${s.labels} 条人工标签</div></span></label>`).join('')}
            </div>
            <div class="card card-pad">
              <div class="section-title" style="margin-bottom:6px;">记忆训练授权（仅附加至已授权会话）</div>
              ${state.ftSources.memories.map(m=>`<label class="action-row" style="padding-inline:0;cursor:pointer;"><span><input type="checkbox" ${m.allowed?'checked':''} ${state.ftDomainEnabled?'':'disabled'} data-action="ft-toggle-src" data-id="mem|${m.id}"/> <strong>${esc(m.key)}</strong><div class="muted" style="font-size:11.5px;margin-left:18px;">${esc(m.agent)} · ${m.kind}</div></span></label>`).join('')}
            </div>
          </div>
        ` : state.ftTab === 'history' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-header" style="margin:0;"><span class="section-title">从本域历史运行挑选样例并标注人工金标</span><button class="btn btn-sm btn-primary" data-action="open-subpage" data-subpage="finetune-label">进入全屏标注台 →</button></div>
            ${state.labelSamples.map(s=>`<div class="action-row" style="padding-inline:0;"><div><span class="mono muted">${s.id}</span> · <strong>「${esc(s.text)}」</strong></div><div style="display:flex;gap:4px;">${['direct_answer','workspace_action','scene_invocation'].map(lb=>`<button class="btn btn-sm ${s.label===lb?'btn-primary':''}" data-action="set-sample-label" data-id="${s.id}" data-val="${lb}">${lb}</button>`).join('')}</div></div>`).join('')}
          </div>
        ` : state.ftTab === 'evalsets' ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-title">我的补充冻结评测集（仅本人可见 · 创建即冻结不可编辑）</div>
            <div style="display:flex;gap:12px;flex-wrap:wrap;">${state.ftEvalSets.map(es=>`<label style="display:inline-flex;align-items:center;gap:6px;font-size:12.5px;"><input type="checkbox" ${es.selected?'checked':''} data-action="ft-toggle-es" data-id="${es.id}"/>${esc(es.name)} · ${es.cases} 条</label>`).join('')}</div>
            <div class="field"><label class="field-label">新建冻结集名称 + JSON 样例</label><input class="input" id="ftEsName" placeholder="评测集名称（如 群派单边界集 v2）"/></div>
            <textarea class="textarea mono" style="font-size:11.5px;">[{"id":"case-1","prompt":"帮我把 WS-104 分给发布交付团队","options":{"workspace_action":"工作区操作","direct_answer":"直接问答"},"expected":"workspace_action"}]</textarea>
            <div style="display:flex;justify-content:flex-end;"><button class="btn btn-primary btn-sm" data-action="ft-create-es">创建并冻结</button></div>
          </div>
        ` : `
          <div class="card card-pad">
            <div class="section-title" style="margin-bottom:8px;">决策模型生产版本切换与一键回滚</div>
            ${state.decisionModels[0].versions.map(v=>`<div class="action-row" style="padding-inline:0;"><div><strong class="mono">${v.name}</strong> <span class="pill ${v.state==='production'?'pill-success':'pill-neutral'}">${v.state}</span><div class="muted mono" style="font-size:11px;">准确 ${v.acc}% · ECE ${v.ece}</div></div>${v.state==='candidate'?`<button class="btn btn-sm btn-primary" data-action="dm-ver-act" data-id="dm-1|${v.id}|promote">切为生产</button>`:v.state==='retired'?`<button class="btn btn-sm" data-action="dm-ver-act" data-id="dm-1|${v.id}|rollback">回滚到此版</button>`:''}</div>`).join('')}
          </div>
        `}
      </div>
    `;
  }

  // FULL 5173 PARITY APPROVALS PAGE (Search + Status Dropdown + Respond Detail Modal)
  function renderApprovals() {
    const q = state.approvalSearch.trim().toLowerCase();
    const list = state.approvals.filter(a => (state.approvalFilter === 'all' || a.status === state.approvalFilter) && (!q || a.title.toLowerCase().includes(q) || a.id.toLowerCase().includes(q) || a.requester.toLowerCase().includes(q)));
    return `<div style="display:flex;flex-direction:column;gap:12px;">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        <select class="input" id="aprFilterSel" style="height:32px;"><option value="pending" ${state.approvalFilter==='pending'?'selected':''}>待处理 (${pendingApprovalCount()})</option><option value="all" ${state.approvalFilter==='all'?'selected':''}>全部状态</option><option value="approved" ${state.approvalFilter==='approved'?'selected':''}>已批准</option><option value="rejected" ${state.approvalFilter==='rejected'?'selected':''}>已拒绝</option></select>
        <input class="input" id="aprSearchInp" style="flex:1;max-width:300px;" value="${esc(state.approvalSearch)}" placeholder="搜索 Agent、任务或编号…"/>
        <span class="pill pill-neutral">${list.length} 条请求</span>
      </div>
      ${list.map(a=>`<div class="card card-pad" style="border-left:3px solid ${a.status==='pending'?'var(--warning)':a.status==='approved'?'var(--success)':'var(--danger)'};"><div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;"><div style="flex:1;min-width:220px;"><div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:4px;"><span class="mono muted">${a.id}</span><span class="pill ${a.status==='pending'?'pill-warning':a.status==='approved'?'pill-success':'pill-danger'}">${a.status==='pending'?'待审批':a.status==='approved'?'已批准':'已拒绝'}</span><span class="pill pill-neutral">${a.risk}</span></div><strong class="line-clamp-1" title="${esc(a.title)}">${esc(a.title)}</strong><div class="secondary line-clamp-1" style="font-size:12px;margin:3px 0;" title="${esc(a.summary)}">${esc(a.summary)}</div>${a.reason?`<div class="muted line-clamp-1" style="font-size:11.5px;">意见：${esc(a.reason)}</div>`:''}</div><div style="display:flex;gap:6px;align-self:center;"><button class="btn btn-sm" data-action="open-modal" data-modal="approval-detail" data-id="${a.id}">查看表单详情</button>${a.status==='pending'?`<button class="btn btn-sm btn-primary" data-action="approve-item" data-id="${a.id}">批准</button><button class="btn btn-sm btn-danger-soft" data-action="open-modal" data-modal="reject-approval" data-id="${a.id}">拒绝</button>`:''}</div></div></div>`).join('') || '<div class="card card-pad muted" style="text-align:center;">当前筛选下暂无审批请求</div>'}
    </div>`;
  }

  // RESTORED INDEPENDENT USER MANAGEMENT PAGE (UserManagement.tsx Full Parity!)
  function renderUsersPage(compact) {
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <span class="pill pill-neutral mono">${state.users.length} 个平台用户（含显式 6 项权限、归属项目与启停状态）</span>
          <button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="new-user">${ICONS.plus} 新增用户</button>
        </div>
        <div class="${compact ? '' : 'card table-wrap'}">
          ${compact ? state.users.map(u=>`<div class="card card-pad" style="margin-bottom:8px;"><div style="display:flex;justify-content:space-between;align-items:center;"><strong>${esc(u.name)} <span class="mono muted">(${u.id})</span></strong><div style="display:flex;gap:4px;"><span class="pill ${u.active!==false?'pill-success':'pill-neutral'}">${u.active!==false?'已启用':'已禁用'}</span><span class="pill ${u.role==='admin'?'pill-accent':'pill-neutral'}">${u.role==='admin'?'管理员':'普通用户'}</span></div></div><div class="muted" style="font-size:12px;margin:4px 0;">${u.email} · 项目 ${u.projects.length} 个 · 权限 ${u.perms.length} 项</div><div style="display:flex;gap:6px;"><button class="btn btn-sm" data-action="open-modal" data-modal="edit-user" data-id="${u.id}">编辑项目与权限</button>${u.id!=='admin'?`<button class="btn btn-sm" data-action="toggle-user-active" data-id="${u.id}">${u.active!==false?'禁用':'启用'}</button>`:''}</div></div>`).join('')
          : `<table class="clean-table"><thead><tr><th>用户 ID / 名称</th><th>邮箱（工作区邀请）</th><th>角色</th><th>状态</th><th>归属项目</th><th>显式权限</th><th>操作</th></tr></thead><tbody>
            ${state.users.map(u => `<tr>
              <td><strong>${esc(u.name)}</strong> <span class="mono muted">${u.id}</span></td>
              <td class="mono muted">${esc(u.email)}</td>
              <td><span class="pill ${u.role==='admin'?'pill-accent':'pill-neutral'}">${u.role==='admin'?'管理员':'普通用户'}</span></td>
              <td><span class="pill ${u.active!==false?'pill-success':'pill-neutral'}">${u.active!==false?'已启用':'已禁用'}</span></td>
              <td style="font-size:12px;">${u.projects.length ? u.projects.join('、') : '<span class="muted">未分配</span>'}</td>
              <td style="font-size:11.5px;">${u.role==='admin'?'<span class="pill pill-success">全权限豁免</span>':u.perms.map(pk=>`<span class="pill pill-neutral mono" style="margin:1px;">${pk}</span>`).join('')}</td>
              <td><div style="display:flex;gap:4px;flex-wrap:wrap;"><button class="btn btn-sm" data-action="open-modal" data-modal="edit-user" data-id="${u.id}">编辑</button>${u.id!=='admin'?`<button class="btn btn-sm" data-action="toggle-user-active" data-id="${u.id}">${u.active!==false?'禁用':'启用'}</button><button class="btn btn-sm btn-danger-soft" data-action="open-modal" data-modal="confirm-delete" data-payload="删除用户 ${u.name}">删除</button>`:''}</div></td>
            </tr>`).join('')}
          </tbody></table>`}
        </div>
      </div>
    `;
  }

  // FULL 5173 PARITY AUDIT LOG (3 Stat Cards + Action/Days Filters + Color Badges + Diff Drawer)
  function renderAuditPage() {
    const filtered = state.audits.filter(au => !state.auditActionFilter || au.action === state.auditActionFilter);
    const dangerCnt = state.audits.filter(a => a.action.includes('delete') || a.action === 'workflow:stop').length;
    return `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div class="grid-3">
          <div class="kpi-card" style="border-top:3px solid var(--accent);"><div class="kpi-label">总操作数（近 ${state.auditDaysFilter} 天）</div><div class="kpi-value" style="color:var(--accent);">${state.audits.length}</div></div>
          <div class="kpi-card" style="border-top:3px solid var(--success);"><div class="kpi-label">今日操作</div><div class="kpi-value" style="color:var(--success);">${state.audits.filter(a=>a.time.startsWith('2026-12-03')).length}</div></div>
          <div class="kpi-card" style="border-top:3px solid var(--danger);"><div class="kpi-label">危险操作</div><div class="kpi-value" style="color:var(--danger);">${dangerCnt}</div></div>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <select class="input" id="auditActSel" style="height:30px;font-size:12px;">
            <option value="">全部操作类型</option>
            <option value="user:create" ${state.auditActionFilter==='user:create'?'selected':''}>创建用户</option>
            <option value="permission:grant" ${state.auditActionFilter==='permission:grant'?'selected':''}>授予权限</option>
            <option value="project:write" ${state.auditActionFilter==='project:write'?'selected':''}>修改配置</option>
            <option value="workflow:stop" ${state.auditActionFilter==='workflow:stop'?'selected':''}>停止流程</option>
          </select>
          <select class="input" id="auditDaysSel" style="height:30px;font-size:12px;">
            <option value="1" ${state.auditDaysFilter==='1'?'selected':''}>今天</option>
            <option value="7" ${state.auditDaysFilter==='7'?'selected':''}>最近 7 天</option>
            <option value="30" ${state.auditDaysFilter==='30'?'selected':''}>最近 30 天</option>
            <option value="90" ${state.auditDaysFilter==='90'?'selected':''}>最近 90 天</option>
          </select>
          <span class="pill pill-neutral mono">${filtered.length} 条记录</span>
        </div>
        <div class="card table-wrap"><table class="clean-table"><thead><tr><th>时间</th><th>用户</th><th>操作</th><th>目标</th><th>详情</th><th>结果 / 载荷</th></tr></thead><tbody>
          ${filtered.map(au=>`<tr>
            <td class="mono muted">${au.time}</td>
            <td style="font-weight:500;">${esc(au.actor)}</td>
            <td><span class="pill ${au.action.includes('delete')||au.action==='workflow:stop'?'pill-danger':au.action.includes('permission')?'pill-warning':'pill-accent'}">${esc(au.actionLabel)}</span></td>
            <td class="mono">${esc(au.resource)}</td>
            <td><span class="cell-clamp secondary" style="font-size:12px;" title="${esc(au.detail)}">${esc(au.detail)}</span></td>
            <td><span class="status-dot dot-success" style="margin-right:6px;"></span><button class="btn btn-sm" data-action="open-drawer" data-drawer="audit-diff" data-id="${au.id}">Diff ▸</button></td>
          </tr>`).join('')}
        </tbody></table></div>
      </div>
    `;
  }

  // FULL 5173 PARITY SECURITY PAGE (Task Prefix + Token Soft/Hard + Gates + I/O Filter + Audit Toggle + Distributed Invariants)
  function renderSecurityPage(compact) {
    const sc = state.securityConfig;
    return `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <div class="muted" style="font-size:12.5px;">全局默认安全配置。每个新创建的实体自动填充默认值，可在实体编辑页单独调整；实际限制取最严值。</div>
        <div class="${compact?'':'grid-2'}" style="${compact?'display:flex;flex-direction:column;gap:12px;':''}">
          <!-- 1. Task Identifier Prefix -->
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-title">任务编号前缀（全局部署级）</div>
            <div class="muted" style="font-size:12px;">任务显示为「前缀-编号」。修改后立即同步全站任务显示（如改为 TASK-104），数字编号不变。</div>
            <div style="display:flex;gap:8px;align-items:flex-end;">
              <div class="field" style="flex:1;"><label class="field-label">任务编号前缀（A–Z / 0–9，≤10 位）</label><input class="input mono" id="secPrefixInp" value="${esc(sc.taskPrefix)}" maxlength="10"/></div>
              <button class="btn btn-primary" data-action="save-task-prefix">保存前缀</button>
            </div>
          </div>

          <!-- 2. Token Soft/Hard Limit Defaults -->
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-title">Token 限制默认值</div>
            <div class="grid-2">
              <div class="field"><label class="field-label">软限制（触发警告不中断）</label><input class="input mono" id="secSoftInp" type="number" value="${sc.tokenSoft}"/></div>
              <div class="field"><label class="field-label">硬限制（完成后阻断后续）</label><input class="input mono" id="secHardInp" type="number" value="${sc.tokenHard}"/></div>
            </div>
            <div style="padding:7px 10px;background:var(--bg-canvas);border-radius:7px;font-size:11.5px;color:var(--text-secondary);">⚠ 层级规则：实际限制 = <span class="mono">min(项目, Agent, 工作流, 工具)</span>，取最严值。</div>
          </div>

          <!-- 3. Security Gate Defaults + Audit Toggle -->
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:10px;">
            <div class="section-title">安全闸门与审计默认配置</div>
            <div class="field"><label class="field-label">前置校验规则（gate_pre_check）</label><input class="input" id="secPreInp" value="${esc(sc.gatePre)}"/></div>
            <div class="field"><label class="field-label">后置校验规则（gate_post_check）</label><input class="input" id="secPostInp" value="${esc(sc.gatePost)}"/></div>
            <div class="field"><label class="field-label">I/O 过滤等级</label><select class="input" id="secIoSel"><option value="none" ${sc.ioFilter==='none'?'selected':''}>不过滤</option><option value="sanitize" ${sc.ioFilter==='sanitize'?'selected':''}>基础过滤</option><option value="strict" ${sc.ioFilter==='strict'?'selected':''}>严格过滤</option></select></div>
            <label style="display:flex;align-items:center;gap:8px;font-size:12.5px;cursor:pointer;"><input type="checkbox" id="secAuditChk" ${sc.auditEnabled?'checked':''}/> 启用审计日志（所有 CRUD 自动记录）</label>
            <div style="display:flex;justify-content:flex-end;"><button class="btn btn-primary" data-action="save-sec-config">保存安全配置</button></div>
          </div>

          <!-- 4. Distributed Security Invariants -->
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;">
            <div class="section-title">分布式身份与撤权一致性</div>
            <div class="action-row" style="padding-inline:0;"><span>无状态服务端会话</span><span class="pill pill-success">共享 MySQL + Redis 撤权广播</span></div>
            <div class="action-row" style="padding-inline:0;"><span>口令与登录节流</span><span class="pill pill-accent">argon2id · 5 败/15min 共享库</span></div>
            <div class="action-row" style="padding-inline:0;"><span>并发写入保护</span><span class="pill pill-info">乐观锁 revision / ETag + 幂等键</span></div>
            <button class="btn btn-sm" style="align-self:flex-start;margin-top:4px;" data-action="open-drawer" data-drawer="user-center">管理我的 PAT 令牌 →</button>
          </div>
        </div>
      </div>
    `;
  }

  // ══════════════════════════════════════════════════════════════════════════
  // WORKSPACE BLOCK (Exact 4 explicit buttons from App.tsx: 新建 / 邀请 / 成员 / 设置)
  // ══════════════════════════════════════════════════════════════════════════
  function renderWorkspaceCard(collapsed) {
    if (collapsed) {
      return `<div style="padding:8px 6px;border-bottom:1px solid var(--border-subtle);display:flex;flex-direction:column;gap:4px;align-items:center;">
        <button class="btn btn-icon btn-ghost" data-action="open-popover" data-pop="workspace-switcher" title="切换工作区"><span class="logo-mark" style="width:22px;height:22px;font-size:11px;">AF</span></button>
        <button class="btn btn-icon btn-ghost" data-action="open-modal" data-modal="ws-members" title="工作区成员">${ICONS.teams}</button>
      </div>`;
    }
    return `
      <div style="padding:10px 10px 8px;border-bottom:1px solid var(--border-subtle);display:flex;flex-direction:column;gap:6px;">
        <div style="display:flex;align-items:center;justify-content:space-between;padding:0 2px;">
          <span style="font-size:10.5px;font-weight:700;color:var(--text-muted);display:flex;align-items:center;gap:5px;">当前工作区 <span class="status-dot dot-danger" title="其他工作区有未读通知"></span></span>
          <button class="btn btn-icon btn-ghost" style="width:24px;height:24px;" data-action="toggle-sidebar" title="折叠侧栏">${ICONS.panel}</button>
        </div>
        <select class="input" id="wsSelect" style="height:31px;font-size:12.5px;font-weight:600;">
          ${state.workspaces.map(w => `<option value="${w.slug}" ${w.slug===state.workspace?'selected':''}>${w.name} (${w.prefix})</option>`).join('')}
        </select>
        <!-- Exact 4 explicit buttons restored from App.tsx! -->
        <div style="display:grid;grid-template-columns:1fr auto auto auto;gap:4px;">
          <button class="btn btn-sm" style="height:26px;font-size:11.5px;padding:0 6px;" data-action="open-modal" data-modal="ws-create">${ICONS.plus} 新建</button>
          <button class="btn btn-sm btn-icon" style="width:26px;height:26px;" data-action="open-modal" data-modal="ws-invite" title="查看工作区邀请">${ICONS.mail}</button>
          <button class="btn btn-sm btn-icon" style="width:26px;height:26px;color:var(--accent);background:var(--accent-soft);border-color:var(--accent-border);" data-action="open-modal" data-modal="ws-members" title="工作区成员管理">${ICONS.teams}</button>
          <button class="btn btn-sm btn-icon" style="width:26px;height:26px;" data-action="open-modal" data-modal="ws-settings" title="工作区设置">${ICONS.settings}</button>
        </div>
      </div>
    `;
  }

  // ── 3 PLATFORM SHELLS ──
  function renderWebShell() {
    const isFlush = state.page === 'chat' && !state.subpage;
    return `
      <div class="web-shell">
        <aside class="web-sidebar ${state.sidebarCollapsed?'collapsed':''}">
          ${renderWorkspaceCard(state.sidebarCollapsed)}
          ${state.sidebarCollapsed ? '' : `<button class="sidebar-search" data-action="open-cmd"><span style="display:flex;align-items:center;gap:6px;">${ICONS.search} 搜索页面/任务…</span><span class="kbd">⌘K</span></button>`}
          <nav class="nav-scroll">
            ${NAV_GROUPS.map(g => `<div class="nav-group">${state.sidebarCollapsed?'':`<div class="nav-group-title">${g.title}</div>`}${g.items.map(it=>{
              const cnt = it.badgeKey ? getBadgeCount(it.badgeKey) : 0;
              return `<button class="nav-item ${state.page===it.id?'active':''}" data-action="go" data-page="${it.id}" title="${it.label}">${ICONS[it.icon]}${state.sidebarCollapsed?'':`<span class="truncate">${it.label}</span>`}${!state.sidebarCollapsed && cnt>0?`<span class="nav-right"><span class="badge-count ${it.id==='inbox'?'soft':''}">${cnt}</span></span>`:''}</button>`;
            }).join('')}</div>`).join('')}
          </nav>
          <button class="sidebar-footer" style="width:100%;text-align:left;" data-action="open-drawer" data-drawer="user-center">
            <span class="avatar avatar-human">AL</span>
            ${state.sidebarCollapsed?'':`<div style="min-width:0;flex:1;"><div style="font-weight:600;font-size:12.5px;">Alex</div><div class="muted truncate" style="font-size:11px;">用户中心 · PAT · 登出</div></div>${ICONS.settings}`}
          </button>
        </aside>
        <div class="web-main">
          <header class="topbar">
            <div class="topbar-left"><div class="crumb"><span>${esc(pageTitle(state.page))}</span>${state.subpage?`<span class="crumb-sep">/</span><span class="crumb-ctx">详情</span>`:''}</div></div>
            <div class="topbar-right">
              <button class="pill pill-success" style="cursor:pointer;" data-action="open-modal" data-modal="server-connect" title="配置中心同步服务端与本机 CLI 桥接">🔗 ${esc(state.syncServer.url.replace(/^https?:\/\//,''))} · ${state.syncServer.localCliBridge?'本机CLI已连':'仅云端'}</button>
              <button class="btn btn-sm" data-action="open-modal" data-modal="ws-members">${ICONS.teams} 工作区成员 (${state.wsMembers.length})</button>
              <button class="btn btn-sm btn-ghost" data-action="open-modal" data-modal="feedback">💬 反馈</button>
              <button class="btn btn-sm btn-primary" data-action="open-drawer" data-drawer="new-task">${ICONS.plus} 新建</button>
            </div>
          </header>
          <div class="content-area ${isFlush?'flush':''}">${renderPageContent(state.page, false)}</div>
        </div>
      </div>
    `;
  }

  function renderDesktopShell() {
    const isFlush = state.page === 'chat' && !state.subpage;
    const dTabs = [{ id:'home',l:'工作台' },{ id:'projects',l:'项目' },{ id:'tasks',l:'任务' },{ id:'teams',l:'团队' },{ id:'chat',l:'对话中心' },{ id:'agents',l:'Agent' }];
    const rail = [{ id:'home',i:'home',l:'工作台' },{ id:'projects',i:'projects',l:'项目' },{ id:'tasks',i:'tasks',l:'任务' },{ id:'teams',i:'teams',l:'团队' },{ id:'chat',i:'chat',l:'对话中心',b:unreadChatCount()>0 },{ id:'agents',i:'agents',l:'Agent' },{ id:'orchestration',i:'orch',l:'场景' },{ id:'control-plane',i:'radio',l:'管控面' },{ id:'approvals',i:'approval',l:'审批',b:pendingApprovalCount()>0 },{ id:'users',i:'teams',l:'用户管理' }];
    return `
      <div class="desktop-window">
        <div class="desktop-titlebar">
          <div class="traffic-lights"><span class="tl tl-red"></span><span class="tl tl-yellow"></span><span class="tl tl-green"></span></div>
          <div class="desktop-tabs">${dTabs.map(t=>`<button class="dtab ${state.page===t.id&&!state.subpage?'active':''}" data-action="go" data-page="${t.id}"><span class="status-dot ${state.page===t.id?'dot-accent':'dot-muted'}"></span>${t.l}</button>`).join('')}${state.subpage?`<button class="dtab active"><span class="status-dot dot-ai"></span>子页</button>`:''}</div>
          <div style="display:flex;gap:6px;">
            <button class="btn btn-sm" data-action="open-modal" data-modal="ws-members">${ICONS.teams} 成员</button>
            <button class="btn btn-sm" data-action="open-cmd">${ICONS.search} ⌘K</button>
            <button class="btn btn-sm ${state.desktopSplit?'btn-soft':''}" data-action="toggle-desktop-split">${ICONS.split} ${state.desktopSplit?'分屏已开':'左右分屏'}</button>
          </div>
        </div>
        <div class="desktop-body">
          <aside class="desktop-rail">
            <button class="logo-mark" style="margin-bottom:4px;" data-action="open-popover" data-pop="workspace-switcher">AF</button>
            ${rail.slice(0,8).map(r=>`<button class="rail-btn ${state.page===r.id?'active':''}" data-action="go" data-page="${r.id}" title="${r.l}">${ICONS[r.i]}${r.b?'<span class="rail-badge"></span>':''}</button>`).join('')}
            <div class="rail-spacer"></div>
            ${rail.slice(8).map(r=>`<button class="rail-btn ${state.page===r.id?'active':''}" data-action="go" data-page="${r.id}" title="${r.l}">${ICONS[r.i]}${r.b?'<span class="rail-badge"></span>':''}</button>`).join('')}
          </aside>
          ${state.page !== 'chat' ? `<aside class="desktop-subnav">${renderWorkspaceCard(false)}<div class="nav-scroll" style="padding:8px;">${NAV_GROUPS.map(g=>`<div class="nav-group" style="margin-bottom:10px;"><div class="nav-group-title">${g.title}</div>${g.items.map(it=>`<button class="nav-item ${state.page===it.id?'active':''}" data-action="go" data-page="${it.id}">${ICONS[it.icon]}<span class="truncate">${it.label}</span></button>`).join('')}</div>`).join('')}</div></aside>` : ''}
          <div class="desktop-workspace">
            <div class="desktop-primary-pane"><div class="content-area ${isFlush?'flush':''}" style="${isFlush?'':'padding:16px 20px 76px;'}">${renderPageContent(state.page, false)}</div></div>
            ${state.desktopSplit ? `<aside class="desktop-split-pane"><div style="height:40px;padding:0 12px;border-bottom:1px solid var(--border-default);display:flex;align-items:center;justify-content:space-between;background:var(--bg-sidebar);"><select class="input" style="height:26px;font-size:12px;" id="splitPageSelect"><option value="tasks" ${state.desktopSplitPage==='tasks'?'selected':''}>任务</option><option value="projects" ${state.desktopSplitPage==='projects'?'selected':''}>项目</option><option value="teams" ${state.desktopSplitPage==='teams'?'selected':''}>团队</option><option value="approvals" ${state.desktopSplitPage==='approvals'?'selected':''}>审批</option><option value="monitor" ${state.desktopSplitPage==='monitor'?'selected':''}>监控</option><option value="decision-models" ${state.desktopSplitPage==='decision-models'?'selected':''}>决策模型目录</option><option value="finetune" ${state.desktopSplitPage==='finetune'?'selected':''}>微调工厂</option><option value="knowledge" ${state.desktopSplitPage==='knowledge'?'selected':''}>知识库</option><option value="memory" ${state.desktopSplitPage==='memory'?'selected':''}>记忆中心</option></select><button class="btn btn-icon btn-ghost" data-action="toggle-desktop-split">${ICONS.close}</button></div><div style="flex:1;overflow-y:auto;padding:12px 12px 76px;">${renderPageContent(state.desktopSplitPage, true)}</div></aside>` : ''}
          </div>
        </div>
        <footer class="desktop-statusbar">
          <div class="status-group">
            <button class="status-item" data-action="open-modal" data-modal="server-connect"><span class="status-dot dot-success"></span><strong>同步服务端：${esc(state.syncServer.url.replace(/^https?:\/\//,''))}</strong><span class="mono muted">${state.syncServer.localCliBridge?'本机 CLI 已桥接':'本机 CLI 未桥接'}</span></button>
            <button class="status-item" data-action="go" data-page="runtimes">${ICONS.terminal} <span class="mono">${state.executors.filter(e=>e.accepting && (e.hostType!=='desktop'||state.syncServer.localCliBridge)).length} 接单中 · 三端 SSE 同步</span></button>
          </div>
          <div class="status-group">
            <button class="status-item" data-action="open-modal" data-modal="ws-members">工作区成员 ${state.wsMembers.length}</button>
            <button class="status-item" data-action="go" data-page="approvals">待审批 ${pendingApprovalCount()}</button>
          </div>
          ${state.daemonPopoverOpen ? `<div class="daemon-popover"><div style="display:flex;justify-content:space-between;margin-bottom:8px;"><strong>分布式集群与执行器态势</strong><span class="pill pill-success">健康</span></div><div style="font-size:12px;display:flex;flex-direction:column;gap:6px;">${state.executors.map(ex=>`<div style="display:flex;justify-content:space-between;"><span class="mono">${ex.id}</span><span class="muted">${ex.region} · ${ex.slots}</span></div>`).join('')}</div><div style="display:flex;gap:8px;margin-top:10px;"><button class="btn btn-sm btn-soft" style="flex:1;" data-action="go" data-page="runtimes">执行器池</button><button class="btn btn-sm" data-action="toggle-daemon-popover">关闭</button></div></div>` : ''}
        </footer>
      </div>
    `;
  }

  function renderMobileShell() {
    const mainTabs = ['home','chat','tasks','approvals'];
    const isMore = state.mobileMoreOpen || (!mainTabs.includes(state.page) && !state.subpage);
    const isChatFlush = !state.mobileMoreOpen && !state.subpage && state.page === 'chat';
    return `
      <div class="mobile-frame"><div class="mobile-screen">
        <div class="ios-statusbar"><span>02:48</span><div class="dynamic-island"></div><span>5G · 92%</span></div>
        ${isChatFlush && state.mobileChatInThread ? '' : `<header class="mobile-header"><button style="display:flex;align-items:center;gap:7px;" data-action="open-popover" data-pop="workspace-switcher"><span class="logo-mark" style="width:22px;height:22px;font-size:11px;">AF</span><span class="mobile-title">${state.mobileMoreOpen?'全部 23 个功能':esc(pageTitle(state.page))}</span></button><div style="display:flex;gap:4px;"><button class="btn btn-icon btn-ghost" data-action="open-modal" data-modal="ws-members" title="工作区成员">${ICONS.teams}</button><button class="btn btn-icon btn-soft" data-action="open-drawer" data-drawer="new-task">${ICONS.plus}</button></div></header>`}
        <div class="mobile-content ${isChatFlush?'flush':''}">${state.mobileMoreOpen ? renderMobileAllModules() : renderPageContent(state.page, true)}</div>
        <nav class="mobile-tabbar">
          <button class="mtab ${!state.mobileMoreOpen&&state.page==='home'?'active':''}" data-action="mobile-tab" data-page="home">${ICONS.home}<span>工作台</span></button>
          <button class="mtab ${!state.mobileMoreOpen&&state.page==='chat'?'active':''}" data-action="mobile-tab" data-page="chat">${ICONS.chat}<span>对话</span>${unreadChatCount()?`<span class="mtab-badge">${unreadChatCount()}</span>`:''}</button>
          <button class="mtab ${!state.mobileMoreOpen&&state.page==='tasks'?'active':''}" data-action="mobile-tab" data-page="tasks">${ICONS.tasks}<span>任务</span></button>
          <button class="mtab ${!state.mobileMoreOpen&&state.page==='approvals'?'active':''}" data-action="mobile-tab" data-page="approvals">${ICONS.approval}<span>审批</span>${pendingApprovalCount()?`<span class="mtab-badge">${pendingApprovalCount()}</span>`:''}</button>
          <button class="mtab ${isMore?'active':''}" data-action="mobile-more">${ICONS.grid}<span>全部</span></button>
        </nav>
        <div id="mobileDrawerRoot"></div><div id="mobileModalRoot"></div><div id="mobilePopoverRoot"></div>
      </div></div>

      <aside class="mobile-guide">
        <div><span class="pill pill-success" style="margin-bottom:6px;">三端同源后端 · 实时互通</span><h3 style="font-size:15px;font-weight:600;">手机端：无本机 CLI，纯服务端远控</h3></div>
        <div class="secondary" style="font-size:12px;display:flex;flex-direction:column;gap:6px;">
          <div>✓ <strong>同源实时通信</strong>：手机与 Web/桌面连同一后端，对话、任务、审批、执行状态三端即时同步</div>
          <div>✓ <strong>无本机 CLI</strong>：手机端不连接/不注册本地 CLI，仅从服务端拉取远端/桌面执行器并下发控制</div>
          <div>✓ <strong>完整 6 组 23 页</strong>：含 3 级任务详情、项目 1:1 记忆空间、决策调度 Agent 与三源微调</div>
        </div>
        <div style="padding:8px 10px;border-radius:8px;background:var(--bg-canvas);border:1px solid var(--border-default);font-size:11.5px;display:flex;flex-direction:column;gap:4px;">
          <strong style="font-size:11.5px;">🔄 最新跨端同步</strong>
          ${state.syncLog.slice(0, 2).map(ev => `<div class="line-clamp-1" title="${esc(ev.text)}"><span class="pill pill-accent" style="font-size:10px;padding:0 5px;">${ev.origin}</span> ${esc(ev.text)}</div>`).join('')}
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;padding-top:6px;border-top:1px solid var(--border-default);">
          <button class="btn btn-sm btn-primary" data-action="open-modal" data-modal="server-connect">🔗 连接 / 启动同步服务端配置</button>
          <button class="btn btn-sm btn-soft" data-action="mobile-pick-more" data-page="runtimes">查看「运行时（纯服务端远控）」</button>
          <button class="btn btn-sm" data-action="open-subpage" data-subpage="task-full" data-id="WS-104">直达「任务详情 WS-104」</button>
          <button class="btn btn-sm" data-action="mobile-pick-more" data-page="projects">查看「项目与 1:1 记忆空间」</button>
          <button class="btn btn-sm" data-action="mobile-pick-more" data-page="decision-models">查看「决策模型与调度 Agent」</button>
        </div>
      </aside>
    `;
  }

  function renderMobileAllModules() {
    return `
      <div style="display:flex;gap:6px;margin-bottom:4px;">
        <button class="btn btn-sm btn-soft" style="flex:1;" data-action="open-modal" data-modal="ws-members">${ICONS.teams} 工作区成员</button>
        <button class="btn btn-sm" style="flex:1;" data-action="open-modal" data-modal="ws-settings">${ICONS.settings} 工作区设置</button>
      </div>
      ${NAV_GROUPS.map(g => `
        <div class="card card-pad">
          <div class="nav-group-title" style="padding:0 0 8px;">${g.title}</div>
          <div class="grid-2" style="gap:8px;">
            ${g.items.map(it => `<button class="btn btn-sm" style="justify-content:flex-start;height:34px;" data-action="mobile-pick-more" data-page="${it.id}">${ICONS[it.icon]} <span class="truncate">${it.label}</span></button>`).join('')}
          </div>
        </div>
      `).join('')}
    `;
  }

  // ══════════════════════════════════════════════════════════════════════════
  // OVERLAYS: DRAWER / MODAL / POPOVER / CMD PALETTE
  // ══════════════════════════════════════════════════════════════════════════
  function getOverlayRoot(outerId, mobileId) {
    const outer = document.getElementById(outerId), mobile = document.getElementById(mobileId);
    if (state.platform === 'mobile' && mobile) { if (outer) outer.innerHTML = ''; return mobile; }
    if (mobile) mobile.innerHTML = '';
    return outer;
  }

  function renderDrawer() {
    const root = getOverlayRoot('drawerRoot', 'mobileDrawerRoot');
    if (!root) return;
    if (!state.drawer) { root.innerHTML = ''; return; }
    const isMobile = state.platform === 'mobile', d = state.drawer;
    let title = '', body = '', foot = '<button class="btn" data-action="close-drawer">关闭</button>';

    if (d.type === 'task-parser') {
      title = '✦ 需求任务解析（写入数据库 · 分布式派发）';
      body = `
        <div class="muted" style="font-size:12px;">输入自然语言需求，系统在后端解析出结构化子任务、阶段、依赖与推荐负责人，确认后持久化至 MySQL 并广播到执行队列（与本地目录完全无关）。</div>
        <div class="field"><label class="field-label">需求描述</label><textarea class="textarea" id="parserInput" style="min-height:84px;" placeholder="例如：实现跨节点 SSE 断线重连游标补偿，并在手机端增加审批推送通知…">${esc(state.parserDraft || '实现多副本部署下的任务队列租约防重入，并补充手机端审批推送与审计日志。')}</textarea></div>
        <button class="btn btn-soft" data-action="run-task-parse">✦ 执行任务解析预览</button>
        ${state.parserPreview ? `
          <div class="card card-pad" style="background:#FAF9F6;display:flex;flex-direction:column;gap:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><strong style="font-size:12.5px;">解析结果（将写入 MySQL · 幂等键 ${state.parserPreview.idem}）</strong><span class="pill pill-success">${state.parserPreview.items.length} 子任务</span></div>
            ${state.parserPreview.items.map(it=>`<div style="padding:7px 9px;background:#FFFFFF;border:1px solid var(--border-subtle);border-radius:8px;font-size:12.5px;"><div style="display:flex;justify-content:space-between;"><strong>${esc(it.title)}</strong><span class="pill pill-ai">${esc(it.assignee)}</span></div><div class="muted" style="font-size:11px;">阶段：${it.phase} · 依赖：${it.dep}</div></div>`).join('')}
          </div>
        ` : ''}
      `;
      foot = `<button class="btn" data-action="close-drawer">取消</button><button class="btn btn-primary" ${state.parserPreview?'':'disabled'} data-action="commit-parsed-tasks">确认写入数据库并派发</button>`;
    } else if (d.type === 'task') {
      const t = state.tasks.find(x => x.id === d.id) || state.tasks[0];
      title = `${taskDisplayId(t.id)} · 任务速览抽屉`;
      body = `<h3>${esc(t.title)}</h3><div class="secondary" style="font-size:13px;">${esc(t.desc)}</div><div class="card card-pad" style="background:#FAF9F6;display:flex;flex-direction:column;gap:10px;"><div style="display:flex;justify-content:space-between;align-items:center;gap:8px;"><span class="muted">状态（改选立即触发动作）</span>${renderStatusSelect(t)}</div><div style="display:flex;justify-content:space-between;align-items:center;gap:8px;"><span class="muted">负责人（自由切换三轨）</span>${renderAssigneeSelect(t)}</div><div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;"><span class="muted">进度 / 运行记录</span><span class="mono">${t.progress}% · ${t.runs.length} 次执行</span></div></div>`;
      foot = `<button class="btn btn-soft" data-action="open-subpage" data-subpage="task-full" data-id="${t.id}">完整详情页 ↗</button><button class="btn btn-primary" data-action="close-drawer">完成</button>`;
    } else if (d.type === 'new-project') {
      title = '创建项目（ProjectManager 完整字段）';
      body = `<div class="field"><label class="field-label">项目名称</label><input class="input" id="newProjName" placeholder="例如：客户门户改版" /></div><div class="field"><label class="field-label">项目目标</label><textarea class="textarea" id="newProjDesc" placeholder="描述要解决的问题或预期结果…"></textarea></div><div class="field"><label class="field-label">负责人（三轨：成员 / Agent / 团队）</label><select class="input" id="newProjLead"><option>团队：核心研发团队</option><option>Agent：架构师 · Codex</option><option>成员：Alex（你）</option></select></div><div class="field"><label class="field-label">关联代码资源（可选）</label><select class="input"><option>Git 仓库（URL + ref + 默认分支）</option><option>本地目录（执行器 + 路径 + worktree）</option><option>暂不关联</option></select></div>`;
      foot = `<button class="btn" data-action="close-drawer">取消</button><button class="btn btn-primary" data-action="create-proj-submit">创建项目</button>`;
    } else if (d.type === 'new-task') {
      title = '新建任务（三轨指派：成员 / Agent / 团队）';
      body = `<div class="field"><label class="field-label">任务标题</label><input class="input" id="newTaskTitle" placeholder="输入任务标题…" /></div><div class="field"><label class="field-label">所属项目</label><select class="input" id="newTaskProject">${state.projects.map(p=>`<option>${esc(p.name)}</option>`).join('')}</select></div><div class="field"><label class="field-label">负责人</label><select class="input" id="newTaskAssignee"><option value="agent|架构师 · Codex|Codex CLI">Agent：架构师 · Codex</option><option value="team|发布交付团队|Hermes + Codex">团队：发布交付团队</option><option value="human|Alex（你）|人工处理">成员：Alex（你）</option></select></div>`;
      foot = `<button class="btn" data-action="close-drawer">取消</button><button class="btn btn-primary" data-action="create-task-submit">创建</button>`;
    } else if (d.type === 'new-team' || d.type === 'new-agent') {
      title = d.type==='new-team'?'新建团队（含 slug 唯一校验）':`创建 Agent${d.id?`（并自动加入 ${d.id}）`:''}`;
      body = d.type==='new-team'
        ? `<div class="field"><label class="field-label">slug（^[a-z][a-z0-9-]{1,31}$）</label><input class="input mono" id="newTeamSlug" placeholder="mobile-experience" /></div><div class="field"><label class="field-label">团队名称</label><input class="input" id="newTeamName" placeholder="移动端体验团队" /></div><div class="field"><label class="field-label">团队描述（可选）</label><textarea class="textarea" id="newTeamDesc" placeholder="说明团队职责与协作范围…"></textarea></div><div class="field"><label class="field-label">团队 Owner</label><select class="input" id="newTeamOwner">${state.users.map(u=>`<option value="${u.id}">${esc(u.name)} · ${u.id}</option>`).join('')}</select></div><div class="field"><label class="field-label">成员上限（可选）</label><input class="input mono" id="newTeamMax" type="number" value="15"/></div>`
        : `<div class="field"><label class="field-label">Agent 名称</label><input class="input" id="newAgName" placeholder="例如：测试专家 · DSh" /></div><div class="field"><label class="field-label">运行时（自动发现 · 不收 API Key）</label><select class="input" id="newAgRt"><option>Codex CLI</option><option>Claude Code</option><option>Hermes CLI</option><option>DSh CLI</option></select></div><div class="field"><label class="field-label">系统提示词</label><textarea class="textarea" id="newAgPrompt" placeholder="描述职责与边界…"></textarea></div>`;
      foot = `<button class="btn" data-action="close-drawer">取消</button><button class="btn btn-primary" data-action="${d.type==='new-team'?'create-team-submit':'create-agent-submit'}">确认创建</button>`;
    } else if (d.type === 'user-center') {
      title = '用户中心 · 安全与 PAT 令牌';
      body = `<div class="card card-pad" style="display:flex;align-items:center;gap:12px;"><span class="avatar avatar-lg avatar-human">AL</span><div><strong>Alex</strong><div class="muted" style="font-size:12px;">alex@company.dev · Admin</div></div></div><div class="card card-pad"><div class="section-header"><span class="section-title">PAT 令牌</span><button class="btn btn-sm btn-primary" data-action="gen-pat">+ 生成</button></div>${state.pats.map(p=>`<div class="action-row" style="padding-inline:0;"><div><strong>${esc(p.name)}</strong><div class="mono muted" style="font-size:11px;">${p.prefix} · ${p.expires}</div></div><button class="btn btn-sm btn-danger-soft" data-action="revoke-pat" data-id="${p.id}">撤销</button></div>`).join('')}</div><div style="display:flex;gap:8px;"><button class="btn btn-sm" data-action="open-modal" data-modal="pwd-change">修改密码</button><button class="btn btn-sm" data-action="open-modal" data-modal="feedback">产品反馈</button></div>`;
    } else if (d.type === 'edge-editor') {
      const ed = state.dagEdges.find(x => x.id === d.id) || state.dagEdges[0];
      title = `连线策略编辑器 · ${ed.from} → ${ed.to}`;
      body = `<div class="field"><label class="field-label">13 种连线策略</label><select class="input" id="edgeStrategySel">${['sequential','pipeline','parallel','fan-out','fan-in','map-reduce','fork','condition','master-slave','event-trigger','human-approval','retry-fallback','dead-letter'].map(s=>`<option value="${s}" ${ed.strategy===s?'selected':''}>${s}</option>`).join('')}</select></div><div class="grid-2"><div class="field"><label class="field-label">重试退避</label><input class="input" value="${ed.retry}"/></div><div class="field"><label class="field-label">超时</label><input class="input mono" value="${ed.timeout}"/></div></div>`;
      foot = `<button class="btn btn-primary" data-action="save-edge" data-id="${ed.id}">写回 YAML</button>`;
    } else if (d.type === 'audit-diff') {
      const au = state.audits.find(x => x.id === d.id) || state.audits[0];
      title = `审计载荷 Diff · ${au.id}`;
      body = `<div class="yaml-box">actor: ${au.actor}\naction: ${au.action}\nresource: ${au.resource}\n\n- ${au.diff.before}\n+ ${au.diff.after}</div>`;
    } else {
      title = d.type==='kpi'?'指标下钻明细':d.type==='tool-mount'?'配置工具挂载 Agent':d.type==='agent-health'?'探活诊断时间线':d.type==='runtime-detail'?`用量与本机技能 · ${d.id}`:d.type==='group-workspace'?'群工作空间':d.type==='new-auto'?'新建自动化规则':`详情 · ${d.id||d.type}`;
      body = d.type==='tool-mount'
        ? state.agents.map(a=>`<label class="action-row" style="padding-inline:0;"><strong>${esc(a.name)}</strong><input type="checkbox" checked /></label>`).join('')
        : `<div class="card card-pad"><div class="secondary" style="font-size:13px;">已按当前工作区 ACL 与实时状态呈现明细数据（无模拟假权限）。</div></div>`;
      if (d.type === 'tool-mount' || d.type === 'new-auto') foot = `<button class="btn" data-action="close-drawer">取消</button><button class="btn btn-primary" data-action="close-drawer">保存</button>`;
    }

    root.innerHTML = `<div class="drawer-backdrop ${isMobile?'mobile-sheet':''}" data-action="close-drawer-bg"><div class="drawer-panel">${isMobile?'<div class="sheet-handle"></div>':''}<div style="padding:14px 18px;border-bottom:1px solid var(--border-subtle);display:flex;align-items:center;justify-content:space-between;"><strong class="truncate">${esc(title)}</strong><button class="btn btn-icon btn-ghost" data-action="close-drawer" aria-label="关闭">${ICONS.close}</button></div><div style="flex:1;overflow-y:auto;padding:16px 18px;display:flex;flex-direction:column;gap:12px;">${body}</div><div style="padding:12px 18px;border-top:1px solid var(--border-subtle);display:flex;justify-content:flex-end;gap:8px;background:#FAF9F6;">${foot}</div></div></div>`;
  }

  function renderModal() {
    const root = getOverlayRoot('modalRoot', 'mobileModalRoot');
    if (!root) return;
    if (!state.modal) { root.innerHTML = ''; return; }
    const m = state.modal, isMobile = state.platform === 'mobile';
    let title = '', body = '', foot = '<button class="btn" data-action="close-modal">取消</button>';

    if (m.type === 'ws-members') {
      title = `工作区成员管理 · ${state.workspace} (${state.wsMembers.length} 人)`;
      body = `
        <div class="card card-pad" style="background:#FAF9F6;display:flex;flex-direction:column;gap:8px;">
          <strong style="font-size:12.5px;">直接添加已有用户 / 按邮箱邀请</strong>
          <div style="display:flex;gap:6px;"><input class="input" id="addWsEmail" style="flex:1;" placeholder="输入用户 ID 或邮箱（如 colleague@company.dev）" /><button class="btn btn-sm btn-primary" data-action="add-ws-member">添加 / 邀请</button></div>
          <div class="muted" style="font-size:11.5px;">待处理邀请：1 条（wang@company.dev · 待接受）</div>
        </div>
        <div class="card card-pad" style="display:flex;flex-direction:column;gap:6px;">
          <strong style="font-size:12.5px;">工作区分享链接</strong>
          <div style="display:flex;gap:6px;flex-wrap:wrap;"><select class="input" style="height:28px;font-size:12px;"><option>member</option><option>admin</option></select><input class="input mono" style="width:90px;height:28px;" value="168h" title="有效小时"/><input class="input mono" style="width:80px;height:28px;" value="10次" title="最大使用次数"/><button class="btn btn-sm btn-soft" data-action="toast-save" data-msg="已生成分享链接并复制：https://agentflow.local/join/ws_9f2a8c">创建链接</button></div>
        </div>
        ${state.wsMembers.map(mb => `
          <div class="action-row" style="padding-inline:0;">
            <div><strong>${esc(mb.name)}</strong><div class="mono muted" style="font-size:11.5px;">${mb.email}</div></div>
            <div style="display:flex;gap:6px;align-items:center;">
              <select class="input" style="height:26px;font-size:11.5px;" ${mb.role==='owner'?'disabled':''}><option ${mb.role==='owner'?'selected':''}>owner</option><option ${mb.role==='admin'?'selected':''}>admin</option><option ${mb.role==='member'?'selected':''}>member</option></select>
              ${mb.role!=='owner'?`<button class="btn btn-sm btn-danger-soft" data-action="remove-ws-member" data-id="${mb.id}">移除</button>`:''}
            </div>
          </div>
        `).join('')}
      `;
      foot = `<button class="btn btn-danger-soft" style="margin-right:auto;" data-action="open-modal" data-modal="confirm-delete" data-payload="退出工作区 ${state.workspace}">退出工作区</button><button class="btn btn-primary" data-action="close-modal">完成</button>`;
    } else if (m.type === 'ws-settings') {
      title = `工作区设置 · ${state.workspace}`;
      body = `
        <div class="tabs" style="flex-wrap:wrap;">${[['basic','资料与前缀'],['mcp','MCP 库'],['plugins','插件包库'],['quick-actions','快捷动作库'],['profiles','运行时 Profile']].map(([k,l])=>`<button class="tab-btn ${state.wsSettingsTab===k?'active':''}" data-action="ws-set-tab" data-val="${k}">${l}</button>`).join('')}</div>
        ${state.wsSettingsTab==='basic'?`<div class="field"><label class="field-label">工作区名称</label><input class="input" value="${esc(state.workspace)}"/></div><div class="field"><label class="field-label">Issue 前缀</label><input class="input mono" value="WS"/></div>`
        :`<div class="card card-pad muted" style="font-size:12.5px;">正在管理当前工作区的 <strong>${state.wsSettingsTab}</strong> 共享资源目录。</div>`}
      `;
      foot += `<button class="btn btn-primary" data-action="confirm-generic-modal" data-payload="保存工作区设置">保存</button>`;
    } else if (m.type === 'ws-invite' || m.type === 'ws-create') {
      title = m.type==='ws-create'?'创建新工作区':'工作区邮箱邀请与分享链接';
      body = m.type==='ws-create'
        ? `<div class="field"><label class="field-label">工作区名称</label><input class="input" id="newWsName" placeholder="例如：mobile-app" /></div>`
        : `<div class="field"><label class="field-label">通过邮箱邀请成员</label><div style="display:flex;gap:6px;"><input class="input" style="flex:1;" placeholder="teammate@company.dev" /><button class="btn btn-primary" data-action="confirm-generic-modal" data-payload="已发送工作区邀请">发送</button></div></div><div class="secret-box">分享加入链接：https://agentflow.local/join/ws_9f2a8c（7 天有效）</div>`;
      if (m.type === 'ws-create') foot += `<button class="btn btn-primary" data-action="submit-new-ws">创建工作区</button>`;
      else foot = `<button class="btn" data-action="close-modal">关闭</button>`;
    } else if (m.type === 'new-user' || m.type === 'edit-user') {
      const eu = m.type === 'edit-user' ? state.users.find(u => u.id === m.id) : null;
      title = eu ? `编辑用户 · ${eu.name}` : '新增用户（显式 6 项权限 + 项目分配）';
      body = `
        <div class="grid-2">
          <div class="field"><label class="field-label">用户 ID</label><input class="input mono" id="uId" value="${eu?eu.id:''}" ${eu?'disabled':''} placeholder="lisi"/></div>
          <div class="field"><label class="field-label">显示名称</label><input class="input" id="uName" value="${eu?esc(eu.name):''}" placeholder="李四"/></div>
          <div class="field"><label class="field-label">邮箱（用于工作区邀请）</label><input class="input" id="uEmail" value="${eu?esc(eu.email):''}" placeholder="lisi@company.dev"/></div>
          <div class="field"><label class="field-label">角色</label><select class="input" id="uRole"><option value="user" ${!eu||eu.role==='user'?'selected':''}>普通用户</option><option value="admin" ${eu&&eu.role==='admin'?'selected':''}>管理员（全权限）</option></select></div>
        </div>
        <div class="field"><label class="field-label">归属项目分配（多选）</label>
          <div style="display:flex;gap:8px;flex-wrap:wrap;padding:6px 10px;border:1px solid var(--border-subtle);border-radius:8px;">
            ${state.projects.map(p => `<label style="display:flex;align-items:center;gap:4px;font-size:12px;"><input type="checkbox" class="uProjCb" value="${esc(p.name)}" ${!eu ? (p.id==='proj-core'?'checked':'') : (eu.projects.includes(p.name)?'checked':'')} /> ${esc(p.name)}</label>`).join('')}
          </div>
        </div>
        <div class="field"><label class="field-label">权限分配（显式勾选，无默认权限）</label>
          <div style="border:1px solid var(--border-subtle);border-radius:8px;padding:6px 10px;">
            ${ALL_PERMISSIONS.map(pm => `<label style="display:flex;align-items:center;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--border-subtle);font-size:12px;"><span><strong>${pm.label}</strong> <span class="mono muted">(${pm.key})</span></span><input type="checkbox" class="uPermCb" value="${pm.key}" ${!eu ? (pm.key==='project:read'?'checked':'') : (eu.perms.includes(pm.key)?'checked':'')} /></label>`).join('')}
          </div>
        </div>
      `;
      foot += `<button class="btn btn-primary" data-action="submit-user-modal" data-id="${eu?eu.id:''}">保存用户</button>`;
    } else if (m.type === 'new-group') {
      title = '创建多人多 Agent 协作群';
      body = `<div class="field"><label class="field-label">群名称</label><input class="input" id="newGroupTitle" placeholder="例如：Q4 移动端发布群" /></div><div class="field"><label class="field-label">接单方式</label><select class="input"><option>自动接单</option><option>仅 @ 触发</option><option>每轮讨论需确认</option></select></div>`;
      foot += `<button class="btn btn-primary" data-action="submit-new-group">创建协作群</button>`;
    } else if (m.type === 'group-voice') {
      title = '群语音消息（仅协作群可用 · 本地 ASR 转写）';
      body = `<div class="voice-wave-bar" style="margin:0;"><div style="display:flex;align-items:center;gap:8px;"><span class="wave-bars"><span></span><span></span><span></span><span></span></span><span>正在录制群语音 00:06…</span></div></div><div class="card card-pad muted" style="font-size:12.5px;">「请发布助手同步 WS-104 最新验收进度。」</div>`;
      foot += `<button class="btn btn-primary" data-action="send-voice-msg">发送转写消息</button>`;
    } else if (m.type === 'mark-done') {
      title = `完成任务（需证据 · ${taskDisplayId(m.id)}）`;
      body = `<div class="field"><label class="field-label">验收证据</label><input class="input" value="隔离 MySQL 29/29 通过 · Chromium 无报错" /></div><div class="field"><label class="field-label">复核人</label><select class="input"><option>Alex（你）</option><option>林悦</option></select></div>`;
      foot += `<button class="btn btn-primary" data-action="confirm-mark-done" data-id="${m.id}">确认完成</button>`;
    } else if (m.type === 'assign-confirm') {
      title = `三轨指派确认 · ${taskDisplayId(m.id)}`;
      body = `<div class="field"><label class="field-label">指派给（人 / Agent / 团队）</label><select class="input" id="reassignSel"><option value="agent|架构师 · Codex|Codex CLI">Agent：架构师 · Codex</option><option value="team|发布交付团队|Hermes + Codex">团队：发布交付团队</option><option value="human|林悦|人工处理">成员：林悦</option></select></div><label style="font-size:12.5px;display:flex;gap:6px;align-items:center;"><input type="checkbox" checked /> 指派后立即入队启动</label>`;
      foot += `<button class="btn btn-primary" data-action="submit-reassign" data-id="${m.id}">确认指派</button>`;
    } else if (m.type === 'kb-add-source') {
      title = '添加外部知识源（凭据只写不读）';
      body = `
        <div class="field"><label class="field-label">名称 *</label><input class="input" id="kbNewName" placeholder="例如：Confluence · 架构决策记录" /></div>
        <div class="field"><label class="field-label">来源类型</label><select class="input" id="kbNewType"><option value="http_api">HTTP API</option><option value="rag_api">RAG API</option><option value="mysql">MySQL</option><option value="postgres">PostgreSQL</option><option value="redis">Redis</option><option value="url_crawl">URL 抓取</option><option value="local_file">本地文件</option></select></div>
        <div class="field"><label class="field-label">URL *</label><input class="input mono" id="kbNewUrl" placeholder="https://…" /></div>
        <div class="field"><label class="field-label">config_json（选填 · 凭据只写不读，页面永不回显）</label><textarea class="textarea mono" id="kbNewCfg" placeholder='{"api_key": "…"}'></textarea></div>
      `;
      foot += `<button class="btn btn-primary" data-action="kb-submit-source">确认添加</button>`;
    } else if (m.type === 'kb-add-tag') {
      title = '新建知识库标签';
      body = `<div class="field"><label class="field-label">标签名称</label><input class="input" id="kbNewTagInp" placeholder="例如：规范、接口、安全" /></div>`;
      foot += `<button class="btn btn-primary" data-action="kb-submit-tag">创建标签</button>`;
    } else if (m.type === 'approval-detail') {
      const a = state.approvals.find(x => x.id === m.id) || state.approvals[0];
      title = `审批请求详情 · ${a.id}`;
      body = `
        <div class="card card-pad" style="background:#FAF9F6;display:flex;flex-direction:column;gap:6px;font-size:12.5px;">
          <div><strong>${esc(a.title)}</strong></div>
          <div class="muted">发起方：${esc(a.requester)} · 项目：${esc(a.project)} · 任务 ${a.taskId}</div>
          <div class="yaml-box" style="margin-top:4px;font-size:11.5px;">{\n  "action": "${esc(a.risk)}",\n  "task_id": "${a.taskId}",\n  "summary": "${esc(a.summary)}"\n}</div>
        </div>
        ${a.status==='pending'?`<div class="field"><label class="field-label">审批意见（写入 response_data 与审计）</label><textarea class="textarea" id="aprModalComment" placeholder="填写批准说明或拒绝原因…"></textarea></div>`:`<div class="pill ${a.status==='approved'?'pill-success':'pill-danger'}">已处理：${a.status==='approved'?'已批准':'已拒绝'} · ${esc(a.reason||'无备注')}</div>`}
      `;
      foot = a.status==='pending'
        ? `<button class="btn" data-action="close-modal">关闭</button><button class="btn btn-danger-soft" data-action="submit-approval-modal" data-id="${a.id}" data-val="rejected">拒绝</button><button class="btn btn-primary" data-action="submit-approval-modal" data-id="${a.id}" data-val="approved">批准放行</button>`
        : `<button class="btn btn-primary" data-action="close-modal">关闭</button>`;
    } else if (m.type === 'reject-approval') {
      title = `拒绝审批 · ${m.id}`;
      body = `<div class="field"><label class="field-label">拒绝原因（必填）</label><textarea class="textarea" id="rejectReasonInput" placeholder="请写明驳回原因…"></textarea></div>`;
      foot += `<button class="btn btn-danger-soft" data-action="confirm-reject" data-id="${m.id}">确认拒绝</button>`;
    } else if (m.type === 'scx-child') {
      title = '从评论创建子任务（SCX-01 冻结来源快照）';
      body = `<div class="card card-pad" style="background:#FAF9F6;font-size:12px;">来源快照：「${esc(m.payload)}」</div><div class="field"><label class="field-label">子任务标题</label><input class="input" id="scxChildTitle" value="跟进：${esc((m.payload||'').slice(0,20))}"/></div>`;
      foot += `<button class="btn btn-primary" data-action="submit-scx-child">创建关联子任务</button>`;
    } else if (m.type === 'new-executor') {
      title = '注册远程执行器（一次性密钥）';
      body = `<div class="secret-box">⚠ Token 仅明文展示一次：<br/><strong>af_exec_7d9e3c1b8a4f2091e6b5c4d3a2f1</strong></div>`;
      foot = `<button class="btn btn-primary" data-action="close-modal">我已安全复制</button>`;
    } else if (m.type === 'run-log') {
      const t = state.tasks.find(x => x.id === m.id) || state.tasks[0];
      const r = (t.runs || []).find(x => x.id === m.payload) || (t.runs || [])[0] || { id: 'run-demo', agent: '架构师 · Codex', model: 'gpt-5.2-codex', status: 'succeeded', trigger: '直接指派', duration: '2m 10s', modelTime: '1m 58s', toolTime: '12s', tokens: '1.2M', cost: '$0.00', stepsCount: 3, filesDiff: '2 个文件 +18 -4', cmdsCount: 5, branch: 'agent/demo', steps: [] };
      const q = (state.tdRunLogSearch || '').trim().toLowerCase();
      const filteredSteps = (r.steps || []).filter(st => {
        if (state.tdRunLogFilter !== 'all' && st.kind !== state.tdRunLogFilter) return false;
        if (q && !`${st.label} ${st.detail}`.toLowerCase().includes(q)) return false;
        return true;
      });
      title = `完整运行日志 · ${r.id}（${r.agent}）`;
      body = `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="pill ${r.status==='failed'?'pill-danger':r.status==='running'?'pill-accent':'pill-success'}">${r.status==='failed'?'失败':r.status==='running'?'运行中':'已完成'}</span>
            <span class="muted" style="font-size:12px;">${esc(r.trigger)} · 模型 <span class="mono">${esc(r.model || 'codex')}</span></span>
          </div>
          <div style="display:flex;gap:6px;align-items:center;">
            <span class="pill pill-neutral mono">用时 ${r.duration}</span>
            <span class="pill pill-ai mono">${r.tokens} · ${r.cost || '$0.00'}</span>
          </div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${r.filesDiff ? `<span class="pill pill-neutral mono">产出：${esc(r.filesDiff)}</span>` : ''}
          ${r.cmdsCount ? `<span class="pill pill-neutral mono">${r.cmdsCount} 条命令</span>` : ''}
          ${r.branch ? `<span class="pill pill-ai mono">⎇ ${esc(r.branch)}</span>` : ''}
        </div>
        <div class="card card-pad" style="background:#FAF9F6;padding:10px 12px;">
          <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:6px;">
            <span><strong style="color:var(--ai-accent);">● 模型 ${r.modelTime || '1m 58s'}</strong> &nbsp; <strong style="color:var(--accent);">● 工具 ${r.toolTime || '12s'}</strong></span>
            <span class="mono muted">0s → ${r.duration}</span>
          </div>
          <div class="td-gantt-track" title="模型推理与工具执行分段耗时甘特条">
            <div class="td-gantt-seg model" style="flex:4;"></div>
            <div class="td-gantt-seg tool" style="flex:1;"></div>
            <div class="td-gantt-seg model" style="flex:6;"></div>
            <div class="td-gantt-seg tool" style="flex:1.2;"></div>
            <div class="td-gantt-seg ${r.status==='failed'?'err':'model'}" style="flex:5;"></div>
          </div>
        </div>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <input class="input" id="runLogSearchInp" style="flex:1;min-width:140px;height:28px;font-size:12px;" value="${esc(state.tdRunLogSearch)}" placeholder="搜索这次运行中的命令、文件或思考…" />
          ${[['all','全部'],['cmd','命令'],['patch','补丁'],['thought','思考']].map(([k,l])=>`<button class="btn btn-sm ${state.tdRunLogFilter===k?'btn-soft':''}" data-action="td-runlog-filter" data-val="${k}">${l}</button>`).join('')}
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;max-height:240px;overflow-y:auto;">
          ${filteredSteps.map(st => `
            <div class="card card-pad" style="padding:8px 10px;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:3px;">
                <span style="display:flex;align-items:center;gap:6px;"><span class="mono muted" style="font-size:11px;">${st.ts}</span><span class="pill ${st.kind==='cmd'?'pill-accent':st.kind==='patch'?'pill-success':'pill-ai'}" style="font-size:10.5px;">${st.kind==='cmd'?'命令':st.kind==='patch'?'补丁':'思考'}</span><strong style="font-size:12px;">${esc(st.label)}</strong></span>
              </div>
              <div class="mono muted" style="font-size:11.5px;padding-left:46px;">${esc(st.detail)}</div>
            </div>
          `).join('') || '<div class="muted" style="font-size:12px;padding:12px 0;text-align:center;">无匹配步骤</div>'}
        </div>
      `;
      foot = `${r.status==='failed'?`<button class="btn btn-soft" data-action="td-retry-run" data-id="${t.id}" data-val="${r.id}">↻ 重试运行</button>`:''}<button class="btn btn-primary" data-action="close-modal">关闭</button>`;
    } else if (m.type === 'usage-breakdown') {
      const t = state.tasks.find(x => x.id === m.id) || state.tasks[0];
      const u = taskUsageSummary(t);
      const runs = t.runs || [];
      const byAgent = {};
      runs.forEach(r => { byAgent[r.agent] = (byAgent[r.agent] || 0) + (r.totalTokensNum || 120000); });
      const agentEntries = Object.entries(byAgent).sort((a, b) => b[1] - a[1]);
      title = `用量明细 · ${taskDisplayId(t)}（${u.count} 次运行）`;
      body = `
        <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;">
          <div class="kpi-card" style="padding:11px 12px;"><div class="kpi-label">费用</div><div class="kpi-value mono" style="font-size:20px;">${u.cost}</div><div class="kpi-trend">本地/订阅额度核算</div></div>
          <div class="kpi-card" style="padding:11px 12px;"><div class="kpi-label">缓存节省</div><div class="kpi-value mono" style="font-size:20px;color:var(--success);">$0.00</div><div class="kpi-trend">命中率 91% · Prompt 缓存</div></div>
          <div class="kpi-card" style="padding:11px 12px;"><div class="kpi-label">Token 合计</div><div class="kpi-value mono" style="font-size:20px;color:var(--accent);">${u.tokLabel}</div><div class="kpi-trend">含输入 / 输出 / 缓存读</div></div>
        </div>
        <div class="card card-pad" style="padding:10px 12px;">
          <div class="section-title" style="font-size:12.5px;margin-bottom:8px;">按智能体分摊</div>
          ${agentEntries.map(([ag, tok]) => {
            const pct = u.total ? Math.round((tok / u.total) * 100) : 0;
            const lbl = tok >= 1000000 ? `${(tok/1000000).toFixed(1)}M` : `${Math.round(tok/1000)}K`;
            return `<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;font-size:12px;"><span style="width:128px;" class="truncate">${esc(ag)}</span><div style="flex:1;height:7px;background:var(--bg-canvas);border-radius:999px;overflow:hidden;"><div style="width:${pct}%;height:100%;background:var(--accent);border-radius:999px;"></div></div><span class="mono muted" style="width:74px;text-align:right;">${lbl} (${pct}%)</span></div>`;
          }).join('') || '<div class="muted" style="font-size:12px;">暂无运行消耗</div>'}
        </div>
        <div class="table-wrap" style="border:1px solid var(--border-subtle);border-radius:8px;max-height:220px;overflow:auto;">
          <table class="clean-table" style="font-size:11.5px;white-space:nowrap;">
            <thead><tr><th style="padding:6px 7px;">运行</th><th style="padding:6px 7px;">模型</th><th style="padding:6px 7px;">时长</th><th style="padding:6px 7px;">输入</th><th style="padding:6px 7px;">输出</th><th style="padding:6px 7px;">缓存读</th><th style="padding:6px 7px;">缓存写</th><th style="padding:6px 7px;">Token</th><th style="padding:6px 7px;">费用</th></tr></thead>
            <tbody>
              ${runs.map(r => `<tr><td class="mono" style="padding:6px 7px;">${r.id}</td><td class="mono muted" style="padding:6px 7px;">${esc(r.model||'codex')}</td><td class="mono" style="padding:6px 7px;">${r.duration}</td><td class="mono" style="padding:6px 7px;">${r.inputTok||'120K'}</td><td class="mono" style="padding:6px 7px;">${r.outputTok||'18K'}</td><td class="mono" style="padding:6px 7px;">${r.cacheRead||'960K'}</td><td class="mono" style="padding:6px 7px;">${r.cacheWrite||'4K'}</td><td class="mono" style="padding:6px 7px;font-weight:600;">${r.tokens}</td><td class="mono" style="padding:6px 7px;">${r.cost||'$0.00'}</td></tr>`).join('')}
              <tr style="background:#FAF9F6;font-weight:600;"><td colspan="7" style="padding:6px 7px;">合计（${u.count} 次运行）</td><td class="mono" style="padding:6px 7px;">${u.tokLabel}</td><td class="mono" style="padding:6px 7px;">${u.cost}</td></tr>
            </tbody>
          </table>
        </div>
      `;
      foot = `<button class="btn btn-primary" data-action="close-modal">关闭</button>`;
    } else if (m.type === 'create-subtask') {
      const t = state.tasks.find(x => x.id === m.id) || state.tasks[0];
      title = `创建子任务 · ${taskDisplayId(t)}`;
      body = `
        <div style="display:flex;align-items:center;gap:6px;"><span class="pill pill-accent mono">${taskDisplayId(t)} 的子任务</span><span class="muted" style="font-size:12px;">${esc(t.title)}</span></div>
        <div class="field"><label class="field-label">子任务标题</label><input class="input" id="subTaskTitleInp" placeholder="例如：补充多节点并发锁压测报告" /></div>
        <div class="field"><label class="field-label">执行说明（可选）</label><textarea class="textarea" id="subTaskDescInp" style="min-height:60px;" placeholder="描述预期产出与验收标准…"></textarea></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <select class="input" id="subTaskAssigneeSel" style="height:28px;font-size:12px;">
            <option value="架构师 · Codex">🤖 架构师 · Codex</option>
            <option value="发布助手 · Hermes">🤖 发布助手 · Hermes</option>
            <option value="评审员 · Claude">🤖 评审员 · Claude</option>
            <option value="Alex（你）">👤 Alex（你）</option>
            <option value="林悦">👤 林悦</option>
          </select>
          <select class="input" id="subTaskStageSel" style="height:28px;font-size:12px;">
            <option value="1">阶段 1</option><option value="2">阶段 2</option><option value="3" selected>阶段 3</option><option value="4">阶段 4</option>
          </select>
        </div>
        <div style="padding:8px 10px;border-radius:8px;background:var(--ai-soft);border:1px solid var(--ai-border);font-size:12px;color:var(--ai-accent);">⚡ 指派给 Agent 时，创建后将自动写入 MySQL 分布式队列并立即入队执行。</div>
      `;
      foot += `<button class="btn btn-primary" data-action="td-submit-subtask" data-id="${t.id}">创建子任务</button>`;
    } else if (m.type === 'server-connect') {
      const ss = state.syncServer;
      const isMob = state.platform === 'mobile';
      title = '🔗 独立同步服务端连接配置（三端互通）';
      body = `
        <div class="card card-pad" style="background:#FAF9F6;padding:10px 12px;font-size:12px;">
          <strong>架构分工：</strong>独立同步服务端负责 MySQL 存储与三端同步；<strong>若远端服务端提供了运行时，手机端 / 桌面端 / Web 端三端均可直接使用</strong>；桌面与 Web 端额外支持桥接本机 CLI。
        </div>
        <div class="field"><label class="field-label">中心同步服务端地址（Server URL）</label><input class="input mono" id="syncSrvUrlInp" value="${esc(ss.url)}" placeholder="https://sync.agentflow.local:8000" /></div>
        <div class="field"><label class="field-label">执行运行时策略（服务端运行时三端共享）</label>
          <select class="input" id="syncRtModeSel">
            <option value="auto" ${ss.runtimeMode==='auto'?'selected':''}>自动选择（远端服务端运行时 + 在线桥接节点）</option>
            <option value="server_only" ${ss.runtimeMode==='server_only'?'selected':''}>优先使用远端服务端提供的运行时（Web / 桌面 / 手机通用）</option>
            ${!isMob ? `<option value="local_first" ${ss.runtimeMode==='local_first'?'selected':''}>优先使用本机 CLI 运行时桥接（桌面 / Web）</option>` : ''}
          </select>
        </div>
        <div class="field"><label class="field-label">接入令牌 / 工作区配对码（PAT）</label><input class="input mono" type="password" value="af_pat_sync_92a4c8" /></div>
        ${!isMob ? `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;padding:10px 12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <div><strong style="font-size:12.5px;">💻 本机 CLI 运行时桥接（Codex / Claude / Hermes / DSh）</strong><div class="muted" style="font-size:11.5px;">开启后自动将本机 CLI 上报至中心服务端，供本机与手机端远程调度</div></div>
              <input type="checkbox" id="syncLocalCliChk" ${ss.localCliBridge?'checked':''} />
            </div>
            <div class="field"><label class="field-label">本地运行时桥接地址 (Local Daemon)</label><input class="input mono" id="syncLocalUrlInp" value="${esc(ss.localDaemonUrl)}" /></div>
          </div>
        ` : `
          <div class="card card-pad" style="display:flex;flex-direction:column;gap:8px;padding:10px 12px;border-left:3px solid var(--accent);">
            <strong style="font-size:12.5px;">📱 手机端服务端接入与唤醒（无本机 CLI）</strong>
            <div class="muted" style="font-size:11.5px;">手机端可通过 URL / 扫码配对连接或唤醒中心同步服务端，与 Web/桌面端实时通信并远程控制桌面/服务器运行时。</div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn btn-sm btn-soft" data-action="sync-wake-server">▶ 启动 / 唤醒同步服务端</button>
              <button class="btn btn-sm" data-action="toast-save" data-msg="已扫描中心服务端配对二维码并自动填入 URL">📷 扫码配对</button>
            </div>
          </div>
        `}
      `;
      foot += `<button class="btn btn-primary" data-action="sync-save-server">测试连接并保存</button>`;
    } else if (m.type === 'channel-qr') {
      title = '飞书 / 钉钉 OAuth 扫码接入';
      body = `<div style="display:flex;gap:12px;align-items:center;"><div style="width:96px;height:96px;border:1px solid var(--border-default);border-radius:10px;display:flex;align-items:center;justify-content:center;background:#FAF9F6;" class="mono muted">QR · OAuth</div><div class="secondary" style="font-size:12.5px;">使用飞书或钉钉扫码授权，Webhook 强制 HMAC-SHA256 验签。</div></div>`;
      foot = `<button class="btn btn-primary" data-action="close-modal">完成</button>`;
    } else {
      title = m.type==='confirm-delete'?'危险操作二次确认':m.type==='feedback'?'提交产品反馈':`配置 · ${m.type}`;
      body = m.type==='confirm-delete'
        ? `<div>确认执行：<strong>${esc(m.payload)}</strong>？</div><div class="muted" style="font-size:12px;">操作将写入审计日志。</div>`
        : `<div class="field"><label class="field-label">内容 / 配置</label><input class="input" placeholder="输入说明或参数…" /></div>`;
      foot += `<button class="btn ${m.type==='confirm-delete'?'btn-danger-soft':'btn-primary'}" data-action="confirm-generic-modal" data-payload="${esc(m.payload||title)}">确认</button>`;
    }

    root.innerHTML = `<div class="modal-backdrop" data-action="close-modal-bg"><div class="modal-box ${isMobile?'mobile-modal':''}" style="${m.type==='usage-breakdown'?'max-width:820px;width:92vw;':m.type==='run-log'?'max-width:740px;width:90vw;':''}"><div class="modal-head"><strong>${esc(title)}</strong><button class="btn btn-icon btn-ghost" data-action="close-modal" aria-label="关闭">${ICONS.close}</button></div><div class="modal-body">${body}</div><div class="modal-foot">${foot}</div></div></div>`;
    const rls = document.getElementById('runLogSearchInp');
    if (rls) rls.addEventListener('input', e => { state.tdRunLogSearch = e.target.value; renderModal(); document.getElementById('runLogSearchInp')?.focus(); });
  }

  function renderPopover() {
    const root = getOverlayRoot('popoverRoot', 'mobilePopoverRoot');
    if (!root) return;
    if (!state.popover) { root.innerHTML = ''; return; }
    const p = state.popover, isMobile = state.platform === 'mobile';
    let inner = '';
    if (p.type === 'workspace-switcher') {
      inner = `<div class="pop-title">切换工作区</div>${state.workspaces.map(w=>`<button class="pop-item ${w.slug===state.workspace?'active':''}" data-action="pick-workspace" data-val="${w.slug}"><span>${w.name}</span><span class="mono">${w.prefix}</span></button>`).join('')}<div class="pop-sep"></div><button class="pop-item" data-action="open-modal" data-modal="ws-members">👥 管理工作区成员</button><button class="pop-item" data-action="open-modal" data-modal="ws-invite">✉ 查看工作区邀请</button><button class="pop-item" data-action="open-modal" data-modal="ws-settings">⚙ 工作区设置</button>`;
    } else if (p.type === 'mention') {
      inner = `<div class="pop-title">插入 @提及</div>${['@架构师-Codex','@评审员-Claude','@发布助手-Hermes','@发布交付团队','@林悦'].map(m=>`<button class="pop-item" data-action="insert-mention" data-val="${m}">${m}</button>`).join('')}`;
    } else if (p.type === 'runtime-handoff') {
      inner = `<div class="pop-title">同会话跨运行时接力</div>${['Codex CLI','Claude Code','Hermes CLI','DSh CLI'].map(rt=>`<button class="pop-item" data-action="pick-handoff" data-val="${rt}"><span>${rt}</span><span class="pill pill-ai">切换</span></button>`).join('')}`;
    } else if (p.type === 'chat-queue') {
      inner = `<div class="pop-title">排队运行队列</div><div style="padding:8px 10px;font-size:12px;">#Q-91 校验 migration 209</div><button class="pop-item" data-action="close-popover-toast" data-msg="已置顶优先执行">↑ 优先执行</button><button class="pop-item" style="color:var(--danger);" data-action="close-popover-toast" data-msg="已清空排队">✕ 清空排队</button>`;
    } else if (p.type === 'agent-more') {
      inner = `<div class="pop-title">Agent 操作</div><button class="pop-item" data-action="close-popover-toast" data-msg="已导出 YAML">导出 YAML</button><button class="pop-item" style="color:var(--danger);" data-action="open-subpage" data-subpage="agent-delete" data-id="${p.id}">彻底删除（前置检查 ▸）</button>`;
    } else if (p.type === 'task-more') {
      const t = state.tasks.find(x => x.id === p.id) || state.tasks[0];
      const pinned = state.tdPinnedTasks.includes(t.id);
      inner = `
        <div class="pop-title">任务操作 · ${taskDisplayId(t)}</div>
        <button class="pop-item" data-action="open-modal" data-modal="create-subtask" data-id="${t.id}">+ 创建子任务</button>
        <button class="pop-item" data-action="td-toggle-pin" data-id="${t.id}">📌 ${pinned?'取消固定到侧边栏':'固定到侧边栏'}</button>
        <button class="pop-item" data-action="close-popover-toast" data-msg="已复制任务链接：https://agentflow.local/issues/${taskDisplayId(t)}">🔗 复制任务链接</button>
        <button class="pop-item" data-action="close-popover-toast" data-msg="已复制远程执行器工作目录：${esc(t.workdir||'/srv/workspaces/agentflow')}">📁 复制远程 workdir 路径</button>
        <div class="pop-sep"></div>
        <button class="pop-item" data-action="open-modal" data-modal="assign-confirm" data-id="${t.id}">👥 三轨指派确认</button>
        <button class="pop-item" style="color:var(--danger);" data-action="open-modal" data-modal="confirm-delete" data-payload="删除任务 ${taskDisplayId(t)}">🗑 删除任务</button>
      `;
    } else if (p.type === 'task-subscribers') {
      const t = state.tasks.find(x => x.id === p.id) || state.tasks[0];
      const subs = t.subscribers || [];
      inner = `
        <div class="pop-title">任务订阅者（${subs.length}）</div>
        ${subs.map(s => `<div style="display:flex;align-items:center;justify-content:space-between;padding:6px 10px;font-size:12.5px;"><span style="display:inline-flex;align-items:center;gap:7px;"><span class="avatar avatar-sm ${s.type==='agent'?'avatar-agent':'avatar-human'}">${esc(s.abbr)}</span>${esc(s.name)}</span><span class="status-dot ${s.online?'dot-success':'dot-muted'}"></span></div>`).join('')}
        <div class="pop-sep"></div>
        <button class="pop-item" data-action="td-toggle-sub" data-id="${t.id}">${t.subscribed?'🔕 取消我的订阅':'🔔 订阅此任务动态'}</button>
      `;
    } else if (p.type === 'task-add-field') {
      const t = state.tasks.find(x => x.id === p.id) || state.tasks[0];
      const flds = t.visibleOptFields || [];
      inner = `
        <div class="pop-title">显示 / 添加属性字段</div>
        ${[['priority','优先级'],['dates','开始与截止日期'],['tags','标签']].map(([k,l]) => `<button class="pop-item" data-action="td-toggle-optfield" data-id="${t.id}" data-val="${k}"><span>${l}</span><span>${flds.includes(k)?'✓ 已显示':'+ 显示'}</span></button>`).join('')}
        <div class="pop-sep"></div>
        <button class="pop-item" data-action="open-modal" data-modal="new-task-prop" data-id="${t.id}">+ 新增自定义属性…</button>
      `;
    }
    const posStyle = isMobile ? '' : `left:${Math.min(Math.max(12, p.x), window.innerWidth - 300)}px;top:${Math.min(Math.max(52, p.y), window.innerHeight - 300)}px;`;
    root.innerHTML = `<div class="popover-backdrop ${isMobile?'mobile-sheet':''}" data-action="close-popover-bg"><div class="popover-card" style="${posStyle}">${isMobile?'<div class="sheet-handle"></div>':''}${inner}</div></div>`;
  }

  function renderCmdPalette() {
    const root = document.getElementById('cmdRoot');
    if (!state.cmdOpen) { root.innerHTML = ''; return; }
    const q = state.cmdQuery.trim().toLowerCase();
    const items = [
      ...NAV_GROUPS.flatMap(g => g.items.map(it => ({ type: g.title, label: it.label, action: 'go', page: it.id }))),
      { type: '工作区', label: '管理工作区成员', action: 'modal', modal: 'ws-members' },
      { type: '端态', label: '切换到 Web / 桌面 / 手机版', action: 'set-platform', val: state.platform==='web'?'desktop':state.platform==='desktop'?'mobile':'web' }
    ].filter(x => !q || x.label.toLowerCase().includes(q) || x.type.includes(q));
    root.innerHTML = `<div class="cmd-backdrop" data-action="close-cmd-bg"><div class="cmd-box"><div class="cmd-input-wrap">${ICONS.search}<input class="cmd-input" id="cmdInput" value="${esc(state.cmdQuery)}" placeholder="搜索全部 23 个页面、工作区成员或切换端态…"/><span class="kbd">ESC</span></div><div class="cmd-list">${items.map(it=>`<button class="cmd-item" data-action="cmd-exec" data-ca="${it.action}" data-page="${it.page||''}" data-modal="${it.modal||''}" data-val="${it.val||''}"><span>${esc(it.label)}</span><span class="pill pill-neutral">${it.type}</span></button>`).join('')}</div></div></div>`;
    const inp = document.getElementById('cmdInput');
    if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); inp.addEventListener('input', e => { state.cmdQuery = e.target.value; renderCmdPalette(); }); }
  }

  function renderFabAi() {
    const root = document.getElementById('fabAiRoot');
    if (!root) return;
    if (state.platform === 'mobile') { root.innerHTML = ''; return; }
    const curTask = state.subpage && state.subpage.type === 'task-full'
      ? state.tasks.find(x => x.id === state.subpage.id)
      : null;
    const curPageLabel = (NAV_GROUPS.flatMap(g => g.items).find(i => i.id === state.page)?.label) || state.page;
    const ctxBadge = curTask ? `当前上下文：${taskDisplayId(curTask)}` : `当前页面：${curPageLabel}`;
    root.innerHTML = `
      ${state.fabAiOpen ? `
        <div class="fab-ai-panel">
          <div style="padding:11px 14px;border-bottom:1px solid var(--border-subtle);display:flex;align-items:center;justify-content:space-between;background:#FAF9F6;">
            <div>
              <strong style="font-size:13px;">✨ 问 AgentFlow</strong>
              <div class="muted mono" style="font-size:11px;">${esc(ctxBadge)}</div>
            </div>
            <div style="display:flex;gap:4px;">
              <button class="btn btn-sm btn-ghost" data-action="fab-reset" title="新对话">+</button>
              <button class="btn btn-sm btn-ghost" data-action="fab-toggle" title="最小化">−</button>
            </div>
          </div>
          <div style="flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px;">
            ${state.fabAiMsgs.map(m => `
              <div style="align-self:${m.role==='user'?'flex-end':'flex-start'};max-width:88%;padding:8px 10px;border-radius:10px;font-size:12.5px;line-height:1.5;background:${m.role==='user'?'var(--accent)':'var(--bg-canvas)'};color:${m.role==='user'?'#FFFFFF':'var(--text-primary)'};">
                ${esc(m.text)}
              </div>
            `).join('')}
            <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:4px;">
              ${['总结当前任务进展','诊断最近失败运行','建议下一步子任务'].map(chip => `<button class="btn btn-sm" style="font-size:11px;height:24px;" data-action="fab-send" data-val="${chip}">${chip}</button>`).join('')}
            </div>
          </div>
          <div style="padding:9px 11px;border-top:1px solid var(--border-subtle);display:flex;gap:6px;align-items:center;background:#FFFFFF;">
            <select class="input" id="fabAgentSel" style="height:28px;font-size:11.5px;max-width:118px;">
              ${['架构师 · Codex','发布助手 · Hermes','评审员 · Claude'].map(ag => `<option ${state.fabAiAgent===ag?'selected':''}>${ag}</option>`).join('')}
            </select>
            <input class="input" id="fabAiInput" style="flex:1;height:28px;font-size:12px;" placeholder="基于当前页面提问…" />
            <button class="btn btn-sm btn-primary" data-action="fab-send">发送</button>
          </div>
        </div>
      ` : ''}
      <button class="fab-ai-btn" data-action="fab-toggle" title="打开悬浮上下文助手">✨ 问 AgentFlow</button>
    `;
    const faSel = document.getElementById('fabAgentSel');
    if (faSel) faSel.addEventListener('change', e => { state.fabAiAgent = e.target.value; });
    const faInp = document.getElementById('fabAiInput');
    if (faInp) faInp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); document.querySelector('[data-action="fab-send"]:not([data-val])')?.click(); } });
  }

  function render() {
    const stage = document.getElementById('stage');
    stage.className = `stage mode-${state.platform}`;
    document.querySelectorAll('.platform-btn').forEach(b => { const a = b.dataset.platform === state.platform; b.classList.toggle('active', a); b.setAttribute('aria-selected', String(a)); });
    if (state.platform === 'web') stage.innerHTML = renderWebShell();
    else if (state.platform === 'desktop') stage.innerHTML = renderDesktopShell();
    else stage.innerHTML = renderMobileShell();

    renderDrawer(); renderModal(); renderPopover(); renderCmdPalette(); renderFabAi();

    const wsSel = document.getElementById('wsSelect');
    if (wsSel) wsSel.addEventListener('change', e => { state.workspace = e.target.value; showToast(`已切换工作区：${state.workspace}`); render(); });
    const splitSel = document.getElementById('splitPageSelect');
    if (splitSel) splitSel.addEventListener('change', e => { state.desktopSplitPage = e.target.value; render(); });
    const ps = document.getElementById('projSearchInput');
    if (ps) ps.addEventListener('input', e => { state.projectSearch = e.target.value; render(); document.getElementById('projSearchInput')?.focus(); });
    const as = document.getElementById('agentSearchInput');
    if (as) as.addEventListener('input', e => { state.agentSearch = e.target.value; render(); document.getElementById('agentSearchInput')?.focus(); });
    const ci = document.getElementById('chatInput');
    if (ci) ci.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChatMessage(); } });
    const msf = document.getElementById('monSessionFilter');
    if (msf) msf.addEventListener('change', e => { state.monitorSessionFilter = e.target.value; render(); });
    const afs = document.getElementById('aprFilterSel');
    if (afs) afs.addEventListener('change', e => { state.approvalFilter = e.target.value; render(); });
    const asi = document.getElementById('aprSearchInp');
    if (asi) asi.addEventListener('input', e => { state.approvalSearch = e.target.value; render(); document.getElementById('aprSearchInp')?.focus(); });
    const aas = document.getElementById('auditActSel');
    if (aas) aas.addEventListener('change', e => { state.auditActionFilter = e.target.value; render(); });
    const ads = document.getElementById('auditDaysSel');
    if (ads) ads.addEventListener('change', e => { state.auditDaysFilter = e.target.value; render(); });
    const tsi = document.getElementById('teamSearchInp');
    if (tsi) tsi.addEventListener('input', e => { state.teamSearch = e.target.value; render(); document.getElementById('teamSearchInp')?.focus(); });
    const tts = document.getElementById('teamTaskStSel');
    if (tts) tts.addEventListener('change', e => { state.teamTaskStatusF = e.target.value; render(); });
    const tta = document.getElementById('teamTaskAsgSel');
    if (tta) tta.addEventListener('change', e => { state.teamTaskAssigneeF = e.target.value; render(); });
    const kbs = document.getElementById('kbSearchInp');
    if (kbs) kbs.addEventListener('input', e => { state.kbSearch = e.target.value; render(); document.getElementById('kbSearchInp')?.focus(); });
    const kba = document.getElementById('kbAgentSel');
    if (kba) kba.addEventListener('change', e => { state.kbAgentId = e.target.value; render(); });
    const mls = document.getElementById('memLayerSel');
    if (mls) mls.addEventListener('change', e => { state.memLayerF = e.target.value; render(); });
    const mss = document.getElementById('memStatusSel');
    if (mss) mss.addEventListener('change', e => { state.memStatusF = e.target.value; render(); });
    const mds = document.getElementById('memDomainSel');
    if (mds) mds.addEventListener('change', e => { state.memDomainF = e.target.value; render(); });
    const mfs = document.getElementById('memLifeSel');
    if (mfs) mfs.addEventListener('change', e => { state.memLifeF = e.target.value; render(); });
    const aes = document.getElementById('aclEntitySel');
    if (aes) aes.addEventListener('change', e => { state.aclViewId = e.target.value; render(); });
  }

  // Reactive Task, Team, Project, Knowledge & Memory Select Change Handlers
  document.addEventListener('change', (e) => {
    const t = e.target;
    if (t && t.dataset && t.dataset.taskStatus) {
      applyTaskStatusChange(t.dataset.taskStatus, t.value);
    } else if (t && t.dataset && t.dataset.taskAssignee) {
      applyTaskAssigneeChange(t.dataset.taskAssignee, t.value);
    } else if (t && t.dataset && t.dataset.taskProject) {
      const task = state.tasks.find(x => x.id === t.dataset.taskProject);
      const proj = state.projects.find(p => p.id === t.value);
      if (task) { task.projectId = proj ? proj.id : ''; task.project = proj ? proj.name : '无项目'; showToast(`${taskDisplayId(task)} 所属项目已更新为「${task.project}」`); render(); }
    } else if (t && t.dataset && t.dataset.taskStage) {
      const task = state.tasks.find(x => x.id === t.dataset.taskStage);
      if (task) { task.stage = t.value; showToast(`${taskDisplayId(task)} 阶段已更新为「${t.value}」`); render(); }
    } else if (t && t.dataset && t.dataset.taskPriority) {
      const task = state.tasks.find(x => x.id === t.dataset.taskPriority);
      if (task) { task.priority = t.value; showToast(`${taskDisplayId(task)} 优先级已更新`); render(); }
    } else if (t && t.dataset && t.dataset.teamVis) {
      const tm = state.teams.find(x => x.id === t.dataset.teamVis);
      if (tm) { tm.visibility = t.value; showToast(`团队「${tm.name}」公开范围已更新为${t.value==='public'?'公开':'仅成员可见'}`); render(); }
    } else if (t && t.dataset && t.dataset.projMsVis) {
      const p = state.projects.find(x => x.id === t.dataset.projMsVis);
      if (p && p.memorySpace) { p.memorySpace.visibility = t.value; showToast(`项目记忆空间 ${p.memorySpace.id} 公开范围已更新`); render(); }
    } else if (t && t.dataset && t.dataset.projBoundAgent) {
      const p = state.projects.find(x => x.id === t.dataset.projBoundAgent);
      const ag = state.agents.find(a => a.id === t.value);
      if (p) {
        p.boundAgentId = ag ? ag.id : '';
        p.boundAgent = ag ? ag.name : '未指定';
        if (ag && p.memorySpace && !p.memorySpace.mountedAgents.includes(ag.id)) p.memorySpace.mountedAgents.push(ag.id);
        showToast(ag ? `项目关联 Agent 已设为「${ag.name}」并同步挂载记忆空间` : '已清除项目默认关联 Agent');
        render();
      }
    } else if (t && t.dataset && t.dataset.kbVis) {
      const src = state.kbSources.find(x => x.id === t.dataset.kbVis);
      if (src) { src.visibility = t.value; showToast(`「${src.name}」可见范围已改为${t.value==='public'?'公开可挂载':'仅自己'}`); render(); }
    } else if (t && t.dataset && t.dataset.kbAddTag && t.value) {
      const src = state.kbSources.find(x => x.id === t.dataset.kbAddTag);
      if (src && !(src.tags || []).includes(t.value)) { src.tags = [...(src.tags||[]), t.value]; showToast('已为外部源添加标签'); render(); }
    } else if (t && t.dataset && t.dataset.memVis) {
      const m = state.rsiMemories.find(x => String(x.id) === t.dataset.memVis);
      if (m) { m.visibility = t.value; showToast(`记忆 #${m.id} 公开范围已更新为${t.value==='public'?'公开':'私有'}`); render(); }
    }
  });

  function sendChatMessage(override) {
    const inp = document.getElementById('chatInput');
    const txt = (override != null ? override : (inp ? inp.value : '')).trim();
    if (!txt) return;
    const chat = state.chats.find(c => c.id === state.activeChatId) || state.chats[0];
    chat.messages.push({ id: 'm-' + Date.now(), author: 'Alex（你）', type: 'human', self: true, abbr: 'AL', time: '刚刚', text: txt });
    recordCrossPlatformSync(`发送会话消息「${txt.slice(0, 14)}」→ 经服务端同步三端`);
    if (inp) inp.value = '';
    const useDm = chat.type === 'direct' && (state.decisionModelOverride !== null ? state.decisionModelOverride : state.decisionModelDefault);
    render();
    setTimeout(() => {
      chat.messages.push({
        id: 'r-' + Date.now(), author: chat.type==='group'?'发布助手 · Hermes':chat.agentGroup, type: 'agent',
        runtime: chat.runtime || 'Hermes', abbr: chat.type==='group'?'HM':'CX', time: '刚刚',
        triage: useDm ? '分诊：工作区操作 93%' : undefined,
        runtimeBadge: chat.type==='direct' ? `运行时 · ${chat.runtime}` : undefined,
        text: `已收到「${txt}」${useDm ? '（已启用决策小模型分诊）' : ''}。`
      });
      render();
    }, 350);
  }

  document.addEventListener('click', (e) => {
    if (e.target.closest('select[data-task-status], select[data-task-assignee]')) { e.stopPropagation(); return; }
    const pbtn = e.target.closest('.platform-btn');
    if (pbtn) { state.platform = pbtn.dataset.platform; state.popover = null; state.daemonPopoverOpen = false; render(); return; }
    if (e.target.closest('#openCmdBtn')) { state.cmdOpen = true; state.cmdQuery = ''; renderCmdPalette(); return; }
    const el = e.target.closest('[data-action]');
    if (!el) return;
    if (el.tagName !== 'INPUT') e.stopPropagation();
    const act = el.dataset.action;

    switch (act) {
      case 'go': state.page = el.dataset.page; state.subpage = null; state.popover = null; state.mobileMoreOpen = false; render(); break;
      case 'open-subpage': {
        state.subpage = { type: el.dataset.subpage, id: el.dataset.id };
        if (el.dataset.subpage === 'task-full') state.page = 'tasks';
        else if (el.dataset.subpage === 'project') state.page = 'projects';
        else if (el.dataset.subpage === 'team-detail') state.page = 'teams';
        else if (el.dataset.subpage === 'agent-detail') state.page = 'agents';
        state.drawer = null; state.popover = null; state.mobileMoreOpen = false; render(); break;
      }
      case 'close-subpage': state.subpage = null; render(); break;
      case 'open-drawer': state.drawer = { type: el.dataset.drawer, id: el.dataset.id }; state.popover = null; renderDrawer(); break;
      case 'close-drawer': state.drawer = null; renderDrawer(); break;
      case 'close-drawer-bg': if (e.target === el) { state.drawer = null; renderDrawer(); } break;
      case 'open-modal': state.modal = { type: el.dataset.modal, id: el.dataset.id, payload: el.dataset.payload }; state.popover = null; renderModal(); break;
      case 'close-modal': state.modal = null; renderModal(); break;
      case 'close-modal-bg': if (e.target === el) { state.modal = null; renderModal(); } break;
      case 'open-popover': { const r = el.getBoundingClientRect(); state.popover = { type: el.dataset.pop, id: el.dataset.id, x: r.left, y: r.bottom + 6 }; renderPopover(); break; }
      case 'close-popover-bg': if (e.target === el) { state.popover = null; renderPopover(); } break;
      case 'close-popover-toast': state.popover = null; showToast(el.dataset.msg); renderPopover(); break;
      case 'pick-workspace': state.workspace = el.dataset.val; state.popover = null; showToast(`已切换工作区：${state.workspace}`); render(); break;
      case 'toggle-sidebar': state.sidebarCollapsed = !state.sidebarCollapsed; render(); break;
      case 'toggle-desktop-split': state.desktopSplit = !state.desktopSplit; render(); break;
      case 'toggle-daemon-popover': state.daemonPopoverOpen = !state.daemonPopoverOpen; render(); break;
      case 'mobile-tab': state.mobileMoreOpen = false; state.subpage = null; state.page = el.dataset.page; if (state.page === 'chat') state.mobileChatInThread = false; render(); break;
      case 'mobile-more': state.mobileMoreOpen = !state.mobileMoreOpen; state.subpage = null; render(); break;
      case 'mobile-pick-more': state.mobileMoreOpen = false; state.subpage = null; state.page = el.dataset.page; render(); break;
      case 'proj-tab': state.projectDetailTab = el.dataset.val; render(); break;
      case 'task-view': state.taskView = el.dataset.val; render(); break;
      case 'swimlane-by': state.taskSwimlaneBy = el.dataset.val; render(); break;
      case 'toggle-task-mine': state.taskOnlyMine = !state.taskOnlyMine; render(); break;
      case 'toggle-task-agent': state.taskHasAgent = !state.taskHasAgent; render(); break;
      case 'toggle-task-sched': state.taskScheduledOnly = !state.taskScheduledOnly; render(); break;
      case 'teams-tab': state.teamsTab = el.dataset.val; render(); break;
      case 'team-sec': state.teamDetailSection = el.dataset.val; render(); break;
      case 'agent-tab': state.agentTab = el.dataset.val; render(); break;
      case 'agent-cap-sub': state.agentCapSub = el.dataset.val; render(); break;
      case 'agent-set-sub': state.agentSetSub = el.dataset.val; render(); break;
      case 'agent-goto': state.agentTab = el.dataset.top; if (el.dataset.top === 'cap') state.agentCapSub = el.dataset.sub; else state.agentSetSub = el.dataset.sub; render(); break;
      case 'toggle-plat-prompt': state.showPlatformPrompt = !state.showPlatformPrompt; render(); break;
      case 'toggle-env-reveal': state.revealEnvSecret = !state.revealEnvSecret; render(); break;
      case 'select-chat': { state.activeChatId = el.dataset.id; const c = state.chats.find(x => x.id === state.activeChatId); if (c) c.unread = 0; render(); break; }
      case 'select-chat-mobile': { state.activeChatId = el.dataset.id; const c = state.chats.find(x => x.id === state.activeChatId); if (c) c.unread = 0; state.mobileChatInThread = true; render(); break; }
      case 'chat-back-mobile': state.mobileChatInThread = false; render(); break;
      case 'chat-filter': state.chatFilter = el.dataset.val; render(); break;
      case 'group-tab': state.groupTab = el.dataset.val; render(); break;
      case 'toggle-chat-ctx': state.chatContextOpen = !state.chatContextOpen; render(); break;
      case 'chat-ctx-tab': state.chatContextTab = el.dataset.val; render(); break;
      case 'toggle-continuous-voice': state.continuousVoice = !state.continuousVoice; showToast(state.continuousVoice ? '已开启持续语音' : '已挂断'); render(); break;
      case 'toggle-dm-default': state.decisionModelDefault = !state.decisionModelDefault; showToast(`会话默认使用决策模型：${state.decisionModelDefault ? '已开启' : '已关闭'}`); render(); break;
      case 'toggle-dm-turn': { const cur = state.decisionModelOverride !== null ? state.decisionModelOverride : state.decisionModelDefault; state.decisionModelOverride = !cur; render(); break; }
      case 'reset-dm-override': state.decisionModelOverride = null; showToast('已恢复会话默认决策模型设置'); render(); break;
      case 'insert-mention': { state.popover = null; renderPopover(); const inp = document.getElementById('chatInput'); if (inp) { inp.value = (inp.value ? inp.value + ' ' : '') + el.dataset.val + ' '; inp.focus(); } break; }
      case 'pick-handoff': { const c = state.chats.find(x => x.id === state.activeChatId); if (c) { c.runtime = el.dataset.val; c.subtitle = `私聊 · ${el.dataset.val} · 已交接`; } state.popover = null; showToast(`已接力至 ${el.dataset.val}`); render(); break; }
      case 'consent-approve': case 'consent-single': state.consentResolved = true; showToast('已确认本轮讨论'); render(); break;
      case 'send-chat': sendChatMessage(); break;
      case 'quick-send': sendChatMessage(el.dataset.val); break;
      case 'send-voice-msg': state.modal = null; sendChatMessage('请发布助手同步 WS-104 最新验收进度。'); break;
      case 'tool-filter': state.toolFilter = el.dataset.val; render(); break;
      case 'pick-skill-file': state.selectedSkillFile = el.dataset.val; render(); break;
      case 'open-scene': state.selectedCanvas = el.dataset.val; state.subpage = { type: 'orch-canvas' }; render(); break;
      case 'orch-sub': state.orchSubView = el.dataset.val; render(); break;
      case 'select-node': state.selectedNodeId = el.dataset.id; render(); break;
      case 'cp-tab': state.cpTab = el.dataset.val; render(); break;
      case 'toggle-rsi': { const s = state.rsiSwitches.find(x => x.id === el.dataset.id); if (s) { s.on = !s.on; showToast(`${s.name}已${s.on ? '开启' : '暂停'}`); render(); } break; }
      case 'toggle-auto': { const a = state.automations.find(x => x.id === el.dataset.id); if (a) { a.on = !a.on; recordCrossPlatformSync(`${a.on?'开启':'暂停'}自动化「${a.name}」→ 三端已同步`); render(); } break; }
      case 'sync-toggle-local-cli': {
        state.syncServer.localCliBridge = !state.syncServer.localCliBridge;
        const msg = state.syncServer.localCliBridge
          ? '已开启本机 CLI 运行时桥接（exec-desktop-01 已上报至同步服务端）'
          : '已断开本机 CLI 运行时桥接（exec-desktop-01 已从三端执行池下线）';
        recordCrossPlatformSync(msg);
        showToast(msg); render(); break;
      }
      case 'sync-wake-server': {
        state.syncServer.connected = true;
        state.syncServer.mobileServerActive = true;
        state.syncServer.latencyMs = 19;
        recordCrossPlatformSync(`启动/连接同步服务端 ${state.syncServer.url}（19ms）→ 三端通道已就绪`);
        showToast('同步服务端在线（19ms），已与 Web / 桌面端建立实时通道');
        render(); break;
      }
      case 'sync-save-server': {
        const u = (document.getElementById('syncSrvUrlInp')?.value || '').trim();
        if (!u) { showToast('请输入同步服务端地址'); return; }
        state.syncServer.url = u;
        state.syncServer.connected = true;
        state.syncServer.latencyMs = 21;
        const chk = document.getElementById('syncLocalCliChk');
        if (chk) state.syncServer.localCliBridge = chk.checked;
        const lurl = document.getElementById('syncLocalUrlInp');
        if (lurl && lurl.value.trim()) state.syncServer.localDaemonUrl = lurl.value.trim();
        const rtm = document.getElementById('syncRtModeSel');
        if (rtm) state.syncServer.runtimeMode = rtm.value;
        state.modal = null;
        recordCrossPlatformSync(`已连接同步服务端 ${u}（运行时策略：${state.syncServer.runtimeMode}）`);
        showToast(`✅ 已连接同步服务端 ${u}（21ms）`);
        render(); break;
      }
      case 'exec-set-preferred': {
        const ex = state.executors.find(x => x.id === el.dataset.id);
        if (ex) {
          state.syncServer.preferredExecId = ex.id;
          recordCrossPlatformSync(`默认执行运行时已切换为 ${ex.id}（${ex.hostType==='desktop'?'桌面桥接':'远端服务端提供'}）`);
          showToast(`已选用 ${ex.id} 作为默认执行运行时（三端同步）`);
          render();
        }
        break;
      }
      case 'exec-toggle-accept': {
        const ex = state.executors.find(x => x.id === el.dataset.id);
        if (ex) {
          ex.accepting = !ex.accepting;
          const actTxt = `${ex.accepting ? '恢复' : '暂停'}执行器 ${ex.id} 接单 → Web/桌面/手机已同步`;
          recordCrossPlatformSync(actTxt);
          showToast(`${platformLabel()}：已通过服务端${actTxt}`);
          render();
        }
        break;
      }
      case 'approval-filter': state.approvalFilter = el.dataset.val; render(); break;
      case 'approve-item': { const a = state.approvals.find(x => x.id === el.dataset.id); if (a) { a.status = 'approved'; showToast(`已批准 ${a.id}`); render(); } break; }
      case 'confirm-reject': { const a = state.approvals.find(x => x.id === el.dataset.id); const rs = (document.getElementById('rejectReasonInput')?.value || '').trim(); if (!rs) { showToast('请填写拒绝原因'); return; } if (a) { a.status = 'rejected'; a.reason = rs; } state.modal = null; render(); break; }
      case 'ack-alert': { const al = state.alerts.find(x => x.id === el.dataset.id); if (al) { al.acked = true; render(); } break; }
      case 'ack-all-alerts': state.alerts.forEach(a => a.acked = true); showToast('告警已全部确认'); render(); break;
      case 'mark-inbox-read': state.unreadInbox = 0; showToast('收件箱已全部已读'); render(); break;
      case 'ws-set-tab': state.wsSettingsTab = el.dataset.val; renderModal(); break;
      case 'remove-ws-member': state.wsMembers = state.wsMembers.filter(m => m.id !== el.dataset.id); showToast('已移出工作区成员'); renderModal(); break;
      case 'add-ws-member': { const v = (document.getElementById('addWsEmail')?.value||'').trim(); if (v) { state.wsMembers.push({ id:'u-'+Date.now(), name:v.split('@')[0], email:v, role:'member' }); showToast(`已添加/邀请 ${v}`); renderModal(); } break; }
      case 'move-stage': { const idx = state.stageCatalog.findIndex(s => s.id === el.dataset.id); const delta = Number(el.dataset.val); const target = idx + delta; if (idx >= 0 && target >= 0 && target < state.stageCatalog.length) { const [item] = state.stageCatalog.splice(idx, 1); state.stageCatalog.splice(target, 0, item); render(); } break; }
      case 'add-inline-stage': { const nm = (document.getElementById('inlineStName')?.value||'').trim(); const key = (document.getElementById('inlineStKey')?.value||'').trim() || ('custom_' + Date.now()); if (!nm) { showToast('请输入状态名称'); return; } state.stageCatalog.push({ id:'st-'+Date.now(), key, name:nm, anchor:document.getElementById('inlineStAnchor')?.value||'started', color:'#6D4AFF', dispatch:false }); showToast(`已添加自定义状态「${nm}」`); render(); break; }
      case 'insert-comment-all': { const i = document.getElementById('taskCommentInput'); if (i) { i.value = (i.value ? i.value + ' ' : '') + '@所有人 '; i.focus(); } break; }
      case 'reply-msg': { const [author, text] = (el.dataset.val || '').split('|'); state.replyQuote = { author, text }; render(); break; }
      case 'clear-reply': state.replyQuote = null; render(); break;
      case 'run-task-parse': {
        const raw = (document.getElementById('parserInput')?.value || '').trim();
        state.parserDraft = raw || '分布式任务队列租约防重入与移动端审批推送';
        state.parserPreview = {
          idem: 'idem_' + String(Date.now()).slice(-6),
          raw: state.parserDraft,
          items: [
            { title: '设计数据库分布式租约表与乐观锁 revision 校验', phase: '2-design', assignee: '架构师 · Codex', dep: '无' },
            { title: '实现多副本抢占队列与 Redis 跨节点事件广播', phase: '4-dev', assignee: '发布交付团队', dep: 'T1' },
            { title: '高风险迁移与多节点撤权人工审批验收', phase: '5-test', assignee: 'Alex（你）', dep: 'T2' }
          ]
        };
        showToast('任务解析完成，可预览并确认入库');
        renderDrawer();
        break;
      }
      case 'commit-parsed-tasks': {
        if (!state.parserPreview) return;
        const chgId = 'CHG-' + (213 + state.changes.length);
        state.changes.unshift({
          id: chgId, title: state.parserPreview.raw.slice(0, 26), phase: '3-task', nextPhase: '4-dev', status: 'active',
          progress: `0/${state.parserPreview.items.length}`, updated: '刚刚', gate: '已入库待执行', revision: 'rev-01', leaseNode: 'api-cn-01 (Leader)',
          rawReq: state.parserPreview.raw,
          parsedTasks: state.parserPreview.items.map((it, i) => ({ id: 'T' + (i + 1), title: it.title, mode: it.assignee, status: 'todo' })),
          dbArtifacts: [{ name: '需求解析结构树 (JSON)', ver: 'v1 · MySQL', etag: 'etag:' + state.parserPreview.idem }]
        });
        state.tasks.unshift({
          id: 'WS-' + (120 + state.tasks.length), title: state.parserPreview.items[0].title, status: 'in_progress', triage: 'accepted', priority: 'high',
          project: 'AgentFlow Core', projectId: 'proj-core', assignee: '架构师 · Codex', assigneeType: 'agent', runtime: 'exec-sh-gpu-01 · Codex CLI',
          startDate: '2026-12-03', dueDate: '2026-12-08', scheduled: true, progress: 10, tags: ['任务解析', '分布式'], updated: '刚刚',
          desc: state.parserPreview.raw, props: [{ name: '来源解析单', value: chgId }], children: [], reactions: {}, attachments: [], comments: [], runs: []
        });
        state.parserPreview = null; state.parserDraft = ''; state.drawer = null;
        showToast(`已写入数据库 ${chgId} 并派发至分布式队列`);
        render();
        break;
      }
      case 'submit-new-ws': { const nm = (document.getElementById('newWsName')?.value || '').trim(); if (nm) { state.workspaces.push({ slug: nm.toLowerCase(), name: nm, prefix: nm.slice(0,2).toUpperCase(), role: 'owner', desc: '新建工作区' }); state.workspace = nm.toLowerCase(); } state.modal = null; render(); break; }
      case 'toggle-user-active': {
        const u = state.users.find(x => x.id === el.dataset.id);
        if (u && u.id !== 'admin') { u.active = u.active === false ? true : false; showToast(`用户「${u.name}」已${u.active ? '启用' : '禁用'}`); render(); }
        break;
      }
      case 'submit-user-modal': {
        const id = (document.getElementById('uId')?.value || '').trim() || ('u' + Date.now());
        const name = (document.getElementById('uName')?.value || '').trim() || id;
        const email = (document.getElementById('uEmail')?.value || '').trim();
        const role = document.getElementById('uRole')?.value || 'user';
        const perms = Array.from(document.querySelectorAll('.uPermCb:checked')).map(c => c.value);
        const projects = Array.from(document.querySelectorAll('.uProjCb:checked')).map(c => c.value);
        const ex = state.users.find(u => u.id === el.dataset.id);
        if (ex) { ex.name = name; ex.email = email; ex.role = role; ex.perms = perms; ex.projects = projects; }
        else state.users.push({ id, name, email, role, active: true, projects: projects.length ? projects : ['AgentFlow Core'], perms });
        state.modal = null; showToast('用户配置与显式权限已保存'); render(); break;
      }
      case 'submit-new-group': { const t = (document.getElementById('newGroupTitle')?.value || '').trim() || '新协作群'; const id = 'grp-' + Date.now(); state.chats.push({ id, type:'group', title:t, subtitle:'协作群 · 自动接单', unread:0, members:state.chats[2].members, files:[], decisions:[], messages:[{ id:'i1', author:'发布助手 · Hermes', type:'agent', runtime:'Hermes', abbr:'HM', time:'刚刚', text:`协作群「${t}」已创建。` }] }); state.activeChatId = id; state.modal = null; state.page = 'chat'; state.mobileChatInThread = true; render(); break; }
      case 'save-task-status': { const t = state.tasks.find(x => x.id === el.dataset.id); const s = document.getElementById('drawerTaskStatus'); if (t && s) t.status = s.value; state.drawer = null; render(); break; }
      case 'create-task-submit': { const title = (document.getElementById('newTaskTitle')?.value || '').trim(); if (!title) { showToast('请输入任务标题'); return; } const [at, an, ar] = (document.getElementById('newTaskAssignee')?.value || 'agent|架构师 · Codex|Codex CLI').split('|'); state.tasks.unshift({ id:'WS-'+(116+state.tasks.length), title, status:'todo', triage:'accepted', priority:'medium', project:document.getElementById('newTaskProject')?.value||'AgentFlow Core', projectId:'proj-core', assignee:an, assigneeType:at, runtime:ar, startDate:'', dueDate:'', scheduled:false, progress:0, tags:['新建'], updated:'刚刚', desc:'新建任务', props:[], children:[], reactions:{}, attachments:[], comments:[], runs:[] }); state.drawer = null; state.page = 'tasks'; render(); break; }
      case 'create-proj-submit': {
        const name = (document.getElementById('newProjName')?.value || '').trim();
        if (!name) { showToast('请输入项目名称'); return; }
        const pid = 'proj-' + Date.now();
        state.projects.unshift({
          id: pid, name, slug: name.toLowerCase().replace(/\s+/g,'-'), ownerId: 'admin', owner: 'Alex（你）',
          leadKind: 'member', leadId: 'admin', leadName: 'Alex（你）', boundAgentId: 'ag-codex', boundAgent: '架构师 · Codex',
          visibility: 'private', planningStatus: 'planned', priority: 'medium', startDate: '', dueDate: '',
          desc: document.getElementById('newProjDesc')?.value || '新项目', members: [], resources: [],
          memorySpace: { id: 'MS-' + String(Date.now()).slice(-4), visibility: 'private', mountedAgents: ['ag-codex'], mountedKnowledgeIds: [], entries: [], documents: [] }
        });
        state.drawer = null; state.page = 'projects'; showToast(`项目「${name}」及 1:1 记忆空间已创建`); render(); break;
      }
      case 'create-team-submit': {
        const slug = (document.getElementById('newTeamSlug')?.value || '').trim();
        if (!/^[a-z][a-z0-9-]{1,31}$/.test(slug)) { showToast('slug 须小写字母开头，仅含字母/数字/短横线'); return; }
        const owId = document.getElementById('newTeamOwner')?.value || 'admin';
        const ow = state.users.find(u => u.id === owId);
        state.teams.unshift({
          id: 'tm-' + Date.now(), slug, name: document.getElementById('newTeamName')?.value || slug, status: 'active', visibility: 'private',
          ownerId: owId, leaderAgentId: '', maxMembers: Number(document.getElementById('newTeamMax')?.value || 15), maxAgents: 10,
          desc: document.getElementById('newTeamDesc')?.value || '新建团队', instructions: '',
          humanMembers: [{ id: owId, name: ow ? ow.name : owId, role: 'owner' }], agentMembers: [], assetItems: [], membersStatus: [], leaderEvals: []
        });
        state.drawer = null; showToast(`团队「${slug}」已创建`); render(); break;
      }
      case 'team-act-mode': state.teamActivityMode = el.dataset.val; render(); break;
      case 'team-create-task': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const inp = document.getElementById('teamQuickTaskInp');
        const title = (inp?.value || '').trim();
        if (!title) { showToast('请输入任务标题'); return; }
        state.tasks.unshift({
          id: 'WS-' + (120 + state.tasks.length), title, status: 'todo', triage: 'accepted', priority: 'medium',
          project: 'AgentFlow Core', projectId: 'proj-core', stage: '无阶段', assignee: tm ? tm.name : '核心研发团队', assigneeType: 'team', runtime: '团队协同',
          startDate: '', dueDate: '', scheduled: false, progress: 0, tags: ['团队任务'], updated: '刚刚', createdAt: '今天',
          creator: { name: 'Alex（你）', abbr: 'AL', type: 'human' }, parent: null, visibleOptFields: ['priority'], subscribed: true, subscribers: [], prs: [], sysEvents: [],
          desc: `由团队「${tm ? tm.name : ''}」创建的协作任务。`, props: [], children: [], reactions: {}, attachments: [], comments: [], runs: []
        });
        showToast(`已为团队「${tm ? tm.name : ''}」创建任务`); render(); break;
      }
      case 'team-add-human': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const uid = document.getElementById('teamAddHumanSel')?.value;
        const u = state.users.find(x => x.id === uid);
        if (tm && u && !tm.humanMembers.some(m => m.id === u.id)) {
          tm.humanMembers.push({ id: u.id, name: u.name, role: 'member' });
          showToast(`已将 ${u.name} 添加到团队「${tm.name}」`); render();
        }
        break;
      }
      case 'team-rem-human': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        if (tm) { tm.humanMembers = tm.humanMembers.filter(m => m.id !== el.dataset.val || m.role === 'owner'); showToast('已移除该团队成员'); render(); }
        break;
      }
      case 'team-add-agent': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const aid = document.getElementById('teamAddAgentSel')?.value;
        if (tm && aid && !tm.agentMembers.some(a => a.agentId === aid)) {
          tm.agentMembers.push({ agentId: aid, role: 'member' });
          showToast('已将 Agent 加入团队'); render();
        }
        break;
      }
      case 'team-rem-agent': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        if (tm && el.dataset.val !== tm.leaderAgentId) { tm.agentMembers = tm.agentMembers.filter(a => a.agentId !== el.dataset.val); showToast('已将该 Agent 移出团队'); render(); }
        break;
      }
      case 'team-save-exec': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        if (tm) {
          tm.leaderAgentId = document.getElementById('teamLeaderSel')?.value || '';
          tm.instructions = document.getElementById('teamInstrInp')?.value || '';
          showToast(`已保存团队「${tm.name}」领导者与工作规约`); render();
        }
        break;
      }
      case 'team-dispatch-task': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const tid = document.getElementById('teamDispatchTaskSel')?.value;
        if (!tid) { showToast('请先选择任务'); return; }
        const t = state.tasks.find(x => x.id === tid);
        if (tm && t) {
          t.assigneeType = 'team'; t.assignee = tm.name; t.status = 'in_progress';
          tm.leaderEvals.unshift({ id: Date.now(), agentName: (state.agents.find(a=>a.id===tm.leaderAgentId)?.name || '领导者'), outcome: 'action', taskId: t.id, time: '刚刚', reason: `已接管 ${taskDisplayId(t)} 并拆解生成领导者协调子任务。` });
          showToast(`已将 ${taskDisplayId(t)} 交给团队「${tm.name}」领导者协调`); render();
        }
        break;
      }
      case 'team-claim-asset': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const kind = document.getElementById('teamAssetKindSel')?.value || 'tools';
        const val = (document.getElementById('teamAssetIdInp')?.value || '').trim();
        if (!val) { showToast('请输入资产 ID 或名称'); return; }
        if (tm) { tm.assetItems.push({ id: Math.floor(Math.random()*900)+100, kind, name: val }); showToast(`已挂载资产「${val}」`); render(); }
        break;
      }
      case 'team-release-asset': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const [k, aid] = (el.dataset.val || '').split('|');
        if (tm) { tm.assetItems = tm.assetItems.filter(a => !(a.kind === k && String(a.id) === aid)); showToast('已释放该资产'); render(); }
        break;
      }
      case 'team-set-status': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const st = el.dataset.val;
        if (st === 'archived' && !state.teamConfirmArchive) { state.teamConfirmArchive = true; render(); break; }
        if (tm) { tm.status = st; state.teamConfirmArchive = false; showToast(`团队状态已切换为 ${st}`); render(); }
        break;
      }
      case 'team-transfer-owner': {
        const tm = state.teams.find(x => x.id === el.dataset.id);
        const nid = document.getElementById('teamTransferSel')?.value;
        const chk = document.getElementById('teamTransferChk')?.checked;
        if (!nid || !chk) { showToast('请选择新 Owner 并勾选确认'); return; }
        if (tm) {
          tm.humanMembers.forEach(m => { m.role = m.id === nid ? 'owner' : 'member'; });
          tm.ownerId = nid; showToast('团队 Owner 转让完成'); render();
        }
        break;
      }
      // Project Lead / Bound Agent / Members / 1:1 Memory Space Handlers
      case 'proj-toggle-assign': state.projectDetailTab = 'overview'; state.projEditAssign = !state.projEditAssign; render(); break;
      case 'proj-save-assign': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p) {
          const leadRaw = document.getElementById('projLeadSel')?.value || '';
          if (leadRaw) { const [lk, lid, lnm] = leadRaw.split('|'); p.leadKind = lk; p.leadId = lid; p.leadName = lnm; }
          else { p.leadKind = ''; p.leadId = ''; p.leadName = '未设置'; }
          const agId = document.getElementById('projAgentSel')?.value || '';
          const ag = state.agents.find(a => a.id === agId);
          p.boundAgentId = ag ? ag.id : '';
          p.boundAgent = ag ? ag.name : '未指定';
          if (ag && p.memorySpace && !p.memorySpace.mountedAgents.includes(ag.id)) p.memorySpace.mountedAgents.push(ag.id);
          p.visibility = document.getElementById('projVisSel')?.value || p.visibility;
          state.projEditAssign = false;
          showToast(`项目负责人与关联 Agent 已保存（负责人：${p.leadName} · Agent：${p.boundAgent}）`);
          render();
        }
        break;
      }
      case 'proj-toggle-planning': state.projEditPlanning = !state.projEditPlanning; render(); break;
      case 'proj-save-planning': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p) {
          p.planningStatus = document.getElementById('projPlanSt')?.value || p.planningStatus;
          p.priority = document.getElementById('projPlanPri')?.value || p.priority;
          p.desc = document.getElementById('projPlanDesc')?.value || p.desc;
          state.projEditPlanning = false; showToast('项目规划已保存'); render();
        }
        break;
      }
      case 'proj-add-member': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        const uid = document.getElementById('projAddMemberSel')?.value;
        const u = state.users.find(x => x.id === uid);
        if (!u) { showToast('请选择要添加的用户'); return; }
        if (p) { p.members = p.members || []; if (!p.members.some(m => m.userId === u.id)) p.members.push({ userId: u.id, name: u.name, role: '项目成员' }); showToast(`已添加项目成员 ${u.name}`); render(); }
        break;
      }
      case 'proj-rem-member': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p) { p.members = (p.members || []).filter(m => m.userId !== el.dataset.val); showToast('已移除项目成员'); render(); }
        break;
      }
      case 'proj-toggle-transfer': state.projTransferOpen = !state.projTransferOpen; render(); break;
      case 'proj-transfer-owner': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        const nid = document.getElementById('projTransferSel')?.value;
        const nu = state.users.find(x => x.id === nid);
        if (!nu) { showToast('请选择新拥有者'); return; }
        if (p) {
          const oldId = p.ownerId || 'admin', oldName = p.owner;
          p.ownerId = nu.id; p.owner = nu.name;
          p.members = (p.members || []).filter(m => m.userId !== nu.id);
          if (!p.members.some(m => m.userId === oldId)) p.members.push({ userId: oldId, name: oldName, role: '项目成员' });
          state.projTransferOpen = false; showToast(`项目所有权已转移给 ${nu.name}`); render();
        }
        break;
      }
      case 'proj-ms-toggle-agent': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        const aid = el.dataset.val;
        if (p && p.memorySpace) {
          const idx = p.memorySpace.mountedAgents.indexOf(aid);
          if (idx >= 0) { p.memorySpace.mountedAgents.splice(idx, 1); showToast('已卸载该 Agent 对项目记忆空间的挂载'); }
          else { p.memorySpace.mountedAgents.push(aid); showToast('已双向挂载 Agent ↔ 项目记忆空间'); }
          render();
        }
        break;
      }
      case 'proj-ms-mount-kb': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        const kid = document.getElementById('projMountKbSel')?.value;
        if (!kid) { showToast('请选择要挂载的知识源'); return; }
        if (p && p.memorySpace && !p.memorySpace.mountedKnowledgeIds.includes(kid)) {
          p.memorySpace.mountedKnowledgeIds.push(kid); showToast('已挂载知识资料到项目记忆空间'); render();
        }
        break;
      }
      case 'proj-ms-unmount-kb': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p && p.memorySpace) { p.memorySpace.mountedKnowledgeIds = p.memorySpace.mountedKnowledgeIds.filter(x => x !== el.dataset.val); showToast('已卸载该知识资料引用'); render(); }
        break;
      }
      case 'proj-mem-tab': state.projMemTab = el.dataset.val; state.projMemPreviewDocId = null; render(); break;
      case 'proj-mem-toggle-form': state.projMemShowForm = !state.projMemShowForm; render(); break;
      case 'proj-mem-save-entry': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        const tt = (document.getElementById('projMemTitleInp')?.value || '').trim();
        const ct = (document.getElementById('projMemContentInp')?.value || '').trim();
        if (!tt || !ct) { showToast('请填写标题和内容'); return; }
        if (p && p.memorySpace) { p.memorySpace.entries.unshift({ id: 'me-' + Date.now(), title: tt, content: ct, updated: '刚刚' }); state.projMemShowForm = false; showToast('资料条目已写入项目记忆空间'); render(); }
        break;
      }
      case 'proj-mem-del-entry': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p && p.memorySpace) { p.memorySpace.entries = p.memorySpace.entries.filter(e => e.id !== el.dataset.val); showToast('已删除资料条目'); render(); }
        break;
      }
      case 'proj-mem-upload-doc': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p && p.memorySpace) {
          const n = p.memorySpace.documents.length + 1;
          p.memorySpace.documents.unshift({ id: 'md-' + Date.now(), name: `项目补充设计说明_v${n}`, filename: `project_guide_v${n}.md`, sizeKb: 14.6, chunks: 3, status: 'indexed', desc: '自动切分并入库索引片段', preview: ['[片段 #1] 本文件已解析并写入本项目专属 1:1 记忆空间，所有已挂载 Agent 均可按实时权限检索。'] });
          showToast('文件已上传并完成分块索引'); render();
        }
        break;
      }
      case 'proj-mem-preview-doc': state.projMemPreviewDocId = el.dataset.val || null; render(); break;
      case 'proj-mem-del-doc': {
        const p = state.projects.find(x => x.id === el.dataset.id);
        if (p && p.memorySpace) { p.memorySpace.documents = p.memorySpace.documents.filter(d => d.id !== el.dataset.val); if (state.projMemPreviewDocId === el.dataset.val) state.projMemPreviewDocId = null; showToast('已删除文件及索引片段'); render(); }
        break;
      }
      // Knowledge Base Handlers
      case 'kb-scope': state.kbScope = el.dataset.val; state.kbSearch = ''; render(); break;
      case 'kb-tag-filter': state.kbSelectedTag = el.dataset.val; render(); break;
      case 'kb-rem-tag': {
        const src = state.kbSources.find(s => s.id === el.dataset.id);
        if (src) { src.tags = (src.tags || []).filter(t => t !== el.dataset.val); render(); }
        break;
      }
      case 'kb-upload-mock': {
        state.kbSources.unshift({ id: 'ks-' + Date.now(), agentId: el.dataset.id || state.kbAgentId, name: `上传资料_${state.kbSources.length+1}.md`, sourceType: 'local_file', url: '', status: 'indexed', enabled: true, visibility: 'private', hasCred: false, tags: [], lastTestOk: true, lastTestAt: '刚刚', refreshable: true });
        showToast('本地文件已上传并完成索引'); render(); break;
      }
      case 'kb-test': {
        const src = state.kbSources.find(s => s.id === el.dataset.id);
        if (src) { src.lastTestOk = true; src.lastTestAt = '刚刚 · 连接正常 (42ms)'; showToast(`外部源「${src.name}」连通性测试通过`); render(); }
        break;
      }
      case 'kb-refresh': {
        const src = state.kbSources.find(s => s.id === el.dataset.id);
        if (src) { src.status = 'indexed'; src.lastTestAt = '刚刚 · 索引已刷新'; showToast(`「${src.name}」索引已刷新为最新`); render(); }
        break;
      }
      case 'kb-delete': {
        state.kbSources = state.kbSources.filter(s => s.id !== el.dataset.id);
        state.projects.forEach(p => { if (p.memorySpace) p.memorySpace.mountedKnowledgeIds = p.memorySpace.mountedKnowledgeIds.filter(x => x !== el.dataset.id); });
        showToast('外部知识源已删除'); render(); break;
      }
      case 'kb-submit-source': {
        const nm = (document.getElementById('kbNewName')?.value || '').trim();
        const url = (document.getElementById('kbNewUrl')?.value || '').trim();
        if (!nm || !url) { showToast('请填写名称和 URL'); return; }
        const cfg = (document.getElementById('kbNewCfg')?.value || '').trim();
        state.kbSources.unshift({ id: 'ks-' + Date.now(), agentId: state.kbAgentId || 'ag-codex', name: nm, sourceType: document.getElementById('kbNewType')?.value || 'http_api', url, status: 'indexed', enabled: true, visibility: 'private', hasCred: Boolean(cfg), tags: [], lastTestOk: null, lastTestAt: '', refreshable: false });
        state.modal = null; showToast(`外部源「${nm}」已添加（凭据只写不读）`); render(); break;
      }
      case 'kb-submit-tag': {
        const nm = (document.getElementById('kbNewTagInp')?.value || '').trim();
        if (!nm) { showToast('请输入标签名称'); return; }
        state.kbTags.push({ id: 'kt-' + Date.now(), name: nm });
        state.modal = null; showToast(`标签「${nm}」已创建`); render(); break;
      }
      case 'kb-open-proj-ms': {
        state.projectDetailTab = 'memory'; state.subpage = { type: 'project', id: el.dataset.id }; render(); break;
      }
      // Memory Center (RSI) Handlers
      case 'mem-main-tab': state.memMainTab = el.dataset.val; render(); break;
      case 'mem-toggle-gov': state.memGovOpen = !state.memGovOpen; render(); break;
      case 'mem-toggle-write': state.memShowWrite = !state.memShowWrite; render(); break;
      case 'mem-pick-review': state.memSelectedId = Number(el.dataset.id); render(); break;
      case 'mem-submit-write': {
        const cue = (document.getElementById('mwCue')?.value || '').trim();
        const lesson = (document.getElementById('mwLesson')?.value || '').trim();
        if (!cue || !lesson) { showToast('未入库：no_entry（缺 cue 或 lesson）'); return; }
        const ev = (document.getElementById('mwEvidence')?.value || '').trim();
        const confChk = Boolean(document.getElementById('mwConfChk')?.checked);
        const st = (!ev || confChk) ? 'confounded' : 'promoted';
        const nid = Math.max(100, ...state.rsiMemories.map(m => m.id)) + 1;
        state.rsiMemories.unshift({
          id: nid, layer: document.getElementById('mwLayer')?.value || 'L1', kind: document.getElementById('mwKind')?.value || 'positive',
          domain: document.getElementById('mwDomain')?.value || 'semantic', lifeStatus: 'active', status: st,
          visibility: 'private', ownerId: 'admin', confidence: Number(document.getElementById('mwConf')?.value || 0.85),
          confounded: confChk || !ev, pollutionFlagged: false, sourceSeq: 220, citesSeq: 215,
          cue, lesson, content: (document.getElementById('mwContent')?.value || '').trim(), sourceRef: ev.split('\n')[0] || 'manual', decayScore: 0.05, reviews: []
        });
        state.memSelectedId = nid; state.memShowWrite = false;
        showToast(`记忆 #${nid} 已入库：${st}`); render(); break;
      }
      case 'mem-quarantine': {
        const ref = (document.getElementById('memQuarInp')?.value || '').trim();
        if (!ref) { showToast('请输入 source_ref'); return; }
        let hit = 0;
        state.rsiMemories.forEach(m => { if (m.sourceRef.includes(ref)) { m.status = 'quarantined'; m.pollutionFlagged = true; hit++; } });
        showToast(hit ? `已按来源「${ref}」检疫撤回 ${hit} 条记忆` : `已登记来源「${ref}」检疫规则`); render(); break;
      }
      case 'rsi-reset-breaker': {
        const b = state.rsiBreakers.find(x => x.name === el.dataset.val);
        if (b) { b.status = 'closed'; showToast(`熔断器 ${b.name} 已复位`); render(); }
        break;
      }
      case 'rsi-trip-breaker': {
        const nm = document.getElementById('rsiTripSel')?.value;
        const rs = (document.getElementById('rsiTripReason')?.value || '').trim();
        if (!rs) { showToast('手动熔断必须填写原因（入审计）'); return; }
        const b = state.rsiBreakers.find(x => x.name === nm);
        if (b) { b.status = 'open'; b.detail = rs; showToast(`已手动熔断 ${b.name}（原因已入审计）`); render(); }
        break;
      }
      case 'prop-toggle-surface': state.propShowSurface = !state.propShowSurface; render(); break;
      case 'prop-create-surface': {
        const nm = (document.getElementById('sfNameInp')?.value || '').trim();
        const ps = (document.getElementById('sfPathsInp')?.value || '').split(',').map(x => x.trim()).filter(Boolean);
        if (!nm) { showToast('请输入 surface 名称'); return; }
        if (ps.some(x => x.startsWith('scripts/') || x.startsWith('backend/') || x.startsWith('frontend/src/'))) { showToast('拒绝：scripts/ 与代码层永久禁改'); return; }
        state.rsiSurfaces.push({ id: Date.now(), name: nm, allowEdit: ps.length ? ps : ['prompts/'] });
        state.propShowSurface = false; showToast(`可改面「${nm}」已创建`); render(); break;
      }
      case 'prop-del-surface': state.rsiSurfaces = state.rsiSurfaces.filter(s => String(s.id) !== el.dataset.id); showToast('可改面已删除'); render(); break;
      case 'prop-toggle-create': state.propShowCreate = !state.propShowCreate; render(); break;
      case 'prop-create-submit': {
        const tt = (document.getElementById('prTitleInp')?.value || '').trim();
        const tg = (document.getElementById('prTargetInp')?.value || '').trim();
        if (!tt || !tg) { showToast('请填写提案标题与目标路径'); return; }
        state.rsiProposals.unshift({
          id: 'PR-' + (14 + state.rsiProposals.length), title: tt, dimension: document.getElementById('prDimSel')?.value || 'invariant',
          surfaceName: document.getElementById('prSfSel')?.value || 'agent-prompts', target: tg, status: 'generated',
          budget: { steps: Number(document.getElementById('prStepsInp')?.value || 10), tokens: Number(document.getElementById('prTokInp')?.value || 20000) },
          used: { steps: 0, tokens: 0 }, domainSignoffs: [], gateEvidence: ''
        });
        state.propShowCreate = false; showToast('新提案已创建（需经探针、影子重放与人批发布）'); render(); break;
      }
      case 'prop-record-probe': {
        const p = state.rsiProposals.find(x => x.id === el.dataset.id);
        if (p) { p.status = 'probed'; p.used.steps += Number(document.getElementById('probeSteps-' + p.id)?.value || 4); p.used.tokens += Number(document.getElementById('probeTok-' + p.id)?.value || 6400); showToast(`提案 ${p.id} 探针已记录（弱证据）`); render(); }
        break;
      }
      case 'prop-record-shadow': {
        const p = state.rsiProposals.find(x => x.id === el.dataset.id);
        const gs = document.getElementById('shGolden-' + p.id)?.value;
        if (p) { p.status = 'awaiting_approval'; p.gateEvidence = gs ? 'platform_validated' : 'self_declared'; showToast(`影子重放已记录（${p.gateEvidence}），进入待审批`); render(); }
        break;
      }
      case 'prop-signoff': {
        const p = state.rsiProposals.find(x => x.id === el.dataset.id);
        if (p && !p.domainSignoffs.includes('Alex（你）')) { p.domainSignoffs.push('Alex（你）'); showToast(`已为领域提案 ${p.id} 会签`); render(); }
        break;
      }
      case 'prop-publish': {
        const p = state.rsiProposals.find(x => x.id === el.dataset.id);
        if (!p) break;
        if (state.propConfirmPublishId !== p.id) { state.propConfirmPublishId = p.id; render(); break; }
        p.status = 'published'; state.propConfirmPublishId = null; showToast(`提案 ${p.id} 已人批发布`); render(); break;
      }
      case 'create-agent-submit': { const name = document.getElementById('newAgName')?.value || '新 Agent'; state.agents.unshift({ id:'ag-'+Date.now(), name, slug:'agent-new', ver:'v1', runtime:document.getElementById('newAgRt')?.value||'Codex CLI', model:'auto-discovered', team:'核心研发团队', domain:'core-engineering', status:'healthy', tasks:0, tokenSoft:800000, tokenHard:1000000, ioFilter:'none', concurrency:2, timeout:300, accessVis:'全工作区', accessRun:'全工作区', tools:[], openers:[], prompt:document.getElementById('newAgPrompt')?.value||'', roleDef:'', sop:'', cliArgs:[], memories:[] }); state.drawer = null; render(); break; }
      case 'react-task': { const t = state.tasks.find(x => x.id === el.dataset.id); if (t) { t.reactions[el.dataset.emoji] = (t.reactions[el.dataset.emoji] || 0) + 1; render(); } break; }
      case 'post-task-comment': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const i = document.getElementById('taskCommentInput');
        if (t && i && i.value.trim()) {
          t.comments.push({ id:'cm-'+Date.now(), author:'Alex（你）', abbr:'AL', type:'human', online:true, time:'刚刚', resolved:false, reactions:{}, text:i.value.trim(), replies:[] });
          showToast('评论已发布并推送给订阅者');
          render();
        }
        break;
      }
      case 'td-toggle-pin': {
        const id = el.dataset.id;
        const idx = state.tdPinnedTasks.indexOf(id);
        if (idx >= 0) { state.tdPinnedTasks.splice(idx, 1); showToast(`已取消固定 ${taskDisplayId(id)}`); }
        else { state.tdPinnedTasks.push(id); showToast(`已将 ${taskDisplayId(id)} 固定到侧边栏`); }
        state.popover = null; render(); break;
      }
      case 'td-toggle-insp': state.tdInspectorOpen = !state.tdInspectorOpen; render(); break;
      case 'td-toggle-insp-sec': state.tdInspCollapsed[el.dataset.val] = !state.tdInspCollapsed[el.dataset.val]; render(); break;
      case 'td-toggle-histruns': state.tdShowHistRuns = !state.tdShowHistRuns; render(); break;
      case 'td-toggle-sysevents': state.tdSysEventsOpen = !state.tdSysEventsOpen; render(); break;
      case 'td-toggle-run-steps': state.tdExpandedRuns[el.dataset.val] = !state.tdExpandedRuns[el.dataset.val]; render(); break;
      case 'td-toggle-thread': state.tdCollapsedThreads[el.dataset.val] = !state.tdCollapsedThreads[el.dataset.val]; render(); break;
      case 'td-edit-title': state.tdEditingTitle = true; state.tdEditingDesc = false; render(); document.getElementById('tdTitleInput')?.focus(); break;
      case 'td-edit-desc': state.tdEditingDesc = true; state.tdEditingTitle = false; render(); document.getElementById('tdDescInput')?.focus(); break;
      case 'td-cancel-edit': state.tdEditingTitle = false; state.tdEditingDesc = false; render(); break;
      case 'td-save-title': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const v = (document.getElementById('tdTitleInput')?.value || '').trim();
        if (t && v) { t.title = v; t.updated = '刚刚'; showToast('任务标题已行内保存'); }
        state.tdEditingTitle = false; render(); break;
      }
      case 'td-save-desc': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const v = (document.getElementById('tdDescInput')?.value || '').trim();
        if (t && v) { t.desc = v; t.updated = '刚刚'; showToast('任务描述已保存'); }
        state.tdEditingDesc = false; render(); break;
      }
      case 'td-toggle-sub': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        if (t) { t.subscribed = !t.subscribed; showToast(t.subscribed ? '已订阅该任务动态通知' : '已取消订阅该任务'); }
        state.popover = null; render(); break;
      }
      case 'td-react-cm': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const cm = t && t.comments.find(c => c.id === el.dataset.val);
        if (cm) { cm.reactions = cm.reactions || {}; cm.reactions['👍'] = (cm.reactions['👍'] || 0) + 1; render(); }
        break;
      }
      case 'td-resolve-cm': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const cm = t && t.comments.find(c => c.id === el.dataset.val);
        if (cm) { cm.resolved = !cm.resolved; showToast(cm.resolved ? '已将该讨论标记为已解决' : '已重新打开该讨论'); render(); }
        break;
      }
      case 'td-post-reply': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const cm = t && t.comments.find(c => c.id === el.dataset.val);
        const inp = document.getElementById('replyInp-' + el.dataset.val);
        if (cm && inp && inp.value.trim()) {
          cm.replies = cm.replies || [];
          cm.replies.push({ id:'rp-'+Date.now(), author:'Alex（你）', abbr:'AL', type:'human', time:'刚刚', text:inp.value.trim() });
          showToast('已回复该讨论线程');
          render();
        }
        break;
      }
      case 'td-retry-run': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        if (t) {
          const rid = 'run-' + String(Date.now()).slice(-4);
          t.runs.unshift({
            id: rid, trigger: '失败重试（Alex）', agent: '架构师 · Codex', abbr: 'CX', model: 'gpt-5.2-codex',
            status: 'running', duration: '0m 05s', modelTime: '0m 04s', toolTime: '1s', stepsCount: 2,
            tokens: '42K', totalTokensNum: 42000, inputTok: '32K', outputTok: '4K', cacheRead: '6K', cacheWrite: '0', cost: '$0.00',
            filesDiff: '准备中', cmdsCount: 1, branch: 'agent/' + t.id.toLowerCase(), time: '刚刚',
            tools: ['worktree_reset', 'task_retry'],
            steps: [{ ts: '+00:02', kind: 'cmd', label: 'exec_command · git worktree prune && checkout', detail: '已重新分配远端执行器租约 exec-sh-gpu-01' }]
          });
          state.modal = null;
          showToast(`已基于 ${el.dataset.val} 重试运行，新批次 ${rid} 已入队`);
          render();
        }
        break;
      }
      case 'td-runlog-filter': state.tdRunLogFilter = el.dataset.val; renderModal(); break;
      case 'td-jump': {
        const target = document.getElementById(el.dataset.val);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
        break;
      }
      case 'td-remove-parent': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        if (t) { t.parent = null; showToast('已移除父任务关联'); render(); }
        break;
      }
      case 'td-set-parent': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        if (t) { t.parent = { id: 'WS-100', title: '分布式交付主线 · Q4 收敛', done: 6, total: 12 }; showToast(`已关联父任务 ${taskDisplayId('WS-100')}`); render(); }
        break;
      }
      case 'td-toggle-optfield': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        if (t) {
          t.visibleOptFields = t.visibleOptFields || [];
          const idx = t.visibleOptFields.indexOf(el.dataset.val);
          if (idx >= 0) t.visibleOptFields.splice(idx, 1); else t.visibleOptFields.push(el.dataset.val);
        }
        state.popover = null; render(); break;
      }
      case 'td-submit-subtask': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        const title = (document.getElementById('subTaskTitleInp')?.value || '').trim();
        if (!title) { showToast('请输入子任务标题'); return; }
        const asg = document.getElementById('subTaskAssigneeSel')?.value || '架构师 · Codex';
        const stg = Number(document.getElementById('subTaskStageSel')?.value || 3);
        if (t) {
          const cid = `${t.id}-${t.children.length + 1}`;
          t.children.push({ id: cid, title, status: 'in_progress', stage: stg, assignee: asg });
          showToast(`已创建子任务 ${taskDisplayId(cid)}（${asg} 已入队）`);
        }
        state.modal = null; render(); break;
      }
      case 'fab-toggle': state.fabAiOpen = !state.fabAiOpen; renderFabAi(); break;
      case 'fab-reset': state.fabAiMsgs = [{ role: 'agent', text: '已开启新上下文对话，请告诉我你想分析的任务或运行记录。' }]; renderFabAi(); break;
      case 'fab-send': {
        const inp = document.getElementById('fabAiInput');
        const txt = (el.dataset.val || (inp ? inp.value : '')).trim();
        if (!txt) return;
        state.fabAiMsgs.push({ role: 'user', text: txt });
        const curTask = state.subpage && state.subpage.type === 'task-full' ? state.tasks.find(x => x.id === state.subpage.id) : null;
        const reply = curTask
          ? `【${state.fabAiAgent} · ${taskDisplayId(curTask)}】已检索该任务 ${curTask.runs.length} 次运行与 ${curTask.comments.length} 条讨论：当前进度 ${curTask.progress}%，建议优先核对失败批次的重试日志与关联 PR 状态。`
          : `【${state.fabAiAgent}】已收到「${txt}」，可随时打开具体任务详情页让我直接诊断运行日志与用量。`;
        state.fabAiMsgs.push({ role: 'agent', text: reply });
        renderFabAi(); break;
      }
      case 'add-mock-att': { const t = state.tasks.find(x => x.id === el.dataset.id); if (t) { t.attachments.push({ name:`file_${t.attachments.length+1}.png`, size:'128 KB' }); render(); } break; }
      case 'confirm-mark-done': {
        const t = state.tasks.find(x => x.id === el.dataset.id);
        if (t) {
          t.status = 'done'; t.progress = 100; t.updated = '刚刚';
          t.runs.forEach(r => { if (r.status === 'running') r.status = 'done'; });
          showToast(`${taskDisplayId(t.id)} 验收证据已提交，状态切为「已完成」并归档`);
        }
        state.modal = null; render(); break;
      }
      case 'submit-reassign': { const t = state.tasks.find(x => x.id === el.dataset.id); const [at, an, ar] = (document.getElementById('reassignSel')?.value || '').split('|'); if (t && an) { t.assigneeType = at; t.assignee = an; t.runtime = ar; } state.modal = null; render(); break; }
      case 'submit-scx-child': state.modal = null; showToast('已创建 SCX-01 来源快照子任务'); render(); break;
      case 'save-edge': { const ed = state.dagEdges.find(x => x.id === el.dataset.id); const s = document.getElementById('edgeStrategySel'); if (ed && s) { ed.strategy = s.value; ed.label = s.value; } state.drawer = null; render(); break; }
      case 'confirm-apply-diff': { if (!(document.getElementById('applyReason')?.value||'').trim()) { showToast('请填写部署原因'); return; } state.subpage = null; showToast('已部署至调度队列'); render(); break; }
      case 'confirm-agent-delete': { if (!(document.getElementById('delAgentReason')?.value||'').trim()) { showToast('请填写审计原因'); return; } state.subpage = null; showToast('已记录删除前置检查'); render(); break; }
      case 'set-sample-label': { const s = state.labelSamples.find(x => x.id === el.dataset.id); if (s) { s.label = el.dataset.val; s.verified = true; render(); } break; }
      case 'gen-pat': state.pats.unshift({ id:'pat-'+Date.now(), name:'新建 PAT', prefix:'af_pat_e71b…', scope:'full', expires:'90 天后' }); renderDrawer(); break;
      case 'revoke-pat': state.pats = state.pats.filter(p => p.id !== el.dataset.id); renderDrawer(); break;
      case 'confirm-generic-modal': state.modal = null; showToast(`已完成：${el.dataset.payload}`); render(); break;
      case 'mon-tab': state.monitorTab = el.dataset.val; render(); break;
      case 'dm-orch-toggle': {
        state.decisionOrchestrator.enabled = !state.decisionOrchestrator.enabled;
        showToast(state.decisionOrchestrator.enabled ? '内置决策调度 Agent 已开启（多模型将自动选模调用）' : '已暂停自动选模调度');
        render(); break;
      }
      case 'dm-orch-toggle-edit': state.decisionOrchestrator.editOpen = !state.decisionOrchestrator.editOpen; render(); break;
      case 'dm-orch-save': {
        state.decisionOrchestrator.purpose = document.getElementById('dmOrchPurpose')?.value || state.decisionOrchestrator.purpose;
        state.decisionOrchestrator.strategy = document.getElementById('dmOrchStrat')?.value || state.decisionOrchestrator.strategy;
        const sysAg = state.agents.find(a => a.id === state.decisionOrchestrator.agentId);
        if (sysAg) sysAg.prompt = state.decisionOrchestrator.purpose;
        state.decisionOrchestrator.editOpen = false;
        showToast('内置决策调度 Agent 职责与选模规约已保存');
        render(); break;
      }
      case 'dm-orch-preset': {
        state.decisionOrchestrator.simInput = el.dataset.val;
        const inp = document.getElementById('dmOrchSimInp');
        if (inp) inp.value = el.dataset.val;
        // auto run sim immediately for snappy UX
        document.querySelector('[data-action="dm-orch-sim"]')?.click();
        break;
      }
      case 'dm-orch-sim': {
        const txt = (document.getElementById('dmOrchSimInp')?.value || state.decisionOrchestrator.simInput || '').trim();
        state.decisionOrchestrator.simInput = txt;
        const healthy = state.decisionModels.filter(m => m.health === 'healthy');
        let picked = healthy[0] || state.decisionModels[0];
        let intent = 'route', conf = '0.93', reason = '匹配到任务派发与候选 Agent 路由职责，域内本地模型优先命中。', fb = '置信 < 0.75 → cloud-escalate-mini → 最低负载确定性路由';
        if (/润色|改写|翻译|英文|中文/.test(txt)) {
          picked = healthy.find(m => m.bindings.includes('simple_task')) || picked;
          intent = 'simple_task'; conf = '0.96';
          reason = '识别为白名单单句文本加工意图，自动命中低延迟简单任务决策模型。';
          fb = '超长/多句或失败 → 转回 Agent 常规运行时';
        } else if (/高风险|迁移|生产|裁决|审批|门禁/.test(txt)) {
          picked = healthy.find(m => m.track === 'cloud') || picked;
          intent = 'risk_escalation'; conf = '0.91';
          reason = '检测到高风险变更/门禁语义，内部调度 Agent 按策略直接升级至云端高置信决策模型。';
          fb = '超时 > 300ms → 强制人工 HITL 审批门';
        }
        state.decisionOrchestrator.simResult = {
          modelName: picked ? picked.name : 'deterministic-fallback',
          intent, confidence: conf, latency: picked && picked.probeMs ? `${picked.probeMs}ms` : '12ms',
          reason, fallbackChain: fb
        };
        showToast(`内置调度 Agent 自动选中：${state.decisionOrchestrator.simResult.modelName}`);
        render(); break;
      }
      case 'dm-register': {
        const nm = (document.getElementById('dmRegName')?.value || '').trim();
        if (!nm) { showToast('模型名称不能为空'); return; }
        const purpose = (document.getElementById('dmRegPurpose')?.value || '').trim() || '通用决策小模型（待补充职责说明供调度 Agent 精准匹配）';
        state.decisionModels.unshift({ id:'dm-'+Date.now(), name:nm, track:document.getElementById('dmRegTrack')?.value||'local', kind:document.getElementById('dmRegKind')?.value||'Q4_K_M', domain:'当前用户所有域', purpose, baseUrl:document.getElementById('dmRegUrl')?.value||'http://llm-pool:8080/v1', health:'unprobed', probeMs:null, p95Ms:null, bindings:[], threshold:0.75, escalated:0, fallback:0, versions:[] });
        showToast(`已登记「${nm}」并写入职责说明（默认未探测、未绑定）`); render(); break;
      }
      case 'dm-toggle-bind': {
        const m = state.decisionModels.find(x => x.id === el.dataset.id);
        const k = el.dataset.val;
        if (m) { m.bindings = m.bindings.includes(k) ? m.bindings.filter(b => b !== k) : [...m.bindings, k]; showToast(`${m.name} 用途「${k}」已${m.bindings.includes(k)?'开启':'关闭'}`); render(); }
        break;
      }
      case 'dm-save-thr': {
        const m = state.decisionModels.find(x => x.id === el.dataset.id);
        const v = Number(document.getElementById('dmThr-' + el.dataset.id)?.value);
        if (m && Number.isFinite(v) && v >= 0 && v <= 1) { m.threshold = v; showToast(`置信阈值已保存为 ${v}`); render(); } else showToast('阈值须在 0–1 之间');
        break;
      }
      case 'dm-reprobe': {
        const m = state.decisionModels.find(x => x.id === el.dataset.id);
        if (m) { m.health = 'healthy'; m.probeMs = 46; if (m.p95Ms == null) m.p95Ms = 88; showToast(`${m.name} 探测通过 (46ms)`); render(); }
        break;
      }
      case 'dm-ver-act': {
        const [mid, vid, actType] = (el.dataset.id || '').split('|');
        const m = state.decisionModels.find(x => x.id === mid);
        if (m) {
          m.versions.forEach(v => { if (v.state === 'production') v.state = 'retired'; if (v.id === vid) v.state = 'production'; });
          showToast(actType === 'promote' ? '已探测并将候选版本切为生产' : '已回滚到所选历史版本');
          render();
        }
        break;
      }
      case 'ft-toggle-domain': state.ftDomainEnabled = !state.ftDomainEnabled; showToast(`域微调策略：${state.ftDomainEnabled?'已显式开启':'已关闭'}`); render(); break;
      case 'ft-tab': state.ftTab = el.dataset.val; render(); break;
      case 'ft-pick-base': state.ftRecipe.baseModelId = el.dataset.val; render(); break;
      case 'ft-rec-toggle': {
        const [grp, rawId] = (el.dataset.val || '').split('|');
        const arr = grp === 'cap' ? state.ftRecipe.capIds : grp === 'kb' ? state.ftRecipe.kbIds : state.ftRecipe.memIds;
        const val = grp === 'mem' ? Number(rawId) : rawId;
        const idx = arr.indexOf(val);
        if (idx >= 0) arr.splice(idx, 1); else arr.push(val);
        render(); break;
      }
      case 'ft-launch-recipe': {
        const rec = state.ftRecipe;
        const bm = state.ftBaseModels.find(m => m.id === rec.baseModelId) || state.ftBaseModels[0];
        const tn = (document.getElementById('ftRecipeName')?.value || rec.taskName || 'custom_ft_v1').trim();
        const method = document.getElementById('ftRecipeMethod')?.value || rec.method;
        const rank = Number(document.getElementById('ftRecipeRank')?.value || rec.rank);
        rec.taskName = tn; rec.method = method; rec.rank = rank;
        if (!rec.capIds.length && !rec.kbIds.length && !rec.memIds.length) { showToast('请至少勾选一项功能、知识库或记忆语料'); return; }
        const bid = 17 + state.ftBatches.length;
        state.ftBatches.unshift({
          id: bid, taskName: tn, baseModel: bm.name, method: `${method.toUpperCase()} (r=${rank})`,
          caps: rec.capIds.length, kb: rec.kbIds.length, sessions: state.ftSources.conversations.filter(c=>c.allowed).length, memories: rec.memIds.length,
          fp: 'ft_' + String(Date.now()).slice(-6), engine: `LLaMA-Factory ${method.toUpperCase()}`, hwOk: true, status: 'registered',
          acc: null, ece: null, agree: null, verdict: 'pending', reason: `已冻结三源语料快照（功能 ${rec.capIds.length} · 知识库 ${rec.kbIds.length} · 记忆 ${rec.memIds.length}），等待启动训练`
        });
        state.ftTab = 'batches';
        showToast(`已基于 ${bm.name} 创建三源融合微调批次 #${bid}`);
        render(); break;
      }
      case 'acl-kind': {
        state.aclViewKind = el.dataset.val;
        const opts = getAclEntityOptions(state.aclViewKind);
        state.aclViewId = (opts[0] && opts[0].id) || '';
        render(); break;
      }
      case 'acl-toggle-matrix': state.aclMatrixOpen = !state.aclMatrixOpen; render(); break;
      case 'ft-create-batch': {
        const tn = (document.getElementById('ftNewTask')?.value || '').trim();
        if (!tn) { showToast('请输入任务名'); return; }
        state.ftBatches.unshift({ id: 17 + state.ftBatches.length, taskName: tn, baseModel: document.getElementById('ftNewBase')?.value||'Qwen/Qwen3.5-2B', sessions: 6, memories: 4, fp: 'new_' + String(Date.now()).slice(-6), engine: 'LLaMA-Factory LoRA', hwOk: true, status: 'registered', acc: null, ece: null, agree: null, verdict: 'pending', reason: '已登记，等待启动训练' });
        showToast(`已登记微调批次「${tn}」`); render(); break;
      }
      case 'ft-run-batch': {
        const b = state.ftBatches.find(x => String(x.id) === el.dataset.id);
        if (b) { b.status = 'trained'; b.reason = 'LoRA 训练完成，可运行三指标评测'; showToast(`批次 #${b.id} 训练完成`); render(); }
        break;
      }
      case 'ft-eval-batch': {
        const b = state.ftBatches.find(x => String(x.id) === el.dataset.id);
        if (b) { b.status = 'evaluated'; b.acc = 94.8; b.ece = 0.032; b.agree = 92.5; b.verdict = 'promote'; b.reason = 'BoolQ 64 + 冒烟 12 + 个人回放评测全部通过'; showToast(`批次 #${b.id} 三指标评测通过`); render(); }
        break;
      }
      case 'ft-reg-candidate': {
        const m = state.decisionModels[0];
        m.versions.push({ id:'v-'+Date.now(), name:`${m.name}-ft-${el.dataset.id}`, kind:'ft', state:'candidate', batch:el.dataset.id, fp:'cand_'+String(Date.now()).slice(-6), acc:95.2, ece:0.029 });
        showToast('已登记为决策模型候选版本（可切生产/回滚）'); state.ftTab = 'versions'; render(); break;
      }
      case 'ft-toggle-src': {
        const [tp, sid] = (el.dataset.id || '').split('|');
        const list = tp === 'conv' ? state.ftSources.conversations : state.ftSources.memories;
        const item = list.find(x => String(x.id) === sid);
        if (item) { item.allowed = !item.allowed; showToast(item.allowed ? '已授权该来源用于训练' : '已撤回授权（清空快照）'); render(); }
        break;
      }
      case 'ft-toggle-es': { const es = state.ftEvalSets.find(x => x.id === el.dataset.id); if (es) { es.selected = !es.selected; render(); } break; }
      case 'ft-create-es': { const nm = (document.getElementById('ftEsName')?.value||'').trim() || '自定义冻结评测集'; state.ftEvalSets.push({ id:'es-'+Date.now(), name:nm, cases:10, frozen:true, selected:true }); showToast(`已创建并冻结「${nm}」`); render(); break; }
      case 'submit-approval-modal': {
        const a = state.approvals.find(x => x.id === el.dataset.id);
        const cm = (document.getElementById('aprModalComment')?.value || '').trim();
        if (a) { a.status = el.dataset.val; a.reason = cm || (el.dataset.val==='approved'?'已批准':'已拒绝'); }
        state.modal = null; showToast(`审批 ${el.dataset.id} 已处理`); render(); break;
      }
      case 'save-task-prefix': {
        const pfx = (document.getElementById('secPrefixInp')?.value || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 10);
        if (!pfx) { showToast('前缀不能为空'); return; }
        state.securityConfig.taskPrefix = pfx;
        showToast(`全局任务编号前缀已更新为 ${pfx}（全站任务已同步）`); render(); break;
      }
      case 'save-sec-config': {
        state.securityConfig.tokenSoft = Number(document.getElementById('secSoftInp')?.value || 80000);
        state.securityConfig.tokenHard = Number(document.getElementById('secHardInp')?.value || 100000);
        state.securityConfig.gatePre = document.getElementById('secPreInp')?.value || '';
        state.securityConfig.gatePost = document.getElementById('secPostInp')?.value || '';
        state.securityConfig.ioFilter = document.getElementById('secIoSel')?.value || 'none';
        state.securityConfig.auditEnabled = Boolean(document.getElementById('secAuditChk')?.checked);
        showToast('✅ 安全策略默认值已保存并广播至分布式节点'); render(); break;
      }
      case 'toast-save': showToast(el.dataset.msg); break;
      case 'open-cmd': state.cmdOpen = true; state.cmdQuery = ''; renderCmdPalette(); break;
      case 'close-cmd-bg': if (e.target === el) { state.cmdOpen = false; renderCmdPalette(); } break;
      case 'cmd-exec': {
        state.cmdOpen = false;
        if (el.dataset.ca === 'go') { state.page = el.dataset.page; state.subpage = null; state.mobileMoreOpen = false; }
        else if (el.dataset.ca === 'modal') state.modal = { type: el.dataset.modal };
        else if (el.dataset.ca === 'set-platform') state.platform = el.dataset.val;
        render(); break;
      }
    }
  });

  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); state.cmdOpen = !state.cmdOpen; state.cmdQuery = ''; renderCmdPalette(); }
    else if (e.key === 'Escape') {
      if (state.cmdOpen) { state.cmdOpen = false; renderCmdPalette(); }
      else if (state.popover) { state.popover = null; renderPopover(); }
      else if (state.modal) { state.modal = null; renderModal(); }
      else if (state.drawer) { state.drawer = null; renderDrawer(); }
      else if (state.daemonPopoverOpen) { state.daemonPopoverOpen = false; render(); }
    }
  });

  render();
})();
