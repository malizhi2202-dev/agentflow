# AgentFlow 前后端全栈开发落地总方案（基于现网源码逐行核实版）

> **更新时间**：2026-12-04  
> **文档职责**：这是源码差距与实施建议，不是产品设计基线，也不是已完成清单。交互目标以冻结的三端 v1.1 设计与原型为准；代码现状以标注日期的源码扫描为准。
> **编制基准**：初次逐文件扫描的版本为 `backend/`（304 个 `.py` / 55 路由 / 154 张表 / 迁移至 `209`）、`frontend/src/`（42 个页面文件 / 21 个 Store / 50 个组件 / 93 个测试文件）及 `scripts/`（`runtime-daemon.py` / `runtime_executor.py` / `agentflow_cli.py`）。2026-12-04 当前工作区另含尚未提交的迁移 `210` 与三端通信基础改动；下表单列这些增量。旧扫描数量不作为当前完整度指标。

## 〇、当前实施状态（2026-12-04 工作区扫描）

以下状态针对当前工作区源码，包含未提交改动；不表示已合并、已部署或已通过验收。更细的模块级现状与缺口仍见下文。此次文档更新没有运行产品测试或浏览器验收。

| 波次 / 能力 | 当前状态 | 已核对事实 |
|---|---|---|
| Wave 1：同步服务端与共享运行时后端 | **部分落地 · 未提交 · 待验收** | 工作区已有 migration `210_sync_server_and_shared_runtimes`、共享运行时注册/接单状态、`POST /api/runtimes/{id}/accepting`、`GET /api/sync/status` 和手机端 CLI 注册/daemon 上报拒绝逻辑。 |
| Wave 1：前端远端服务端与端态基础 | **部分落地 · 未提交 · 未接完** | `workspaceContext.ts` 会改写 API 基址并添加端态头；已新增 `apiClient.ts`、`syncStore.ts`、同步设置弹窗和手机导航组件。`App.tsx` 尚未挂载这些组件，现有导航仍为 7 组。 |
| Wave 1：全局 `/api/watch` 实时同步 | **未确认接通** | 后端路由存在；当前 `App.tsx`/Store 未发现全局 EventSource 订阅和按事件分发刷新接线。 |
| Wave 1：桌面端应用壳 | **未开始** | 当前仓库未发现 `desktop/` Tauri 应用。 |
| Wave 2–4：任务、ACL、决策、微调、群聊与治理差距 | **尚未按新版目标收口** | 下文列出现有能力与目标差距；逐项实施前应回查源码，不能仅凭本蓝图宣称完成。 |
| Wave 5：打包与同版终验 | **未开始** | 依赖前三端实现和完整验收。 |

> **状态用语**：已实现 = 源码行为已核实；部分落地 = 只有所列子项存在；待验收 = 本次没有行为/测试证据；计划 = 蓝图目标，不能作为代码现状引用。当前工作区改动须保留“未提交”标记。

---

## 一、历史文档与现网代码的 6 处关键认知校准（防踩坑必读）

在写任何新代码前，先对齐 **「历史文档写过什么 ↔ 现网代码真实长什么样 ↔ v1.1 冻结原型最终要什么」**，避免重复开发已有字段或漏掉真正的断头路：

| # | 模块 | 易误判点 | **现网代码真实状态（源码核实）** | **实际需要做的开发动作** |
|---|---|---|---|---|
| 1 | **团队 vs 小队** | 以为 `teams` 还没合并 `squads` | [`backend/models/teams.py:30-82`](../backend/models/teams.py#L30-L82) **已实装** `leader_agent_id`、`legacy_squad_id`、`instructions`、`visibility`、`TeamAgentMember`；[`Teams.tsx:141-554`](../frontend/src/pages/Teams.tsx#L141-L554) **已只展示「团队空间」5 分区** | **无需再建团队合并迁移**；只需清理前端残余小队调用（[`ProjectDetail.tsx:49`](../frontend/src/pages/ProjectDetail.tsx#L49) `/api/squads`、[`App.tsx:165`](../frontend/src/App.tsx#L165) `kind:'squad'`、[`stores/teams.ts`](../frontend/src/stores/teams.ts)），并把 `Teams.tsx:396` 裸填数字「资产 ID」改为可视化资源/知识挂载选择器 |
| 2 | **任务运行 Token 用量** | 以为后端没有单次 Run 的 Token/缓存/费用字段 | [`backend/models/collab.py:210-216`](../backend/models/collab.py#L210-L216)（迁移 `171`）**已在 `work_item_runs` 落齐 7 列**（`usage_input/output/cache_read/cache_write/cost_usd_ticks/provider/model`），**但 `WorkItemRun.to_dict()`（223–246 行）漏了这 7 列没序列化返回！** | 后端只需补齐 `to_dict()` 序列化 + 任务级聚合端点；前端 [`TaskDetail.tsx`](../frontend/src/pages/TaskDetail.tsx) 补「用量明细弹窗」与 3 级运行卡片 |
| 3 | **前端页面数量（42 vs 23）** | 以为 `frontend/src/pages/` 42 个文件都在用 | [`App.tsx`](../frontend/src/App.tsx) 实际挂载一级页 23 个 + 详情子页 9 个；另有 **8 个孤儿页面完全未在 `App.tsx` 引用**：[`EnvAdvisor.tsx`](../frontend/src/pages/EnvAdvisor.tsx)、[`Isolation.tsx`](../frontend/src/pages/Isolation.tsx)、`AssemblyView.tsx`、`RoleMarket.tsx`、`RoleDetail.tsx`、`WorkflowList/Create/Detail.tsx` | 将 `EnvAdvisor.tsx` 收编为 `DecisionModels.tsx` 内的「环境参谋」抽屉；将 `Isolation.tsx` 收编进 `SecurityPage.tsx` 高级执行隔离分区；其余 6 个旧宇宙孤儿页归档下线 |
| 4 | **知识库与记忆的三套分裂存储** | 以为知识库和记忆中心已经打通四主体权限 | 后端实际分三套独立表：① `knowledge_sources`（强绑 `agent_id NOT NULL`，[`models/knowledge_source.py:16`](../backend/models/knowledge_source.py#L16)）+ [`knowledge_mounts_api.py`](../backend/routes/knowledge_mounts_api.py)（已有 Project/Agent 挂载 API，**但 [`KnowledgeBase.tsx:7-13`](../frontend/src/pages/KnowledgeBase.tsx#L7-L13) 完全没接，页首注释明写“无权限端点/未接入”**）；② 项目 `memory_spaces`（仅 `ProjectDetail` 和 `AgentDetail` 可见）；③ RSI `memories`（[`Memory.tsx`](../frontend/src/pages/Memory.tsx) 唯一展示源） | 解耦 `knowledge_sources.agent_id` 允许工作区/项目/团队级独立知识源；新建统一四主体（`user/project/team/agent`）ACL 授权服务与前端通用权限抽屉，打通 `KnowledgeBase.tsx` 与 `Memory.tsx` |
| 5 | **服务端本机运行时 vs 远程 Daemon** | 以为 `/api/runtimes` 已包含服务端自身运行时 | [`routes/runtimes_api.py:29-36`](../backend/routes/runtimes_api.py#L29-L36) `/api/runtimes` **只返回外部 daemon 上报行**；服务端本机 CLI `_host_cli_options()`（313–351 行）只塞在 `/api/agent-runtime-options` 里用负数假 ID（`-1, -2`）且硬编码 `visibility='private'`，前端全站 `fetch('/api/...')` 也全部写死相对路径 | 将服务端托管运行时正式纳入持久化共享注册（`host_kind='server_shared'`），抽出前端统一 `apiClient` 支持配置远端同步服务端 URL，并强制拦截手机端注册本机 CLI |
| 6 | **工作台与 `.specs/` 本地耦合** | 以为工作台已脱离 `.specs/` | [`Workbench.tsx:34-207, 228-239`](../frontend/src/pages/Workbench.tsx#L228-L239) 点「历史变更」仍调 [`routes/changes.py`](../backend/routes/changes.py) 扫本地 `.specs/` 且 `+ 新建变更` 按钮写死 `disabled`；默认视图（241–371 行）仅列简单任务/项目，点任务行只跳列表不进详情，无审批/群确认快捷处理；[`decision_inference.py:92`](../backend/services/decision_inference.py#L92) 仍写本地 `.specs/.decision-models/runtime.jsonl` | 需求任务解析单与决策推理审计日志全部迁入 MySQL 表；升级 `Workbench.tsx` 为全库驱动的 Action-First 工作台 |

---

## 二、总体开发架构（独立同步服务端 × 双源运行时 × 三端客户端）

```mermaid
flowchart TB
  subgraph Clients["三端客户端（共用一套 React + Zustand 业务内核）"]
    WEB["Web 浏览器端\n6组23页侧栏(228px) + 右滑抽屉 + ⌘K\n支持远端同步URL配置"]
    DESK["Desktop 桌面客户端（Tauri v2 轻量壳）\n56px图标轨 + 多标签/左右分屏 + 底部28px本机Daemon栏\n内置守护 runtime-daemon.py + 原生目录选择"]
    MOB["Mobile 手机端（390px 响应式 PWA / Capacitor）\n底部5Tab + Bottom Sheet + 语音输入\nX-Client-Platform: mobile（禁本机CLI，直连服务端/桌面运行时）"]
  end

  subgraph SyncBackend["独立中心同步服务端（FastAPI + MySQL 8 + 可选 Redis）"]
    AUTH["认证与来源闸门\nmain.py Session / PAT / DEPLOY_MODE / 客户端端态校验"]
    ROUTERS["REST 业务路由层\n55 存量路由 + 6 组增量契约（同步/共享运行时/调度Agent/三源微调/四主体ACL/任务PR）"]
    WATCH["增量事件同步流\nwatch_api.py GET /api/watch?since=cursor（扩充 task/run/runtime/approval/inbox 事件）"]
    WORKERS["持久队列调度循环\nmain.py 11 个异步 Worker + cluster_leases 多副本选主租约"]
    MYSQL[("MySQL 权威库\n存量 154 表（001–209）\n+ 新增迁移 210–215")]
  end

  subgraph ExecNodes["执行面（三端按权限统一调度）"]
    SHARED["远端服务端托管共享运行时（host_kind = server_shared）\n服务端部署的 Codex / Claude Code / Hermes / DSh（Web · 桌面 · 手机三端直接可用）"]
    BRIDGE["桌面/开发机本地 CLI 桥接节点（host_kind = local_cli）\nscripts/runtime-daemon.py + runtime_executor.py（Git Worktree 隔离执行）"]
    FT_GPU["GPU 微调与评测执行节点\n认领 finetune_batches（LoRA / QLoRA / SFT / DPO）"]
  end

  WEB <-->|"apiClient(baseUrl) + SSE"| AUTH
  DESK <-->|"apiClient(baseUrl) + SSE"| AUTH
  MOB <-->|"扫码/URL接入 + SSE"| AUTH
  DESK -.->|"子进程托管"| BRIDGE
  BRIDGE <-->|"X-Executor-ID/Token + Fencing"| ROUTERS
  SHARED <-->|"受控执行队列"| WORKERS
  FT_GPU <-->|"训练/评测认领"| WORKERS
  AUTH --> ROUTERS
  ROUTERS <--> MYSQL
  WATCH <--> MYSQL
  WORKERS <--> MYSQL
```

---

## 三、逐业务域「现网代码 → 目标差异 → 前后端精确改造清单」

### 模块 1 · 独立同步服务端、服务端共享运行时与三端通信边界
- **现网代码实态**：
  - 后端：当前工作区的 [`services/runtime_registry.py`](../backend/services/runtime_registry.py) 已有共享运行时发现/注册与接单状态逻辑，`main.py` lifespan 会调用同步；[`routes/runtimes_api.py`](../backend/routes/runtimes_api.py) 已有接单开关与手机端执行器注册拦截；新增 [`routes/sync_api.py`](../backend/routes/sync_api.py) 提供状态接口；[`routes/daemon_api.py`](../backend/routes/daemon_api.py) 拒绝手机端 daemon 上报。`/api/watch` 已可发送 project/task/run/runtime/approval/inbox 类事件，但各业务写入端是否完整发出 ChangeLog 尚需逐项核对。本组改动未提交，尚无本轮行为验收证据。
  - 前端：[`lib/workspaceContext.ts`](../frontend/src/lib/workspaceContext.ts) 已加入远端 API 地址改写和 `X-Client-Platform`；新增 `apiClient.ts`、`syncStore.ts` 及同步/手机导航组件。当前 `apiClient.ts` 仍是配置与 URL 工具，尚未替换所有 Store 的裸 `fetch`；`App.tsx` 仍为旧 7 组导航，未引用新壳组件，也未发现全局 `/api/watch` EventSource。具体清单见本节「目标与当前状态」。
- **后端目标与当前状态**：
  1. `[部分落地]` `runtime_registry` 模型包含 `host_kind`、`shared_scope`、`accepting`；当前 migration `210_sync_server_and_shared_runtimes` 为接单状态增加数据库列。后续 schema 改动仍需按 migration 账本执行。
  2. `[工作区已有，未提交/待验收]` 启动时探测服务端 CLI 并同步注册为 `server_shared` 运行时；当前注册信息使用服务端公开可见配置，边界与部署行为尚需专项验收。
  3. `[部分落地]` accepting API 和队列认领过滤已存在；`scripts/runtime-daemon.py` 心跳如何展示/同步暂停状态需在该文件逐项复核，不能按设计描述视作完成。
  4. `[工作区已有，未提交/待验收]` `/api/sync/status` 与手机端注册/上报拦截已存在；远端地址切换、鉴权、CORS、服务端部署等完整端到端行为未在本轮验证。
  5. `[待核]` SSE endpoint 已有事件输出格式；各 task/run/runtime/approval/inbox 写路径是否都持久化可见 ChangeLog，仍需按源头核对。
- **前端目标与当前状态**：
  1. `[部分落地]` 已有 `apiClient.ts` 配置工具及 `workspaceContext.ts` 的 fetch 上下文改写；没有完成统一 `apiFetch`/SSE 客户端抽象，也没有替换所有 Store 的裸 fetch。
  2. `[组件已有，主应用未接]` `syncStore.ts`、同步设置弹窗、命令面板和手机导航组件已创建；`App.tsx` 未挂载，`syncStore` 未建立全局 EventSource 订阅。
  3. `[未接入]` `Runtimes.tsx` 尚未按三类运行时重构；Web / Desktop / Mobile 新壳尚未在 `App.tsx` 接通。

---

### 模块 2 · 内置「决策调度 Agent」与决策模型目录
- **现网代码实态**：
  - 后端：[`models/decision.py:20-55`](../backend/models/decision.py#L20-L55) `DecisionModel` 仅有 `name, track, kind, base_url, health, latency_p95_ms, probe_latency_ms, threshold, bindings`（`route | chat_triage | simple_task`），**没有「这个决策模型具体负责什么业务判断」的说明与匹配标签字段**；自动调用仅按域硬绑定单一模型；[`services/decision_inference.py:92`](../backend/services/decision_inference.py#L92) 每次推理写本地文件 `.specs/.decision-models/runtime.jsonl`。同时 [`models/agent.py:40`](../backend/models/agent.py#L40) **已有工作区内置 Agent 唯一键机制 `system_key`**（迁移 `190` 已用于内置 Mika Agent）！
  - 前端：[`DecisionModels.tsx`](../frontend/src/pages/DecisionModels.tsx) 顶部有两段长说明文字，7 个输入框横排平铺，无职责说明列、无内置决策调度 Agent 入口；[`EnvAdvisor.tsx`](../frontend/src/pages/EnvAdvisor.tsx) 已写好但处于孤儿未挂载状态。
- **后端改造动作（迁移 `211_decision_orchestrator_and_audit`）**：
  1. `decision_models` 表新增 `purpose VARCHAR(500) NOT NULL DEFAULT ''`（职责与输入输出说明）、`capability_tags JSON`（适用场景标签）、`auto_dispatch TINYINT(1) NOT NULL DEFAULT 1`。
  2. 新建 `decision_audit_logs` 表（替代 `.specs/.decision-models/runtime.jsonl`），修改 `decision_inference._record()` 直接入库，并提供 `GET /api/decision-models/audit-logs` 分页查询。
  3. 复用 `Agent.system_key` 机制：为工作区初始化内置 **`system_key='decision_orchestrator'`（名称：`决策调度 Agent`）**，新增 `services/decision_orchestrator.py` 与 `GET/PUT /api/decision-models/orchestrator`——当用户开启自动决策调度时，该内部 Agent 自动读取候选健康决策模型的 `purpose` 与 `capability_tags`，按任务/对话特征选择对应的决策小模型执行判定并记录选模理由；未开启时严格维持 **AC-0 零介入**。
- **前端改造动作**：
  1. 重构 [`DecisionModels.tsx`](../frontend/src/pages/DecisionModels.tsx)：
     - 顶部置顶 **「内置决策调度 Agent」紧凑状态卡**（显示启用状态、1 行截断的调度规约摘要，点「配置调度规约 / 查看调度轨迹」展开抽屉）；
     - 将「登记模型」收进模态框（含必填 `职责说明 purpose` 与场景标签），去掉页首大段文字；
     - 表格增加 `.line-clamp-1` 的「职责说明」列；右上角按钮直接滑出抽屉挂载现有的 [`EnvAdvisor.tsx`](../frontend/src/pages/EnvAdvisor.tsx)（消灭孤儿页）。

---

### 模块 3 · 三源融合微调工厂（选基座模型 + 功能 × 知识库 × 记忆）
- **现网代码实态**：
  - 后端：[`services/finetune.py:105`](../backend/services/finetune.py#L105) `create_batch` 白名单锁死 `{"task_name", "domain_id", "base_model"}`；[`services/finetune_dataset.py:96`](../backend/services/finetune_dataset.py#L96) `set_source_consent` 写死 `if source_type not in {"conversation", "memory"}: raise ValueError(...)`，且只把人工打标的 `direct_answer / workspace_action / scene_invocation` 3 分类消息拼上 `AgentMemory` 生成样本，**完全不能把「功能/工具技能（Tool/Skill/Capability）」和「知识库/项目记忆空间文档（KnowledgeSource / MemorySpace）」微调进模型**，也没有可选基座模型列表接口。
  - 前端：[`Finetune.tsx`](../frontend/src/pages/Finetune.tsx)（754 行）把域开关、硬件预检、来源勾选、历史消息逐条打标、JSON 评测集手写框、批次表、版本表纵向堆成一页，且 `base_model` 只是裸文本输入框。
- **后端改造动作（迁移 `212_finetune_three_source_recipe`）**：
  1. 扩充 `finetune_source_consents.source_type` 支持五类：`capability`（`Tool` / `Agent` SOP 与技能包）| `knowledge_source`（已索引知识源分块）| `memory_space`（项目记忆空间条目与文档分块）| `memory`（`AgentMemory` & RSI `promoted` 记忆）| `conversation`（授权对话样本）。
  2. `finetune_batches` 新增 `train_method VARCHAR(24) DEFAULT 'lora'`（`lora | qlora | sft | dpo`）、`recipe_json JSON`（保存选中的基座模型、三源勾选项与配比权重、超参）、`data_capabilities INT DEFAULT 0`、`data_knowledge INT DEFAULT 0`。
  3. 新增 `GET /api/decision-models/finetune/base-models`：汇总本机 `AGENTFLOW_MODEL_ROOT` 与在线执行器/服务端预置的可微调基座模型清单（含模型 ID、参数规模、推荐显存、支持训练方式）。
  4. 升级 `finetune_dataset.build_dataset_snapshot()`：将授权的**功能规约/工具 Schema** 转为 Function-Calling/行为遵循样本，将**知识库与记忆空间分块**转为领域知识问答样本，将**记忆与标注对话**转为决策/偏好样本，统一走 `redact_pii()` 脱敏并记录完整 `source_manifest_json`（任一源撤权立即使快照与未发布产物失效）。
  5. 新增远程 GPU 训练执行器认领端点（`/api/executor/finetune/claim`、`/events`、`/complete`），允许有显卡的机器跑 `llamafactory-cli` 并回传真实三指标评测结果。
- **前端改造动作**：
  - 重构 [`Finetune.tsx`](../frontend/src/pages/Finetune.tsx) 为清爽分步工作台 + 批次列表：
    - **新建微调任务向导（3 步）**：① **选基座模型卡片与微调方式**（下拉/卡片选择基座 + LoRA/QLoRA/SFT/DPO + 硬件预检徽章）→ ② **勾选三源数据配方**（`功能与技能` / `知识库` / `记忆与标注会话` 三栏多选 + 实时样本条数与配比条）→ ③ **脱敏预览与提交训练**；
    - 历史人工标注与评测集 JSON 编辑下沉为独立子页/抽屉（对齐 `DESIGN-SYSTEM.md` §5.1），主表严格单行展示状态、三指标门禁（Acc / ECE / 一致率）与「注册候选 / 切生产 / 回滚」动作。

---

### 模块 4 · 知识库 & 记忆中心：四主体（用户 / 项目 / 团队 / Agent）统一 ACL
- **现网代码实态**：
  - 后端：
    - `KnowledgeSource`（[`models/knowledge_source.py:16`](../backend/models/knowledge_source.py#L16)）强制外键 `agent_id NOT NULL`，导致知识源只能挂在某个 Agent 底下创建；[`routes/knowledge_mounts_api.py`](../backend/routes/knowledge_mounts_api.py) 虽已有 Project / Agent 挂载表，但**没有 Team 挂载表、没有按指定 User 授权表**。
    - `MemorySpace`（[`models/memory_space.py`](../backend/models/memory_space.py)）1:1 绑项目，只有 `AgentMemorySpaceMount`，**项目之间不能互挂 `MemorySpace`，团队也不能直接获授 `MemorySpace`**。
    - 在途撤权：仅 `RSIMemoryRunSnapshot` 做了运行中撤权本地取消，`KnowledgeSource` / `MemorySpace` / `AgentMemory` 尚缺写回前复核。
  - 前端：[`KnowledgeBase.tsx`](../frontend/src/pages/KnowledgeBase.tsx) 必须先选一个 Agent 才能操作外部源，`PublicKnowledgeSection` 与 `KnowledgeSpacesSection` 仍是半静态占位；[`Memory.tsx`](../frontend/src/pages/Memory.tsx) 只展示 RSI `memories`，看不见项目记忆空间与四主体权限。
- **后端改造动作（迁移 `213_four_entity_acl_and_kb_decouple`）**：
  1. 将 `knowledge_sources.agent_id` 改为 **`NULLABLE`** 并补 `workspace_id`、`project_id NULL`，支持直接创建工作区/项目/团队级知识源（兼容旧 `/api/agents/{id}/knowledge-sources` 路由，同时新增一级 `/api/knowledge-sources` CRUD）。
  2. 新建统一授权表 `resource_acl_grants`：`(workspace_id, resource_type ['knowledge_source'|'memory_space'|'rsi_memory'], resource_id, subject_kind ['user'|'project'|'team'|'agent'], subject_id, access_level ['read'|'write'|'mount'], granted_by, created_at)` + 新建 `project_memory_space_mounts`。
  3. 新增 `services/resource_acl.py` 与 `/api/acl/{resource_type}/{resource_id}`（GET 查看四主体授权矩阵 + PUT/POST/DELETE 增删授权）：严格执行 [`docs/resource-relationships.md`](./resource-relationships.md) 规则（所有权、公开只读、项目成员、团队成员动态继承且退队即失效、Agent 调用按链顶实际发起用户权限取交集）。
  4. 在 [`services/agent_execution_context.py`](../backend/services/agent_execution_context.py) 装配与运行完成写回前统一复核本次引用的全部 `KnowledgeSource / MemorySpace / Memory` 当前可读性与 `index_generation`，撤权即刻 Fencing 取消。
- **前端改造动作**：
  1. 新建通用组件 `frontend/src/components/acl/ResourceAclDrawer.tsx`：按 **「用户 · 项目 · 团队 · Agent」4 个紧凑分组** 可视化增删读写/挂载权限，卡片与表格上仅显示紧凑数字徽标（如 `👤3 · 📁2 · 👥1 · 🤖4`）。
  2. 重构 [`KnowledgeBase.tsx`](../frontend/src/pages/KnowledgeBase.tsx)：无需先选 Agent 即可浏览/上传当前工作区有权访问的全部知识源、项目知识空间（展示真实文档数/分块数/索引状态）与公开知识目录，点任意卡片可预览分块或打开四主体权限抽屉。
  3. 重构 [`Memory.tsx`](../frontend/src/pages/Memory.tsx)：顶部分栏整合 **「L0→L3 演进记忆漏斗」** 与 **「项目/Agent 记忆空间索引」**，将原 10 字段 `WriteForm` 收进抽屉，每条记忆接入同一套 `ResourceAclDrawer` 与一键撤回。

---

### 模块 5 · 工作台、项目详情与 Multica 对齐任务详情页
- **现网代码实态**：
  - [`Workbench.tsx`](../frontend/src/pages/Workbench.tsx)：点任务行只跳列表不打开任务，无待办审批/群讨论内联处理，旧变更视图依赖本地 `.specs/`。
  - [`ProjectDetail.tsx`](../frontend/src/pages/ProjectDetail.tsx)（1,078 行）：10 个顶层 Tab 偏多，第 49 行仍拉 `/api/squads`，项目记忆空间尚未支持挂载其他已授权项目的记忆空间。
  - [`TaskDetail.tsx`](../frontend/src/pages/TaskDetail.tsx)（1,019 行）：已有属性编辑、自定义元数据 `TaskMetadataPanel`、附件、表态、子任务与阶段、评论回复/编辑/附件/提及预览、SCX-01 来源上下文、快捷动作、`diff.patch` 下载；**但缺：直编标题描述、侧栏置顶 Pin、订阅者头像叠放与订阅按钮（后端 `/subscribe` 已有但前端没接！）、讨论 `解决/重开`、3 级运行卡（主区运行卡 + 甘特完整日志弹窗）、Token/缓存用量明细弹窗、关联 Pull Request 区块、右侧讨论迷你刻度条、右下角悬浮 `问 AgentFlow` 助手**。
- **后端改造动作（迁移 `214_task_pr_resolve_pins` + `215_requirement_specs`）**：
  1. [`models/collab.py:223`](../backend/models/collab.py#L223) `WorkItemRun.to_dict()` 补齐 7 个 `usage_*` 字段输出；`GET /api/tasks/{id}` 补返回 `subscribers` 摘要与 `pinned` 布尔态。
  2. `work_item_comments` 新增 `resolved_at, resolved_by`（`POST /api/tasks/{id}/comments/{cid}/resolve`）；新建 `work_item_pins`（`POST/DELETE /api/tasks/{id}/pin`）与 `work_item_pull_requests`（`GET/POST/DELETE /api/tasks/{id}/pull-requests`）。
  3. 新建 `requirement_specs` 表与 `/api/requirement-specs`（自然语言需求 → 调用绑定的规划 Agent 解析出阶段/子任务 JSON → 用户确认后事务批量写入 `work_items`），取代本地 `.specs/` 变更扫描。
- **前端改造动作**：
  1. 重构 [`Workbench.tsx`](../frontend/src/pages/Workbench.tsx)：4 张可下钻指标卡 + 左栏「待我处理（直连 `/api/approvals?status=pending` 与 `/api/inbox` 一键批复）」+ 右栏「数据库驱动的需求任务解析队列（含 `+ 需求任务解析` 弹窗）」；点击任意任务直接打开任务抽屉/详情。
  2. 精简 [`ProjectDetail.tsx`](../frontend/src/pages/ProjectDetail.tsx)：移除 `/api/squads` 残留，收敛冗余 Tab，在「记忆空间」分区增加跨项目授权记忆空间挂载入口。
  3. 按冻结原型 §9 模块化拆分并升级 [`TaskDetail.tsx`](../frontend/src/pages/TaskDetail.tsx)（拆出 `TaskRunCard.tsx`、`RunGanttModal.tsx`、`TaskUsageModal.tsx`、`TaskPrSection.tsx`、`TaskDiscussionMinimap.tsx`、`TaskAiAssistantFab.tsx`，把单文件控制在 450 行以内）。

---

### 模块 6 · 对话中心、人机同群协作与编排治理
- **现网代码实态**：
  - [`ConversationCenter.tsx`](../frontend/src/pages/ConversationCenter.tsx) + [`ChatWindow.tsx`](../frontend/src/components/ChatWindow.tsx)：单聊已实装按 Agent 折叠分组、置顶 Agent、排队列表/插队/清空、停止恢复草稿、单轮 Agent 接力、单轮决策模型开关、2–4 Agent 蜂群与后续建议胶囊。
  - [`GroupChat.tsx`](../frontend/src/components/chat/GroupChat.tsx)：已实装群消息 SSE、引用、`@` 提及、附件、`工作`（`GroupWorkPanel`）与 `资料`（`GroupDecisions`），**但第 118 行 `待我处理` Tab 写死 `disabled`**，群讨论确认卡与语音录制/单 Agent 持续语音条尚未在主对话流打通。
  - [`SecurityPage.tsx:59-118`](../frontend/src/pages/SecurityPage.tsx#L59-L118) 与 [`ApprovalPage.tsx:103-160`](../frontend/src/pages/ApprovalPage.tsx#L103-L160) 存在大量硬编码深色内联样式（如 `#181a1f`、`#0b0c10`）和全屏黑底弹窗，与暖白设计系统冲突。
- **前后端改造动作**：
  1. 后端补齐群 `GET /api/chat/groups/{id}/my-actions`（聚合当前群内 `@我`、待确认接单建议、Agent 追问、待验收交付物），激活 [`GroupChat.tsx:118`](../frontend/src/components/chat/GroupChat.tsx#L118) 的「待我处理」页签，并将右栏收敛为冻结原型的 4 页签上下文抽屉。
  2. 在 `ChatWindow.tsx` 与 `GroupComposer.tsx` 接入语音输入录音组件（调用后端 `services/speech_service.py` / `group_audio_processing.py`）与单聊「持续语音模式」开关条。
  3. 重构 [`ApprovalPage.tsx`](../frontend/src/pages/ApprovalPage.tsx) 为飞书式左列表右详情双栏（移除弹窗遮罩），清除 [`SecurityPage.tsx`](../frontend/src/pages/SecurityPage.tsx) 的深色硬编码色值并合入孤儿页 [`Isolation.tsx`](../frontend/src/pages/Isolation.tsx) 的执行隔离契约检视卡；[`OrchestrationPage.tsx`](../frontend/src/pages/OrchestrationPage.tsx) 在窄屏（`<= 768px`）自动切换为只读健康概览与节点急停列表。

---

## 四、全局壳层、极简文案纪律与三端封装落地细节

### 1. CSS Token 与极简防堆字改造（`frontend/src/styles/`）
- **重写 [`tokens.css`](../frontend/src/styles/tokens.css)**：落地冻结基线 v1.1 暖石画布 `--bg-canvas: #EFEEE9`、纯白卡片 `--bg-surface: #FFFFFF`、高对比文字 `--text-primary: #141311`（`18.2:1`）/ `--text-secondary: #3A3833`（`11.5:1`）/ `--text-muted: #59564E`（`7.1:1`）与深钴蓝 `--accent: #1D4ED8`，同时保留 `--bg-app`、`--bg-panel`、`--blue`、`--green`、`--red` 等旧变量名映射到新色值，保证未改到的子组件零破版。
- **退役 [`visual-refresh.css`](../frontend/src/styles/visual-refresh.css) 中的装饰渐变**，新增全局工具类 `.cell-clamp`（表格单元格强制 1 行省略 + `title` 悬停）、`.card-clamp-2`（卡片描述最多 2 行）、`.spec-fold`（长规约默认折叠）。
- **重组 [`App.tsx:84-136`](../frontend/src/App.tsx#L84-L136) `NAV_GROUPS`**：保留全部 23 个页面 `id` 不变，按冻结基线重组为 **6 组**（`协同交付 5` / `项目与任务 3` / `智能体与能力 4` / `编排与执行 4` / `模型与微调 2` / `观测与系统治理 5`），新增 `⌘K` 全局命令面板组件 `CommandPalette.tsx`。

### 2. Web / Desktop / Mobile 三端壳层与打包形态
- **Web 版**：Vite 构建标准产物，228px 可折叠 6 组侧栏 + 52px 顶栏（含「同步服务端 & 运行时状态胶囊」）。
- **Desktop 桌面版（新建 `desktop/` · Tauri v2 轻量壳）**：
  - 壳层加载同一套前端资源并注入桌面桥接 API：开启顶部应用级**多标签栏 + 左右分屏容器**，以及底部 **28px 本机 Daemon 实时状态栏**；
  - Rust/主进程受控拉起并守护仓库现成的 [`scripts/runtime-daemon.py`](../scripts/runtime-daemon.py)，将用户在界面配置的「远端同步服务端 URL + 一次性执行器 Token」写入 `~/.agentflow/daemon.json`，自动把本机 `Codex / Claude Code / Hermes / DSh` 桥接上报至服务端；
  - 提供原生目录选择对话框给 `ProjectDetail.tsx` 的 `local_directory` 资源绑定使用。
- **Mobile 手机版（390px 响应式 + PWA / Capacitor）**：
  - `<= 768px` 自动渲染 `MobileShell`：顶部轻栏 + **底部 5 Tab（工作台 / 对话 / 任务 / 审批 / 全部）**，所有右侧抽屉自动渲染为底部 **Bottom Sheet**；
  - 固定发送 `X-Client-Platform: mobile`，支持扫码/输入地址接入远端同步服务端，**不显示也不允许连接手机本机 CLI**，直接选用服务端共享运行时或在线桌面桥接节点执行任务，并与桌面端、Web 端经 `/api/watch` 实时同步。

---

## 五、分波次实施排期与验收门禁（Execution Waves）

建议按 **5 个清晰的开发波次** 推进，每波均可独立编译、测试与浏览器验收：

| 波次 | 后端交付内容 | 前端/多端交付内容 | 验收硬门禁 |
|---|---|---|---|
| **Wave 1 · 通信底座与三端新壳** | 迁移 `210`：服务端托管共享运行时入表（`server_shared`）、`accepting` 暂停接单开关、`GET /api/sync/status`、手机禁注 CLI 守卫、`/api/watch` 扩充全业务事件 | `apiClient.ts`（动态同步服务端 URL）+ `syncStore.ts`；重写 `tokens.css` 暖白高对比主题；`App.tsx` 6 组 23 页 + Web/Desktop/Mobile 三端壳层 + `⌘K`；重构 `Runtimes.tsx` | MySQL 迁移 `210` 正向/回滚通过；存量 93 套 Vitest 全绿；三端视口切换与同步配置弹窗 Chromium 0 报错 |
| **Wave 2 · 任务、项目与工作台核心闭环** | 迁移 `214–215`：`WorkItemRun.to_dict()` 吐出 7 个 `usage_*` 字段、评论 `resolve`、任务 `pin`、关联 `pull_requests` 表、`requirement_specs` 需求解析入库（脱钩 `.specs/`） | 重构 `Workbench.tsx`（待我处理 + 需求解析入库）；清理 `ProjectDetail.tsx` 小队残留；按 §9 深度升级 `TaskDetail.tsx`（直编、3 级运行卡+甘特弹窗、用量弹窗、PR、订阅、刻度条、`问 AgentFlow`） | 任务详情与需求解析 MySQL 集成测试全绿；桌面与 390px 手机端实测任务全生命周期 |
| **Wave 3 · 四主体 ACL、决策调度 Agent 与三源微调** | 迁移 `211–213`：`knowledge_sources.agent_id` 可空化、四主体 `resource_acl_grants` 与运行中撤权中断；`DecisionModel.purpose` + 内置 `决策调度 Agent` + 决策日志入库；微调基座目录 API +「功能×知识库×记忆」三源快照 + 远程 GPU 训练认领 | 通用四主体权限抽屉 `ResourceAclDrawer.tsx`；重构 `KnowledgeBase.tsx` 与 `Memory.tsx`；重构 `DecisionModels.tsx`（置顶调度 Agent + 收编 `EnvAdvisor.tsx`）；重构 `Finetune.tsx` 三步工作台 | 双账号/跨工作区四主体授撤权与在途中断测试通过；三源脱敏快照与门禁单测全绿 |
| **Wave 4 · 群聊语音、团队微调与治理收口** | 群 `my-actions` 待我处理聚合端点、语音转写与单 Agent 持续语音会话接线 | 激活 `GroupChat.tsx`「待我处理」与 4 页签抽屉、接入录音/持续语音条；`Teams.tsx` 可视化资产选择器；升级 `OrchestrationPage.tsx`（含手机降级视图）、`ApprovalPage.tsx` 双栏、`SecurityPage.tsx`（收编 `Isolation.tsx`，清深色内联样式）与其余治理页；清理 6 个废弃孤儿页 | 全站表格 `.line-clamp-1` 与卡片 `.line-clamp-2` 巡检通过；WCAG AA 对比度核验通过 |
| **Wave 5 · Desktop 壳封装与 T19 合并终验** | 独立同步服务端部署脚本与多副本租约健康检查 | `desktop/`（Tauri v2 托管 `runtime-daemon.py` + 分屏 + 原生选目录）与 Mobile PWA 清单打包 | 对齐 [`.specs/AGENTFLOW-DELIVERY-GOAL.md`](../.specs/AGENTFLOW-DELIVERY-GOAL.md) T19：全后端 MySQL + 全前端测试 + 真实 `Codex/Claude/DSh` + Web/桌面/手机三端联调终验 |
