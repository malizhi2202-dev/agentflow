# DESIGN：Web 端交付验收

- **Change ID**：`web-delivery-acceptance`
- **关联**：`CHANGE.md`、`REQUIREMENT.md`、`CLAUDE.md`、`STATE.md`
- **作者**：架构设计；状态：G2 第二轮 4/4 通过，进入 2a-ui-design
- **边界**：设计验收路径与后续任务边界；不声明功能已经验收通过。

## 0. 技术栈选定

- **选定**：沿用现有 React 18 + TypeScript 5 + Vite 5 前端、FastAPI 0.110+ / SQLAlchemy 2 后端；MySQL 为真实部署的权威库，SQLite 仅用于本地体验档。依据 `CLAUDE.md`「代码布局/现状」和 `frontend/package.json`、`backend/requirements.txt`、`backend/database.py`。本 change 不变更部署平台。
- **验收工具**：复用现有 `backend/tests/`、Vitest、`scripts/e2e/` 与真实浏览器；运行前固定实际环境、服务版本、依赖和浏览器版本。现有工具不足以覆盖某行时，在 TASK 阶段新增该行所需的最小测试能力。
- **理由**：需求验收的是现有挂载的 275 个非微调接口、254 个页面操作与 44 个复杂项目流程行；换栈会改变被验收对象，破坏基线可比性。
- **备选及排除**：Next.js 全栈、Spring Boot 重建均排除；会重写已有路由与页面并扩大风险。附加独立证据服务也排除；当前工件和隔离验收工作区足以承载索引与脱敏摘要。
- **代价**：既有接口的请求标识和日志覆盖可能不齐，逐行验收会暴露真实缺口；以阻塞/缺陷处理，不推定已有能力。

## 0.5. 既有架构对齐

### 0.5.1 触碰与禁动

| 范围 | 已有路径与依据 | 设计决定 |
|---|---|---|
| API 目录 | `backend/main.py` 的 `include_router`；`backend/routes/*.py` | 以运行中 `app.openapi()` 的方法+路径为实际分母；每行定位所属路由。 |
| 数据与业务 | `backend/database.py` 的 `SessionLocal/get_db`；`backend/models/`、`backend/services/` | 写操作核对权威库的目标记录，读/健康/拒绝操作核对无非预期写入；缺陷定位到现有层。 |
| 身份与观测 | `backend/main.py` 的认证、指标中间件；`backend/routes/auth_api.py`、`audit_api.py` | 沿用会话/PAT 与现有权限、日志边界；不预设所有请求已有统一 trace ID。 |
| 页面与状态 | `frontend/src/App.tsx`、`frontend/src/pages/`、`frontend/src/stores/`、`frontend/src/components/control/GoldenSetsCard.tsx` | 从真实可达入口重取操作分母；浏览器请求与 B 行逐项对齐。 |
| 既有验收 | `backend/tests/`、`frontend/src/__tests__/`、`scripts/e2e/` | 复用现有测试与浏览器脚本，补充逐行用例和证据索引。 |

仅当逐行缺陷指向相关代码时才允许 TASK 声明该具体 `write_files`；本设计不授权全仓重构。禁动：微调工厂和 `GET/POST /api/decision-models/finetune/batches`、视觉改版、生产数据、历史 v27/v28 工作、全局格式化与无证据的公共契约/数据库迁移。

### 0.5.2 既有抽象与模式

| 本次需要 | 既有抽象 | 决定 |
|---|---|---|
| 路由分母 | `backend/main.py` + OpenAPI | 沿用运行时清单；不从路由装饰器猜测。 |
| 持久状态 | `backend/database.py` + ORM | 沿用数据库会话；先读后读对比，不直接改线上库。 |
| 页面调用 | `frontend/src/stores/`，部分 `App.tsx` 直接请求 | 按实际网络请求取证，缺陷修复遵循对应页面现有模式；本 change 不统一重写请求层。 |
| 测试 | Pytest/Vitest、`scripts/e2e/` | 沿用；新增用例以 I/B/C ID 命名并互相引用。 |

不引入新的运行时框架、全局状态模式或证据数据库。验收证据采用本 change 的索引工件，是一次性验收组织方式，不改变产品架构。

## 1. 决策清单

| # | 决策 | 备选 | 选择理由 | 取舍代价 |
|---|---|---|---|---|
| D1 | 执行前重取运行时 API 与浏览器可达操作分母，固定版本后对比附录 A/B/C | 直接照抄 275/254/44 | 需求明确这些数字是快照；动态挂载及权限会改变实际范围 | 需先处理清单差异，不能立刻跑用例 |
| D2 | 每个 I-ID 单独有效请求及适用拒绝/异常用例；每个 B-ID 单次操作；每个 C 行按顺序引用 B/I | 只用一条端到端脚本代表全量 | 复杂项目只覆盖 34 个流程 I-ID，余下 241 个必须独立验收 | 用例数量大，执行与证据审查较慢 |
| D3 | 证据以「运行版本 + 用例 ID + 操作序号 + 身份 + 资源锚点 + 请求时间窗/可用关联 ID」连接四层；多请求逐条留证 | 只靠时间相近或全局最新记录 | 当前请求链可能无全局 trace ID，仍须避免把其他操作误配 | 无法唯一关联时标阻塞，可能需要有证据的缺陷修复 |
| D4 | 同一隔离环境使用合成用户、项目、Agent、任务；按已批准权限读状态；原始证据仅短期隔离保留，工件只存脱敏摘要/索引 | 用生产账号/直接粘贴日志 | 满足 AC-10～14 的隔离、权限与秘密要求 | 环境与身份准备增加前置成本 |
| D5 | 先建立复杂项目的真实绑定，再提交项目；按 §10 区分项目/任务/产品运行/平台 Agent 运行 ID，逐资源核验会话、指标、告警、审计 | 用 YAML 同名或负责人/时间近似代替绑定和关联 | `REQUIREMENT.md` C3.9、C5.3～C6.4 明确禁止替代证据 | 静态缺口先交需求/任务裁定；实际验收按裁定与运行证据逐行判定 |
| D6 | 缺陷按失败行和根因建小任务，修复后原行复验；公共 API/schema/鉴权变更需重新评估边界 | 测到错误后顺手修整相关模块 | 可将改动和证据锁在最小范围 | 需要阶段性分流和复审 |

## 2. 数据流、契约与任务边界

```text
运行版本/环境/权限快照
      ↓
OpenAPI 实际路由 ── I-ID 清单 ── HTTP 操作 ── 响应/数据库前后态/逐请求日志
浏览器可达入口 ── B-ID 清单 ── 单次操作 ── 可见状态/Network 请求 I-ID 链
                                      ↓
                      C-ID 复杂项目顺序与资源锚点
                                      ↓
                  脱敏证据索引 ── TEST/UAT/缺陷/复验结论
```

**证据行契约**：`case_id`（I/B/C + 正常/拒绝/异常分支）、`acceptance_batch_id`（本次验收执行批次，与产品运行无关）、代码提交与服务/浏览器版本、身份角色、操作及前置、目标 `project_id`、`task_id`、`run_id`（仅指产品实际运行，按适用项记录）的脱敏稳定映射、请求方法/路径模板及时间/可用关联 ID、响应状态与契约字段、页面可见反馈、适用的数据库前后态、每个请求的应用/访问日志索引、结果（通过/失败/阻塞/未测/排除）、缺陷 ID 与复验批次。不得将 `acceptance_batch_id` 填入 `run_id`；没有实际产品运行时 `run_id` 留空并说明不适用或阻塞原因。路径秘密只存模板与固定掩码；本地纯输入/导航无请求时明记「无网络请求」，不能伪造日志或数据库变化。每个多请求挂载操作按实际发出顺序对照 I-ID；候选表与运行请求不一致要更新矩阵并登记差异。

**覆盖不变量**：实际非微调方法+路径恰映射一个 I-ID；实际可达控件及身份/状态分支恰映射 B-ID；每个 C 行引用同次 B 行及全部实际 I 链；每个 I/B 至少归属一个 C 行或独立用例；所有执行行有唯一结果与证据索引。基线 275 I（34 流程、241 独立）、254 B、44 C 只作为差异检查起点，不是运行时通过率。

**任务拆分顺序**：T0 固定隔离环境、版本、身份与安全证据期限；T1 重取 API/页面分母并修矩阵差异；T2 按路由组执行 I 行及安全分支；T3 按页面入口与权限执行 B 行和完整挂载链；T4 准备复杂项目依赖、运行 44 个 C 行并核对跨域锚点；T5 按缺陷根因划定 `write_files`、修复与逐行复验；T6 对账 TEST/UAT/覆盖分母、依赖风险与审计报告。T2/T3 的独立行可并行；T4 必须等待真实绑定与项目环境，T5 依赖具体失败证据。任务拆解须进一步把 T2/T3 按互不重叠文件和测试身份分组，避免共享数据库状态冲突。

## 3. 关键状态机与阻塞规则

单条验收：`未测 → 执行中 → 通过 | 失败 | 阻塞`；失败修复后 `失败 → 待复验 → 通过 | 失败 | 阻塞`。缺环境/身份/契约/外部依赖、缺请求或资源关联、扫描失败均为阻塞，不折算通过。排除项单列且不进入分母。局部 C 行通过不使整个项目通过；项目结论要求全部必需 C 行通过且所有 I/B 独立覆盖各自完成。

复杂项目锚点：C1.2 创建 `project_id`，C4.2 创建 `task_id`；C5.1 是否产生产品 `run_id` 必须以真实回执和持久态取证，现有静态代码未见该 ID（详 §10）。C5.4 的 `work_item_runs.run_id` 属平台 Agent/人任务运行，若为独立运行须单独记录，不能伪称 C5.1 同一次产品运行。C5.3 会话、C5.4 回放、C6.2 指标、C6.3 告警和 C6.4 审计按适用的资源 ID 与显式映射逐行核对，不得用验收批次 ID 替代。WD-REQ-01/02/03 为待证缺口编号；静态调研不使验收行自动通过或阻塞，真实验收判据若需调整先回传需求分析/任务拆解。

## 4. ADR 索引

- `.specs/adr/001-web-acceptance-evidence-ledger.md`：逐行证据契约、关联判据和数据留存边界。若后续实现证明必须更改公共 API、schema 或鉴权，另起决策并评估对现行裁定的影响；本 ADR 不授权该类修改。

## 5. 风险

| # | 类型与风险 | 影响 | 缓解 |
|---|---|---|---|
| R1 | 实现：挂载请求与 I-ID 静态链不一致 | 漏测或错配 | 以浏览器 Network 和运行时 OpenAPI 复核，逐请求更新差异；缺证据不判通过。 |
| R2 | 上线：测试账号/运行时/数据库或第三方依赖不可用 | 大量行阻塞 | T0 先锁隔离环境和身份；仅对可用能力执行，阻塞项明确列分母和原因。 |
| R3 | 安全：日志、截图、Webhook 路径泄露秘密 | 敏感信息暴露 | 合成数据、最小权限、路径模板、脱敏摘要；原始证据按批准期限处理，未有期限不得长期留存。 |
| R4 | 长期债务：WD-REQ-01/02/03 暴露跨模块关联缺口 | 项目流程无法可信验收 | 保留阻塞和根因证据；后续按最小 `write_files` 修复，公共契约变动重新评审。 |
| R5 | 证据：仅用时间/负责人把全局记录误归属本项目 | 假阳性通过 | 以项目、任务、运行 ID 为锚点；关联缺失保持阻塞。 |

## 6. 不在范围

- 微调工厂及其两个批次接口、视觉重做、历史 v27/v28 交付结论。
- 新的证据服务、统一日志平台、数据库或鉴权方案替换、生产数据库写入。
- 在没有运行证据时承诺全部接口/页面通过；实际验收、缺陷修复和结果报告属于后续 TASK/DEV/TEST 阶段。

## 9. 架构沉淀建议

本 change 无架构层面沉淀建议。当前设计的证据行契约只服务本次验收；若未来形成跨 change 复用的稳定抽象，再由 A-evolve 评估。

## 10. 定向关联归属调研（2026-11-04，交付总调度纠正）

本节以已批准 `19d92ee4` 的 `CHANGE/REQUIREMENT/DESIGN/UI-DESIGN/TASK` 为流程基线；当前工作树 `f05f4410` 与其分叉，但 `git diff --name-only 19d92ee4 HEAD -- backend frontend` 为空，因此以下源码行号对该基线有效。只读静态核对不代表 T01、复杂项目或运行日志已验收。这里的「未建立」指检查到的模型与写入路径没有稳定关联字段，不能外推为系统任何路径都绝无关联。

| 资源与贯通键 | 字段/写入点 → 查询/页面 | 静态归类与验收含义 |
|---|---|---|
| 产品项目：`projects.id` | `backend/models/project.py:11-20` 有 `agent_id/workflow_id/orchestration_id` 外键；`backend/routes/projects_api.py:35-49,61-75` 创建/更新并返回绑定；`frontend/src/pages/ProjectDetail.tsx:140-169` 显示绑定 | **已有关联，能力待实证**：绑定到 Agent/工作流/编排可用 `project_id` 与这些实体 ID 核对；不能因此推断任务、会话或运行也已归属项目。C3.9 真实 Agent↔工作流绑定仍单独核验。 |
| 产品任务：`work_items.id` | `backend/models/collab.py:36-66` 无 `project_id`/项目任务关联表字段；`backend/routes/tasks_api.py:83-105` 创建仅接标题、负责人、父任务、团队等；`frontend/src/pages/Replay.tsx:17-24,41-63` 从全局任务选取 | **数据未建立项目关联（已查路径）**：C4.2 应以 `task_id` 作为任务本体键，同时要求另有可核验的 `project_id↔task_id` 映射。`team_id`、同名、创建者或时间不等于项目归属。待需求分析明确关联是产品功能还是验收夹具映射。 |
| 产品运行：目前无项目执行回执 ID | `backend/routes/projects_api.py:105-116` 仅更新 `projects.status` 并返回 `project_id`，没有创建运行记录/返回 `run_id`；`frontend/src/pages/ProjectDetail.tsx:99-101` 可点击执行 | **数据未建立可核验的本次产品运行键（此入口）**：C5.1 不应预填 `run_id`。如产品契约要求每次执行可追踪，需定义并落地产品运行 ID 的产生、持久化与查询。项目状态只证明项目状态更新，不能指向某一次执行。 |
| 会话：`conversations.id` 与监控 `session_metrics.session_id` 是两类对象 | `backend/models/conversation.py:8-28` 有 `agent_id/owner_id`，无 `project_id/task_id/run_id`；项目页发送 `project_id`（`frontend/src/pages/ProjectDetail.tsx:68-81`），但路由只转发 `conversation_id` 等（`backend/routes/chat_api.py:22-38`），服务按 Agent/owner 创建会话（`backend/services/chat_service.py:71-88`）。项目 Agent 页另按 owner 从监控会话列表筛选（`frontend/src/pages/ProjectDetail.tsx:39-58`） | **数据未建立项目会话关联；页面所称项目会话未获后端归属**。C5.3 应先区分对话 `conversation_id` 与模型调用 `session_id`，各以自身 ID 为键，并需可核验的 `project_id` 和适用的产品 `run_id` 关联。仅同 Agent/owner 不够。 |
| 回放：`work_item_runs.id`/`run_id` | `backend/models/collab.py:102-137` 存 `work_item_id↔run_id`；`backend/services/collab_service.py:279-295` 写入；`backend/routes/tasks_api.py:226-254` 按 `task_id` 查询/登记；`frontend/src/stores/replay.ts:31-45`、`frontend/src/pages/Replay.tsx:66-85` 展示 | **已有关联但仅任务→运行，项目未透出且无项目键**：C5.4 可用 `task_id` 验证回放记录；不能仅凭 `run_id` 字符串把它认成 C5.1 产品运行。`work_item_runs.run_id` 是平台 Agent/人任务运行的外部标识，产品项目运行 ID 必须另设命名空间和映射；若独立运行，记录自己的平台运行 ID。 |
| 监控：`session_metrics`/`metrics_raw` | `backend/models/metrics.py:8-63` 有 `entity_type/entity_id/session_id/owner_id`，无产品 `run_id`。`backend/services/runtime_tracer.py:15-40,115-128` 可写 `entity_type=project,entity_id=project_id`，但 `backend/routes/projects_api.py:105-116` 未调用它；`backend/services/runtime_watcher.py:79-104` 另写 `entity_type=project,entity_id=0` 的平台运行日志。`backend/routes/metrics_api.py:425-441` 项目分拆只按 owner+时间筛 Agent/工作流；`frontend/src/pages/ProjectDetail.tsx:39-55` 展示 | **部分具项目键的写入能力，实际 C5.1 写入证据缺失；现有项目分拆接口/页面未按项目键透出**。C6.2 可先查 `entity_type=project,entity_id=project_id` 的真实记录；如无记录，不能用同 owner 的 Agent/工作流汇总充作项目指标。即使有项目指标，仍须产品 `run_id` 或明确的运行映射证明本次执行。平台 watcher 的 `entity_id=0` 不可冒充产品项目。 |
| 告警：`alerts.id` | `backend/models/alert.py:15-49` 有 `entity_type/entity_id/metadata`；`backend/services/alert_service.py:112-218` 当前生产端生成 Agent 告警或按实体类型合并的失败告警（失败告警 `entity_id=0`）；`backend/routes/alerts_api.py:9-25` 与 `frontend/src/pages/AlertsPage.tsx:29-49` 仅全局/类型过滤 | **有通用实体键，但已查生产端未见项目/运行写入；查询和页面未透出项目筛选**。C6.3 的告警以 `alert_id` 为记录键、`project_id`/产品 `run_id` 为归属键；无告警须可核验该运行窗口与检测口径的“无告警”结果，不能把全局空列表解释为项目无告警。 |
| 审计：`audit_log.id` | `backend/models/user.py:43-67` 仅 `target/target_type` 等文本；`backend/routes/projects_api.py:35-49,105-116` 写项目审计时 `target=project.name`，执行也不带产品 `run_id`；`backend/services/audit_service.py:13-35,64-80` 落表和文件；`backend/routes/audit_api.py:9-23`、`frontend/src/pages/AuditLog.tsx:31-49` 按用户/动作/日期查 | **审计记录存在，稳定项目/任务/运行关联未建立；接口/页面也无这些键的筛选**。C6.4 以审计事件 ID 为记录键，需在记录中提供可核验 `project_id`、适用 `task_id`、产品 `run_id`；项目名称/时间匹配仅可辅助检索，不可单独判通过。 |

**ID 命名空间**：证据契约保留 `acceptance_batch_id`（验收批次）、`product_project_id`（`projects.id`）、`product_task_id`（`work_items.id`）、`product_run_id`（本项目一次执行，当前 C5.1 入口尚无），以及 `platform_agent_run_id`（`work_item_runs.run_id`，另可引用 `work_item_runs.id`）。对话 ID、监控 session ID、告警 ID、审计 ID 各自独立；仅有显式映射才可贯通，禁止将同值字符串、owner、时间窗或平台 watcher 的 change ID 当映射。

**回传条目（本节不自行改已批准需求/TASK）**：需求分析应复核 `REQUIREMENT.md:743,748,750-756` 的 C4.2/C5.1/C5.3/C5.4/C6.2/C6.3/C6.4，以及 `:547,582,701-702` 的 B-099/B-134/B-252/B-253：明确是要求新增产品级关联能力，还是允许有明确来源的隔离验收映射；逐项定义无运行、无指标、无告警的可验证判据与失败/待证区分。任务拆解应复核批准基线 `TASK.md:37-43` T01 和 `:119-124` T09：T01 审批仍 pending；T09 不应预设 C5.1 会返回产品 `run_id`，应按上述命名空间分别记缺口，若需实现 schema/API/页面修复，先补具体任务与 `write_files` 并重过相应门禁。当前静态结果既不把未知项算通过，也不把尚未执行的验收直接判阻塞。

**可复现只读核对**（在含上述源码的工作树执行）：`git diff --name-only 19d92ee4 HEAD -- backend frontend`；`rg -n 'project_id|run_id|session_id|__tablename__' backend/models/{project,collab,conversation,metrics,alert,user}.py`；`rg -n 'project_id|conversation_id|record_run|SessionMetric\(' backend/routes/{projects_api,tasks_api,chat_api,metrics_api,alerts_api,audit_api}.py backend/services/{chat_service,collab_service,runtime_tracer,runtime_watcher,alert_service,audit_service}.py`；`rg -n '/api/metrics|/api/tasks|/api/alerts|/api/audit|project_id' frontend/src/pages/{ProjectDetail,Replay,AlertsPage,AuditLog}.tsx frontend/src/stores/replay.ts`；`git show 19d92ee4:.specs/web-delivery-acceptance/TASK.md | rg -n 'T01|T09|C5.1|run_id'`。均只读，不接触测试库或凭据。

## 自检与 G2

- [x] 现有技术栈锁定；0.5 触碰、沿用与禁动边界已列。
- [x] 决策均列备选、理由和代价；数据流、证据契约和状态机已列。
- [x] 实现/上线/长期债务风险及缓解已列；关键决定有 ADR；无完整实现代码。
- [x] §9 已填；需求 275/254/44 与流程/独立口径已核对为设计基线。
- [x] G2 第一轮 2/4（架构、安全 ✅；研发、领域 ❌）；已按意见区分验收批次和产品运行。第二轮针对提交 `0749f7d5` 获架构师、研发负责人、领域专家、安全审计师 4/4 ✅，无严重反对项；设计可进入 2a-ui-design，功能结果仍待后续实际取证。
