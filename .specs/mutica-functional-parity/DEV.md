# DEV — Mutica 既有功能全量对齐

## T14 源码对照口径（2026-11-17）

已直接核对 Mutica 当前代码（不以旧文档作为功能证据）：

- 看板分组可选状态、负责人、项目和单选自定义属性；泳道可按父任务、项目或负责人组织。多选/文本属性不能直接作为看板列分组。
- 表格分组含无分组、状态、负责人、项目、自定义属性；表格支持自定义属性排序。
- 属性过滤按属性维度 AND、同属性候选 OR，并支持 unset；标量属性另有类型化比较操作符。归档字段从过滤/排序目录隐藏，旧值仍保留。
- 表格 facets 按当前结果集计数，且为 disjunctive：计算某个维度时移除该维度自身筛选；内建 status/priority/assignee/creator/project/label 和 property 均可请求。
- 对照依据：Mutica `packages/core/issues/stores/view-store.ts` 的 `IssueGrouping` / `SwimlaneGrouping` / `TableGrouping` / `SortField`；`packages/core/types/api.ts` 的 `IssueTableGroupSpec` / `IssueTableFacetSpec`；`server/internal/handler/property.go::parsePropertiesFilterParam`；`server/internal/handler/issue.go` 的 `property:<id>` 查询排序；`server/internal/handler/issue_table_facets.go::issueTableQueryWithoutFacet`。

**实现边界**：AgentFlow 保留自身严格的项目/团队 ACL 和整数 property ID；不能为接口形似 Mutica 而放宽资源可见性。需要保证实际的筛选、排序、分组、facets 语义可用并分别通过 MySQL/UI/browser 验收。

## 2026-11-17 · T14a 个人保存视图

- **范围**：按当前任务看板筛选保存个人视图；列表、详情、更新、删除均以登录用户为 owner。
- **Ruling**：保存视图按用户隔离，跨用户读取/修改统一 404。— 视图是个人工作偏好；运行时筛选仍由 `/api/tasks` 按请求身份重新鉴权。若误判，代价是项目成员不能直接共享命名视图，需要后续增加显式项目共享，而不会造成任务数据越权。
- **RED**：新增 MySQL API 测试先得到 `POST /api/tasks/views` 405；新增前端行为测试因没有保存视图选项而失败。
- **实现**：新增 `task_saved_views` 表与 migration `098_task_saved_views`；实现用户范围 CRUD、每用户名称唯一、JSON 筛选白名单/类型/16 KB 限制；任务板支持加载、应用、覆盖更新、新建和删除视图。
- **GREEN**：MySQL 定向 `tests.test_task_saved_views` + `TestMigrations.test_task_saved_views_migration_is_idempotent_and_owner_scoped`：4/4；前端 `board-variants.test.tsx`：16/16；`npm run typecheck`：0 错。
- **剩余**：T14 不得据此结案；任务标签、类型化自定义属性、属性/标签过滤排序、分组和 facets 均未完成。

## 2026-11-17 · T14b 标签 / 类型属性与任务板筛选

- **范围**：把标签和类型属性接入任务详情右侧属性栏；标签在任务卡片/列表可见、支持服务端筛选并能进入个人保存视图；迁移 `099_task_metadata` 做隔离 MySQL 验证。
- **Ruling**：元数据目录跟随任务当前所属项目、团队或个人边界；成员按原任务 ACL 读写任务值，只有项目/团队/个人范围拥有者可维护目录。公开资源不扩大任务元数据边界。若误判，代价是跨实体迁移任务时标签和字段不会自动继承；之后应以显式迁移和确认完成，而不能静默共享旧目录。
- **RED**：新增 TaskDetail 集成测试时右侧栏无面板而失败；管理权测试因详情接口缺少 `metadata_scope_manageable` 而失败；标签筛选 UI 测试因看板没有标签选择器而失败；保存视图测试因后端拒绝 `labelId` 而失败；任务卡片彩色标签测试因卡片未展示标签而失败。
- **实现**：任务详情右栏添加标签/类型属性面板；详情 API 返回目录管理权限；9 种属性类型均有编辑入口；任务卡片和列表显示标签色彩；标签目录加载到任务板筛选器；列表与看板请求携带 `label_id`；保存视图白名单接受并校验标签 ID；migration 099 加 4 张元数据表并有幂等 / 唯一性检查。
- **GREEN**：前端 `board-variants.test.tsx` + `task-metadata.test.tsx` + `task-detail-actions.test.tsx`：39/39；MySQL `tests.test_task_metadata` + `tests.test_task_saved_views` + migration 099：8/8；`npm run typecheck`：0 错。
- **剩余**：T14 仍未结束。属性类型的交互契约（尤其成员选择、选项编辑/顺序/归档展示）、属性过滤与排序、分组/facets、跨项目/团队撤权竞态、浏览器验收继续追踪。

## 2026-11-17 · T16 项目规划字段与独立生命周期

- **源码对照**：Mutica `server/internal/handler/project.go`、`project_dates_test.go`、`packages/core/types/project.ts` 明确项目描述、图标、priority、日历 start/due date 和 `planned / in_progress / paused / completed / cancelled`。AgentFlow 现有 `Project.status` 表示运行态（pending/running/completed/error/stopped/cancelled），因此 API 使用 `planning_status` 命名规划生命周期，`status` 和现有 `?status=` 运行态筛选保持原语义；没有增加 Agent/workflow 强绑定。
- **实现**：Project 模型和 `100_project_planning` MySQL migration 增加六个规划列，旧项目默认 `planning_status=planned`、`priority=none`，运行态列数据不变。创建/更新/详情/列表返回规划字段；日期严格按 `YYYY-MM-DD` 校验，更新省略字段保留原值、显式 null/空值可清除日期；列表支持 `planning_status` 单独筛选。规划状态和 priority 只接受 Mutica 合法枚举。项目详情概览可由 owner/admin 编辑全部规划字段；项目成员及公开查看者可读但不可改，沿用项目现有私有成员/公开只读 ACL。
- **RED**：新增 MySQL 测试观察到规划字段缺失、无效 planning 状态被接受、Migration 100 未登记；前端用例因详情页没有规划/运行态分区而失败。添加 planning 状态列表筛选断言后，确认该参数被忽略并返回其他状态项目。
- **GREEN**：隔离 MySQL 项目回归 52 项通过，含 `test_project_planning`、成员/资源/记忆/文件操作、资源可见性、team-project 授权、Migration 100；列表规划状态筛选补充回归 1/1 通过。前端项目定向 5 个测试文件 17/17 通过；`npm run typecheck` 通过；`git diff --check` 通过。
- **有意差异 / 未覆盖**：Mutica 将规划生命周期放在 JSON `status`，AgentFlow 用 `planning_status` 避免覆盖既有运行态；状态/优先级目前可在详情概览维护，没有增加项目列表排序、筛选控件或浏览器验收。项目 UI 图标使用文本/emoji 字段，未复刻 Mutica 的图标选择器。

## 2026-11-17 · T14c 服务端分组与 disjunctive facets 增量

- **分组实现**：`GET /api/tasks/groups` 返回 status/project/assignee/single-select property 分组目录和计数；`GET /api/tasks?group_by=…&group_key=…` 返回单个分组内的任务与分页。状态目录固定返回七种状态（即使计数为 0）；单选属性按配置顺序保留零计数选项和未设置组。未知属性与其他用户私有属性 fail-closed。
- **facet 实现**：`GET /api/tasks/facets` 返回 status/priority/assignee/creator/project/label/property 的计数；每个 facet 重新执行相同权限与筛选查询，并剔除自身维度条件，其他维度继续生效。属性 facet 还按任务属性作用域约束值，支持多选类属性逐值计数与 unset。
- **前端接入**：看板可按状态、项目、负责人、单选属性分列，使用服务端组计数和分组分页；状态列仍显示完整七列。状态/优先级/负责人/创建者/项目/标签/属性筛选器显示 facets 计数；创建者进入服务端过滤与保存视图；groupBy 随个人保存视图往返。
- **RED→GREEN / 验证**：MySQL `tests.test_task_grouping tests.test_task_metadata tests.test_task_saved_views` 20/20；包含 disjunctive status/priority/creator 计数、属性条件剔除自身后仍保留总筛选、私有属性隔离、组权限和空状态列。前端 `board-variants.test.tsx` 20/20，含分组键请求、facet 计数和创建者服务端过滤；`npm run typecheck` 通过；`git diff --check` 通过。
- **剩余（当时）**：T14 不得结案。Mutica 表格分组后来由后续实现补齐（见 T14d）；独立泳道视图、属性 facet 所有值类型的完整交互和跨范围撤权/大数据性能验证仍未闭环；没有浏览器验收。审计依据仍是本文件 T14 源码对照口径。

## 2026-11-18 · T17 Team 活动与领导者评估增量

- **身份快照**：migration `101_team_run_provenance` 在 `work_item_runs` 增加 `leader_team_id` / `is_leader_run`。只有运行入队时确认为团队领导者的运行才持有该快照；旧运行默认 `NULL/0`，任务后续换队、改派或更换领导者不会追溯升级权限。
- **成员状态**：`GET /api/teams/{ref}/members/status` 按现有 Team 私有访问门禁分页，统计执行中任务、最近活动以及 runtime 在线/不稳定/离线状态；活动任务逐条再走任务可见性检查，队列中任务可见但不伪装成运行中。
- **领导者评估**：当前可信任务运行中的 Team leader 可用工具记录 action/no_action/failed 评估；事件进入执行日志与团队活动页。no_action 不生成普通评论；已评估 no_action 的运行不能继续执行协作写操作，且只能在该运行尚未执行成功写入时追加 no_action。重复同一结论幂等，不同结论冲突。
- **并发门禁（已覆盖部分）**：AgentFlow 聊天工具写入、MCP/场景调用、自然语言完成评论和 leader 评估使用按数据库/run 隔离的 MySQL 命名锁。聊天工具和自然语言完成评论在副作用前持久化尝试收据；no_action 门禁和既有评估幂等检查使用新事务以避免 `REPEATABLE READ` 旧快照。运行内动作要求有持久的 `WorkItemRun`；缺少 run 时先结束空查询事务再拒绝。
- **修复前只读审计（2026-11-18）**：远程 `scripts/runtime_executor.py` 在完成后才上报 workspace/diff，`_run_has_workspace_writes()` 不读这些事件，且 run complete 与已通过 lease 检查的远程工具存在并发窗口；本机 task worker 的 `runtime_exec` 子进程可直接读写文件，不经过 AgentFlow 工具收据。结构化团队动作底层 helper 先提交副作用、后写 receipt。远程 MCP `approval_required` 也曾被当作成功写。对应修复进展见下项；进程树和 DSh 网络边界仍未闭环。
- **T17 服务端修复（2026-11-18）**：远程 leader 评估工具从目录移除，服务端拒绝回合中直调，最终 `<team_actions>` 评估在 workspace 事件收集后应用；`workspace.changed_files` / 非空 `workspace_diff.text` 纳入 no_action 写入账本，写后 no_action 会令 run 以 failed 收尾。`execute_tool` 与 `complete_run` 在同一个 `serialize_run_actions(run_id)` fence 内完成校验、副作用/事件与终态提交；获取 fence 后回滚旧事务并重新校验租约。结构化动作先持久化 `tool_attempt` receipt，副作用成功后转为完成 receipt；不确定 attempt 会拒绝重放，并被 no_action 视为已有写入；已完成动作的幂等重试保留。未绑定注册隔离执行器的本机 task `runtime_exec` 在 CLI 调用前失败关闭，普通聊天 CLI 路径未改。
- **直接进程与网络边界复核（2026-11-18）**：`backend/services/runtime_exec.py` 和 `scripts/runtime_executor.py` 都以 `start_new_session=True` 启动子进程，取消/超时通过 `killpg(SIGTERM/SIGKILL)` 终止当前进程组；远程成功路径轮询 CLI 主 PID 后收集工作区并提交 complete，不会在主进程成功退出后清理仍存活的同组进程。`_kill_process()` 在主进程已退出时直接返回；`setsid()` 脱离进程组的后代也无法由该 `killpg` 结束。当前 AgentFlow wrapper 没有 executor 专属 cgroup、Job Object 或 container 生命周期边界，故无法保证 CLI 自身及其未纳入工具 sandbox 的 detached child 在终态前消失。DSh 官方 local sandbox 文档说明其受限命令及后代可继承文件约束，Linux bwrap 使用私有 PID namespace；这只适用于确实经该 sandbox 启动的命令，并不证明整个 DSh CLI/MCP/其他子进程的生命周期会随 run 收尾。Codex/DSh 两种 executor 的外层 process group 仍有相同缺口。AgentFlow 本机 task 无注册执行器时已拒绝走 `runtime_exec`；普通聊天仍使用配置的本机 CLI、服务进程账号及其网络/文件权限，以保留既有聊天能力。
- **DSh 与 Codex 网络**：DSh runner 将 `DSH_PERMISSION_MODE` 固定为 `workspace-write`，本地 DSh 说明 Linux bwrap profile 使用私有 PID namespace 和 `--die-with-parent`，无可用 backend 时 sandbox fail-closed；但 DSh 官方 `SandboxMode` 明确只约束文件效果，网络与进程可见性不属于策略范围（[sandbox contract](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/sandbox.md)、[local backends](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/sandbox/sandbox-local/README.md)）。所以 DSh 文件 sandbox 本身不隔离网络；宿主能否连 loopback、私网或外网取决于另设的 OS/network controls，目前没有验收该边界。Landlock/Seatbelt 不提供 bwrap 的私有 PID namespace。Codex app-server 的每轮 turn 已显式传 `networkAccess:false`；本次又给 Codex `exec` 兼容模式添加 `sandbox_workspace_write.network_access=false` CLI override，Codex 官方 sandbox 协议/CLI 配置有相应字段（[app-server policy](https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/src/protocol/v2/permissions.rs)、[workspace-write policy](https://github.com/openai/codex/blob/main/codex-rs/prompts/templates/permissions/sandbox_mode/workspace_write.md)）。这项复核没有实测真实模型命令的网络阻断；Codex runner 自身仍需联网访问模型服务。
- **剩余验收门槛**：1）为每个支持平台提供 executor 范围的 OS 生命周期边界；用 fake CLI 派生调用 `setsid()`、关闭继承 stdio 后持续写文件的孙进程，证明终态前已结束，且取消/撤权可杀尽整个进程树；另以真实 DSh/Codex 工具调用覆盖内部 shell/MCP 子进程，证明 CLI 完成后无存活后代；无边界时 task run 必须在 CLI 启动前拒绝。2）给 DSh task 提供 OS 网络隔离和明确 egress allowlist/proxy；用真实 DSh backend 证明到 loopback、私网与未批准公网连接被拒，同时仅批准的模型/API 和资源端点可达；缺失控制时不能宣称 DSh 网络隔离。3）真实 DSh/Codex HTTP + MySQL executor 验收需报告实际 sandbox backend、enforcement 完整性、后代清理和网络探针结果。保持普通聊天配置路径可运行，并以聊天回归证明任务隔离设置不改变它。
- **后续验证**：此前修复的隔离 MySQL 模块 `tests.test_executor_events tests.test_executor_claims tests.test_team_activity` 57 项、`tests.test_teams tests.test_collab` 97 项通过；Codex exec 网络参数收紧后，`tests.test_runtime_executor_client tests.test_runtime_exec` 31 项通过。单项 Codex 网络参数测试先因 argv 缺少 override 失败，添加后通过；`codex exec --help` 返回 0，且输出支持 `--config` / `--sandbox`（未调用模型）。以上证明服务器竞态/receipt 与 CLI argv 组装，不证明真实 Codex/DSh 的 kernel sandbox 或 egress 行为；T17 仍为 in_progress。

## 2026-11-18 · T14e 任务泳道视图

- **Mutica 对照**：`packages/core/issues/stores/view-store.ts` 将 swimlane 分组定义为 parent/project/assignee；`packages/views/issues/components/swimlane-view.tsx` 每条泳道内按状态展示卡片，并提供泳道折叠、泳道排序和卡片拖放。AgentFlow 任务 API 原有服务端分组/分组任务分页已覆盖 project/assignee，但没有 parent 分组；任务更新 API 也没有通用 parent/project/position 条件更新。
- **实现**：任务页面增加独立泳道视图，按父任务、项目、负责人切换；每条泳道显示全部七种状态、卡片现有受权限约束的状态/指派操作和任务详情入口。泳道目录分页每页 20 条、单泳道任务分页每页 12 条，避免拉全量任务。服务端 `group_by=parent` 返回当前可见任务分组；仅在父任务本身可见时展示标题，否则使用通用标签。暂不提供拖拽改状态/归属/排序，待 T15 原子更新 API 建立后再接入，避免 UI 提交后端不支持的变更。
- **RED→GREEN / 验证**：MySQL `tests.test_task_grouping` 9/9，含父任务分组、组内任务范围和不可见父标题脱敏；前端 `board-variants.test.tsx` 23/23，覆盖分组选项、过滤参数、详情入口和服务端分页；`npm run typecheck` 通过；`git diff --check` 通过。
- **剩余**：T14 继续 in_progress。需完成泳道拖放及排序持久化（依赖 T15）、完整多类型属性 facet 交互、真实浏览器验收和跨范围撤权/大数据性能回归。

## 2026-11-18 · T18 Agent / 对话 / 知识 / 自动化 / 场景 / MCP / runtime 源码审计

- **Agent / 对话**：Agent CRUD、工具挂载和 conversation/run/event 持久队列已存在；AgentFlow 会话按用户隔离。Mutica 将会话放在 workspace/project 权限与任务队列口径中，两者授权模型不同，需维持“公开 Agent 可对话但不继承 owner 私有数据”的边界。
- **知识**：执行上下文只消费启用、已索引的来源和已存的 `AgentMemory` 文档分块。外部知识源更新后是否自动刷新索引、撤销 mount/禁用是否即时阻止旧摘录进入 prompt，当前代码审阅没有足够证据，应加 API/运行回归。
- **任务 runtime 配置**：远程 claim 包含 `model_name`，但 runner 目前只消费 prompt，未发现读取 `model_name` / `custom_args` / `custom_env`；直接聊天路径则将模型及参数传给 provider。需要比较真实 DSh/Codex 运行参数并修复或明确 intentional difference。
- **自动化 / 场景**：自动化已有 schedule/webhook/API、run_only/create_issue、持久运行和幂等处理；历史隔离 MySQL 回归需再纳入本波。场景有 run/lease/checkpoint/recovery，但 executor 支持 sequential/pipeline，其他路由类型会拒绝。Mutica 当前所审源码未找到等价通用 DAG executor，因此不把场景 DAG 归为已确认 parity 缺失。
- **MCP / 审批**：AgentFlow MCP 根据调用者授权、写工具逐次人工审批，审批绑定参数和工具 schema；Mutica 使用插件接入时批准，审批粒度属于设计差异。通用 `/agents/{agent_id}/approval-request` 创建接口的 agent/task 关联需补归属/权限测试；审计发现远程 `approval_pending` 写入计数误判已另列 T17。
- **远程 runtime**：AgentFlow 已有 credential、在线状态、claim/lease/fencing、心跳/取消/事件/工具调用/完成；远程队列只接受 dsh/codex，本地 provider 识别 hermes；应测试 UI/API 不误报未支持 runtime。Codex runner 使用 workspace-write、关闭网络、approvalPolicy=never，安全依赖 executor/project 资源绑定和 ACL。
- **本轮状态**：只读源码审计完成，T18 由 pending 转 in_progress；没有根据静态审计报告自动宣称 runtime 实测通过。下一步按知识刷新与撤权、model 参数传递、审批资源归属、自动化/场景类型和 runtime 能力分批添加隔离 API/HTTP/真实 executor 回归。

## 2026-11-18 · T15 任务契约源码对照

- **Mutica 证据**：`IssueResponse` 有 workspace-scoped `number/identifier`、可空 `start_date/due_date`、浮点 `position`、任务 `revision` 和字符串 priority 枚举 `urgent/high/medium/low/none`；更新使用 `expected_revision` 条件更新，旧 revision 返回 409。新 issue 默认 `todo`。
- **AgentFlow 现状**：`WorkItem.id` 是全局自增主键，详情 `TASK-{id}`；无 `start_date/position/revision`；`due_date` 为字符串且单项更新缺日历校验；priority 是数字 0–100（默认 50），创建/批量/单项接口验证口径不一致；默认状态 `backlog`，受理 `needs_triage` 是独立门禁。
- **早期兼容决策（后续已修订）**：当时先保留现有 `id` 和 `TASK-{id}`，不引入 workspace-scoped number，因为 AgentFlow 当前没有 workspace 实体且该 ID 被所有路由/外键引用。2026-11-19 增量已在保留 numeric `id` 的前提下增加 `number` / `identifier` API 字段；其单部署空间语义与限制见文档后部 T15 number/identifier 契约记录。`backlog + needs_triage` 继续与 Mutica 新建 `todo` 作为明确差异，不为显示对齐重写派发门禁。
- **实现顺序**：先用隔离 MySQL 覆盖 start_date 日期/null 语义、position 稳定排序、revision CAS 和所有写入口版本递增；前端暴露日期/position、409 冲突刷新入口；随后基于旧数值可表达的范围确定 priority 五档映射，统一创建/单项/批量/筛选/排序。旧数值无法无损恢复 urgent/none，需将映射规则写成兼容契约并测试，不能静默猜测。
- **范围状态**：只读源码对照完成，T15 进入实施；本条未新增 schema/API 代码、未跑业务数据测试。完整字段矩阵和证据见 T15 子任务审计消息与后续实施记录。

## 2026-11-17 · T14d 优先级 / 标签分组

- **源码对照**：Mutica `/home/malizhi/ai/multica/packages/views/issues/components/board-view.tsx` 与 `apps/web/public/product-design.html` 的任务看板分组定义包含 status / assignee / priority / project / label；AgentFlow 此前缺 priority 和 label 分组。该补丁沿用 AgentFlow 已有数值优先级三段语义；与 Mutica urgent/high/medium/low/none 五档的契约差异继续由 T15 处理。
- **实现**：`GET /api/tasks/groups` 增加固定顺序的 high/normal/low 分组（包括空组）、按标签目录生成分组（含零计数标签与无标签组）；标签值和无标签过滤在任务 ACL 内执行，标签名/颜色只从当前用户可见范围读取。任务列表与看板均可按 priority/label 分组、分页；保存视图白名单支持这两个分组键。
- **RED**：后端新增 priority/label 分组测试先因分组值返回 400；前端入口测试先因缺少「按优先级」选项失败；保存视图 roundtrip 先因新分组值被拒绝。标签测试同时验证零计数列、无标签、隐藏标签 404 与不泄漏目录。
- **GREEN**：隔离 MySQL `tests.test_task_grouping tests.test_task_metadata tests.test_task_saved_views` 22/22；前端 `board-variants.test.tsx` 22/22，覆盖看板/列表入口、分组键请求和保存视图往返；`npm run typecheck` 通过；`git diff --check` 通过。
- **剩余**：T14 保持 in_progress：独立 swimlane 视图、多类型属性 facet 交互、浏览器实测、跨范围撤权及大数据性能仍未闭环。

## 2026-11-18 · T14f 类型属性 facet 与列表并发回归

- **属性 facet**：逐类型核对后确认 text/URL 的等值/包含、number 的大小比较、date 的前后比较，以及 select/multi-select、checkbox、actor/multi-actor 的值选择和 unset 均有 UI/API 路径。修复文本/URL 把保留值 `__none__` 当作普通筛选值时被服务端误解为 unset 的问题；界面禁止将它作为普通字面筛选，并保留显式“未设置”。属性作用域外 unset facet 计数与清除当前属性后仍残留草稿也已修复。
- **拖放联动 T15**：看板可按状态列拖动任务改变状态，也可按人工 position 排序拖动卡片；泳道支持同泳道 position 拖放。提交携带任务 revision；服务端批量冲突为整批回滚。前端 board-variants 覆盖列间状态拖动、同列排序、泳道排序、拒绝后恢复及 stale revision。
- **RED→GREEN / 验证**：facet 保留字回归先因按钮仍可用失败；修复后 `task-property-facets.test.tsx` 6/6。当前前端全量 `npm test` 50 个文件/440 项通过，`npm run build`（含 `tsc`）通过。已在现有 5173 页面用 Playwright 拦截 API 做桌面 1440×1000 与窄屏 390×844 流程验证：facet 载入、清除草稿、计数展示均无横向溢出、console/page/request 错误。
- **范围边界**：T14 仍 in_progress；跨范围撤权交错和大量任务下的性能没有验收。Mutica actor 候选仅 member；AgentFlow 支持 member、Agent、Team，是现有扩展，待产品是否收窄的决定。

## 2026-11-18 · T15 批量 CAS 全请求事务

- **缺陷证据**：每项任务 helper 会调用 `commit()`；第二项 expected revision 冲突时 API 返回 409，但第一项已提交。并发写发生于前项提交后时也需重新校验后项客户端 revision。
- **实现**：批量 API 使用独立 connection 的外层事务和 `Session(join_transaction_mode="create_savepoint")`。现有 helper 的 commit 只释放 savepoint；所有目标成功后才提交外层事务，任一权限、状态、revision 或 helper 冲突会回滚整个批次。单项 helper 和旧客户端无 revision 路径不改。
- **RED→GREEN / 验证**：RED 复现 HTTP 409 但第一项仍是 `high/revision=2`；GREEN 后第一项回到 `none/revision=1`，第二项并发值 `urgent/revision=2` 保留。第二连接还确认状态 helper 的中间 commit 对外不可见；成功后 status/priority 一起发布。隔离 MySQL `tests.test_task_revision tests.test_collab tests.test_task_priority tests.test_task_position` 75/75，171.557s；`py_compile` 与 scoped `git diff --check` 通过。

## 2026-11-18 · T17 Runner 进程组生命周期增量

- **实现**：Linux runner 为每条任务运行创建唯一 systemd user scope，scope 使用 control-group 生命周期收束脱离普通进程组的后代；结束/异常/取消/租约路径均停止 scope。systemd user manager 不可用时在 CLI 启动前失败关闭，不回退到 `killpg`。Codex exec 兼容路径显式传 `sandbox_workspace_write.network_access=false`。
- **验证**：fake CLI 用 `setsid()` 后代证明单独杀 leader 留下子进程、停止 scope 可终止整个树；executor 生命周期相关用例 4/4、`tests.test_runtime_executor_client` 32/32、manager 不可用 fail-closed 1/1。Codex sandbox 在本地 loopback probe 未能运行，因此不代表真实网络隔离证据。
- **范围边界**：记录该增量时，本机尚无 DSh CLI；后续真实 DSh 项目任务写入已通过（见本文件末尾的实测），但 DSh OS egress、取消和实际子进程回收仍未验收。Linux system scope 不等于 DSh 网络隔离。

## 2026-11-18 · T18 隐私、撤权与 runtime 增量

- **L0 / 知识**：L0 抽取写入会话 owner 与 `source_conversation_id`；管理员也不能探测他人的抽取端点或读取私密记忆。知识源新增 `index_generation`（migration 106），旧索引 worker 不能覆盖被替换/撤权后的来源状态。隔离 MySQL `tests.test_l0_extractor tests.test_l0_job` 21/21，知识安全和迁移 45/45。
- **Agent / 权限**：删除公开 Agent 若仍关联其他用户的私密会话返回 409，避免删除对方历史；会话隔离不依赖 Agent 可见性。审批 `task_id` 做严格正数/INT 上限验证，跨 owner list/respond 维持拒绝；与相关任务/审批 suite 合计 144 项 MySQL 回归通过。
- **浏览器身份**：登录/退出只广播随机通知，不广播用户或凭据；其他 tab 立即清聊天和 identity-scoped cache，再重载。窗口重新获得焦点时绕过缓存核验服务端 cookie；旧身份延迟响应不会回填。当前全量前端 50 文件/440 项、typecheck/build 均通过。
- **远程 Agent model**：DSh headless 不支持 `--model`，runner 现把合法 `provider/model` 以本次运行独占 profile patch 写入并与 MCP patch 合并，文件权限 0600；DSh 没有 per-run custom_args 协议，继续 fail-closed；Codex model/custom_args 维持 argv 传递。fake DSh 与 claim/runner 隔离 MySQL 53/53，未调用真实模型。
- **会话生命周期**：实现 owner-only Web 会话硬删除；先封为归档只读，再停止 queued/running ChatRun 和直接场景关联的 SceneRun，未达终态时返回结构化 409 并保留归档历史供重试，终态后清会话、消息及相关执行记录。归档/发送锁同一会话行，避免旧快照在归档后落新消息。SceneRun 使用 migration 108 `cancel_requested_at`，由 lease checkpoint fence 阻止下一节点。queue 与同步 ChatRun 终态写均行锁 fence，取消先提交时会丢弃迟到模型回复；直接 `@场景` 的 `_enqueue_web=True` 路径也会正确收尾 ChatRun。记忆正文保留、source conversation FK 置空；ProjectFileOperation 和项目资源保留，删除后其 legacy scalar source message 链接不可再解析。task channel/scene/automation 的生命周期操作返回 404，不会破坏任务运行历史。
- **RED→GREEN / 验证**：RED 覆盖归档仍让 run 写 done、DELETE 缺失、直接场景缺少 ChatRun fence、SceneRun 无取消字段/检查点、停止后迟到回复覆写终态，以及归档与发送旧快照竞态。最终隔离 MySQL 定向 `test_web_direct_scene_message_is_fenced_by_a_chat_run`、同步直调停止、queued worker stop 迟到回复三项 3/3；模块 `tests.test_chat_archive tests.test_chat_queue tests.test_orchestration_executor_chat_context tests.test_public_agent_chat_tools tests.test_migrations` 108/108，201.483s。Python `py_compile`、scoped `git diff --check` 通过。前端删除确认、409 保留只读状态、task-channel 无破坏操作共纳入全量前端 50 文件/440 项与 build。
- **剩余**：T18 仍 in_progress。自动化身份/幂等、通用 approval-request Agent/task 关联矩阵、真实 DSh/Codex provider、runtime 覆盖与端到端场景/自动化验证尚未全部闭环；DSh `custom_args` 的协议差异保留 fail-closed。

## 2026-11-18 · 决策小模型调用路径复核

- **路由调用点**：`/api/{domain_id}/route` 与 `/api/gateway/route` 调用统一 `route_to_agent`。该层先按调用者 ACL、capability 和负载过滤候选，再让仅显式启用 `route` 用途的健康模型在剩余候选中排序；未登记/未绑定/不可用时沿用确定性最低负载路由。
- **聊天调用点**：`chat_service` 分别接入显式绑定的 `chat_triage`（直接答复/工作区操作/场景调用）和白名单 `simple_task`（单句加工/受约束文件内容生成）。每个用途独立开启，失败或未配置都回既有 Agent 路径；聊天命令只使用当前调用者自己的域和模型目录。
- **任务派发边界**：指定 Agent 的任务按该 Agent 执行，指派团队的任务交团队领导者；小模型不覆盖已经明确的负责人。模型辅助选择仅用于能力路由入口。
- **验证**：随机 schema 隔离 MySQL `tests.test_decision_inference tests.test_decision_route_http tests.test_decision_chat_commands` **29/29 通过**，覆盖绑定门禁、未绑定零请求、候选过滤、置信/云端回退、聊天分诊和命令入口。模型端点通过 mock transport，不代表真实模型服务已联调。
- **范围结论**：决策模型不是只做登记页面，已有路由与聊天执行调用点；此前被问及的“真实 DSh/Codex 执行器实测”不属于这些小模型推理路径，仍需独立完成。此复核没有修改推理代码。

## 2026-11-18 · T15 非 HTTP revision 写入审计

- **审计范围**：`collab_service`、`team_service`、`team_agent_actions` 和 `agent_chat_tools` 的内部任务写入。ORM 任务实体使用 SQLAlchemy `version_id_col=revision`，普通状态/指派/团队动作写会做 revision CAS；聊天工具复用任务 API handler；结构化团队动作额外处于 run fence 并写幂等 receipt。直接批量 SQL 子任务 detach 已显式 `revision = revision + 1`。
- **结果**：未发现绕过 revision CAS 的写入口，没有新增代码。已有隔离 MySQL `tests.test_task_revision tests.test_collab tests.test_task_priority tests.test_task_position` **75/75** 为相关写入回归证据；本轮剩余大规模并发/真实浏览器验收。

## 2026-11-18 · T15 同 revision 并发 HTTP 写者

- **测试设计**：两个独立认证 TestClient 都提交 `expected_revision=1`；在 `_visible` 完成后通过 barrier 同时放行，确保双方确实读取同一个版本快照后再写。
- **结果**：严格一请求 200、一请求 409 stale revision；最终 title 是获胜值、revision 恰为 2，不存在静默覆盖。批量冲突事务已有竞争 writer 注入用例，证明请求 409 时第一项回滚、第二项的竞争更新保持不变。
- **验证**：隔离随机 MySQL `tests.test_task_revision` **11/11**，26.034s。没有修改服务端实现；仍需真实浏览器编辑冲突体验与更大并发量负载验收。

## 2026-11-18 · T18 审批资源归属审计

- **创建边界**：创建通用审批请求要求 Agent owner、公开 Agent 调用者或管理员；审批 owner 固定为当前认证用户。关联 task 先经 `tasks_api._visible`，并要求该任务存在对应 Agent 的 WorkItemRun。
- **读取/处理边界**：审批列表和响应都限定当前用户 `owner_id`，管理员也不绕过 owner 条件。该模块没有直接发现跨用户读取或 task ACL 越权。
- **验证**：随机 schema 隔离 MySQL `tests.test_human_approval_api` **14/14**，以及 `tests.test_project_members tests.test_team_project_authorization_mysql` **8/8**。未单独覆盖项目成员正向创建审批关联与管理员不能读他人审批的专用 HTTP 测试；现有实现复用 `_visible` 和 owner filter，对应权限已有直接/周边测试。

## 2026-11-18 · T18 公开资源授权路径复核

- **RED→GREEN**：发现项目负责人引用与默认 Agent/任务负责人权限口径不一致：公开 Agent 能在后两种路径中使用，但 `_validate_lead` 只接受自有 Agent。新增 `test_public_agent_can_be_selected_as_project_lead`，原行为返回 400；修复后允许引用自有或 `visibility=public` Agent。公开 Agent 凭据负向测试也补了 api_key 脱敏断言。
- **验证**：随机 schema 隔离 MySQL `tests.test_project_planning tests.test_resource_visibility tests.test_project_members tests.test_agent_execution_context tests.test_project_resources` **38/38**；所改 Python 文件 `py_compile` 与 scoped `git diff --check` 通过。
- **挂载边界审计**：当前显式跨 owner mount 表只有 `AgentMemorySpaceMount`（Agent→MemorySpace），公开撤权/项目成员撤权在每次读取和 Agent 执行时重新检查；`AgentTool` 是已有资源绑定、`ProjectResource` 是 repo/path 配置、Team asset claim 是转移归属，均不是通用公开资源 mount。用户提出的 Project/scene/team/agent/knowledge 等跨实体可挂载仍没有统一表与完整语义，尤其读取范围、能否执行、源撤权/删除后的处理待单独定义；本轮没有创建含义未定的 mount schema。

## 2026-11-18 · T18 自动化 API 调用者与触发器绑定

- **RED→GREEN 身份**：API trigger route 将已认证调用者传给 service，并和 delivery/run 在同一事务创建 `AutomationRun.requested_by_id`。协作者 B 使用 A 的可见自动化触发 API 时，不再继承 trigger creator A 的 Agent 权限；executor 以 B 的身份重新检查 Agent/team/project 执行权限，失败时不创建任务。
- **RED→GREEN token 路径**：原 service 仅全局按 hash token 查 API trigger，没有核对 URL 中的 `automation_id + trigger_id`。新增范围条件后，A 的可见路径不能借 B 的私有 trigger token；无匹配时返回不可见/不存在口径，不创建 delivery/run。
- **身份口径**：有登录的 API 调用记录真实 caller；schedule/webhook 继续使用 trigger creator 作为明确的无人值守/外部 bearer principal，executor 会重查 active 与 automation writer 授权。没有让自动化 owner 身份提升到其 Agent 权限。
- **验证**：两项 RED 分别复现身份被提升与错配 token 返回 202；修复后完整随机 schema MySQL `tests.test_automations_v2 tests.test_automation_executor tests.test_governance_ledgers` **84/84，211.636s**。runner 正常 finally 清理 schema。未实测真实 webhook 发件方、浏览器或 CLI/runtime。

## 2026-11-18 · T17 本机运行时可用性检查

- `codex` CLI 可执行，版本 `0.169.0-alpha.11.1`；`codex exec --help` 显示支持 `--sandbox` 和 `--config` 覆盖。`dsh` 不在当前 PATH；systemd user manager 可访问。
- **实际 sandbox 探针**：本机 Codex CLI 以 `workspace-write` + `sandbox_workspace_write.network_access=false` 执行只读连接尝试 `http://192.168.36.129:5173/`；socket 在连接阶段返回 `EPERM / Operation not permitted`。这证明该 CLI 构建在此配置下阻断本地网络访问；没有尝试外部目标，也没有业务执行。
- **剩余边界**：该次本机运行时可用性检查未验证 Codex 任务写入与后代进程停止，也未实际连接外部 provider；这不是 DSh egress 证据。后续 Codex/DSh 项目写入结果与尚未通过的 Codex 取消验收见本文件后续 T17 记录。

## 2026-11-18 · T17 真实 Codex CLI 运行器烟测

- 直接调用 `scripts/runtime_executor.py` 的参数构造和 `_spawn_runtime_process`，在临时隔离 `CODEX_HOME`（仅复制本机认证文件，未加载用户配置/规则/MCP/AgentFlow 工具）、临时工作目录下，使用 `read-only` 和 `sandbox_workspace_write.network_access=false` 执行固定短提示。
- Codex 返回 `AGENTFLOW_CODEX_SMOKE_OK`，退出码 0；独立 systemd user scope 启动态为 `active`，清理后为 `inactive`。临时目录已删除，没有改仓库、数据库或服务。
- 该 smoke 证明本机真实 Codex CLI 可通过当前 runner 的 scope 生命周期完成一次无写入调用；没有验证项目任务的文件工具、副作用、取消后代进程，也没有执行 DSh；与 localhost sandbox EPERM 探针共同构成有限 egress/runner 证据，不替代完整 T17 验收。

## 2026-11-18 · T18 场景节点工具副作用恢复去重

- **RED→GREEN**：原 RED 模拟 `create_project` 已提交后场景 worker 进程退出；lease 到期重试会再次创建项目（1 个变 2 个）。migration 109 新增 `scene_node_tool_receipts`，通过唯一键 `(scene_node_run_id, execution_key)` 防同一节点重复提交；执行键由规范化 tool 名称和参数计算，`started` 收据在副作用调用前单独持久化。
- **恢复规则**：成功收据直接复用 JSON 结果并允许节点继续；若收据仍是 `started` 或恢复时模型要执行与已有收据不匹配的另一个写工具，将节点设为 `outcome_unknown` 并停止自动重放。API `/runs` 显示节点状态和“副作用可能已经发生”错误。收据/节点的 run lease 与取消状态在执行前后复核；普通 web/task chat 没有场景节点上下文，不走此收据路径。
- **验证**：项目副作用后中断恢复仍只有 1 个项目；成功 receipt 后中断能够复用收据并完成场景；场景不创建普通 ChatRun。相关迁移/唯一键定向 3/3，随机 schema MySQL `tests.test_orchestration_executor_chat_context tests.test_chat_archive tests.test_chat_queue tests.test_public_agent_chat_tools tests.test_chat_tool_arguments tests.test_chat_tool_protocol tests.test_chat_runtime tests.test_agent_execution_context tests.test_migrations` **133/133 通过**。`py_compile` 与 `git diff --check` 通过。

## 2026-11-18 · 并行修复的跨模块集成烟测

- 在同一个随机 MySQL schema 中顺序运行 6 条关键回归：自动化 API 调用者身份、跨 automation/trigger token 错配、公开 Agent 项目负责人、task metadata scopes 查询数量与 ACL、场景副作用崩溃后不重放、成功收据恢复复用。
- 结果 **6/6 通过**，用来检查本波多个 agent 的改动合并后可以共同初始化、写入和读取同一 schema。它不是全量后端或完整业务端到端验收。

## 2026-11-18 · T14 元数据 scope 查询放大修复

- **RED→GREEN**：`available_scopes()` 原实现逐个 Project/Team 执行 ACL 查询；4 个项目加 4 个团队时记录到 16 条 scope 相关 SELECT。改为两个批量 SQL 子查询分别筛选项目拥有者/成员和团队拥有者/成员；用户路径实际 2 条，admin 仍读取全量 scope。
- **权限保持**：当前公开项目/团队可浏览，不因此自动获得其任务 metadata scope；因此 public/unrelated 继续排除。原有成员撤权后 properties/filter/label 返回 404 用例覆盖请求级权限撤销。
- **验证**：随机 schema 隔离 MySQL `tests.test_task_metadata tests.test_task_grouping tests.test_task_priority` **29/29，69.524s**；修改 Python 文件 `py_compile` 通过。大数据行数压测和复杂并发撤权仍未验收。

## 2026-11-18 · T14 5,000 条任务列表性能基线

- **隔离数据**：临时随机 MySQL schema，5,000 条 Alice 可见任务、500 条 Bob 私有任务；共 5,000 个标签链接和 5,000 个属性值。测试 runner 最终清理 schema；没有访问业务 schema、改业务代码或重启服务。
- **观测**：`GET /api/tasks?limit=50` 返回 50/5,000 条但发出 54 个 SELECT，其中 50 个是逐行标签查询；默认页查询 `EXPLAIN` 为 `work_items type=ALL`、无使用索引、扫描估算 5,530 行并 `Using filesort`。本次约 86.71ms。Facets 为 17 SELECT/256.01ms；状态分组 4/18.29ms；标签分组 8/67.83ms。
- **判断范围**：确认存在标签 N+1 和列表全表扫描/filesort；5,000 行单次耗时只是小规模基线，不构成更大数据下达标证明。索引候选还在独立评估，避免未验证地引入写放大或无效复合索引。标签批量读取修复完成后需重跑相同夹具作对照。

## 2026-11-18 · T14 任务列表标签批量读取

- **RED→GREEN**：新增查询计数用例，原实现 4 条可见任务会执行 4 条重复结构的 `task_labels` SELECT。改为 `_task_dicts_with_labels` 一次取回当前页关联标签，再按每条任务自己的 scope 做过滤；user/project scope 和错误跨 scope 关联都有回归断言。
- **验证**：隔离 MySQL `tests.test_task_metadata tests.test_task_grouping` **24/24**，61.371s；目标查询计数用例单跑通过；`py_compile` 与 scoped `git diff --check` 通过。修复后 5,000 行夹具对照见下条。

## 2026-11-18 · T14 Team / 旧 Squad scope 批量解析

- **RED→GREEN**：继续审查批量标签 serializer 时发现第二条分支：每条 `team_id`、Team assignee 或 legacy Squad assignee 任务都会通过 `task_scope()` 单查 Team。4 条混合 Team scope 任务 RED 出现 4 次 SELECT；新增 `task_scopes()` 在一条查询内批量解析 Team ID 与 `legacy_squad_id`，然后按原 project→team_id→team/squad assignee→user 顺序确定范围。
- 标签仍只在任务 scope 与 label scope 相同时序列化。覆盖 `team_id`、Team assignee、legacy Squad assignee 和标签内容。
- **验证**：隔离 MySQL `tests.test_task_metadata tests.test_task_grouping` **25/25，78.327s**；Team scope 的 RED/GREEN 定向测试、`py_compile`、scoped `git diff --check` 通过。修复后 5k 对照基准待跑。

## 2026-11-18 · T14 5,000 条任务列表修复后对照

- 同 seed 随机 MySQL schema（5,000 Alice 可见任务、500 Bob 私有任务、5,000 labels/properties），首页 50 条刻意包含 20 条 `team_id` 与 20 条 legacy Squad 任务。三个请求样本查询数都为 **6 SELECT**：关联标签 1 条、40 个 Team/legacy scope 行共享 1 条 Team 查找；原来基线为 **54 SELECT**，其中 50 条逐行标签查询。
- 首次/热样本端到端分别 152.58/25.37/26.26ms，SQL 总时间 12.80/10.88/10.38ms；冷样本不与热样本平均，热请求中位数 26.26ms。与原 86.71ms 单样本相比只视为观测，不作严格性能百分比结论。
- 排序 `EXPLAIN` 未变化：`work_items type=ALL`、key NULL、约 5,512 rows、`Using where; Using filesort`。批量 N+1 已消失，但全表排序是独立问题；下一步在 disposable 20k/50k、高低可见率数据上实际比较候选索引与优化器选择，再决定是否新增 migration。临时 probe 和随机 schema 均清理，无业务库/服务变更。

## 2026-11-18 · T14 50,000 条任务排序索引候选

- 50k 隔离 fixture：45k active（未归档），Alice 可见 36k（80%），Bob 可见 450（1%），项目过滤 9k；各配置三个请求样本。基线 Alice `ALL ~49,912 + filesort`，页 74.25ms；Bob 走既有 index_merge ~501 行但仍 filesort，页 18.66ms。
- 临时 `(updated_at,id)` 被优化器用于 Alice 80% 可见默认列表，反向索引扫描且 filesort 消失；页中位 38.78ms（基线快约 48%），COUNT 仍全表扫描。Bob 1% 可见时优化器不选该索引，仍由 index_merge + filesort。
- ACL 专用 creator/assignee 复合索引（分别或同时）都未被优化器选择。项目过滤的 `(project_id,updated_at,id)` 被采用，filesort 消失，页中位 23.83ms（项目基线 36.39ms，快约 35%）；COUNT 仍使用现有 project_id 索引。
- **实现决策**：新增默认 updated_at 与 project updated_at 两个复合索引有实测收益；不会改写 ACL 查询，不声称改善低可见率用户或 COUNT。migration 110 与 ORM metadata 已加入 `ix_work_items_updated_at_id(updated_at,id)`、`ix_work_items_project_updated_at_id(project_id,updated_at,id)`，保留旧 `project_id` 单列索引；DOWN 只删新索引。
- **GREEN / 验证**：相关随机 MySQL migrations/task_metadata/task_grouping suite **61/61**；补充 down rollback 专项 1/1；迁移 idempotency、列顺序、旧项目单列索引和 ORM metadata 均覆盖。50k 随机 schema 用 production index names 验证 planner 对 Alice 80% 可见默认页和项目筛选页采用索引、filesort 消失；Bob 1% 可见仍选现有 index_merge，COUNT 成本仍在。schema 清理，无业务库/SQLite/服务操作。生产真实行数上的建索引耗时/IO未测，现有 `CREATE INDEX` 迁移不等于对大表零锁承诺。

## 2026-11-18 · T14 默认任务列表索引审查

- 默认 ACL 形状为 `archived_at IS NULL AND (creator_id=:user OR (assignee_kind='member' AND assignee_id=:user)) ORDER BY updated_at DESC, id DESC LIMIT/OFFSET`；当前各 ACL 列是单列索引，没有 `updated_at` 索引。OR 访问路径和排序要求使当前 5,500 行 EXPLAIN 选择全表扫描/filesort。
- 单加 `(updated_at,id)` 可能按顺序扫描后过滤，但可见率低时要读很多索引项，优化器也可能仍选 table scan；按创建者/指派分支建复合索引也不能自动消除 OR 后全局排序。若要稳定避免 filesort，需要考虑分支化/归并查询，并保留两支重叠去重、其他过滤、count 与 offset 的一致语义。
- **结论**：不根据 5,500 行单次 explain 直接新增多组索引。先测 50k+、不同可见比例和实际过滤；对任意 status/assignee/property/search/sort 组合，一个索引无法覆盖。新增 MySQL 索引有建索引 DDL 锁/隐式提交、磁盘和每次写维护成本。

## 2026-11-18 · T17 Codex 临时目录写入烟测

- 使用 `scripts/runtime_executor.py` 的真实 `build_cli_argv` / `_spawn_runtime_process` 和 systemd user scope；隔离临时 `CODEX_HOME` 仅复制 auth 文件（0600），没有 config、MCP 或项目规则。Codex CLI 在私有 `/tmp` 工作目录创建固定 marker，内容逐字匹配，退出码 0，runner scope 收尾 inactive；temp 在 finally 删除。
- argv 含 `workspace-write` 与 `sandbox_workspace_write.network_access=false`。没有触碰项目、数据库、服务，也没有探测外网。该证据仅证明临时目录写入及 scope 正常收尾；不能代替 AgentFlow 项目任务工具、取消后代或 provider egress 的验收。

## 2026-11-18 · T17 真实 Codex 项目任务文件写入

- **安全夹具**：现有 `scripts/e2e/run_project_executor_acceptance.py` 的 `local_directory + in_place` 模式；独立随机 MySQL、独立 FastAPI/daemon、私有 `/tmp` 项目 checkout，仅有 README。真实 Codex 使用临时 CODEX_HOME（只有 0600 auth.json）；执行前由 env-isolating wrapper 去掉 `DATABASE_URL` / daemon 凭据。执行模式 `exec` 的实际 argv 校验 `workspace-write` 与 `sandbox_workspace_write.network_access=false`，不配置其它项目资源，也不执行外部仓库操作。
- **结果**：真实 daemon 领取 AgentFlow 项目任务后 Codex 在临时 README 精确追加一次 `AGENTFLOW_WORKSPACE_ACCEPTANCE_20261116` 行；原内容完整保留，run=`succeeded`，6 条执行事件（started×2、text×2、usage、completed），CLI exit 0。脚本还验证 local-directory 锁/临时 workroot 清理，以及另一用户的 patch 访问返回 404。随机 schema 和整个临时目录已清理，当前运行的用户服务/daemon 未触动。
- 首次默认 app-server 模式在生成文件前 failed（`Codex app-server 已关闭输出流`）；切到明确的 `exec` 执行模式后通过。该结论适用于本次 CLI/项目任务链路，不证明真实 Codex 中断后代回收或外部 provider egress。DSh 项目任务的独立真实执行器结果记录在下方。

## 2026-11-18 · T17 真实 DSh 项目任务与 Codex 取消验收

- **DSh 项目任务通过**：真实 DSh daemon 注册/claim 后执行临时 `local_directory + in_place` 项目任务，在 README 精确写入 `AGENTFLOW_WORKSPACE_ACCEPTANCE_20261116`，run succeeded；另一用户读取 patch 返回 404，目录锁已释放，随机 schema 和临时目录清理。此结果只证明 DSh 项目任务写入链路，不外推到取消、后代回收或 egress。
- **Codex 取消未通过**：真实 runner 中 run 在创建 child marker 前进入 `failed`；脱敏事件类型为 `started×2、warning、failed`，没有公开原始错误文本。其后发现 Codex 仍在唯一临时项目目录对应的 systemd scope 中运行。该 scope 为 `agentflow-runtime-9ec5b7abae794fb19aebc07d2215a99d.scope`；按 `/proc` cwd 与 cgroup 归属到本次临时项目后精准 stop，复核 `ActiveState=inactive`、`MainPID` 与 `ControlGroup` 为空、进程已退出；`systemctl list-units agentflow-runtime-*` 当前为空。
- **harness 修复**：daemon capture hook 记录本次唯一 acceptance id、Codex wrapper argv0、临时 project cwd 和 systemd scope unit；另记录 task/run 生命周期。finally 即使数据库 run 已 failed，也只停止本 harness 精确记录的项目 scope，并等 unit inactive、cgroup.procs 为空后清理 temp。新增启动时 hook 检查和生成 daemon 代码编译检查。外层脚本与生成脚本静态编译通过。该修复后没有重跑真实模型请求，因此取消/后代回收仍待实际验收。

## 2026-11-18 · T15 真实浏览器 revision 冲突

- **浏览器覆盖**：隔离 MySQL + 独立临时后端/Vite/Chromium。浏览器停留在详情旧 revision 时，测试先通过同一认证会话写入竞争版本，再令旧编辑响应 409；界面展示最新值及显式重载动作。发现点击重载后表单仍留有旧草稿，因此按 RED→GREEN 补 `task-revision-ui.test.tsx` 并修正 `TaskDetail`：重载关闭编辑表单、清除冲突提示；再次编辑从最新 task state 初始化。
- **验证**：新 UI 回归先因旧草稿仍在 DOM 中失败，修复后 `task-revision-ui.test.tsx` **3/3**，`npm run typecheck` 通过。完整隔离浏览器验收 **18 条流程通过、errors=[]**，包括创建项目任务、详情父/项目/日志、状态七项、评论、分页、场景和移动卡片；并发冲突后的截图 `/tmp/agentflow-browser-task-revision-conflict.png`。
- 首次浏览器运行已执行完整新冲突步骤，但后续旧评论断言因正文与时间线各出现一个“评论已删除”而有 locator 歧义；将断言限定到活动时间线后重跑全流程通过。这只是 e2e selector 修正，无产品代码缺陷。

## 2026-11-18 · T14 任务 metadata 成员撤权交错

- **RED 复现**：Team/Project 成员 Bob 创建的任务在成员关系删除后仍按现有 creator 规则可读；`GET /api/tasks/{id}` 却继续返回 Team/Project 标签名、属性定义和值。通过第二个 MySQL Session 在详情 `_visible` 已通过、metadata 序列化刚开始时提交撤权，原请求仍返回私密属性值。问题不是任务本体 ACL，而是任务可读路径绕过了 metadata scope ACL。
- **修复**：详情 metadata 在读取前按当前 `scope_visible` 检查，并在读完后再检查一次；scope 已撤销时保留任务本体响应但将 labels/properties 脱敏为空。每次 ACL 重验使用从请求 DB bind 创建的独立 Session/事务，避免同一请求的 MySQL `REPEATABLE READ` 旧快照继续认定成员有效。按 task_id 读取标签/属性目录也增加当前与响应前检查，撤权期间返回 404；无 task_id 的目录对可见 scope 集合做响应前校验。任务列表仅序列化当前可见 scope 的标签，label join 仍先按任务自身 scope 过滤，并在序列化前再校验一次 ACL；属性筛选/排序、label/project filter 和属性分组在返回前重验，facets/标签分组若发现 scope 集合在请求中变化则 404，避免混合撤权前后的计数/目录。个人保存视图本身保留用户保存的 ID 条件；撤权后应用 property/label filter 时由任务 API 拒绝，视图不会把隐藏属性名或值带回。
- **竞态 RED→GREEN**：新增 MySQL 回归分别在 Team 与 Project 详情读取过程中撤销成员；在列表已经解析 task scope 后撤销 Team 成员；在 facet 已拿到旧 scope 快照、property group 已检查 definition 后撤销；以及 task_id 标签/属性目录解析 scope 后撤销。旧行为的详情与列表测试先因返回私密值/标签失败；修复后详情脱敏、列表去除标签，目录/facets/groups 返回 404。顺序撤权测试还覆盖详情、按 task_id 与通用目录、列表、facets、标签分组、保存视图读取和保存筛选应用路径。
- **查询影响**：随机 schema 观察到 MySQL 默认 `@@session.transaction_isolation = REPEATABLE-READ`。20 个属性 ID 的任务列表筛选原本触发 60 条 Team scope SELECT；批量验证后固定为 2 条（初验 + 响应重验）。同样的 20 个筛选 ID + 20 个属性 facets 原本因 `query_without()` 重复验证触发 31 条 Team scope SELECT；复用一次已批验的 definitions/value 后固定为 4 条（含 facet scope 目录和最终两次检查）。Team 列表另有每页 1 条 Team/旧 Squad scope 映射查询与 1 条标签 join；双重 `current_available_scopes` ACL 快照各含 Project、Team 两条查询，故会额外增加 2 条 Team + 2 条 Project SELECT，不随任务行或属性 ID 数增长。此前 5k 列表 6 SELECT 的基线是在双重 scope ACL 检查前测得；本轮没有重跑 5k/50k 页面耗时或完整行数压力，因此旧基线不代表当前代码总 SELECT/时延。
- **验证**：随机 schema 隔离 MySQL `tests.test_task_metadata tests.test_task_grouping tests.test_task_saved_views tests.test_task_priority` **40/40，96.777s**；包含 RR 中途撤权和 20-ID 列表/facets 查询计数 RED→GREEN。修改后的 Python 文件 `py_compile`、`git diff --check` 通过。没有 SQLite、业务 schema 或运行中服务操作。

## 2026-11-18 · T14 任务列表 COUNT 全表扫描评估

- **隔离夹具**：随机 MySQL schemas `af_test_2672060_de21785b`、`af_test_2683705_1289c286`、`af_test_2787543_3b74b05d`、`af_test_2791774_56662d72`；确定性插入 50,000 条任务，45,000 条未归档。Alice 创建 20,000 条并被指派 20,000 条（36,000 条可见、活跃可见率 80%）；Bob 创建 500 条（450 条可见、1%）；project 1 有 10,000 条（9,000 条活跃）。随机 schema 均由 MySQL test runner 清理。
- **RED / 原始 SQL 与真实 ORM**：默认非管理员无项目筛选的 ACL 是 `archived_at IS NULL AND (creator_id=:user OR (assignee_kind='member' AND assignee_id=:user))`。真实 `_filtered_task_query(...).order_by(None).count()` 编译成 SQLAlchemy count 子查询，计数语义未改，Alice/Bob 分别得到 36,000/450；每次 count 是 1 条 SELECT。无候选索引时 Alice 计划为 `ALL`、估 49,245 行、`Using where`，12 次中位 13.550ms；Bob 计划为旧 `index_merge`、估 501 行，12 次中位 1.166ms。原始 SQL 的 project count 走 `ix_work_items_project_id`（估 10,000 行），project page 走 `ix_work_items_project_updated_at_id` 并反向索引扫描、不做 filesort；项目 count 本身不全表扫描。
- **候选覆盖索引 A/B**：仅在随机 schema 临时增加 `(archived_at,creator_id,assignee_kind,assignee_id)`，没有改模型或 migration。优化器确实把它用于高可见 Alice 的真实 ORM COUNT：计划从 `ALL` 变为 `ref`，估 24,747 行，`Using where; Using index`；计数仍为 36,000，12 次中位 10.194ms（独立基线 schema 13.550ms）。Bob 仍使用既有 `index_merge`（估 501 行；候选中位 1.399ms），project count 仍使用 `ix_work_items_project_id`（估 10,000 行；候选中位 6.072ms）；该候选没有改善这两条路径。另一次同 schema 交错原始 SQL A/B 中，高可见 Alice 中位 19.493→14.005ms；共享 MySQL 负载造成较大尾延迟，故这些 50k 时延不外推为生产 SLO。
- **查询边界**：显式项目路径先查一次项目/权限，再发 1 条 count SELECT；权限查询不计入 count 本身。默认列表页排序路径有 `(updated_at,id)` 可用，项目排序页有 `(project_id,updated_at,id)`；Bob 低可见默认页仍可能走 index_merge + filesort。高可见 COUNT 的全表扫描不会被分页排序索引消除。
- **决策**：**本轮不增加 ACL COUNT migration**。候选对合成高可见用户有计划和时延收益信号，但在 50k 行夹具上单次 count 的独立样本中位差约 3.4ms，尚不足以据此抵消宽 ACL 索引的存储与每次写维护成本；生产数据量、用户可见率、写入负载和索引体积未测。低可见率和项目筛选已走适合的现有索引路径，保持完全计数与现有 ACL 语义。
- **可复现命令**：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/agentflow' python3 scripts/run_backend_mysql_tests.py /tmp/t14_count_orm_probe.py`；候选版本用 `/tmp/t14_count_orm_candidate_probe.py`，交错原始 SQL 用 `/tmp/t14_count_interleaved_probe.py`。所有 probe 均为临时文件，未更改任务 API/权限代码、业务 schema、SQLite 或运行中服务。

## 2026-11-18 · T18 Agent 显式引用 RSI 记忆

- **关系与权限**：新增 `AgentRsiMemoryMount` 和 MySQL migration 111，Agent owner 可以挂载本人或当前公开的 RSI Memory；仅 `promoted + active + 未隔离` 的来源可挂载/读取。每条 Agent 调用按实际 caller 和当前来源可见性重查；撤回公开、撤销或隔离后立即停止注入，已失效关联仍可由 Agent owner 移除。公开 Agent 不会因此把 Agent owner 的私有 RSI 记忆暴露给其他调用者。
- **接口与界面**：新增 Agent 的挂载/取消挂载 API 和独立的 Agent Memory UI 区域。其他用户的公开来源只返回可读内容及 `mountable` 能力提示，不返回 owner、证据、来源链和治理状态；UI 仅向 Agent owner 展示管理控件，并保留撤权后不可用的关联供移除。
- **RED→GREEN / 验证**：migration、资源 API、上下文、公开 Agent 可见性和 MySQL runner 环境测试合计隔离 MySQL **94/94**；随后补 `created_at NOT NULL` migration 断言并修正 DDL，专项迁移测试 **1/1**。前端全量 **51 个文件 / 447 个测试通过**，typecheck/build 通过。admin URL 派生改为显式空 database，fake-engine 回归证明输入连接串的库名不会被选中；后端测试只创建和删除随机 `af_test_*` schema。非 Agent owner 只能管理自己 Agent 的 MemorySpace 挂载 UI 门禁已补，个人 AgentMemory 保持 caller 隔离。
- **关停与真实验收**：runtime executor/daemon 关停回归 **64 passed + 2 subtests**；线性化 gate 前收到 SIGTERM 不领取任务或写文件，gate 后按在途操作处理。真实 Codex 取消验收成功：run=`cancelled`、README marker 一次、setsid 子进程回收、本轮 UUID scope inactive、锁/workspace 清理通过；argv 核实 `workspace-write` 和 `network_access=false`。首次尝试前先用 register-only 复现 bootstrap `NameError`（缺 `json` import），已补 RED→GREEN 测试。完整实测的立即 cleanup 报告为成功，但独立事后检查仍发现一个同前缀临时目录；确认无进程引用后按精确路径删除，残留重建原因未能确认。随后将 schema 删除放在最后的 temp root 删除之前，增加有限删除重试/稳定性复查并去掉静默忽略错误；register-only 集成在新 helper 下通过且事后 `/tmp`、runtime scope 列表均为空。没有触碰现存服务或历史空 scope。
- **后续缺口**：DSh 取消和 provider egress 仍未验收；SIGKILL、进程崩溃或主机断电仍无法仅由 Python 清理处理。RSI 运行版本账本及撤权中断状态以本节后续 T18 RSI 记录为准。

## 2026-11-18 · T18 RSI 记忆的运行版本指纹

- **实现**：新增 migration 112 与 `rsi_memory_run_snapshots`。每个 Agent 消息的每次 provider 调用保存 caller/Agent/message、自增快照 ID、全记忆上下文 SHA-256，以及本次实际注入的 RSI Memory ID、被截断后的 cue/lesson/content 片段 SHA-256 和来源创建时间。账本不复制记忆正文；快照按调用者会话 ACL 私有存储，并随 Agent 消息删除级联清除。一个用户消息会同时覆盖 Web、任务、自动化与场景，因为它们都走同一聊天执行入口；simple_task 纯文本路径不发给 Agent runtime，因此不记录。
- **RED→GREEN / 验证**：新增真实 MySQL 聊天集成用例，先因目标模型不存在而失败；实现后验证 provider 收到片段和账本 fingerprint 精确一致，且账本没有重复正文。`test_agent_execution_context` 16/16、`test_migrations` 38/38、`test_migrations_discipline` 7/7，共 61 项隔离 MySQL 通过。迁移覆盖唯一 message/call、消息删除级联、幂等重跑和 down；`git diff --check` 与 Python 编译检查另行执行。
- **本轮边界更新**：RSI Memory 已在 provider 启动前、provider 等待期间、每次工具调用前和最终写回前重验来源权限/版本；撤权后停止本地等待并丢弃迟到结果，TaskRun/SceneRun 写持久取消标记。provider 已收到的远程 prompt 无法召回，远端执行和计费也不能保证停止。AgentMemory、知识文档、MemorySpace 条目/文件等非 RSI 来源仍没有逐来源版本清单；本账本也不保存旧正文，不能单独重放历史 prompt。公开 MemorySpace 不再带出私有父项目需求/摘要；项目成员可把私有项目空间挂入自己的 Agent，撤销项目成员资格后立即失效。

## 2026-11-18 · T18 权限边界、数据库快照与真实 CLI 复验

- **聊天队列回归修复**：初次组合回归发现 3 个 queued chat 用例在 provider 前失败。根因为 snapshot writer 另开全局 `SessionLocal`，与 worker/test 正在用的隔离数据库不一致，导致 snapshot message FK 写入失败；改为使用当前执行 Session 写入，并在 snapshot commit 后再次复核撤权。此前失败的 queued recovery、stop-race、same-agent ordering 三项均重跑通过。
- **私有项目元数据隔离**：公开 MemorySpace 只公开其条目/索引文件；父项目名称、requirement、summary 只在 caller 可读项目时注入，任务/评论仍各自经过项目任务 ACL。canary 回归验证公开空间条目仍可读、私有项目需求/名称/任务/评论不能从公开 Agent 对话中泄露。
- **项目成员挂载**：Agent owner 本人属于项目 owner/member 时，可把私有项目 MemorySpace 挂进自己的 Agent；丧失成员身份后 `list_agent_memory_spaces` 即显示 unavailable，运行时检索停止，mount 仍可卸载。资源 API 用例通过。
- **隔离 MySQL**：合并运行 8 个模块共 121 项，其中 120 项通过；唯一失败是运行中仍加载旧断言、将公开空间错误等同于私有项目需求公开。更新预期并重跑当前 `test_agent_execution_context` **16/16**；其余资源、聊天队列、在线停止、场景、取消和迁移测试模块在原合并运行中通过。此前 3 个队列失败用例复跑 **3/3**。CLI 子进程凭据隔离相关 `test_cli_provider`, `test_runtime_exec`, `test_runtime_daemon`, `test_runtime_executor_client`, `test_runtime_executor_identity` **100/100**。
- **真实 Codex 取消**：cleanup hardening 后重新跑独立 API/daemon + disposable schema + 本地临时项目。真实 Codex run=`cancelled`；README marker 一次，`setsid` 子进程回收，UUID systemd scope inactive，目录锁、runner/workspace、临时 schema 和 temp root 均清理；Codex 参数确认 workspace-write 且 `network_access=false`。最终 `cleanup_status.ok=true`，没有触碰运行中的服务。
- **真实项目任务**：新的 DB 凭据过滤下，Codex 和 DSh 各自在独立 daemon/隔离 API/随机 MySQL schema/本地临时目录执行一次，run 均 `succeeded`，仅修改目标 README，另一用户读取 diff 为 404，workspace/锁清理通过。成功 harness 的 `/tmp/agentflow-project-executor-*` 目录已精确清理。
- **未闭环**：非 RSI 的 AgentMemory、知识 chunk、MemorySpace entry/document/task context 尚无逐来源 fingerprint 和在途撤权 guard；DSh cancellation、DSh provider egress、真实场景/自动化/MCP approval 的完整 DSh/Codex 矩阵仍未验收。远程 provider 已收到 prompt 后不能召回请求，也不能保证远端停止执行或停止计费。前端本轮未改，沿用此前 Vitest 51 files / 447 pass 的记录。

## 2026-11-18 · T18 逐来源上下文撤权与执行身份复核第二轮

- **来源账本**：新增 migration 113，为已有 `rsi_memory_run_snapshots` 加入逐来源清单并回填空数组。Web、任务、自动化和场景共用的 ChatService provider 路径现在记录实际选中的 AgentMemory、知识 chunk、MemorySpace 条目/文档、项目上下文、项目任务及注入评论的版本哈希；每次 provider 调用前保存，账本只存来源 ID、类型和 fingerprint，不复制正文。任务与评论按实际注入 ID 单独指纹化，新建无关任务不会取消当前调用。
- **在途撤权**：provider 进入、等待期间、工具调用和最终写回时重查用户当前状态、Agent 当前状态/可见性、来源版本与 ACL。执行身份复核使用本次 execution DB bind；表查询失败 fail-closed，只有确认 AppUser 表为空才读取 legacy `users.json`，不再回退到全局 DB。快照使用同一 bind 的独立 Session，消息 ID 在启动模型线程前取为纯量，避免后台线程触碰请求 Session。
- **场景与任务并发**：场景消息写回先锁定并刷新当前 SceneRun 租约；旧 worker 不会把恢复 worker 复用的消息写成 stopped/error，也不会取消新租约或覆盖节点状态。停用账号/撤权导致的 stopped 任务回复持久化为 cancelled，不发布完成评论。父任务汇总先排除已删除的子任务评论，再选最近结果。
- **其他权限边界**：团队任务上下文按 `WorkItemRun.originator_id` / 远程 run 的实际 caller 检查团队成员资格；项目详情与资源列表共用公开访客脱敏规则；渠道配置只能绑定拥有者自己的可运行 Agent，OAuth 轮询复核原用户/渠道，webhook UUID 不能被另一已登录用户用来冒用拥有者调用。
- **隔离 MySQL 验证**：聊天、来源账本、迁移、取消与场景组合 **108/108**；项目资源脱敏、渠道绑定/OAuth/API **44/44**；Team、collab、远程 executor claim/event **130/130**；子任务唤醒与删除评论上下文 **14/14**。以上由随机 MySQL schema runner 执行。修改文件 `py_compile` 与 `git diff --check` 通过；未启动/重启业务服务，未触碰业务 schema。
- **仍未闭环**：远程 `WorkItemRun` 有独立 prompt 生成路径，尚无等价的逐来源账本和在途来源撤权；skill 与团队上下文未纳入 ChatService 的来源清单。外部发信人 `sender_id` 尚未映射到平台用户；当前渠道 webhook 仍要求登录且仅绑定拥有者可触发。远程模型已收到的 prompt 无法召回或保证停止计费，DSh 取消/provider egress 与真实场景、自动化、审批 CLI 全矩阵仍待验收。

## 2026-11-18 · T18 持久渠道回执、外部身份绑定与匿名入口

- **身份边界**：渠道配置 owner 可查阅、绑定和撤销自己 Agent 的外部 sender。首次收到已验签的 sender 只登记为 `pending` 并返回 202，不触发 Agent；绑定目标必须是活跃平台用户，且该用户本人仍有权调用 Agent（Agent owner、管理员或公开 Agent）。撤销、停用或失去 Agent 权限均拒绝调用。对话 owner 是绑定后的平台用户，不借用渠道配置 owner 的私有记忆/工具权限。
- **回调验签**：飞书 URL challenge 单独比对 Verification Token；普通明文事件使用 Encrypt Key，对原始 body 按 `timestamp + nonce + encrypt_key + body` 做 SHA-256。飞书加密 envelope 当前 fail-closed。Slack 对原始 body 做 signing-secret 验签并校验 5 分钟时间窗；Feishu/Slack `url_verification` challenge 均在各自 provider 校验后直接回 challenge，不创建 receipt 或调用 Agent。Telegram 使用配置的 `webhook_secret` 与 `X-Telegram-Bot-Api-Secret-Token` 常量时间比较；UI 提供 secret 输入和复制 callback URL/setWebhook 说明。钉钉 HTTP callback 缺少 SDK 签名验证，继续 fail-closed。协议依据：[飞书回调校验](https://open.feishu.cn/document/event-subscription-guide/callback-subscription/receive-and-handle-callbacks)、[Slack request verification](https://docs.slack.dev/authentication/verifying-requests-from-slack/)、[Telegram Bot API](https://core.telegram.org/bots/api)。
- **持久去重**：migration 115 新建 `channel_callback_receipts`，唯一键 `(channel_config_id, event_fingerprint)`；飞书/Slack 使用 provider event id，Telegram 使用 `update_id`，数据库只保存 SHA-256 指纹、状态和时间，不保存 provider event id 或 body。缺 event id 返回 400，不创建绑定或调用 Agent。签名校验层保持无状态，让合法重投可以到持久回执层并获得 2xx，而不是被进程内 nonce cache 误拒。
- **失败与崩溃语义**：首次投递先提交 `processing` 回执，再解析身份和调用 Agent；同一 ID 的并发/重投只由唯一键允许一个 first-seen 请求继续。`processing` 或 `pending_binding` 重投返回 202；其他已有状态返回 200。成功执行先将回执封为 `completed`，再尝试渠道回复；推送失败记为 `delivery_failed`，provider retry 不再二次执行 Agent。未知身份会记为 `pending_binding`，相同事件的重投仍只 ACK；绑定后需要发新消息。进程若在处理期间崩溃，回执会留在 `processing`，系统不自动抢占/重试；重投只 ACK 202，避免不确定的工具/外部副作用被重复触发。该 at-most-once 取舍可能丢掉崩溃时未完成的消息；目前没有产品 API/UI 检查或恢复遗留回执，只能按事件指纹、时间、Conversation/ChatRun 和外部副作用做人工数据库核查。不能盲目删除回执或自动重放。要支持安全恢复，需先持久关联回执与 conversation/message/chat run，并区分“尚未入队、在途、已回复待发送、发送结果不确定”；发送结果不确定且 provider 无幂等键时仍须 fail-closed。删除渠道配置会级联删除其回执。
- **并发会话限制**：外部会话键按 channel config、租户、会话和 sender 稳定复用；`conversations` 尚无对应唯一约束，因此两个不同事件并发创建同一会话时仍可能有重复 conversation row，单条 event 的重复 Agent 执行已由 receipt 唯一键阻断。
- **验证**：随机 MySQL schema `tests.test_channel_binding_permissions tests.test_channel_connection_probe tests.test_api_integration.TestChannelApiIntegration tests.test_agent_channel tests.test_edge_cases tests.test_migrations.TestMigrations.test_channel_callback_receipt_migration_is_idempotent_and_unique` **134/134**；该命令包含 migration 115 重复 apply、唯一键和 DOWN 测试。随后新增 Slack URL challenge 路由回归 **1/1**。`ChannelConfig.test.tsx` **10/10**，`npm run typecheck`、Python `py_compile` 与 `git diff --check` 通过。未触碰业务 schema 或运行中服务。

## 2026-11-18 · T17/T18 MCP 边界与渠道会话并发复核

- **直接对话 / 场景 MCP**：direct `@场景` 执行 MCP 工具后立即重验动态来源；场景节点完成后、外层普通聊天提交结果前若 MCP 来源被撤权，对话按停止处理且不写入场景结果。只有 MCP 来源 guard 会从节点作用域传播到直接 `@场景` 调用边界；SceneRun 自身的访问 guard 不越过场景生命周期。普通消息的 `list_mcp_tools` / `call_mcp_tool` 参数只持久化 SHA-256 与 redacted 标记；模型实时调用仍拿到原始参数。需要人工审批的 MCP 写操作保留在 owner-scoped HumanApproval 表单内供核对，和普通聊天记录分开。
- **远程任务 MCP**：执行期间对 caller、Agent mount、私有 Tool 配置和工具定义重新校验；原始工具结果只返回给当前 executor，`tool_result` 执行事件存哈希且不暴露来源 ID/配置；撤权后迟到结果会取消 run 且不返回给 runner。已有结果写入任务文本、摘要、workspace diff 后依下项的任务 ACL 共享。
- **任务输出可见范围（用户确认）**：任务成员可见任务 timeline、run、文本事件、摘要和 diff；Agent 以发起者权限读取的私有 MCP/记忆正文，一旦成为任务输出便按任务 ACL 共享。普通会话仍 owner-private；MCP 原始 tool-result event 和工具/来源身份仍被 redacted。新增真实 `agent_chat_tools.execute` 路径回归验证团队成员不能直接调用其他 owner 的私有 MCP，但可读取同一任务的派生文本/补丁/摘要；随机 MySQL `tests.test_executor_events` **17/17**。
- **RED→GREEN / 对话验证**：direct chat / scene / MCP 组合回归 **66/66**，远程 MCP 来源撤权与执行回归 **102/102**；此前集成的 executor/claim/MCP/chat context 组合为 **138/138**。这些是分开的定向命令，结果不相加成唯一测试数。没有真实 provider 调用。
- **渠道会话竞态**：不同 provider event ID 同时首次进入同一外部对话时，旧代码能在 `READ COMMITTED` 下稳定创建两条 Conversation。新增 migration 116 对 `(agent_id, owner_id, channel_type, channel_conversation_id)` 加唯一键；普通 Web conversation 的 NULL 外部键不互相冲突。建索引前先检测历史重复，迁移只报告样例 ID 并失败关闭，不删除或合并会话及其消息/运行历史。helper 遇到并发唯一键冲突后回滚并读取获胜会话。RED 阶段复现双 Conversation，随后 `tests.test_channel_binding_permissions tests.test_migrations` 随机 MySQL **71/71**，覆盖并发回调、重复事件去重、历史重复拒绝并保留数据、fresh migration 与幂等重跑。迁移前若线上已有重复键，需要人工核查历史与外键关联再处置。
- **T17 migration runner 修复**：旧 migration 113/114 使用 `Connection.execute`，和项目的 cursor-only migration Proxy 不兼容，异常还使测试清理连接泄漏。改用 cursor API，并在代理测试异常路径 rollback/close；`tests.test_migrations tests.test_migrations_discipline` 随机 MySQL **48/48**，schema teardown 正常。
- **当前剩余**：渠道回调 migration/并发回归 71/71、Conversation ACL + executor 输出回归 22/22 已通过；外部渠道 processing receipt 崩溃后仍无产品恢复 API。第一次真实 DSh cancellation smoke 失败于 harness `run_startup`；随后追加 3 次隔离复验，没有任何一次进入 `cancelled`。不同复验的阶段和脱敏结果见本文末尾“ T17 DSh 真实取消复验”。每次清理都确认本次 scope、nonce 子进程、daemon/API、随机 schema 和临时 root 已清除；既有 DSh web/PID 与用户 daemon 未触碰。harness 诊断回归现为无服务 **22/22**。DSh bash 文件 sandbox 不提供网络 egress 限制，provider egress 仍 unrestricted/未验收。其他 T18 runtime、资源关系和回执崩溃恢复差异仍按任务矩阵逐项关闭。


## 2026-11-18 · T18 场景与来源撤权边界

- **场景公开撤权**：节点间、provider 调用等待中、MCP 工具回包、最后节点完成与终态发布均重新读取当前场景权限；成功输出在 `SceneRun` 行锁下发布，和撤权有明确先后。撤权后不再把迟到 MCP 原文送给下一次模型调用，工具收据保留 `outcome_unknown` 且不保存结果。
- **直接 `@场景` 的 MCP 来源**：节点 guard 默认隔离；只有显式标记的 MCP caller/mount/config/工具定义 guard 会传播回外层对话。若 MCP mount 在 `SceneRun` 已成功、但普通会话结果落库前被撤销，外层消息停止且不包含场景输出；独立场景 API 不把 node guard 泄漏给调用方后续动作。
- **RED→GREEN / 验证**：focused MySQL 屏障与 direct-scene 撤权用例 **5/5**；scene context、public Agent/direct scene、chat events/queue/cancellation/async/tool protocol/arguments、migrations 与 migration discipline 组合 **152/152**。根进程另独立重跑 focused 5 项，均通过；`py_compile` 与 `git diff --check` 通过，未调用真实 provider、未增加 migration。

## 2026-11-18 · T18 Team 上下文来源与本机任务撤权

- **审计发现**：ChatService 已把挂载技能与记忆/项目上下文写入来源快照；远程 WorkItemRun 也已将技能、Team 上下文和触发评论纳入 prompt 来源账本。但本机任务此前把 Team 规约直接拼入 `content`，没有传给 ChatService 来源复核；运行中移除 TeamMember 后，可能把迟到回复写入摘要，再因完成评论失权而错误标记 `failed`。
- **修复**：本机 Team 任务将 Team ID、WorkItem ID、Agent ID 和 Team 上下文 SHA-256 传入 ChatService 私有来源清单；每次 provider 边界及最终消息写回前，按当前 Team/Agent 成员关系、团队状态和渲染上下文重验。Team 成员撤权或上下文更新会把 WorkItemRun 标记为 `cancelled/context_revoked`，丢弃迟到回复且不发布完成评论/结构化动作。账本不含 Team 规约正文。
- **远程覆盖**：新增成员撤权与 Team instructions 变更回归，验证来源账本只存 ID/hash、heartbeat 撤权和迟到事件/完成 fencing。
- **RED→GREEN / 验证**：本机 Team 撤权定向用例 **1/1**；`test_agent_execution_context`、`test_collab`、`test_executor_events` 隔离 MySQL 合并 **109/109**，包含两项远程 Team 来源回归。未调用真实 provider；`py_compile`、`git diff --check` 通过。
- **代码审查后的最终发布围栏**：只做 provider 边界复核还留有“最后检查后、消息/评论/结构化动作提交前”的时间窗。现在在 ChatService 回复提交与 WorkItemRun 摘要、评论、动作完成期间，用独立 MySQL 行锁保护 Team、任务、当前人类/Agent 成员关系、相关 Agent、KnowledgeSource 和文档记忆行；撤权/规约编辑要么先提交并使本轮取消，要么等已授权的发布提交后生效。ChatService 返回后发现上下文变化时，run 记 `cancelled/context_revoked`，不写摘要、评论或动作，并将这条迟到任务消息改为 stopped。
- **任务运行取消/发布串行化**：审查发现原围栏只在 Team context 存在时保护输出，普通任务的取消、终态状态变更和删除可与最终结果并发提交。现在每个任务 run 的最终发布与 `cancel_task_run`、任务状态变更、删除共用 MySQL 命名锁；围栏在无 Team 来源时也会检查运行状态。普通停止若发生在回复已持久化之后，保留已返回文字并抑制后续评论/结构化动作；Team/来源撤权与任务删除则拒绝迟到输出。
- **竞态验证**：新增 RED→GREEN MySQL 测试覆盖最后检查后、消息提交前撤权，ChatService 返回后规约修改（包含会产生评论的结构化动作），成员删除/规约更新阻塞，以及普通任务取消、取消先发生、终态状态变更和任务删除与输出互斥。`test_agent_execution_context`、`test_collab`、`test_executor_events` 最终合并 **117/117**；Python 编译与 `git diff --check` 通过。未调用真实 provider。

## 2026-11-18 · T18 任务输出与团队接口 ACL 收口

- **任务输出契约**：按用户确认，MCP/记忆私有来源写入任务文本、摘要、时间线或补丁后，对当前可见该任务的成员共享；直接访问源 MCP mount 仍按调用者权限。`tool_result` 事件继续只暴露哈希，工具名/服务配置/source IDs 不随共享输出泄露。
- **任务对话间接入口**：发现 `/api/chat/conversations`、`/api/chat/{conversation_id}/messages`、SSE `/api/chat/conversations/{id}/events` 原先只按 Conversation owner 读取；撤销团队/项目任务 ACL 后，仍可通过会话标题、最后消息或事件读取历史。修复为 task conversation 必须经 WorkItemRun 唯一映射到任务，再按 `_visible` 当前权限校验；列表在过滤后继续分页，避免不可见 task sessions 占满 50 条；messages 读取后用独立 Session 复核，SSE 每轮用 fresh Session 复核撤权。普通 Web conversation 仍 owner-private。
- **团队任务列表泄露**：`GET /api/teams/{ref}/tasks` 原来只按 Team 关联筛选，团队成员可读到其无项目权限的私有项目任务摘要。现在每个候选任务复用 `_visible`，先过滤后计算 visible total 和分页；私有项目 owner/member 与团队普通任务仍可见。
- **待审批 MCP 写入判定**：`_run_has_workspace_writes` 以前从 `ExecutionEvent.to_dict()` 检查工具结果，MCP output 被 serializer 哈希后，`approval_required` 标志不可见，误将待人工批准判成已写入。服务内部现仅为判定而解析原始 `payload_json`，不返回、不日志；公共事件序列化仍脱敏。
- **RED→GREEN / 验证**：聊天与 executor 输出读取的 fresh-ACL、读中撤权、SSE 撤权、50 个隐藏会话后的分页以及任务 audience 组合 MySQL **22/22**；团队私有项目任务授权模块 **7/7**，六个 Team/TeamActivity 相关模块 **110/110**；team activity 专项 **29/29**，包括“远程 MCP 写操作等待批准时可记录 no_action”。Python `py_compile`、tracked `git diff --check` 通过。
- **剩余**：本节只解决上述读取边界；外部渠道回执在崩溃后仍无产品检查/恢复 API，T17 DSh 取消 smoke 失败且证据不足、provider egress unrestricted，真实场景/自动化/审批 CLI 矩阵仍未验收。

## 2026-11-18 · T18 Agent MemorySpace 挂载元数据脱敏

- **审计发现**：其他用户可将公开 MemorySpace 挂到自己的 Agent，即使其父 Project 私有。挂载 POST/GET 原样调用 `MemorySpace.to_dict()`，会连同 `project_id`、`owner_id` 返回；该 Project 对同一用户仍按现有 ACL 返回 404。运行时上下文原本已阻止通过公开空间读取不可见父项目的名称、需求和摘要。
- **修复**：Agent MemorySpace 挂载 GET/POST 共用按当前用户序列化的 helper。用户不可读父 Project 时隐藏其 `project_id`、`owner_id`，但仍返回公开空间元数据与可用状态；公开父 Project 的访客沿用 Project 详情口径隐藏 `owner_id`。Project owner/member/admin 的关联字段读取保持不变。
- **RED→GREEN / 验证**：新增 MySQL 回归先观察到 Bob 的公开空间挂载响应泄漏 Alice 私有父项目 ID，修复后 Bob 仍能挂载/读取公开空间，但父 Project GET 仍为 404 且 mount POST/GET 无父项目 ID/owner；Project owner/member 的可读字段兼容断言通过。随机 schema `tests.test_resource_visibility` **11/11**。`py_compile` 与 `git diff --check` 通过；组合命令中的 `test_agent_execution_context` 按并行 Team fence 排查要求中断，未计入验证。

## 2026-11-18 · Codex 与 DSh 真实全功能验收

- **验收夹具修正**：首次 Codex 运行发现验收脚本把 `project.requirement_raw` 的私有 canary 当成公开 MemorySpace 内容。运行时按产品权限正确隐藏私有父项目需求；脚本改为将公开 canary 写入 MemorySpaceEntry，并保留私有需求 canary，要求公开 Agent/场景既读到公开条目又不泄露私有需求。另一个 DSh 真实任务返回“17 加 25 的计算结果是：42”，验收正则未识别全角冒号；补充 `：` 支持。定向正反检查 **2/2**。
- **真实 Codex**：`scripts/e2e/run_functional_acceptance.py`，随机 MySQL schema `af_test_1064703_53fd07cef4`，18/18 检查通过。覆盖自动化 Runbook、项目任务上下文、公开 MemorySpace 条目/文件、场景 caller context 与私有运行账本、撤权实时停止、用户会话隔离、任务派发/评论续跑、Team worker/leader、子任务阶段门禁/人工推进/批量唤醒、调用者权限原生建项目、任务隐私和实时撤权。报告 `/tmp/agentflow-real-acceptance-codex.json`，日志 `/tmp/agentflow-acceptance-4o64fc7i`。
- **真实 DSh**：同一脚本与覆盖范围，随机 MySQL schema `af_test_1097374_c7c179cf4f`，18/18 检查通过。报告 `/tmp/agentflow-real-acceptance-dsh.json`，日志 `/tmp/agentflow-acceptance-jyto8hm3`。
- **边界**：这两次运行证明列出的真实 CLI 场景通过，不是全部 Mutica parity 完成的证据；尚未覆盖的取消/网络 egress 与 T14/T15 UI 差异、webhook delivery 崩溃恢复等仍按下面的清单关闭。外部渠道会话归档已在 2026-11-18 补齐。验收使用随机 disposable MySQL schema，没有访问业务 schema，也没有重启当前服务。

## 2026-11-18 · Mutica 静态对照新增差异

- **T14/T15 任务 UI 与排序**：五档优先级、开始日期/`scheduled=true`、目录分页、独立 table、列配置及状态/受理/优先级/负责人/日期/项目内标签内联编辑已接入。仍缺 project_id 直接重分配、负责人清空、层级表格、复合分组、非 status 分组拖动值与 swimlane 跨 lane/排序 lane。`POST /tasks/{id}/move` 有 before/after 锚点、revision 与集中 rebalance；跨状态 board 同范围拖动已原子写 status+position，泳道尚未接入。最新 5k/50k 查询基线见后文，不再沿用 ACL 二次复核前的 6-query / 默认无 filesort 结论。
- **T18 webhook 人工重放**：Mutica 文档/UI允许对已处理投递人工重放，签名拒绝和仍 queued 的投递不可重放；每次创建新的 delivery/run，原投递保留，且不参加外部 dedup。AgentFlow migration 117 增加加密解析输入和 delivery→run 关联；writer 仅可在原运行结束、触发器/自动化门禁与事件过滤仍通过时重放，拒绝项、旧记录、API 投递和运行中记录 fail-closed。人工重放独立于崩溃恢复；已知幂等锚点的任务模式已有有界恢复，其他模式在运行结果不明时仍 fail-closed。
- **T18 外部渠道会话 / receipt**：归档解绑、新 inbound 建新会话、恢复不抢回绑定以及 run 取消/外发复核已有实现；新增归档生命周期 MySQL 回归 **13/13**。`processing` receipt 的崩溃前/后消息落库窗口新增 fail-closed MySQL 回归 **3/3**。它仍不能被安全接管：receipt 在消息持久化前独立提交，且不存可重放事件或 claim token；实现安全恢复需把 token fencing 与消息追加并入同一事务，不能自动重放未知副作用。两组用例合并运行时卡在现有 webhook receipt 测试，已中断；分开运行的结果分别计数，不把合并运行算通过。
- **对齐边界**：Mutica 外部 skill origin refresh 与 AgentFlow 本地上传文档重建不是同一能力，需在范围表中单列；Mutica 的管理员 MCP 插件工具集授权与 AgentFlow 单次调用 HumanApproval 是不同授权主体/粒度，不应合并记为“已对齐”。Scene DAG 暂无 Mutica 等价实体，按 AgentFlow 自有功能验收。

## 2026-11-18 · T14 任务列表五档优先级统一

- **RED**：先改任务新建/批量编辑/list assertions，确认新建仍显示数字输入、列表显示数值、批量仍写 `priority` 数值；`collab-pages.test.tsx` 对应回归失败。
- **实现**：新建改为五档 canonical select，默认 `none` 并发送 `priority_level`；批量选择和写入改用 `urgent/high/medium/low/none`；列表与卡片共用 `taskPriorityLevel` / `TASK_PRIORITY_LABEL`，同时保留仅有旧数值响应的显示兼容。
- **定向 RED→GREEN**：`collab-pages.test.tsx` + `task-priority-contract.test.tsx` **12/12**，`npm run typecheck` 通过。
- **全量前端**：Vitest **51 文件 / 456 项通过**；`npm run build` 成功。
- **隔离浏览器**：`run_browser_acceptance.py` 使用随机 disposable MySQL、临时账号和独立 Vite/浏览器进程，**19 条流程通过、console/API errors=[]**。目标路径：任务 → 新建任务 → 选择“紧急” → 创建 → 列表显示“优先级 紧急”；API 响应 `priority_level=urgent`。截图 `/tmp/agentflow-browser-task-priority-level.png`。
- **剩余**：这只关闭 T14 的优先级表单/批量/列表契约；起始日期列表/筛选/排序、分组目录分页、table/复合分组、非状态组拖放和泳道跨组移动仍待做。


## 2026-11-18 · T14/T15 已排期筛选与开始日期排序

- **Mutica 契约**：`scheduled=true` 表示任务至少有 `start_date` 或 `due_date`；`start_date` 可作为排序字段。普通任务列表没有通用开始日期区间筛选，本实现不额外发明该语义。
- **实现**：`scheduled` 已贯通 `/api/tasks`、`/api/tasks/groups`、`/api/tasks/facets` 及个人保存视图；前端筛选器提供“只看已排期”，列表显示开始/截止日期，并可按开始日期升降序排序。空开始日期始终置后，ID 作为稳定次序。保存视图契约接受并往返保存 `{scheduled:true, sort:"start_date"}`。
- **RED→GREEN / MySQL**：开始日期 asc/desc、due-only 和空日期置后、未排期排除、用户 ACL、facets/group 计数由隔离 MySQL `test_scheduled_filter_and_start_date_sort_match_mutica` 验证；`tests.test_task_grouping` **11/11**、`tests.test_task_saved_views` **3/3** 通过。后端 `py_compile` 通过。
- **前端与浏览器**：Vitest **51 文件 / 457 项通过**，`npm run typecheck`、`npm run build` 通过。隔离 MySQL 登录浏览器流程 **20 项通过、errors=[]**；实际创建开始日期任务、勾选“只看已排期”、核对服务器筛选、请求 `sort=start_date&direction=asc` 并确认行内日期。截图 `/tmp/agentflow-browser-task-scheduled-start-date.png`。
- **剩余**：T14/T15 仍未结案。任务分组目录当前 UI 请求 `limit=500`，需要真实目录分页；缺少 table/复合分组、跨分组拖放和服务器 before/after 锚点移动。此前的剩余 5k/50k 性能边界仍需在最新 ACL 复核代码上重测。

## 2026-11-18 · T17 DSh 真实取消复验

- **夹具**：DSh 使用普通后台子进程，不请求 `setsid`；子进程只写固定启动标记，PID 与启动时间由宿主侧通过 nonce 在 `/proc` 中定位。Codex 仍使用 `setsid` 覆盖脱离进程组的场景。这样避免把 DSh sandbox 内的 `/proc` 读取当作验收前置条件。
- **结果**：本轮三个隔离 DSh 取消复验均未达到 `cancelled`。两次 run 在取消前自然结束，README 标记各一次但子进程标记未出现，脱敏错误类别为 sandbox/permission；一次 run 在已捕获 scope 后失败，README 标记及子进程标记均未出现，事件为 started/warning/failed。最后一次的摘要信号不包含 approval、answerer 或明确 sandbox 拒绝标记，因此目前没有证据归因到某个具体配置或命令。
- **清理与测试**：三次均只捕获本次随机 UUID scope；nonce 进程、runtime daemon、临时 API、随机 MySQL schema 和 temp root 全部清理成功。harness 无服务回归 **22/22**、Python 编译与 scoped `git diff --check` 通过。真实 DSh cancellation 仍记为未通过；不调整权限策略，也不把 Codex 的 setsid 结果算作 DSh 证据。

## 2026-11-18 · T14 看板 / 列表分组目录分页

- **缺口**：看板与分组列表把 `/api/tasks/groups` 的 `limit` 固定为 500，因此虽然后端已支持 `offset/group_total`，超过 500 个项目、负责人或标签时仍会静默漏掉后续分组。泳道目录已有独立分页。
- **实现**：看板和分组列表目录改为每页 20 组，并提供上一组/下一组、页码与总组数；翻页只为当前 20 组取各组任务页。筛选或分组条件变化时回到第一页。看板总任务数取 group API 的任务总量，不会因只渲染一页目录而变小；切换目录页同时清除仅针对当前页的选择。
- **RED→GREEN**：看板和列表分别新增超过一页的目录翻页用例；实现前两项均因缺少目录分页控件失败，实现后请求 `limit=20`、`offset=20` 且显示第 2/2 组。`board-variants.test.tsx` **33/33**，前端 `npm run typecheck`、`npm run build`、`git diff --check` 通过。该补丁只改前端；后端分页参数和 `group_total` 由现有 `/api/tasks/groups` 提供。
- **剩余**：T14 仍 in progress；table/复合分组、跨分组拖放、服务端锚点重排和更高 ACL 条件下的大规模性能仍待验收。

## 2026-11-18 · T18 Automation webhook 接受运行崩溃恢复

- **Mutica 对照**：Mutica 的投递账本与 `webhook_delivery_id` 将 delivery 和同一次 AutomationRun 持久关联。AgentFlow webhook 入队时已有 delivery→run 关联；之前 AutomationRun 卡在 `running` 后只会终态失败，不能恢复。
- **实现**：对有确定幂等锚点的 `run_only` / `create_issue`，stale recovery 以 1/5/15 分钟退避重试**同一 AutomationRun**，复用唯一 `WorkItem.automation_run_id` 和确定性 task-run key；若 task 已提交、父 run 尚未提交，则恢复 task 关联或继续补齐 task-run。其他模式仍 fail-closed，不盲目重放未知副作用。自动恢复窗口未结束时，webhook delivery 的手动重放会被阻止，避免另起第二个 run。
- **生产顺序回归**：按 `main.py` 的 reconcile → recovery 顺序验证 run_only“任务行已提交但 task-run 尚未提交”与 create_issue“task 已提交但 run 未完成”两个崩溃窗口，确认同 run、单任务、单 task-run。
- **验证**：隔离 MySQL `test_automation_executor` **25/25**、`test_automations_v2` **41/41**；前端 `automations-nine-sections.test.tsx` **24/24**；`npm run typecheck`、`npm run build`、`py_compile` 与 scoped `git diff --check` 通过。测试只创建并删除随机 `af_test_*` schema，未触碰业务 schema。
- **用户可见性**：运行历史 API 返回 `attempt_count` / `next_retry_at`；UI 将带待重试时间的 failed 中间态标成“等待恢复重试”，展示次数与下次重试时刻，避免被当作终态失败。
- **范围限制**：这不是 Mutica 的完整 lease-driven webhook delivery worker；T18 仍未关闭。外部渠道 `processing` receipt 的崩溃恢复、真实 DSh 取消/provider egress，以及真实 CLI 场景/自动化/审批组合验收仍未完成。

## 2026-11-18 · T14 独立任务表格视图

- **Mutica 对照**：Mutica 的任务页有独立 `ViewMode=table` / `TableView`；AgentFlow 旧“列表”仍是卡片流，只支持用 `tableGroupBy` 分组，并非数据表。
- **实现**：新增独立「表格」模式，表列覆盖任务、七态状态、受理、五档优先级、负责人、项目、开始/截止日期和标签；任务标题可进入详情，选择框复用当前页批量操作。可隐藏/显示列，列设置随个人保存视图持久化；后端校验列键、重复值及标题列必选。沿用现有列表请求、服务端过滤/排序、分组目录分页、每组分页，不引入第二套任务查询或 ACL。
- **RED→GREEN / 验证**：新用例先因「表格」视图入口不存在失败；列设置 UI 回归通过；保存视图 MySQL 测试先因 `tableColumns` 不在白名单失败，再修复。最终 `board-variants.test.tsx` **35/35**、`test_task_saved_views` **3/3**、`npm run typecheck`、production build 与 `git diff --check` 通过。
- **范围边界**：本轮尚未浏览器实测。Mutica 表格的列重排/宽度调整、表格内联编辑与层级展开，以及复合分组、跨组拖放、服务端锚点排序仍是 T14/T15 差异；不以基础表格视图宣布完成。

## 2026-11-18 · T14 表格列设置与真实浏览器验收

- **增量实现**：表格模式支持调整列顺序与列宽（100–800 px），列显隐、顺序和宽度都进入个人保存视图；后端对允许的列键、标题列位置、重复列和宽度类型/范围做校验。
- **前端 / MySQL**：`board-variants.test.tsx` **36/36**；`tests.test_task_saved_views` **3/3**。`npm run typecheck` 和 `npm run build` 通过。
- **真实浏览器验收**：命令 `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py` 退出码 0；隔离 MySQL schema 下 **21 项流程通过，errors=[]**。检查覆盖表格切换、列重排/宽度配置、保存视图 API 持久化回读，以及状态单元格编辑时提交 revision；截图 `/tmp/agentflow-browser-task-table-view.png` 经目视确认布局清洁。
- **仍未完成**：表格单元格内联编辑与层级展开、复合分组、跨分组拖放、服务端 before/after 锚点移动，以及最新 ACL 代码下 5k/50k 性能复测；T14/T15 继续 in progress。

## 2026-11-18 · T14 表格状态内联编辑

- **实现**：状态、受理、优先级单元格可切换为各自选择器；选择后通过现有任务更新 API 写入，并携带当前任务 `expected_revision`。失败会保留错误提示；409 会失效缓存并重新读取当前视图，避免覆盖新数据。负责人、项目、日期和标签尚不可内联编辑。
- **RED→GREEN**：回归先因状态编辑按钮缺失失败；补完后扩成状态、canonical 五档优先级、独立受理状态三项写入断言，`board-variants.test.tsx` **39/39** 通过；全前端 **51 文件 / 469 项**通过，最终 `npm run typecheck` 与 `npm run build` 通过。当前 21 项隔离浏览器验收也已重跑通过，包含带 revision 的状态内联编辑，`errors=[]`。
- **剩余**：负责人、项目、日期、标签内联编辑；层级展开、复合分组、跨组拖放仍未实现。服务端相对锚点仅已在符合条件的同状态看板排序场景接入。

## 2026-11-18 · T14/T15 服务端相对锚点排序

- **实现**：新增 `POST /api/tasks/{task_id}/move`，要求 `before_id` / `after_id` 和 `expected_revision`；锁定状态/项目/团队排序范围，拒绝过期 revision、重复/过期锚点、跨范围锚点及不可管理任务；无浮点间距时对可管理排序组确定性重排。看板在同状态且锚点处于同项目/团队范围时使用该 API；跨状态和泳道仍走原有路径。
- **MySQL 回归**：`tests.test_task_position tests.test_task_revision` **26/26**，覆盖同组移动、过期 revision/锚点、跨范围、重排、ACL 与并发移动；命令为 `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest tests.test_task_position tests.test_task_revision -v`。`py_compile` 与 scoped `git diff --check` 通过。
- **剩余风险**：task create、status change 与旧 absolute-position 更新没有共用此 group-lock 边界，可能与相对移动竞态；前端尚未将此接口用于跨状态/泳道移动。

## 2026-11-18 · T14/T15 跨状态锚点移动与 ACL/性能复核

- **跨状态移动**：`POST /api/tasks/{id}/move` 接受目标 `status`，在同一事务校验转换、目标列邻接锚点和 expected revision，并通过 `collab_service.change_status` 执行状态事件/派发副作用。前端状态列在手动排序且目标位于同项目/团队组时发锚点请求；其他排序方式沿用状态更新路径。MySQL `tests.test_task_position` **19/19** 覆盖跨列移动、目标列为空、隐藏锚点与同 revision 竞争；该 suite 曾跑整套 26 项（含 revision）亦通过。`board-variants.test.tsx` 在前端接入后 **43/43**，覆盖同列锚点和跨列锚点请求。
- **ACL 缺陷与修复**：详情 `_visible()` 允许 Team owner/member 访问无项目 Team 任务，而 list/groups/facets 之前只过滤创建者与 member assignee，导致任务在详情可读却从全部集合结果消失。共享查询过滤现在增加：显式 Project owner/member 项目范围，以及仅限 `project_id IS NULL` 的 Team `team_id` / Team assignee / legacy Squad 映射；Team membership 不授予私有项目任务。隔离 MySQL `tests.test_task_team_acl_visibility` **1/1** 覆盖 projectless Team task、项目成员 task 与越权私有项目 task；与 task position/grouping 合跑 **31/31**。
- **最新性能范围**：新 5k/50k synthetic probe 在随机 MySQL schema 执行。5k 与 50k 行的固定查询数相同：默认 list/groups/facets **9/4/15**，project-filtered **12/7/24**。50k 高可见 Alice 的 unfiltered default page 在无额外筛选时，优化器选 `index_merge` 并 filesort；Bob 低可见默认路径也 filesort；project-filtered list 仍使用 project/update 排序索引、无 filesort。status+scheduled 下，Alice 可见数约 1,950→19,500、Bob 50→500；3 次响应时延波动较大，只作观察，不作为 SLO。故既有 50k “高可见默认列表无 filesort”结论取决于夹具/筛选形状，旧 5k 6-SELECT 也不是当前查询总数。本轮未据此新增索引。
- **剩余**：并发创建/状态改变/legacy absolute position 尚未共用 move group 锁；Project owner/member 查询是否应统一成适用于筛选所有组合的 ACL 对照仍要继续审查。当前不把部分视图与合成数据 probe 当作完整 T14/T15 终验。

## 2026-11-18 · T14/T15 表格字段、层级与负责人 revision 增量

- 表格负责人可通过“未指派（清除负责人）”取消指派；后端接受两字段同时为空，部分清空或同时要求运行会被拒绝。已有 `version_id_col=revision` 会让 ORM assignment/unassignment 自动递增 revision；新增 MySQL 回归覆盖 assign/clear 各递增一次、旧 revision 返回 409 且不覆盖新负责人。真实项目选择器可改独立任务的 `project_id`；不可用目标项目保持 404，父子树的单任务迁移返回 409，以维护父子同项目约束。
- 表格父子任务改为按需获取 `/api/tasks/{id}/children`，支持递归层级、缩进、分页加载、折叠后缓存、失败原因与重试；若当前页含有父项，折叠时隐藏列表返回的平铺子项，展开后仅显示为缩进子行；父项不在页内的子项仍可独立查看。已加载子任务从分组/平铺结果去重，批量选择可覆盖已展开的子任务。回归还覆盖浏览器首次加载时折叠子项不闪为顶层行。测试先因无展开入口而 RED，GREEN 后层级用例覆盖嵌套深度、折叠缓存、重复行过滤及失败重试。
- MySQL：任务行指派/权限/项目归属/相对位置/分组 **49/49**，另有最新 test_t08_items revision 回归 **1/1**。前端 Vitest 低并发全量 **51 files / 480 tests**；`npm run typecheck`、`npm run build` 通过。隔离浏览器 `scripts/e2e/run_browser_acceptance.py` **23 项流程通过、errors=[]**，新增表格父子展开/折叠与按项目分组收起/展开；截图 `/tmp/agentflow-browser-task-table-hierarchy.png`、`/tmp/agentflow-browser-task-table-group-collapsed.png`、`/tmp/agentflow-browser-task-table-group-expanded.png`。
- 表格剩余：“单维分组 + 父子层级”交互、非状态分组拖动、表格/列表手动排序、泳道跨 lane 与泳道排序；T14/T15 继续 in_progress。上述变更不收口全量 parity，也不改变总体行计数 `13/19≈68%`。

## 2026-11-18 · T17 DSh runner 修复后的真实取消验收

- **根因**：DSh checkout 的 Linux x64 Landlock optional package 未安装，`launcherPath()` 指向的 `landlock-run` 不存在；无 `bwrap` 时 workspace-write shell 按契约 fail-closed。直接调用 entry package 的 `probe()` 得到 `unusable`。此前 DSh cancellation smoke 的 sandbox/permission 失败与这个环境缺件一致。
- **本机验收环境修复**：从 npm registry 获取项目声明版本 `@deepseek-ai/node-addon-landlock-run-linux-x64@0.1.1`，`npm pack` 返回的 SHA-512 integrity 与 registry metadata 一致；只安装到 DSh checkout 的 optional package / `node_modules` 路径，没有安装系统依赖或更改受跟踪源码。entry package 的真实 Landlock probe 返回 `partial`（旧 Landlock ABI），因此仅记录实际支持的部分文件隔离，不宣称 full enforcement 或 provider egress 限制。
- **真实 DSh 取消验收**：命令 `ACCEPTANCE_RUNTIME=dsh AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/agentflow' PYTHONPATH=backend:scripts:scripts/e2e python3 scripts/e2e/run_project_executor_real_cancel_acceptance.py` 退出码 0。isolated run=`cancelled`；README marker 恰好一次；descendant 已回收；本轮 UUID systemd scope inactive；目录锁释放；runner/workspace 临时目录清理成功。headless profile、workspace-write、telemetry disabled、临时 DSH_HOME、未继承宿主 API key/proxy 均由安全报告确认；未使用外部项目或 GitHub。
- **清理**：API cancel、scope 记录/停止、nonce 子进程、HTTP client、runtime daemon、API server、随机 MySQL schema 与 temp root 全部清理成功，`cleanup_status.ok=true`。这仅关闭真实取消/子进程收束一项；DSh provider egress 仍未限制/未验收，真实场景/自动化/MCP approval 组合矩阵仍未完成。

## 2026-11-18 · DSh 真实全功能验收补充检查

- 23:00 UTC 的 `/tmp/agentflow-real-acceptance-dsh.json` 记录真实 DSh runtime **19/19** 通过，包含 Automation Runbook、项目与挂载记忆读取、场景 caller context、会话隔离、任务/Team leader（含 `no_action`）、子任务阶段屏障/唤醒、调用者权限 native tool 创建项目及任务隐私/实时撤权。使用 disposable MySQL schema `af_test_2184220_7580cde8ba`，不是业务 schema。
- 该成功记录与此前 DEV 中的 **18/18** 是不同一轮；后者保留为历史证据。本轮 Codex 重跑前，Codex 报告曾失败在 `GET /api/automations/1/runs`；后续实跑结果见下一节。

## 2026-11-18 · Codex 自动化 runs 诊断与真实全功能复验

- **旧失败审计**：旧 Codex run 在登录、创建 automation、`run_now` 成功后，报告停在 `GET /api/automations/1/runs`。当轮没有保存 HTTP status，且对应 Uvicorn 日志已被覆盖；不能断言是 401、权限拒绝或产品接口故障。
- **验收器诊断补充**：`run_functional_acceptance.py` 对任何失败 HTTP 响应保存 method/path/status/content-type/cookie 名称，不保存响应正文或 cookie 值；401 仍只保存 session token hash 对应的安全行状态。
- **重新实跑**：Codex 在 disposable MySQL schema `af_test_2314492_94f57ca07e` 上全功能 **19/19 passed**，包括 automation runbook 真实任务、场景与记忆上下文/撤权、不同用户会话隔离、任务派发与评论续跑、Team leader/`no_action`、子任务阶段人工推进与批量唤醒、native project tool 和任务隐私撤权。原失败的 automation runs 轮询已通过。本轮报告 `/tmp/agentflow-real-acceptance-codex.json`。
- **边界**：该次成功说明旧错误没有在本轮复现，不反向推断旧失败原因；它也不替代未完成的取消后的 Codex/DSh 运行矩阵、DSh provider egress 或 T14/T15 任务表格差异。

## 2026-11-18 · DSh runner 就绪后的真实全功能复验

- 安装 registry SHA-512 匹配的 DSh Linux x64 optional runner 后，`run_functional_acceptance.py` 在 disposable MySQL schema `af_test_2343964_7220595c58` 再次 **19/19 passed**；通过项与上一轮一致，包含 Runbook、场景、记忆撤权、会话隔离、Team leader/no_action、阶段推进/批量唤醒、native tool 和任务 ACL。报告 `/tmp/agentflow-real-acceptance-dsh.json`。
- 本轮和 DSh runner 修复后的 cancellation smoke 都通过；本机 Landlock `probe=partial`。这说明验收环境能运行 workspace-write 子进程并回收 scope，但不能声称网络 egress 已受限；T17/T18 仍有独立 runtime/approval 矩阵及外部渠道 outbox 差异未闭环。


## 2026-11-19 · T14 泳道交互与 facets scope race 浏览器复验

- 真实 Chromium 验收发现 `GET /api/tasks/facets` 偶发返回 404，响应详情为“元数据范围已变化，请刷新”。根因是验收流程在任务筛选组件加载期间创建项目，facets 多语句读取前后的可用 metadata scopes 不一致；后端 fail-closed 是正确的权限边界，但前端此前直接清空 facets，不会恢复。
- `BoardFilters` 现只对该明确的 404 响应最多重试两次，并做短暂递增等待；其他错误仍按失败处理。新增回归先模拟范围变化、再返回成功 facets，确认请求次数为 2 且“待做 (4)”恢复显示。`task-property-facets.test.tsx` **7/7**，新增用例 RED→GREEN；`npm run typecheck` 通过。
- 泳道排序在真实浏览器中仅产生 pointer 事件，未产生原生 HTML drag 事件，原逻辑没有触发。现以 pointer down/enter/up 处理同一拖放，同时保留原生 DnD 路径；测试改为实际覆盖指针事件，泳道顺序和折叠偏好保存于登录用户本地存储。`board-variants.test.tsx` **66/66**。
- 创建验收项目后重载任务页，使项目目录与泳道数据一致；重载后显式重新进入任务页。隔离 MySQL + Chromium 全流程 **25 项通过，errors=[]**。检查涵盖泳道 cell 独立分页、拖动 lane 顺序、折叠与 reload 恢复、facets scope 并发变化恢复；截图 `/tmp/agentflow-browser-task-swimlane-order-collapse.png`、`/tmp/agentflow-browser-task-swimlane-cell-pagination.png`。`node --check scripts/e2e/browser_flow.cjs` 与 scoped `git diff --check` 通过。
- 本次全浏览器验收只覆盖脚本列明的 25 条流程；不替代 T14/T15/T17/T18 剩余差异或 T19 全量终验。


## 2026-11-19 · T14 看板非状态分组跨组移动

- Mutica board 的 `getMoveUpdates` 支持以 project/assignee 等目标列作为分组更新；AgentFlow 列表已有 project/assignee/parent 的 anchored move，但看板拖动入口此前硬限制为 status 列。
- 看板现允许 status/project/assignee/parent 这些已支持的分组列拖动；相同分组类型间移动会乐观更新源/目标页与计数，并提交目标 group 字段、`before_id`/`after_id` 锚点和 `expected_revision`。状态看板仍按原契约：普通状态切换走兼容路径，人工排序且同项目/Team 的相对移动才用锚点。没有 revision 的旧状态卡片仍可切换状态；需要改变非状态分组的移动要求 revision。
- RED→GREEN：新增“看板按项目分组时跨项目组拖动”测试，先确认无 `/move` 请求，再实现目标项目更新与目标行锚点。验证 `board-variants.test.tsx` **67/67**、`npm run typecheck` 通过；隔离 MySQL + Chromium 全流程复跑 **25 项通过、errors=[]**，该全流程未包含此次新增的看板 project-group drag 专项交互，因此这条新交互目前由前端组件测试验证，后续需加入专门浏览器步骤。

## 2026-11-19 · T14 看板跨项目移动浏览器验收

- 隔离 MySQL + Chromium 全流程本轮 **26 项通过、errors=[]**，检查 `task-board-project-group-cross-move` 真实拖动路径；API `POST /api/tasks/{id}/move` 返回成功，随后读取任务详情确认 `project_id` 已持久化到目标项目。
- 首次运行停在表格父子任务步骤：新增父任务落在当前分页之外，浏览器验收直接按首屏查找，没能点击展开按钮。测试改为先按父任务标题筛选，完成展开/折叠断言后清除筛选；产品代码未因此改动。复跑后父子层级、分组折叠与跨项目拖动均通过。
- 此证据验证看板跨项目拖动的真实浏览器链路，不代表表格/列表手动重排或 T14 性能边界已经验收。

## 2026-11-19 · T14 表格分组人工排序

- 表格行现复用列表的 revision + before/after 锚点移动；同组排序要求先选择 `position`（人工排序），仅在已分组表格中提供拖动，避免未分组表格跨状态/项目误算邻接关系。支持的项目等分组在人工排序下也可组内拖动；拖动成功后仍刷新服务端分页结果。
- 组件用例先 RED 确认项目分组表格拖动不会发出 move 请求，再 GREEN 覆盖状态分组表格、项目分组表格、列表状态分组；`board-variants.test.tsx` **69/69**，`npm run typecheck` 通过。
- 隔离 MySQL + Chromium 本轮全流程 **27 项通过、errors=[]**。真实浏览器将项目组内首项拖到次项前，确认 `POST /api/tasks/{id}/move` 成功，并通过重新查询项目任务顺序确认新位置已持久化；截图 `/tmp/agentflow-browser-task-table-manual-sort.png`。此验收不覆盖所有 ACL 组合下的性能边界。

## 2026-11-19 · T14 最新 ACL 的 50k 性能与可见率校正

- **修正性能夹具**：原 benchmark 把 Alice/Bob 分别加入对方项目，项目 ACL 实际让“low-visible”用户可见绝大多数项目任务，旧 80%/1% 标注不可信。现在项目访问只授予各自 owner；高可见 cohort 约 80.9%，低可见 cohort 约 1.1%（含 Team 成员可见的 projectless Team 任务）。探针直接按 Team 任务标题筛选列表，并断言详情与列表都可见，避免把“目标任务不在首 500 行”误报成 ACL 不一致。
- **当前代码的真实行执行计划**：隔离 MySQL 50k fixture 中低可见默认页 `EXPLAIN ANALYZE` 实际扫描 4,511 条 `work_items` 索引项才取满 50 条，响应计划时间约 6.3ms；旧相关 ACL 子查询在扫描过程中对 Project 做 4,465 次、对 Team 做 3,563 次 dependent lookup。将项目/团队访问条件改写为独立 `IN` 子查询后，MySQL 将这些子查询 materialize once；索引仍扫描同样约 4,511 行，这是低可见率下仍存在的主要放大项。
- **完整 API 样本**：最新隔离 MySQL 测试 **1/1 passed**。50k 列表/分组/facets 的固定 SQL 数为默认 ACL **10/4/15**、带项目过滤 **12/7/24**，不随可见任务行数增长。单轮中低可见默认响应中位数 list/groups/facets 为 **43.83/51.90/178.63ms**；高可见默认 **38.48/47.58/214.00ms**；高/低任务量项目过滤为 list **26.64/21.57ms**、facets **87.47/55.09ms**。此前同修正夹具下相关子查询样本分别为低可见默认 **97.57/146.41/527.15ms**；环境共享且每组仅 3 次，这些差值作为方向性观测，不构成稳态 SLO 或显著性结论。
- **权限回归**：隔离 MySQL Team/Project ACL、撤权竞态、分组与保存视图 **37/37 passed**。其中 Team scope 查询计数断言已精确区分实际发出的映射 SELECT 与任务 ACL SQL 中内嵌的非相关子查询。
- **端到端复验**：ACL 查询改写后重新运行 `scripts/e2e/run_browser_acceptance.py`，隔离 MySQL + Chromium **27 项流程通过、errors=[]**，包含看板跨项目移动、表格项目组内排序持久化、泳道排序及列表/项目任务路径。
- **复现**：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.bench_task_acl_performance`。该测试只创建/销毁随机 `af_test_*` schema；结果为单机合成夹具观测，不是生产 SLO。
- **剩余边界**：低可见默认页仍需按约 1% 命中率扫描数千个排序索引项；当前没有生产规模数据、负载并发、慢查询 SLO 或稳态 p95/p99 基线。高低用户计数、页面响应中位数和 `EXPLAIN ANALYZE` 的单次样本仅用于定位路径；继续将这项列为性能观察项，不宣称生产性能达标。

## 2026-11-19 · T15 任务 number / identifier 契约

- **Mutica 语义**：任务响应同时返回不可变 UUID `id`、workspace 内数字 `number` 和由 workspace `issue_prefix` 生成的 `identifier`；workspace 内 `(workspace_id, number)` 唯一。
- **AgentFlow 当前边界**：没有独立 Workspace 根实体，任务 ACL 以用户、项目和团队为界。当前按单部署任务空间映射 `number=id`、`identifier=TASK-{id}`，保留所有 numeric id 与已有详情链接；这补足响应契约并允许 UI 使用 canonical identifier，但不能冒充支持 Mutica 的自定义前缀或多 workspace 编号隔离。
- **实现**：`WorkItem.to_dict()` 在所有任务序列化路径增加 `number` 与 `identifier`。任务详情、父子任务、项目任务和团队任务统一显示服务端 identifier；旧响应缺字段时回退到 `TASK-{id}`。没有新增 schema 列或重排历史编号。
- **RED→GREEN**：新增隔离 MySQL API 测试先因 `number` 缺失失败，再补实现后通过。`tests.test_task_position tests.test_task_revision` **41/41**。前端 identifier helper 先因导出不存在失败，补 helper 后 `task-detail-actions`、`project-detail-tabs`、`teams-page`、`team-activity` 与新契约用例共 **48/48**；`npm run typecheck` 通过。
- **浏览器复验**：完整隔离 MySQL + Chromium 流程 **27 项 checks 通过、errors=[]**，包括项目任务分页/详情、任务父项目状态日志、任务表格内联编辑/层级/人工排序、团队与 Agent 管控等；编号值目前与旧 `TASK-{id}` 文本相同，旧链接行为保持。
- **未关闭项**：如果 AgentFlow 后续需要多个显式 workspace 或可配置前缀，必须引入真实 workspace 身份、成员 ACL、唯一约束和可靠的并发编号分配；不能只从项目 ID 拼接编号。T15 继续 in progress。

## 2026-11-19 · T14 表格 canonical 编号列

- **差异**：虽然任务 API 已返回 `identifier`，T14 表格列清单没有编号列，因而用户无法在最常用的任务总览中读取 Mutica 的 canonical identifier；保存视图验证也会拒绝保存该列。
- **实现**：表格默认显示“编号”列，按列设置可隐藏/调整宽度/排序列位，单元格展示 API 的 `identifier`（旧响应使用 `TASK-{id}` fallback）。`tableColumns` / `tableColumnWidths` 的服务端白名单接受 `identifier`；老保存视图不被自动改写。
- **RED→GREEN**：组件测试先因不存在“编号”列而失败；保存视图 API 测试先因白名单拒绝 `identifier` 而失败。修复后 `board-variants.test.tsx` **69/69**，`tests.test_task_saved_views` **3/3**，`npm run typecheck` 通过。
- **浏览器复验**：隔离 MySQL + Chromium 全流程 **27 项 checks 通过、errors=[]**，覆盖真实任务表格列配置、保存视图、内联编辑、层级和人工排序。

## 2026-11-19 · T15 状态列排序写入并发串行化

- **复现**：新增隔离 MySQL 并发回归，在 `/move` 已读取目标列锚点后暂停，再由另一个 HTTP 请求创建同状态任务。加锁前创建能在移动提交前完成，移动仍按旧“首位”锚点写入，最终邻接顺序与请求不符；RED 断言稳定失败。
- **实现**：`collab_service.serialize_task_order()` 使用数据库名 + canonical status 哈希的 MySQL named lock，每个状态列分锁、跨状态按字典序获取、嵌套服务调用可重入。创建、状态迁移、团队领导任务自动入队、相对锚点移动、单条绝对 position 更新和批量 status/position 更新共享锁。相对移动和单条更新在等待锁后丢弃旧 ORM identity cache 并基于新读取再次检查 revision/源状态；批量操作在锁内发现锁前状态已变化则整体 409，防止写到未锁定的状态列。
- **事务边界**：锁由独立底层 Connection 持有，调用者可提交事务或使用批量 savepoint 而不释放/回滚锁连接；锁按状态分区，无关状态可并发。名字包含数据库作用域，多个状态获取顺序固定。
- **验证**：新增创建 vs move 回归 RED→GREEN；MySQL `tests.test_task_position tests.test_task_revision` **42/42 passed**，包含相同 revision move 单赢家、跨状态 move、批量原子更新；扩展 `tests.test_task_position tests.test_task_revision tests.test_collab tests.test_v25_assign_run` **134/134 passed**。`py_compile` 通过。
- **限制**：状态级锁保守覆盖整个 canonical status 列，而不区分项目/团队泳道，因为创建与内部状态迁移按状态列选择 position；这是正确性优先的列级串行范围。尚未执行 T19 全项目 MySQL/浏览器/runtime 终验。
- **真实浏览器复验**：完成后又运行 `scripts/e2e/run_browser_acceptance.py`，隔离 MySQL + Chromium **27 项 checks passed、errors=[]**。覆盖任务详情/状态日志、服务端任务分页、泳道独立分页/排序/折叠、看板跨项目组移动、优先级/日期筛选、表格保存视图/内联编辑/父子展开和人工排序；截图写入 `/tmp/agentflow-browser-task-*`。此全流程验证现有交互与后端新版本兼容，不是并发竞态的替代证据；创建 vs move 的并发正确性由专门 MySQL regression 验证。

## 2026-11-19 · T18 Agent 任务评论身份与真实 DSh 阶段验收

- **真实失败证据**：隔离 DSh 全功能验收在阶段二报告出多于预期的父任务 run；额外记录为 `assignee-comment`。排查发现 Agent 的 `comment_task` 工具复用了人类评论 HTTP 路由，任务因此把 Agent 自己的评论按人类负责人评论处理，并再次唤醒同一 Agent。最初看到的阶段一 `running` 也不是锁死：MySQL 没有等待锁，任务 Agent 消息仍为 `processing`；后续复验显示 DSh provider 在复杂阶段汇总任务上耗时较长，不能据单次运行判断为 DB 锁缺陷。
- **RED→GREEN**：新增隔离 MySQL 用例，断言通过 Agent 工具发表的任务评论作者为 Agent、归属发起人保留，且不会因普通 Agent 负责人身份生成自唤醒 run。改为直接按 `author_kind=agent` 写入并按任务权限校验；团队任务仍走既有“成员 Agent 评论唤醒领导者”路径。新用例先因评论作者为 `member` 失败，修复后通过。
- **回归**：`tests.test_public_agent_chat_tools tests.test_v25_assign_run tests.test_teams tests.test_team_activity tests.test_child_completion_wakeup` 隔离 MySQL **166/166 passed**（345.960 秒）。真实 DSh `scripts/e2e/run_functional_acceptance.py` 再验 **19/19 passed**，含阶段一唤醒、人工推进阶段二、批量跨阶段仅一次唤醒、Agent 创建项目与任务权限、任务隐私及实时撤权；report `/tmp/agentflow-real-acceptance-dsh.json`，disposable schema `af_test_2900683_0854ec9fa4` 已删除，验收 server 和 CLI 已退出。`py_compile` 与 scoped `git diff --check` 通过。
- **范围边界**：该次 DSh 真实全功能复验关闭了自评论重复唤醒与阶段流程这一条链路；不替代外部渠道 outbox、DSh provider egress、剩余场景/自动化/审批运行时矩阵和 T19 全量终验。DSh 阶段汇总的响应时间波动明显，仍需在更广运行样本中观察，不将单次通过视为时延 SLO。

## 2026-11-19 · T18 Agent 评论修复后的真实 Codex 复验

- 同一代码版本再次运行 `scripts/e2e/run_functional_acceptance.py`，本机真实 Codex CLI + 隔离 MySQL **19/19 passed**。覆盖 Runbook、项目/任务/记忆读取与撤权、场景 caller context、会话隔离、评论回复、Team leader/no_action、阶段一和阶段二屏障、批量唤醒、native tool 创建项目、任务 ACL。report `/tmp/agentflow-real-acceptance-codex.json`，disposable schema `af_test_2928240_cb461f988c` 已删除，验收服务和 Codex CLI 已退出。
- 与此前真实 DSh **19/19 passed** 合并看，Agent 评论身份修复在两种已配置本地 CLI runtime 均通过同一端到端矩阵。此矩阵没有覆盖审批挂起后再次调用 MCP 写工具、DSh provider egress 或渠道 outbox 崩溃窗口，这些仍列为独立缺口。

## 2026-11-19 · T18 MCP 审批续调验收尝试

- 另行尝试把真实 Codex CLI 的 `call_mcp_tool` 写入审批加入全功能 acceptance。两次试跑分别在首次请求和审批通过后的续调阶段未生成模型工具调用；HTTP 之外的工具执行/审批逻辑没有因此被触发，所以不能把这两次结果当作审批实现失败，也不能记为 CLI 审批端到端通过。
- 移除了这段依赖模型临场选择工具的断言，避免它将既有稳定的 19 项功能矩阵变成随机失败。可重复验证仍为隔离 MySQL `tests.test_mcp_execution` **8/8 passed**：包含真实本地 MCP stdio 服务、写前 pending、批准后只执行一次、复用 approval 被拒绝和工具定义漂移后旧审批失效；HTTP 审批 API 有独立测试。全量 acceptance 脚本 `py_compile` 与 `git diff --check` 通过。
- **未关闭**：真实 CLI 在会话中主动调用 MCP 写工具并在人工批准后续调仍无可靠运行时证据；不能用 deterministic provider/unit 测试替代真实 CLI 结论。后续需先稳定定位工具目录选择/续调的实际 prompt 行为，再做端到端矩阵。


## 2026-11-19 · T18 外部渠道持久回复 outbox

- **实现**：migration 119 建立 `channel_outbound_deliveries`，callback admission 同事务写入加密目标、route fingerprint、receipt/run/message 关联；同步 ChatRun 和离线队列 ChatRun 在终态事务激活投递，取消、归档、无回复标记为不可投递。队列检查另修复领取后 ORM identity 状态覆盖原状态的问题：此前 fresh queued channel callback 会被误识别为过期 run 并 fail-closed，现只有领取前已是过期 `running` 的 callback 才禁止自动重放。
- **投递与恢复**：callback 快路径和后台 bounded worker 共用 pending→sending 原子 claim。发送前复核当前 conversation 未归档、Agent/渠道归属、配置状态和 fingerprint；锁住 delivery、渠道配置和 conversation 直到 provider 返回及状态提交，只在检查后解密当前凭证及目标。Provider 成功保存 message id 并同事务把 receipt 设为 completed；异常与租约过期转 unknown 并更新 receipt，永不自动重发；归档或路由变化取消。应用 lifespan 启停 worker。Slack adapter 的本机 API base 可覆盖，测试用真实 localhost HTTP server 验证 request 和响应，不访问 Slack。
- **回归**：专用 outbox MySQL suite **10/10**；callback / 队列 / 归档 / migration 完整组合最新执行 **121/121 passed**，另有 migration rollback/guard 和 outbox 定向组 **21/21**。覆盖 callback 202→worker 执行一次→投递一次→重复 callback 不再运行；inline 与 worker 竞争只有一次 provider call；provider timeout、进程发送租约过期不重放；配置轮换、归档不发送；message id 和 receipt 最终状态持久化。Python `py_compile` 与 scoped `git diff --check` 通过。测试只使用随机 disposable MySQL schema。
- **恢复策略（用户确认）**：渠道回复采用持久投递记录；结果不明时保留 `unknown` 并由人核查，不自动重试，避免重复外部副作用。核对后若需再次发送，由操作者显式发起。
- **剩余边界**：无法与外部渠道做分布式原子提交；发送请求之后进程崩溃、或 provider 接收后响应丢失会保留 `unknown`，必须人工核查后另行重放，自动路径不会重复副作用。migration 119 的模型/向下 migration 已登记；没有对业务数据库执行升级，也没有重启服务。此项关闭此前“outbound 无持久 outbox”差异，但不关闭 T18 其余真实场景/自动化/审批运行时矩阵或 T19 全量终验。

## 2026-11-19 · T18 Agent 评论去重与 run/review 原子交接

- **真实运行根因**：Codex 在 Team no_action 链路产生两个不同的 `leader-comment` 运行和两条评估。成员在同一次 task run 中先调用 `comment_task` 发布结果，完成回调又把自然语言最终答复写为另一条评论；每条评论按契约唤醒领导者，因此出现重复评估。`post_run_completion_comment` 现检查当前 run 的成功评论动作回执；本次 run 已通过 `comment_task`/结构化 comment 发布评论时，跳过重复的自动完成评论。新回归先因 completion hook 再次发布评论而失败，再通过。
- **原子状态交接**：本地 `execute_queued_task_run` 与远程 executor `complete_run` 此前先提交 run 终态，再用第二个事务把最后一个成功任务交给 `in_review`。真实验收分别曾读到 run 已 `succeeded`、任务仍 `in_progress`；时间线确认后续状态事件存在，说明并非状态写丢失，但两次提交间确有可见的不一致窗口。新增 `finalize_run_and_task_review`，先在当前事务 flush run/event/lease 结果，再判断剩余运行与子任务；若任务应进入 review，则由 `change_status` 一次提交 run 终态、lease 删除和任务状态事件，否则提交终态本身。
- **红绿回归**：新增本地 worker 与远程 executor MySQL 测试，用独立 Session 在状态转换边界读取数据库。旧代码分别读到 `("succeeded", "in_progress")`；修复后转换提交前只见 `("running", "in_progress")`，最后同时见 `("succeeded", "in_review")`。Acceptance 脚本在 run 终态后重新读取任务，避免用终态提交前拿到的 task HTTP 响应断言。
- **回归结果**：`tests.test_team_activity tests.test_executor_events tests.test_teams tests.test_collab` 使用随机 disposable MySQL **154/154 passed**；两个新原子交接回归与完成幂等回归定向 **3/3 passed**。
- **真实 CLI**：修复后的 Codex **21/21**，schema `af_test_3331615_dcca3d1a35`；DSh **21/21**，schema `af_test_3336008_5d5da1ce4b`。覆盖 automation runbook、项目/任务/记忆授权及撤权、场景调用与 caller 私有 run、会话隔离、普通任务交付和评论续接、Team worker/leader/no_action、子任务阶段门禁/人工推进/批量唤醒、原生工具创建项目、MCP 写前人工审批及批准后只执行一次。两次运行的 schema、CLI 私有配置副本和临时工作区均由验收脚本清理。
- **边界**：DSh Landlock 仍 `partial`，provider 网络 egress 未隔离；收到外部渠道请求后、provider 结果不明的 ChatRun 仍 fail-closed，不自动重放。上述矩阵通过仅证明列出的 runtime 路径，不关闭 T14/T15/T17/T18 的其他差异或 T19 全量终验；未迁移业务库，也未重启现有服务。

## 2026-11-19 · T15 Mutica 工作区任务编号差异审计

- **Mutica 真正契约**：`/home/malizhi/ai/multica/apps/docs/content/docs/developers/conventions.zh.mdx` 规定编号由 workspace `issue_prefix` 与 workspace 内递增序号组成；workspace 管理员可修改前缀，所有既有任务编号在读取时重算。`apps/docs/content/docs/issues.mdx` 同样明确序号按 workspace 递增。旧前缀嵌入的外部引用会失效。
- **AgentFlow 当前边界**：没有 workspace 数据实体或 workspace 成员 ACL；`WorkItem.id` 是全部署自增主键，项目是可选关联且权限独立。因此把编号按 project 或 owner 切分都会改变任务归属/唯一性语义，不能当作 Mutica workspace 的等价实现。`WorkItem.to_dict()` 固定返回 `number=id`、`identifier=TASK-{id}`；活动、团队、Agent 工具和 executor payload 另有独立序列化路径。
- **实现要求**：现阶段只可按“每个 AgentFlow 部署是一个 workspace”映射：一个管理员可配置的部署级 prefix、现有全局 ID 作为稳定 number、identifier 读取时以当前 prefix 动态生成；改 prefix 后任务列表、详情、活动、Agent/Team surfaces 和 executor 可读 payload 必须一致刷新，旧数字 ID/link 保持兼容。若要求一个部署内创建多个独立 workspace，必须先实现 workspace 身份、成员 ACL、任务归属、唯一编号分配和跨模块权限迁移；项目级 prefix 不是替代方案。
- **审计时状态**：这是把 T15 原先笼统的“prefix/number 待裁定”收敛成可执行边界；当时尚未实现配置存储/API/UI，故 T15 仍 `in_progress`。后续实现见紧接着的「T15 单部署任务前缀实现」。

## 2026-11-19 · T15 单部署任务前缀实现

- 新增 `task_identifier_configs` 部署级配置和 migration 120；`work_items.identifier_prefix` 持久保存当前显示前缀，旧任务默认 `TASK`。`number` 仍为稳定数据库 ID，数字 ID/link 不变；`identifier` 从任务行当前前缀生成。
- 管理员可在安全策略页修改 1–10 位 ASCII 字母/数字前缀；普通用户可读不可改。一次事务锁定 singleton 配置行、更新前缀并重算所有既有任务。任务创建以共享锁读取该配置，和修改前缀事务排序；新增 MySQL 竞态回归证实新任务等待修改提交并使用新前缀。统一模型序列化覆盖任务 API、执行器、Agent 工具与 Team 活动；Team 活动先前独立拼接的 `TASK-{id}` 已改为复用模型标识。
- **验证**：TDD 接口/数据契约用例先因 endpoint 404 RED；完成后编号 API、管理员权限、非法输入、历史任务重算和新任务前缀 MySQL **4/4**；migration 120 新旧 schema/default **1/1**；团队活动与协作 MySQL **86/86**；SecurityPage 前端 **2/2**，TypeScript typecheck 与 Python py_compile 通过。
- **边界**：配置作用于当前单部署任务空间；既有页面或其他浏览器标签的内存缓存要在下一次请求/刷新后读取新 identifier。Mutica 的多 workspace 前缀和编号隔离仍不成立，因为 AgentFlow 尚无 workspace 实体、成员 ACL 或任务归属字段；不能通过 project/owner 猜测代替。未对业务数据库执行 migration 120，也未重启服务。

## 2026-11-19 · T15 设置入口与管理员权限复核

- **验收发现**：任务前缀组件和 API 已实现，但 `SecurityPage` 没有 App 导航项或页面分发分支，管理员在运行产品中无法访问设置。定位后确认是 UI 接线缺失，而非 API 或组件保存失败。
- **修复**：在治理导航新增管理员可见的「安全策略」，接入懒加载页面和分发分支；移除页面内重复的大标题，保持壳层 breadcrumb 单一。安全配置 GET 现在要求已登录，PUT 仅允许管理员；这是由于页面还可编辑全局安全默认值，不能只靠前端隐藏入口。
- **TDD / 验证**：导航入口测试先因按钮不存在失败；新增“管理员能打开前缀设置”后因旧路由缺失失败；API MySQL 回归显示普通成员原先能以 200 修改安全默认值，补充回归确认持有 `user:manage` 自定义权限的非管理员也不应看见仅 `is_admin` 的页面。修复后导航/设置前端 **35/35**，包含管理员入口、普通成员与自定义权限成员隐藏和标题不重复；安全配置 + 编号配置隔离 MySQL **7/7**，验证匿名拒绝、成员写入 403、管理员写入成功；TypeScript typecheck、Vite production build、`py_compile`、`git diff --check` 通过。用户开发服务空闲时重启后，`/api/health` 为 `consistent=true, issues=[]`，5173 返回 200。
- **剩余**：T15 仍需多 workspace 身份/ACL 设计、高并发编号/最新权限组合验收与 T19 总体验收；单部署前缀功能已在当前开发服务加载。

## 2026-11-19 · T17 DSh 网络边界与 T14 COUNT 计划复核

- **T17 DSh 现状核验**：对照本机 DSh 安装文档，其 `workspace-write` 只限制 Bash/文件写入，读取和网络访问明确不受限制；AgentFlow `scripts/runtime_executor.py` 的 per-run scope 目前只配置 `KillMode`、停止超时与 cgroup 生命周期。使用临时 user scope 设置 `IPAddressDeny=any`、只允许 localhost 后，实测仍可建立到 `1.1.1.1:443` 的 TCP 连接，证明当前 user manager 未提供有效 IP firewall enforcement，不能将该属性当作修复。非特权 `unshare --user --map-root-user --net` 实测可以阻断公网，但同 namespace 内的 DSh provider 请求也会被阻断，因为模型请求由同一个 DSh CLI 进程发出。保留在线 DSh 能力需要具备强制能力的主机级 allowlist，或提供只转发受允许 provider endpoint 的受控 relay；本轮未改执行权限，也未声称该项关闭。
- **T14 COUNT 基准**：在随机 disposable MySQL、50k 任务低可见率 Bob 夹具下捕获 `/api/tasks` 的真实 COUNT SQL 并执行 `EXPLAIN ANALYZE`：total 550，计划扫描 `work_items` 全表 50,000 行，聚合实际约 **18.9 ms**。同期三次 API 中位数：list **45.36 ms**、groups **48.49 ms**、facets **175.67 ms**（隔离数据观测，不是生产 SLO）。另一轮同夹具结果显示 50 条默认页通过 `updated_at,id` 索引需检查约 **4,511** 行；项目过滤页仍走项目/排序复合索引。当前测量显示全表 COUNT 是线性扫描，但单次 50k 合成夹具成本尚未形成可复现的用户可感知超阈值；T14 保留更大规模与更多 ACL 组合验收，不据此仓促换成近似计数或改变总数语义。
- **清理与安全**：命名空间与 user scope 探针均为一次性子进程；性能运行由 `scripts/run_backend_mysql_tests.py` 创建并删除随机 `af_test_*` schema。没有触碰业务数据或修改运行时网络策略。

## 2026-11-19 · T17 与 Mutica 运行时网络语义对照及结案

- **DSh**：Mutica `server/internal/daemon/dsh_profile.go` 与 `daemon.go` 通过 `dsh --profile multica --stdio` 驱动用户安装的 DSh profile；没有额外 per-run 网络围栏。上游 DSh `docs/subsystems/sandbox.md` 明确 `SandboxMode` 只约束文件效果，network/process visibility 不属于其语义；`apps/cli/reference/README.zh.md` 也明确 workspace-write 下读取和网络不受限制。因此 AgentFlow DSh task 的 provider egress 开放与本轮要求对齐。此前把“须新增 allowlist/proxy”写成 T17 parity blocker 属于超出 Mutica 行为的安全增强要求，现从 parity 验收门槛移除；如未来需要部署级网络出站策略，应作为独立加固设计，且须保留 DSh provider 正常调用。
- **Codex 有意安全差异**：Mutica `server/internal/daemon/execenv/codex_sandbox.go` 在 Linux 默认 `danger-full-access`，macOS 特定修复版本才使用 `workspace-write + network_access=true`；AgentFlow 任务 wrapper 采用 `workspace-write + network_access=false`，真实本机 loopback probe 为 EPERM。该差异更严格地限制任务 CLI 能读写/连接的范围，符合本 change 不隐式放宽权限的约束；标记为 intentional difference，未为追求表面一致将网络放开。
- **结论**：T17 的成员活动/领导者闭环、run fence/receipt、执行器生命周期与真实 DSh/Codex 21 项验收已覆盖；DSh 网络语义经两边源码和上游契约确认一致，Codex 的更严格 sandbox 作为有依据的安全差异保留。T17 从 `in_progress` 改为 `done`。全 parity 仍未完成：T14、T15、T18 继续 active，T19 仍 pending。

## 2026-11-19 · T18 过期外部渠道运行的回执终态一致性

- **问题与 RED**：外部渠道 ChatRun 已 admission 后，如果 worker 租约过期，恢复逻辑会把 ChatRun 与回复消息设为 `failed`，并创建失败结果的投递记录；为避免未知工具副作用，Agent 运行不会自动重放。但 callback receipt 仍保持 `admitted`，重复 webhook 返回体会同时出现 `status=admitted` 和 `run_status=failed`。把隔离 MySQL 回归期望改为 failed 后先 RED：状态断言确实读到 admitted。
- **修复**：`consume_one_queued_chat` 在已 admission 回调因失联或执行身份不可用而最终失败时，于同一事务把仍为 `admitted` 的关联 `ChannelWebhookReceipt` 收敛为 `failed`。状态已更进一步的 receipt 不会被覆盖；唯一 ChatRun 锚点与不自动重放策略保持不变。
- **验收**：隔离 MySQL `test_expired_admitted_channel_run_is_failed_closed_without_agent_replay`、`test_channel_binding_permissions`、`test_channel_outbound_delivery` 合计 **45/45**。专项测试还验证重复 callback 现在返回 HTTP 200，且 `status` 与 `run_status` 都为 failed；模型调用未被重新触发。运行使用 disposable schema，没有 SQLite 或业务库写入。
- **边界**：这修复回执与 run 终态不一致，不提供崩溃后安全接管已 admission 的外部渠道 Agent 执行。该运行仍 fail-closed、供用户检查后决定是否另行重试；T18 和 T19 仍未关闭。

## 2026-11-19 · T15 workspace 任务编号差异复核

- **Mutica 证据**：`/home/malizhi/ai/multica/server/migrations/001_init.up.sql` 定义独立 `workspace` 与 `(workspace_id, user_id)` 唯一成员关系；任务表和任务查询均携带 `workspace_id`（例如 `server/internal/handler/issue.go::ListIssues` 的主查询以 `i.workspace_id = $1` 限定范围）。`migrations/020_issue_number.up.sql` 在 workspace 上增加 `issue_prefix` 与 `issue_counter`；`server/internal/service/issue.go` 在创建事务中按 workspace 分配序号，`server/internal/handler/handler.go::issuePrefixForWorkspace` 解析该 workspace 当前前缀。
- **AgentFlow 反证**：migration 120 只有单例 `task_identifier_configs.id=1`；`WorkItem` 没有 workspace 身份，`number=id` 是部署级全局序号；`lock_task_identifier_config` 只锁单一配置行。现有 `_visible` 按 creator/assignee/Team/Project ACL 授权，没有 workspace membership 外层过滤。
- **结论**：T15 的多 workspace 编号隔离不是“以后可能增加”的可选增强，而是与 Mutica 源码存在的实际结构差异。继续保留 deployment-wide prefix 只能证明单空间部署内的编号语义，不能关闭 T15。补齐必须先设计 workspace 与成员身份、当前 workspace 请求上下文、默认 workspace 数据回填，再将 task 创建/读取/列表/分组/facets/保存视图/移动/协作执行一并限定在 workspace；仅添加 task `workspace_id` 列或从 project/owner 推导会留下越界路径，不采用这种伪隔离。
- **当时状态**：该审计记录生成时尚未创建 workspace schema 或改写 API；后续首轮实现与验收见下节。该实现仍未覆盖所有实体与关联运行路径，T15 继续 `in_progress`。

## 2026-11-19 · T15 workspace 任务编号与请求隔离首轮实现

- **实现**：migration 121 新增 `workspaces` 与 `workspace_members`，并把既有任务统一回填到默认 workspace；`WorkItem` 新增非空 `workspace_id`、workspace 内 `number` 及唯一约束。新建任务按 workspace 锁定计数并生成编号，同一序号可在不同 workspace 独立使用。migration 122 将 workspace 身份持久到会话，queued ChatRun 恢复时从会话取回并重新校验成员关系；migration 123 将审批请求绑定 workspace，历史任务审批按关联任务 workspace 回填。既有用户默认解析到默认 workspace；切换到显式 workspace 时必须已经是其成员。
- **路由与运行边界**：回归测试暴露 workspace 依赖在部分早期任务路由注册完成后才追加，导致标签/属性接口缺失 workspace context。现于 router 创建时声明依赖。团队任务/成员状态/活动、任务对话列表/消息/事件/停止/归档/删除、审批创建/列表/响应也使用当前 workspace；审批按 workspace 先筛选，任务引用再复核 task ACL。任务执行与远程 executor 从 task.workspace_id 绑定发起人上下文，避免队列恢复丢失。临时诊断 print 已删除。
- **验证**：任务 CRUD、分组/facets、泳道位置、版本并发、编号、workspace、跨路由对话/审批和 Team 派发 **84/84**；迁移、团队讨论运行、审批、聊天事件/归档/队列及跨路由专项 **120/120**；最新 workspace API/task ACL/cross-route/审批组合 **24/24**；其中队列专题另有 disposable MySQL **5/5**；两个先失败的领导者/执行者 worker 用例补齐测试工作区成员后 **2/2**。工作区请求头与侧栏测试 **36/36**；`npm run build`（TypeScript + Vite production build）、后端相关文件 `py_compile`、scoped `git diff --check` 均通过。测试专用 MySQL harness 现按迁移语义给测试用户建立默认 workspace 成员；独立临时数据库也显式 seed default workspace，而非绕过 MySQL 外键。
- **限制**：当前把 workspace 实体关系扩展到任务、会话和审批，并接通引用它们的几个运行/列表入口。Projects、Teams、Agents、Scenes、Memory、自动化与外部渠道资源本身的 workspace 归属、所有跨模块外键和大规模 ACL/并发性能仍未完整审计；工作区成员移除/角色变更/退出与删除生命周期也未完成。不得宣称 Mutica workspace parity 完成。所有验证使用 disposable MySQL schema，未修改业务数据库或重启服务。
- **工作区入口**：新增 `GET/POST /api/workspaces`、成员列表和 owner/admin 添加现有用户接口；工作区列表严格按成员关系返回，管理员身份不会绕过 workspace membership，已撤销的默认成员资格不会被请求自动恢复。侧栏按当前用户加载和切换工作区，选择保存在用户独立的 localStorage 键中；同源 API 请求统一附加 `X-Workspace-ID`，登录态尚未加载该用户成员关系前不渲染旧用户页面。用户没有工作区时显示创建入口。

## 2026-11-19 · MCP 审批工作区修复与本机 CLI 真实验收

- **修复**：聊天工具执行前仍从账户源重新读取用户状态，同时将同一 owner 的已认证请求 workspace 注入执行上下文，避免 MCP 审批误写到默认 workspace。`test_chat_tool_protocol` + `test_mcp_execution` **13/13**；加入 CLI 错误诊断脱敏后，CLI/chat/MCP 组合 **30/30**。
- **运行时诊断**：本机 CLI 非零退出原先只保留 stderr 尾部 300 字符，聊天审计再截为 200 字符，丢失错误原因。现在保留脱 ANSI、常见凭据模式脱敏后的前 800 字符，审计最多保留 900 字符；相应 CLI 测试验证错误前缀与凭据脱敏。
- **Codex 真实验收**：隔离 MySQL DSh/Codex 功能脚本在 Codex 跑完 **22/22**，包含 workspace 成员、自动化、项目与记忆访问/撤权、私聊隔离、任务派发、Team 领导者与阶段屏障、批量阶段一次唤醒、原生工具创建资源、任务权限撤销，以及 MCP 写入等待人工批准、批准后只执行一次。
- **DSh 真实验收**：当前 DSh 账户返回 `QUOTA: Insufficient Balance`，隔离自动化执行在第 1 个运行检查失败，错误诊断及 request ID 已保存在验收 audit；因此本轮无法证明完整 DSh 运行矩阵。额度恢复后需重跑同一脚本。
- **范围**：所有运行均使用随机 disposable MySQL schema；没有改业务数据库或重启服务。Codex 的 22/22 不替代 T14/T15/T18 剩余差异或 T19 全量 MySQL、前端和浏览器终验。

## 2026-11-19 · 前端完整回归复验

- 在当前 worktree 状态运行 `frontend` 全量 Vitest：**54 个文件 / 510 项通过**；`npm run typecheck` 通过，`npm run build` 通过（Vite 构建 2,876 modules）。
- 前一轮全后端 MySQL 套件在约 49 分钟后停在 `test_runtime_daemon.TestExecutorShutdown.test_sigterm_during_workspace_gc_skips_the_next_task_claim` 的循环等待；收到 SIGINT 后 wrapper 正常清理并删除随机 schema `af_test_93546_026050a6`。该轮是中断结果，不记为通过。
- 一次过渡性详细重跑在 `test_agent_channel_supplement` 暴露独立聊天 fixture 未 seed 默认 workspace 的 5 个 FK 错误；因该进程在 fixture 修复前已导入旧模块而中断，schema `af_test_293046_a4784a30` 已清理，不作为通过结果。
- 补齐 fixture 后，聊天集成类隔离 MySQL **7/7** 通过。最新详细全量套件重启于 schema `af_test_330779_ba87ef18`，日志 `/tmp/agentflow-backend-full-20261119-r2.log`；当前仍运行，结果待定。
- 这组前端检查不替代 T14–T18 未关闭差异、真实浏览器复核或 T19 全量终验。

## 2026-11-19 · 公开场景挂载到 Agent 的权限一致性

- 静态追踪发现 Agent create/update 的 `scene_id` 校验只接受场景 owner；场景读取与运行时权限则允许 owner 或 `visibility=public`，导致公开场景无法挂载到其他用户自己的 Agent。`invoke-scene` 随后又要求场景 owner 必须等于 Agent owner，导致即使修正挂载也无法实际调用。
- 先添加创建/更新公开场景绑定测试，两者均以 400 失败；再添加调用与撤销公开权限后拒绝调用测试，调用路径以 404 失败。现已统一三处校验为 owner-or-public；私有场景仍不可跨 owner 绑定，撤销公开后执行入口立即拒绝且不启动执行。
- 隔离 MySQL `tests.test_agent_model_from_runtime` + `tests.test_resource_visibility` **29/29** 通过；修改后全文件 `py_compile` 与 scoped `git diff --check` 通过。全量后端套件早于此修复启动，当前仍运行中，不作为此修复的验收证据。

## 2026-11-19 · 后端全量测试的 uptime 相关挂起

- **根因**：中断栈定位为 `test_runtime_daemon.TestExecutorShutdown.test_sigterm_during_workspace_gc_skips_the_next_task_claim`。它假设 `time.monotonic() - 0` 已超过 6 小时；本机 uptime 约 7,354 秒，导致伪 GC 不触发，测试 daemon 无停止信号并无限等待。旧 run 的 DB 连接空闲、单线程 futex 等待，SIGINT 后 disposable schema 已由 runner 清理。
- **修复与验证**：测试显式把 monotonic 时钟设到 6 小时以后，并断言 workspace GC 确实发生，避免依赖宿主机 uptime；daemon 运行逻辑没有改动。`test_runtime_daemon` **21/21** 通过。
- **相关 fixture 修复**：独立 `ChatDatabaseHarness` 自建完整 schema 后未 seed 默认 workspace/membership，5 个真实聊天持久化用例违反 `conversations.workspace_id` FK。现补齐默认 workspace 与 admin membership，独立聊天集成 MySQL **7/7** 通过。
- **定向复验**：最新合并聚焦组 `test_agent_model_from_runtime` + `test_resource_visibility` + 聊天集成类 + `test_runtime_daemon` **57/57**；另外在全量运行期间单独重跑 `test_terminal_status_and_task_delete_wait_for_run_output_fence` **1/1**。
- **全量中间信号**：最新 r2 全后端 run 在该 terminal/delete 并发用例输出 `FAIL`，发生时上述 57 项聚焦组也在并行占用 MySQL/CPU；单独重跑该用例通过，当前不能据此判为已解决或判全量失败，需等待 r2 摘要并在无并行测试负载时决定是否清洁重跑。
- **复验**：全后端 MySQL 套件使用 `-v` 从头重跑，便于发现下一处挂点；当前隔离 schema `af_test_330779_ba87ef18` 仍在执行，未出最终结果。


## 2026-11-19 · 后端全量回归失败归因与夹具修复

- r2 隔离 MySQL 全量回归结束：`Ran 1751 tests in 3293.507s`，27 failures、48 errors。逐项 traceback 表明相关用例覆盖于归属、任务路由、执行身份、子任务唤醒、对话私有性、Agent 工具、团队活动和自动派发模块。
- 根因分三类：工作区 ACL 引入后，部分旧测试没有为 fixture 用户建立默认工作区成员关系，或直接调用路由时没有提供已解析的 `workspace_user`；跨用户私密会话测试仍断言 200/空数组，与当前隐藏资源的 404 策略不符；并发围栏测试在线程中读取绑定到主线程 Session 的过期 ORM task 对象，触发 SQLAlchemy `InvalidRequestError`。
- 修正仅更新测试边界：为相关测试明确建立 Alice/Bob/Admin 工作区成员并传入 `workspace_id`/已解析工作区上下文；私有对话断言改为跨用户 404；并发 worker 在线程启动前捕获 task 主键，不再访问共享 ORM 实例。生产授权与权限判断未放宽。
- 修改后的完整失败模块组合（归属、collab、子任务唤醒、执行身份、公开 Agent 工具、团队活动、v25 派发、聊天 API、Agent 执行上下文）隔离 MySQL **266/266 passed**；其中两个更新断言与原并发用例单独复验 **3/3 passed**。Python `py_compile` 与 scoped `git diff --check` 通过。
- 下一验收门：用新的随机 `af_test_*` schema 重跑全部 1,751 项。r2 的 75 项失败不再作为当前状态；只有新的全量结果才能证明后端总回归通过。业务 schema 未触碰。

## 2026-11-20 · Mutica module inventory 与真实覆盖分母

- **参照**：Mutica checkout `/home/malizhi/ai/multica`。本次只审计结构入口和生成第一版 module inventory，尚未对所有叶项做源码逐条比对。
- **入口结构计数**：Mutica dashboard 一级页面 13 个：`agents`、`autopilots`、`billing`、`chat`、`inbox`、`issues`、`my-issues`、`projects`、`runtimes`、`settings`、`skills`、`squads`、`usage`。对应的页面文件位于 `apps/web/app/[workspaceSlug]/(dashboard)/`。
- **AgentFlow 映射**：当前 `frontend/src/pages` 有 36 个页面组件；主要覆盖 `Tasks/TaskDetail`、`Projects/ProjectDetail`、`Teams`、`ConversationCenter`、`Automations`、`Runtimes`、`ToolMarket/ToolDetail`、`Inbox`、Agent 与治理/观测能力。页面数不可与 Mutica 做 1:1 完成率比较；例：Mutica `issues` 包含复杂 task lifecycle，AgentFlow 在 Tasks、TaskDetail、ProjectDetail、Team 等多处承接。AgentFlow 自有的场景编排、审批、决策模型、记忆、执行隔离等也没有 Mutica 入口对应物。
- **服务端结构线索**：AgentFlow `backend/routes` 当前 FastAPI 路由声明约 **495** 个；Mutica `server/internal/handler` 路由方法候选（按 HTTP method 注册调用文本检索）约 **224**，handler 导出操作方法候选约 **317**。这些数字受 helper、动态路由和多 endpoint handler 影响，不能作为精确 endpoint 分母。Mutica 还含数百 migration（本次观察 541 个 `.up.sql`），migration 不是用户功能，不计叶项。
- **模块级第一版状态（非完成计数）**：`issues/tasks`、`agents`、`projects`、`squads/teams`、`chat`、`inbox`、`autopilots/automations`、`runtimes`、`skills/tools`、`settings/workspaces`、`billing/usage` 都有 AgentFlow 候选映射；叶项级已有 `partial`、`aligned`、`missing` 和 `unassessed` 结论，模块其它角色/异常/状态/恢复交叉项仍未封口。已确认的 workspace share-link（WSP-02）已补首轮独立链接流程并转 partial；不能用直接添加已有用户替代。Mutica `my-issues` 在 AgentFlow 由任务筛选/视图承接的程度、成员/工作区映射、每个 webhook/daemon/scheduler/API 的边界仍需按叶项确认。
- **下一步拆解维度**：每个模块从 Mutica 页面 actions、HTTP handler、后台 worker、实体状态转换、actor/role 权限、外部副作用分别建叶项；相同业务动作的 UI/API/worker 证据可挂同一个叶项的维度字段，但不可因入口存在就算通过。具体第一批叶项以 issues/tasks、projects、teams、agents、chat 为序登记，之后处理自动化、运行时/CLI、技能/MCP、收件箱/审批、工作区/成员、计费/用量及 Mutica 无页面的服务端入口。
- **进度口径**：T09 当前状态是 inventory 建立中，未获得完整去重叶项总数前不报告全局百分比。前一次 `15/19≈79%` 只是台账项目比例，撤销其作为“总体进度”的表达；今后只报告叶项分母与已审/通过/差异/阻塞/未评估数量。

### 第一批可验收叶项（任务/项目域，2026-11-20）

状态使用 REQUIREMENT 的枚举；`partial` 表示有路径证据但 AC-2~8 的完整边界还没有全部证明，不能作为已通过叶项计数。两仓固定 revision：Mutica `757732a20`、AgentFlow `29e5371c`。

| ID | 行为叶项 / Mutica 源码 | AgentFlow 对照 | 当前状态与证据 / 剩余 |
|---|---|---|---|
| ISS-01 | Issue list/detail/grouped/child/search：`server/internal/handler/issue.go::ListIssues/ListGroupedIssues/GetIssue/ListChildIssues/ListChildrenByParents/SearchIssues` | `backend/routes/tasks_api.py` list/groups/facets/detail/children；`frontend/src/pages/Tasks.tsx`、`TaskDetail.tsx` | partial：T08 **1783/1783**、浏览器分页/筛选/分组/父子路径和 T15 撤权竞态证据复用；`ISS-01-DIFF-01A` 于 2026-11-29 通过 MySQL 4/4、React board 73/73、priority compatibility 4/4（[证据](evidence/ISS-01-DIFF-01A-2026-11-29.md)）。仍缺日期/运行筛选和同夹具排序/分页、父子可见性差分；见 [source crosswalk](evidence/T09-ISS-01-SOURCE-CROSSWALK-2026-11-29.md)。 |
| ISS-02 | Issue CRUD/status/reassign/move/revision：同文件 `CreateIssue/UpdateIssue/DeleteIssue` 及 `server/internal/issueposition` | tasks API create/update/status/assign/move/delete；CAS `revision`/position | partial：revision 双写竞争、批量原子更新、拖放和删除已有 MySQL/浏览器证据；Mutica 字段可写性、每种 status transition/terminal rule 尚未形成转移表。 |
| ISS-03 | Issue comments/thread/mention triggers/edit/delete/resolve：`server/internal/handler/comment.go::CreateComment/UpdateComment/DeleteComment/ResolveComment/UnresolveComment` 与 comment trigger helpers | tasks API comments、preview、timeline；团队分派服务 | partial：评论编辑删除、@all、mention dispatch、去重/运行链路有全量/浏览器回归；Mutica mention precedence、thread continuation 和所有 actor/status 组合尚未逐项矩阵化。 |
| ISS-04 | Issue activity/task runs/claim/cancel/retry/recover: `server/internal/handler/task_lifecycle.go`、`task.go`、相关 run handler | tasks runs/messages/events/diff/stop/retry；queue/executor | partial：T08 1783/1783，日志/父任务/停止/恢复、真实 Codex/DSh 部分功能 acceptance 各 21/21；仍须以 Mutica 同一运行时矩阵对照其它失败、lease expiry 与重启/并发边界。新增源码边界：Mutica `POST /api/issues/{id}/rerun` 携带 `task_id` 会重试历史 Agent；空 body 则使用当前 assignee 创建新 run。issue detail 的可见 Retry 按钮只发送历史 `task_id`，没有单独的当前 assignee 按钮；AgentFlow 重试也需要按同一 A→失败→改派 B 夹具核对目标 Agent，不单独新增叶项。runtime offline 下已排队工作等待恢复窄场景有双方源码测试对应，详见 runtime worker crosswalk。 |
| ISS-05 | Issue table facets / properties / metadata / saved views：`issue_table_facets.go`、`issue_metadata.go`、`packages/core/issues/stores/view-store.ts` | tasks API facets/labels/properties/views/groups；Tasks table/board/swimlanes | partial：T14 已记录的 40/40 ACL + 44/44 metadata/task grouping 和浏览器验收覆盖核心行为；Mutica 每个 filter op、disjunctive facet、排序、group/saved-view roundtrip 尚未按相同 fixture 完成 parity table。 |
| ISS-06 | Workspace issue status catalog：`server/internal/issuestatus/issuestatus.go`、`handler/issue_status.go`、migrations 469/491/492；内置七状态及四生命周期分类，可增删自定义状态、排序和归档 | AgentFlow `models/task_status.py`、`routes/task_statuses_api.py`、`services/task_status_catalog.py`、tasks APIs 与 workspace task settings | **partial（实现进行中）**：migration 128、七个内置目录 seed、member 读取/owner-admin 管理、创建/改名改色/排序/归档、任务创建/筛选/看板/详情接入已实现；自定义 key 可按名称派生，中文名按 lifecycle 生成唯一 key，颜色/图标/说明长度按 Mutica 当前 API 校验。终态投影已接入转换/运行取消、阶段摘要/父任务唤醒、团队派发和自动化恢复。定向 MySQL 合并回归 42/42 通过；key 派生后的目录+父子屏障 22/22 通过，最新 key/color/icon/description+迁移测试 9/9 通过。前端 board/detail 90/90，状态管理页 2/2，typecheck 通过。目录归档/创建并发竞态、所有分类×任务/运行恢复组合、完整 Chromium 流与真实 runtime 全链路仍待验收，不能结案。 |
| PRO-01 | Project CRUD/list/search/date/planning：`server/internal/handler/project.go::ListProjects/GetProject/CreateProject/UpdateProject/DeleteProject/SearchProjects` | `projects_api.py` CRUD/planning/list/detail；ProjectManager/ProjectDetail | partial：Project planning MySQL、成员/列表/详情/任务/场景 UI 已覆盖；Mutica 项目状态/优先级/日期/软硬删除、每个 role 的字段可写矩阵待完整对照。 |
| PRO-02 | Project access/authorization model: `project.go`、workspace membership middleware | AgentFlow `projects_api.py` project owner/member ACL 与 `project_access.py` | **intentional-difference（产品决定）**：Mutica Project 归 workspace，读取/一般编辑以 workspace membership 为边界，删除要求 workspace owner/admin；没有 project-specific membership CRUD。AgentFlow 保留用户已明确要求的 project owner 和 project members，因此其项目级成员/owner 授权是有意高于 Mutica 的资源关系粒度；不得退化成只有 workspace ACL。验收时须分别验证两边各自的授权矩阵，确认 AgentFlow project member 不因此获得整个 workspace 权限。 |
| PRO-03 | Project resources/repositories/local execution access: Mutica `project_resource.go::{Create,Update,List,Delete}ProjectResource`、`resolveClaimProjectContext`、`projectResourcesForClaim` | AgentFlow `projects_api.py` resources、`executor_queue.py`、`project_file_operations.py` | **verified intentional difference**：[leaf reconciliation](evidence/PRO-03-RESOURCE-LEAF-RECONCILIATION-2026-11-30.md) links 10/10 project CLI action signoffs, disposable-MySQL persistence, resource ACL/redaction, claim-time context, resource-change cancellation, rollback, [Codex API-harness execution](evidence/PRO-03-PROJECT-RESOURCE-REAL-EXECUTION-2026-11-30.md), [current-browser DSh Git + local-directory worktree runs](evidence/PRO-03-PROJECT-RESOURCE-BROWSER-ATTACH-AND-RUN-2026-11-30.md), and [real-DSh executor revoke acceptance](evidence/PRO-03-RESOURCE-EXECUTOR-REVOCATION-2026-11-30.md). Revoke cancels queued bound work and allows only exact run-token/fencing-scoped heartbeat/ack for an in-flight stop; lease is not renewed and prior events remain. Credential decision: [AgentFlow rejects embedded Git passwords and uses owner-bound machine Git credentials; its separately rotated one-time executor token is not a repository secret. Mutica has no repository credential entity/API and accepts URL user-info](evidence/PRO-03-CREDENTIAL-CONTRACT-DISPOSITION-2026-11-30.md). |
| PRO-04 | Project-linked issue/task/autopilot context: Mutica issue `project_id`, `handler/autopilot.go::parseAutopilotProjectID`, `service/autopilot.go::{dispatchCreateIssue,dispatchRunOnly}`, daemon claim context | AgentFlow project tasks and assignment; `projects_api.py::api_invoke_project_scene`; `models/automation.py`, `services/automation_executor.py::_ensure_automation_task` | **partial**：[reconciliation and implementation](evidence/PRO-04-PROJECT-TASK-AUTOMATION-RECONCILIATION-2026-11-30.md). Nullable Automation→Project binding is persisted by migration 205, validated at create/update by same-workspace `can_use_project`, frozen into immutable run-version snapshots, and rechecked at dispatch. Both execution modes create normal project-linked WorkItems; selector/readback and referenced-Project deletion guard are implemented. Backend affected modules/fresh schema **110/110**, Automations React **27/27**, TypeScript pass. Still open: current-version Automation browser flow, real provider failure/revocation and same-fixture Mutica comparison. General trigger/recovery remains AUTO-03. |
| PRO-05 | Project description and execution context: Mutica project description is copied into the execution brief; repository/local-directory resources are PRO-03 | AgentFlow project description/task claim context | partial：历史 AgentFlow MemorySpace/KnowledgeSource 测试不是 Mutica parity 证据。需对照 `writeProjectContext` / `resolveClaimProjectContext` 验项目描述更新、task brief 注入、空值与 workspace/project ACL。Mutica 没有项目文档/知识库管理 API；AgentFlow MemorySpace/KnowledgeSource 是扩展能力，单独记录其授权、撤权与生命周期。 |

| TEAM-01 | Squad/Team owner、creator 和成员权限 | Mutica `squad.go::canManageSquad/ListSquads`；owner/admin 管所有 squad，普通成员只管理自己创建的 squad；workspace scope 负责读取 | AgentFlow `team_service.py::get_for_member/member_role`、`teams_api.py::_require_team_admin` | partial：Mutica workspace member / squad creator 与 AgentFlow workspace member / team owner 是不同授权轴。AgentFlow 有 Team owner 转让（`test_transfer_owner_needs_confirm_and_membership`），Mutica Squad 没有独立 squad owner/transfer。各操作授权域需逐路由核对，不能用角色名称做同义替换。 |
| TEAM-02 | Squad 人类/Agent 成员及角色、leader 变更 | Mutica `squad.go::AddSquadMember/RemoveSquadMember/UpdateSquadMemberRole/UpdateSquad`；leader 创建自动成为 leader member，leader 不可直接删除，先换 leader；member/agent 均可入组 | AgentFlow Team agents、human member、leader_agent_id/roster，旧 Squad API 兼容 `teams_api.py` | partial：T08 **1783/1783**，Team/Squad migration、leader 派发和成员 lifecycle 有测试；待逐字段确认 Team 人类 role 只能 member、owner 独立、agent roster 与 legacy squad role 映射是否覆盖 Mutica 的每种成员 role 及 leader replacement race。 |
| TEAM-03 | Squad member status/activity/active work | Mutica `squad.go::ListSquadMemberStatus`、`squad_member_status_test.go` | AgentFlow `/teams/{ref}/members/status`、`/activity`、TeamActivity | partial：有成员状态/活动任务分页、公开目录不授予活动权限及 runtime/paused/archived gate 回归；尚未与 Mutica 的 working/waiting/runtime recency/task visibility 公式逐态同构比对。 |
| TEAM-04 | Squad assign / leader execution / archive transfer | Mutica `squad.go::DeleteSquad` 将已指派 issue 与 autopilot 迁移到 leader；comment mention 和 child completion 可唤醒 leader | AgentFlow `/teams/{ref}/assign`、`team_service.py`、collab dispatch/automation executor | partial：派发去重、暂停/归档拦截、Team/Squad workspace scope 有 MySQL 覆盖；与 Mutica delete/archive 迁移语义、queued/running 取消和 leader 不可运行时处置仍需按状态/并发场景对表。 |

| CHAT-01 | Web Chat session ownership/privacy/create/list/detail/send/history/events | Mutica `handler/chat.go::CreateChatSession/ListChatSessions/GetChatSession/SendChatMessage/ListChatMessagesPage`；create requires Agent, optional Project; list is creator-scoped; single session gates creator | AgentFlow `routes/chat_api.py` Conversation create/list/messages/events; `_conversation_in_workspace`/owner ACL | partial：两侧都有 creator-private history；AgentFlow 回归 `test_every_user_sees_only_own_conversations`、`test_project_chat_persists_context_without_sharing_sessions`、events owner-only；Mutica handler creator gates。尚未同口径对比 pagination/cursor/attachments/replay/agent ACL revocation 和 project scope。 |
| CHAT-02 | Chat session lifecycle/title/pin/archive/delete/unread | Mutica `handler/chat.go::UpdateChatSession/SetChatSessionPinned/SetChatSessionArchived/DeleteChatSession/MarkChatSessionRead`、`chat_title.go` | AgentFlow `/api/chat/conversations` title/archive/delete, `chat_queue.py` stop, client session state | partial：AgentFlow 实测自动标题取实际内容、手动重命名不被覆盖，归档/删除会 fence queued/running run；会话 pin 已实现 owner/workspace 隔离、置顶优先排序；未读已实现助手回复计数、私有已读游标、前台打开会话自动已读、归档隐藏未读且恢复后依游标重算。历史清理与渠道侧副作用仍需逐项对照。 |
| CHAT-03 | Multi-agent task discussion vs single-Agent Web Chat session | Mutica `handler/comment.go` mention/thread trigger、`chat.go::CreateChatSession` requires one `agent_id` | AgentFlow task comments/team trigger; each Web Conversation has one `agent_id` | **aligned（仅本叶项边界）**：双方基础 Web Chat session 均绑定一个 Agent；Mutica 的 Agent delegation/mentions 通过 Issue comments/task sessions，不等同于聊天 session 切换 Agent 接续上下文。跨 Agent session handoff 属 user-deferred new requirement，不计 Mutica parity 缺项；comment trigger 细节仍由 ISS-03 单独核验。 |

| AG-01 | Agent workspace-scoped CRUD/visibility/runtime and task controls | Mutica `handler/agent.go::ListAgents/CreateAgent/GetAgent/UpdateAgent/ArchiveAgent/RestoreAgent/CancelAgentTasks/ListAgentTasks` | AgentFlow `routes/agents_api.py` CRUD/run/stop/tools/scheduled tasks、`runtimes_api.py` executor protocol | partial：AgentFlow 有 owner/public/admin、workspace runner、任务分页及全量 MySQL；Mutica 有 workspace member/private-agent access、archive/restore、runtime capability 和队列任务取消。两边 visibility / actor owner / runtime profile 不同，尚需按 list/read/config/run/stop/archive/restore/member/revocation 分列核验。 |
| AG-02 | Agent task lifecycle and runtime readiness | Mutica `agent.go::ListWorkspaceWorkingAgents/GetWorkspaceAgentRunCounts/GetWorkspaceAgentActivity30d/ListWorkspaceAgentTaskSnapshot` 与 `daemon/agent_ready.go` | AgentFlow Agent 管控、runtime registry/executor claims/Agent task list | partial：真实 Codex/DSh 部分任务链路 acceptance 各 21/21；完整 runtime offline/unsupported/private Agent/archive/reassign/lease-recovery 可见状态对照还未形成全矩阵。 |
| AG-03 | AI Agent authoring builder session | Mutica `handler/agent_builder.go` create/list/switch-runtime/save-draft; `packages/views` agents/new/ai | AgentFlow 当前 `AgentBuilder.tsx` 是 Agent 列表，只有手动 `POST /api/agents`；未见持久 builder draft API | 该差异与“对话整理话术创建 Agent”一致，但 CHANGE/REQUIREMENT 明确将 AI authoring/builder 后置于 parity 后独立需求，本叶项记为 `not-a-feature`/excluded from parity denominator，并在后续需求队列保留；不得据此声称已实现，也不得抢先开发。Mutica builder 的普通会话隐藏、用户审核再创建语义有明确边界。 |

| AUTO-01 | Autopilot/Automation 规则 CRUD、负责人类型、项目关联、协作者和归档生命周期 | Mutica `handler/autopilot.go::CreateAutopilot/UpdateAutopilot/DeleteAutopilot/AddAutopilotCollaborator/RemoveAutopilotCollaborator` | AgentFlow `routes/automations_api.py` CRUD/collaborators/archive; `services/automation_service.py` | **partial**：两边均有独立规则资源、负责人/执行模式、项目与协作者等基础路径。AgentFlow 还有 breaker、不可变 rule versions；Mutica 对应字段和各角色写权限、删除/归档的在途 run 行为尚未完成同场景对照。 |
| AUTO-02 | 手动、schedule、webhook/API trigger 生命周期与准入 | Mutica `handler/autopilot.go::CreateAutopilotTrigger/UpdateAutopilotTrigger/TriggerAutopilot`、`scheduler/jobs_autopilot.go`、`handler/autopilot_webhook.go`；只接受 schedule/webhook trigger，另有手动 Run now | AgentFlow `routes/automations_api.py::add_trigger/toggle_trigger/invoke_api_trigger/run_automation_now`、`services/automation_executor.py::enqueue_due_schedules`、webhook ingress | **partial + extension**：手动/schedule/webhook 是共同范围；AgentFlow 的 token API trigger 是额外能力，不算 Mutica 缺项。AgentFlow schedule 使用 Mutica `CatchUpLatestOnly` 语义和 24 小时 bounded catch-up：每轮最多选窗口内最新 due slot，超过窗口不补，`AutomationRun(trigger_id, schedule_slot)` 唯一键负责多 worker 去重。83/83 自动化 MySQL 回归及 New York spring/fall DST 2/2 已通过；证据见 `evidence/AUTO-02-SCHEDULE-2026-11-29.md`。其他时区规则、停启/进程重启、多实例 lease 和离线 assignee 仍待验证。 |
| AUTO-03 | Execution mode 到 task/issue、Agent/Team leader、Project 的派发与终态回写 | Mutica `service/autopilot.go::dispatchCreateIssue/dispatchRunOnly/SyncRunFromIssue/SyncRunFromTask/resolveAutopilotLeader` | AgentFlow `services/automation_executor.py` run-only/create-issue dispatch/recovery 与 task queue | **partial**：两边均支持 `create_issue` 与 `run_only`、Agent/Team(Squad leader)负责人及 run/task 关联。AgentFlow 已有持久队列、脱机等待和任务状态回写证据；Mutica 的 admission、父级/项目上下文、leader 替换和 issue/task 终态、运行时离线组合仍需逐场景匹配。 |
| AUTO-04 | Run/delivery 两级账本、并发幂等、崩溃恢复和人工重放 | Mutica `handler/autopilot.go::ListAutopilotRuns/GetAutopilotRun`、`service/autopilot.go::DispatchAutopilotForPlan/AdmitAutopilotWebhookDelivery/repairAutopilotRunTaskLink`、`handler/autopilot_webhook.go` | AgentFlow `routes/automations_api.py::list_runs/list_deliveries/replay_delivery`、`services/automation_executor.py` recovery、`services/automation_service.py::replay_delivery` | **partial**：两边均持久化 run 与 delivery、计划/投递去重和恢复关联。崩溃幂等窄矩阵已确认实质对齐：Mutica schedule job `TestAutopilotScheduleJobCrashRecovery` 在相同 plan_time 重试并复用同一 run；webhook delivery worker 的 `TestWebhookDeliveryWorker_RecoversExpiredLeaseAndReusesRun`、`TestWebhookDeliveryWorker_RepairsCreateIssueTaskCrashWindow` 覆盖过期 lease 回收、side effect 后崩溃与 task 修复；AgentFlow `test_stale_schedule_run_retries_same_run_with_bounded_backoff`、`test_concurrent_stale_schedule_recovery_claims_run_once`、`test_stale_webhook_run_only_recovers_same_run_without_duplicate_task`、`test_stale_webhook_run_only_repairs_task_created_before_worker_crash`、`test_stale_webhook_create_issue_finishes_from_existing_task_link`、`test_retry_repairs_task_commit_crash_without_creating_duplicate_task_or_run` 覆盖同一 run/task 锚点与并发恢复。架构仍有差别：Mutica webhook 另有持久 delivery queue、lease owner fencing、每秒轮询/4 worker/最多 5 次 dispatch attempt；AgentFlow 使用统一 automation dispatch loop 与 `AutomationRun.next_retry_at` 有界重试，不能称为等价 lease 生命周期。AgentFlow 支持合格 webhook 人工重放且产生新 delivery；Mutica 手动重放条件/未知副作用/重复到达及重放账本语义仍需逐条件对表。**failure breaker 判据已对上**：双方滚动 7 天、至少 50 个完结运行、失败率 ≥90%；Mutica monitor 启动延迟后定期扫描（默认每天），AgentFlow 在运行终态立即计算，通知/规则版本、暂停竞争与恢复语义仍需比较。不得把不同的 lease/重放规则说成相同。 |

- **2026-11-20 · AUTO-04 分页与重放幂等差异**：Mutica `ListAutopilotRuns` 与 `ListAutopilotDeliveries` 均以 `limit=20` / `offset=0` 默认，limit 上限 100；列表响应 `total` 是当前页行数。AgentFlow 自动化 runs/deliveries API 新增独立 `limit` + `offset`（limit 1–100，offset 非负）、全量 count `total` 和 `has_more`；界面各自持有页码、总量并按页请求，因此可以访问 200 行之后的数据。disposable MySQL 的 automations/executor/migrations 相关模块 **140/140** 通过（272.882s）；自动化中心前端 **25/25** 通过（含 runs 与 deliveries 分别翻至 offset=200）；typecheck、lint、production build、`py_compile` 和 scoped `git diff --check` 均通过。人工 delivery replay 的请求幂等键现已对齐：迁移 136 增加可空 `replay_idempotency_key` 与 `(replayed_from, replay_idempotency_key)` 唯一约束，保留历史无键 replay 行；AgentFlow 对 key 去空格、按原投递 + key 返回既有结果，缺失/空 key 每次生成新随机键，255 字节接受、超长返回 400，唯一约束与 automation 行锁共同保护并发重试。重放可用条件、原始 delivery 状态门禁及响应细节仍须逐条件审计，不以幂等键对齐推断其余 replay 语义相同。

### 第二批待核验叶项（路由/页面盘点，2026-11-20）

以下候选来自固定 Mutica revision `757732a20` 的 `server/cmd/server/router.go`、handler、worker 与 dashboard 页面，以及 AgentFlow 当前 routes/pages。已确认 Mutica 有对应可执行入口；AgentFlow 侧只列出待对照位置，尚未做完语义、持久化、权限、并发/恢复的逐项审计，因此统一标 `unassessed`，不作缺失或通过结论。

| ID | 行为叶项 / Mutica 源码入口 | AgentFlow 候选位置 | 当前状态 / 未核验维度 |
|---|---|---|---|
| ISS-07 | Issue 订阅/退订/子树退订、评论与任务本体 reaction、附件读取/上传删除：Mutica `issue.go`、`subscriber.go`、`reaction.go`、`issue_reaction.go`、`attachment_capability.go` | AgentFlow `tasks_api.py` 评论/订阅/reaction 路由、任务详情与团队任务时间线 | **partial**：AgentFlow 任务评论支持分页读取、创建、编辑/删除、回复/提及和幂等提交；任务订阅/退订有 API 与 `WorkItemSubscription`，评论与状态进入活动时间线。2026-11-25 分别实现 comment reaction（migration 146）和 task-level reaction（migration 147）；两者使用不同关系表/URL，均按工作项可见 ACL、actor+emoji 唯一、变体精确存储，并在任务详情对应评论卡/任务说明区展示。当前只支持 member actor，Mutica 还允许 API 认证 Agent actor；reaction 实时事件同步也未实现。附件 capability/upload/delete 与子树继承/批量退订仍缺。通用项目文件不等价于任务附件；仍需核验跨 workspace/项目 ACL、删除/run 并发矩阵和 Mutica 同夹具行为。 |
| ISS-08 | runtime 在任务已 dispatched/running 后失联，宽限期到期时的失败与自动重试策略：Mutica `server/pkg/db/queries/runtime.sql::FailTasksForOfflineRuntimes` 将 dispatched/running/waiting_local_directory 写成 `failed + runtime_offline`；`service/task.go::retryableReasons` 包含 `runtime_offline` 并为其创建 deferred retry。与“daemon 领取后发现 runtime 未启动”这条明确 pre-start 分支分开 | AgentFlow `services/collab_service.py::recover_expired_runs`、`services/executor_queue.py::_expire_remote_lease` 将失联/过期执行记为 failed/cancelled，写结果未确认提示，清租约但不自动重放；`tests/test_execution_recovery.py` 覆盖本地 heartbeat timeout、远端 lease expiry 与取消 | **intentional-difference**：运行开始后 runtime 失联无法证明外部副作用是否已发生；AgentFlow 保留执行记录、要求人工核验后显式重试，符合 REQUIREMENT “结果不明不做未经幂等保证的自动重放”。Mutica sweeper 将 in-flight 与 `runtime_offline` 同因自动重试是有源码证据的行为差异，不把它无条件复制到 AgentFlow。AgentFlow 对可证明未启动的 offline queued work 仍等待 runtime 恢复；Mutica daemon `handleTask` 的 not-tracked pre-start 分支也单独发出 `runtime_offline`。 |
| INB-01 | Inbox 当前/归档列表、归档 facets、单条/批量 read/unread/archive/unarchive、跨 workspace unread summary：Mutica router `/api/inbox`、`handler/inbox.go`、`inbox_archive.go` | AgentFlow `routes/inbox_api.py`、`services/collab_service.py::_inbox_query/inbox_for`、`Inbox.tsx`、`models/collab.py::InboxItem` | **partial**：两边都有用户收件箱、读/批量读、归档/批量归档能力。AgentFlow 由 workspace-membership dependency 解析当前 workspace；任务通知按 `WorkItem.workspace_id`、自动化通知按关联 `AutomationRun.workspace_id` 过滤，列表/计数/单条及批量操作复用同一来源范围。撤权泄露已由隔离 MySQL 回归确认修复。归档页支持服务端分页、单条 unread/unarchive，以及 status/priority/actor/unread 筛选；migration 139 为通知保存 actor 快照，旧记录显示为 unknown，不猜当前负责人。Facets 计数按其他筛选维度交叉统计，并复用工作区/项目可见性 ACL；2026-11-25 定向隔离 MySQL 用例 `test_archived_inbox_facets_filter_and_count_visible_actor_status_priority` 1/1 通过，覆盖所有四类 facet、旧 actor、撤权隐藏及页面过滤。跨 workspace unread summary 已实现并按可见任务/automation ACL 返回 workspace ID/count。剩余差异：双方事件历史/分组并发排序尚未完成同夹具全矩阵对照；Mutica archived query 额外保留 comment-anchor 历史，故保持 partial。 |
| WSP-01 | Workspace 创建/列表、成员列表/目录/直接添加、成员 role/移除/退出 | Mutica `workspace.go`、`router.go` `/api/workspaces` | AgentFlow `routes/workspaces_api.py`、`WorkspaceMemberDialog.tsx`、workspace selector。**partial**：owner/admin/member 角色值一致；两边均有创建、成员目录、直接成员管理、单 workspace 详情读取；AgentFlow 还有 owner 行锁/最后 owner 并发保护。AgentFlow 创建时自动派生 slug，Mutica 支持调用者提供并校验 slug；创建开关也未对齐。邀请、资料更新和删除另列 WSP-05、WSP-03、WSP-04。 |
| WSP-02 | Workspace share-link 建立/列出/撤销、公开链接预览及加入：`server/internal/handler/share_link.go::{CreateShareLink,ListShareLinks,RevokeShareLink,GetShareLinkInfo,JoinByShareLink}`，`server/cmd/server/router.go` 注册 `/api/workspaces/{id}/share-links`、`/api/share-links/{code}`、`/api/share-links/join`；Mutica 有专门 handler tests | AgentFlow `routes/workspaces_api.py`、`models/workspace_share_link.py`、migration 133、`WorkspaceMemberDialog.tsx`、`WorkspaceShareJoinPage.tsx` 与 LoginPage return-to | **partial**：已实现 owner/admin 创建/列表/撤销、24 位随机码、原子轮换、角色/过期/限次校验、通过单事务 workspace→link→invitation 锁序加入、重复成员不消耗次数、待处理邮箱邀请在同一事务结算、来源闸门后的匿名最小预览，以及登录后回到原分享 URL 的 UI 流程。disposable MySQL API/并发/邀请结算/过期测试与 migration 幂等/回滚 **15/15**；分享管理和加入页 Vitest **8/8**、typecheck/build 通过。隔离在线 Chromium 已完成“创建→匿名预览→登录回跳→加入”及其余共 **31 项流程，errors=[]**。Mutica managed billing seat-capacity / reservation outbox AgentFlow 没有对应能力，需在 BILL-01 范围裁定后单列处理；部署级代理/真实环境登录仍待 T19 验收。 |
| WSP-03 | Workspace 更新名称/描述/context/settings/repos/avatar/任务编号前缀：Mutica `workspace.go::UpdateWorkspace`；router owner/admin gate | AgentFlow `GET/PUT/PATCH /api/workspaces/{id}`、migration 131、`WorkspaceSettingsDialog`；成员读、owner/admin 写；字段部分更新保留未修改值；仓库 URL 校验、唯一化；任务前缀变更确认 | **partial**：名称/说明/context/settings/repos/avatar URL/任务前缀已可维护；尚缺与 Mutica 一致的头像上传/签名对象流程和 name/settings 变更后的 daemon 失效通知。
| WSP-04 | 删除 workspace 与关联资源/成员、进行中会话清理和运行时失效：Mutica `workspace.go::DeleteWorkspace`，router owner-only gate | AgentFlow owner-only DELETE/UI、workspace 私有图清理、上传清理重试账本、SceneRun/ChatRun/AutomationRun/WorkItemRun/project-file admission/claim fences | **partial**：默认空间保护、事务清理、私有上传失败重试已实现；queued run 与 workspace 一并清理；running WorkItemRun 标记 `workspace_deleted` 并保留无任务的 run/lease，远程 executor heartbeat 收到取消后 ack 释放 lease，本机 worker 通过 missing-task heartbeat cooperative cancel。删除遇到 running ChatRun/SceneRun 时会写入持久取消请求并返回 409，ChatRun heartbeat 会通知本机执行线程，SceneRun 检查点/终态 fencing 会阻止迟到输出；运行结束后重试删除。AutomationRun ledger 随 workspace 事务清理；task/chat 执行分别由 workspace admission 与 ChatRun cancellation fence 管理。workspace admission/claim 及 run/评论/订阅/Inbox/project file-op 写入按 workspace→child 锁序与 teardown 串行；若已有 running 本地目录写入则 409 并保留 workspace，完成后重试。最新 workspace/chat/scene/automation/file-op 定向 **42/42**；完整 disposable MySQL 与 Chromium 最新复验待本轮结束后回填。Mutica runtime/daemon invalidation 与 workspace 外部资源引用的完整清理策略/竞争矩阵仍缺。AgentFlow 的 Agent/Team/Tool/KnowledgeSource 是可跨 workspace 共享的 owner-scoped 资源；外部 IM identity 不是 AgentFlow workspace identity，不能按相同 ID 删除。共享模型与 Mutica 不同，需继续按资源逐项验证。 |
| WSP-05 | Workspace 邀请创建/列表/撤销、本人待处理邀请读取、接受/拒绝和过期/重复处理：Mutica `invitation.go`、router `/api/invitations` 与 `/api/workspaces/{id}/invitations` | AgentFlow `routes/workspaces_api.py`、`models/workspace_invitation.py`、migration 132、`auth_api.py` 管理员账号邮箱、`WorkspaceMemberDialog.tsx`、`WorkspaceInvitationsDialog.tsx`；disposable MySQL invitation/API、邮箱唯一性及隔离测试 | **partial**：可创建 7 天邮箱邀请、workspace 管理端查看/撤销、邀请对象查看/接受/拒绝；接受时以账号邮箱或邀请已绑定 user ID 校验，拒绝 owner 角色，待处理邮箱有 MySQL 并发唯一约束；管理员可维护唯一账号邮箱。账号邀请 UI、收到邀请入口均已接入。尚未像 Mutica `EmailService` 一样通过邮件渠道实际投递邀请邮件，也没有 workspace 更新后的 daemon wake contract；无邮件投递配置时需要邀请对象登录后主动打开邀请列表。 |
| USER-01 | 个人资料及语言/时区自助读写：Mutica `router.go` `/api/me` GET/PATCH，`handler/auth.go::GetMe/UpdateMe`（name/avatar/language/profile description/timezone，timezone 做 IANA 校验） | AgentFlow `routes/auth_api.py::me/update_me`、`AppUser`、migration 129 与 `frontend/src/pages/UserCenter.tsx` 当前支持当前用户更新 name/language/timezone/profile description，并校验 IANA 时区、语言枚举及简介长度；MySQL 和文件权威路径均有定向回归 | **partial**：本人资料与语言/时区读写已实现；头像上传/安全引用流程尚未对齐 Mutica，语言切换也尚未贯通到前端国际化运行时。 |
| USER-02 | 个人 PAT 创建/列出/续期/撤销：Mutica `/api/tokens` 路由、`handler/personal_access_token.go`；使用 owner、expiry、scope 与缓存失效测试 | AgentFlow `routes/auth_api.py::list_tokens/create_token/revoke_token/renew_current_token`、`services/session_service.py::renew_pat`、`scripts/runtime-daemon.py::_renew_pat`；`PersonalAccessTokens.tsx` 管理 UI | **partial**：PAT 页面已支持创建、列出元数据、一次性展示密钥、复制、确认撤销和有效期选择；前端 3 项交互测试及 Playwright mock 浏览器闭环通过。服务端将 token scope 与账户当前有效权限求交，并剥离 PAT 上下文的全局 admin role，避免 PAT 因 admin 身份绕过 scope；创建超出账户权限的 scope 返回 403。对抗用例覆盖越权 scope、admin read-only PAT 访问用户列表/他人私有 Agent，以及账户撤权后 PAT 下一请求即时失权。当前 `tests.test_auth_sessions` 与完整后端 MySQL 回归待本轮运行结束回填。真实部署 daemon acceptance、所有资源 ACL 轴与 PAT scope 的完整矩阵仍待验收。 |
| USER-03 | Workspace 级通知类别偏好读取、整体替换和原子 patch：Mutica `router.go` `/api/notification-preferences`、`handler/notification_preference.go`（assignments/status_changes/comments/mentions/updates/agent_activity/system_notifications） | AgentFlow `routes/notification_preferences_api.py`、migration 130、`services/notification_preferences.py` 和 Inbox 设置面支持 workspace-scoped GET/PUT/PATCH；通知创建按类别静音；MySQL 并发 patch 回归验证 | **partial**：六类收件箱通知的 workspace 级读取/替换/静音与原子 patch 已落地；`system_notifications` 目前只保存偏好，浏览器/桌面通知横幅未接入，保持 partial。 |
| SKL-01 | Skill 目录与搜索、创建/导入/更新/删除/刷新、文件读写/归档、标签：`skill.go`、`skill_create.go`、`skill_import_archive.go`、`skill_refresh.go`、`router.go` `/api/skills` | `routes/tools_api.py`、`frontend/src/pages/ToolMarket.tsx`、`ToolDetail.tsx`、`models/tool.py` | **partial**：AgentFlow Tool(type=skill) 有 owner/admin 私有目录、详情、手动 CRUD、files_json 编辑、Agent mount 与执行上下文；`test_tool_skill_files.py`、`test_agent_tools_and_fields.py` 有 API/权限证据。Mutica workspace Skill 目录权限/labels、ClawHub/外部目录搜索与导入、`.skill`/`.zip` 安全包导入/导出、origin provenance/上游 refresh 均无等价路径。KnowledgeSource 上传/索引刷新和离线 `import_multica.py` 不等价。只读源码审计，未在本轮运行这些测试。 |
| AG-04 | Agent skill/MCP 关联、启停、运行时技能开关、workspace MCP 工具授权：`agent.go`、`workspace_mcp_api.go`、`agent_runtime_skills.go`、`router.go` `/api/agents/{id}/skills` 和 `/mcp-servers` | `routes/agents_api.py` 的 Tool 挂载、`routes/workspace_mcp_api.py`、`models/workspace_mcp.py`、`services/agent_execution_context.py`、`services/mcp_execution.py`、Agent/工作区设置 UI | **partial**：已挂载 Skill/MCP Tool 可独立启停；执行上下文过滤 disabled mount。工作区 MCP 库已有 workspace owner/admin CRUD、成员只读、Agent 授权/启停/撤销、配置 secret 不回显及按当前 workspace 和 Agent 解析的服务端路径；migration 149 与定向测试记录见本日证据。当前源码不再把 workspace MCP library 列为缺失。Mutica runtime-local Codex/Claude skill override 仍未发现 AgentFlow 等价实现。 |
| PLG-01 | Plugin package 发布/安装/升级/卸载，配置、启停、token、MCP tool 审批、plugin actions、hooks、调用/存储：`plugin.go`、`plugin_package.go`、`plugin_action.go`、`plugin_mcp.go`、`plugin_hook.go`、router workspace plugin routes | AgentFlow `Tool(type=plugin)`、`tools_api.py`、`mcp_execution.py` | **partial，复合项待拆**：AgentFlow 有 Tool(type=plugin) 内容条目、Agent mount 和 MCP 调用，但这不构成 Mutica plugin platform。清单将其拆为 `PLG-PKG-01`、`PLG-INSTALL-01`、`PLG-TOKEN-01`、`PLG-ACTION-01`、`PLG-HOOK-01`、`PLG-MCP-01`、`PLG-STORAGE-01`、`PLG-SURFACE-01`；逐子项源码差异和验收标准见 `CANDIDATE-LEAVES.md`。本轮只读审计，未运行这些测试。 |
| CHAN-01 | Lark/Slack/WeCom/DingTalk/TuiTui/Telegram 安装、sender binding、allowlist、callback 入站、会话/消息关联、归档、外发和解绑：各 handler 与 workspace binding routes | AgentFlow `routes/channel_api.py`、`models/channel_config.py`、`services/adapters/*`、外部渠道 receipts/outbound delivery、`ConversationCenter.tsx` | **partial**：AgentFlow 有 Feishu/Lark、Slack、DingTalk、Telegram 配置路径，以及 Agent owner-scoped channel CRUD、飞书/钉钉 OAuth、Slack/Telegram 等经签名校验的 webhook、绑定对象审批、持久 callback receipt、独立 ChatRun 和外发 delivery ledger。不能按类型名算全覆盖：AgentFlow 实际出站 adapter 只有 Feishu/Slack/Telegram/DingTalk；`wecom`、`self_hosted_im` 在类型目录中但无对应 adapter，Mutica 的 TuiTui 也无等价 adapter；inbound 签名回调只开放 Feishu/Lark/Slack/Telegram。Mutica 把 channel install/workspace user allowlist 与 shared chat session 分开，AgentFlow 主要以每 Agent credential 配置并为每个已绑定外部用户建立独立会话。尚需按每个渠道验证安装、allowlist/撤权、会话生命周期、附件/流式能力及重复/未知送达状态矩阵；本轮只读源码审计，未运行渠道测试。 |
| SCM-01 | GitHub App 安装/仓库选择、VCS 连接/webhook token、issue/PR 同步与关联/删除：Mutica `github.go`、`vcs.go`、`vcs_webhook.go` | AgentFlow `projects_api.py` project resources、automation GitHub webhook、`ProjectDetail.tsx` 与 executor repository preparation | **partial**：AgentFlow 可把 GitHub repo URL/ref 作为 ProjectResource，执行任务时按资源配置准备 checkout；自动化可接收带 GitHub event/delivery headers 的 webhook 并按过滤/幂等规则触发。没有 GitHub App installation、授权后仓库选择、VCS connection/token 生命周期、Issue/PR 同步/关联、PR 更新关闭触发任务状态、删除安装/连接后失效等 Mutica 能力。公开项目仓库 URL 与运行时现有 Git 凭据不等价于 SCM connection。需继续核验私有仓库凭据主体、仓库授权撤销时正在运行的任务、webhook 重放/去重和 PR 事件矩阵；本轮只读源码审计，未运行 SCM 测试。 |
| BILL-01 | Billing/订阅、seat 容量、价格/checkout/portal、余额/交易/top-up、entitlement gate：`cloud_billing.go`、`seat_capacity.go`、`entitlement/`、`router.go` `/api/cloud-billing` 与 `/api/cloud-subscriptions` | `routes/token_usage.py`、`metrics_api.py`、`MonitoringDashboard.tsx`、Agent/任务配额逻辑 | **not-a-feature（当前 self-host 目标）**：Mutica 通过 CloudRuntime 提供账户余额/交易/充值/checkout/portal 与工作区订阅、席位预留/消费、entitlement gate；AgentFlow 无对应 billing 子系统。`/api/token-usage`、MonitoringDashboard 和 Team quota 都不等价。按 SCOPE.md 当前自托管剖面排除 SaaS 账务生命周期，同时保留 cloud proxy 未配置时 403、workspace subscription flag 关闭且不访问上游的部署验收；未来 SaaS 另立范围，不宣称 aligned。 |
| OBS-01 | Dashboard daily usage、per-Agent usage/runtime、失败趋势、runtime dashboard rollups：Mutica `dashboard.go`、`client_usage.go`、`token_usage.go`、`runtime.go` | AgentFlow `metrics_api.py`、`runtime_api.py`、`token_usage.py`、`MonitoringDashboard.tsx` | **partial**：AgentFlow 有 SessionMetric、Agent/Tool/Project breakdown、实时模型用量、session/latency 和 runtime stats 页面；Mutica 有按 workspace/project 的日用量（provider/model）、per-Agent 计量、运行时与 daily/per-Agent failure rollups。两边计量来源、时区/日期边界、归档时间、成功/失败归因与缺失数据处理仍未用同一夹具完全对照。此前已用 disposable MySQL 实证并修复 `/api/metrics/live` 的 Alice/Bob 汇总串读；session/list、rankings、entity breakdown、MetricRaw、私有 Agent 与 admin 全局边界现有定向回归通过。还需 T19 全量后端及浏览器终验，并继续核对 workspace/project 粒度和计量口径。 |
| VIEW-01 | Pins 增删/重排、issue view 保存/更新/删除及 per-user view preferences：Mutica `pin.go`、`issue_view.go`、`issue_view_preference.go`；pins 可指向 issue/project/view 并按 workspace+user 排序，视图支持 workspace/my/project scope、private/workspace visibility、revision 更新与个人视图栏 prefs | AgentFlow `models/task_saved_view.py` + `routes/tasks_api.py` `/views` owner-scoped CRUD；`BoardFilters.tsx` 保存任务筛选、看板/列表分组和列布局；全前后端检索未发现通用 Pins API/模型/UI | **partial**：任务保存视图支持过滤器字段白名单/类型校验、owner 私有 CRUD、名称唯一性和看板/表格布局 roundtrip（`tests.test_task_saved_views`、`test_task_metadata`）。但当前视图没有 workspace/project scope、共享 visibility、expected revision；没有 Mutica 的个人 view-bar hidden/order preference，也没有 issue/project/view 跨资源 pin 与排序。AgentFlow swimlane 折叠/顺序偏好仅覆盖 swimlane，不替代 pins 或 saved view preference。 |
| SEARCH-01 | Issue/Project/Skill 搜索及跨实体入口：Mutica `issue.go::SearchIssues`、`project.go::SearchProjects`、`skill.go::SearchSkills`；workspace-scoped issue/project APIs 均分页并固定 workspace，issue 搜索另含评论匹配/相关度排序，Skill 搜索走 ClawHub | AgentFlow `routes/search.py` 搜的是内部 change/artifact 状态；`tasks_api.py` 提供 workspace/ACL 下任务 q 搜索；`projects_api.py::api_search_projects` 已接入 `ProjectManager.tsx`；Agent/工具/Skill 目录仍主要客户端过滤 | **partial**：项目与任务列表已有服务端 ACL 检索和分页；任务 q 已覆盖标题、说明、comment phrase/多词候选及相关度/状态排序，按页返回 `match_source`、说明/讨论片段；全局任务列表和项目详情均展示命中来源与片段。项目搜索现包含名称、说明、项目目标、解析摘要，返回来源及可定位的片段；多字段拼合命中明确标为 `multiple`，不伪造单字段片段。后端隔离 MySQL 任务搜索/元数据/协作组 **86/86**，项目规划/搜索 **17/17**，前端全套最近基线 **62/555** + build，Chromium offline/online 各验证 global/project comment-hit UX 且 `passed=true, errors=[]`；新增 ProjectManager 搜索 UI **4/4**、typecheck/build 通过。仍缺统一跨实体入口、项目负责人字段的可搜索展示、Skill 外部目录搜索；workspace/project ACL 与排序仍须继续同 fixture 比较。 |

## 2026-11-21 · SEARCH-01 项目搜索 API

- **发现**：AgentFlow 无 `/api/projects/search`，而 Mutica 项目搜索由服务端按权限范围检索、排序并分页；AgentFlow 项目目录目前加载可见项目后在浏览器过滤。
- **实现**：新增 `GET /api/projects/search?q=...&limit=...&offset=...&include_closed=...`。空查询返回 400；limit 最大 50；默认排除 completed/cancelled，include_closed 可显式包含；按标题精确/前缀/包含、标题多词、说明匹配分级排序；结果复用项目当前可见 ACL 和字段脱敏，返回 `match_source` 与说明片段，不返回精确 total。
- **验收**：新增项目搜索 API MySQL 用例覆盖 ACL 隔离、精确/前缀/说明排序、偏移分页、关闭项目开关及空查询；`test_project_planning.py` **11/11** 通过，`py_compile` 通过。
- **复核后的边界**：API 尚未接入 `ProjectManager.tsx`，页面用户搜索仍是全量项目加载后在客户端按 name/summary/requirement/lead 过滤；不能把“有 endpoint”当作端到端项目搜索对齐。Mutica 按当前 workspace 搜索，AgentFlow Project 没有 `workspace_id`，目前只能沿用 owner/public/ProjectMember ACL，workspace 隔离尚无对应关系。Mutica 对非精确取消项目有降序权，当前 AgentFlow 排序还未补这一规则。统一跨实体、Agent/工具/Skill 搜索及 issue 评论命中排序仍有差异，SEARCH-01 保持 partial。
- **剩余验收**：把该 API 接入可见页面或 command search；补 public/project-member 正例、limit 上限、literal `%/_`、description snippet、cancelled rank 和权限变化用例。workspace 搜索隔离必须等 Project 归属模型有明确 workspace 语义后才能声称对齐。

## 2026-11-21 · WSP-04 Workspace 删除依赖图核对

- **Mutica 删除事务**：`server/internal/handler/workspace.go::DeleteWorkspace` 不只是删除 workspace/member 行。owner-only handler 会清理成员缓存，在事务中锁 workspace、会话和任务 owner，设置 teardown fence，删除任务与 leaf data、automation runs/quota/children、聊天消息/关系、评论、附件与 source context、issues/statuses、pull requests、连接、squads/skills、plugin data、agents、runtimes/projects、administration data，最后删 workspace；提交后通知 runtime 下线、删除对象存储附件并广播 workspace-deleted/daemon-workspace-changed。任一步失败整笔回滚。
- **AgentFlow 当前 schema 实证**：模型 metadata 中共 13 张表有 `workspace_id`：6 张 FK 为 `ON DELETE RESTRICT`（work_items、conversations、human_approvals、automations、automation_runs、automation_deliveries），5 张为 CASCADE（workspace_members、invitations、share_links、notification_preferences、task_status_catalog），2 张没有 FK（im_bindings、scene_runs）。另外项目、Agent、Tool、KnowledgeSource 等 owner-scoped 资产没有 workspace_id；Task 的 `project_id` 也不是 Project FK。
- **结论/阻塞条件**：不能照 Mutica 的 owner-only按钮直接删 workspace，也不能仅依赖 ORM/FK cascade：前者当前会被六条 RESTRICT 约束拒绝，后者会留下未带 workspace_id 的场景运行/IM binding 并可能误删同一 owner 的跨 workspace 资源。WSP-04 的实现必须先定资源归属迁移（workspace 关联、共享资产如何保留/转移），再按执行中任务/聊天/场景/自动化建立 fencing 与原子清理顺序，并为文件对象和 daemon/runtime 失效提供提交后重试账本。Mutica 删除源码证明了目标行为，不等于可安全复制其 SQL 删除列表。
- **范围**：只读比较 Mutica 删除事务与 AgentFlow SQLAlchemy metadata/模型；没有执行删除、修改数据库或添加删除入口。WSP-04 继续 `missing`。

## 2026-11-21 · SEARCH-01 Task 评论搜索契约差异

- **源码证据**：AgentFlow `routes/tasks_api.py::_filtered_task_query` 的 `q` 过滤只检查 `WorkItem.title`、`WorkItem.description`、`creator_id` 和 `assignee_id`；评论实体是独立 `WorkItemComment` 表，正文没有参加查询。Mutica `server/internal/handler/issue.go::buildSearchQuery` 将 comment phrase 和多词匹配并入候选集、相关度排序和 `match_source='comment'`，返回匹配评论内容/片段。
- **验收缺口**：目前用户只能找到任务主文提到的关键词，无法通过“我记得讨论里提过……”找到任务；搜索结果也缺 comment hit source/snippet。不能把标题/描述检索通过当作搜索 parity。
- **下一步**：当前全后端 MySQL 回归已对项目搜索变更运行中，避免在测试源码加载期间修改 `tasks_api.py`。该批回归完成后，为评论匹配/ACL/分页/ranking 写 MySQL RED 用例，再实现有权限且未删除的评论搜索，验证搜索命中不泄漏已撤权任务的评论。
- **撤权边界依据**：`_filtered_task_query` 在 q 匹配后仍继续添加 workspace 和个人/项目/Team 可见性谓词；评论搜索应使用 `EXISTS` 关联当前 WorkItem，而不能先查评论 ID 后直接拼回结果。`WorkItemComment.deleted_at IS NULL` 也必须纳入匹配，避免已删除评论把任务重新带入搜索。实现/测试需在这一 ACL 链路内完成，并检查评论分页片段没有在失权后残留。
- **语义/性能补核**：Mutica 的多词任务候选可在不同评论间分散命中，但评论相关度与 snippet 要求同一评论包含完整 phrase 或全部词；评论匹配排在标题/说明后，返回最近的匹配评论片段。AgentFlow 当前 `work_item_comments` 只有 `work_item_id` 索引，没有 workspace_id 或正文 substring 索引；实现需在可见任务过滤后，用存在性候选避免重复任务，再只为当前页加载 snippet（不逐任务 N+1），并用大评论夹具测 `EXPLAIN`/耗时。不能无证据承诺与 Mutica 大数据搜索性能一致。

### 2026-11-25 · SEARCH-01 任务评论命中、排序与片段

- **RED**：新增 MySQL 回归后，现状未对 exact/prefix/title/description/comment 排序，也没有 `match_source` 或匹配片段；加入任务状态并列用例后，确认相关度相同的候选仍未按 Mutica 的活动状态顺序排列。
- **实现**：任务 q 搜索支持 phrase 或多词跨标题、说明、负责人/创建者和多条未删除评论组成候选；排序依次为取消状态、标题/说明/评论相关度、任务状态、用户选择的更新时间。若多词跨不同评论，任务可命中但不伪造单条评论片段。API 对当前可见页只做一次窗口查询，选最近匹配评论；返回 `match_source` / `matched_snippet` / `matched_description_snippet` / `matched_comment_snippet`，并在元数据拼装前后重验可见范围。
- **体验**：全局任务列表和项目详情任务表都显示“命中标题/说明/讨论/负责人/创建者”及对应片段；评论片段不会冒充任务说明。新增全局和项目详情组件用例。
- **验证**：隔离 MySQL `test_task_comment_search + test_task_metadata + test_collab` **86/86**；全前端 **62 files / 555 tests**、typecheck/build 通过；当前 Chromium offline/online 都显示 `passed=true, errors=[]`，检查表包含 global 与 project comment-hit source/snippet。最新完整后端 MySQL 复验正运行在 exec session `63866`，stdout/stderr 写入 `/tmp/agentflow-search-backend.log`，退出汇总待回填。
- **剩余**：搜索台账保持 partial；统一跨实体入口、项目更多字段、Skill 外部目录、Mutica 同夹具 ACL/workspace/排名 matrix，以及 50k 多评论夹具 EXPLAIN/耗时尚未完成。

### 2026-11-26 · SEARCH-01 项目目标/摘要字段

- **差异**：`ProjectManager` 已用服务端搜索和 lookahead 分页，但后端候选只查询项目名称与说明；项目目标 `requirement_raw` 和 AI 解析摘要 `parsed_summary` 中的关键词无法命中。列表搜索框也只承诺名称/说明，命中来源不可见。
- **实现**：项目搜索增加目标和摘要字段的 phrase/逐词候选及相关度层级，结果以 `match_source` 标出名称、说明、摘要或目标，并返回单字段命中片段。多个字段分别命中多词查询时标记 `multiple`，不输出会误导用户的单字段片段。项目列表 placeholder 与命中来源徽标同步更新。
- **验证**：隔离 MySQL `test_project_planning` **17/17**；ProjectManager search UI **4/4**；全前端旧基线 **62 files / 555 tests**。画布拖放事件改为捕获阶段处理、同时读取 `application/json` 与 `text/plain` 后，当前浏览器 offline/online 双路径各输出 **39 checks、`passed=true`、`errors=[]`**；真实截图 `/tmp/agentflow-browser-project-goal-search.png` 显示“命中目标”和目标片段，`/tmp/agentflow-browser-scene-canvas.png` 显示已放置 Agent 和 START/END 连线。最新 typecheck、production build、Python compile 与 `git diff --check` 通过。全后端回归前台会话两次遭 SIGTERM，均无退出摘要且未计通过；当前改为 detached runner，PID `3808520`，日志 `/tmp/agentflow-current-backend.log`、终态退出码 `/tmp/agentflow-current-backend.rc`，待取到实际结果后回填。
- **剩余**：负责人名称检索、统一跨实体入口、Skill 外部目录及同夹具 ACL/workspace/rank/performance 矩阵仍未完成，SEARCH-01 保持 partial。
| ONB-01 | 初次 workspace/Agent/runtime onboarding、Mika 首轮配置/会话：`onboarding.go`、`mika_onboarding.go`、`mika_agent.go`、chat routes | `auth_api.py`、workspace/Agent/runtime API、`ConversationCenter.tsx`、`AgentBuilder.tsx` | **partial**：固定 Mutica 合同包括用户问卷草稿、幂等完成、工作区创建/邀请、连接或跳过运行时，以及 Mika 私有首会话和可见欢迎语。AgentFlow 已有 MySQL 状态、向导、工作区创建/跳过浏览器流程、工作区唯一 Mika 与成员私有首会话 API；本机 DSh fixture 首轮执行可读隐藏引导上下文，远程注册表运行时因当前聊天只调用服务器本机 CLI 而被明确拒绝。仍缺真实 CLI 浏览器首轮、远程聊天协议或有意差异裁定、邀请和运行中撤权/失联矩阵。Mutica cloud-waitlist 与弃用 runtime-bootstrap shim 不进入当前范围；AG-03 AI Builder 单列 excluded。 |

**旧台账登记 46 行：44 项仍在当前 Mutica parity 范围（40 partial、1 aligned、2 intentional-difference、1 missing），1 项 deferred（AG-03），1 项 not-a-feature/excluded（BILL-01）。** 这不是拆分后的冻结分母。第二批按动作拆分个人资料、PAT、通知偏好和 workspace 资料/删除/邀请等复合候选；WSP-02 已补分享链接首轮并转 partial，WSP-04 后续已补首轮清理/执行门禁但 Mutica runtime invalidation 与外部资源清理矩阵仍缺，保持 partial；WSP-05 邀请链路尚未实际投递邮件，保持 partial。ISS-08 和 PRO-02 是两项有意差异。PLG-01 已识别为需拆成 8 个子叶的复合项；邻近 Tool/MCP 能力不得冒充插件 package/action/hook/storage/surface parity。SEARCH-01 仍需全局统一入口和 ACL/ranking 同夹具验收；INB-01 仍需通知合并/排序矩阵。旧台账及新增叶项均未完成全量 route/worker/role 终验，不报告全局完成百分比。

### 后台 worker / scheduler 入口映射（第一轮，2026-11-20）

入口依据 Mutica 固定 revision 的 `server/cmd/server/main.go` 启动清单、scheduler job 注册和具体实现；AgentFlow 对照 `backend/main.py` 生命周期任务与 routes/services。以下先登记为叶项的执行维度，不因 worker 名称或存在就判定语义一致；T09 仍需对每项补齐状态转换、actor/权限、副作用和故障恢复差分。

| Mutica 后台入口 | AgentFlow 候选对应 | 覆盖叶项 | 待核验边界 |
|---|---|---|---|
| `runRuntimeSweeper`、`runRuntimeGCSweeper`、`BatchedHeartbeatScheduler` | `backend/main.py` runtime/executor 启动路径、`routes/runtimes_api.py`、`services/runtime_registry.py`、`services/executor_queue.py` | AG-02、ISS-04 | **已对照通过一个窄场景**：Mutica `service/retry_deferred_test.go::TestRuntimeOfflineRetryWaitsForHealthyRuntime` 验证 runtime offline 时 deferred 重试不被 claim、恢复在线后领取同一重试；AgentFlow `tests/test_automation_executor.py::test_create_issue_keeps_task_queued_when_runtime_is_offline` 与 `test_queued_task_run_does_not_start_while_agent_runtime_is_offline` 验证离线时任务与 run 留在 queued、不触发执行。**运行中失联策略存在分歧**：Mutica 会把部分 `runtime_offline` 失败自动建立 deferred retry；AgentFlow lease/heartbeat recovery 结束为 failed，记录结果不明并要求显式重试。受 AC-安全约束保护，当前不视作可直接移植的缺失功能。仍须核查双方哪些故障能证明 runtime 未开始执行、哪些可能已产生副作用，以及 stale running、离线超时、GC、队列保留/取消和历史清理权限/周期。 |
| `runLivenessSweeper`、`runDelegatedFailureRecoverySweeper`、`runBarrierSweeper` | `_task_dispatch_loop` / `recover_expired_runs`、`services/collab_service.py` 父子阶段屏障/团队派发 | ISS-03、ISS-04、ISS-06 | 重试去重、阶段最终推进、子任务失败/归档、delegation 评论/审批等待和恢复身份。 |
| heartbeat task/event 调度（`handler/heartbeat_scheduler.go`、`service/cron.go`） | `backend/main.py::_cron_scheduler_loop`、`services/agent_trigger.py` | AG-02、AUTO-02 | Mutica heartbeat 触发的具体 Agent/action、配置/禁用/时区/去重与 AgentFlow scheduled task/automation 的实际语义尚未逐 handler 映射。 |
| autopilot schedule dispatch、failure monitor、quota reservation reconciler | `_cron_scheduler_loop` + `_automation_dispatch_loop`、`services/automation_executor.py` | AUTO-02、AUTO-03、AUTO-04、BILL-01 | cron lease/occurrence idempotency、失败熔断、额度不足、reservation crash window、恢复后重复外部副作用。 |
| `WebhookDeliveryWorker` 和 webhook 入站/投递账本 | AgentFlow `_automation_dispatch_loop`、automation deliveries、`services/channel_outbound_delivery.py` | AUTO-02、AUTO-04、CHAN-01 | inbound automation webhook 与外发渠道 webhook 的边界、未知送达结果、人工重放和调用者身份。 |
| durable scheduler 注册的 `PluginHookScheduleDispatchJob` 与 plugin hook/action workers | AgentFlow `_automation_dispatch_loop` 可调度自动化；`routes/tools_api.py` 与 `services/agent_chat_tools.py` 提供工具调用 | PLG-HOOK-01、PLG-ACTION-01、AUTO-02 | Plugin manifest schedule、安装审批、hook 身份/幂等与 AgentFlow automation trigger 不是同一对象，需明确逐项差异。 |
| `ChannelSupervisor`、Telegram outbound、`ChannelMediaReconciler` | `_channel_outbound_dispatch_loop`、`routes/channel_api.py`、channel receipt/outbound services | CHAN-01 | 每个渠道签名验证、入站去重、凭据轮换、会话隔离、媒体 intent 清理和未知外发结果。 |
| GitHub `PRRefresh` worker pool / TTL sweeper | GitHub/VCS endpoints、projects 与 automation integrations | SCM-01 | PR 卡片快照/刷新队列不是 issue/PR webhook 同步本身；缓存 TTL、仓库授权撤销和失败恢复需拆项判断。 |
| seat-capacity settlement worker | AgentFlow token usage/quota display；未发现等价购买/seat settlement worker | BILL-01 | AgentFlow 无等价 worker；当前自托管剖面按 SCOPE.md 排除 SaaS seat billing，仍验 cloud 关闭态和不请求上游。未来 SaaS profile 另立范围。 |
| starter-kit per-workspace seed sweep | workspace 创建后的 Agent/Team/工具初始化逻辑 | ONB-01、WSP-01 | 首次创建与历史 workspace 补种、一次性幂等 claim、管理员删除/改名后重启不覆盖。 |
| source-context object cleanup、DB stats、self-host telemetry、hourly task usage rollup | AgentFlow knowledge/source cleanup、metrics/token usage 与运维日志 | PRO-05、OBS-01 | source object orphan 回收和业务数据授权需核；DB stats/进程 telemetry 属运维观测，不自动作为终端用户功能叶项。 |

本轮启动清单扫描补足了入口映射，但没有把 `main.go` 中所有 goroutine 当成功能项；每个后台行为必须落到已有 user-visible 叶项，或有证据后才新增独立叶项。Mutica 其它 daemon 进程、channel callbacks、plugin hooks 与迁移建立的定时作业尚未全部清点，T09 不能结案。


## 2026-11-19 · T18 公开资源与挂载关系矩阵复核

本节按已确认的公开/实时引用需求，区分现有关系与尚未实现的通用关系；“公开可见”不等同“可挂载”或“可执行”。Mutica 源码实际位于 `/home/malizhi/ai/multica`：其 `project_resource` 是仓库/本地目录等执行资源（`server/internal/handler/project_resource.go`、`server/migrations/065_project_resources.up.sql`），`agent_skill` 是独立技能绑定（`server/migrations/008_structured_skills.up.sql`），不能直接当作 AgentFlow 跨实体公开挂载的既有实现。

| 来源类型 | Project 侧当前关系 | Agent 侧当前关系 | 当前权限/动作边界 | 缺口 |
|---|---|---|---|---|
| Project | 公开项目可查看；外部查看者收到脱敏项目字段、隐藏仓库 URL/资源 ID；项目隐式拥有一个 MemorySpace | 无通用 Project mount | 项目成员/owner 权限仍单独决定任务和项目资料访问 | 没有 Project→Agent 的通用关系；不能因挂载公开项目而继承成员资格或任务 ACL |
| Team | 可作为项目负责人，但要求当前用户是该 Team 的 owner/member；公开 Team 目录不暴露成员和资产 | Team membership/Agent leader 是既有 Team 关系，不是跨 owner mount | 公开 Team 当前为描述性查看；leader 调用仍按 Team 规则与 caller 权限 | 没有 Team→Project/Agent 的通用挂载 API；不能用公开可见绕过成员门禁 |
| Agent | 可设为项目默认 Agent；校验允许 owner 或公开 Agent | 无通用 Agent→Agent mount 表；Agent 的显式 `scene_id` 是另一种关系 | 默认 Agent/任务负责人调用仍重新按调用者授权 | 缺少把公开 Agent 作为 Project/Agent 可管理引用的独立关系/撤权状态 |
| Scene | Project 有 `orchestration_id` live reference；项目页可显式 `POST /api/projects/{id}/invoke-scene`，执行按当前 caller 权限并持久传递 project/workspace context | Agent 可绑定 owner 或公开 Scene；Agent 的调用入口再检查当前可见性 | Scene 可见不代表任意调用；公开撤权后拒绝重新挂载/调用并隐藏旧 Project 引用 | 项目→Scene 已有 queued 浏览器路径和 executor MySQL 回归；在线 CLI/runtime 完整回传尚未做真实浏览器验收 |
| MemorySpace | 每个项目创建自己的空间；空间可独立设置公开范围 | `AgentMemorySpaceMount` 显式挂载；按当前项目成员/公开权限实时检查，失效时可卸载 | Agent 执行前实时筛选来源；不可经 mount 继承父项目私有任务/需求 | 既有边界已有测试，需纳入完整类型覆盖矩阵而非视作通用 mount |
| RSI Memory | 无 Project mount | `AgentRsiMemoryMount` 可引用本人或当前可用公开记忆 | 只允许 promoted/active 且未隔离来源，调用时重验公开和状态 | Project 侧引用路径缺失；更新/撤权/删除的矩阵需与 MemorySpace 分开 |
| KnowledgeSource / 知识资源 | migration 125 的 `ProjectKnowledgeSourceMount` 可挂载本人或公开 indexed source，项目聊天/任务通过 `_project_context` 注入安全摘录 | migration 125 的 `AgentKnowledgeSourceMount` 可挂载本人或公开 indexed source，Agent chat/task context 注入摘录 | catalog 和挂载响应对外源脱敏；每次上下文只读索引 chunks；公开/启用/索引代际和 mount 均在运行中复核 | Scene node 尚未证明完整项目挂载路径；其它资源类型不属于该 KnowledgeSource 专项实现 |
| Tool / Skill / MCP | Project 无 AgentTool/ProjectTool 等挂载关系；ProjectResource 是另一种执行资源 | `AgentTool` 显式关联；运行时、挂载 API 和安全目录均按 caller owner/public/Team ACL 过滤，且仅允许 active 来源 | `/api/tools` 仍是 owner/admin 管理列表；`/api/tools/catalog` 仅返回可用 active 资源的安全字段。目标 Agent 仍 owner/admin only；来源撤权或停用后运行时不可用，可清理旧关系 | Project→Skill 尚无实际消费者；需先定义项目任务执行时的调用语义、配置权限与撤权围栏，再决定是否增加该关系 |
| ProjectResource（repo/local directory） | 仅挂到所属 Project，不允许跨 Project/Agent 复制；公开项目访客的 URL、local path、resource ID 均脱敏 | Agent 通过 Project 的任务/执行上下文访问，不是独立 Agent mount | local path 只允许项目 owner/admin 读取；公开项目只给查看权限，不能借资源引用获得仓库或本机路径权限 | 与公开知识摘录不是同类资源；按项目执行资源保持 owner/project ACL，必须覆盖公开访问和源目录撤权 |

**当前判断**：必须保留已实现关系的 typed semantics，不套成一个能跨权限轴的万能 mount。KnowledgeSource、Scene、MemorySpace、RSI Memory 与 Tool 分别有不同的读/执行边界；ProjectResource 的仓库和本地目录不因 Project public 而授权给访客。Project 已有默认 MemorySpace、Project→Scene 引用与显式调用、Project/Agent→KnowledgeSource 挂载；Agent 侧另有 MemorySpace、RSI Memory、Scene、Tool/Skill 关系。未实现或未定型的关系不通过万能 mount 填充，须先确认有实际消费者及对应 caller 权限，再单独实现。T18/T19 继续按来源×目标×动作逐项核对正常读取/执行、撤权、删除和并发中的在途调用。

### AC-1 资源关系覆盖状态和证据索引（2026-11-20，按 T08 双路径验收刷新）

状态只评价下表所列的关系范围；**不把某一条关系的实现推广成整类资源 `aligned`**。Mutica 参照以其实际源码和资源语义为准，不把 AgentFlow 新增的 typed mount 伪称 Mutica 既有能力。

| 关系范围 | 状态 | AgentFlow 源码 / 测试证据 | 未闭合或明确差异 |
|---|---|---|---|
| R01 Project 公开查看、脱敏、成员读写及项目资料 | partial | 同左 | 项目成员、公开只读、资料与任务上下文有 API/浏览器证据；Project→RSI/Team/Agent 无通用 mount，当前按 typed relation 设计；仍需合并审阅公开/成员变更、在途资料撤权的完整调用链。访客不获得 repo URL、本机路径和内部 resource ID 属安全边界。 |
| R02 Team 公开查看、成员/资产隔离、项目授权 | partial | 同左 | 公开目录不能授予 Team membership 或 Project ACL；这一权限边界是 intentional difference，但还需 Team 所有成员角色、暂停/归档、运行/活动及跨 workspace 引用逐路径闭环。 |
| R03 Agent 默认负责人、公开对话和执行调用者权限 | partial | 同左 | 公开 Agent 可对话但不继承 owner 数据/工具权限有针对性证据；无通用 Agent→Agent delegation 是当前授权边界候选，需双方源码/用户语义签核，不计 `intentional-difference` 直到签核；公开 Agent chat/task/scene/tool 组合还未作为一个矩阵完整验收。 |
| R04 Scene 定义引用、调用者授权、运行历史与撤权 | partial | 同左；`run_browser_acceptance.py` 的 offline/online mode | Project 页面离线 queued 与独立在线 fixture 完成回传已各 **31 checks、errors=[]**；全后端 **1783/1783**。在线路径使用确定性临时 CLI fixture，不等同真实 DSh/Codex；真实 CLI 的 Project→Scene 端到端回传和资源撤权浏览器行为仍需 T19。 |
| R05 Project 默认 MemorySpace 与 Agent→MemorySpace mount | partial | 同左 | 项目记忆进入 Project→Scene 的聚焦 MySQL **115/115** 且 T08 **1783/1783** 通过；空间 CRUD、Agent mount 的 caller 组合、删除/更新/在途撤权尚需按叶项分解核验。 |
| R06 Agent→RSI Memory mount | partial | 同左 | Project→RSI Memory 目前没有消费者，不实现 generic mount；这是待确认的 typed relation difference，不能只凭缺少实现标 intentional。Agent mount 的 promoted/active、调用者权限、隔离和迟到 provider reply 测试需归档成独立叶项，删除/更新并发仍待审。 |
| R07 Project/Agent→KnowledgeSource mount | partial | 同左；browser flow `project-knowledge-source-live-mount-and-unmount` | MySQL mount/context/revoke 有专测；完整浏览器已实际挂载/卸载公开索引 source、检查 live reference 与 secret/path redaction（此前 28 checks 基线）。最新全栈又通过 **1783/1783**，但浏览器流程尚未覆盖 mounted source 真正进入 prompt 后在线撤权/停止输出，继续 partial。 |
| R08 Agent→Tool/Skill mount | partial | 同左；browser check `agent-public-skill-picker-safe-catalog-and-binding` | **已验证**：跨用户公开 active skill 可安全选择/绑定；disabled skill 不显示；目录无权限/config/content/files secret。全后端 **1783/1783**。剩余是 MCP live action、审批漂移、撤权中途副作用及真实 DSh/Codex tool 调用矩阵，不是 picker 缺口。 |
| R09 ProjectResource（repo/local directory） | partial | 同左 | 测试覆盖 repository context、public redaction、local path 不入 Agent prompt、资源移除和 queued/running cancellation；仍需明确来源变更和撤权时在途 remote executor 的 fresh snapshot/cancel 是否逐分支被证明，以及真实 CLI 端到端覆盖。访客隐藏仓库/本机路径是显式安全边界。 |

**仍未闭环叶项**：R01–R09 是资源关系范围的稳定 ID，不是 Mutica 全功能分母；每项仍要继续拆成 source/target/action/caller/state/revoke/runtime/browser 叶项。Project→Scene 的 fixture 在线回传已通过，但真实 CLI 仍未覆盖；KnowledgeSource mount 页面有完整挂载/卸载路径，但在线内容撤权停止输出待测；ProjectResource in-flight source mutation、MemorySpace/RSI update/delete/isolate/inflight caller matrix 待逐项合并证据。自动化/渠道有独立 T18 状态账本，不能由资源关系测试代替。T18 仍须按 AC-1 全叶项及 AC-2~8 终验后关闭。

## 2026-11-19 · T18 KnowledgeSource → Agent live mount 首轮执行接入

- **运行检索**：Agent 只读取显式挂载、enabled 且 indexed 的来源。跨拥有者只能读取公开 source 的已索引 document chunks；连接 URL、配置、文件路径和所有者标识不进入 prompt。检索按当前 query 匹配，最多注入 4 段。
- **撤权围栏**：执行快照记录 target Agent、KnowledgeSource、index generation 与摘录指纹；provider 边界复核目标仍拥有挂载、调用者仍是来源拥有者或来源仍公开、来源仍启用且 indexed、索引代际未变。撤公开、卸载、禁用、重建或删除会触发 `ExecutionCancelled`，不发布迟到结果。
- **RED→GREEN**：新增 MySQL HTTP/context 用例先因 prompt 为空失败，接入检索后通过；撤公开的快照断言验证契约为抛出 `ExecutionCancelled`，不是返回错误字符串。
- **验证**：`tests.test_knowledge_source_mounts` 5/5；`tests.test_agent_execution_context` 45/45；全程 disposable MySQL。语法检查通过。
- **未闭环**：Project mount 仍未消费于项目任务/场景执行上下文；前端 source catalog、公开切换和挂载/卸载控制仍未实现。T18、T19 保持未完成。

## 2026-11-19 · T18 Project + Agent 知识挂载闭环增量

- **Project runtime**：`_project_context` 现在从 ProjectKnowledgeSourceMount 解析已启用且 indexed 的资料片段；项目聊天与任务执行复用该 prompt builder。其既有 `chat_project_context` 快照包含最终上下文指纹；撤公开、卸载、禁用、重建导致内容消失或变化时，发布边界停止旧结果。
- **发现与管理 UI**：新增 `/api/knowledge-source-catalog`，只列调用者自己的来源与公开 indexed 来源；公开来源字段隐藏 owner/agent/URL/config/path/test data。知识源表可切换仅自己/公开；Agent 记忆和项目记忆页各添加挂载、状态、卸载入口；资料目录使用 `limit/offset` 加载更多，不会静默截断 100 条后的来源。Project 挂载管理仍严格限制项目 owner；管理员的旧项目资料权限不扩展为挂载权限。
- **RED→GREEN / 验证**：项目执行快照新用例先因上下文未含片段失败，接入后验证撤权会抛 `ExecutionCancelled`。Disposable MySQL 挂载 API/context + `test_project_resources` 21/21；Agent execution context 45/45。前端全量首轮发现两个按钮同名；修复后 selector 分页和权限入口受影响测试 **26/26**，最终全量前端 **55 files / 514 tests passed**。最新 typecheck、lint、production build 均通过。
- **剩余**：场景节点执行的项目挂载上下文需另行覆盖；其它资源类型关系仍属 T18。当前完整后端 MySQL 回归正在运行，完成后要补新的知识源专用浏览器流程，再执行 T19 总验收。
- **本次补验**：最终完整前端复测 **55/55 files、514/514 tests**；`npm run typecheck`、`npm run lint`、`npm run build` 退出码均为 0。修改后隔离 MySQL 浏览器验收脚本原流程通过 27 checks，但该运行发生在新增知识源专用浏览器步骤之前；新增步骤还未执行。

## 2026-11-19 · 前端全量回归复验

- 当前工作区 `frontend` 全量 Vitest：**54 个测试文件、510 项通过**（202.46s）；`npm run typecheck` 退出码 0；`npm run build` 退出码 0，Vite 生产构建完成。
- 该复验只覆盖前端单元/组件测试、类型和打包；不代表浏览器流程已通过。浏览器验收脚本确认使用独立随机 `af_test_*` MySQL schema，但与当前后端全量 MySQL 回归串行执行，以免并发数据库/负载影响结果。
- lint 复核发现并清理 1 个错误（ChannelConfig 初始值被无条件覆盖）和 5 个未使用 import/变量；随后 `npm run lint` 无告警通过，`task-priority-contract.test.tsx` **4/4** 通过，`npm run build` 再次通过。全量 510 项运行与纯测试 mock 签名的最后修正前后无业务行为差异。

## 2026-11-19 · 后端全量与隔离浏览器复验

- 后端命令：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest discover -s tests -v`；runner 退出码 **0**，`Ran 1751 tests in 3370.296s`、`OK`。runner 按 PID 随机创建并删除 `af_test_*` schema；结束后确认 runner PID/schema 均不存在，未访问业务 schema。
- 浏览器命令：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py`；退出码 **0**，isolated Chromium 报告 `passed=true`、**27 项 checks**、`errors=[]`、25 张截图；脚本退出后其 uvicorn/Vite/Playwright 进程停止，PID 前缀对应的 disposable schema 不存在。流程覆盖登录、团队、项目任务分页与详情、七态、父任务/执行日志、评论、表格/分组/泳道、保存视图、Agent 工作分页、场景、对话标题和窄屏场景卡片等。
- 该证据关闭 T08 当前代码回归门，但不关闭 T09/T14/T15/T18 的功能差异，也不代替真实 DSh/Codex、迁移部署和 T19 差异矩阵验收。

## 2026-11-19 · KnowledgeSource 挂载合并后的全量验收复核

- 后端全量 MySQL 回归使用 disposable schema：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest discover -s tests -v`，退出码 **0**，`Ran 1760 tests in 3507.934s`、`OK`；日志无失败/错误摘要。KnowledgeSource 挂载 API/context/snapshot 测试包含在该全量集合内并全部通过。
- 全量回归后按顺序运行 `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py`，退出码 **0**，Chromium 报告 `passed=true`、**28 项 checks**、`errors=[]`。新增 `project-knowledge-source-live-mount-and-unmount` 实际进入项目记忆页，挂载公开索引源、确认 live-reference 状态、确认 DOM 不含私有来源 secret/path，再卸载并确认空状态。
- 本轮 E2E 的 25 张既有截图均生成；脚本完成后未留下其 acceptance runner 进程。工作区常驻的 Vite/uvicorn PID `1078`/`3062` 已运行超过六小时，属于本机原有服务，本轮未重启或终止它们。全量 MySQL runner 子进程已退出，其 PID 对应的 disposable schema 已清理，未触碰业务 schema。验收完成后 MySQL 仍列出 3 个其他 PID 前缀的 `af_test_*` schema；没有足够证据将它们归属本轮，因此未删除。
- 前端同一当前工作区的最近全量回归为 **55 个文件 / 514 项通过**，`npm run typecheck`、`npm run lint`、`npm run build` 均退出码 0（详见上方 Project + Agent 知识挂载记录）。
- 该轮只刷新 T08 的当前代码验收证据；T09、T14、T15、T18 尚有实现/差异矩阵未关闭，T19 尚未执行。因此全量套件绿色不表示 Mutica 全功能 parity 已完成。

## 2026-11-19 · T18 项目会话触发场景继承项目知识上下文

- **根因**：项目聊天通过 `source_message_id` 调用场景，但 `execute_scene` 只持久化场景输入；它没有从来源消息所属会话恢复 project/workspace。场景节点因此创建在默认 workspace 且 `project_id=NULL`，`chat_service._project_context` 看不到项目挂载知识源。
- **实现**：migration 126 为 `SceneRun` 增加 `project_id` 和 `workspace_id`，并从已有 source message → conversation 回填。新调用只从 caller-owned 来源会话继承上下文，显式项目还要通过 `can_read_project`；运行时重新验证 workspace membership。场景节点的内部会话将这两个 scope 持久化，恢复执行也使用同一组 ID。公开场景不能借执行者 Agent 身份读取其无权访问的私有项目。
- **撤权**：场景节点通过既有 `_project_context` 解析 KnowledgeSource mount，并用 `chat_project_context` 指纹复核；在 provider 执行中卸载挂载后，节点与 SceneRun 收敛为 cancelled，迟到模型文本不会进入输出。
- **RED→GREEN / 验证**：新增的项目聊天触发场景测试先因节点 conversation `project_id=None` 失败；实现后验证场景 prompt 含项目挂载片段、没有 connector secret/path、节点复用源 workspace、运行持久保存 scope、在途卸载丢弃迟到输出。跨权限用例验证公开场景不能读取 Bob 无权查看的 Alice 私有项目。migration 126 从 legacy source message 回填和重复运行均通过。`SceneChatContextTests` + `TestMigrations` disposable MySQL **85/85**；`py_compile`、`git diff --check` 通过。
- **未覆盖**：此项针对项目聊天来源明确。HTTP/自动化等无 project conversation 的调用不会自动猜项目；只能由显式授权路径提供项目 ID。其它 resource classes 和完整 T18/T19 矩阵仍未关闭。

## 2026-11-19 · T15 Team/Squad 跨工作区派发隔离

- 审计发现 `/api/teams/{ref}/assign` 与兼容 `/api/squads/{ref}/assign` 接受 task ID 后未把所选 workspace 传入派发服务；Team 成员可用默认 workspace 修改其另一 workspace 的任务并触发 leader 子任务。RED 请求实际返回 200 且产生子任务。
- 路由现在解析并验证调用者 workspace，要求任务在该 workspace 中且通过任务 `_visible` ACL；Team/Squad service 的主任务和去重子任务查询也带 workspace 条件。任务创建/更新/批量/自动化内部调用传入已知 workspace。
- Team 与 Squad 综合隔离 MySQL 组 61/61 通过。额外旧 Squad HTTP 回归使用真实稳定 Team→Squad identity link，独立运行 1/1 通过；第一次运行暴露测试夹具没建映射的问题，修正夹具后重跑通过。`git diff --check` 和 Python 语法检查仍待最终收尾执行。

## 2026-11-20 · T18 场景运行历史按工作区隔离

- **发现**：`GET /api/orchestration/{scene_id}/runs` 只过滤 `caller_id`，没有按所选 workspace 筛选。用户失去 workspace membership 后，仍可通过自己拥有或公开的场景读到该 workspace 下旧运行的 input、output 和 node transcript。
- **RED→GREEN**：扩展公开场景分页回归，创建含敏感节点输出的运行、模拟 Alice 被移出其 workspace；旧接口把运行计入结果，断言 3 != 2 失败。接口现在解析并验证所选 workspace，按 caller 和 `SceneRun.workspace_id` 同时过滤。修改后回归通过，敏感字符串不出现在响应中。
- **验证**：`tests.test_orchestration_executor_chat_context` disposable MySQL **32/32 passed**。另有当前代码全后端回归启动后发现测试进程已加载旧路由版本，故在 12 分钟时中断并确认 runner 清除了其 `af_test_*` schema；该中断跑次不计入通过证据，最终全后端回归待代码差异收敛后重跑。

## 2026-11-20 · T14 收口与 50k 性能证据复核

- 复核历史记录发现 T14 的 COUNT 与 50k 观察早已完成并记录于本文件，但任务表仍把“COUNT 待测”列为阻塞；这是状态维护遗漏。当前 T14 核心范围（标签、类型化属性、保存视图、分页筛选/排序/分组/facets、七态看板、表格与父子任务交互）均有实现和回归证据。
- 当前代码任务 UI/元数据/ACL/优先级专项 disposable MySQL **44/44 passed**。Team/Project 中途撤权既有回归 **40/40**；50k ACL 基准中默认 COUNT 约 18.9ms，默认排序页使用 `(updated_at,id)` 且无 filesort、50 条低可见率页约扫描 4,511 个索引项；这些是合成负载观察，不设为生产 SLO。
- 当前隔离 Chromium 浏览器验收退出码 0，报告 `passed=true`、**28 checks**、`errors=[]`，覆盖任务分页/筛选、状态泳道拖放、表格与列配置、父子任务懒加载、排序、五档优先级、任务详情和项目任务。
- 因核心任务面向的功能与边界均已实现并验证，将 T14 由 `in_progress` 收口为 `done`。跨 workspace 成员资格与其它实体引用仍在 T15/T18/T19 审计，不混入 T14，也不声称全局 ACL 已完全审完。

## 2026-11-20 · T08 全后端 MySQL 回归唯一失败修复

- **全量执行**：当前代码 disposable MySQL 回归运行 `1766` 个测试，运行 `3328.674s`；其中 `1765` 个通过、1 个失败。唯一失败是旧 Squad 兼容派发在无权用户且 `task_id=1` 不存在时先返回 404，旧契约预期优先拒绝团队管理权限（403）。
- **修复**：`POST /api/squads/{ref}/assign` 现在先解析映射团队并检查 owner/admin 权限，再校验所选 workspace 中任务的可见性。不会放松 `_visible` 或跨 workspace 限制；只修正旧接口的授权/资源校验顺序。
- **复验**：真实 MySQL disposable schema 下 `test_squad_authz.py` **12/12** 通过（含新增顺序回归断言），`test_workspace_cross_route_scope.py` **5/5** 通过。补丁后完整后端套件退出码 **0**：`Ran 1767 tests in 3342.204s`、`OK`。runner 已退出且 `af_test_1292833_*` schema 已清理。T08 仍需刷新前端全量和浏览器验收，不代表 parity 全部完成。
- **环境**：全量和聚焦验证由 `run_backend_mysql_tests.py` 使用随机 disposable MySQL schema，runner 完成后清理；未写入业务 schema。


## 2026-11-20 · T18 独立场景项目上下文契约复核

- 复核 `POST /api/orchestration/{id}/invoke` 与 `execute_scene`：请求可显式传 `project_id`；调用者必须当前有项目读取权限，workspace 由已验证的请求 workspace 提供；SceneRun 持久化 project/workspace，节点 Conversation 使用同一上下文。不会从 Agent owner 或公开场景 owner 继承项目。
- `SceneChatContextTests.test_http_scene_invocation_accepts_only_authorized_explicit_project_context` 已覆盖成功调用及公开场景无权借用他人私有项目时拒绝、且不创建 SceneRun；项目聊天触发另有挂载注入、实时撤权和迟到结果丢弃测试。此入口属于已实现且已有测试的行为，不作为当前挂载缺口。
- 本轮继续审计关系时没有添加通用跨类型挂载，因为 Mutica 的项目资源、Agent 技能绑定与 AgentFlow Memory/Knowledge mount 语义不同；任何额外关系必须有源代码契约和逐类型授权/撤权矩阵支撑。


## 2026-11-20 · T08 当前代码全量 MySQL 与浏览器验收

- **后端**：修复 Squad 兼容派发的授权/资源检查顺序并新增回归后，完整后端 MySQL disposable suite 退出码 **0**，`Ran 1767 tests in 3342.204s`、`OK`。包含新增的未授权派发优先返回 403 断言。runner 已退出，本次 `af_test_1292833_*` schema 已清理。
- **前端**：`npm test -- --run && npm run typecheck && npm run lint && npm run build` 全部通过，production build 成功。
- **浏览器**：第一次尝试因 `networkidle` 后登录标题等待超时；Vite 开发服务器存在持续网络活动，DOM 实际随后可正常呈现。验收导航改为 `domcontentloaded`，仍显式等待登录标题；重跑隔离浏览器 acceptance 退出码 **0**，`passed=true`、**28 checks**、`errors=[]`，包含项目公开知识源挂载/脱载及任务、团队、场景等流程。
- **清理**：浏览器 runner 与其独立 uvicorn 已退出；本次临时 MySQL schema 已删除。只剩原先存在的三个其它 `af_test_*` schema，未触碰。
- **状态**：T08 当前代码 MySQL/前端/浏览器门已过；这不表示整体 parity 完成。T15 尚需全实体 workspace ACL/成员生命周期矩阵，T18 尚有逐资源关系覆盖，T19 的全差异汇总、真实 DSh/Codex 和部署复核仍待开展。

## 2026-11-20 · T18 自动化投递记录 workspace 隔离

- **发现**：运行历史已按所选 workspace 过滤，但投递账本此前只按 automation ID 过滤。跨 workspace 的 API 调用、拒绝记录或错误文案因此可能泄露给同一自动化的其他协作者；重放接口也未确认源 delivery 的 workspace。
- **实现**：migration 127 为 `AutomationDelivery` 增加 workspace_id 和索引/外键。历史投递按关联 `AutomationRun.workspace_id` 回填；没有关联 run 的旧投递落入默认 workspace 1，与 webhook 触发目前创建运行的默认 workspace 口径一致。API trigger 记录已认证调用者 workspace，外部 webhook 无登录 workspace 身份，继续使用 workspace 1。delivery 查询校验当前成员并过滤选定 workspace；重放在查找原 delivery 时也限定 actor workspace，新重放记录和 run 保持该 workspace。
- **RED→GREEN / 验证**：新增 MySQL HTTP 回归在同一 automation 下从两个 workspace 投递不同内容，验证各自历史不泄漏，且不能跨 workspace 重放另一侧 delivery；新增 migration 回归验证旧记录按 run 回填并且迁移重复运行幂等。`test_automations_v2` + `test_migrations` disposable MySQL **99/99 passed**（168.746s）；新增 workspace 历史与 migration 定向复验 **4/4 passed**；`py_compile` 与 scoped `git diff --check` 通过。
- **边界**：外部 webhook 没有可验证的 workspace 身份，所以保持现有 `AutomationRun.workspace_id=1` 默认归属；要支持按 automation 配置 webhook workspace，需要为 automation 添加明确归属并审核其迁移、创建权限与入口契约，不能从 token 请求体猜测。最近完整后端套件通过发生在本轮代码变更之前；T08 的全量后端门需在 T15/T18 差异收敛后重跑。


## 2026-11-20 · T15 工作区成员生命周期与当前门禁刷新

- **成员 API**：新增候选用户目录、PATCH 成员角色、DELETE 成员、POST 自行退出；owner/admin 可添加管理，admin 不能更改 owner，只有 owner 可授予/撤销 owner；最后一位 owner 不能降级、移除或退出。成员变化先锁 Workspace 行，再检查最新 owner 数，避免并发移除两个 owner 后工作区失去拥有者。移除成员只撤销该 workspace 的成员资格，保留历史任务/会话且不影响其其它 workspace 成员资格。
- **页面交互**：工作区选择器打开成员管理对话框；owner/admin 可从服务端候选列表选择既有用户、调整角色和移除成员；成员可自行退出。UI 的可操作状态与服务端规则一致，后端仍为最终授权点。
- **验证**：`tests.test_workspaces_api tests.test_workspace_cross_route_scope` disposable MySQL **17/17**；workspace member dialog + sidebar Vitest **38/38**；完整前端 Vitest **56 文件 / 518 项**；`npm run typecheck`、`npm run lint`、`npm run build`、Python `py_compile`、scoped `git diff --check` 通过。隔离 Chromium 真实登录流程 **29 checks、errors=[]**，其中成员新增、member→admin→member、移除走真实 UI。第一次 UI flow 因测试以姓名文本定位到姓名和 user_id 两个节点而失败；改按唯一角色选择器定位后整条流程通过。
- **当前后端门**：完整 disposable MySQL suite 本轮已启动并进入 `unittest discover -s tests -q`；最后一次进程核对时 runner PID 1790848 仍运行，结果待该同一运行结束后记录。不可把历史 1767/1767 或定向 17/17 替代当前代码全量结果。浏览器 runner 已退出且临时 schema 清理。
- **workspace 边界复核**：当前 workspace 明确承载任务、对话、审批与运行/投递账本。Project、Agent、Team、知识源等仍依其 owner/public/项目成员授权，不因同一用户进入另一 workspace 就推断这些全局实体应自动消失；OrchestrationInstance 定义本身也没有 workspace_id，场景调用运行记录按 caller/workspace 隔离。不能仅凭实体缺少 workspace_id 推断越权；未来若要把这些实体改成 workspace-owned，需要单独设计归属、公开挂载和撤权迁移。
- **范围状态**：成员生命周期这个具体子项已实现与验证；T15 的其它实体/引用 ACL 和规模复测仍未关闭。T18 剩余资源类型关系与运行时矩阵、T19 汇总终验仍待处理。


## 2026-11-20 · T18 Project → Scene 引用权限和实时撤权

- **根因**：Project API 的 create/update 直接写入任意 `orchestration_id`，没有像 `agent_id` 一样复核引用资源权限；Project serializer 也不检查 Scene 当前是否仍对 viewer 可见。用户可给 Project 关联其他人的私有场景，已关联的公开场景撤回公开后仍持续返回其 ID。
- **修复**：项目创建/更新现在只接受本人拥有、当前公开或管理员可见的 Scene；不可见/无效 ID 统一 404。项目详情/列表序列化每次重新检查场景可见性，已撤权场景即时以 `orchestration_id: null` 返回；owner 可清空旧引用。这里只落安全引用，未新增项目页场景执行入口。
- **RED→GREEN / 验证**：新增 `test_project_scene_reference_requires_owner_or_current_public_visibility`，实现前稳定复现私有场景关联返回 200（预期 404）；实现后通过。`test_project_planning` + `test_orchestration_executor_chat_context` disposable MySQL **38/38**；Project members/resources/memory documents/planning disposable MySQL **27/27**。全量前端 **56 文件 / 518 项**、typecheck/lint/build 与隔离 Chromium 29 checks 在该补丁前通过；本补丁为纯后端，已执行 `py_compile`/`git diff --check`（详细最终结果待本轮结束复核）。
- **边界**：场景定义继续按 owner/public 管理，SceneRun 按调用者与 workspace 隔离。项目目前仅保存可见场景引用并在 Agent 页显示；没有直接从 Project 调用 Scene 的界面/运行契约，所以不新增隐式自动执行。
- **全量回归**：修复后完整后端 disposable MySQL runner（2026-11-20 r2）最终 `Ran 1783 tests in 3410.687s`、`OK`，1783 项全通过；日志 `/tmp/agentflow-backend-full-20261120-r2.log`。

## 2026-11-20 · T18 Project → Scene 显式运行与浏览器闭环

- **页面能力**：项目拥有者/管理员可从当前本人或公开场景目录关联、解除场景；项目 owner/member 在可运行权限内提交 JSON 输入并显式启动。结果和最近运行记录按现有 caller + workspace 的 `/runs` 读取范围展示，页面提示不继承 Agent 或场景 owner 权限；公开项目只读访客不能运行。
- **后端边界**：`POST /api/projects/{id}/invoke-scene` 复核项目 `can_use_project`、当前 Scene 可见性、有效 workspace 成员和对象型 JSON 输入；执行身份是当前用户，SceneRun 记录 project/workspace 与 `trigger_source=project`。公开 Scene 被撤权后成员不能继续调用。
- **验证**：`test_project_planning` + `test_orchestration_executor_chat_context` disposable MySQL **39/39**；全前端 Vitest **56 文件 / 519 项**、typecheck、全量 lint、production build、Python `py_compile`、browser-flow `node --check` 和 scoped `git diff --check` 通过。完整隔离 MySQL + Chromium `run_browser_acceptance.py` 离线模式实际走通 Project→Scene 关联、输入、启动、queued run 和最近记录，输出 `passed=true`、`errors=[]`、**31 checks**；另在隔离 online MySQL schema 使用临时 CLI fixture 完成执行并断言结果文本返回项目页及运行历史，输出 `passed=true`、`errors=[]`、**31 checks**。两种模式均验收安全公开技能目录（不泄漏配置 secret、排除 disabled 项并允许绑定）。截图 `/tmp/agentflow-browser-project-scene.png`、`/tmp/agentflow-browser-project-scene-online.png`、`/tmp/agentflow-browser-agent-skills.png`。
- **测试隔离复盘**：第一次浏览器尝试让场景 Agent 走到开发机已配置的 DSh CLI，调用因上游额度不足失败；没有得到运行结果。后续浏览器夹具显式写入过期私有 DSh registry，并设置不存在的临时 CLI 路径，确保场景只验证持久排队而绝不再调用外部模型。该次执行仅使用随机 disposable schema；runner 退出时删除。安全夹具下的复跑通过。
- **仍未完成**：浏览器离线排队与在线 fixture 完成回传现均已通过；真实 DSh/Codex CLI 上的 Project→Scene 在线回传不由临时 fixture 代替，T19 终验仍待关闭。

## 2026-11-20 · T18 Agent 工具/技能安全目录与挂载权限

- **根因与边界**：Agent 目标仍必须由调用者拥有或为管理员；来源工具应与运行时 `tool_access_filter` 一致，允许本人、当前公开及所属 Team 的 active 工具。既有 `/api/tools` 管理接口含敏感配置，不能用来发现他人可访问的资源。
- **实现**：新增 `GET /api/tools/catalog`，只返回 `id/name/type/description`，仅列 active 且当前调用者可用的资源；Agent 编辑器改用该目录。绑定接口现在也按调用者当前 ACL 检查来源，并拒绝 disabled 工具；旧 disabled/revoked 关系可清理，但以不可用占位隐藏来源详情。目标 Agent 仍保持 owner/admin 边界。
- **RED→GREEN / 验证**：目录敏感字段泄漏、私有资源发现、公开/Team 资源无法绑定及 disabled 资源仍可绑定均有测试。先复现 disabled bind 返回 200；修复后 `TestAgentToolBinding` disposable MySQL **8/8**。目录、技能文件、公开 Agent 对话工具组合隔离 MySQL **61/61**；前端全量 Vitest **56 文件 / 520 项**、typecheck、lint、production build 已通过。
- **剩余**：这只闭合 Tool/Skill 关系，不代表 T18 的其它实体挂载类别和全面授权/撤权矩阵已经完成。

## 2026-11-20 · T18 Project MemorySpace 进入对话与场景执行上下文

- **根因**：项目上下文原来纳入了项目元数据、资源和挂载知识源，却漏掉项目自有 MemorySpace 的条目与索引文档片段，导致 Project→Scene 执行提示没有项目记忆。
- **实现**：`_project_context` 现在按项目 owner 读取其 MemorySpace 的相关 entry 与 indexed document chunks，并按 caller 的项目可用权限及 MemorySpace 可见性过滤；输出只包含安全文本元数据，不含本机文件路径/配置。上下文 hash 与执行前 fresh-context 重验涵盖该内容，因此更新或撤权会使旧执行上下文失效。
- **RED→GREEN / 验证**：场景提示缺少 entry 与文档片段的测试、公开项目不应暴露私有记忆而可读取公开记忆的权限测试，均在实现前失败、后通过。Project/Agent 执行上下文、知识挂载、场景上下文及 executor claims 聚焦组 disposable MySQL **115/115**。
- **T08**：此前全量 disposable MySQL r1 **1780 项 / 1 失败**，失败为上述项目记忆缺失；已修复。修复后全量重跑 session **48969**，runner PID **2302457**，日志 `/tmp/agentflow-backend-full-20261120-r2.log`，当前仍在执行；不能用聚焦组代替全量结果。


### ISS-06 自定义任务状态的实施依赖与兼容规则

以下按 Mutica 固定 revision 审计后得出的规则仍约束实施；已完成的部分见下一条进度记录：

1. **存储/目录**：新增 workspace-owned MySQL status catalog，workspace 创建时原子 seed 七个 built-in key；新增 status key/category/name/description/color/icon/system/position/archive 字段。list 对当前 workspace member 可读，owner/admin 可 create/update/reorder/archive；system row 不能改/归档；key/category immutable；archive 仅在没有任务引用时允许，创建/分配/归档须使用同一 workspace 级锁，避免 archive 计数后并发写入。
2. **当前 Mutica 语义**：七个 built-in key 映射四类：`backlog/todo→unstarted`、`in_progress/in_review/blocked→started`、`done→done`、`cancelled→closed`。自定义 `unstarted/started` 保持自己的 key 和普通状态行为；自定义 `done/closed` 仅投影到终态 `done/cancelled`，不得获得 built-in `in_review` 人工审批、`blocked` 停派、`backlog` 暂存等特权。不要照抄早期 migration 332 的七类别模型；head 的 category consolidation migration 469/491/492 与 `issuestatus.go::customBehavior` 是当前事实。
3. **AgentFlow 兼容面**：保留原七个内置状态键和现有七态板列；配置目录额外列自定义状态并按 category 显示/筛选/排序。保留 `needs_triage/triaged` 作为独立受理门禁；不得因一个自定义 `unstarted` 自动绕过 triage，也不得默认切换已有任务状态或改变旧任务位置。
4. **行为迁移**：逐项替换任务状态硬编码而非全局字符串替换，至少覆盖 `collab_service.py`（transition、失败通知归档、queued/running cancel、review handoff、dispatch、retry、子任务 barrier）、`executor_queue.py`（claim/start/recovery）、`automation_executor.py`（aggregate/finalize）、`team_service.py`、`team_agent_actions.py`、`agent_chat_tools.py` 与 `tasks_api.py`（bulk/create/assignment/comment/status/move/list/group/facet）。ChatRun/Message/SceneRun/AutomationRun 等其自身 status enum 保持独立，不能被 WorkItem status helper 改写。
5. **生命周期和并发验证**：MySQL 覆盖四类语义×正常/终态/恢复、run queued/running 与状态变更并发、父子阶段/批量闭栏、成员撤权、catalog archive 与 issue assignment race、旧 workspace 数据 seed/idempotency；确保失败关闭且旧七态行为完全不变。
6. **UI/实际运行**：settings/workspace admin 管理入口、普通成员只读、七个内置列仍可见、自定义状态在所属 category 的额外 lane、看板/表格/泳道和保存视图往返、archive in-use 错误反馈；Chromium 操作一次完整设置→创建任务→过滤/拖动→Agent 派发→终态→重启恢复流程。若 table group/filter 仍受 Mutica upstream 限制，明确复制其边界并留 pinned 源码证据。

**验收门**：先实现状态解析/行为 helper 和消费点迁移，再增加 status catalog 与 UI，最后跑全 MySQL、前端和真实运行时回归。若无 workspace 状态目录而让 task.status 接受任意字符串，会导致跨 workspace key 冲突/显示与生命周期猜测，不能作为实现。

## 2026-11-20 · ISS-06 自定义状态目录第一轮实现

- **实现**：migration `128_task_status_catalog` 为现有 workspace 幂等创建七个系统状态并拓宽 task status 列；新建 workspace 初始化相同目录。新增 workspace-scoped catalog API，成员可读，owner/admin 可新增、改名改色、排序、归档；系统状态固定，状态 key/category 不可改，仍被任务引用的状态不可归档。状态 key 可显式指定，也可按 Mutica 规则从名称派生；纯中文名称按 lifecycle + ordinal 派生。创建与归档共用 workspace 行锁。颜色格式、受限 icon 枚举和 256 字符说明长度对齐 Mutica API。任务创建、列表筛选、分组/facets、批量/单条状态更新校验目录；任务板和详情加载动态目录，新增状态管理页。
- **生命周期首轮接入**：自定义 `done/closed` 状态保留自身 key，投影到既有 `done/cancelled` 生命周期；已接状态转换证据/队列取消、子任务阶段计数/屏障事件/父任务唤醒、团队 leader-task 去重、团队 Agent 终态写入抑制、自动化关联任务恢复。不把自定义 started 状态提升为 `in_review/blocked/backlog` 特殊行为。新增父任务屏障专项先复现自定义终态未唤醒，再修正 frontier 计数与状态事件投影。
- **验证证据**：disposable MySQL 状态目录 + migration 128 + `TestWorkItem` + `test_child_completion_wakeup` **42/42** 通过；按名称派生 key 后，状态目录与父子屏障 **22/22** 通过；更新状态颜色/icon/说明契约及 migration **9/9** 通过。前端 `board-variants` + `task-detail-actions` **90/90**、新状态设置页 **2/2**、`npm run typecheck` 通过；Python `py_compile` 与 scoped `git diff --check` 通过。
- **当前限制**：还需验证目录归档与任务创建竞争、四 lifecycle 的任务/运行/恢复矩阵和所有状态写入口；新增 UI 尚未经过完整 Chromium 工作流，真实 runtime 在线派发/重启也未覆盖。因此 ISS-06 仍为 partial，不计作完成叶项。

## 2026-11-20 · T08 全量回归与浏览器双路径终态

- **全后端 MySQL**：修复 Project MemorySpace 上下文缺口及 active Tool 绑定门禁后，disposable MySQL 全量 `Ran 1783 tests in 3410.687s`、`OK`，日志 `/tmp/agentflow-backend-full-20261120-r2.log`。
- **离线浏览器**：`run_browser_acceptance.py` 的离线模式 Chromium `passed=true`、31 checks、`errors=[]`；含 Project→Scene 排队、公开技能 safe catalog/bind 和 disabled 技能不可选。
- **在线浏览器**：另一个 disposable MySQL schema + 临时 CLI fixture 下 `passed=true`、31 checks、`errors=[]`；Project→Scene 执行完成，页面呈现 `PROJECT_SCENE_ONLINE_RESULT` 并写入最近运行历史。截图 `/tmp/agentflow-browser-project-scene-online.png`。不调用开发者本机 DSh。
- **状态**：T08 done。整个 Mutica parity 计划仍有 T09/T15/T18 与 T19 最终终验未关闭；不可将 T08 的全量绿色等同于整个产品全功能完成。

## 2026-11-20 · T18 终态任务评论续跑与 Mutica 对齐

- **Mutica 源码契约**：`comment.go::routeAssigneeFallback` 明确任务评论的负责人回落允许任何任务状态，包括已完成；团队成员 Agent 留言也会尝试唤醒所分配小队的领导者。AgentFlow 此前只在 `todo/in_progress/in_review` 路由负责人评论，并且本地 worker、远程 claim、执行心跳和结果发布都会把终态任务的评论 run 当作失效运行取消。
- **实现**：评论负责人回落现在只要求任务已受理并有可调用负责人，不再限制任务状态。新增 `task_run_status_allows_execution`：只有持久化评论触发 run（评论、回复、@Agent、领导者续接及其输入重放）可在终态任务执行；普通派发和重试仍须 `todo/in_progress`。本地 worker、心跳、终态提交及远程 executor claim 共用此判定；任务保持原状态。团队成员 Agent 在终态任务的留言同样能持久唤醒 leader，继续受团队活跃、成员、调用权限及不自唤醒约束。
- **RED→GREEN / 验证**：新增已完成任务评论预览/排队、done/cancelled/blocked 状态准入策略、本地终态任务评论 run 执行并保留 done 状态、终态任务 worker 留言唤醒 leader、远程 executor claim 五组回归。评论预览新增用例先失败（目标为空）；改动后 `tests.test_v25_assign_run tests.test_team_activity tests.test_teams` disposable MySQL **125/125**，完整远程 executor claim 模块 **23/23**。完整 T08 的 1783 项证据早于此改动，不代表本增量已纳入全量套件；T19 终验仍需重跑全量。
- **范围**：这关闭了评论触发中“终态任务跟进”的已确认差异；没有因此关闭 T18 全资源/runtime 矩阵，也未将其它任务状态转移视作已完全等价。

## 2026-11-20 · USER-03 workspace 通知偏好首轮实现

- **Mutica 契约**：`notification_preference.go` 提供 workspace+user 范围 GET、PUT replace、PATCH 原子 JSON merge；类别和值固定 allowlist。`notification_listeners.go` 按 assignments/status_changes/comments/mentions/updates/agent_activity 静音未来 inbox 投递，缺省接收；system_notifications 是另一路系统横幅偏好。
- **实现**：migration 130 + `NotificationPreference` 存储；新 API `GET/PUT/PATCH /api/notification-preferences` 校验当前身份和 workspace 成员资格。PATCH 使用 MySQL `JSON_MERGE_PATCH` 配合唯一键 upsert，避免并发标签页丢弃另一类别。任务通知 `notify()` 在创建/合并 inbox 前批量读取该 workspace 的收件人类别设置并过滤静音用户。Inbox 增加七类别设置面板，所有 fetch 自动继承当前 workspace header；逐类别客户端请求使用版本号防止旧响应覆盖较新的本地切换。
- **验证**：新增 preference API/行为测试，覆盖空默认、PUT 替换、PATCH 保留其它项、非法类别/值拒绝、不同用户和 workspace 隔离、静音 assignment 只阻止对应接收者、两个并行 PATCH 同时保留；migration 130 重复执行和 workspace FK/schema。disposable MySQL 测试 **6/6**（含既有收件箱合并/失败通知兼容回归）；Inbox 前端 **10/10**，`npm run typecheck`、Python `py_compile`、scoped `git diff --check` 通过。
- **差异边界**：`system_notifications` 目前可读写但 AgentFlow 未实现浏览器/桌面横幅投递，因此不是已生效的 delivery switch；USER-03 标为 partial。未运行全量后端套件或真实浏览器；这些仍属 T19 终验。

## 2026-11-20 · WSP-03 workspace 资料更新首轮实现

- **Mutica 契约**：GET/PATCH workspace detail；owner/admin 可更新 name、description、context、settings、repos、issue_prefix、avatar_url。Repo 是去重 URL+description 数组；issue prefix 变更会影响任务编号显示，UI 需确认。改名/settings 后 Mutica 会发布 workspace updated 并唤醒关联 daemon。
- **实现**：migration 131 + Workspace context/settings/repos/avatar_url 字段；新增 member-scoped `GET /api/workspaces/{id}` 与 owner/admin `PUT/PATCH`，partial update 不覆盖未提交字段；前缀、repo URL/数组和头像 URL 校验；settings 保留未知键；workspace switcher 增工作区设置入口，表单编辑简介/context/GitHub 选项/repositories/头像 URL/任务前缀并提示前缀显示变化。
- **验证**：disposable MySQL 更新/API 权限/partial preservation/输入校验与 migration **3/3**；`WorkspaceSettingsDialog` 前端 **1/1**，`npm run typecheck` 通过。完整 workspaces suite 与浏览器真实流程仍待执行。
- **差异边界**：尚未实现独立头像上传与已上传对象归属校验；AgentFlow daemon 路径没有 Mutica 的 workspace-updated 广播/成员 daemon wake contract。WSP-03 保持 partial。


## 2026-11-20 · WSP-05 workspace 邮箱邀请首轮实现

- **Mutica 契约**：workspace owner/admin 可按邮箱发送角色为 admin/member 的邀请；管理端列出、撤销 pending 邀请；受邀者跨 workspace 读取、接受或拒绝；邀请 7 天过期，重复 pending 不允许，owner 角色不可邀请。Mutica 另通过 `EmailService` 发实际邮件。
- **实现**：migration 132 为 AppUser 增加管理员维护的唯一 email，并新增 `workspace_invitations` 表，pending email 唯一索引负责并发防重。`POST /api/workspaces/{id}/members` 保留原有直接添加请求形状，新增 `{email, role}` 邀请路径；新增 workspace pending 列表/撤销和 `/api/invitations`、单条 GET、accept/decline routes。只有当前受邀账号的 email 或预先绑定的 user ID 可读取/处理；接受与 membership 入库在同一事务。邀请面板可管理创建、读取、撤销；侧栏与无工作区入口可查看本人邀请，接受后切入对应 workspace。用户管理的创建/编辑表单增加管理员维护邮箱，API 校验格式、唯一性。
- **验证**：新 API 先观察到预期 RED（旧路由把 email 请求当无效 `user_id`），随后 migration 132 1/1、user-store email roundtrip 1/1、invite API 4/4、admin email API 2/2、与既有 workspaces API 组合 22/22，Vitest 管理与收到邀请组件 6/6，typecheck 通过。全 migration module 110 项中 4 项失败于既有 migration 128 fixture（`task_status_catalog.created_at` 无默认值），早于 migration 132；不计通过，T19 重跑时需解决。
- **差异边界**：没有外发邮件，收到邀请者需登录后主动打开邀请列表；尚无 workspace update 的 daemon wake contract。WSP-05 保持 partial。未对业务数据库迁移、未重启服务、未向真实外部联系人发送邀请。

### WSP-05 并发锁顺序复核

- **发现**：并发接受与撤销同一邀请时，接受路径先锁 `workspace_invitations` 再锁 `workspaces`，撤销路径则先锁工作区、再锁邀请。受控竞争稳定复现 MySQL 1213 deadlock。
- **修复**：接受/拒绝路径先读取邀请所属工作区，再按工作区 → 邀请顺序锁定并重新读取记录；撤销路径保持相同顺序。邀请状态检查、成员插入和状态更新仍在同一事务内完成。
- **验证**：新增的接受/撤销并发用例先以真实 MySQL 死锁失败，修复后 `tests.test_workspace_invitations` **6/6** 通过；migration 132、用户存储邮箱 roundtrip、用户邮箱 API、邀请 API 与既有 workspace API 组合 **25/25** 通过，使用 `scripts/run_backend_mysql_tests.py` 创建并销毁 disposable MySQL schema。
- **范围边界**：这只修复邀请生命周期的行锁顺序，不改变无外发邮件、daemon wake 未实现的差异；WSP-05 仍为 partial，T19 全量后端验收仍未执行。

## 2026-11-20 · VIEW-01 Pins / saved views parity 审计

- **Mutica 证据**：router 注册 `/api/pins` 列表/创建/重排/删除、`/api/issue-views` CRUD 和 `/api/issue-view-preferences` 读写。`pin.go` 允许 issue/project/view 三类资源，并按 workspace+user 隔离排序；`issue_view.go` 支持 workspace/my/project scope、private/workspace visibility、owner/admin 对共享视图的管理、expected revision 防止陈旧更新；`issue_view_preference.go` 为每个用户/视图栏 scope 持久化 hidden/order 布局偏好。Mutica `issue_view_test.go`、`issue_view_preference_test.go` 和 `handler_test.go` 有相应行为测试。
- **AgentFlow 证据**：`TaskSavedView` 与 `/api/tasks/views` 仅有按 owner 私有的任务过滤视图 CRUD；筛选白名单、类型、标签/属性权限有校验，前端 `BoardFilters.tsx` 支持筛选视图应用、保存、更新和删除，含列/分组字段。`tests.test_task_saved_views` 和 `tests.test_task_metadata` 共 **25/25** disposable MySQL 通过。
- **对齐结论**：VIEW-01 从 `unassessed` 改为 `partial`。缺口是 workspace/project 视图 scope 与共享、revision 并发契约、per-user view-bar hidden/order prefs、通用 issue/project/view pins（含重排与视图联动清理）。AgentFlow swimlane order/collapse 仅是任务泳道局部偏好，不能替代这些能力。该核验降低未知项数，不代表缺口已实现。
- **当前统计**：按本文件 46 行叶项逐行复核，45 项 in-scope（40 partial、1 aligned、1 intentional-difference、3 missing、0 unassessed），另有 1 项 excluded；BILL-01 源码核对将其从 unassessed 改为 missing，CHAN-01/ISS-07/SCM-01/OBS-01 从 unassessed 改为 partial，ONB-01 确认 missing，是否超出自托管范围待裁定。全量 router/worker/role 盘点和 T19 终验仍未完成。此前记录的 32/9 是 VIEW-01 审计前的旧统计，现已校正。

## 2026-11-20 · WSP-02 分享链接首轮实现与浏览器验收

- 新增 MySQL `workspace_share_links` 与可回滚 migration 133。workspace owner/admin 可建立、查看、撤销链接；生成 24 位随机十六进制码；新建时在 workspace 行锁下原子轮换旧链接；可选 member/admin、到期小时数和最大使用次数。
- 匿名预览只返回 workspace name/slug、邀请者显示名和授予角色；精确 `GET /api/share-links/{code}` 经过部署来源闸门后匿名放行，不放宽加入或管理接口。认证加入锁序为 workspace → share link → pending invitation；重复成员不消耗额度，最后一次额度在并发下至多成功一次；匹配的待处理邮箱邀请同事务结算，链接角色决定成员角色。
- 前端在现有成员管理中创建/复制/撤销链接；`/join?code=` 展示匿名预览，登录时把原地址存入 sessionStorage，登录后返回原链接，加入后存储所选 workspace 并回到应用。UI focused Vitest **8/8**、typecheck、production build 通过；MySQL share-link API、邀请交互与 migration **15/15**，全 migration 模块 **60/60**。
- 真实 Chromium 完整流程已实际走过“管理员创建 → 匿名预览 → 登录返回 → 加入 → 成员 workspace 列表包含目标空间”，生成 `/tmp/agentflow-browser-workspace-share-link.png` 与 `/tmp/agentflow-browser-workspace-share-joined.png`。总浏览器验收仍红：退出前检测到任务泳道页 React `Maximum update depth exceeded` 警告，尚未定位；因此不记为浏览器 gate 通过。在线变体还曾暴露脚本 `已完成` 文本定位不唯一，现改为取首个匹配。
- 浏览器新建隔离数据库时复现 m128：ORM 预建 `task_status_catalog` 没有数据库时间默认值，状态种子插入失败。migration 128 现显式写 `CURRENT_TIMESTAMP`，增加无默认值表回归；迁移模块 **60/60** 通过。
- **状态/边界**：WSP-02 从 missing 转 partial；Mutica managed billing 的 seat-capacity/reservation outbox 在 AgentFlow 没有对应子系统，记于 BILL-01 范围待审，不通过无痕忽略。T09 现为 46 候选、45 in-scope（36 partial、1 aligned、1 intentional-difference、1 missing、6 unassessed），1 excluded。

## 2026-11-20 · T19 在线 Chromium gate 修复与复验

- **任务泳道 React 告警**：根因是 `TaskCard` 每张卡片挂载时都重复调用全局 `fetchStatuses()`；泳道批量挂载时重复刷新 Zustand 状态目录订阅，触发 React `Maximum update depth exceeded`。移除卡片级目录拉取；`Tasks` 页面继续统一加载目录，卡片只订阅状态数据。
- **验收脚本假阳性修正**：场景测试原先从 Agent 卡片的内层文字容器拖动（该容器不可拖），造成画布实际为空但仍能保存空场景。拖动源现在定位到 `draggable=true` 的 Agent 卡片外层，并验证后续项目场景在线执行。
- **复验**：隔离 disposable MySQL + Chromium 在线验收 **31 项流程 passed=true、errors=[]**；覆盖分享链接登录回跳/加入、任务详情与泳道分组/独立分页/顺序折叠持久化、看板/表格操作、评论编辑删除、场景保存以及项目触发隔离 CLI 返回结果。前端全量 Vitest **60 文件 / 531 项**、`npm run typecheck`、`npm run lint`、`npm run build` 均通过。整套后端测试和部署环境登录仍属 T19 最终门禁，不能由本次浏览器流程代替。


## 2026-11-20 · BILL-01 云计费范围与能力审计

- **Mutica 入口**：固定 revision `757732a20` 的 `server/cmd/server/router.go` 注册 `/api/cloud-billing/*` 和 `/api/cloud-subscriptions/*`；`internal/handler/cloud_billing.go` 代理余额、交易、充值、checkout/portal 与 workspace subscription/价格/席位变更到 CloudRuntime。workspace subscription 写路径做 owner/admin gate、workspace 身份注入、幂等键及 feature flag 检查；`internal/handler/seat_capacity.go` 另维护邀请/加入的 seat reservation、消费、释放和恢复 outbox。
- **AgentFlow 实态**：全仓未找到 cloud billing/subscription/checkout/portal/seat-capacity API 或账单/权益数据模型。`backend/routes/token_usage.py` 的 `/api/token-usage` 是从 `.specs` 文档正则扫描 token 字样，不是运行用量或账单；`MonitoringDashboard.tsx` 展示 runtime token/call/latency 指标；Team `quota_token_soft/hard` 是执行限制。三者都不等价于余额、交易、付费席位或 entitlement gate。
- **结论**：BILL-01 从 `unassessed` 改为 `missing`。Mutica 的 workspace billing 有独立 feature flag，证明不是每个部署都启用，但 AgentFlow 当前也没有可互操作的 CloudRuntime billing 代理。由于本项目现有定位为可自托管 harness，是否将 SaaS 商业计费纳入产品 parity 范围仍需显式范围裁定；在裁定前保留为缺失，不能静默算 aligned/excluded。只读源码审计，未运行计费测试、未触发支付/云端副作用。
- **T09 统计**：46 行候选、45 项 in-scope：37 partial、1 aligned、1 intentional-difference、1 missing（BILL-01）、5 unassessed；1 项 excluded。WSP-04 已由 missing 转为 partial，完整 T09 分母仍未封口。分母和其余五项未知状态仍待完整审计。

## 2026-11-20 · ISS-07 Issue/任务协作能力审计

- **Mutica 证据**：`internal/handler/subscriber.go` 有逐 issue subscriber 列表、显式订阅、退订与 subtree 退订；`reaction.go` 有评论 reaction 新增/删除并发布事件；`attachment_capability.go` 提供有签名/时效/内容意图约束的附件读取 capability；`issue.go` 汇总 reactions/attachments 并实现 issue/comment 路径。
- **AgentFlow 证据**：`backend/routes/tasks_api.py` 提供分页评论、创建/编辑/删除、回复/提及及 subscribe/unsubscribe；`models/collab.py::WorkItemSubscription` 持久化订阅；`TaskDetail.tsx` 展示讨论与活动时间线。未发现 comment reaction 入口；现有渠道 typing emoji reaction 与任务评论 reaction 不同。AgentFlow 当前 task routes/UI 未见任务附件上传、读取与删除流程。
- **结论**：ISS-07 从 `unassessed` 改为 `partial`。剩余重点为 reaction/附件 capability、父子任务订阅继承和子树退订、不同 actor/workspace/项目 ACL、并发删除/引用/run 矩阵。只读源码对照，本轮未运行测试。
- **T09 统计**：46 行候选、45 项 in-scope：38 partial、1 aligned、1 intentional-difference、2 missing、3 unassessed；1 项 excluded。


## 2026-11-20 · SCM-01 仓库与 GitHub 生命周期审计

- **Mutica 入口**：`server/internal/handler/github.go` 管理 GitHub App 安装、仓库选择及安装关联；`vcs.go` 管理 VCS connection；`vcs_webhook.go` 接收/校验仓库事件并同步 issue/PR。授权主体、安装和 connection 是持久实体。
- **AgentFlow 实态**：Project 可保存 `github_repo` URL/ref，executor 在运行时准备 checkout；Automation 接收 GitHub headers 并做事件过滤/投递去重。没有 GitHub App/VCS installation 或 connection 实体/API，没有从 webhook 同步 Issue/PR 到任务并维持关联状态的完整路径。Task/Project repo URL 和 GitHub webhook trigger 不能代替安装授权及 PR lifecycle。
- **结论**：SCM-01 从 `unassessed` 改为 `partial`。剩余关键矩阵为私有仓库凭据/授权主体、App/connection 撤销与正在运行的执行、PR/Issue 创建更新关闭删除、重复/人工重放和状态副作用。只读源码对照，未运行测试。
- **T09 统计**：46 行候选、45 项 in-scope：39 partial、1 aligned、1 intentional-difference、2 missing、2 unassessed；1 项 excluded。

## 2026-11-20 · OBS-01 Dashboard 与指标隔离审计

- **Mutica 证据**：`internal/handler/dashboard.go` 提供 workspace/project 时区范围的按日模型用量、Agent/provider/model 用量、per-Agent 与每日运行时间、每日及按 Agent 失败原因 rollup；另有 runtime/dashboard rollup。
- **AgentFlow 证据**：`backend/routes/metrics_api.py` 提供 entity/global/session/live/ranking/breakdown 与 latency 相关汇总，`runtime_api.py` 提供 runtime session/stats，`MonitoringDashboard.tsx` 消费其中多类聚合。`token_usage.py` 另为文档扫描，不属于正式运行计量。两边入口并存，但时间窗口/时区、workspace/project 维度、失败分类和数据更新路径尚未以同一夹具对照。
- **待处理权限风险**：初查 `api_get_live` 与 `api_entity_breakdown` 查询 SessionMetric 时没有显式按 owner/workspace 过滤；`api_get_global_metrics` 则仅 admin 可访问。需继续追踪认证 middleware、页面权限与写入数据模型，再决定是否为跨用户暴露及补 RED→GREEN 隔离测试；此处仅记录发现，未执行接口请求或修改行为。
- **结论**：OBS-01 从 `unassessed` 改为 `partial`。
- **T09 统计**：46 行候选、45 项 in-scope：40 partial、1 aligned、1 intentional-difference、2 missing、1 unassessed；1 项 excluded。

## 2026-11-20 · ONB-01 首次使用引导能力审计

- **Mutica 证据**：固定 revision `757732a205239357e8893ffbf20b8cb465bc1a83` 的 `/api/me/onboarding` 保存完整 questionnaire snapshot；`onboarded_at` 是持久用户状态，旧账号 migration backfill 后不被重新拦截。当前活动路径为 Welcome → about-you → 创建/恢复 workspace → runtime 连接或跳过；connected 时调用 `/api/agents/mika` 与 chat onboarding bootstrap，均成功后幂等完成。邀请接受也会完成 onboarding。当前 onboarding 页面里的 cloud/waitlist 选项不可用，实际 waitlist 表单在 `/download`；`/runtime-bootstrap` 和 `/no-runtime-bootstrap` 是弃用桌面兼容 shim，不是当前流程要求。
- **AgentFlow 实态**：仓库没有 onboarding 字段/API/page。登录后先取工作区；零 workspace 用户看到创建/加入入口，已有成员进入普通工作台。两者都没有问卷、进度/草稿、可恢复首用步骤或 runtime→首轮对话引导。AgentBuilder 与一般运行时注册页不是 onboarding。AG-03 AI Builder 是另一个已明确排除的功能，不替代首次使用向导。
- **结论**：ONB-01 从 `unassessed` 改为 `missing`。这是源码/API/路由/UI 搜索结论，未做新用户浏览器实测。
- **T09 统计**：46 行候选、45 项 in-scope：40 partial、1 aligned、1 intentional-difference、3 missing、0 unassessed；1 项 excluded。尽管当前表中已无 unassessed，AC-1 要求的全量路由/worker/role 叶项分母仍未封口。

## 2026-11-20 · OBS-01 metrics owner-scope 回归修复

- 新增 `backend/tests/test_metrics_owner_isolation.py`，以两个用户和同一隔离 MySQL 中的 SessionMetric 重现 `/api/metrics/live` 原先对 Alice 返回 **107**（Alice 7 + Bob 100）的泄漏，并重现私有 Bob Agent 的指标路由返回 200。
- 修复后 `/live`、`/sessions`、`/rankings`、`/entity-breakdown` 与 MetricRaw 按当前用户隔离；资源指标路由检查 Agent/Project/Tool/Scene 可见性，公开项目成员关系按项目 ACL 处理；全局用量、主机与调度队列维持 admin-only。Agent 速率限制明细只允许 Agent owner/admin，避免公开 Agent 暴露拥有者 quota counters。
- RED→GREEN disposable MySQL 回归 **6/6**：成员 live 汇总只计本人、sessions/rankings/breakdown/MetricRaw 不跨用户、私有实体 session/detail 隐藏、私有及公开的外部 Agent quota 404、host/queue/global admin gate 和 admin 聚合通过。`py_compile` 与 scoped `git diff --check` 通过。最终全量后端/浏览器终验仍属 T19，不以本组定向测试替代。

## 2026-11-20 · 本轮在线浏览器复验与后端全量状态校正

- 隔离 disposable MySQL + Chromium 在线验收本轮实际通过 **31 checks、passed=true、errors=[]**。覆盖分享链接加入、workspace 成员生命周期、项目任务与分页、任务状态/日志/评论、筛选与泳道分页/排序、Agent 技能目录分页、决策对话命令、微调历史标注、场景保存及 Project→Scene 在线 CLI 执行。
- 场景验收增加请求级断言，确认 `/api/orchestration/apply` 的 `yaml_raw` 确实含拖入画布的 Agent；Project→Scene 真实返回 CLI 输出，并覆盖另一 owner 撤回公开 KnowledgeSource 时丢弃在途结果。上一轮间歇性“空场景”来自拖放时序不稳定的复现，当前整套浏览器流程复跑通过。
- **后端全量当前未出结果**：本轮 MySQL `unittest discover -s tests -q` 仍在独立临时 schema 运行。此前误读了旧文件 `/tmp/agentflow-backend-full-20261120-r2.log` 中的 `Ran 1783 tests / OK`；该日志不是本轮进程输出，不能作为本轮证据。待本轮命令实际退出后再登记结果。
- 前端全量最近一次已通过 **60 文件 / 531 项**，typecheck、lint、production build 均通过；此次新增的浏览器脚本通过 `node --check` 与 scoped `git diff --check`。
- 因 T09 的完整 Mutica 叶项分母仍未封口、T15/T18 仍在审计、T19 仍 pending，不以里程碑行数或单轮测试通过率宣称整体百分比。

## 2026-11-20 · WSP-04 删除工作区的归属模型核验

- Mutica `workspace.go::DeleteWorkspace` 是 workspace owner-only 路由，事务内按显式 manifest 分阶段清理 workspace 任务/会话/自动化/Team/Agent/runtime/项目等关联，先锁 workspace 与会话并 fence task-owner 写入，提交后失效 runtime、清理对象存储、发事件并通知 daemon。
- AgentFlow 当前没有 workspace DELETE API/UI。静态扫描 `backend/models/*.py` 约 90 个模型文件，11 个文件含 `workspace_id`、约 21 个含 `owner_id`；独立 owner 资源包括 Agent、KnowledgeSource、MemorySpace、Tool、Project、RuntimeRegistry 等，许多并非 workspace 子资源。
- 因此不能照搬 Mutica 的“workspace 删除即删其全部核心资源”，也不能以 owner_id 扫描删除，否则会误删同 owner 在其他 workspace 复用的 Agent/项目/知识资源。此差异要求在实现前先定义 Workspace 对现有独立资源的归属协议（默认 owner/private、显式 workspace mount/share、删除时 detach 或 cascade），再为会话/运行队列/外部渠道/对象存储建立删除围栏与回收账本。
- Mutica 对照核实：owner-only gate，workspace/session/task-owner 写入围栏，分阶段删除 manifest，提交后 runtime/对象存储/event/daemon 清理；还覆盖其他 workspace 保留、delete/keep/detach/settle 表级清单与会话/任务竞争测试。AgentFlow 无 workspace DELETE API/UI 或删除/竞争测试。
- AgentFlow 的 workspace-scoped 根包括 WorkItem、Conversation、HumanApproval、AutomationRun/Delivery、SceneRun、status catalog、成员/邀请/share links/通知偏好。任务、聊天、场景等子表多数没有 workspace FK，必须通过根 ID 显式清理；Conversation 删除前要清空 `Memory.source_conversation_id`，保留 Project file-op 审计。独立 owner 资源（Agent/Project/Tool/KnowledgeSource/MemorySpace/RuntimeRegistry/Automation/ChannelConfig）没有 workspace 归属，不能按 owner 清扫；`ChannelConfig.workspace_id` 实为 `channel:{id}` 伪 scope，外部回调新建会话又默认进 workspace 1；AutomationTrigger 也缺 workspace 所属关系。进行中任务/webhook/channel outbound、文件异步处理还需要 deleting fence 和 late-publication/cleanup ledger。
- **当前核验仅用于细化 WSP-04 missing 范围，未触发删除或修改业务数据。** 在定义 workspace 删除时独立 owner 资源、无 workspace 归属的 automation/channel，以及默认 workspace 的明确行为之前，无法安全声称与 Mutica 等价；AgentFlow 默认 workspace 会被 `lock_default_workspace()` 自动重建，不能直接照搬删除。

## 2026-11-20 · USER-02 当前 PAT 原位续期

- 按 Mutica `POST /api/tokens/current/renew` 与 daemon `Client.RenewToken` 契约新增 AgentFlow `POST /api/auth/tokens/current/renew`。它只接受中间件实际选中的 Bearer PAT；cookie/session、缺失/非 PAT、过期或吊销凭据均拒绝。随后给现有 runtime daemon 增加可选 `AF_PAT_TOKEN` 客户端；该凭据只访问续期 endpoint，`AF_EXECUTOR_ID` / `AF_EXECUTOR_TOKEN` 仍负责机器注册和执行器请求，两种身份不互换。
- `session_service.renew_pat` 按 token hash + authenticated user 查询 PAT 并 `SELECT ... FOR UPDATE` 串行化；剩余不超过 7 天时把 expiry 推至 now+90 天，之外返回 no-op。只写 expiry，不轮换 token、不返回 plaintext、不改 scopes。DB 行锁和 HTTP 回归确认两并发请求只有一个 `renewed=true`，两个调用均返回当前期限。
- **RED→GREEN**：先新增 HTTP 测试，旧代码返回 `404 Not Found`；实现后 disposable MySQL `tests.test_auth_sessions.TestPat` **9/9** 通过，含 inside/outside window、7 天边界、并发、session-only 拒绝、expired/revoked、owner binding 与 secret/scope 不变。边界测试曾暴露 MySQL DATETIME 秒级舍入，服务端只在续期阈值比较里加入最多 1 秒精度容差；定向复验通过。
- runtime daemon / runtime child env 聚焦回归 `tests.test_runtime_daemon` + `tests.test_runtime_executor_client` **72/72** 通过；覆盖当前 PAT endpoint 请求、startup-before-report、三天循环、401/暂时错误、dry-run/未配置、probe/runtime 子进程 secret 不继承。当前全量 session `30413` 早于 daemon consumer 变更启动，不能代替包含全部最新改动的全后端回归。
- `py_compile` 与 scoped `git diff --check` 通过。USER-02 仍 partial（PAT 管理 UI、scope 实际授权语义及真实部署 daemon acceptance 尚未核验），T08/T19 不关闭。

## 2026-11-25 · USER-02 PAT 管理界面与权限范围

- 新增个人 PAT 管理页面：默认最小权限 `project:read`，支持 30/90/365 天期限；密钥仅创建时展示，确认已保存后立即清空；列表只返回脱敏元数据，撤销需二次确认。组件测试 3/3，Playwright mock 浏览器创建、仅一次展示、确认清除、撤销闭环通过，无浏览器错误。
- PAT 请求权限现在按“签发用户此刻有效权限 ∩ token scopes”生成请求级权限，不继承全局管理员角色；scope 超出当前账户权限在签发时拒绝。测试证明 admin 的 read-only PAT 不能调用用户管理 API或列出他人私有 Agent，账户权限撤销后同一 PAT 后续请求即时受限。PAT 仅约束全局权限点；workspace/project/team 等资源 ACL 仍独立生效，需继续矩阵验收。
- 隔离 MySQL `tests.test_auth_sessions` **40/40** 通过；最新工作树全后端 disposable MySQL **1975 tests / 2048.297s / OK / exit 0**；`py_compile`、全仓 `git diff --check` 和 `/api/health` 一致性检查通过。USER-02 继续保持 partial，不据此关闭 T08/T19。

## 2026-11-20 · T15 任务运行 transcript 工作区与项目完整性

- **根因**：`GET /api/tasks/{task_id}/runs/{run_pk}/messages` 已验证当前用户可见任务、run 属于该 task、conversation 是 task channel 且 Agent 相同，但未验证 conversation 的 workspace/project 是否属于该运行。错误关联的 Conversation 因而可能把其他 workspace 或项目的消息当作当前 task 输出返回。
- **契约**：任务可见权限决定哪些团队成员能读任务输出，Conversation `owner_id` 不作为额外 ACL（保持任务输出共享及既有 owner 不同的同任务日志）。Conversation workspace 必须始终与任务 workspace 相同。`WorkItemRun.project_id_snapshot` 在首次链接 transcript 时记录执行时项目；`project_snapshot_recorded` 区分当前无项目的 `NULL` 快照与旧版未记录快照。当前 run 的 conversation project 必须等于其快照；legacy `recorded=false` 只保留显式 `WorkItemRun` 链接读取兼容。
- **实现**：migration 134 增加 nullable `project_id_snapshot` 和默认 false 的 `project_snapshot_recorded`；执行器首次创建/复用 task conversation 时写入当时的 workspace 任务项目快照标记。消息读取拒绝跨 workspace conversation；有项目快照记录时（含 projectless）拒绝 project mismatch。
- **RED→GREEN**：先运行新增对抗用例，跨 workspace/project、当前 projectless 错链、执行器未记录快照及缺少 migration 共 **5 项按预期失败**；owner 不同但同任务可见、project 变更后保留原运行 transcript、legacy 未记录快照读取 **3 项兼容正例通过**。随后隔离 MySQL 聚焦运行完整 `tests.test_v25_assign_run`、`tests.test_child_completion_wakeup`、`tests.test_migrations`：**122/122 通过，258.390s，OK**；覆盖 migration 幂等、现有行 legacy 默认和回滚。测试由 `scripts/run_backend_mysql_tests.py` 在 disposable schema 执行并清理，未触碰业务库。
- `py_compile` 与相关文件 `git diff --check` 通过。仍需最新全后端套件验证该 migration/route/service 变更，并继续 T15 全实体 ACL/运行路径及并发规模审计；本组测试不关闭 T15/T19。

## 2026-11-20 · USER-02 改动前全量回归与改动后复跑

- 先前启动的 disposable MySQL 全后端回归现已真实退出：`Ran 1833 tests in 3930.990s`、退出码 0、`OK`。它启动时尚未包含上述 PAT 续期改动，因此只记录为改动前的全量基线，不作为最新工作树验收。
- 随后以 `mysql+pymysql://root@127.0.0.1:3307/agentflow` 为 disposable-schema 管理连接，启动最新工作树的全后端 `unittest discover -s tests -q`（exec session `30413`）。runner 会创建并在结束时删除随机 `af_test_*` schema；本次启动时测试库中没有任何业务 schema 被指定。
- session `30413` 后续真实退出：`Ran 1840 tests in 3838.123s`、退出码 0、`OK`；runner 创建的 `af_test_3788386_cbdd6051` 已由 finally 清理。该进程早于 PAT daemon consumer，且工作树在运行期间继续改变（包含任务 transcript 归属、模板私有部署和 automation workspace 修复），因此这是一份混合版本的回归证据，不能作为最新工作树的完整验收。
- 最新安全修复的独立聚焦证据：任务 transcript + child wakeup + migrations **122/122**；私有编排模板部署权限 `test_resource_visibility` **14/14**。待 automation workspace 改动收敛后重新运行完整后端 MySQL 套件；不得用 session `30413` 关闭 T08/T19。

## 2026-11-20 · Automation 工作区归属与触发身份

- 迁移 135 为自动化主表增加 `workspace_id`。旧自动化没有可恢复的工作区归属信息，因此统一回填到迁移 121 建立的 `slug='default'`（缺失 slug 时使用兼容 ID 1）；不尝试按 owner 或创建时间猜测。旧 Trigger 继续通过 `automation_id` 继承主表归属，既有 Run/Delivery 保留其已持久化的 workspace_id（旧版 124/127 已回填至 1）。
- 新建、列表、详情、修改、运行、触发器及协作者接口都解析 `X-Workspace-ID` 并要求请求者是该工作区成员；资源所属工作区不匹配统一隐藏为 404。协作者候选及授权仅允许同工作区成员。Schedule、Webhook、API Trigger 和 replay 创建的 Run/Delivery 一律从 Automation 主表继承 workspace_id。
- disposable MySQL RED→GREEN 与模块级回归结果待实现后补记；本项尚未关闭全局 Mutica parity 或 T19。

## 2026-11-20 · T15 全局运行时会话 API 的访问控制

- **根因与范围**：`runtime/scanner.py` 从服务进程账号的 `.specs/runtime.jsonl` 和 Codex/Hermes/Claude CLI 日志合并会话事件；事件可含对话摘要，且没有 AgentFlow 用户归属。`routes/runtime_api.py` 原先的 summary、sessions、SSE、stats、detail、retry 均只依赖全局登录中间件，普通成员可读主机级事件并写 retry 标记。`/api/metrics/*` 已有 global/host admin gate，是同类全局观测的既有权限模式。
- **实现**：六类 `/api/runtime/*` 全局观测/重试入口统一要求管理员；校验发生在扫描、建 SSE 流和 retry 副作用之前。前端将“监控”导航和页面深链改为管理员门禁；运行时页对普通成员仍展示其可见的 daemon 注册表/执行器，且不请求、渲染无 owner 的全局会话观测。
- **RED→GREEN**：新增 `test_runtime_api_isolation`，修复前普通成员 summary/sessions/stats/detail/retry 均实际返回 200，stream 直接调用也未拒绝；并新增导航与运行时页回归。修复后隔离 MySQL 的 runtime ACL + metrics owner isolation + scanner 模块 **18/18** 通过；前端 runtime-discovery / replay / nav groups **52/52**，完整前端套件修复前 **60 文件 / 532 项**通过，`typecheck`、`lint`、production build 通过。修复后的全前端套件尚未重跑。
- **全量状态**：当前工作树全后端 MySQL `unittest discover -s tests -q` 正在 session 73948 运行，启动时已包含本项后端测试与 gate。运行时页面改动后，全前端 Vitest **60 文件 / 534 项全部通过**，`typecheck`、`lint`、production build 均通过。定向修复不关闭 T15 全实体 ACL 审计或 T19。

## 2026-11-20 · T19 浏览器回归（运行时权限改动后）

- 当前隔离 Playwright harness 分别完成 offline 与 online 两种模式；每种模式 **31 checks、`passed=true`、`errors=[]`**，使用各自随机 disposable MySQL schema 和临时服务/CLI fixture，未连开发中的 8000 后端或业务库。覆盖登录、团队与 workspace 成员、分享链接加入、项目任务与分页、任务侧栏/活动评论、筛选分组、Agent 技能目录、对话标题、决策对话入口、微调历史、场景在线 CLI 返回和资源撤权。
- 本次运行时页截图由普通 Alice 成员生成，展示其可见注册表/执行器且没有 host-wide 会话摘要面板；管理员监控授权由前端/API 单测覆盖。Browser 插件不可用，按 `frontend-testing-debugging` skill 使用仓库 Playwright harness。截图临时保存在 `/tmp/agentflow-browser-*`。
- 浏览器结果只覆盖脚本中的 31 条路径；当前全后端 MySQL 全量套件已重启为 detached runner PID 234510，仍在执行，不能提前关闭 T08/T19。

## 2026-11-21 · T15 控制面探针与 Agent 操作按所有者隔离

- **复现**：普通用户可读取全局 `/api/control-plane/probes`（含其他用户 Agent 名称、模型、token 上限及探针 detail），并可读取全局 queue/cluster/reconcile；登录用户也可对他人 Agent 调用 restart/reschedule/pause。新增 `test_control_plane_isolation` 修复前 3 项失败：私有探针返回 Alice 与 Bob 两行、全局接口均 200、Bob 对 Alice Agent 的三种操作均 200。
- **实现**：普通用户的探针结果通过 `Agent.owner_id` 限定为本人；queue、cluster、reconcile 限管理员；Agent 控制写操作限 owner/admin，跨 owner 统一隐藏为 404，鉴权先于限流。前端普通用户只加载/呈现 Agent 状态，不加载队列、集群、调和、隔离域、调度、RSI 等全局控制面板；管理员保留完整管控页。
- **验证**：隔离 disposable MySQL `test_control_plane_isolation` **4/4**（管理员全局探针/队列、成员探针 owner scope、三个全局读接口门禁、三类 Agent 写权限）；前端控制面文件 **19/19**，其中新增普通成员不请求全局接口用例；最终工作树完整前端 Vitest **60 文件 / 535 项通过**，`typecheck`、`lint`、production build 均通过。全后端 MySQL 当前 runner PID 311958 / unittest PID 312790 正在执行，完成前不登记全量通过；本项不关闭 T15 全实体 ACL 审计和 T19。

## 2026-11-21 · T18 场景/自动化待实现差异核对

- Mutica `server/internal/handler/autopilot.go::TriggerAutopilot` 手动运行对 `Idempotency-Key` 做 `strings.TrimSpace`，按 **255 UTF-8 bytes** 限制，空值生成新的 request key。AgentFlow `POST /api/automations/{id}/run` 原先限制 **128 个字符**，`AutomationRun.idempotency_key` 列也是 `VARCHAR(128)`；按 Mutica 口径新增 migration 137 扩展为 `VARCHAR(255) utf8mb4_bin`，服务端对原始 header 解码后按 UTF-8 字节数限制 255、trim 后幂等。新增 255 ASCII/85 中文字符与超限回归，RED→GREEN 定向 disposable MySQL **2/2**（运行路由边界 + migration 幂等扩列保留历史键）；完整 `tests.test_automations_v2` disposable MySQL **53/53** 通过。
- 场景边连线编辑器明确暴露 gate、过滤、schema、重试、等待/合并、timeout、数据范围/转换等字段；`orchestration_executor._execute_scene_steps` 当前只验证 sequential/pipeline 并固定把原始 input 与全部上游输出交给节点，未见上述策略消费。它们属于 AgentFlow 场景执行契约，不应计为 Mutica 已有等价能力；仍需逐字段写执行回归后决定实现或移除无效编辑项。
- `Automation.concurrency_policy` 当前只见 ORM/migration 定义，未发现运行时消费者或前端编辑入口；暂列 AgentFlow 自有字段的存储/执行不一致，须追清既有 API/运行契约后再决定兑现或删除，不把它与 Mutica parity 数混计。

## 2026-11-21 · T19 浏览器全链路复验（控制面与场景画布修复后）

- 最新隔离 Chromium + disposable MySQL 离线、在线两种模式均 **32 checks、`passed=true`、`errors=[]`**。新增成员进入 Agent 管控页的浏览器断言：仅出现 Agent 状态 tab，且不请求 queue/cluster/reconcile、domains 或 RSI 全局接口。
- 在线场景链路再次断言 Apply 请求 YAML 含画布 Agent，项目调用实际 CLI 并返回结果；同时覆盖项目任务分页、任务 revision 冲突、工作区分享加入、公开知识撤权与移动布局。失败复现后，React Flow 节点/连线变更改为在最新 Zustand 拓扑状态上应用 change set，避免旧快照覆盖刚拖入画布的节点；测试的拖放改用 Playwright `dragTo` 发起原生拖放事件。最终两种模式复跑均通过。
- 全前端 Vitest **60 文件 / 535 项通过**；`typecheck`、`lint`、production build 通过。全后端 runner PID 311958 启动于 migration 137 与本次场景画布修复之前，不能作为当前工作树全量通过证据；仍需最新工作树全后端 MySQL 全量重跑。

## 2026-11-21 · T15 Agent 公开撤权对团队实时生效

- **根因**：Agent API、Team ACL 和 Agent execution context 已按 `Agent.visibility` 判断公开访问，但 `agents` ORM/数据库缺少该列；运行时设置的 Python 动态属性不持久化，导致公开/私有判断与撤权都不可依赖。新增 migration 138（默认 private，旧行不自动公开），并同步 `Agent.visibility` ORM 字段；历史 migration 053 也在新建数据库路径补该列。
- **实现**：Agent 拥有者撤回公开后，团队成员详情、Agent roster、活动列表及 Agent 可见协作目录即时隐藏其名字、runtime/model 等属性，留可删除的 tombstone 关系；Agent owner 仍可看到自己的资源。撤回的外部 Agent 不能重新设为团队 Leader，团队手动派发及自动队列均拒绝创建/续跑该 Leader 的新任务；团队 owner 可清除 Leader 关系并移除 tombstone。Team-owned Agent 仍按其团队归属规则可见/调用。
- **验证**：HTTP 回归先复现了撤权后成员仍看到 Agent 名称/model，修正团队自有 Agent 判定后 `tests.test_teams` disposable MySQL **50/50**；Agent visibility migration 测试 **1/1**，补充撤权详情、自动 dispatch 和 migration 聚焦回归 **3/3**。相关 Python `py_compile`、定向 `git diff --check` 通过。当前在跑的全后端 runner PID 311958 于 migration 137 与此修复之前启动，不能验收 migration 138 或本次权限改动；T15 全实体 ACL 审计仍未结束。


### 2026-11-21 · INB-01 归档视图和单条状态恢复

- AgentFlow 增加 `POST /api/inbox/{id}/unread` 与 `POST /api/inbox/{id}/unarchive`；单条操作经现有收件人和 workspace 范围查询授权，撤权后按 404 隐藏。未读/归档指针独立修改，不改任务、不创建新通知；取消归档保留原 read 状态。
- `/api/inbox/archived/page` 仅返回已归档通知，支持服务端 `limit`（1–100）、`offset`、稳定排序、全量 `total` 和 `has_more`。Inbox 新增已归档页、前后页、标未读/取消归档按钮。
- RED→GREEN：隔离 MySQL `TestInboxRules` 两项状态恢复 + 一项分页、workspace HTTP 授权与撤权流程共 **4/4**；前端 `collab-pages.test.tsx` **11/11**，覆盖真实第二页请求和单条状态操作。TypeScript typecheck、ESLint、Python `py_compile`、scoped `git diff --check` 通过。
- Browser Playwright 离线与在线全流程各 **34 checks、passed=true、errors=[]**；新加“收件箱 → 已归档 → 返回收件箱”真实 Chromium 交互。归档截图：`/tmp/agentflow-browser-inbox-archived.png`。Browser plugin 不在本会话工具中，使用仓库已有隔离 Playwright 验收栈。
- 差异仍未关闭：缺 Mutica archived facets（status/priority/actors）和跨 workspace unread summary。AgentFlow `InboxItem` 未存通知 actor；actor facet 要先补齐事件来源快照，不能错误地用任务当前负责人替代触发者。INB-01 继续标为 partial。
- 全后端 MySQL session `46225` 在本增量之前启动，运行结果不能覆盖本增量；最新工作树全量回归需在该长测结束后重跑。

### 2026-11-21 · INB-01 归档 facets 实现与当前代码浏览器验收

- InboxItem 新增 `actor_type` / `actor_id`，在 `notify()` 创建或更新通知时快照事件来源；系统 breaker 通知记为 system。历史 NULL 保持 unknown，不从当前任务 assignee/member 推断。migration 139 为幂等可回滚迁移。
- `/api/inbox/archived/facets` 与 `/api/inbox/archived/page` 加入 status、priority、actor、unread 过滤。各 facet count 交叉应用其他已选维度、忽略自身维度；unread count 应用全部维度。分页和 facet 共用当前 `_inbox_query` 的任务/自动化来源 ACL，撤权后的快照不泄露。
- TDD/disposable MySQL facets 与 migration **2/2**；`collab-pages.test.tsx` + `nav-groups.test.tsx` **49/49**；全前端 Vitest **60 文件 / 538 tests** 通过。此轮前端实现的 typecheck、lint、production build 与 `py_compile`、scoped diff check 均通过。
- 修正 Browser flow 的 Response 序列化断言后，当前工作树 disposable MySQL + Chromium offline / online 各 **34 checks、passed=true、errors=[]**；两者都勾选归档状态、actor 和 unread 并断言服务端 query。此前 fixture 把 InboxItem 建在 Alice 后来不使用的 default workspace，导致它被正确 ACL 隐藏；现改为在真实浏览器创建的 workspace 内添加 Bob、创建任务、Bob 评论触发通知、归档，再移除 Bob 以恢复后续工作区成员测试的初态。
- session `55567` 的全后端回归后来于 2026-11-21 终止并报告 1886 tests / 3746.871s、3 failures + 2 errors；根因修复与复跑见后文。更早 session `46888` 启动时早于 ACL、summary、facets，不能作为当前验收。

### 2026-11-21 · 全后端回归失败修复与复跑

- 当前工作树第一次全后端 disposable MySQL 回归终态：**1886 tests / 3746.871s，3 failures + 2 errors，exit 1**。两个 error 是任务指派/预览路径使用只含核心字段的 snapshot 调用 `resolve_auto_dispatch()`，而新 Leader 子任务判断无条件读取 `is_leader_task`；修为仅在该可选字段为真且提供 `parent_id` 时解析父团队。新增加 plain dispatch snapshot RED→GREEN 定向测试。
- 三个 failure 分别为：迁移 discipline 误将 downgrade docstring 中 “truncated” 子串命中 `TRUNCATE` 当作破坏性 up SQL（将注释改成 column width 描述）；公开 Team visibility 测试仍期待团队成员看到另一 owner 私有 Agent 的 Leader id（改为验证 id/name/status 隐藏）；Team member assignment 测试用 owner 属于 Alice、Team owner 为 root、但未公开的私有 Agent 作 Leader（改成 public Leader 正向用例，并增加私有外部 Leader 被拒绝且不创建子任务的负向回归）。既有 `test_revoked_public_leader_stops_new_team_dispatch` 保留撤权拒绝覆盖。
- 修复后五个相关模块 disposable MySQL **124/124**、276.861s、exit 0；包含 dispatch、公开字段、team assignment、migration discipline 和 teams。
- 当前工作树全后端 MySQL 全量复跑已启动，exec session `51611`，runner PID `1330768` / unittest PID `1331581`，隔离 schema `af_test_1330768_b2e84a8f`。等最终退出码/计数后再更新 T08；上一次 1886/5 失败已归档，不能作为最新通过证据。

### 2026-11-21 · T09 工作区、搜索、视图与资源引用源码复核

- Mutica onboarding 确有产品流程和 API：`apps/web/app/(auth)/onboarding/page.tsx`、`packages/views/onboarding/onboarding-flow.tsx`、`packages/core/api/client.ts`（`/api/me/onboarding` 与 `/complete`）、`packages/core/onboarding/store.ts`；AgentFlow 当前无对应 onboarding state/route/API，登录后进入工作台。ONB-01 差异仍成立，应拆多步首登流程与持久化问卷/完成状态验收。
- Workspace lifecycle：AgentFlow `backend/routes/workspaces_api.py` 有 list/create/detail/update，但无 DELETE route；设置 UI 无删除动作。Mutica `packages/core/api/client.ts` 有 DELETE workspace client，设置页接 `delete-workspace-dialog.tsx`。WSP-04 差异确认；删除前必须厘清 workspace 下任务/会话/异步 run 与 owner_id 共享资源、daemon/local directory 的保留/清理规则，不能直接 ORM cascade。
- WSP-03/USER-01 当前有 workspace/profile 字段持久化与个人语言设置，但 workspace Avatar 是自由文本而非上传；用户语言选择只写 profile，未找到 i18n provider/runtime locale setter；也未找到 workspace 更新 realtime broadcast。Mutica workspace/account tabs 有 AvatarUploadControl，且 realtime sync 处理 workspace 更新；个人 locale 由 `apps/web/platform/user-locale-sync.ts` 等路径同步。对应缺口是上传、运行时切换和多客户端失效，不是基础字段读写。
- WSP-05：Mutica 文档说明邀请链接通过邮件投递，未配置邮件服务才回退日志；AgentFlow `backend/routes/workspaces_api.py` 创建邀请后只持久化返回，未发现投递调用，UI 仅 POST 后刷新。此前“Mutica 未配邮件”的表述不准确；AgentFlow 的实际投递差异仍成立。尚未比较两边邮件 provider、模板、重试和投递失败状态。
- SEARCH-01：Mutica Task/Issue 搜索按 workspace 分页，含评论命中与相关度排序（`server/internal/handler/issue.go`）；AgentFlow task `q` 已服务端 ACL + 分页，但未找到评论命中/同排序对照。Mutica Project 有 `/api/projects/search`；AgentFlow ProjectManager 对取回列表本地过滤，因此不能保证跨页命中。Mutica 另有 Skill 外部目录搜索；AgentFlow `/api/search` 搜内部 change/artifact，不是业务实体全局搜索。推荐先闭环 Project workspace/ACL 服务端分页搜索，再对照 task comments/rank；当前无同夹具对照测试。
- VIEW-01：Mutica 保存视图支持 my/workspace/project scope、共享可见性、revision 及 view-bar preference；AgentFlow `TaskSavedView` 仅 owner 私有 CRUD，无共享/scope/revision。Mutica 还有 workspace+user 持久化 task/project/view pins，AgentFlow 未发现对应模型/API/UI。AgentFlow task facets 已有核心多维/移除自身过滤条件行为，但还缺 Mutica FilterOp 与排序/分组/视图组合的同夹具对照。以上为源码核对，未运行这些差异的功能测试。
- T18 引用审计：`REQUIREMENT.md` 的 live-reference 与撤权语义不能从 KnowledgeSource/Memory/MCP 的局部覆盖推导成全部资源类型完成。Mutica `server/internal/handler/project_resource.go` 支持通用 project resource 路径；AgentFlow 已有 KnowledgeSource、Agent memory/RSI、Project resources/scenes 的专用路径，但剩余 ProjectResource 类型、Team/Scene/Tool/Skill 的“可读还是可执行”需要逐类 caller/target/撤权矩阵。建议围绕 ProjectResource 可读/可执行授权与 source fingerprint runtime recheck 闭环，避免撤权后异步执行仍消费旧上下文。

### 2026-11-21 · INB-01 跨工作区未读摘要权限核对

- Mutica `CountUnreadInboxByWorkspace` 按仍在 workspace 的 member 汇总，按 `(workspace_id, issue_id)` 只取最新未归档通知；最新通知已读则整个 issue 不亮点。其数据模型下成员可访问 workspace 内 issue。
- AgentFlow 的通知一条对应用户/任务，但任务权限比 workspace 成员更细：私有项目需项目成员/owner，projectless 团队任务需团队参与者，撤销自动化协作者也可能使历史 AutomationRun 通知失去详情权限。因此直接复用 workspace 范围 `_inbox_query` 汇总会过计不可见任务/自动化，不能原样移植 Mutica SQL。
- 只读范围审计完成，尚未实现跨 workspace summary。实现时须对每条来源按当前 `_visible` 任务权限及 Automation writer 权限重新校验，并仅返回 workspace ID/count；测试需覆盖仍可见、项目/团队撤权、协作者撤权、workspace 撤权、管理员和多来源计数。Mutica 的 issue 级 newest-row 规则在 AgentFlow 合并通知模型下无直接对应（每个 user/work_item 唯一一行），不可把“当前 assignee”或旧事件数当通知数。
- 同次核对 Mutica `ArchivedInboxFacets`：归档列表与 facets 都按 issue 最新归档通知去重，排除仍存在 active 通知的 issue；状态/优先级来自当前 issue，actor 来自每条通知持久化的 `actor_type/actor_id`，并按其他已选 facet 计算各维度的交叉计数。AgentFlow 可用 `WorkItem.status/priority_level` 提供当前任务 facets，但 `InboxItem` 没有 actor 快照；`event_type` 不能可靠还原通知触发者。因此 actor facet 需要在通知写入时记录 event actor 并制定旧行回填/unknown 口径，不能从当前任务负责人推断。实现归档 facets 还要带入任务 ACL，不能复用只按 workspace+recipient 的当前归档分页查询。
- 当前 disposable MySQL 全后端回归 `scripts/run_backend_mysql_tests.py -m unittest discover -s tests -q` 运行于 session `46888`（PID 853277）；尚未结束，不计通过。
- **扩展为 T15 收件箱撤权修复**：权限缺口不只影响未来 summary；现有 `/api/inbox` 及归档列表会返回任务/自动化标题与正文快照，单条 read/archive 也仅校验 workspace+recipient。新增对抗用例先以 MySQL 失败复现：Bob 被移出私有项目后仍读到通知快照。现已让路由把当前 workspace principal 传入收件箱 service；任务通知通过 `routes.tasks_api._filtered_task_query` 复用任务可见 ACL，自动化通知校验 automation owner/collaborator，统一作用于当前列表、归档分页、count、read/unread、archive/unarchive、批量 read/archive。RED→GREEN disposable MySQL：项目撤权隔离 **1/1**；工作区成员撤权、Inbox 状态操作与 task/project/team 可见性组合 **18/18**；自动化协作者撤权隔离 **1/1**；`py_compile` 和 scoped `git diff --check` 通过。仍需补全用户自定义任务 status/priority/filter 及管理角色边界覆盖。当前长跑全后端 session `46888` 启动于本修复前，只能作基线，不能验收此变更；修复后的完整后端 MySQL 与浏览器验收待跑。
- **浏览器复验**：当前修复后再运行 `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/e2e/run_browser_acceptance.py`，隔离 MySQL + Chromium offline / online 各 **34 checks、passed=true、errors=[]**；离线与在线报告分别位于 `/tmp/agentflow-browser-acceptance-post-inbox-acl.log` 第 3、6 行。覆盖登录、Inbox 归档入口/切换、项目任务、任务详情、运行时页面、场景、工作区/Team/Project、保存视图、Agent 工作分页、对话标题、桌面与窄屏布局。浏览器 gate 已补；修复后完整后端套件仍待跑。

### 2026-11-21 · INB-01 跨工作区未读摘要与工作区提示点

- 新增 `GET /api/inbox/unread-summary`。以仍在 `WorkspaceMember` 中的工作区为范围，任务来源复用 `_inbox_query` 中的任务 ACL，自动化来源要求当前 owner/collaborator 权限；仅返回 `{workspace_id,count}`，不返回通知正文/标题，不可见或已撤权来源不计数。AgentFlow 一条 InboxItem 对应一个用户/任务，summary 按该合并模型计数；不伪造 Mutica 的 issue 内通知 newest-row 规则。
- App 工作区切换器读取该 API，在其他工作区有未读时显示状态提示点；页面重新聚焦刷新并每 30 秒轮询。未登录/无 active workspace 时清空状态，请求失败时不显示旧提示。
- TDD API 回归 `test_inbox_unread_summary_counts_only_currently_visible_workspace_items` 先因 404 失败，新增路由/服务后隔离 MySQL **1/1** 通过；覆盖另一个有效工作区任务计数、私有项目撤权通知不计数及响应不包含快照内容。`nav-groups.test.tsx` **37/37**；全前端 Vitest **60 文件 / 537 项**，typecheck、lint、production build 通过。
- 新 UI/API 工作树隔离 Chromium offline 与 online 各 **34 checks、passed=true、errors=[]**，报告 `/tmp/agentflow-browser-acceptance-inbox-summary.log` 第 3、6 行。完整后端 session `46888` 在 inbox ACL 和 summary 改动前启动，仍未结束；必须另跑当前工作树完整 MySQL 回归。

- 全量复验最终结果（2026-11-21）：exec session `51611` 正常结束，`Ran 1888 tests in 3833.088s / OK`，runner exit 0；检查 runner/unittest 进程均已退出，隔离 schema `af_test_1330768_b2e84a8f` 已不存在。此结果包含 dispatch optional leader fields、private Leader ACL 测试和 migration discipline 修复。

### 2026-11-21 · SEARCH-01 项目搜索当前浏览器验收

- 使用当前工作树运行 `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py`。runner 在独立 disposable MySQL schema 和隔离 Chromium 中依次执行 offline、online。
- 两种模式均 **35 checks、passed=true、errors=[]**，包含 `project-search-server-pagination` 与 `scene-canvas-save-and-list`。21 条项目搜索结果第一页显示 20 条、第二页显示余下 1 条；画布 Agent 节点拖入并保存成功。此次没有复现先前 online 画布节点拖入超时。
- 页面截图：`/tmp/agentflow-browser-project-search-page-1.png`、`/tmp/agentflow-browser-project-search-page-2.png`；JSON 报告：`/tmp/agentflow-browser-acceptance-project-search-final.log`。
- 此结果只证明上述浏览器路径，不代表全功能 Mutica 对齐。完整后端 MySQL 回归仍运行中；项目搜索仍有 workspace scope 与取消项目排序等源码差异，T09/T19 继续开放。

### 2026-11-21 · SEARCH-01 取消项目排序对齐

- Mutica `server/internal/handler/project.go` 为搜索结果增加 `cancelled_rank`：已取消项目降到活动项目之后，精确标题目标除外。
- 新 MySQL 用例先失败：较新的 `Release Alpha cancelled` 排在活动项目之前；修改后断言精确取消项目保留精确命中位置、非精确取消项目排到活动项目之后。
- 使用隔离 MySQL 运行 `tests.test_project_planning`：**12/12、55.844s、OK**；包括 ACL、分页、include_closed、项目场景授权和记忆空间测试。
- 当时长跑完整回归在排序代码变更前已启动，因此该全量进程不能验证此项，必须以后续针对当前代码的全量结果验收。

### 2026-11-21 · SEARCH-01 任务搜索评论命中

- Mutica issue search 把非删除评论纳入候选，并在 title/description 之后按相关度排序；AgentFlow `/api/tasks?q=` 原来只查询 title、description、creator、assignee。
- 新增隔离 MySQL 集成用例，先因 comment-only 查询无结果而 RED。实现后使用 `EXISTS` 关联 `work_item_comments`，限制 `deleted_at IS NULL`，在现有 `_filtered_task_query` 内追加条件，让原来的 workspace 和项目/Team/个人任务可见 ACL 继续约束任务集合。LIKE 输入按字面字符转义，且列表结果不返回评论正文。
- 用例覆盖 Alice 私有项目任务的 comment-only 命中、Bob 搜索看不到 Alice 的私有任务、软删除评论不作为命中。MySQL **1/1** 通过；共用该查询的任务团队 ACL + grouping/facets 模块 **15/15** 通过。
- **尚未完成 Mutica 评论搜索语义**：没有 `match_source`/评论片段，也没有将评论命中排在标题/说明之后的专用搜索排序；当前列表沿用用户所选的任务排序。尚未对高评论量任务的相关查询计划/延迟做对照测量，因此此改动不能据此关闭 SEARCH-01。完整 MySQL 套件早于此改动启动，需待终态后重新运行当前工作树全量。

### 2026-11-21 · 搜索改动后的完整浏览器烟测

- 在项目取消项排序和任务评论命中实现后，当前工作树隔离 Chromium + disposable MySQL 再跑 browser acceptance：offline / online 均 **35 checks、passed=true、errors=[]**。项目服务端分页搜索、场景画布保存等完整 UI 路径均通过。
- 报告 `/tmp/agentflow-browser-acceptance-search-comments-final.log`。该脚本本身未专门输入评论关键词；评论搜索行为由 `tests.test_task_comment_search` 的隔离 MySQL API 集成用例覆盖。
- 后端 full suite 仍早于两项搜索修复启动；必须在其真实终态后按当前工作树再完整回归。

### 2026-11-21 · Project workspace 边界审计与请求缓存隔离

- Project workspace 审计为只读，无业务库查询或变更。`Project` / `ProjectMember` 没有 `workspace_id`；`WorkItem.project_id` 是无外键的 nullable integer，没有复合 workspace 约束；当前 project 所有权 ACL 仅 owner/public/member。`projects_api.py` 创建时不读取工作区。Project lookup 横跨 routes/services 十余模块，异步执行、项目记忆/挂载、文件操作和场景调用都需要同边界复核。存在跨 workspace task references 的可能，数量尚不清楚；迁移前要执行仅输出聚合计数的只读冲突审计。不能将全部旧项目默认为 workspace 1。
- 前端 `workspaceContext.ts` 在 global fetch 注入 `X-Workspace-ID`，但 `utils/requestDedup.ts` 的 key 原只含 method+URL，`/api/projects` 同 URL 在 workspace 切换的 5 秒缓存期可复用旧响应。新测试先 RED，修复后 `request-dedup.test.ts` **13/13**、typecheck 通过；缓存 key 对同源 `/api/*` 请求加入当前 workspace ID，外部 URL 不分区。
- Project workspace schema/ACL 迁移仍需分阶段：先数据冲突审计和冲突处置规则，再 nullable expand/backfill/校验/NOT NULL，随后中央 workspace ACL resolver 和 async run recheck，最后 UI/store/缓存及跨 workspace 拒绝矩阵。当前只修了 cache 隔离；项目仍无 workspace scope。

- **当前运行库只读聚合结果（2026-11-21）**：2 projects；0 task rows 引用 project；0 project-member rows；两个 project owner 各有 1 个 workspace；2 memory spaces 均关联其 project，space owner 也在 project owner 的唯一 workspace。`project_resources`、`project_file_operations`、含 `project_id` 的 conversation 均为 0。查询只输出计数，未读取项目名称/正文且未写库。该结果只描述当前运行环境，迁移对其他部署仍须检测每个 project 引用 task 的 distinct workspace 数、owner workspace cardinality、成员与空间归属；任何多值/无归属必须 fail-closed，不能假定同一数据形态。
- workspace-aware request cache 修改后前端全套 **61 文件 / 541 tests** 通过，`npm run typecheck`、`npm run lint`、`npm run build` 退出码 0。

### 2026-11-21 · Project workspace scope implementation started

- Full frontend suite and build were green (61 files / 541 tests; typecheck, lint, production build exit 0) before starting backend workspace isolation.
- Current deployment read-only audit found 2 projects, 0 task references, no project members/resources/file operations/project conversations; each owner has one workspace and both project-linked memory-space owners belong to that workspace. This is not a migration assumption for other installations.
- Project workspace plan preflight: Task 1 owns additive schema/backfill; Tasks 2-4 consume `Project.workspace_id` through ACL, task references and async services; Task 2 central predicates feed Tasks 3-4; Task 5 cache/UI is largely independent but depends on route workspace behavior; Task 6 runs integrated regression. Ruling: ambiguous or missing ownership mapping aborts migration, rather than defaulting to workspace 1, because project workspace is a security boundary. Operator remediation is the cost of avoiding data leakage.
- Implementation is on the existing user-authorized parity worktree (about 499 modified/untracked paths); no reset or cleanup was performed. The initial all-backend MySQL run predates recent search changes and is baseline only.

### 2026-11-23 · Project workspace scope integration acceptance

- Project migration Task 1 completed with disposable MySQL verification. `m140_project_workspace_scope` validates existing Project task/conversation workspace references and installs composite workspace foreign keys. Central Project access predicates now require live workspace membership, and explicit selected workspace is carried into async memory checks and scene execution.
- Focused backend evidence: migration module **76 tests OK**, task/project reassignment **3/3**, project/team authorization **9/9 across initial run and corrected fixture rerun**, and executor with an explicit workspace for a multi-workspace caller **1/1**. Project deletion FK regression and linked history preservation passed; workspace revocation during an in-flight run passed.
- Current Chromium browser acceptance on disposable MySQL passed in both offline and online modes: **36 checks per mode, `passed=true`, `errors=[]`**. This includes workspace switch isolation, project list/search pagination, project task/detail, scene save and project invocation, durable offline queue, online deterministic local CLI result, knowledge mount/revocation, task detail surfaces, and mobile scene card layout.
- Browser-driven debugging found a real context loss: `execute_scene` reloaded the caller from auth storage but omitted the workspace selected at the HTTP boundary. The executor now preserves the explicit workspace before project authorization, then rechecks live membership before persisting the run. Separate harness defects (pagination locator, switch-back ID, stale runtime heartbeat, revoked test owner membership) were corrected and documented by failed runs before final passes.
- These are workspace-boundary and browser integration results, **not full Mutica feature parity**. Project route/nested-resource and async service ACL matrices are still open, along with the broader parity items and the other implementation-plan tasks.

### 2026-11-23 · Project API route boundary matrix

- Added MySQL cross-workspace route coverage for Project list/search/detail, member/resource/memory reads, parse/invoke, Project/member/resource/memory writes, and non-mutation after denial. The same route test proves positive Project create/update/delete and nested reads while the owner selects the Project's actual workspace.
- Public and explicit ProjectMember read cases succeed only when the viewer selects the Project workspace; selecting another workspace returns 404. Team assignment/leadership still does not implicitly grant private Project access.
- `tests.test_team_project_authorization_mysql`: **11/11 OK** before the final positive-path extension; the extended route matrix then passed **1/1** separately. This evidence closes the plan's first Task 2 route-matrix checklist item, but not the complete nested-route audit or Task 2 as a whole.

### 2026-11-23 · Task metadata catalog workspace isolation

- **发现**：用户是另一工作区 Project 的显式成员时，`/api/tasks/labels` 和 `/api/tasks/properties` 会通过 `available_scopes` 把该 Project 的标签名和自定义属性名带入当前工作区响应。任务实体本身按 workspace 筛选，但元数据目录绕过了这层边界。
- **修复**：`available_scopes` 现在按调用者选中的工作区列出 Project scopes；内部无显式工作区的调用只在唯一 WorkspaceMember 可确认时推断，admin 目录也限制在选中工作区。Team scope 语义保持不变。
- **RED→GREEN**：新增 `test_task_metadata_catalogs_do_not_leak_projects_from_another_workspace`，首次执行按预期失败并返回跨工作区标签 canary；修复后验证默认工作区隐藏、切至目标工作区后授权成员仍能看到两类目录。目标测试、bounded-scope 兼容测试、撤权竞态目录测试 **3/3 OK**；`tests.test_task_project_reassignment` **4/4 OK**，均为 disposable MySQL。随后扩展隔离用例覆盖 task list、project filter、project groups、project facets 和 project-linked task creation：默认 workspace 隐藏外部项目及任务并拒绝外部项目筛选/创建；切到目标 workspace 后授权成员仍可查询并创建归属匹配的任务，扩展用例 **1/1 OK**。
- **剩余**：此修复与测试关闭元数据目录和 task read/query 的部分 workspace ACL 叶项；创建/跨项目重指派/项目 workspace 变化后的任务引用、完整筛选交叉矩阵、T15/T18 全实体关系或 Mutica 全量对齐仍未完成。
- **兼容回归**：完整 `tests.test_task_metadata` **22/22 OK**（disposable MySQL），覆盖标签/typed properties、筛选、排序、facets/groups、保存视图、catalog bounded queries 和中途撤权响应。

### 2026-11-23 · 对话 Agent 项目工具 workspace 归属

- **发现**：对话 Agent 的 `list_projects` / `get_project` 使用 owner-only helper，未限制当前 workspace，测试复现用户在默认 workspace 通过 Agent 看到其第二 workspace 项目名称。内部直接调用项目创建 handler 时只传 `state.user`，没有通过 `_workspace_user` 所需的 workspace principal，导致真实创建路径无法正确保留用户所选 workspace。
- **修复**：项目列举/读取改用 workspace-aware `Project` 可见性（owner/public/member）；项目任务查询显式限定 WorkItem workspace，并要求 `can_use_project`（项目公开只读不开放任务数据）。`_request(user, db)` 重新验证 live workspace membership，并同时注入 `user` 与 `workspace_user`，所有直接调用 API 的 Agent 工具都复用该上下文。
- **新增撤权门禁**：每次 Agent 工具调用在读取/写入前重新验证当前 workspace membership，避免长时间模型生成期间成员资格被撤销后仍可操作。
- **RED→GREEN**：新增 `test_project_chat_tools_follow_selected_workspace_and_create_with_its_context`，首次运行复现跨工作区项目列表泄露；新增撤权用例首次运行证明成员被移出后旧 actor 仍能读取。聚焦跨工作区、撤权、sender 权限回归 **3/3 OK**；改动后整个 `tests.test_public_agent_chat_tools` **36/36 OK**（disposable MySQL），包含聊天消息真实触发工具和工具/场景交接路径。对应 py_compile 与 `git diff --check` 通过。
- **范围限制**：此证据覆盖对话 Agent 的 Project 读、Project 任务读和创建项目 workspace context；其他 Agent 工具/资源类型及场景/异步调用仍需独立 ACL 与运行恢复验收。

### 2026-11-23 · Project 指标工作区隔离

- **发现**：`/api/metrics/project/{id}` 与 `/api/metrics/project/{id}/breakdown` 仅按项目 owner/member/public 检查，没有当前 workspace 约束；MySQL 用例复现 Alice 在默认工作区可以读取她第二工作区私有项目的指标（HTTP 200）。扩展用例还复现项目排行榜泄露项目 ID/名称，以及实体聚合页从会话 `tool_name` 泄露项目名称。
- **修复**：项目指标查询解析并验证当前工作区成员身份，Project lookup 同时要求 `Project.workspace_id` 匹配；访问条件复用 `can_read_project`。排行榜和实体聚合页共用可见项目 ID 子查询，在 SQL 聚合/Top N 前限制工作区和项目可读范围。Admin 查看 Project 指标也须选择其成员所属工作区；非 Project 的全局 admin metrics 语义未改变。
- **RED→GREEN**：新增 `test_project_metrics_are_scoped_to_the_selected_workspace`，验证错误工作区的实体指标/项目分拆均 404，排行榜和聚合页隐藏外部项；选择正确工作区后指标读数正确、分拆可用且两个聚合接口包含授权项目。该用例与 `tests.test_metrics_owner_isolation` 全模块 **7/7 OK**（disposable MySQL）。

### 2026-11-23 · Project 知识/记忆/文件服务回归

- 首轮四模块回归暴露 `tests.test_project_file_operations` 的三个裸服务夹具缺少 WorkspaceMember：owner Alice 未加入 Project 所在工作区；“只读不能创建文件”用例也未把 Bob 设为该 Project 的显式成员。这是测试前提失效，服务正确 fail-closed。
- 修正夹具使 owner/member 都是工作区成员，并将 Bob 设为 ProjectMember，保留“有项目读取权限但无 `project:write`”的本意。修复后 `test_project_file_operations` **4/4 OK**。
- Async file operation review (2026-11-23): RED tests reproduced that a queued request still disclosed decrypted content after its requester lost WorkspaceMember, and completion still persisted success after ProjectMember revocation. `claim_next` and `complete` now reload the active requester, require current `project:write`, workspace membership and project-use access. Revoked queued work is failed before content disclosure; revoked completion is failed with no result persisted and an explicit manual file check note (the executor may already have performed the external write). Service module now passes **6/6** on disposable MySQL.
- Main executor queue review (2026-11-23): RED reproduced that `claim_next` silently skipped a queued task after its originator lost workspace membership, leaving it queued forever. Definite caller/context revocation now transitions it to `cancelled/context_revoked`, stores a finish timestamp and cancellation event; temporary runtime/capability misses continue to wait in queue. Five focused claim/runtime MySQL cases passed (normal bound claim, revocation cancellation, prompt build failure, prompt-source revoke race, offline/mismatched CLI); complete executor queue/runtime matrix remains open.
- Task-to-Project workspace ACL closure (2026-11-23): added a live ProjectMember-revoke regression: the former member immediately loses task detail/list/project filter/facet/group access, status mutation returns 404, and the task remains unchanged. Full `tests.test_task_project_reassignment` passed **7/7** on disposable MySQL. Combined with the task/project composite FK, workspace-filtered project selectors, and prior task metadata ACL/race matrix (**22/22**), this closes the Project workspace plan's Task 3 assertions; it is not full product parity.
- Memory/knowledge mount service verification (2026-11-23): combined run exposed five stale direct-call fixtures in `test_resource_visibility` that populated only `request.state.user`; project routes now correctly require a workspace-validated principal. Updated the fixture with the default-workspace principal. `tests.test_resource_visibility` then passed **14/14** on disposable MySQL; `tests.test_knowledge_source_mounts` also passed all cases in the combined run. Other full Task 4 project-linked service matrices remain open.
- Frontend integrated verification (2026-11-23): initial parallel run passed **540/541** but the automation ledger pagination case exceeded its 20s timeout under concurrent frontend build/typecheck/lint and MySQL tests. It passed alone in 8.4s; after avoiding concurrent heavy jobs, full Vitest passed **61/61 files, 541/541 tests**. The task-detail test mock was corrected to return the actual `/comment-preview` response contract; targeted rerun passed without the prior `undefined.map` unhandled error. `npm run typecheck`, `npm run lint`, and `npm run build` all exited 0. A focused runtime-discovery test still prints React Testing Library `act(...)` warnings while passing; no application assertion fails, and this warning remains a test-harness cleanup item.
- 重新运行 `tests.test_knowledge_source_mounts`、`tests.test_project_memory_documents`、`tests.test_project_file_operations`、`tests.test_project_file_operations_api` 四模块，disposable MySQL **20/20 OK**。

### 2026-11-23 · Task-to-Project workspace 重指派边界

- 扩展 `test_task_project_reassignment`：在 Project 仍被 Task 引用时，直接变更 Project.workspace_id 必须触发 MySQL composite FK 拒绝；先把无引用 Project 迁到第二工作区后，原工作区任务 API 重指派返回 404，直接 ORM 更新也被 composite FK 拒绝。
- 同一跨工作区矩阵验证任务详情、状态更新、项目筛选、facets、分组、创建和重指派均不泄露外部工作区数据，拒绝后 Task 状态/Project 关系未变化；切换到所属工作区后成员仍可合法查询与创建。
- `tests.test_task_project_reassignment` 全模块 **6/6 OK**，disposable MySQL。该项关闭任务与项目工作区变化/重指派的聚焦叶项；Task 所有筛选交叉、成员撤权与所有 service/async 写路径仍未全面收口。

### 2026-11-23 · 场景来源会话 workspace 传递

- 场景上下文回归发现并修复一个真实误拒：项目对话的持久来源会话已携带工作区，但 `execute_scene` 在项目 ACL 校验前没有把它附到调用者身份；多工作区用户因此无法从该会话显式触发项目场景。
- `execute_scene` 现在在来源会话 owner/context 校验后，将该会话的 workspace 用于 Project ACL 检查；`can_read_project` 仍会检查当前 WorkspaceMember，后续执行路径也再次验证成员资格。
- 将场景测试夹具修正为 Project 与来源 Conversation 同属第二工作区，且先 flush Project workspace 更新以满足复合 FK。相关真实场景用例由失败转通过；来源会话项目知识、公开场景不可借上下文、多工作区显式 workspace、HTTP 授权和在途记忆撤权 **5/5 OK**（disposable MySQL）。
- 2026-11-25：项目创建 Git/本地目录资源绑定、Agent 配置页移除无效占位、Hermes/DSH 失败回退 Codex 后，完整 disposable MySQL 后端回归 **1940 tests / 1833.664s / OK**；前端全量 **61 files / 544 tests**，并在最后项目列表交互修正后重跑相关页面 **11/11**、typecheck/build 通过。隔离 Chromium offline/online 两种浏览器验收均 `passed=true`、`errors=[]`。这证明当前代码回归通过，不关闭 T09/T15/T18/T19：Mutica 全叶项分母与跨实体运行时/权限差异仍未封口。
- 2026-11-26：WSP-04 对照 Mutica `DeleteWorkspace` handler 与 AgentFlow SQLAlchemy metadata。Mutica 删除要求 workspace owner，事务内锁 workspace/chat sessions/task owners，清理任务与关联明细、chat、comments、automation、scene、approval、integration/plugin/agent/runtime/project/administration rows；提交后通知 runtime/daemon、删除对象存储附件。AgentFlow 当前 metadata 中直接绑定 `workspace_id` 的表有 14 个：`work_items`、`projects`、`conversations`、`automations`、`automation_runs`、`automation_deliveries`、`human_approvals`、`notification_preferences`、`scene_runs`、`task_status_catalog`、`im_bindings`、`workspace_members`、`workspace_invitations`、`workspace_share_links`；其中 `im_bindings`、`scene_runs` 没有 workspace FK，其余主要是 RESTRICT/CASCADE。该列表只覆盖 ORM 的直接列/FK，不含经 project/agent/runtime 外键链入的叶表；下一步必须继续展开叶表与异步 run/文件对象清理，并处理 owner-scoped Agent/Tool/KnowledgeSource 等共享引用，不能把此表当作可直接 DELETE 清单。
- 2026-11-26：继续做 ORM 外键图遍历，发现从 `workspaces` 可沿 FK 到达 **29 张下游表**。第二、三层包含 `chat_events`、`chat_runs`、`messages`、`memories`、`memory_spaces`、`project_file_operations`、`project_knowledge_source_mounts`、`project_resources`、`project_members`、`rule_versions`、`agent_memory_space_mounts`、`agent_rsi_memory_mounts`、`rsi_memory_run_snapshots` 与记忆文档/分块/条目。多条关系为 `NO ACTION/RESTRICT`，删除顺序必须先清 chat run/message、rule version、文件操作、memory mount 等叶子，再删根；另有无 FK 的 `im_bindings`/`scene_runs` 以及不以 `workspace_id` 建模的 Agent/Tool/KnowledgeSource 归属，ORM 图本身仍不覆盖。此为静态模型图，不代表数据库全表清理验证；下一步将与数据库实际 FK/无 FK 业务键做差集，并补齐任务/运行/外部对象的非 FK 依赖。
- 2026-11-26：已从正在运行的 AgentFlow MySQL `agentflow` 只读查询 `information_schema`（仅 schema，未读业务行），确认实际 schema 有 14 张含 `workspace_id` 的表，且从 `workspaces` 沿实际外键到达 29 张下游表，与静态图总数一致。实际 schema 再证实 `im_bindings.workspace_id`、`scene_runs.workspace_id` 无 workspace FK；`scene_runs` 下的 `scene_node_runs/scene_node_tool_receipts` 又有自己的级联链，不能遗漏。实际图中 workspace、projects、automations、automation_runs/deliveries、conversations、human_approvals、work_items 有 RESTRICT 关系；额外 `NO ACTION` 叶关系包括 `automations→rule_versions`、`conversations→messages/chat_runs/memories`、`messages→chat_runs`。schema 枚举与 ORM 外键名有少量重复复合约束表现差异，后续以数据库实际约束作为实施顺序依据。当前仍缺无 FK 业务键/活动 run /对象存储关联核对，因此未写删除代码。
- 2026-11-26：继续只读枚举当前 MySQL 中 91 个 workspace/project/agent/conversation/task/run/resource 标识列及文件/path/url/object 列。确认需要显式 workspace/task 级清理的非 FK 业务键包括：`work_item_comments`、`work_item_status_events`、`work_item_action_receipts`、`work_item_label_links`、`work_item_property_values`、`work_item_run_leases`、`work_item_runs`、`work_item_subscriptions`、`inbox_items.work_item_id`、`automation_runs.task_id`、`automation_deliveries.run_id`、`human_approvals.task_id/agent_id`、`scene_runs.workspace_id/project_id`、`scene_node_runs` 的 agent/conversation/message ids、`im_bindings.workspace_id`、`team_agent_members.agent_id`、`scheduler_queue.task_id`、`trace_spans` 的 agent ids；其他 JSON 引用包括 `app_users.project_ids`、`orchestration_instances.agent_ids`。这些字段的类型/命名只证明候选依赖，删除前仍需追踪每个写入点和运行中状态语义。文件对象列位于 `knowledge_sources.file_path`、`memory_space_documents.file_path`、`project_file_operations.relative_path`、`project_resources.url`、`tools.files_json` 等；不能仅删 DB 行，必须查对应储存路径与对象清理账本。此差集未读业务记录。
- 2026-11-26：运行取消协议核对发现 workspace teardown 不能只更新 Automation 状态：`AutomationRun` 没有 `cancel_requested_at`/lease fencing 字段，dispatcher `_claim` 仅按 queued/failed 状态领取，执行入口向 Agent 发送消息后直接 defer/finish，worker 没有 workspace delete cancellation checkpoint。SceneRun 有 cancel request/checkpoint；ChatRun 有 stop/event；WorkItemRun 有 cancel request，但都需由 workspace delete 批量按 workspace 触发，且 chat queue 的内存 cancellation event 要在 DB commit 后 signal。自动化在 Mutica 语义下需新增持久 cancellation/fencing 并在发送 Agent 消息及终结记录前复核，避免删除后续写/重放。当前未改代码，待删除资源策略确认后与事务方案一起 TDD。


### 2026-11-26 · SceneRun/workspace 删除竞态围栏与 IM 绑定误删修正

- Mutica `DeleteWorkspace` 先锁 workspace，依赖新会话/任务的 workspace FK 让 admission 等待或先提交；审查 AgentFlow 后发现 `scene_runs.workspace_id` 无 FK，且 `execute_scene` 在成员检查与 run 持久化间不锁 workspace，能在 delete 活动 run 检查后并发写入 queued run。
- 新增 migration 142：先拒绝带孤儿的旧 scene_runs，再加 `scene_runs.workspace_id → workspaces.id ON DELETE RESTRICT`。Scene executor 在通过 membership 检查后锁 workspace 行并复核仍存在；与 DELETE 共享锁顺序：run admission 先取得锁则 DELETE 后续看到 queued run 并返回 409，DELETE 先取得锁则 admission 等待后干净失败。两个 RED→GREEN MySQL 用例覆盖 missing workspace FK 与锁竞争；workspace API + migrations + scene executor + chat archive **150/150**。
- 同一删除审计发现 `im_bindings.workspace_id` 实际是外部 IM provider workspace/tenant 字符串，而非 AgentFlow 数字 workspace ID。旧 delete 语句会碰巧删除同值的外部绑定。新增 RED→GREEN regression 后移除了该错误删除；workspace API + channel binding permissions **60/60**。
- migration/SceneRun 围栏版全后端 **1947 tests / 1897.236s / OK，exit 0**；随后一行 IM 清理修正的定向 MySQL 和 Chromium 双模式验收均通过。最终版全后端 disposable MySQL **1948 tests / 1901.730s / OK，exit 0**；runner 随后自动删除本轮 `af_test_*` schema。
- 当前 workspace API 不拥有 Mutica 式 workspace-scoped runtime/daemon 表；AgentFlow 的 runtime/Agent 和 IM channel identity 是 owner/channel scoped 且可能跨 workspace 共用。删除时保留这些实体是避免破坏共享资源的有意边界；WSP-04 仍需将该关系模型差异、daemon 通知替代语义、未 FK worker 引用和 admission 全矩阵纳入 parity 审计。

### 2026-11-26 · WSP-04 上传文件清理重试与全量验收

- 新增 migration 141 和无 workspace 外键的 `workspace_file_cleanups` 清理账本。删除工作区时先在同一事务登记其项目记忆空间上传路径，再删 workspace 私有数据；提交后立即尝试安全删除。临时 I/O 错误不会丢掉引用，后台每 30 秒以 `FOR UPDATE SKIP LOCKED` 领取并重试；成功（含文件已不存在）后移除 ledger row。文件路径会重新解析并限制在 `MEMORY_UPLOAD_ROOT/<memory_space_id>/`，路径越界/符号链接不会触碰根目录外文件。项目绑定的 Git/本地目录资源是外部执行资源，不随工作区清理。
- RED→GREEN 用例模拟 `unlink` 临时失败，验证 API 仍完成数据库删除、ledger 持久保留且累计 attempt，随后成功重试并确认文件与 ledger row 均消失。workspace API + 全 migrations 组合 **101/101**。
- migration/worker 改动后的完整 disposable MySQL backend suite **1945 tests / 1929.514s / OK，exit 0**。全量 Chromium 浏览器验收 offline 与 online 均 **37 checks、`passed=true`、`errors=[]`**，包括 owner 删除确认与删除后切回原 workspace。前端未改动，继续引用近期全量 61 files / 546 Vitest、typecheck/build 通过结果。
- WSP-04 仍不关闭：AgentFlow 当前没有 Mutica 那种对象存储附件/daemon 生命周期；共享 Agent/Team/KnowledgeSource 的归属策略、workspace delete 与 worker admission 的并发 fencing、其余无 FK 引用仍需逐项验证。

### 2026-11-26 · WSP-04 首轮删除实现与运行时回退实测

- 实现 `DELETE /api/workspaces/{id}`：只允许 owner，默认 workspace 返回 400；检测 queued/running ChatRun、WorkItemRun、SceneRun、AutomationRun 并返回 409，避免在 worker 仍可能写入时删根记录。事务内清除 workspace tasks 与子表、对话和 run、消息快照、scene nodes、automation ledger、项目关联/记忆空间文档与 chunks、审批/通知偏好/成员与分享邀请；保留 Agent、Team、KnowledgeSource 等共享实体。首轮曾把外部 IM 身份表 `im_bindings.workspace_id` 按数值相等误当 AgentFlow workspace ID 删除；见 2026-11-26 后续审计，该误删已修复并以 workspace/channel 60/60 回归。实际 MySQL 外键核对补出 `rsi_memory_run_snapshots.agent_message_id` 与 `memory_space_document_chunks`，均已在删除其父消息/记忆空间前清理。文档文件在 DB commit 后清理。
- 设置弹窗仅 owner 显示“删除工作区”，展示数据范围并要求确认；API 409 会在弹窗显示具体阻塞原因。
- disposable MySQL `tests.test_workspaces_api` **22/22 OK**，包括 owner/默认工作区门禁、活动 ChatRun/Automation 409、任务/项目/记忆文档/自动化/成员/状态目录删除；WorkspaceSettingsDialog **3/3**；`tsc --noEmit` 与 production build 通过；本轮前端全量 Vitest **61 files / 546 tests** 通过。 随后当前完整后端 disposable MySQL 回归 **1944 tests / 1867.542s / OK，exit 0**；浏览器验收 offline 与 online 两种隔离模式均 `passed=true`、`errors=[]`，包含 owner 删除确认、目标工作区消失及自动切回原工作区。
- 仍未视为 WSP-04 完成：Mutica 还会清理 runtime/daemon 与对象存储附件；AgentFlow 尚未给 `project_file_operations`、local_directory checkout、上传对象以及其它无 FK 外部引用建立统一删除策略，也未完成 delete 与 worker admission 的全竞态测试。当前 endpoint 采用 active-run 409 作为保护，需进一步核验对所有 worker 的 fencing；不可部署级宣称等价。
- Hermes/DSH → Codex 回退代码原已接在 `chat_service._generate` 的 CLI/provider 调用路径；`tests.test_chat_runtime` **8/8 OK**。另用本机真实 Codex CLI 走 `_fallback_to_codex` 注入 Hermes 故障完成冒烟，结果为 `reply=OK, runtime_fallback_from=hermes, cli=codex`。本机未发现独立 `dsh` 命令；随后将真实 runtime-exec 的 DSh 模板在子进程中注入 `/bin/false {prompt}`，实际验证 `_generate` 捕获非零退出并调用真实 Codex，返回 `reply=OK, runtime_fallback_from=dsh, cli=codex`。这验证故障处理链与真实 Codex 接手，不代表 DSh 本体安装/成功路径；Hermes 同样有 8/8 mock 回归和真实 Codex fallback provider 冒烟。

### 2026-11-25 · workspace 删除与在线聊天准入竞态

- **根因与复现**：DELETE 已锁住 workspace 并完成 active ChatRun 检查时，在线同步聊天此前只锁 Conversation，不请求同一 workspace 锁；`begin_online_chat_run()` 因 ChatRun 本身没有 workspace FK，仍可在删除事务持锁期间提交 queued/running 记录。RED MySQL 并发测试确认 admission 在父行锁期间提前完成。
- **实现**：新增 `services.workspaces.lock_workspace_for_admission()`，作为和删除相同的 workspace 行锁准入点。在线 ChatRun admission 先读取会话 workspace，再按 workspace→conversation 顺序锁行；普通消息在锁 workspace 后才锁/创建 Conversation，新会话首次提交后重新取得 workspace 锁，覆盖创建与运行记录分开的事务窗口。若删除先提交，admission 等待后因 workspace 不存在拒绝，不触发模型执行。
- **验证**：`tests.test_workspaces_api.WorkspacesApiTests.test_online_chat_admission_waits_for_workspace_delete_lock` RED→GREEN，验证持锁时 admission 阻塞、删除 workspace/conversation 后不生成 ChatRun；workspace API + chat queue + chat runtime disposable MySQL **52/52 OK**；`py_compile` 与相关文件 `git diff --check` 通过。
- **未结项**：task run 的本机/remote executor claim 与 workspace 删除的行锁序尚未覆盖；AutomationRun 有 workspace FK，插入受 InnoDB 父键锁保护，但已有 queued run 被 worker 转 running 与删除之间仍需 fencing 核验。故 WSP-04/T08 继续开放；修改后全后端、Chromium 需重跑。

### 2026-11-25 · 释放恢复中 ChatRun 的 workspace 准入锁

- **失败复现**：锁释放版第一次全后端 disposable MySQL **1949/1949 OK**，但 online Chromium 37 checks 在长时间场景执行期间重新添加 KnowledgeSource owner 的 workspace membership 时返回 500。server.log 的根异常为 MySQL `1205 Lock wait timeout`，等待 `INSERT workspace_members`。
- **根因**：排队 ChatRun worker 恢复既有消息时，`ChatService._send_message_impl()` 先拿 workspace→conversation admission locks；该 ChatRun 在进入恢复路径前已由 queue worker 持久标成 `running`，足以令 workspace DELETE 返回 409，因此不必将 workspace 行锁跨越 provider/场景长执行保留。旧恢复路径没有提交，导致后续成员管理事务持续等待。
- **修复**：恢复路径验证 user/agent message 与输入匹配后立即提交，释放 admission 与 conversation 行锁；持久 ChatRun 的 running 状态负责阻止 teardown。在线 Chromium 重跑 **37 checks、`passed=true`、`errors=[]`**，覆盖长时间 Project→Scene 期间恢复成员访问、KnowledgeSource 撤权与不发布迟到结果。workspace API + chat queue + chat runtime disposable MySQL **52/52 OK**。
- **全量状态**：该全后端 1949/1949 结果早于本次锁释放改动；当前最新代码的完整 backend suite 尚待重跑。offline Chromium 在锁释放改动前 37/37 通过，最新代码的 offline+online 双模式仍需合并复验。

### 2026-11-25 · AutomationRun claim 与 workspace 删除竞态

- **根因与 RED 复现**：DELETE 锁住 workspace 后先检查 `AutomationRun.status=running`，但 `automation_executor._claim()` 之前只按 queued/failed 状态原子更新 run。已有 queued run 可在删除事务持有 workspace 锁时直接变成 running，绕过 active-run 检查。MySQL 并发用例在 workspace parent row 持锁时观察到 `_claim()` 立即完成，确认竞态。
- **修复**：`_claim()` 先读 run 的 workspace_id，再调用 `lock_workspace_for_admission()` 获取父行锁，之后才更新子 run。与 DELETE 共用 workspace→AutomationRun 锁序；如果 DELETE 先提交导致 workspace 消失，认领返回 false，不启动已经被删除的 run。
- **验证**：并发测试通过等待 DELETE 锁、事务内清理 queued run/automation/member/workspace、解锁后确认 worker 不认领；原有 running AutomationRun 删除阻断用例仍通过。workspace API + automation 模块 **82/82**；`py_compile` 与 `git diff --check` 通过。最终 disposable MySQL 全后端 **1950 tests / 1872.518s / OK / exit 0**。
- **浏览器验收**：最新代码 offline + online 各 37 checks，`passed=true`、`errors=[]`。第一次 offline 尝试在场景 Agent 节点 `boundingBox()` 发生一次 30 秒 locator timeout；同命令完整重跑后 offline 场景创建/保存及在线 Project→Scene 路径均通过，未复现，按一次 flaky 运行记录。此处未改 UI 代码。
- **剩余**：Task/WorkItemRun worker claim 与 workspace delete 的锁序仍未覆盖；Mutica runtime/daemon invalidation 和 workspace 外部引用清理仍未对齐，因此 WSP-04 继续 partial，不能据此宣称全 Mutica parity。

### 2026-11-25 · WorkItemRun 本机与远程 claim 删除围栏

- **根因与 RED**：本机 `execute_queued_task_run()` 与远程 executor `claim_next()` 均能将 queued WorkItemRun 置为 running，但此前没有显式经过 workspace admission lock。新增远程 MySQL 回归先确认 worker 没有请求共同准入锁（RED）；本机回归以 workspace 不存在拒绝准入，确认旧 worker 不调用该门禁（RED）。
- **实现**：两个执行入口只在授权、状态和 prompt/source 预检完成后，转态前锁 workspace；workspace 已删除则拒绝运行。本机与远程均保持 teardown 的 workspace→task-run 锁序。远程候选查询改为非锁定读取，避免先锁 task/run、再等待 workspace 时与 teardown 形成反向锁序；最终 queued→running CAS、lease 创建和状态提交仍是原子事务。
- **并发证明**：MySQL 远程回归持有 workspace 锁并启动 claim，确认它请求准入锁且阻塞；随后事务删除 queued run、task、成员和 workspace，解锁后 worker 返回空 claim，run 不会交给 CLI。远程 claim + collab task execution **86/86**；原 automation/workspace 定向 **82/82** 仍通过。
- **最终验收**：全后端 disposable MySQL **1952 tests / 1880.680s / OK / exit 0**；Chromium offline 与 online 各 **37 checks、`passed=true`、`errors=[]`**；Python compile 与 `git diff --check` 通过。
- **剩余**：普通 WorkItemRun 入队（而非 claim）与 workspace teardown 的 fencing 还未核对；WSP-04 仍缺 runtime/daemon invalidation 和剩余资源引用策略，不因此关闭。

### 2026-11-25 · WorkItemRun 创建与 workspace teardown 准入

- **根因与 RED**：除了 worker claim，`record_run()` 和 `queue_child_barrier_wakeup()` 还有两个直接插入 `work_item_runs` 的路径；该表没有 workspace/task 外键锚点，workspace 删除可在 active-run 检查或显式 run 清理后遇到迟到插入。旧代码在工作区不存在时仍能创建孤儿 run，两个定向回归均先 RED。
- **修复**：`record_run()` 在任何自动 flush 前锁所属 workspace；自动派发在改变任务状态前锁 workspace，指派启动在把 Agent 状态设为 running 前锁，阶段屏障在创建 run/comment 前锁。workspace 删除先提交时，新的 run 创建被拒绝；并发删除先拿 parent lock 时，run admission 等待并失败关闭。
- **验证**：定向 executor/task/workspace 套件 **131/131**；评论/worker/workspace 组合 **144/144**；子任务屏障/真实不存在 workspace 的 run 创建检查 **18/18**。最新完整后端 **1956 tests / 1850.460s / OK / exit 0**。Chromium offline/online 各 **37 checks、`passed=true`、`errors=[]`**；compile 与 `git diff --check` 通过。
- **剩余**：尚未核对 workspace 删除期间评论/订阅/所有无 FK 子表的迟到写入，也未实现 Mutica runtime/daemon invalidation 和外部引用清理矩阵；WSP-04 仍 partial。

### 2026-11-25 · Workspace 删除时清理 queued runs

- **Mutica 对照**：`DeleteWorkspace` 在锁定 workspace 后事务清理任务队列、聊天、automation、scene 等私有记录；提交后通知 workspace runtimes/daemon 失效。AgentFlow 的 workspace DELETE 已显式删掉各类 queued run，但旧前置门禁将 ChatRun、WorkItemRun、SceneRun 的 `queued` 与 `running` 同样视作活动，导致本来能安全随 workspace 删除的队列被 409 阻断。
- **RED**：新增隔离 MySQL 测试，在同一 workspace 同时写入 queued ChatRun、WorkItemRun、AutomationRun、SceneRun，断言 DELETE 成功且这四类 run 记录均清除。旧实现返回 409，失败原因正确。
- **实现**：仅 `running` 的 ChatRun、WorkItemRun、SceneRun 阻止删除；queued run 在 workspace 持锁的 teardown 事务中与其所属会话/任务/自动化/场景一并清理。先前补齐的所有 worker claim/admission 都锁同一 workspace 行，因此 DELETE 获锁后 queued run 不会越过检查进入 running。AutomationRun 原来只检查 running，保留此语义。不能称为“终止正在运行的外部进程”：running run 仍返回 409，Mutation 期间的 runtime/daemon 主动失效仍是未完成差异。
- **验证**：新 MySQL 行为测试通过；running ChatRun/AutomationRun 删除阻止测试也通过；workspace + executor claims + collab + child wakeup 套件 **134/134 OK**。完整 disposable MySQL 后端 **1957 tests / 1932.495s / OK / exit 0**；Chromium offline/online 各 **37 checks、`passed=true`、`errors=[]`**；`py_compile` 与 `git diff --check` 通过。
- **范围**：Mutica workspace-local runtime 与 AgentFlow owner/machine-scoped executor/CLI registry 不等价。仅凭当前实体关系无法把共享 executor 全局 revoke；须按每 workspace daemon tracking、task lease、runtime registry 的实际持有关系确认失效方案。WSP-04 仍 partial。

### 2026-11-25 · Workspace 删除取消 running WorkItemRun

- **复用现有契约**：普通任务删除已将 running `WorkItemRun` 设 `cancel_requested_at/cancel_reason=task_deleted`，保留 lease；本机 worker 心跳在 task 消失时设置 execution cancel，远程 executor heartbeat 可在 task 消失但 run/lease 保留时读取取消，`cancel_ack` 收口 run 并释放 lease。workspace 删除此前不复用该协议，而是直接因 running task 返回 409。
- **RED**：隔离 MySQL 真实 API 测试创建 running WorkItemRun、RuntimeExecutor 和未过期 WorkItemRunLease；旧 DELETE 返回 409。预期是删除 task/workspace，同时保留取消 tombstone/lease，执行器 heartbeat 收到取消并 ack 后释放 lease。
- **实现**：Workspace DELETE 不再把 running WorkItemRun 当作整体删除门禁；事务内设置取消时间和 `workspace_deleted` 原因，并仅保留正在运行的 WorkItemRun 与关联 lease。queued/terminal run 仍与 workspace 私有数据一并删除。任务认领与删除共享 workspace 锁，因而不会把 queued run 漏成一个未标记的 running run。ChatRun、SceneRun 和 AutomationRun 仍有各自门禁，未把它们声称为已取消。
- **验证**：API 删除→workspace/task 消失→run tombstone 与 lease 保留→executor heartbeat `cancel_requested=true`→cancel_ack 标记 cancelled 并删除 lease，disposable MySQL 端到端通过。workspace + executor claims + collab + child wakeup **135/135 OK**。随后最新完整 disposable MySQL 后端 **1958 tests / 1934.601s / OK / exit 0**；Chromium offline 与 online 各 **37 checks、`passed=true`、`errors=[]`**；Python `py_compile` 与 `git diff --check` 通过。
- **剩余**：以上只证明 WorkItemRun 可交接取消；ChatRun/SceneRun 虽已写取消请求，worker 仍需完成并收敛后才能重试删除，AutomationRun 仍保持运行中门禁。workspace daemon/runtime invalidation 与剩余外部资源引用清理未对齐，WSP-04/T08 继续 partial，T19 不关闭。

### 2026-11-25 · Workspace 删除请求 ChatRun/SceneRun 取消

- **实现**：删除工作区发现运行中的 ChatRun 时写入 `cancel_requested_at` 并记录 `chat:stopping` 事件；聊天心跳观察到标记后通知本机执行取消。发现运行中的 SceneRun 时复用 `request_scene_run_cancel()`，worker 在下个持久检查点停止，终态 fencing 丢弃迟到输出。API 返回 409，提示运行收敛后重试；这样保留用户可见的历史直到实际 worker 完成，不在运行过程中提前删 transcript/checkpoint。AutomationRun 没有同一取消协议，仍保持阻断。
- **RED→GREEN**：MySQL 行为回归先确认旧逻辑只返回 409、未写取消标记；更新后验证两类取消标记均持久化、ChatRun heartbeat 实际收到取消、SceneRun 以 `cancelled` 结束并清除迟到输出。
- **验证**：workspace API disposable MySQL **30/30**；workspace + ChatRun queue + SceneRun chat-context + AutomationRun executor **108/108**；最新完整 disposable MySQL **1958 tests / 1947.021s / OK / exit 0**；Chromium offline/online 各 **37 checks、`passed=true`、`errors=[]`**；`py_compile`、`git diff --check` 通过。
- **剩余**：浏览器流程没有模拟“删除时运行中的 ChatRun/SceneRun”，该生命周期由真实 MySQL worker 心跳/检查点集成回归覆盖。workspace daemon/runtime association invalidation 与外部引用清理仍未实现；WSP-04/T08 保持 partial。

### 2026-11-25 · Workspace 删除清理 running AutomationRun

- **Mutica 对照与安全边界**：Mutica `DeleteWorkspace` 在同一 teardown 事务内删除 workspace 自动化运行账本；AgentFlow `AutomationRun` 也是触发账本，实际副作用分为普通 WorkItem 派发或 ChatRun。`_claim()`、创建任务、创建 WorkItemRun、在线聊天 admission 都经过 workspace 准入行锁；删除先完成时，未开始的下游 admission 会失败关闭。已经派发的 WorkItemRun 按既有取消/lease ACK 协议处理；已运行的 ChatRun 写取消请求并收敛后再重试 workspace 删除。
- **RED→GREEN**：新增 running AutomationRun 删除 API 测试，旧路由因 automation ledger 单独返回 409；删除 gate 移除后，run 与 automation/workspace 同事务消失。又把 running AutomationRun 关联到实际 running WorkItemRun，验证 workspace 删除清理 automation/task，但保留 task run + lease 到 executor `cancel_ack`，然后状态收敛为 cancelled。
- **验证**：自动化、ChatRun、SceneRun 与 workspace 定向 **108/108**；完整 disposable MySQL **1958 tests / 1946.956s / OK / exit 0**；Chromium offline/online 各 **37 checks、`passed=true`、`errors=[]`**；`py_compile` 与未跟踪文件 `git diff --no-index --check` 通过。
- **剩余**：上述确认应用层下游 admission/取消围栏，并不补齐 Mutica workspace-scoped runtime/daemon invalidation。AgentFlow RuntimeExecutor/RuntimeRegistry 按 owner/machine 共享，不能在删一个 workspace 时撤销同机其它 workspace 使用的身份；需继续完成 daemon 刷新语义与所有外部引用清理矩阵。

### 2026-11-25 · INB-01 当前归档筛选复核

- 对照 Mutica `server/internal/handler/inbox_archive.go` 与 AgentFlow `routes/inbox_api.py`、`services/collab_service.py`、`Inbox.tsx`：归档分页、状态/优先级/actor/unread 筛选、交叉 facet 计数、actor 快照、旧记录 `unknown` 及 workspace/project ACL 都已在当前代码中；此前 inventory 的“facets 尚缺”是过期记录。
- 以隔离 disposable MySQL 重跑 `tests.test_workspaces_api.WorkspacesApiTests.test_archived_inbox_facets_filter_and_count_visible_actor_status_priority`：**1/1 OK**，覆盖筛选计数、unknown actor、撤权数据隐藏、页面结果与非法 actor 参数。
- INB-01 仍为 partial。此处记录的是事件行改造前发现的实现差异，已由下方 2026-11-25“通知事件级存储和任务分组展示”条目修正；Mutica comment-anchor 历史及双方完整同夹具并发矩阵仍待验收。


### 2026-11-25 · INB-01 通知事件级存储和任务分组展示

- 对照发现此前 AgentFlow 将每个收件人/任务的通知变化 upsert 到一行，而 Mutica 保留多条通知事件并按 issue 展示最新事件。该差异会导致已归档任务的普通新评论无法重新进入收件箱，也无法独立保存多次失败/恢复通知。
- `InboxItem` 改为事件行；新增 migration 143 删除 `(user_id, work_item_id)` 唯一约束并建立归档分组索引。列表及归档分页以每个任务最新事件分组；单条归档/取消归档和“归档已读”按任务组更新历史事件；新事件能重新激活已归档的任务组。降级 migration 会合并回每组最新行，历史事件因此不可恢复。
- 验证：disposable MySQL 后端 `tests.test_collab`、`tests.test_workspaces_api` 与 migration 定向组 **94 项通过**（初跑发现 migration 测试夹具漏了 `archived_at`，补齐后独立重跑的迁移/收件箱用例 **17/17 OK**）；Inbox 所在前端 `collab-pages.test.tsx` **12/12**；服务端 `py_compile` 与 scoped `git diff --check` 通过。
- 尚未结案：尚未在同一 fixtures 上执行 Mutica/AgentFlow 的操作顺序、并发更新、排序和计数完整矩阵；Mutica archived query 额外保留 comment-anchor 历史，目前 AgentFlow 仍是最新事件一行代表任务组。INB-01 维持 partial。

### 2026-11-25 · Hermes/DSh chat failure fallback through real Codex CLI

- The user-requested fallback is implemented in `chat_service._generate`: Hermes or DSh invocation errors trigger one Codex provider attempt; cancellation still propagates, and fallback failure reports both causes. Other runtime kinds remain fail-closed.
- Runtime smoke used the actual local `codex-cli 0.171.0-alpha.13.2` binary with injected Hermes failure and injected DSh failure separately. Both returned `fallback-ok`, `cli=codex`, and the matching `runtime_fallback_from`; Codex ran in its existing ephemeral temporary directory with read-only sandbox. `tests.test_chat_runtime` passed 10/10, including process-start `PermissionError`, cancellation propagation, and Codex-unavailable behavior. Current full backend regression is running after the latest runtime and migration fixes; the cancellation-only test was run separately after the suite started.


### 2026-11-25 · CHAT-02 会话置顶能力

- Mutica 会话有 `pinned_at`，置顶项优先于最近活动排序。AgentFlow 原有会话实体没有 pin 字段，左侧列表也没有可操作入口。
- 新增 migration 144、`Conversation.pinned_at`、creator/workspace 索引与 `PUT /api/chat/conversations/{id}/pin`。只允许会话拥有者在当前 workspace 置顶/取消置顶；该操作不改 `updated_at`，因此置顶不会伪装成新消息活动。列表将未归档置顶会话单独置顶分组，仍可显示运行态。
- 验证：disposable MySQL 会话置顶/标题与 migration **7/7**；前端 `ConversationList` 与聊天语义 **20/20**；`npm run typecheck`、`npm run build`、Python `py_compile` 通过。Browser plugin 不在本会话工具列表中，使用仓库已有 Playwright 包在 5173 的 Vite 页面进行 API mock 浏览器验收：1440×960 实际点击置顶后显示“置顶（1）”和取消置顶按钮，页面无 console/page errors；截图 `/tmp/agentflow-chat-pin-after.png`。该浏览器验收使用 API mock，证明 UI 行为；随后 8000 的 `agentflow-backend.service` 已载入新代码，health 为 `consistent=true, issues=[]`，MySQL `agentflow` migration 144 账本与 `conversations.pinned_at` 列均已确认。未提供登录凭据，因此没有在已登录浏览器中操作真实后端；私有权限/置顶端点由 disposable MySQL API 用例验收。
- 该条未读未实现状态已由 2026-11-25「会话未读和已读游标」记录更新；CHAT-02 仍为 partial，因历史清理和渠道副作用尚未完成对照。

### 2026-11-25 · CHAT-02 会话未读计数与已读游标

- Mutica 对照口径：未归档会话统计 `last_read_at` 之后的助手回复；打开当前会话时推进读游标；归档时未读徽标隐藏，取消归档后按照保留的读游标重新计数。
- AgentFlow 新增 migration 145：`conversations.last_read_at DATETIME(6)` 回填并设 UTC 默认，消息创建时间升级为微秒精度以避免读游标和消息时间比较误差；新增 owner/workspace 会话未读计数与 `POST /api/chat/conversations/{id}/read`。读操作要求会话拥有者及当前 workspace，追加 `chat:session_read` 事件且不触碰会话活动时间。归档会话未读显示为 0，恢复时按读游标恢复未读计数。
- 前端在会话处于前台时打开未读会话自动标记已读；5 秒会话轮询与会话事件同步未读数，列表显示助手回复未读数徽标。
- 验证：隔离 MySQL 对话未读、置顶、自动标题、归档、事件、运行时回退 **36/36**；migration 145 的回填、可逆与幂等测试通过；前端会话中心/列表/语义/归档 **36/36**，全前端套件 **61 文件 / 551 tests**，typecheck、build、`py_compile`、限定文件 `git diff --check` 通过。Playwright Chromium 在 5173 的 mock API 页面实际执行未读会话点击，观察到 POST `/read` 一次且角标消失，1440×960 页面无 console/page errors；截图 `/tmp/agentflow-chat-unread-before.png` 和 `/tmp/agentflow-chat-unread-after.png`。Browser plugin 不在工具列表，故使用 Playwright。最新完整 disposable MySQL 回归 **1972/1972**；离线/在线隔离 Chromium 端到端各 **37 checks、passed=true、errors=[]**。运行中的 8000 服务重启后 health `consistent=true, issues=[]`；MySQL `agentflow` 已记录 migration 145，游标列为 NOT NULL DATETIME(6)，消息时间列精度为 6。
- 尚未完成：跨用户/管理员权限由隔离 MySQL API 测试覆盖，真实登录浏览器没有直接检查私密消息内容。CHAT-02 其余生命周期和渠道副作用仍需完成 Mutica 逐项对照；全项目功能清单 T09 及 workspace/部署收尾仍未结束，因此整体验收保持 partial。

### 2026-11-25 · T08 当前工作树项目资源/浏览器验收增量

- 针对项目仓库和本地目录生命周期，前端 `project-manager-search.test.tsx` + `project-detail-tabs.test.tsx` **12/12** 通过，覆盖创建时关联 Git 仓库、项目详情关联 Git/本地目录、worktree 能力门禁与编辑已有本地目录。
- 运行当前工作树 `scripts/e2e/run_browser_acceptance.py`：offline 与 online 两条隔离 MySQL + Chromium 流程均返回 `passed=true`、`errors=[]`。覆盖项目创建/任务/分页、场景离线队列及在线完成、工作区成员/分享/删除、任务筛选分页/详情/活动/修订冲突、Agent skill、对话标题、团队等。该轮浏览器流程输出显示 37 个检查路径（offline/online 各自输出）；截图位于 `/tmp/agentflow-browser-*.png`。
- 最新工作树全后端 disposable MySQL **1975 tests / 2048.297s / OK / exit 0**；全前端套件 **62 files / 554 tests passed**、TypeScript typecheck/build 通过；独立 PAT 认证 MySQL **40/40**、项目资源前端 **12/12**、PAT 前端 **3/3**、当前 Chromium offline/online 两路各 37 checks 且 `passed=true, errors=[]`。`/api/health` 为 `consistent=true, issues=[]`，全仓 `git diff --check` 通过。T08 本轮全量自动化和浏览器验收通过，但 T09/T15/T18 尚未闭环，整体 parity 仍 partial。


### 2026-11-25 · ISS-07 任务评论回应（reaction）

- **Mutica 对照**：`server/internal/handler/reaction.go` 在 workspace/task 可见边界内允许成员对 live comment 增删 emoji reaction；评论详情返回 reactions 分组，tombstone 不保留 reactions。
- **AgentFlow 实现**：migration 146 + `WorkItemCommentReaction`，每个 comment/member/emoji 只保留一条，emoji 用 `utf8mb4_bin` 保持变体序列精确区分；`POST/DELETE /api/tasks/{task_id}/comments/{comment_id}/reactions` 复用任务 `_visible` ACL，评论 id 必须属于 URL 中的任务，删除评论同时级联清回应。分页评论返回按 emoji 聚合的 count、actor IDs 和 `reacted_by_me`。任务详情评论卡支持添加、查看和撤回应。
- **验证**：评论 reaction disposable MySQL API **5/5**、migrations 模块 **81/81**；任务本体 reaction API **3/3**、migration 147 幂等/唯一性/变体/回滚 **1/1**；React task-reaction tests **2/2**。`node --check scripts/e2e/browser_flow.cjs` 与 `git diff --check` 通过。最新隔离 MySQL + Chromium acceptance offline/online 各 **41 checks、passed=true、errors=[]**，两类 reaction 均实际执行 POST 添加、计数刷新及 DELETE 撤回。增量后的全前端 Vitest **64 files / 561 tests**、typecheck、production build 均通过，lint **0 warning**。最新完整 backend disposable MySQL **1987/1987 / OK / exit 0**。已重启 8000 服务并验证 health `consistent=true, issues=[]`，MySQL 记录 migration 146/147 且 task reaction 表存在。
- **剩余差异**：ISS-07 仍 partial；评论/issue 附件、安全授权、子树退订和 Mutica 同夹具并发矩阵未完成。

### 2026-11-25 · TASK-RUN 状态变更与运行停止解耦

- **Mutica 源码契约**：`TaskService.CancelTasksForIssue` 明确只有 issue 删除/批量删除清理 active task；普通状态变更（包括 `cancelled`）不隐式停止已有 run。运行停止走独立的 `CancelTaskByUser` 显式动作。此处将 board 状态与执行控制分离。
- **差异修复**：AgentFlow `change_status` 之前在任务变为 `done/cancelled/in_review` 时向 running `WorkItemRun` 写取消标志；本机 worker 还会取消已持久化、但任务后来变成 `backlog/blocked/in_review` 的 queued run，而远程 executor 仍能领取这些 run，造成同一条队列按执行器类型产生不同结果。现在状态变更保留 queued/running run，排队项由本机和远程继续执行；仅 `task_status_allows_dispatch` 控制创建新 run，明确的 run stop、撤权和任务删除仍按各自取消协议处理。任务状态写入仍锁住 active run，维持其与输出提交的并发排序。
- **RED→GREEN**：先改断言复现 `cancelled` 状态变化写入 `cancel_requested_at`；修复后新增覆盖状态变更不停止 queued/running、运行中改为 cancelled 后保留结果并继续动作，以及 queued run 在 `backlog/blocked/in_review/cancelled` 后继续完成。
- **验证**：隔离 disposable MySQL，协作/队列/远程 claim/团队 runtime gates 聚焦组 **10/10**；`git diff --check` 通过。此前的全后端基线早于本增量；T19 仍要求重跑全部回归和实际部署验收。

### 2026-11-25 · AG-04 Agent 技能绑定独立启停

- Mutica `skill.go::SetAgentSkillEnabled` 允许保留 Agent-skill 关系并独立停用；此前 AgentFlow 只有 DELETE 解绑，会丢失关系且不等价。
- 新增 migration 148 为 `agent_tools.enabled` 增加默认启用字段；GET 返回状态，`PUT /api/agents/{agent_id}/tools/{tool_id}/enabled` 仅允许 Agent owner/admin 更新已绑定的 skill。执行查询只选 enabled 绑定；执行来源复核也按当前启用状态重查，所以调用中途停用会取消迟到结果。Agent 配置页提供开关，停用不会解绑。
- **验证**：RED 复现 enabled endpoint 404；实现后技能启停 API + 来源撤权/停用 fencing + 迁移默认值/幂等/回滚 **147/147**，补充的三项直连回归 **3/3**；技能页面 **6/6**、typecheck/lint/build 通过。离线/在线隔离 Chromium 原流程仍为 **41/41、errors=[]**，下一次重跑会覆盖新增启停交互；完整后端回归因状态差异的三个旧断言失败，已改为 Mutica 对齐预期并通过 160 项聚焦组，仍需重跑全量后端。

### 2026-11-25 · AG-04 MCP 工具绑定启停

- Mutica 提供 MCP library 与 Agent 绑定控制；AgentFlow 已有 `Tool(type=mcp)`、安全 catalog、AgentTool 绑定和执行时 `enabled` 过滤，但启停 API 错误地只接受 `skill`，MCP mount 点击会返回 404。
- 扩展 `PUT /api/agents/{agent_id}/tools/{tool_id}/enabled` 支持 MCP，按工具类型记录 audit action；Agent 能力→MCP 页面新增安全 catalog 选择、绑定、启停与解绑。内联 JSON 仍独立保存，页面明确清空 JSON 不会解绑工具库 mount。
- **RED→GREEN**：新增的 MySQL MCP 启停用例先以 404 失败；修复后该用例及 `test_agent_tools_and_fields` **15/15** 通过。Agent 配置页测试 **14/14**、全前端 **64 files / 563 tests**、TypeScript + production build、限定 ESLint 和 scoped `git diff --check` 均通过；后端服务重启且 8000/5173 health 均 `consistent=true, issues=[]`。
- **全量验收**：首次复验的命令包装层漏传 `PATH/HOME`，引起 14 项 Git 工作区用例环境失败；`test_runtime_workspace` 在修复后的环境 **26/26** 通过。以完整 allowlisted 环境重跑的 disposable MySQL 全量套件 **1993 tests / 1894.315s / OK / exit 0**。前端全量 **64 files / 563 tests**、TypeScript + production build、限定 ESLint、MCP 页面定向测试 **14/14** 和 `git diff --check` 通过。8000 服务重启后，8000 与 5173 health 均 `consistent=true, issues=[]`。该差异只关闭 MCP per-Agent 启停，不代表 workspace MCP library 与外部 Skill catalog 已对齐；AG-04/SKL-01 仍 partial。

### 2026-11-25 · AG-04 MCP 浏览器验收补充

- 使用当前工作树运行 `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py`；offline 与 online 两种隔离 MySQL + Chromium 流程均 `passed=true`、`errors=[]`。在两路 Agent 配置页面都实际完成 MCP 安全 catalog shape/secret redaction、公开 MCP mount、暂停/恢复并从 API 回读 enabled 状态、内联 JSON 清理不会解绑提示检查；截图 `/tmp/agentflow-browser-agent-mcp.png`。这些 MCP 子流程运行在 Agent capability 流程中，当前报告命名的 checks 数组尚未为其单独增加标签，不把它另算成额外 check。
- 本轮只补充浏览器端到端证据，不改变后端/前端全量回归数字；AG-04/SKL-01 及 Mutica 全项目对齐继续 partial。

### 2026-11-26 · AG-04 Workspace MCP library 源码复核与定向验证

- **源码更正**：当前工作树已有 `WorkspaceMcpServer` / `AgentWorkspaceMcp` 模型、migration 149、workspace MCP CRUD API、Agent 授权/启停/撤销 API、工作区设置 library UI 及 Agent 设置挂载 UI。workspace owner/admin 管理服务，成员可读；Agent 授权由 Agent owner 或 workspace 管理员操作；列表响应只返回名称/传输类型，不回显 URL、headers 或连接凭据；执行侧按当前 workspace、Agent grant 和 `enabled` 状态加载服务。修正此前把 workspace MCP library 记录为缺失的过期表述。该功能仍为 partial，不因源码存在而视作验收完成。
- **MySQL 后端验证**：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_workspace_mcp tests.test_mcp_execution -v`，**13/13 通过**，覆盖非成员拒绝、凭据不回显、跨 workspace grant 拒绝、授权暂停、当前 workspace MCP 解析、真实 stdio catalog/invocation、调用中撤权/配置或工具定义变化及一次性审批。
- **前端验证**：`cd frontend && npm test -- --run src/__tests__/WorkspaceMcpLibrary.test.tsx src/__tests__/WorkspaceMcpMounts.test.tsx`，**2/2 通过**，覆盖 library 创建/删除界面不回显凭据，以及 Agent 授权/暂停交互。
- **浏览器验证**：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py` 的 offline 与 online 隔离 MySQL + Chromium 两路均 `passed=true`、`errors=[]`，各包含 `workspace-mcp-library-safe-catalog-agent-grant-pause-resume-and-unbind`。流程通过浏览器页面对 Agent 授权、暂停/恢复、撤销，并通过浏览器 fetch 创建 workspace MCP 条目验证响应脱敏；它未从 workspace settings UI 点击创建/编辑/删除，因此不把这一部分算作浏览器通过。
- **剩余验收**：完整 owner/admin/member/外部用户矩阵、workspace settings 管理 UI 真实浏览器新增/编辑/删除、HTTP MCP 真实 server、运行中撤权回收和 Mutica runtime-local Skill override 仍未关闭。故 AG-04 继续 partial。

## 2026-11-26 · T09 task-thread HITL、plugin MCP 凭据与记忆边界源码审计

- **固定参照**：Mutica checkout SHA 与基准一致：`757732a205239357e8893ffbf20b8cb465bc1a83`。本轮为源码和现有文档只读核对，未运行测试、业务操作或模型调用。
- **HITL-01**：Mutica task-thread `⏳ 等待` / `⛔ 需要人工审批` 标记、member 回复、owner 通知与 liveness worker 是一个用户可观察的等待/恢复生命周期；Mutica 没有通用 approval entity 或 approve/reject API。`in_review` barrier 另归 ISS-02/04/06；MCP plugin grant 另归 PLG-MCP-01。AgentFlow 的 caller-owned MCP 单次调用审批不等价；scene `human-approval` 当前只有 schema/UI 源码证据，未发现 executor 暂停/恢复分支。HITL-01 增列为独立候选，初判 partial。
- **PLG-MCP-01 源码合同裁定**：Mutica MCP 授权范围已由 claim 与 service 路径确定为 workspace-wide：安装本身不授权，owner/admin 对安装 hook 批准的 schema-pinned 工具集会随该 workspace 每个任务的 claim payload 下发（仅 enabled installation、非空 approval）。daemon credential endpoint 使用 task ID 解析 workspace；daemon token 必须匹配该 workspace，PAT/JWT fallback 则按 workspace membership 校验；installation lookup 也绑定同一 workspace。因此 task 是 workspace authorization anchor，并非独立的 task/contribution grant。AgentFlow workspace MCP library 则必须挂到 Agent，执行时重验 caller、Agent/workspace、mount/enabled，写调用逐次审批；这是不同授权语义，不能计作 PLG-MCP-01 对齐。
- **已确认的 Mutica 源码缺口**：credential handler 没有检查 task 是否已领取/收到路径中的 contribution ID，也没有复核 installation `enabled` 或当前 hook approval；`MCPHookCredential` 仅按 installation/hook 解析配置中的秘密。已定位到的 Mutica 测试只有 service/example 层测试批准集合进入连接和未批准 hook 不生成连接；未定位 grant route 的 owner/admin ACL 集成覆盖或 credential handler 专用集成测试。以上是实现事实，不据此单独定性漏洞。`CANDIDATE-LEAVES.md` 新增了 workspace-wide grant / task workspace binding 的合同矩阵，并将 task/contribution、disabled/revoked installation、已 claim 旧连接列为需真实测出的剩余边界。PLG-MCP-01 仍 partial，T09 不能只凭路由或注释封口。
- **记忆边界**：Mutica 的长期记忆是 managed Hermes profile 上跨 task 的文件 store，不是通用 memory/knowledge API；默认 TTL 90 天，`MULTICA_GC_HERMES_MEMORY_TTL=0` 可关闭，活跃挂载受 GC reserve 保护。skill-less Hermes 仍使用 host home，无适用 managed store 时回到 task-local；同 Agent 并发写为 last-writer-wins。Codex 原生 memory 默认关闭。增列 AG-MEM-01，真实 CLI 和记忆迁移/GC 仍未验收。AgentFlow MemorySpace/KnowledgeSource/AgentMemory 属自有扩展，不计入 Mutica PRO-05 或 AG-MEM-01。
- **PRO-05 收窄**：固定 Mutica 的项目 durable context 是项目描述进入执行 brief；仓库/本地目录为 PRO-03。没有项目文档上传、MemorySpace 或 RAG API。INVENTORY/CROSSWALK/DEV 已据此更新，历史 AgentFlow 知识挂载测试不再作 PRO-05 通过证据。
- **AgentFlow 自有扩展待验**：除普通 chat/task context 外，需单验 Team Leader `team_agent_actions.py` caller；KnowledgeSource delete 的 JSON-linked chunks/uploaded file 清理、MemorySpace 文件 unlink 失败重试、index worker 重启/孤儿对象清理，以及 AgentMemory expiry query 是否能误删其他 owner/Agent/domain 过期记录。检索以 substring/SQL LIKE 为主，连接测试不等于外部资料 ingestion/vector indexing。验收清单补在 `SCOPE.md` / `RESOURCE-KNOWLEDGE-MOUNT-PLAN.md`。
- **静态数量更正**：候选状态表现有 41 个 ID（missing 20、partial 18、not-a-feature 3），暂定纳入 74 个 parity leaves；另补 Mutica CLI 21 个根命令映射，不为同一服务能力重复计数。以上是源码初判及候选结构，不是验收率或最终封口结果。

## 2026-11-26 · T09 评论来源快照与独立可执行入口复核

- **SCX-01 范围发现**：Mutica 固定源码在 `router.go:2163–2164` 注册 `/api/comments/{commentId}/sub-issue-preview` 与 `/sub-issues`；`source_context.go` 对 preview token/digest 做变更校验，支持手动/Agent 两种创建，冻结 issue/comment/author/attachment snapshot 并克隆附件。issue detail 返回快照及当前来源差异；`POST /api/tasks/{taskId}/retry-source-context` 限制 human actor、发起者与 Agent invoke gate；`runSourceContextSweeper` 独立处理对象意图和过期 capture 清理。这是独立用户流程与生命周期，不等于 ISS-03 普通 comment、ISS-04 通用执行恢复或 PRO-05 项目描述。
- **AgentFlow 当前增量**：新增 `POST /api/tasks/{task_id}/comments/{comment_id}/subtask-preview`，复用 task `_visible` 与最终 `_finalize_task_read`，只接受任务内 live anchor；评论线从 thread root 取到 anchor 时间边界，快照含 parent/author/body/deleted、任务描述和 task-level attachment 元数据并返回 content digest。disposable MySQL `tests.test_comment_source_context` **4/4** 覆盖边界、私有任务读门禁、deleted/cross-task anchor 拒绝。该端点没有创建子任务，也未持久化 source context；AgentFlow 尚无 comment attachment 归属/克隆、preview-token consume/revalidation、失败对象补偿、detail source diff、requester-only retry 或 source-context sweeper。SCX-01 仍 partial，不以 preview 或普通 child task 代替完整合同。固定 Mutica source/test contracts 已按 SHA 检阅；该环境没有 `go`，其 Go integration tests 未执行。
- **独立 Go 入口盘点**：固定 Mutica checkout `server/cmd/**/main.go` 共 9 个：`server`、`multica`、`migrate`、`maintenance`、4 个 operator backfill、`kit-export`。前两者提供产品运行/CLI 入口；migrate/maintenance/backfill 是部署或人工数据维护；kit-export 是开发 fixture 工具。均已在 ENTRYPOINTS 逐项登记用途和不重复计数依据。Dockerfile 构建并复制 6 个（server、multica、migrate、maintenance、Codex usage backfill、task-usage hourly backfill）；entrypoint 默认先执行 `migrate up`，再 `exec server`。两个打包 backfill 不自动运行；delegated-failure backfill、issue-last-activity backfill 和 kit-export 不在镜像构建清单，kit-export 由 Makefile 手工 `go run`。release workflow 的 source-level 输出包含 CLI/Homebrew、backend/web image、Helm chart 与 desktop installers；精确 SHA 的 tag artifact 尚未生成，后续按新增的 Release artifact 复核记录验实物。
- **候选计数更正**：候选/子叶定义表和状态表各 42 个唯一 ID，顺序一致（missing 20、partial 19、not-a-feature 3）；暂定分母调整为 75，初判 `partial 51 / aligned 1 / intentional-difference 2 / missing 21`。这些仍不构成验收率或封口结论。
- **验证范围**：只读取固定 Mutica SHA 和当前 AgentFlow 源码，更新规格文档；本次未改产品代码，未运行产品测试。后续执行的是文档结构/计数及 scoped diff 检查。

## 2026-11-26 · T09 旧清单与候选叶项总表无重无漏核验

- **暂定 75 叶项映射**：从旧 Inventory 46 项排除后置 `AG-03` 与自托管范围外 `BILL-01`，余 44 项（仍包含复合 `PLG-01`）；移除其父项后余 43 个旧叶项，加入替代它的 8 个插件子叶和 24 个独立新增叶项，得到 `43 + 8 + 24 = 75`。新增 24 项含 `VIEW-PREF-01` 对 `VIEW-01` 的拆分，以及 QACT、runtime、chat、HITL、SCX、auth 等独立候选。Inventory 新增逐项映射表，记录每个最终 ID、功能名、当前源码初判和详尽验收标准所在文档；范围外 `MAINT-OPS-01`、`CLOUD-RT-01` 仅留在范围/部署门禁，不进入 75 项。
- **机器静态对照**：候选定义 42 IDs 和源码初判 42 IDs 各自唯一且顺序相同；33 条归并决定展开认证拆分与 PLG 八子项后覆盖候选全集，没有缺失或多余 ID；最终映射表 75 个唯一叶项，初判 `partial 51 / aligned 1 / intentional-difference 2 / missing 21`。这些是结构与源码初判计数；是否每个入口都映射正确、权限/副作用/worker 全覆盖以及每项验收证据能否达到通过标准，仍需语义签核，不能据此封口。
- **本轮验证**：运行 Markdown 结构解析/集合一致性脚本并检查涉及文件的尾随空白；结果为定义/状态/映射数量与状态分布符合上述计数，文档无尾随空白。本轮未运行产品测试，也未修改产品代码。

## 2026-11-26 · T09 HTTP 路由计数口径复核

- **错误的中间结论**：首轮解析只匹配源码行号字段为纯数字的行，得到 442 条 HTTP 方法记录；它漏掉来源列使用 `1562 / 109` 形式的 18 条 plugin API/bridge 路由。不能据该结果将原计数判为后台行混算。
- **正确核验**：在 ENTRYPOINTS 的 HTTP 注册段按第二列 HTTP 方法计数，无论来源行号是纯数字还是复合编号，结果为 460 条方法/路径记录：GET 183、POST 170、PUT 29、PATCH 21、DELETE 57。另一个独立的后台表有 21 个启动条目；loopback maintenance 的 7 个路由另计。将总交付目标、ENTRYPOINTS、INVENTORY 与 TASK 恢复为 460，并说明方法列计数口径和索引行数限制。
- **静态复核**：按 HTTP 方法列解析得到 460 条记录，后台启动表 21 组，50 个 Web 页/路由均已标出最终叶项或范围排除；HTTP 表中的所有 ID 引用都落在最终叶项、被交叉引用的公共机制、deferred/excluded 状态或 SCOPE 标记内，没有未知 ID。AG-MEM-01、ISS-08、PRO-05 没有直接 HTTP 路由，分别由 CLI/runtime memory、后台恢复 worker、项目描述→任务执行上下文路径承载。75 个最终叶项、42 个候选定义/状态/归并决策及文档空白字符检查均通过。本轮没有产品代码变更或产品测试。

## 2026-11-26 · T09 Release artifact 与 backfill 运维边界复核

- **固定参照**：Mutica `757732a205239357e8893ffbf20b8cb465bc1a83`；本轮只读查看 `.goreleaser.yml`、`.github/workflows/release.yml`、`.github/RELEASING.md`、Dockerfile、entrypoint、Helm workflow 与 4 个 backfill 源码/现有 runbook。
- **发布物 source contract**：release workflow 经 Go tests 与 govulncheck 后生成 CLI archive/Homebrew、GHCR backend/web 的 amd64+arm64 manifest、OCI Helm chart、Linux/Windows desktop installers；macOS desktop 走需签名的人工发布。GoReleaser 只构建 `cmd/multica` CLI。Docker backend 镜像包含 6 个 Go binaries，启动脚本严格先 `migrate up` 成功再启动 server，不自动运行 backfill。固定 SHA 当前是本地 `main` HEAD 且无对应本地 release tag/已生成 asset；因此已确认打包定义，不能声称核过同 SHA 发布二进制、镜像 digest 或 chart 实物。该资产检查留作目标 SHA release workflow 完成后的终验门禁。
- **Backfill 权限与副作用**：4 个命令均使用 PostgreSQL `DATABASE_URL`，绕过应用 actor/ACL，由 operator 的数据库访问能力控制；未找到 app-level approval 或 audit ledger。Codex cache 默认 dry-run，实际修改需 cutoff 和 `--execute`；hourly usage backfill 有 dry-run 和 advisory lock，但 `--force-partial` 会永久跳过旧 buckets，且其注释要求分步迁移顺序；delegated-failure 与 issue-last-activity backfill 无 dry-run，依赖 keyset/batches/advisory lock，并分别要求完成新 writer rolling deploy/数据迁移顺序。issue-last-activity 有独立 runbook，其他 backfill 的操作边界主要写在命令注释中。
- **范围与验收裁定**：这些不是用户产品功能，不新增 parity 叶项；不把 PostgreSQL operator backfill 搬进 AgentFlow MySQL 应用。发布/部署终验仍要求实际 release tag 的资产与 commit 一致；若需要在 Mutica hosted deployment 执行 backfill，必须由部署方 runbook 留存 DB 凭据角色、批准工单、版本/migration preflight、影响面复核、命令输出、失败恢复和完成判据。源码的 dry-run、锁和操作注释不等于真实授权及留痕证据。
- **文档复核**：更新 `ENTRYPOINTS.md` 与 `SCOPE.md` 的入口分类、发布物种类、运维审批要求和未生成精确 SHA artifact 的限制；T09 仍 in progress。仅做只读源码和文档更新，未运行测试、构建发布物、连接外部 registry 或数据库。

## 2026-11-26 · AgentFlow 记忆与知识资源生命周期回归

- **AgentMemory TTL 越权清理修复（2026-11-27 第一轮复核）**：`list_memories` 清理条件加入当前 owner；`search_memory` 同时限制当前 Agent 与 owner。`tests.test_agent_execution_context` disposable MySQL 复验覆盖 domain 隔离、每请求最多清理 500 条、最近记忆排除过期数据及另一 owner/Agent 的记录不被删除；和知识源安全模块合计 81/81。其后 `load-memory` 能力组正反向契约与 limit 顺序修复见下方 2026-11-27 追加记录。
- **KnowledgeSource 删除清理修复（2026-11-27 复核）**：删除时锁定 source，在事务中只清理同 Agent/owner 且 JSON `source_id` 匹配的文档 chunks；提交后仅 unlink `_retained_upload_path` 校验通过的上传文件。I/O failure 持久写入 `AgentUploadCleanup`，后台 worker 有界批处理重试；越界路径及符号链接转 blocked。`tests.test_knowledge_source_security` 当前工作树 MySQL 用例验证同 source 删除、其他 source 保留、重试、stale source 不被旧 worker 复活、过期/撤权资料不检索以及进程启动恢复中断索引。该定向模块已在本轮复验通过。仍未验证多实例同时启动恢复的竞争，也未盘点无 source 行关联的 orphan 上传文件。
- **验收边界（第一轮复核）**：`tests.test_agent_execution_context` + `tests.test_knowledge_source_security` 当时为 **81/81，exit 0**，不代表全后端或产品终验。当前仍未单独验收 MemorySpace unlink failure、索引恢复多实例竞争与 orphan 上传文件清理，以及 Team Leader caller/source ACL 的完整来源矩阵；Team Leader 当前已覆盖的跨 owner document-chunk 注入和撤权竞态修复不可误记为整个矩阵已通过。`load-memory` 契约回归已于下方 2026-11-27 记录完成。

## 2026-11-27 · 能力组最近记忆 limit 顺序修复

- **根因与回归**：`load_recent_memories` 与 `trigger_agent_run` 都先选最近/高优先级前 N 条，再在 Python 中按 capability 过滤。即使查询范围内存在符合能力的同域记忆，只要有 N 条更新但不匹配的记录，就会返回空或少于 N 条。API 与真实 run 入口各有一个 RED 回归，均构造 20 条无关项加一条较旧的匹配项并观察到 `loaded_count=0`。
- **修复**：新增 `services/recent_memory_query.py` 共用按 owner、domain、capability、时间和 TTL 过滤的 SQL 查询，在筛选后才排序/limit；两条入口都复用该查询，limit 限制在 0–100。对 capability literal 使用转义的 contains 条件，避免 `%` / `_` 被当作 SQL 通配符。
- **验收**：同 owner/domain 跨 Agent 的能力匹配项不会被无关新记录挤出；其他 owner、其他 domain 不返回；原有过期和未分配 domain 隔离回归仍通过。`tests.test_agent_execution_context` + `tests.test_knowledge_source_security` disposable MySQL **84/84**，相关 Python 文件 `py_compile` 通过。此行为是既有 capability-group 记忆合同修复，未扩大调用者权限。
# 2026-11-26 · T09 队列控制叶项拆分

- 在固定 Mutica checkout `757732a205239357e8893ffbf20b8cb465bc1a83` 核对 `server/cmd/server/router.go:2352–2354,2362–2363`、`server/internal/handler/chat.go::GetPendingChatTask/ListPendingChatTasks/HasPendingChatTasks/ClearQueuedChatTasks/PrioritizeQueuedChatTask` 与 chat queue UI。读取、清空和优先执行分别有独立 HTTP 行为；清空只处理未 claim follow-up 并保留 active head，优先执行有独立 claim 竞争和返回状态，不能作为单个队列 CRUD 操作验收。
- AgentFlow 源码检索确认 `chat_run.py` / `chat_queue.py` 有持久入队与消费及其测试，但没有会话队列快照、用户清空、用户重排的 route/UI；据此三项均初判 `partial`，不是 `aligned`。
- 将原 `CHAT-Q-01` 拆为 `CHAT-QUEUE-READ-01`、`CHAT-QUEUE-CLEAR-01`、`CHAT-QUEUE-PRIORITIZE-01`，同步更新候选定义、归并表、源码状态、CROSSWALK、INVENTORY 和 HTTP/Web 入口映射。暂定 44 个候选状态 ID 对应 44 个候选定义 ID；最终 77 个叶项唯一，状态分布 partial 53 / aligned 1 / intentional-difference 2 / missing 21。源码初判计数不是验收率，清单仍未封口。
- 同一轮语义核对裁定 `CHAT-PIN-01` 与 `CHAT-03` 不重复：Mutica 固定 Agent，而 AgentFlow 当前路由固定 conversation；AgentFlow 没有用户级 Agent pin list，因此保持独立 `missing`。`CHAT-SUGGEST-01` 也有独立行为边界；Mutica 针对已完成 assistant turn 刷新建议，AgentFlow 全仓未找到 endpoint/UI，静态提示、QACT 和发送消息均不等价，保持独立 `missing`。
- 静态结构校验：45/45 候选定义与状态 ID 一致且无重复；78 个最终映射 ID 唯一；分布计数与表格一致；队列及 runtime 新 ID 均有对应入口引用。AgentFlow 搜索和结构检查覆盖见本轮执行记录。尝试运行 Mutica 上游指定 Go tests 时环境没有 `go` 命令，未把上游测试标为通过；本轮只做固定 SHA 源码审计与规格更新，没有产品代码变更。

## 2026-11-26 · T09 runtime usage/activity 叶项拆分

- 核对固定 Mutica SHA 的 `router.go:2273–2276`、`runtime.go::GetRuntimeUsage/GetRuntimeUsageByAgent/GetRuntimeUsageByHour/GetRuntimeTaskActivity`、`runtime-detail.tsx`/`usage-section.tsx` 和 `server/cmd/multica/cmd_runtime.go`。`runtime usage` 与 `runtime activity` 是独立 CLI 子命令；前者是 token/cost 用量（及 Agent/小时 breakdown），后者是单 runtime 的终态任务小时计数。Dashboard workspace/project runtime duration 归 OBS-01，不重复映射；Web token usage heatmap 不消费 task activity 语义。
- 将 RT-02 拆为 `RT-USAGE-01` 和 `RT-ACTIVITY-01`，同步候选定义、状态、归并、CROSSWALK、INVENTORY 与 endpoint/Web/CLI 入口索引。AgentFlow 有 workspace/project/Agent metrics、runtime last_seen 和管理 session table，但未发现 per-runtime usage 或 hourly task-activity query；两项保留 `partial` 源码初判，不能用不同 scope 的统计判 aligned。
- 暂定分母变为 78，候选状态 ID 为 45，初判 partial 54 / aligned 1 / intentional-difference 2 / missing 21。该分布是源码初判而非行为验收率；T09 入口权限/副作用签核仍未完成。

## 2026-11-26 · T09 plugin MCP 凭据边界源码复核

- 固定 Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`。`router.go:1727–1730` 将 discovery/approval 放在 workspace owner/admin middleware group；`ApprovePluginMCPTools` 收完整工具集合，空集合可撤销 hook grant。`AgentMCPConnections` 在新 task claim 时只从该 workspace 的 enabled 安装取已批准、非空的 MCP hook，工具 schema 绑定批准时的 digest。
- 凭据路由 `router.go:1515` 经过 daemon auth；`ResolvePluginMCPCredential` 调用 `requireDaemonTaskAccessWithWorkspace`，其实际检查是 task 存在、可解析 workspace，以及 daemon workspace token 匹配或 PAT/JWT 当前仍具 workspace membership。`GetWorkspacePluginInstallation` 只按 workspace_id + installation_id 查询。该 handler/service 路径没有校验 task 已 claim、task 状态、task 的 claim payload 是否含 contribution，也没有重验 installation.enabled 或当前 MCP approval；`MCPHookCredential` 只根据 installation manifest/hook 解析秘密。因此源码合同是 workspace-wide grant + workspace-bound credential lookup，task ID 是 workspace 授权锚点，不是 task-level grant。
- 固定源码测试搜索：handler 侧 `plugin_mcp_test.go` 覆盖 malformed contribution ID；`plugin_example_test.go::TestExamplePluginMCPToolsNeedApproval` 覆盖 discovery 不授权和 claim connection 仅含获批 digest-pinned tools；service `plugin_mcp_transport_test.go` 覆盖连接/approval/digest。未找到 `ResolvePluginMCPCredential` 的 handler integration test，也未找到 approval 两条 workspace 路由的 role/ACL tests。当时尚无运行时结论；后续 2026-11-26 隔离 handler 动态复现已确认同 workspace 未 claim/异 daemon task 返回 credential，详见本文件末尾。member、disabled/revoked installation/grant 的响应仍待完整路由矩阵验收。
- 已把这条基线和缺少的验收矩阵补入 `CANDIDATE-LEAVES.md`，并与既有 `CROSSWALK.md` 判定对齐。AgentFlow 的 MCP mount + 当前 caller 检查 + 写操作逐次审批仍是不同模型；PLG-MCP-01 继续 `partial`，T09 未封口。本轮源码审计之后已另行执行一次临时隔离 handler 动态复现；其范围和结论见本文件末尾，Mutica 产品代码未改。

## 2026-11-26 · T09 FEEDBACK/TELEMETRY 范围口径收敛

- 发现 `CANDIDATE-LEAVES.md` 仍把 `FEEDBACK-01` 写成“待全仓确认后再判 missing”，把 `TELEMETRY-01` 写成“自托管是否保留待裁定”；这与已更新的 `SCOPE.md`、`CROSSWALK.md` 及交付目标冲突，后三者已明确将两项纳入当前 self-host parity 范围并判为源码 `missing`。
- 固定 Mutica SHA 核实 `router.go:1614–1615` 注册反馈与 client-usage；`packages/core/platform/core-provider.tsx` 挂载 Web `ClientUsageReporter`，`packages/core/client-usage/reporter.tsx` 调用 client API；Desktop 另有 reporter。AgentFlow 的全仓搜索仅命中测试 runner feedback UI 和隔离测试数据库中的 chat telemetry，没有产品 feedback API 或 client-installation/runtime-probe reporter。故 Web telemetry 不可因“无 desktop app”排除，服务端 metrics 也不等价。
- 修正候选定义和状态说明：两项范围均已裁定，保留 `missing` 初判；TELEMETRY 的采集字段最小化、用户提示、关闭开关、匿名/登录边界、留存/删除属于实现验收约束，不再属于是否纳入的开放裁定。源码范围没有缩小，候选数量与暂定分母不变。本轮静态源码核对及文档 consistency 修订；没有运行产品测试或实现功能。

## 2026-11-26 · T09 客户端与部署级 telemetry 拆分

- 固定 Mutica SHA 源码确认两条数据链路并非一个功能的两个入口。`TELEMETRY-01` 客户端 reporter 在登录后按 user/install/platform/UTC day 登记；Web 发 install ID，Desktop 另可发送 runtime probe 的 success/error、provider/runtime/online/offline counts。后端拒绝未知字段，runtime probe 仅接受 Desktop，要求内部计数一致，并按 user/client/install/UTC day upsert。AgentFlow 未发现等价 client reporter/API。
- `INSTANCE-TELEMETRY-01` 是另一个调用者和副作用：server `selfhosttelemetry.Worker` 默认启动；`DO_NOT_TRACK` 经 trim 后为 `1` 或 case-insensitive `true` 时关闭，且构造函数不创建 collector/HTTP sender。启用后以 Postgres deployment singleton/advisory lock 选 leader，daily jitter 后采集 workspace/member/active Agent/active daemon buckets 与过去 24 小时任务开始/完成/失败/取消数，带随机 instance UUID、UTC event time 和 server version 发到编译固定的 first-party telemetry endpoint；pending body/日期/重试状态持久化，retry 有界，日志不写事件/身份。AgentFlow 的 metrics API/dashboard 是本地查询；backend/frontend 未发现等价外发 worker、重试账本或 DO_NOT_TRACK gate。
- 因数据主体、频率、开关、持久副作用和网络接收方互不替代，将 telemetry candidate 拆开并新增 `INSTANCE-TELEMETRY-01`。同步 Candidate、Scope、Crosswalk、Inventory、HTTP/backend entrypoint mapping、TASK、目标文档与 STATE：候选 ID 46（missing 21 / partial 22 / not-a-feature 3），暂定最终叶项 79（partial 54 / aligned 1 / intentional-difference 2 / missing 22）。T09 仍未封口；源码确认不是行为验收。只做固定 SHA 源码/AgentFlow 搜索和文档更新，没有实现或运行产品测试。
- 继续核对并清理本项残余裁定：source contract 已明确 default-on、`DO_NOT_TRACK=1/true` opt-out，故移除 Crosswalk 的“默认策略待决定”表述；初始状态表创建 migration 为 479（480/481 是索引/主键后续），入口候选改为覆盖 migrations 479–481。workspace 删除 query 未引用 `instance_telemetry_state`，daily pending body 是无 workspace ID 的部署 aggregate，只在成功或跨日过期时清除；验收标准现明确记录此语义和产品提示边界。AgentFlow 实现仍受 MySQL-only 约束，不能照搬 Mutica PostgreSQL storage。更新了 Candidate、Crosswalk、Scope；源码审计仍不等于运行时验收。



## 2026-11-26 · T09 plugin MCP credential production router 动态复现

- 测试目标：验证同 workspace 的 daemon 身份能否通过未 claim、由另一个 daemon runtime 承载的 task 获取 MCP hook credential。Mutica 目标库未用于测试；临时启动 Postgres 17 isolated container，并在 Go 1.26.6 容器执行单个临时 handler test。
- 结果：`ResolvePluginMCPCredential` 返回 HTTP 200，响应包含测试凭据；测试只打印状态与 `contains_credential=true`，不打印明文。该安全期望断言以 FAIL 结束，是漏洞路径被复现的证据。首次夹具试验因 task 缺少 issue link 返回 404，修正为有效 issue-linked task 后才得到上述结果；夹具失败不计为安全拒绝。
- 范围：生产路由复测通过 `NewRouterWithOptions` 构造真实 Chi router；以 HTTP 管理路由发布/安装/configure 插件，再通过注册的 `/api/daemon/tasks/{id}/plugin-mcp/{contributionId}/credential` 路由发送真实生成的 `mdt_` bearer。只将 `auth.HashToken` 存入隔离 DB，DaemonAuth 实际查库并还原 workspace/daemon。目标 task 为 queued/未 claim，runtime 的 `daemon_id=daemon-b`，token 身份是 `daemon-a`，同一 workspace。测试覆盖 production router 与路径匹配；token 行未由真实 task claim 事务签发，Redis/cache 撤权链未覆盖。
- 清理：临时测试文件已删除；isolated Postgres container 与临时 Go cache volumes 已移除；Mutica `git status --short` 为空。未改 Mutica 产品代码，未触碰默认或共享数据库。
- 剩余：真实 task claim 签发事务、跨 workspace、PAT/JWT、unknown/终态 task、disabled installation、撤销 hook grant、Redis/cache 撤权、在途连接与日志边界。PLG-MCP-01 继续 `partial`，T09 保持 in progress。

### 2026-11-26 · MCP grant 写路由 workspace role gate

- 在隔离 PostgreSQL 17 中，以真实 `NewRouterWithOptions` 路由、有效 plugin installation 与 production workspace role middleware 访问 MCP tools grant `PUT` endpoint。owner 和 admin 均到达 handler，因发送无效 JSON 得到 **400**；普通 member 在 handler 前得到 **403**；非成员得到 **404**。
- 请求前后读取 `plugin_installation.mcp_approvals`，值仍为 `{}`，确认 member/nonmember 拒绝没有 grant 副作用。临时测试 `TestT09PluginMCPGrantRouteWorkspaceRoleACLTemporary`：PASS。该证据证明 owner/admin/member 路由门禁及拒绝副作用，不证明远端 hook discovery 或成功授权写入；`DiscoverMCPHookTools` 需要可达并通过 net-scope 校验的 MCP 服务，尚未在本轮接入测试服务。
- 临时测试源、隔离 PostgreSQL 和 Go module/build volumes 已清理；Mutica 固定 SHA 未改。PLG-MCP-01 仍 partial，T09 未封口。

### 2026-11-26 · MCP grant discovery、撤销与 schema drift 生产路由闭环

- 在隔离 PostgreSQL 17 的真实 `NewRouterWithOptions` 上调用 MCP grant `PUT` 与 discovery `GET`。本地 `httptest.NewTLSServer` 提供 MCP initialize/initialized/tools-list；仅对测试进程设置精确 `MULTICA_PLUGIN_DEV_ORIGINS` 和该服务器证书 CA，保留 HTTPS 证书验证与 endpoint host pin。
- Owner 批准 `lookup` 成功返回 **200**，数据库记下 `approved_by` 和 `sha256:` schema digest。Member 试图以空集合撤销时返回 **403**，审批记录完全未变。改变服务 schema 后，admin `GET` 将工具返回为 `drifted=true`；admin 空集合 `PUT` 返回 **200**，对应 hook grant 从 JSON 中移除。
- 随后 owner 按当时 schema 重新批准，变更远端 schema 后由 admin 显式重批准，返回 **200** 并保存新的 digest（与旧值不同）。因此 drift 会被展示，旧批准不会自行更新；workspace admin 的明确重新批准才会更新 pin。测试 `TestT09PluginMCPGrantWriteRevokeProductionRouterTmp`：PASS。
- 测试只覆盖已有 installation 的 MCP tool grant 路由，不覆盖 package 发布/安装；本地 dev origin 是产品明确提供的 operator opt-in，本轮配置仅在隔离测试内，不放宽 Mutica 默认生产 endpoint 校验。临时测试源、证书目录、隔离数据库与 Go volumes 已清理；固定 SHA 未改。PLG-MCP-01 仍 `partial`，凭据端点的已知 workspace-only 与 Redis 故障授权差异仍是安全缺口证据，不代表整项通过。

### 2026-11-26 · daemon token expiry 与 Redis cache TTL 端到端边界

- 使用隔离 PostgreSQL 17、Redis 7 和 production `NewRouterWithOptions`，建立 expiry 为 4 秒的 hash-backed `mdt_` token 及 workspace task。首次请求真实 `/api/daemon/tasks/{id}/status` 返回 **200**，Redis daemon identity cache 被填充；实测 `PTTL=3.981s`，与 token 剩余时间匹配且小于 10 分钟 cache 上限。
- 等到 expiry 后，Redis key 已过期；同一 bearer 的下一次请求重新走 `GetDaemonTokenByHash`，其查询包含 `expires_at > now()`，故真实路由返回 **401**。定向测试 `TestT09DaemonTokenCacheDoesNotOutliveDatabaseExpiryTmp`：PASS（约 4.3 秒）。
- 这是对 token expiry 机制的短 TTL 边界验证，hash-backed 数据库行由隔离 fixture 创建，不是等待真实 claim 产生的 24 小时生命周期。它证明 cache 的最长 TTL不会延长数据库有效期；Redis 故障造成的撤权缓存残留属于另一项已单独复现的故障路径。临时测试源、isolated PostgreSQL/Redis 与 Go volumes 已清理；固定 Mutica SHA 未改。

### 2026-11-26 · 成员撤权后活动 daemon WebSocket 的生产路由复现

- 使用 production `/api/daemon/ws` 路由、Redis-backed daemon token cache、隔离 PostgreSQL 和真实 workspace member DELETE。先用 `mdt_` bearer 握手，并确认 daemon hub 同时登记 runtime 与 workspace socket。删除成员后，事务删除 daemon token、runtime offline；cache 被失效。同一 bearer 新建 HTTP 请求返回 **401**。
- 原 WebSocket 没有被关闭：撤权后 `RuntimeConnectionCount=1`、`WorkspaceConnectionCount=1`；再通过 workspace-scoped runtime-profile notification 发送唯一标记，原连接仍成功接收 frame。Handler 路径只清 token cache、广播 task/agent/workspace 更新，没有关闭 daemon hub 中该成员的连接，也没有移除 runtime subscription。
- 临时测试 `TestT09ActiveDaemonWebSocketAfterMemberRevocationTmp`：PASS（断言复现当前行为）。这说明一次性 handshake auth 与 HTTP token 撤权分离；被移除成员的 daemon socket 可继续接收该 workspace 广播，直至自行断开或其他清理发生。属于 Mutica 已复现的安全边界，不是 AgentFlow 的目标行为。临时测试源、隔离 PG/Redis 和 Go volumes 已清理；Mutica SHA 未变。


### 2026-11-26 · 生产路由授权矩阵增量

在上述 production router test 基础上，同一隔离数据库/路由 fixture 补测以下路径，temporary test 只记录状态码与 credential 是否出现，不记录 secret 明文：

| 场景 | HTTP | 凭据 |
|---|---:|---|
| 同 workspace、daemon-b runtime、未 claim task，由 daemon-a bearer 请求 | 200 | 返回 |
| 同 workspace、daemon-b runtime、已完成 task，由 daemon-a bearer 请求 | 200 | 返回 |
| 相同 task，plugin installation 已 disable | 200 | 返回 |
| 相同 task，hook `mcp_approvals` 清空 | 200 | 返回 |
| 其他 workspace 的有效 task | 404 | 未返回 |
| 不存在的 task ID | 404 | 未返回 |

此矩阵仅描述固定 SHA 的实测行为，不把前三种类型的读取视为安全通过。daemon token 行按真实格式/哈希/有效期存入隔离库，但不是 claim handler 签发；Redis/cache 撤权、PAT/JWT/member 与在途连接未测。临时测试、PostgreSQL 和 Go cache volumes 均已删除，Mutica 工作树保持干净。PLG-MCP-01 继续 `partial`。


### 2026-11-26 · 真实 claim-issued mdt_ token 跨任务复现

- 使用 production router 建立 MCP plugin package/installation，隔离 DB 中配置 hook secret 与一个 schema-pinned approval；创建 daemon-a 与 daemon-b 的两个 runtime、Agent、issue/task。
- 通过用户登录态访问真实 `POST /api/daemon/runtimes/{runtimeA}/tasks/claim`，确认 claim 成功、响应包含获批 MCP connection 和 `remote_mcp_daemon_token`。随后按返回 token 的 hash 查询 DB，确认 daemon_id/workspace 匹配 daemon-a 与目标 workspace，expiry 约 24h，表明 token 在该 claim transaction 中持久化。
- 将 claim-issued token 用于 production `GET /api/daemon/tasks/{taskB}/plugin-mcp/{contributionId}/credential`，其中 taskB 未 claim 且属于同 workspace daemon-b runtime；接口返回 HTTP 200，响应含 credential。安全拒绝断言失败。响应体/明文 token 不写入日志。
- 结论：这已验证由真实 claim 事务签发的 `mdt_` 可对同 workspace task 做跨任务 credential lookup；不只是手工构造 token 的验证。production router 另测跨 workspace/unknown task 404，以及终态 task/disabled installation/空 approval 仍可读。Redis-backed cache/revoke、PAT/JWT、member role、token 到期与在途连接尚未覆盖。隔离 Postgres、临时 Go volumes/test source 均已清理；Mutica 固定 SHA 代码干净。

### 2026-11-26 · 普通 workspace member JWT 凭据读取实测

- 在 PostgreSQL 17 隔离容器和真实 `NewRouterWithOptions` 路由中，以有效 issue-linked queued task、加密 plugin secret 和有效 MCP installation 构造对照；请求实际 `/api/daemon/tasks/{id}/plugin-mcp/{contributionId}/credential`。
- 普通 `member` 角色用户的 JWT 返回 HTTP **200**，响应包含 secret；有效 JWT 但不属于该 workspace 的用户返回 **404**，响应不含 secret。临时测试 `go test ./cmd/server -run '^TestT09OrdinaryWorkspaceMemberJWTCanResolvePluginMCPSecret$' -count=1 -v` 通过，日志只输出状态码和布尔值，不输出 secret。该通过表示测试复现了当前行为，不表示安全期望通过。
- `DaemonAuth` 的 JWT fallback 仅设置 `X-User-ID`，handler 随后仅按 workspace membership 授权；普通 member 即可进入 secret 返回路径。因此暴露面不限于 daemon token：同 workspace 普通成员也能读取该 workspace MCP hook 凭据。非成员拒绝边界有效。
- 临时测试文件已删除；隔离 PostgreSQL、Go module/build volumes 已停止并移除。Mutica 固定 SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 未修改。PAT、Redis/cache 撤权、TTL 与在途连接仍未测；PLG-MCP-01 继续 `partial`，T09 未封口。

### 2026-11-26 · 普通 workspace member PAT 凭据读取实测

- 沿用真实 production router、加密 MCP secret、有效 issue-linked task 和 PostgreSQL 17 隔离库，签发并按 Mutica PAT 哈希格式存储 `mul_` token 后访问同一 credential endpoint。
- 普通 workspace `member` PAT 返回 **200+credential**；有效但非 workspace 成员的 PAT 返回 **404/no credential**。临时隔离测试 `TestT09OrdinaryWorkspaceMemberPATCanResolvePluginMCPSecret` 通过，日志只记录状态与是否包含 secret。
- 因此已验证 daemon token、JWT、PAT 三种身份路径中的同 workspace task credential 行为；成员资格限制了工作区边界，但普通成员角色不阻止读取 workspace plugin secret。Redis-backed cache、membership/PAT 撤权后旧缓存、TTL、在途连接仍未知。
- 临时测试文件、隔离 PostgreSQL 和 Go module/build volumes 已清理；固定 Mutica SHA 未修改。PLG-MCP-01 继续 `partial`，T09 未封口。

### 2026-11-26 · Redis auth cache TTL 与撤权失效核验

- 在 disposable Redis 7 与 PostgreSQL 17 中运行 `go test ./internal/auth -run 'Test(PATCache|DaemonTokenCache|MembershipCache|NewPATCache|NewDaemonTokenCache|NewMembershipCache)' -count=1 -v`：**15/15 passed**，覆盖 Redis Set/Get/Invalidate、用户键隔离、TTL 上限和过期时间 clamp。源码常量为 PAT/daemon token `AuthCacheTTL=10m`、membership `MembershipCacheTTL=5m`。
- handler 层 Redis + isolated MySQL 测试：成员删除、角色更新、离开 workspace、删除 workspace 的 membership cache invalidation **4/4 passed**；另用临时测试验证 PAT revoke handler 在数据库撤销后清除 PAT cache，以及 DeleteMember 的 runtime/token revocation 同时清除 daemon token cache，**2/2 passed**。
- 可确认成功失效时凭据/成员授权缓存被立即清除；若 Redis `DEL` 失败，代码记录 warning 并依赖 TTL 收敛，因此 PAT/daemon token 最长约 10 分钟、membership 最长约 5 分钟。尚未模拟 Redis 故障并实际测量 credential endpoint 在这段窗口内的访问，也未用 Redis-backed caches 重跑此前凭据路由矩阵。
- 临时测试文件、isolated PostgreSQL/Redis 与 Go volumes 已清理；Mutica 代码树未改动。PLG-MCP-01 保持 `partial`。

### 2026-11-26 · credential route Redis cache hit 与撤销故障窗口

- 在 isolated PostgreSQL 17 + Redis 7 上，以 production router 和同一 MCP hook credential fixture 验证完整 PAT 路径。Redis 权限正常时：首次及第二次（PAT 与 workspace membership cache 已命中）credential 请求均返回 **200+credential**；生产 `DELETE /api/tokens/{id}` 返回 **204** 并移除 PAT cache key；之后同一 bearer 请求返回 **401/no credential**。
- 对照故障注入通过 Redis ACL 禁止 `DEL`，保留缓存的 `GET/SET`。PAT 撤销仍在数据库提交并返回 **204**，日志记录 `pat_cache: invalidate failed`；PAT cache key 留存，随后 credential endpoint 在 token 行已 revoked 的情况下仍返回 **200+credential**。临时 test 的 sanitized assertion 输出 `credential_after_revoke=200/true`，没有打印 secret。
- 这是实测的 best-effort cache invalidation 行为：正常 Redis 立即收权，Redis 删除权限/服务不可用时，缓存 PAT 可继续通过认证，直到缓存 TTL（最多 10 分钟）。与前文“预计等待 TTL”一致，但现在已由 production credential route 故障注入直接证实。故障窗口不是 AgentFlow 应照抄的权限目标；AgentFlow 验收需在授权撤回后对已撤销 token fail closed，或把更弱的撤销 SLA 作为明确、安全审查过的 intentional difference。
- 临时 router 测试文件、isolated PostgreSQL/Redis 与 Go cache volumes 已清理；Mutica 固定 SHA 和产品代码均未修改。PLG-MCP-01 继续 `partial`，T09 未封口。

### 2026-11-26 · daemon token Redis cache failure + member revocation

- 使用 production router、Redis ACL 禁止 `DEL`、有效 workspace member/runtime/agent/task、MCP secret 和数据库中 hash-backed `mdt_` token。首次 credential 请求返回 **200+credential** 并把 daemon token identity 缓存到 Redis。
- 随后调用 production `DELETE /api/workspaces/{workspaceId}/members/{memberId}`。事务删除 member、使其 runtime offline、archive Agent、cancel task，并删除 daemon token 行；handler 日志确认 `daemon_tokens_revoked=1`。Redis 因 ACL 拒绝 `DEL`，记录 `daemon_token_cache: invalidate failed`，缓存 identity 仍留存。
- 使用已移除成员的原始 `mdt_` bearer 再次请求同一（已取消）task 的 MCP credential endpoint，返回 HTTP **200+credential**。数据库 token row 计数已为 0，响应凭据只以布尔值核验、没有输出明文。临时 assertion 通过是因为它断言观察到的漏洞行为。
- 结论：Redis invalidation failure 使 daemon token cache 保留已撤销身份，credential handler 又只核对 workspace、不检查 task status/runtime/daemon/lease，故成员移除、runtime offline 和 task cancel 都未阻止该 secret read；窗口受 daemon token cache TTL 上限约 10 分钟约束。此已确认 Mutica 当前安全风险，不是 AgentFlow 应复制的差异。AgentFlow 应在 DB 撤销后 fail closed；还须验 cache failure、runtime/task 状态与 fencing 全链路。
- 临时测试文件、隔离 PostgreSQL/Redis 与 Go volumes 已清理；Mutica 固定 SHA 未改。PLG-MCP-01 继续 `partial`。

### 2026-11-26 · 正常 Redis 下真实 claim-issued daemon token 撤权闭环

- 在独立 PostgreSQL 17 + Redis 7 上运行临时 production-router 测试 `TestT09ClaimIssuedDaemonTokenRevokedOnMemberRemovalTmp`。先通过真实 claim API 领取 MCP-enabled task；读取 HTTP 返回的 `mdt_` bearer 后，以 hash 查询确认 token 行绑定 workspace/daemon。对该 task 的 credential endpoint 首次访问为 **200+credential**，并确认 Redis daemon-token cache 已命中。
- 随后调用真实 workspace member DELETE 路由移除签发者。生产事务撤销 runtime、归档 Agent、取消 task 并删除 daemon token；Redis 正常时 cache 查询为 miss。原始 claim-issued bearer 再请求同一 credential endpoint 返回 **401/no credential**。日志记录失效前后的状态，不打印 bearer 或 secret。完整定向命令为 `go test ./cmd/server -run '^TestT09ClaimIssuedDaemonTokenRevokedOnMemberRemovalTmp$' -count=1 -v`，结果 PASS。
- 数据库迁移运行到 `512_starter_kit_seed` 并成功完成。测试输出另有一条由无 chat session 的测试任务清理触发的 Telegram outbound identity 错误；与目标路由断言无关，不作为通过依据。
- 临时测试文件、隔离 PostgreSQL/Redis 和 Go module/build volumes 已删除；Mutica 固定 SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 未改。此项只证明正常 Redis 下已填充的 `mdt_` cache 在真实成员撤权时清除并被 credential endpoint 拒绝；TTL 到期、在途连接、grant 成功 discovery/write 和其他资源矩阵仍待测。PLG-MCP-01 继续 `partial`，T09 未封口。


### 2026-11-26 · AgentFlow `/api/watch` 用户隔离与撤权

- **RED 证据**：使用真实 auth middleware、普通成员与 admin 用户、disposable MySQL 工作流数据，新增回归先观察到 Alice 的 SSE 含 Bob 私有 workflow 的 `resource_id` 和 `payload.name`。另在 SSE 轮询 sleep 期间禁用 Alice 并追加 Bob 事件，原实现仍发送撤权后的事件。
- **修复**：`list_visible_changes` 在序列化前只选择 workflow 类型并按 owner 限制；admin 看见全部已注册 workflow，未知资源类型 fail closed。SSE 每轮查询前重新 `get_user`，每个 event 发送前再检查 active/deleted 状态，撤权后关闭流。将轮询 sleep 包成 `_poll_sleep` 以便精确测试，不干扰 ASGI/anyio 调度。
- **GREEN 证据**：`AGENTFLOW_TEST_DATABASE_URL=mysql+pymysql://root@127.0.0.1:3307/mysql python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_declarative -v`，**12/12 OK**。覆盖 admin 可见、owner 隔离、流内禁用后停止推送、游标 resync 与旧 SSE 行为。初次实现因 MySQL 不同列默认 collation 的文本 join 报错；改用 `ChangeLog.resource_id` 的整数 cast 对 owned workflow IDs 做过滤后通过。runner 自动删除 disposable schema。
- **范围限制**：此修复只覆盖 AgentFlow `/api/watch`。仍需审计其他异步及长连接入口、权限 fencing；不得据此签核 T09 整体授权矩阵。


### 2026-11-26 · AgentFlow chat/runtime SSE 撤权

- **chat SSE**：真实登录后建立 Alice 私有会话事件流；在 `_chat_event_poll_sleep` 注入期间移除 Alice 的 workspace membership 并写入新的 lifecycle event。修复前流内只检查会话 owner/workspace 字段与 task visibility，但不会确认 membership 仍有效。现在每轮读取和每个事件发送前重新读取账号、调用 `user_in_workspace`，并重验 conversation 归属与 task 当前 ACL；撤权后关闭流。`tests.test_chat_events` **6/6**。
- **runtime admin SSE**：admin-only 主机 CLI 会话流此前只在握手时 `_require_runtime_admin`。RED 测试在第一轮输出后将 admin 降为 member，并提供新的 host session；旧实现仍继续读取并发出会话。现在每个 polling cycle 与每条 session event 前重新读取用户并验证 active/admin，降权立即结束流。`tests.test_runtime_api_isolation` **4/4**。
- **联合复验**：`tests.test_declarative` **12/12**、`tests.test_chat_events` **6/6**、`tests.test_runtime_api_isolation` **4/4** 分别通过 disposable MySQL runner，总计 **22/22**。命令分别为：`AGENTFLOW_TEST_DATABASE_URL=mysql+pymysql://root@127.0.0.1:3307/mysql python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_declarative -v`、`... tests.test_chat_events -v`、`... tests.test_runtime_api_isolation -v`。
- **范围限制**：本轮覆盖已发现的三条 SSE 路由，不构成其余后台任务、webhook、executor 或跨资源 ACL 的全面授权结论；T09/T18 仍需继续。


### 2026-11-26 · AUTH-SUPPORT-02 public config

- **RED→GREEN**：新增真实匿名 HTTP + disposable MySQL 用例，先复现 `GET /api/config` 未认证 401，以及 `DISABLE_WORKSPACE_CREATION=true` 时工作区创建仍返回 201。
- **实现**：`GET /api/config` 纳入精确匿名白名单，仅投影 signup=false、匿名用户目录是否开放、workspace 创建禁用状态和对应公开 flags；不读取用户目录、不返回 secrets。新增 `DISABLE_WORKSPACE_CREATION` env 解析，创建 API 同步拒绝；LoginPage 按匿名目录 flag 决定是否查询 `/api/auth/list`；App 按工作区创建 flag 隐藏按钮。
- **验收**：`tests.test_public_config + tests.test_workspaces_api` disposable MySQL **33/33**；前端 `LoginPage.test.tsx + nav-groups.test.tsx` **39/39**；TypeScript typecheck 通过。匿名配置白名单、LAN 模式不探测用户列表、disabled API 无副作用、默认配置兼容已有 workspace 创建均有覆盖。
- **差异**：相对 Mutica，AgentFlow 仍未暴露 daemon setup URLs、VCS/CDN/analytics 公共配置或 self-host build version，故叶项 `partial`，不可标 aligned；字段对应行为仍分别属于其他叶项。

## 2026-11-29 · SCX-01 创建、详情与前端流程增量

- AgentFlow 增加评论来源子任务创建 API 与 migration 180。创建阶段在锁住的来源行上重算 preview digest；过期 token 返回 409，子任务与 `WorkItemSourceContext` 快照同事务持久化。任务详情 API 只在当前用户仍可见来源时返回来源变化；子任务详情侧栏显示冻结评论和标题/正文变化。评论列表新增“从此评论创建子任务”入口，先预览来源，再提交标题和说明。来源任务带任务附件时明确拒绝创建，暂不伪装为附件已复制。
- disposable MySQL `tests.test_comment_source_context` **7/7**：含成功创建/快照、过期 token 无副作用、任务详情保留捕获内容并报告标题/评论变化。`tests.test_migrations_discipline` **9/9**、`tests.test_collab` **63/63**。前端 `task-detail-actions.test.tsx` **24/24** 与 typecheck 通过，含评论预览、创建请求和跳转子任务交互。
- 仍缺来源/评论附件克隆和对象补偿、Agent quick-create、失败后仅请求者重试、来源删除状态闭环、快照/孤儿对象 sweeper 与重启回收；该叶保持 partial。当前 80 项 ledger 总数不变：68 partial evidence / 12 unassessed / 0 formal pass。


## 2026-11-29 · SCX-01 评论附件验收增量

AgentFlow migration 181 新增独立 `WorkItemCommentAttachment`，支持任务范围上传、绑定到评论、列表读取、任务 ACL 下载、删除清理和幂等重放。评论写入与上传记录绑定在一个 MySQL 事务内；来源预览 digest 含评论附件元数据，子任务创建复制 comment/task 附件到 child-owned task attachments，并在事务失败时补偿未被数据库引用的副本。详情、来源预览和冻结快照显示评论文件；源评论/附件发生变化进入来源差异。前端可多文件上传、移除未绑定附件、提交评论并打开下载链接。MySQL `tests.test_comment_source_context` 10/10、前端 `task-detail-actions.test.tsx` 25/25、`npm run typecheck` 通过。SCX-01 仍 partial：Agent quick-create、请求者限定失败重试、来源删除状态的浏览器验收、快照/孤儿对象过期 sweeper、评论附件并发删除/撤权下载以及 fresh-schema 迁移纪律仍未验收；不提升叶项状态。

## 2026-11-29 · SCX-01 子任务 Agent 执行上下文

- RED 验证发现：`execute_queued_task_run` 不读取 `WorkItemSourceContext`，新建的 child Agent run 只接收子任务标题/说明，冻结评论没有进入模型输入。worker 现按 child/workspace 读取不可变快照及附件副本映射，并加入执行提示词；提示词把评论、说明和文件名标为引用资料而非指令。快照损坏或超 64 KiB 时明确失败，不静默省略/截断。
- 超预算 fixture 暴露 ORM metadata 把 JSON 列创建成 MySQL `TEXT`，与 migration 的 `LONGTEXT` 不符。模型改用 MySQL `LONGTEXT` variant；disposable schema 已验证 65 KiB 快照可持久化，再由 prompt budget 正确拒绝。
- `tests.test_collab` disposable MySQL **65/65**；新增测试覆盖实际传入 ChatService 的冻结来源内容与资料边界，以及超预算 fail-closed。`py_compile` 和 scoped `git diff --check` 通过。
- 此项接通的是已创建子任务的 Agent 执行输入，不是 Mutica runtime daemon Agent quick-create enqueue。Agent quick-create、请求者限定 retry、快照/孤儿对象 sweeper、来源删除浏览器验收和并发/撤权附件矩阵仍未完成；SCX-01 继续 `partial evidence`。

## 2026-11-29 · SCX-01 来源运行请求者重试门禁

- 通用 `/runs/{id}/retry` 原先按任务管理权限开放。来源上下文任务保存的是创建者冻结的评论历史，Mutica 合同要求原请求者恢复失败 quick-create；管理员/团队拥有者代替请求者重放会绕过来源责任边界，而普通团队成员作为原请求者又可能被一般管理门禁挡住。
- 新增 `_finalize_task_retry_mutation`：重验登录态/工作区与任务当前可见性后锁定 `WorkItemSourceContext`。记录存在时仅 `requester_id` 本人可重试，并仍须通过 `_validate_assignee` 的 Agent 调用权限；无来源记录的普通任务仍由原 `_require_task_manager` 管理权限控制。详情 API 返回当前用户派生的 `can_retry`，TaskDetail 只向原请求者展示按钮。后端最终门禁负责安全性，UI 仅减少无效操作。
- RED→GREEN：新 MySQL 用例先复现管理员可重试（200，run 被创建），修复后验证管理员 403 且 run 数不变；原请求者作为 Team 普通成员可重试并成为 successor run 的 originator。`tests.test_comment_source_context` disposable MySQL **11/11**；前端 TaskDetail **27/27**，typecheck 与目标 ESLint 通过；`py_compile` 和 scoped `git diff --check` 通过。
- 这是 AgentFlow child task 的失败 run retry 权限，不等价于 Mutica quick-create task 的捕获对象转移、runtime daemon 重入队或自动 retry 去重协议。SCX-01 仍缺这些完整 quick-create/recovery 语义及生命周期 sweeper/并发验收。


## 2026-11-29 · SCX-01 跨 WorkItemRun 重试幂等作用域

- 红测复现父运行首次创建来源 child 后失败、显式 retry 生成新 WorkItemRun 并重复创建第二个 child。根因是 migration 183 的请求键把当前 run ID 当成调用身份。
- Migration 184 增加 nullable `work_item_runs.action_scope_id`；首次运行隐式以自身 run ID 为作用域，retry successor 继承已有作用域或前一 run ID，后续 retry 继续继承 root。字段不序列化给任务详情/API。来源 Agent 工具以该稳定 scope 连同 caller、Agent、capture token 和草稿生成 request key；相同请求跨 run replay 已有 child，变更草稿生成不同 key。若调用者显式复用同一 key 却改变载荷，路由仍通过 payload digest 返回冲突。
- RED→GREEN 后 disposable MySQL 定向模块组合：`test_public_agent_chat_tools + test_comment_source_context + test_collab + test_migrations_discipline` **130/130**；`test_task_execution_identity` **17/17**。随后将 migration 用例强化为从不含新列的旧表升级，`test_migrations_discipline` 单独复跑 **11/11**。新 migration 重复执行测试通过。
- 仅关闭 AgentFlow 现有 task-run/tool bridge 的跨 retry 去重；Mutica runtime-daemon quick-create/enqueue 语义裁定、过期 sweeper、评论附件并发删除/撤权下载矩阵及 T19 同版总验仍开放。SCX-01 保持 `partial evidence`。


## 2026-11-29 · SCX-01 durable clone-object cleanup

- 复核 Mutica 生命周期后确认其 30 天清理针对失败/待转移 quick-create capture；AgentFlow 来源快照在 task detail 和 child Agent prompt 中仍被消费，应随 child 保留至任务删除。AgentFlow 没有 pending capture，故不清除存活任务的成功 snapshot；该生命周期属于待签核的有意差异。
- 新增 migration 185 `work_item_source_context_object_intents`：在文件克隆前独立提交无 FK cleanup intent，child attachments、source snapshot 和 intent consumption 原子提交。若中断/rollback 导致对象无数据库引用，立即补偿 unlink；失败则由持久 worker 恢复。worker 每 60 秒一轮，batch 50，1 小时 settle，5 分钟 lease/backoff；接管过期 lease、校验 exact task path 和 symlink，删除 `.upload` / crash-left `.part`。已提交附件引用只清 intent，不删文件。
- `tests.test_comment_source_context + tests.test_migrations_discipline` disposable MySQL **29/29**；migration 用例两次运行幂等。Migration 185 后隔离 real backend/Vite/Chromium 离线及在线各 5 checks，均 `passed=true`、`errors=[]`；任务/评论附件 child-owned 副本下载字节一致，来源删除后快照仍可读。
- SCX-01 仍 partial：撤权下载/并发删除、task-bound snapshot retention 差异与 Mutica queue 路径的正式差异签核、T19 同版本终验未完成。
