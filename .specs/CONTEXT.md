# CONTEXT.md — AgentFlow 项目上下文

> 自动生成：2026-07-06 · I-intel-scan（**已作废的快照**）
> 证据来源：grep / find / wc -l / sqlite3
>
> ⛔ **本文件是 2026-07-06 的代码扫描快照，此后产品定位、数据模型、术语与竞品判断全部重写过（现为 v20）。仓库路径、表数、功能描述均已过时——不要引用。**
> **现行上下文请读**：`.specs/product-design/INDEX.md`（文档索引）· `PRODUCT-DESIGN.html` **v20**（设计）· `.specs/platform-evolution/RULINGS.md`（现行口径）· `STATE.md`（代码基线 `4ac819bf`）。

---

## 1. 项目概览

- **项目名**：AgentFlow
- **定位**：通用 Agent 编排与管控平台 — 可视化监控面板 + Agent 编排 + 对话中心
- **仓库路径**：`/home/malizhi/project/agentflow`

---

## 2. 技术栈（证据驱动）

| 层 | 技术 | 证据 |
|---|---|---|
| 前端框架 | React 18 + TypeScript 5.5 + Vite 5.4 | `frontend/package.json` |
| UI 库 | Tailwind CSS 3.4 + Tremor 3.18 | `frontend/package.json` |
| 状态管理 | Zustand 4.5 | `frontend/src/stores/*.ts` (11 个 store) |
| 可视化画布 | React Flow (@xyflow/react) 12.x | `frontend/package.json` |
| 代码编辑器 | CodeMirror 6 | `frontend/package.json` |
| 图表 | Recharts 2.15 | `frontend/package.json` |
| 后端框架 | FastAPI 0.110+ (Python 3.10+) | `backend/main.py` |
| ORM | SQLAlchemy 2.0 | `backend/database.py` |
| 数据库 | SQLite（本地体验档）/ MySQL（真实部署权威库 · 裁定⑦：可计量追踪数据一律 MySQL） | `backend/database.py`, `backend/storage/` |
| 缓存 | Redis 5.0（可选） | 环境变量 `REDIS_URL` |

---

## 3. 代码规模（2026-07-06 精确扫描）

| 指标 | 数量 | 扫描命令 |
|---|---|---|
| 后端 .py 文件（排除 .venv, __pycache__） | **112** | `find backend/ -name '*.py' -not -path '*/.venv/*' -not -path '*/__pycache__/*' \| wc -l` |
| 后端 .py 文件（排除 tests） | 97 | `find backend/ -name '*.py' -not -path '*/.venv/*' -not -path '*/tests/*' \| wc -l` |
| API 路由模块 | **27** (28 文件含 __init__.py) | `ls backend/routes/*.py` |
| API 端点总数 | **153** | `grep -c '@router\.\(get\|post\|...\)' routes/*.py \| paste -sd+ \| bc` |
| ORM 模型 | **15** (16 文件含 __init__.py) | `ls backend/models/*.py` |
| 业务服务 | **25** (26 文件含 __init__.py) | `ls backend/services/*.py` |
| 引擎模块 | **4** (5 文件含 __init__.py) | `ls backend/engine/*.py` |
| 数据库表 | **21** | `sqlite3 platform.db ".tables"` |
| 前端 .tsx/.ts（排除 node_modules） | **96** | `find frontend/src/ -name '*.tsx' -o -name '*.ts' -not -path '*/node_modules/*' \| wc -l` |
| 页面 | **32** | `ls frontend/src/pages/*.tsx \| wc -l` |
| Zustand Store | **11** | `ls frontend/src/stores/*.ts \| wc -l` |
| 组件 | **28** | `ls frontend/src/components/*.tsx \| wc -l` |
| 连线策略类型 | **13** | `backend/engine/yaml_schema.py` enum |
| 连线 Edge 组件 | **13** | `frontend/src/components/edges/index.ts` |
| 后端测试文件 | **7** | `ls backend/tests/*.py` (排除 __init__.py) |
| 前端测试文件 | **5** | `ls frontend/src/__tests__/*` |
| 测试文件总计 | **12** | 7 + 5 |

---

## 4. API 路由详情

### 4.1 路由文件 → 端点数量

| 路由文件 | 端点数 | 前缀 | 说明 |
|---|---|---|---|
| `admin_api.py` | 11 | `/api/admin` | 管理功能（用户管理等） |
| `agent_knowledge_api.py` | 11 | `/api/agents` | Agent 知识库 CRUD |
| `agents_api.py` | 7 | `/api/agents` | Agent CRUD + 运行 |
| `alerts_api.py` | 4 | `/api/alerts` | 🆕 告警管理 |
| `artifact.py` | 2 | `/api/artifact` | 产物文档查看 |
| `assembly_api.py` | 3 | `/api/assembly` | 工作流组装 |
| `audit_api.py` | 3 | `/api/audit` | 审计日志 |
| `auth_api.py` | 10 | `/api/auth` | 认证 + 用户管理 |
| `change_detail.py` | 1 | `/api/changes` | Change 详情 |
| `changes.py` | 1 | `/api/changes` | Change 列表 |
| `channel_api.py` | 8 | `/api/channel` | 渠道管理 + OAuth |
| `chat_api.py` | 4 | `/api/chat` | 对话中心 |
| `control_plane_api.py` | 7 | `/api/control-plane` | 🆕 Agent 控制面 |
| `domain_api.py` | 9 | `/api/domains` | 🆕 域管理 |
| `gateway_api.py` | 2 | `/api/gateway` | 🆕 网关管理 |
| `git_safety.py` | 1 | — | Git 安全检查 |
| `health.py` | 1 | `/api/health` | 健康检查 |
| `metrics_api.py` | 15 | `/api/metrics` | 指标聚合 + 链追踪 |
| `orchestration_api.py` | 12 | `/api/orchestration` | 编排 CRUD + validate/apply |
| `projects_api.py` | 9 | `/api/projects` | 项目管理 |
| `roles_api.py` | 4 | `/api/roles` | 角色 CRUD |
| `roles_custom_api.py` | 5 | `/api/roles` | 自定义角色 |
| `runtime_api.py` | 6 | `/api/runtime` | 运行时状态 |
| `search.py` | 1 | — | 搜索 |
| `token_usage.py` | 1 | — | Token 统计 |
| `tools_api.py` | 8 | `/api/tools` | 工具库 CRUD |
| `workflows_api.py` | 7 | `/api/workflows` | 工作流 CRUD + 发布/执行 |
| **合计** | **153** | | |

> 🆕 = README.md 中未列出的路由（4 个：alerts, control_plane, domain, gateway）

---

## 5. 数据模型（ORM）

### 5.1 模型文件清单（15 个，排除 __init__.py）

| 文件 | 对应数据库表 |
|---|---|
| `agent.py` | `agents` |
| `agent_memory.py` | `agent_memories` |
| `agent_probe.py` 🆕 | `agent_probes` |
| `channel_config.py` | `channel_configs` |
| `conversation.py` | `conversations` |
| `domain.py` 🆕 | `domains` |
| `knowledge_source.py` | `knowledge_sources` |
| `message.py` | `messages` |
| `metrics.py` | `metrics_raw`, `session_metrics` |
| `orchestration.py` | `orchestration_instances`, `orchestration_templates`, `topology_snapshots` |
| `project.py` | `projects` |
| `role_custom.py` | `custom_roles` |
| `scheduler_queue.py` 🆕 | `scheduler_queue`, `scheduling_queue` |
| `tool.py` | `tools` |
| `workflow.py` | `workflows`, `workflow_snapshots` |

> 🆕 = 3 个 README 未列出的新模型

### 5.2 数据库表清单（21 个）

```
agent_memories     agent_probes       agents             channel_configs
conversations      custom_roles       domains            knowledge_sources
messages           metrics_raw        orchestration_instances
orchestration_templates  projects    scheduler_queue    scheduling_queue
session_metrics    tools              topology_snapshots trace_spans
workflow_snapshots workflows
```

---

## 6. 业务服务层

### 6.1 服务文件清单（25 个，排除 __init__.py）

| 文件 | 职责 |
|---|---|
| `agent_probe_service.py` 🆕 | Agent 探针服务 |
| `alert_service.py` 🆕 | 告警服务 |
| `audit_service.py` | 审计服务 |
| `channel_adapter.py` | 渠道适配器（抽象层） |
| `chat_service.py` | 对话服务 |
| `encryption_service.py` | 加密服务 |
| `gate_resolver.py` | 门禁解析 |
| `host_metrics.py` 🆕 | 主机指标采集 |
| `k8s_routing_service.py` 🆕 | K8s 路由服务 |
| `llm_providers.py` 🆕 | LLM 提供商抽象 |
| `metrics_scheduler.py` | 指标调度 |
| `metrics_service.py` | 指标服务 |
| `oauth_dingtalk.py` | 钉钉 OAuth |
| `oauth_feishu.py` | 飞书 OAuth |
| `oauth_mock.py` | OAuth Mock 开发模式 |
| `oauth_provider.py` | OAuth 抽象基类 |
| `orchestration_parser.py` | 编排 YAML 解析 |
| `runtime_tracer.py` | 运行时追踪 |
| `runtime_watcher.py` | 文件系统监控 |
| `scheduler_service.py` 🆕 | 调度服务 |
| `security_service.py` | 安全服务 |
| `snapshot_service.py` | 快照服务 |
| `template_service.py` | 模板服务 |
| `tool_service.py` | 工具服务 |

> 🆕 = 6 个 README 未列出的新服务

### 6.2 渠道适配器子模块

`backend/services/adapters/` 包含 5 个适配器：
- `feishu.py` — 飞书
- `dingtalk.py` — 钉钉
- `slack.py` — Slack
- `telegram.py` — Telegram
- `smtp_email.py` — 邮件

---

## 7. 编排引擎

| 文件 | 职责 |
|---|---|
| `reconcile_loop.py` | 声明式调度控制循环 |
| `scheduler.py` | 优先级调度器 |
| `yaml_schema.py` | YAML Schema 校验 + 13 种连线策略 enum |
| `gate_registry.py` | 安全闸门注册 |

---

## 8. 前端页面清单（32 个）

| 页面文件 | 功能 |
|---|---|
| `Home.tsx` | 仪表盘首页 |
| `Detail.tsx` | Change 详情 |
| `LoginPage.tsx` | 登录页 |
| `OrchestrationPage.tsx` | 编排画布 |
| `OrchestrationListPage.tsx` | 编排列表 |
| `OrchDocPage.tsx` | 编排 YAML 文档 |
| `ConversationCenter.tsx` | 对话中心 |
| `AgentBuilder.tsx` | Agent 创建向导 |
| `AgentDetail.tsx` | Agent 详情 |
| `AgentControlPlane.tsx` 🆕 | Agent 控制面 |
| `ProjectManager.tsx` | 项目管理 |
| `ProjectDetail.tsx` | 项目详情 |
| `Roles.tsx` | 角色列表 |
| `RoleDetail.tsx` | 角色详情 |
| `RoleMarket.tsx` | 角色市场 |
| `MonitoringDashboard.tsx` | 监控仪表盘 |
| `Runtime.tsx` | 运行时监控 |
| `AuditLog.tsx` | 审计日志 |
| `SecurityPage.tsx` | 安全设置 |
| `DocEditor.tsx` | 文档编辑器 |
| `AssemblyView.tsx` | 工作流组装视图 |
| `AlertsPage.tsx` 🆕 | 告警页面 |
| `SpecsEditor.tsx` 🆕 | Specs 编辑器 |
| `TemplateMarket.tsx` 🆕 | 模板市场 |
| `ToolDetail.tsx` 🆕 | 工具详情 |
| `ToolMarket.tsx` 🆕 | 工具市场 |
| `UserCenter.tsx` 🆕 | 用户中心 |
| `UserManagement.tsx` 🆕 | 用户管理 |
| `WorkflowCreate.tsx` 🆕 | 工作流创建 |
| `WorkflowDetail.tsx` 🆕 | 工作流详情 |
| `WorkflowEditor.tsx` 🆕 | 工作流编辑器 |
| `WorkflowList.tsx` 🆕 | 工作流列表 |

> 🆕 = 12 个 README 未列出的新页面

---

## 9. 前端组件清单（28 个）

| 组件文件 | 功能 |
|---|---|
| `OrchestrationCanvas.tsx` | 拓扑画布（React Flow） |
| `EdgeEditor.tsx` | 连线配置面板 |
| `TopologyMonitor.tsx` | 拓扑监控 |
| `TraceViewer.tsx` | 调用链追踪 |
| `ChatWindow.tsx` | 聊天窗口 |
| `ChannelConfig.tsx` | 渠道配置 |
| `QrScanModal.tsx` | 扫码弹窗 |
| `YamlEditor.tsx` | YAML 编辑器 |
| `AgentNodePool.tsx` | Agent 节点池 |
| `EntityMonitor.tsx` | 实体监控 |
| `EntityBreakdownPanel.tsx` | 实体拆解面板 |
| `ArtifactTab.tsx` | 产物页 |
| `GateTab.tsx` | 门禁页 |
| `TaskTab.tsx` | 任务页 |
| `StatsTab.tsx` | 统计页 |
| `HealthTab.tsx` | 健康页 |
| `WorkflowTab.tsx` | 工作流页 |
| `ChangeCard.tsx` | Change 卡片 |
| `ConfirmDialog.tsx` | 确认弹窗 |
| `UserSelect.tsx` | 用户选择 |
| `ErrorBoundary.tsx` | 错误边界 |
| `ProjectSwitcher.tsx` | 项目切换 |
| `SearchBar.tsx` | 搜索栏 |
| `TabNav.tsx` | Tab 导航 |
| `TopBar.tsx` | 顶栏 |
| `AgentProbePanel.tsx` 🆕 | Agent 探针面板 |
| `ReconcileConsole.tsx` 🆕 | Reconcile 控制台 |
| `SchedulerConfig.tsx` 🆕 | 调度配置 |

> 🆕 = 3 个 README 未列出的新组件

---

## 10. Zustand Store 清单（11 个）

| Store 文件 | 职责 |
|---|---|
| `auth.ts` | 认证状态 |
| `agents.ts` | Agent 状态 |
| `changes.ts` | Change 状态 |
| `chat.ts` | 对话状态 |
| `metrics.ts` | 指标状态 |
| `orchestration.ts` | 编排状态 |
| `projects.ts` | 项目状态 |
| `tools.ts` | 工具状态 |
| `workflows.ts` | 工作流状态 |
| `controlPlane.ts` 🆕 | 控制面状态 |
| `domains.ts` 🆕 | 域管理状态 |

> 🆕 = 2 个 README 未列出的新 Store

---

## 11. 连线策略（13 种 — 已验证）

**来源**：`backend/engine/yaml_schema.py:82` 和 `frontend/src/components/edges/index.ts`

| # | 策略 | 前端 Edge 组件 | 后端 Schema 支持 |
|---|---|---|---|
| 1 | sequential | `SequentialEdge.tsx` | ✅ |
| 2 | pipeline | `PipelineEdge.tsx` | ✅ |
| 3 | parallel | `ParallelEdge.tsx` | ✅ |
| 4 | fan-out | `FanOutEdge.tsx` | ✅ |
| 5 | fan-in | `FanInEdge.tsx` | ✅ |
| 6 | map-reduce | `MapReduceEdge.tsx` | ✅ |
| 7 | fork | `ForkEdge.tsx` | ✅ |
| 8 | condition | `ConditionEdge.tsx` | ✅ |
| 9 | master-slave | `MasterSlaveEdge.tsx` | ✅ |
| 10 | event-trigger | `EventTriggerEdge.tsx` | ✅ |
| 11 | human-approval | `HumanApprovalEdge.tsx` | ✅ |
| 12 | retry-fallback | `RetryFallbackEdge.tsx` | ✅ |
| 13 | dead-letter | `DeadLetterEdge.tsx` | ✅ |

**验证结论**：README 声称"13 种连线策略"与实际代码一致 ✅

---

## 12. 测试文件

### 后端测试（7 个）
```
backend/tests/test_agent_channel.py
backend/tests/test_agent_channel_supplement.py
backend/tests/test_api_integration.py
backend/tests/test_edge_cases.py
backend/tests/test_llm_providers.py
backend/tests/test_round6_api_edges.py
backend/tests/test_round7_security.py
```

### 前端测试（5 个）
```
frontend/src/__tests__/ChannelConfig.test.tsx
frontend/src/__tests__/ChatWindow.test.tsx
frontend/src/__tests__/ConversationCenter.test.tsx
frontend/src/__tests__/chat-store.test.ts
frontend/src/__tests__/frontend-edge-cases.test.tsx
```

**总计：12 个测试文件** — 与 README 一致 ✅

---

## 13. 关键发现

1. **README 严重过时**：大多数数字低于实际代码规模，代码库在 README 编写后持续增长
2. **新增功能模块**：Agent 控制面（Control Plane）、域管理（Domains）、告警系统（Alerts）、K8s 路由、LLM 提供商抽象、主机指标采集
3. **前端大幅扩展**：页面从 20 → 32，新增工作流编辑器/列表/创建/详情、工具市场/详情、用户中心/管理、模板市场、Specs 编辑器等
4. **13 种连线策略**前后端一致，是 README 中少数准确的数字
5. **12 个测试文件**数量准确
6. **数据库 21 张表**，结构完整

---

## 14. 既有文档

| 文档 | 路径 | 状态 |
|---|---|---|
| `CLAUDE.md` | 仓库根 | 存在 |
| `README.md` | 仓库根 | 存在（部分过时） |
| `CONTEXT.md` | `.specs/` | 本次创建 |
| `AGENTS.md` | — | 不存在 |
| `.cursor/rules/` | — | 不存在 |

---

*扫描日期：2026-07-06 · 工具：grep + find + wc -l + sqlite3*

## web-delivery-acceptance 域语言（2026-11-04）

本节仅适用于本 change；上文 2026-07-06 扫描数字仍为已作废快照，不作为本次覆盖分母。

**术语**
- **接口操作**：一个实际挂载的 HTTP 方法与路径组合；同路径不同方法分别计数。
- **页面操作**：用户在实际可达页面可执行的一次按钮、表单、标签、菜单、链接或状态动作；同页面不同动作分别计数。
- **复杂项目路径**：负责人创建与配置、参与者处理任务、操作者执行、负责人查看结果的一组顺序操作；它只覆盖实际走到的清单行。
- **独立用例**：未进入复杂项目路径但仍属 v1 的接口或页面操作对应的单独验收行。
- **覆盖分母**：当前运行版本中全部非微调接口操作与可达页面操作；未测和阻塞仍留在分母，不计通过。

**已锁决策**
- 本次“微调”指产品微调工厂、批次 GET/POST 及其流程步骤，三层一致排除；视觉优化单独排除。
- 全接口、全页面及复杂项目三项均属 v1；项目路径不能替代未串入操作的独立用例。
- 证据中的秘密数据不得留存；成员与项目数据只保留验收所需脱敏片段，使用隔离环境及最小权限身份。

**默认行为**
- 缺少环境、权限、外部依赖或契约证据时标为阻塞/未测/待裁定，不判通过。
- 只读、健康、流式和拒绝请求按各自契约验收，不默认要求 2xx 或数据库写入。

**本次需求门修订后的术语与边界**
- **操作行（B-ID）**：一次页面控件动作及其身份、前置、具体可见结果、失败提示和流程归属；动态列表同一控件按状态/权限分支分别验收。
- **流程行（C-ID）**：复杂项目自然路径中的一次用户操作，关联一个 B-ID、适用的 I-ID、持久状态和同一操作日志；不能用整个 C3/C5 代替行级结果。
- **路径秘密**：放在 Webhook URL 或 OAuth 回调中的 token、UUID、签名和临时代码；证据、请求记录与访问日志只保留路径模板和掩码值。
- **验收证据生命周期**：隔离工作区内仅授权验收人员可见；结案时删除原始响应、截图和临时日志，只保留脱敏摘要与缺陷索引。已有批准期限以该期限为准；没有期限时结案前裁定，不能无限期留原始证据。
- **已锁决策**：安全通过须有带时间和版本的实际依赖风险扫描结果；未处置高危/严重发现项或扫描失败不计通过。
- **流程顺序**：工具、工作流、Agent 和编排先备齐；负责人打开项目创建表单，填写名称与需求、选择 Agent 和编排后才提交同一项目。成员、任务和执行操作在创建后进行。
- **B/C 双向归属**：C 行只引用同一次页面动作的 B 行；身份、P-ID、动作、I-ID 调用链和可见结果必须一致。`前置` B 行按一次独立操作判定；同一 B 行可在不同身份/时点复用，归属列须列出全部 C-ID。
- **多接口页面动作**：同一次操作触发多个请求时，B/C 行列出完整有序 I-ID 链，每个请求单独核对日志与结果；缺一项即该行不通过。
- **项目关联证据**：复杂项目验收以 C1.2 项目 ID、C4.2 任务 ID、C5.1 运行 ID 为共同锚点；全局列表中同一负责人、相近时间或最新记录均不能单独证明归属。缺少任一必需关联时对应行标阻塞并登记缺口。
- **配置输入顺序**：工具创建后逐项填写工作流名称、描述并添加该工具节点；Agent 名称、运行时、模型逐项确认；编排名称及含该 Agent 的 YAML 逐项填写、验证、应用；项目表单选择时须看到目标 Agent 与工作流的真实绑定，缺绑定即阻塞。
- **全局页面归属**：全局会话、自动化、监控、告警和审计各自保留独立用例；项目详情 Agent/会话及项目监控为项目对应结果。全局告警或审计若无法以项目/运行标识关联，则项目端到端告警/审计结果不通过，不能用任意全局记录代替。
- **挂载调用链**：导航或打开详情页的一次操作包括该页挂载时发出的全部列表/候选/指标请求；每个请求需有可见结果或明确失败态及独立日志。B/C 一致仅证明工件内部对齐，实际请求以浏览器验收复核。
- **导航请求归属**：B-008、B-207～B-231 的 I-ID 为进入页面时的候选挂载请求；即使页面另有“刷新”操作，首次挂载请求仍归属导航行。各请求分别核对结果、失败提示和同次日志；条件触发或轮询请求按实际触发时点单独核对，运行请求差异必须登记。
- **绑定前置阻塞**：项目选 Agent 前须能证明该 Agent 与目标工作流真实绑定。当前 P-13 编排引用只读，缺可复现绑定入口；记缺陷 WD-REQ-01，C3.9 及完整项目配置链阻塞，不能以 YAML 引用或同名替代。
- **项目结果关联**：会话、回放、指标、告警、审计各自须按适用的项目 ID、任务 ID、运行 ID 核对；全局列表的同负责人或相近时间不构成证据。告警可为项目级无告警结果，但仍须可核对项目与运行；缺关联分别在 C6.3/C6.4 登记 WD-REQ-02/03 并阻塞。
- **Agent 管控挂载金标集**：进入 Agent 管控页时，金标集卡片的 I-113 属 B-214 同次挂载调用链；列表字段、零条空态、读取失败提示及该请求日志均须分别核对，读取失败不可判为空集成功。
- **接口用例分母**：当前非微调接口共 275 个不同方法与路径操作；附录 C 流程覆盖 34 个 I-ID，其余 241 个 I-ID 必须逐项建立独立用例。该口径以 REQUIREMENT.md 附录 A/C 的静态矩阵实跑为准，清单文字与矩阵不一致时不得通过需求门。

**本次定向关联口径（2026-11-04，待需求门复审）**
- **产品项目 ID / 产品任务 ID / 产品运行 ID**：分别标识 `projects.id`、`work_items.id` 和一次项目执行；三者须有可查询的产品级归属，项目状态不是一次运行 ID。
- **平台 Agent 运行 ID**：`work_item_runs.run_id`，标识任务侧 Agent/人运行；与产品运行 ID 是不同命名空间，只有显式映射才能称作同一次运行。
- **隔离验收映射**：仅用合成环境的一次操作回执、持久记录、页面/接口和日志索引连接证据；不能替代用户可见的项目任务、会话、指标、告警或审计归属。
- **已锁决策**：本 change 的 v1 仍以已批准 CHANGE 的现有能力验收为准；产品级新增关联与产品运行属于待 0-change 范围决策的候选，不得由需求文档单方锁为 v1。独立运行不得冒充项目执行；零会话/指标/告警不虚构记录 ID。若批准新增关联，零告警须有覆盖该运行的检测口径、时间窗与零条结果。
- **关联读取安全边界**：候选项目/任务/运行映射及会话、回放、指标、告警、审计列表，无论 URL 是否带资源 ID，都要对异项目身份与伪造、混配 ID 验证拒绝；零结果也不得泄露目标存在性，日志只留掩码 ID。
- **默认行为**：静态缺口、待运行取证、实际失败三态分开。T01 审批前不得把静态调研判为功能通过或失败；获批后才按单步 AC 记录真实结果。

## small-model-decisions 域语言（2026-09-22）

**术语**
- **决策模型（System One）**：不生成文本、只输出「带校准概率的类型化决策」的小模型；三型 = Choice（N 选 1）/ Bool（真假概率）/ Score（有序档位分布）。出处 Jev（TypeSafe AI 2026）与社区复刻（Jev-Style-Qwen3.5-2B）。
- **直通路由**：现状的「标签匹配 + 最小连接数」确定性路由。**决策模型未显式绑定时，一切流量走的都是它。**
- **两步制启用**：登记（模型进目录、连通）≠ 启用（按用途逐个绑定：路由决策/对话分诊/简单任务派发）。两个开关独立，全默认关。
- **升级回退（escalated / decision_fallback）**：低置信转大模型 / 决策服务失败转直通路由，两个动作都是审计事件名。
- **微调工厂**：平台编排本机 LLaMA-Factory 用域内对话+记忆数据训练专属决策模型的能力总称；引擎由使用方自装，平台只出任务台账。
- **三指标自测**：准确率 / ECE（校准误差，越小越好）/ 与前一生产版本决策一致率——过门槛才可切生产，门槛在状态转换层校验。
- **简单任务白名单**：服务端枚举的窄任务集（建文件、单句加工类），唯一允许小模型直接产出的通道；枚举外禁止派发。

**已锁决策**
- 显式选择原则：用户不指定/未配置 = 决策模型零介入（AC-0 为铁律，用户原话入账）。
- 微调数据边界：域内隔离 + 域 owner 显式开关 + PII 脱敏 + 可回放台账；默认关，403 引导。
- 硬件基线按消费级：微调 2B LoRA 需显存 ≥8GB 或统一内存 ≥16GB；本地推理 Q4 1.3GB 级不设门槛；不满足=灰显明说，不降级硬撑。
- 评测默认门槛 accuracy ≥80% 且 ECE ≤0.05（对齐 Jev 复刻公开量级），域可改、改动入审计。
- 版本/能力检测用能力探测不用版本号硬判（multica 纪律的同款应用）。

### small-model-decisions · E 层追加（2026-09-22）
- **机器画像**：参谋对本机硬件/后端能力的 ≤5s 探测结果，存本机、默认不上传。
- **环境参谋 / 部署方案库**：画像→匹配→分层部署方案的向导，**只出方案零执行**；方案库是数据（新引擎/新档位加数据不改码）。
- **只出方案**（原"白名单代执行"2026-09-22 被用户撤销）：参谋交付可复制命令/可下载脚本/操作路径，不装不下不写配置；连通状态靠只读再探测刷新。
- **已锁决策**：画像测不出 = 只推云 API 档+手动方案并明写缺因，禁止猜测凑方案；机器画像默认不上传（用户确认）；参谋零执行。
