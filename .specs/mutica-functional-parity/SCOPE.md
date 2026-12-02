# Mutica 对齐范围与部署剖面

## 本轮对照目标

本轮按 **AgentFlow 自托管单实例部署** 对齐 Mutica 的自托管产品行为。配置型能力按目标部署实际打开的开关验收；未配置的可选集成必须至少验证关闭态和启用态的可观测契约，不能因为本机没有密钥就当作 Mutica 没有此功能。此剖面限定比较和最终部署验收环境，不改变 AgentFlow 的产品形态或限制未来 SaaS 能力。

依据：AgentFlow 根 [README.md](../../README.md) 将运行描述为 MySQL 后端和 Vite 前端；[agentflow.target.in](../../deploy/systemd/user/agentflow.target.in) 启动本地 MySQL、后端和前端；[agentflow-mysql.service.in](../../deploy/systemd/user/agentflow-mysql.service.in) 明确使用本机独立 MySQL。该形态与用户此前实际检查的局域网 Web 部署一致。

Mutica 侧的自托管分支由固定 SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 佐证：

- `.env.example` 将 `MULTICA_CLOUD_URL` 留空作为 self-host 默认，并说明该 URL 提供 Fleet、Billing、entitlement 与 seat-capacity 服务。
- `server/internal/handler/handler.go` 的 `Config.CloudURL` 注释说明空配置用于自托管，Cloud endpoints 返回 403。
- `server/internal/handler/cloud_runtime_test.go::TestCloudRuntimeDisabledReturnsForbidden` 和 `cloud_billing_test.go::TestCloudBillingDisabledReturnsForbidden` 固定了未配置时的 403 契约；`featureflags/keys.go` 把 workspace subscription rollout flag 默认设为 false，测试也断言关闭时不会调用上游。
- `router.go` 将 Composio 与 Stripe/cloud proxy 分开：Composio 需 `COMPOSIO_API_KEY` 及 feature flag，可选地运行于自托管；不因 Cloud URL 为空而一并排除。

## 自托管范围结论

| 功能 / 入口 | 本轮处理 | 依据和验收边界 |
|---|---|---|
| Cloud runtime 节点管理与 exec | `not-a-feature` 候选排除，不进入自托管 AgentFlow 的产品功能对齐分母；仍进入部署兼容检查 | 该功能代理 Mutica Cloud Fleet；Cloud URL 未配置时明确 403。最终部署检查确认 AgentFlow 不误调用/伪装提供托管节点。保留 SaaS 对照及原始入口。 |
| Cloud billing、seat、subscription、Stripe webhook | `not-a-feature` 候选排除，不进入当前产品对齐分母；检查关闭态/API 暴露 | 依赖 Mutica Cloud Billing；cloud proxy 未配置即 403，workspace subscriptions rollout flag 默认 false。该决定只覆盖自托管目标；今后 SaaS profile 需要另立范围。 |
| 官网、contact sales、cloud waitlist | `not-a-feature` 候选排除 | 本轮交付物是 AgentFlow 自托管应用，不包含 Mutica 的官网获客 funnel 或销售处理系统。保留入口索引；排除不代表宣称两站行为对齐。 |
| Feedback | 纳入产品清单，候选 `FEEDBACK-01`，源码状态 `missing` | 这是已登录用户的应用内产品反馈，依赖并非 SaaS Cloud。Mutica 有独立表、限频和输入校验；AgentFlow 全仓仅找到测试运行器反馈 UI，未找到产品反馈 API、持久实体或集成入口。按当前“Mutica 既有应用能力对齐”目标纳入，不因自托管排除。 |
| Client usage telemetry | 纳入产品清单，候选 `TELEMETRY-01`，源码状态 `partial` | Mutica Web 与 Desktop 均发送 client installation usage；AgentFlow Web 已新增登录态安装/UTC 日登记，最小字段、90 天保留、用户提示、关闭和删除入口已定义并验收。AgentFlow 当前没有 Desktop app，因此 Desktop runtime probe 暂缺；服务端运行指标不能替代客户端安装登记。 |
| Self-host instance telemetry | 纳入产品清单，候选 `INSTANCE-TELEMETRY-01`，源码状态 `partial` | 与客户端 usage 是独立数据流：固定 Mutica SHA 默认每日向固定 first-party collector 发送部署聚合快照，仅 `DO_NOT_TRACK=1/true`（trim/case-insensitive）opt out；禁用时不创建 collector/HTTP sender。事件包含随机 instance UUID、版本、粗粒度部署规模 bucket 和过去 24h task totals。AgentFlow 已按固定合同实现 default-on 部署快照、`DO_NOT_TRACK=1/true` opt-out、关闭时零 collector/sender 构造、MySQL durable retry 和部署说明；disposable MySQL 双 worker 租约竞争、日去重及旧 owner 租约过期后的 pending 快照接管已验；真实 endpoint 投递及部署制品健康仍待验。workspace 删除不会清除既有 deployment-level pending snapshot；快照无 workspace ID，仅在成功发送或跨日过期后清除，需保留该边界说明。 |
| Client product analytics | 纳入产品清单，候选 `ANALYTICS-01`，源码状态 `missing` | 与上述两种 telemetry 不同：Mutica Web/desktop 客户端可在公开配置提供 PostHog key 时发送明确产品事件和脱敏后的异常；`ANALYTICS_DISABLED=true/1` 或无 key 时不初始化。自托管 key 可选，无 key 是合法零发送配置；设置 key 后的固定 SHA 的事件白名单为 `client_unresponsive`、桌面 `client_crash` 和脱敏 `$exception`；身份属性包含 user id/email/name。事件白名单、异常脱敏、身份 reset 与关闭态网络行为仍要验收。Mutica server-side product events 已仅记 Prometheus，不纳入此客户端叶项。AgentFlow 未找到对应 analytics SDK/事件管道。 |
| Composio | 保留为可选功能候选，验关闭态和配置启用态 | Mutica 的 API key 和独立 feature flag 控制初始化；未配置时返回 503，不能把可选开关当 SaaS-only。真实 OAuth/toolkit 用例需要临时测试凭据。 |
| 客户端生成的聊天快捷建议刷新 | 纳入对话行为候选 `CHAT-SUGGEST-01` | 路由已认证且绑定一个会话；单独核对刷新触发、结果持久化/展示、错误和会话 owner 隔离。不可与会话队列控制或任务快捷操作混为一项。 |
| Mutica dashboard marketing pages 与 favicon | `not-a-feature` 候选排除，页面仍留在入口索引 | 目标是应用功能与部署，不移植竞争产品官网内容或品牌静态资源。若页面包含登录/邀请/绑定等业务入口，则仍按相应叶项验收。 |
| 维护 listener 与 `maintenance` CLI | `not-a-feature`（内部 PostgreSQL schema/data migration operator），单列部署兼容检查 | `MAINTENANCE_PORT` 为空时不创建 listener；配置后只绑定 `127.0.0.1`。固定 SHA 只注册 `issue_status_category` processor，要求 Mutica migration 478，执行 PostgreSQL 特定 SQL；这不是 AgentFlow 的用户任务/状态管理能力。AgentFlow 保持 MySQL-only，并由自身迁移管理 schema。验收部署时确认默认关闭、若启用则不监听非 loopback 地址。 |
| Mutica CLI 的 `config`、`update`、`version` | `not-a-feature`（客户端本地配置及分发/诊断工具）；命令入口留在 ENTRYPOINTS | `config` 仅管理 CLI 本机 server/profile 参数；`update` 只从 GitHub Releases/Homebrew 更新 CLI；`version` 输出客户端构建信息。这些是客户端安装工具，不作为 AgentFlow Web 服务端 parity 叶项。CLI 的其他 18 个业务/身份/runtime 命令仍映射至同一产品叶项并按其操作验收，不另重复计数。 |
| Mutica Hermes runtime 持久记忆 | 纳入产品功能清单，候选 `AG-MEM-01` | Managed Hermes 将 `memories/` 挂到按 daemon profile/Agent/Hermes profile 隔离的持久文件 store，跨 task 保留；旧 task-local 文件仅迁入空 store，迁移失败 fail closed；默认 90 天 GC，环境变量可禁用，active store 会被保护。无通用 memory CRUD/RAG；skill-less/无 store 和并发写有明确边界。AgentFlow `AgentMemory`/`MemorySpace`/`KnowledgeSource` 是扩展实体，不能互相替代；分别记各自验收。 |

## AgentFlow 自有记忆/知识扩展（不计入 Mutica parity 分母）

Mutica 清单的 PRO-05 仅覆盖项目描述进入执行 brief，AG-MEM-01 仅覆盖 Mutica Hermes runtime 文件记忆。AgentFlow 的 `AgentMemory`、项目 `MemorySpace`、`KnowledgeSource`、公开挂载及 Team Leader 引用属于独立产品能力，继续保留并须在总交付版本验收；不得将其测试结果用作 Mutica 叶项通过证据。验收至少覆盖：

- 正常对话、任务执行、项目上下文/场景，以及 `team_agent_actions.py` Leader 旁路分别验证来源选择、引用和 caller/target ACL。
- Private/public/disabled/unindexed/revoked 来源，以及 Agent/Project owner、成员和跨 owner 调用；在挂载、实际 prompt 生成、在途结果发布各重新核权。
- KnowledgeSource 删除按 `source_id` 清理对应 JSON-linked document chunks，并在提交后经 Agent 目录/符号链接校验清理上传文件；若 unlink 暂时失败，会持久记录 pending cleanup、错误和次数，由后台 worker 重试，越界路径及符号链接转 blocked 且不删除。当前工作树 `tests.test_knowledge_source_security` MySQL 定向回归验证删除后旧 chunk 不进入检索、同名文件不误删、I/O 失败重试及索引任务代际 fencing。进程启动会恢复 `uploading/processing/indexing` 本地文件源，缺失或不安全文件转 failed。仍未单独验收多实例同时启动恢复的竞争，以及盘点并清理无 KnowledgeSource 行关联的 orphan 上传文件；这两项不得描述为已恢复/清理。
- AgentMemory TTL 读取会过滤过期行，查询和有界清理受当前 Agent、owner、domain 限制；当前工作树 `tests.test_agent_execution_context` MySQL 定向回归覆盖 owner/Agent 不越界删除、每请求最多清理 500 条、domain 隔离与最近记忆排除过期记录。`load-memory` 是同 owner、同 domain/capability 记忆组读取入口，允许跨 Agent 复用同域记忆；已补正反向回归证明同域匹配可读、异域与其他 owner 不可读。并修复 capability 检索先 limit 后过滤导致目标记忆被无关新记录挤出的缺陷。检索/引用结果不得因 substring/SQL LIKE 冒充 vector/embedding 语义；当前源码中外部 DB/API source connection test 不等于外部数据同步或索引。

详细实现历史见 [资源与知识挂载计划](RESOURCE-KNOWLEDGE-MOUNT-PLAN.md)；这些扩展缺口继续计入 AgentFlow 自身安全与产品终验，不增加 Mutica parity 叶项分母。

## 冻结前剩余核对

- 按此部署剖面为所有 conditional endpoint、worker、feature flag 记录启用条件和期望关闭响应。
- FEEDBACK-01、TELEMETRY-01、INSTANCE-TELEMETRY-01、ANALYTICS-01 和 CHAT-SUGGEST-01 的 AgentFlow 等价实现搜索已完成，分别记录在 Inventory/Crosswalk 中，其中 INSTANCE-TELEMETRY-01 已为 partial。Mutica telemetry 已区分 Web/Desktop client reporter 与 self-host backend daily snapshot worker；另有独立 PostHog client event/exception pipeline。三类数据流均在本轮目标内，不因缺少桌面应用、未配置 key 或 SaaS 服务依赖而排除；未配置 PostHog key 时只验关闭态，不声称已验发送态。
- 核对部署中的 feature flag、API key 和外部服务开关来源；不得读取或输出密钥值。报告配置键是否设置即可。
- 对上述 `not-a-feature` 候选，保留 Mutica 源码、Self-host 证据和本节的范围决定，防止日后误报成 `aligned`。

## 发布物与一次性运维工具边界（2026-11-26）

固定 Mutica SHA 的 release workflow 生成 CLI archives/Homebrew、GHCR backend/web 多架构镜像、OCI Helm chart 和 Linux/Windows desktop installers；macOS desktop 需人工签名发布。backend 镜像包含 server、CLI、migrate、maintenance 及两种 backfill，但 entrypoint 仅自动执行 migration 和 server。四个 backfill 是运维数据修复入口，不属于用户产品功能分母；对 AgentFlow MySQL 自托管目标，不移植这些 PostgreSQL 操作工具。

Mutica 源码侧没有应用级 backfill 调用权限或审计记录，命令由持有 PostgreSQL `DATABASE_URL` 的 operator 直接运行。部署验收需要外部运维 runbook 证明 DB 凭据角色限制、审批/工单记录、release/migration 顺序、执行前影响复核、命令输出留存、失败恢复和完成判据。`backfill_task_usage_hourly` 的部分月份选项会永久跳过历史 bucket；`backfill_delegated_failure_settled` 和 `backfill_issue_last_activity` 无 dry-run；`backfill_codex_usage_cache` 默认 dry-run 且 mutation 需要显式 `--execute`。这些安全阀是源码行为，不替代授权记录。

当前固定 SHA 没有本地 release tag/对应发布资产，因此仅完成 workflow 的 source-level 打包核对；对该 SHA 的发布资产核验仍是终验门禁，必须等它被打 tag 并且 release workflow 结束后，按 GitHub assets、镜像 digest/labels 和 Helm chart metadata 核对 commit/tag 一致性。
