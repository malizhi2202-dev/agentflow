# Mutica 功能清单与验收进度

参照 Mutica `757732a205239357e8893ffbf20b8cb465bc1a83`。下表汇总 AgentFlow 工作树的既有证据。每个 ID 跳转到原台账中的双方实现入口。定向测试、浏览器和真实 CLI 标记只覆盖表中写明的行为。历史证据保留其原有代码版本和环境，交付版本的终验单独记录。

**旧台账登记 46 项。** 当前行内状态统计为 40 项部分对齐、1 项在所列边界内对齐、2 项有意差异、1 项缺失、1 项明确后置（AG-03）和 1 项自托管 not-a-feature（BILL-01）。PRO-02 根据用户要求保留 AgentFlow 独立项目 owner/member 授权，ISS-08 保留结果不明时不自动重放，两项均为有意差异。此数只描述历史旧台账；按 [候选项归并决议](CANDIDATE-LEAVES.md) 和 [自托管范围](SCOPE.md)，最终功能分母已冻结为 80 个叶项。

## 如何读验收程度

| 程度 | 证据口径 |
|---|---|
| 源码 | 已找到双方入口或确认缺失、排除；尚无对应实跑证据 |
| 定向 | 有具体 API、MySQL、前端组件或运行记录，记录实际覆盖的分支 |
| 浏览器 | 已有历史浏览器流程证据，表内写明走通的用户操作 |
| 真实运行时 | 已调用真实 CLI 或实际启动 MCP 测试服务，表内写明实跑范围 |
| 交付通过 | 该项通过标准的证据齐全，并能追溯到交付版本；项目总体交付另过全量门槛 |

“当前验收程度”表示这一行已有证据的类型和范围。复合功能中已验和待验的子行为分别看对应列。通过标准里的正例、权限拒绝、持久状态、重启和并发按适用性执行，验收记录附上命令、版本、环境、结果和证据位置。

## 2026-11-28 计数口径纠偏

- 最终功能分母已冻结为 **80 个唯一叶项**；当前源码初判为 `partial 64 / missing 12 / aligned 2 / intentional-difference 2`。这只是实现/源码判断，不是已验收数量。
- 目前这张 80 项表没有逐项“交付通过”字段；按目标要求的完整验收口径，**正式登记为交付通过：0 项 / 80 项**。这里的 0 表示尚未建立同一交付版本上的逐叶项最终通过记录，**不表示 0 项代码已实现或 0 项定向测试通过**。已有的大量 MySQL、前端、浏览器和真实 CLI 证据仍在下方逐项记录，但没有统一映射成“当前证据已满足该叶全部标准”的计数。
- 候选表另有 **47 个候选 ID**，源码初判 `partial 32 / missing 11 / aligned 1 / not-a-feature 3`；这些是归并/拆分和范围裁定输入，不能与 80 项相加，也不是验收分母。
- 新增 A～D 有 **15 条明确验收 ID**（A1–A5、B1–B3、C1–C3、D1–D4）；当前尚未形成同一交付版本的已通过/未通过汇总。

因此目前可以准确回答“清单大约列了多少项”，但不能诚实地给出实际已验收比例。T09 封口时必须补上固定分母和每个叶项的 `未验 / 部分证据 / 验收通过 / 有意差异通过 / 排除` 状态；随后每批维护该计数，不能再用源码初判或定向测试数量替代。

## T09 最终叶项映射表（80 项，分母已冻结；行为验收仍进行中）

此表把旧清单与候选归并后按叶项列全；每项的完整行为边界和通过条件见最后一列所指的逐项验收定义。`partial/missing` 等是当前源码初判，不表示已验收。分母与自托管范围已冻结；入口全集、角色/副作用矩阵和逐项验收证据仍在核验。旧 `AG-03` 保持 deferred、旧 `BILL-01` 与 `MAINT-OPS-01/CLOUD-RT-01` 排除自托管产品分母；旧 `PLG-01` 被八个 plugin 子叶替换。

| 最终叶项 ID | Mutica 功能 | 当前源码初判 | 逐项验收标准 |
|---|---|---|---|
| `ISS-01` | 任务列表、详情、分组、子任务、筛选分页 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ISS-02` | 创建、编辑、删除、状态流转、指派、排序、版本冲突 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准；`issue assign` 源码语义与待验收矩阵见 [T09 CLI task-family evidence](evidence/T09-CLI-TASK-FAMILY-2026-11-29.md) |
| `ISS-03` | 任务评论、回复、编辑删除、解决讨论、提及触发 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ISS-04` | 执行活动、日志、领取、取消、重试和恢复 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ISS-05` | 表格筛选、统计、标签、自定义属性与视图 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ISS-06` | 工作区七个内置状态、自定义状态、排序、归档 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ISS-07` | 订阅、退订、子树退订、表情回应、任务附件 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ISS-08` | 任务运行中执行器失联后的恢复 | intentional-difference | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `PRO-01` | 项目创建、列表、详情、搜索、规划和删除 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `PRO-02` | 项目访问授权模型 | intentional-difference | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `PRO-03` | 项目仓库、目录与执行资源 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `PRO-04` | 项目关联任务、自动化和执行 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `PRO-05` | 项目描述与执行上下文 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `TEAM-01` | 团队创建者、管理者与成员访问 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `TEAM-02` | 人类和 Agent 成员、换 Leader | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `TEAM-03` | 成员状态、活动及当前任务 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `TEAM-04` | 分派、Leader 执行、团队归档或删除 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `CHAT-01` | 私有会话、发消息、历史、事件 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `CHAT-02` | 自动标题、改名、置顶、归档、删除、未读 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `CHAT-03` | Web 会话的 Agent 归属 | aligned | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AG-01` | Agent 创建、列表、编辑、可见性、归档恢复、运行控制 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AG-02` | Agent 工作状态、运行时就绪、离线恢复 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AG-04` | Skill/MCP 挂载启停、工作区 MCP 库、运行时本地技能覆盖 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `SKL-01` | 技能目录、搜索、文件、标签、导入导出与刷新 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AUTO-01` | 自动化规则、负责人、项目、协作者、归档 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AUTO-02` | 手动、定时、Webhook 触发 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AUTO-03` | 自动化创建任务、仅运行、团队派发及终态回写 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `AUTO-04` | 运行和投递历史、分页、幂等、崩溃恢复、重放 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `INB-01` | 收件箱、已读归档、筛选、未读汇总 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `WSP-01` | 工作区创建、列表、详情、成员管理与退出 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `WSP-02` | 工作区分享链接、匿名预览与加入 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `WSP-03` | 工作区资料、头像、仓库、设置和任务编号 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `WSP-04` | 删除工作区及清理成员、运行和资源 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `WSP-05` | 邮箱邀请、撤销、接受和拒绝 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `USER-01` | 个人资料、头像、语言、时区 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `USER-02` | 个人访问令牌创建、列表、续期、撤销 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `USER-03` | 通知类别偏好 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `VIEW-01` | 保存和共享视图、置顶排序 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `SEARCH-01` | 任务、项目和技能搜索 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `CHAN-01` | IM 安装、身份绑定、收发、会话关联与解绑 | partial | WeCom outbound 是当前已确认的产品缺口；AgentFlow 的 Feishu/Lark、Slack、Telegram、DingTalk delivery ledger 不能代替 WeCom adapter。固定 Mutica 启动/relay 证据及 AgentFlow adapter/test 对照见 [worker 签核](evidence/T09-WORKER-SIGNOFF-2026-11-29.md)。其余已支持渠道和完整安装/入站/外发/撤权链仍需逐角色验收。 |
| `SCM-01` | GitHub App、仓库授权、VCS 连接、Issue/PR 同步 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `OBS-01` | 工作区/项目用量、Agent 指标、运行态和失败趋势 | partial | [INVENTORY.md](INVENTORY.md)：对应旧功能行的验收标准 |
| `ONB-01` | 首次使用、连接运行时、Mika 首会话 | partial | [ONB-01 服务端状态证据](evidence/ONB-01-2026-11-29.md)：问卷、向导、工作区创建/运行时跳过和 Mika 私有首会话 API 已实现；真实运行时首轮与完整浏览器矩阵待验 |
| `PLG-PKG-01` | workspace 内 plugin package 列表、上传发布、local package 发布和删除；已发布 artifact/version 不可变 | aligned | [PLG-PKG-01 acceptance evidence](evidence/PLG-PKG-01-2026-11-30.md)：disposable MySQL API/migration 6/6，workspace package UI 2/2；T19 同版总验收仍待完成 |
| `PLG-INSTALL-01` | 已安装插件列表、安装前预览与授权、安装/升级、配置、启停、卸载 | partial | [PLG-INSTALL-01 lifecycle evidence](evidence/PLG-INSTALL-01-LIFECYCLE-2026-11-30.md)：MySQL/API 5/5、migration 1/1、UI 6/6；真实调用撤权、在途状态和 runtime rollback 未验 |
| `PLG-TOKEN-01` | 插件 installation bearer token 的轮换与撤销 | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `PLG-ACTION-01` | Plugin Action API 与 browser-session bridge：读取上下文/任务/评论，按授权修改任务或评论并记录调用 | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `PLG-HOOK-01` | Agent 任务手动 hook、plugin callback 与 schedule hook dispatch | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `PLG-MCP-01` | 插件贡献 MCP tool 的发现、显式批准和运行凭据解析 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `PLG-STORAGE-01` | Plugin Action API 的 installation-scoped user/workspace storage CRUD | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `PLG-SURFACE-01` | 独立 origin 托管的插件 UI surface launch 与 sandbox boundary | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `AG-MEM-01` | Hermes Agent 按 daemon profile、Agent 与 Hermes profile 隔离的持久文件记忆、旧 task-local 迁移及过期 GC | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `AUTH-CLI-01` | 浏览器批准 CLI、短期授权交接与 CLI 创建 PAT | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `AUTH-LOGIN-01` | 邮箱验证码与 Google 登录、身份绑定及登录限流 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `AUTH-SESSION-01` | Web session 刷新、注销和撤销 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `AUTH-SUPPORT-02` | 匿名读取公开部署与客户端能力配置 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `ANALYTICS-01` | 客户端 PostHog 产品事件、身份生命周期及脱敏异常上报 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准；[ANALYTICS-01 evidence](evidence/ANALYTICS-01-2026-11-29.md) |
| `CHAT-DRAFT-01` | 取消后会话输入的服务端持久恢复 | partial | 真实在线 Chromium 验证停止→刷新→回填→消费；owner ACL/异步取消/归档保留历史 MySQL 回归通过。附件恢复与 T19 最终版本验收未完成。 |
| `CHAT-PIN-01` | 会话侧 Agent 固定列表增删 | aligned | workspace pin table + migration 195; MySQL/API + migration **7/7**, ConversationCenter **11/11**, typecheck/build pass. Scope includes five-pin cap/order, caller+workspace isolation, workspace switch, visibility revocation and cleanup. Legacy mapping preserves the old table and deterministically activates at most five rows. [Acceptance evidence](evidence/CHAT-PIN-01-WORKSPACE-ORDER-2026-11-30.md); T19 final gate remains separate. |
| `CHAT-QUEUE-READ-01` | 当前会话队列快照及用户待处理任务列表读取 | intentional-difference | AgentFlow 按产品约定展示 queued/running；离线消息保持 queued 并展示 wait reason，claim 后原子转 running。Mutica 的 dispatched/deferred 不作为独立 Web 状态；local-directory wait 不在此叶项签核，DIR-01 仍 partial。复用 MySQL 31/31、前端 16/16 与 offline/online queue 浏览器证据。见 [状态模型决定](evidence/CHAT-QUEUE-READ-01-STATUS-MODEL-DECISION-2026-11-30.md)。 |
| `CHAT-QUEUE-CLEAR-01` | 清空当前会话待处理 follow-up | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `CHAT-QUEUE-PRIORITIZE-01` | 将指定待处理 follow-up 提前到队首 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `CHAT-SUGGEST-01` | 为指定聊天会话重新生成快捷建议 | aligned | Migration 194 持久化 assistant-turn 建议；历史读回、替换、失败不覆盖和权限隔离已通过 MySQL 8/8、ChatWindow 25/25 与 offline/online Chromium reload/send。见 [持久化验收](evidence/CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md)；T19 同版交付门禁另计。 |
| `DIR-01` | Web 浏览工作区关联主机的本地目录 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `FEEDBACK-01` | 登录用户提交产品反馈及频控/上下文校验 | aligned | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `HITL-01` | 任务线程中的人工等待标记、人员回应、liveness 通知及任务恢复/默认裁决 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `INT-COMPOSIO-01` | Composio OAuth 授权初始化、回调和连接撤销 | missing | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `QACT-01` | 工作区快捷操作定义的创建、列表、编辑、删除 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `QACT-02` | 快捷操作按任务上下文预览与执行 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `RT-01` | 已注册 Agent runtime 列表、信息更新与删除门禁 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准；[定向证据](evidence/RT-01-2026-11-28.md) |
| `RT-USAGE-01` | 单个 runtime 的 token 用量与按 Agent/小时分解 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准；[定向证据](evidence/RT-USAGE-01-2026-11-28.md) |
| `RT-ACTIVITY-01` | 单个 runtime 的小时级任务活跃统计 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `RT-03` | daemon 上的 runtime 更新请求及结果查询 | partial | [RT-03 行为证据](evidence/RT-03-2026-11-29.md)：MySQL 请求状态机/ACL 已验；真实 updater 和 daemon 执行仍缺 |
| `RT-04` | daemon 模型列表发现与结果读取 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准；[源码合同与首批联调](evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md) |
| `RT-05` | daemon 本地技能列表发现、导入与结果读取 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准；[RT-05 evidence](evidence/RT-05-2026-11-29.md) |
| `RTP-01` | Workspace runtime profile CRUD、引用约束和权限 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `SCX-01` | 从评论创建子任务时的来源上下文预览、不可变快照、附件克隆、详情查看和失败重试 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |
| `TELEMETRY-01` | 客户端安装信息与 runtime probe 聚合登记 | partial | [TELEMETRY-01 证据](evidence/TELEMETRY-01-2026-11-28.md)：Web 登录态每日登记、关闭、删除和保留策略已验；Desktop runtime probe 未实现 |
| `INSTANCE-TELEMETRY-01` | 自托管部署每日聚合快照上报、停用及可靠投递 | partial | [INSTANCE-TELEMETRY-01 证据](evidence/INSTANCE-TELEMETRY-01-2026-11-28.md)：MySQL 持久状态、关闭门禁、固定发送器、重试及数据 allowlist 已定向验收；双 worker 租约竞争、日去重及进程崩溃后的租约过期接管通过；真实部署投递和制品健康未验 |
| `VIEW-PREF-01` | 个人任务视图栏内置标签/保存视图隐藏与排序偏好读取与保存 | partial | [CANDIDATE-LEAVES.md](CANDIDATE-LEAVES.md)：该 ID 的验收标准 |

此映射表当前为 **80 个唯一叶项**；2026-11-28 RT-04 首批实现后的源码初判分布：`partial 64 / aligned 2 / intentional-difference 2 / missing 12`（源码初判计数，不是验收率或完成百分比）。QACT-01/02 已接入工作区管理 UI 与任务详情预览/执行入口；相关前端三文件 **27/27**、typecheck、目标文件 ESLint、production build 通过，后端 quick-action + migration discipline 最新 **19/19** 通过，新增 admin 不得访问成员 private action 与队列失败后同 key 重试恢复断言。隔离离线/在线 Chromium 均真实走通 private 创建、归档/恢复、只读预览、带来源的任务评论、同 key 重放，并检查 console/HTTP errors 为空。并发回归先以确定性交错复现 run_id 唯一键竞态 500，随后在准入路径加锁；当前同步启动的两个请求均复用同一评论/run，最终只调度一次。API 已覆盖创建者与 workspace admin 的 private ACL、队列失败后的幂等恢复；Agent 在评论前、评论提交后两种撤权交错均经 MySQL 实测并被锁复核阻止（后者保留评论但不入队）；本地 worker 对已入队但起跑前失权的 Agent/发起人/任务/项目现在写入 cancelled + context_revoked 事件，不启动模型；运行期 Agent visibility/status guard 有独立 MySQL 测试。仍缺跨角色浏览器矩阵、真实阻塞 provider/CLI 的在途撤权端到端中止及完整 task/team ACL，故保持 partial。`CHAT-PIN-01` 现有 MySQL/UI/离线在线 Chromium 证据证明的是用户级全局固定行为；固定 Mutica 源码显示该清单实际按用户+工作区隔离、最多 5 个并保留 append position。AgentFlow 缺 workspace/position、上限和工作区清理，旧行无 workspace provenance；见 [源合同核对](evidence/CHAT-PIN-01-SOURCE-RECONCILIATION-2026-11-30.md)，继续保持 partial；`CHAT-SUGGEST-01` 已于 migration 194 对齐 assistant message 的建议持久化与历史读回，聚焦 MySQL 8/8、migration 16/16、ChatWindow 25/25、typecheck/build 以及 offline/online reload/send 验收通过；状态为 verified aligned，详见 [持久化验收](evidence/CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md)。真实模型不是叶项门槛，T19 同版终验另计。队列叶项按读取、清空和优先执行分开，因为有独立路由及持久化/并发副作用。runtime 叶项将 token 用量报表与任务小时活跃统计分开：前者按 runtime/Agent/时间聚合，后者为单 runtime 任务分布并有独立 CLI 命令；workspace/project dashboard 归 OBS-01。telemetry 拆开客户端安装登记与 self-host 部署级每日快照；analytics 则单列客户端产品事件/异常流。三者 actor、开关、数据和副作用不同。该数与源码初判只用于逐项追踪，不构成验收百分比。

## 任务、项目和团队

| ID | Mutica 功能 | 当前验收程度 | 状态与已验到的行为 | 尚缺的验收 | 通过标准 |
|---|---|---|---|---|---|
| [ISS-01](DEV.md#L680) | 任务列表、详情、分组、子任务、筛选分页 | 浏览器 | 部分。T08 浏览器已走通列表、筛选分页、分组、父子展开；T15 已覆盖对应读取路径撤权竞态。A 多值筛选 MySQL 4/4 + React 73/73 + priority 4/4；B 日期/running MySQL/API 2/2 + React 2/2 + typecheck；C 常用排序并列键和 offset 窗口 MySQL 1/1；D 复用 T14/T15 证据覆盖混合父子可见 ID/count、隐藏标题脱敏、过滤后分页和读中撤权。证据：[A](evidence/ISS-01-DIFF-01A-2026-11-29.md)、[B](evidence/ISS-01-DIFF-01B-2026-11-29.md)、[C](evidence/ISS-01-DIFF-01C-2026-11-29.md)、[D](evidence/ISS-01-DIFF-01D-2026-11-29.md)。 | 剩余：决定 `last_activity`、自定义状态排序、cursor/page-size 差异；集成浏览器路径；子任务变更/删除后的并发边界和高扇出查询。准确差异见 [ISS-01 source crosswalk](evidence/T09-ISS-01-SOURCE-CROSSWALK-2026-11-29.md)。复用 T08/T15/A/B/C/D | 浏览器＋API/MySQL。同夹具的可见 ID、总数、排序和分页边界符合 Mutica 可见契约，或明确记录产品差异；无权任务及计数不可见。 |
| [ISS-02](DEV.md#L681) | 创建、编辑、删除、状态流转、指派、排序、版本冲突 | 浏览器 | 部分。MySQL 验证并发编辑冲突及批量原子性，浏览器验证拖放、冲突回显和删除 | 按角色核对可改字段，补齐状态转换和终态门禁表 | 浏览器＋API/MySQL。合法变更可刷新回读，非法角色和非法流转被拒绝，并发旧版本返回冲突且批量失败完整回滚。 |
| [ISS-03](DEV.md#L682) | 任务评论、回复、编辑删除、解决讨论、提及触发 | 浏览器 | 部分。已验评论编辑删除、@all、提及派发与去重；2026-11-28 新增评论创建、编辑/删除及回应写入的 Cookie/PAT 在途撤权证据，且任务回应入口验证了最终锁后撤权等待提交 | 扩展验证其他评论写路由的最终锁后撤权顺序、提及优先级、讨论解决/重开、线程续跑及不同角色和任务状态 | 浏览器＋API/MySQL。各角色的回复、编辑删除、解决/重开和提及优先级可重现；撤权与写入按最终事务锁有序。重复提及或交付只产生契约允许的运行。 |
| [ISS-04](DEV.md#L683) | 执行活动、日志、领取、取消、重试和恢复 | 真实运行时 | 部分。API/UI 有执行记录证据，真实 Codex 和 DSh 各有部分运行链路记录 | 逐一核对失败原因、租约过期、并发领取和重启；验证历史运行重试身份 | 浏览器＋真实 CLI＋MySQL。日志归属、取消、失败重试、历史运行对应 Agent、单次领取、过期租约和重启恢复均有断言。 |
| [ISS-05](DEV.md#L684) | 表格筛选、统计、标签、自定义属性与视图 | 浏览器 | 部分。MySQL 与浏览器覆盖表格编辑、属性筛选、分组、个人视图 | 同夹具核对每种运算符、筛选计数、排序与保存后回读 | 浏览器＋API/MySQL。各筛选运算符、分组、计数、排序和视图回读有期望结果，并验证不同角色无法从统计外推不可见任务。 |
| [ISS-06](DEV.md#L685) | 工作区七个内置状态、自定义状态、排序、归档 | 定向 | 部分。定向 MySQL 与前端已验目录管理、门禁和任务接入 | 补并发归档/创建与自定义状态对派发、父任务唤醒、运行恢复的组合 | 浏览器＋API/MySQL。验证七个内置状态及自定义状态的创建、改动、归档。并发操作保持一致，队列和父任务按约定状态推进。 |
| [ISS-07](DEV.md#L718) | 订阅、退订、子树退订、表情回应、任务附件 | 浏览器 | 部分。成员给任务及评论加撤回应已有 MySQL 和浏览器证据；任务附件现有任务范围的 MySQL 上传/列表/下载/删除 6/6、跨项目成员读取/拒删、任务和工作区删除清理；组件/任务详情回归 24/24。详见[附件证据](evidence/ISS-07-ATTACHMENTS-2026-11-29.md) | 验收任务附件离线/在线 Chromium、撤权中途下载、并发删除；另补 comment attachment、Agent 上传、实时事件及 capability URL 语义；继续验 Agent 回应、实时同步、子树继承/退订、评论回应最终锁后顺序 | 浏览器＋API/MySQL。验证订阅继承、显式退订、两类回应与事件同步。任务和评论附件的上传、读取、删除及撤权按当前任务权限通过正反用例。 |
| [ISS-08](DEV.md#L719) | 任务运行中执行器失联后的恢复 | 定向 | 有意差异。Mutica 可自动重试，AgentFlow 记录结果未确认并要求显式重试。已有租约和心跳恢复用例 | 终验复跑失联用例，留存运行中失联与尚未启动两类证据 | 真实运行时＋MySQL。区分尚未开始和运行中失联。前者恢复后可继续，后者记录结果未确认且不会自动重放；显式重试可追踪。 |
| [PRO-01](DEV.md#L686) | 项目创建、列表、详情、搜索、规划和删除 | 浏览器 | 部分。API/UI 已验规划、服务端列表搜索及项目任务入口 | 比对状态、优先级、日期、删除及每种角色可改字段 | 浏览器＋API/MySQL。建、查、改、删与日期、状态、优先级均可验证。不同角色的写入和删除按契约执行。 |
| [PRO-02](DEV.md#L687) | 项目访问授权模型 | 定向 | 有意差异（产品决定）：Mutica 的项目权限由 workspace membership 控制，删除限定 workspace owner/admin；没有独立 Project member。AgentFlow 保留用户明确要求的项目 owner/member 关系。 | 复验 AgentFlow 项目成员可访问本项目但不能借此读取 workspace 其他资源；与 Mutica 的 workspace member/owner/admin 对照访问和删除。 | 浏览器＋API/MySQL。两套产品各自角色矩阵明确；AgentFlow 成员增删/角色/移交可回读，移除后失去项目私有数据访问，且不获得 workspace-wide 权限。Mutica project route 无 project membership CRUD，普通访问遵循 workspace membership。 |
| [PRO-03](DEV.md#L688) | 项目仓库、目录与执行资源 | 定向 | 有意差异已验收。资源关联、角色脱敏、CRUD、claim context、路径/仓库更新、撤权后的排队拒绝和在途停止均有对应 MySQL、浏览器或真实运行证据。Mutica 无 repository-credential entity/API 且接受 URL user-info；AgentFlow 明确拒绝 URL 密码，使用 owner-bound executor 的机器 Git credentials，并单独轮换一次性 executor token。 | 无剩余叶项级验收条件；后续同版交付仍通过 T19 final gates。 | 浏览器＋真实 CLI。测试 Git 与本机目录已关联并真实执行；resource revoke paired case 证明 queued cancellation / in-flight stop / prior output retention；executor token old/new/revoked behavior 已验；URL credential boundary 作为 intentional security difference 记录。见 [PRO-03 对账](evidence/PRO-03-RESOURCE-LEAF-RECONCILIATION-2026-11-30.md)与[凭据裁定](evidence/PRO-03-CREDENTIAL-CONTRACT-DISPOSITION-2026-11-30.md)。 |
| [PRO-04](DEV.md#L689) | 项目关联任务、自动化和执行 | 浏览器 | 部分。AgentFlow 项目→场景已验离线排队与在线夹具回传 | 先区分 Mutica 原生项目执行入口和 AgentFlow 场景扩展，再补适用的真实 CLI 与撤权验收 | 浏览器＋执行证据。先确认可比入口，再验证项目上下文、排队、完成回传、失败和撤权；AgentFlow 场景扩展另记约定及实测结果。 |
| [PRO-05](DEV.md#L690) | 项目描述与执行上下文 | 真实运行时 | 部分。项目 `description` 创建/更新后进入已授权的 `_project_context`；隔离 MySQL 覆盖当前值、旧值退出、空描述省略、私有项目拒绝、同 owner 跨工作区拒绝、本地任务、远程 claim 与渲染并发围栏。运行后描述变化会使 heartbeat 请求取消，迟到成功回报收口为 cancelled/context_revoked 且丢弃摘要。真实 Codex 经 workspace runtime profile 完成项目任务，随机标记只在描述中，最终精确返回，任务 succeeded。完整跨 owner/角色矩阵与真实 CLI 在途撤权时延仍待验 | [PRO-05 实跑证据](evidence/PRO-05-2026-11-28.md)；项目文档和知识库不属于 Mutica PRO-05 | API/MySQL＋真实执行。编辑项目描述后，新任务执行 brief 使用当前描述；空值、旧任务、描述并发更新和跨 workspace/project ACL 均有断言。 |
| [TEAM-01](DEV.md#L692) | 团队创建者、管理者与成员访问 | 定向 | 部分。已有团队访问和拥有者转移回归 | 对照 Mutica 工作区/团队创建者与 AgentFlow 工作区/拥有者的各操作授权 | 浏览器＋API/MySQL。按创建者、拥有者、成员、外部用户验证可读可写项，记录两套授权语义中需明确保留的差异。 |
| [TEAM-02](DEV.md#L693) | 人类和 Agent 成员、换 Leader | 定向 | 部分。MySQL 覆盖成员生命周期、兼容迁移及 Leader 派发 | 验证角色语义、移除现任 Leader、并发换 Leader | 浏览器＋API/MySQL。成员增删改和 Leader 更换可回读，不产生悬空 Leader 或重复成员，并发交换遵守成员关系约束。 |
| [TEAM-03](DEV.md#L694) | 成员状态、活动及当前任务 | 定向 | 部分。已有状态和活动分页、公开目录隔离证据 | 对照忙碌、等待和在线时效的判定及任务可见范围 | 浏览器＋API。用相同时间和任务状态核对空闲、忙碌、等待和离线，各角色获得授权范围内的活动和计数。 |
| [TEAM-04](DEV.md#L695) | 分派、Leader 执行、团队归档或删除 | 定向 | 部分。MySQL 已验去重、暂停/归档门禁和工作区范围 | 比较归档/删除后的任务和自动化转移，以及在途运行处理 | 浏览器＋执行证据。分派与触发只生成契约允许的运行，Leader、归档和删除发生变化时验证任务归属、自动化关联和在途结果。 |

## 对话、Agent、技能和自动化

| ID | Mutica 功能 | 当前验收程度 | 状态与已验到的行为 | 尚缺的验收 | 通过标准 |
|---|---|---|---|---|---|
| [CHAT-01](DEV.md#L697) | 私有会话、发消息、历史、事件 | 定向 | 部分。已有会话列表、历史和事件的个人隔离测试 | 同夹具验分页游标、附件、事件回放、Agent 撤权以及项目范围 | 两个真实登录身份走浏览器＋API/MySQL。走通消息、历史分页和事件，并验跨用户拒绝、项目范围、附件和撤权。 |
| [CHAT-02](DEV.md#L698) | 自动标题、改名、置顶、归档、删除、未读 | 浏览器 | 部分。已验标题不覆盖、个人置顶、未读游标和归档恢复；历史中有浏览器与 MySQL 证据 | 验历史删除与渠道副作用，并补实际登录下的跨用户拒绝 | 浏览器＋API/MySQL。标题、置顶、未读、归档、恢复和删除可回读，删除与在途聊天及已接入渠道按约定收敛。 |
| [CHAT-03](DEV.md#L699) | Web 会话的 Agent 归属 | 浏览器 | 已签核。定向 Chromium 在当前隔离栈验证已有历史、保存默认 Agent、同一会话继续发送、API/MySQL 读回和刷新后仍使用新 Agent；详见 [CHAT-03-HANDOFF-BROWSER-01](evidence/CHAT-03-HANDOFF-BROWSER-01-2026-11-30.md)。 | Mutica 单会话绑定 Agent 的窄合同已覆盖。AgentFlow 跨 Agent 接续的真实事实回忆属于 A3，不阻塞此叶项；最终交付版本回归留在 T19。 | 双方源码＋浏览器。确认会话始终对应一个 Agent，刷新及继续发送仍回到同一会话和对应 Agent。 |
| [AG-01](DEV.md#L701) | Agent 创建、列表、编辑、可见性、归档恢复、运行控制 | 定向 | 部分。已有公开/私有访问、任务分页和操作定向证据 | 逐入口比对归档、恢复、停止、成员访问、权限撤销 | 浏览器＋API/MySQL。按拥有者、成员、管理员和外部用户验创建到归档恢复、运行控制、可见性及撤权拒绝。 |
| [AG-02](DEV.md#L702) | Agent 工作状态、运行时就绪、离线恢复 | 真实运行时 | 部分。已有真实 DSh/Codex 任务链路；会话侧分别注入 Hermes/DSh 故障后实调 Codex 成功 | 补运行时配置、离线、不支持、归档、重派、租约恢复及状态展示矩阵 | 真实 CLI＋浏览器。验发现、就绪、离线恢复、重派和租约；核对状态与日志。按既定要求分别验证 Hermes/DSh 失败回退 Codex 及取消行为。 |
| [AG-03](DEV.md#L703) | AI 引导创建 Agent、持久会话和草稿 | 源码 | 排除。本期按既有范围决定后置；保留 Mutica 入口和 AgentFlow 手动创建的对照 | 后续独立需求中验草稿接续、审核后创建 | 保留既有排除依据与后置记录。进入独立需求时，浏览器验草稿保存、登录后续写、预览和用户确认创建。 |
| [AG-04](DEV.md#L730) | Skill/MCP 挂载启停、工作区 MCP 库、运行时本地技能覆盖 | 真实运行时 | 部分。Tool Skill/MCP mount 启停与 workspace MCP library/Agent grant 有 API、MySQL 和 UI 组件证据；2026-11-26 当前树后端定向 13/13、library/mount 前端 2/2 通过；offline/online Chromium 均 `passed=true, errors=[]`，覆盖 Agent 授权/暂停/恢复/撤销及安全回读；真实 stdio MCP catalog/call 通过 | workspace settings 管理 UI 的浏览器新增/编辑/删除尚未实际点击验证；完整 owner/admin/member/外部用户矩阵、HTTP MCP 真实 server、运行中撤权回收和 Mutica runtime-local Skill override 未关闭 | 浏览器＋真实 MCP＋MySQL。验工作区服务创建、成员/owner 权限、Agent 授权、凭据脱敏、停用、撤权、运行中变化和实际 stdio/HTTP 调用；逐运行时验本地技能覆盖。 |
| [SKL-01](DEV.md#L729) | 技能目录、搜索、文件、标签、导入导出与刷新 | 定向 | 部分。手动 CRUD 和技能包文件已有定向 API/权限测试 | 补工作区角色、外部目录、包导入导出、版本来源和刷新 | 浏览器＋API/MySQL。逐条验目录权限、文件、标签、包导入导出、来源追踪、刷新和归档，权限拒绝与失败恢复可复现。 |
| [PLG-01](DEV.md#L731) | 插件平台旧复合父项：发布、安装、授权运行和卸载 | 源码 | 部分。AgentFlow 有 Tool(type=plugin) 内容条目和挂载 MCP server 调用；Mutica 的 artifact/version、workspace installation、scope token、Action API、hooks、MCP contribution、storage namespace、sandbox surface 是不同契约 | 最终冻结时由 `PLG-PKG-01`、`PLG-INSTALL-01`、`PLG-TOKEN-01`、`PLG-ACTION-01`、`PLG-HOOK-01`、`PLG-MCP-01`、`PLG-STORAGE-01`、`PLG-SURFACE-01` 八项替代，父项不重复计数 | 按每个子叶各自浏览器/受控调用验收；覆盖 workspace role、feature flag、包版本、scopes、撤权、失败和恢复。 |
| [AUTO-01](DEV.md#L705) | 自动化规则、负责人、项目、协作者、归档 | 源码 | 部分。已有规则、负责人和协作者入口 | 按角色、字段、删除/归档时在途运行逐一验收 | 浏览器＋API/MySQL。各角色可以执行授权的规则操作，修改后的配置可回读，归档和删除按约定影响已有运行及后续触发。 |
| [AUTO-02](DEV.md#L706) | 手动、定时、Webhook 触发 | 定向 | 部分。已有手动、定时补跑和 webhook 准入、去重证据；2026-11-29 按 Mutica `CatchUpLatestOnly`/24h 收敛窗口修正 schedule catch-up，两个相关 MySQL 模块 83/83、New York spring/fall DST 定向 2/2 | 仍需核对其他时区规则、scheduler 停启/重启、多实例 lease、离线 assignee | API/MySQL＋调度实跑。schedule 每次 dispatch 停机后只生成 24h 窗口内最新 due slot；DST 和 24h 边界前后、多 worker 只创建一个 canonical slot；手动/Webhook 准入和离线恢复各自符合契约。证据：[AUTO-02 schedule](evidence/AUTO-02-SCHEDULE-2026-11-29.md)。 |
| [AUTO-03](DEV.md#L707) | 自动化创建任务、仅运行、团队派发及终态回写 | 定向 | 部分。持久队列、离线等待、任务状态回写有运行记录 | 同夹具验项目和父任务上下文、Leader 变更以及终态组合 | 浏览器＋真实执行。两种模式各走通创建/派发、领取、完成或失败、结果回传与持久状态。覆盖团队 Leader 变更及无权调用。 |
| [AUTO-04](DEV.md#L708) | 运行和投递历史、分页、幂等、崩溃恢复、重放 | 定向 | 部分。MySQL 验证同一 run/task 恢复、并发去重与重放幂等，前端验证历史翻页 | 核对可重放条件、投递租约和过期 worker 写入规则 | API/MySQL＋故障注入。分页可追溯多次投递；中断重启后按约定复用运行、拦截过期 worker，重复重放按幂等键返回一致记录。 |

## 工作区、设置、集成和观测

| ID | Mutica 功能 | 当前验收程度 | 状态与已验到的行为 | 尚缺的验收 | 通过标准 |
|---|---|---|---|---|---|
| [INB-01](DEV.md#L720) | 收件箱、已读归档、筛选、未读汇总 | 浏览器 | 部分。MySQL/浏览器验证归档分页筛选、事件分组和访问隔离 | 对照评论锚点历史、事件合并、排序与并发计数 | 浏览器＋API/MySQL。同一组事件在各角色下的列表、分组、归档、未读及计数与预期一致，撤权后旧快照不可见。 |
| [WSP-01](DEV.md#L721) | 工作区创建、列表、详情、成员管理与退出 | 浏览器 | 部分。API/浏览器验成员添加、改角色、移除；MySQL 有最后 owner 防护 | 比较可指定 slug、创建开关及角色/退出边界 | 浏览器＋API/MySQL。验工作区创建、slug、成员和退出，开关与角色生效，并发移除不会丢失最后拥有者。 |
| [WSP-02](DEV.md#L722) | 工作区分享链接、匿名预览与加入 | 浏览器 | 部分。MySQL 15 项、前端 8 项，浏览器走通登录回跳和加入 | 核对部署端登录和限次/过期，并落实席位规则的范围裁定 | 浏览器＋API/MySQL。走通匿名预览、登录回跳、加入、重复加入、撤销和过期。并发限次正确，适用席位规则单独验证。 |
| [WSP-03](DEV.md#L723) | 工作区资料、头像、仓库、设置和任务编号 | 定向 | 部分。资料变更和权限有 API/UI 证据 | 核对头像上传和修改后 daemon 失效通知 | 浏览器＋API/MySQL。配置保存后回读，普通成员写入被拒绝；头像安全引用和适用的 daemon 更新通知有运行证据。 |
| [WSP-04](DEV.md#L724) | 删除工作区及清理成员、运行和资源 | 浏览器 | 部分。已有 MySQL 事务、在途运行处置、上传清理及浏览器删除证据 | 逐资源确认外部引用、共享资源保留与 daemon/runtime 失效 | 浏览器＋API/MySQL＋运行时。验证删除前的授权和运行门禁，之后数据、文件和失效资源按约定清理，共享资源仍可在原授权范围使用。 |
| [WSP-05](DEV.md#L725) | 邮箱邀请、撤销、接受和拒绝 | 定向 | 部分。定向 MySQL 覆盖邀请状态、邮箱匹配与并发约束 | 补真实邮件投递及关联的运行时通知 | 浏览器＋API/MySQL＋邮件测试环境。邮件可收取并打开，指定收件人可接受或拒绝，过期、撤销、重复及错误身份全部有断言。 |
| [USER-01](DEV.md#L726) | 个人资料、头像、语言、时区 | 定向 | 部分。个人资料保存、时区及语言值校验有定向回归 | 验头像上传与界面语言实际切换 | 浏览器＋API。资料、头像、语言和时区保存后回读，实际语言切换生效，非法输入和跨账号写入被拒绝。 |
| [USER-02](DEV.md#L727) | 个人访问令牌创建、列表、续期、撤销 | 定向 | 部分。API/UI 验令牌生命周期及部分 scope、账户撤权；普通成员可建显式空 scope 的仅身份 PAT，真实 CLI/API 验本人 runtime 可读、他人 private 404、管理 403、吊销 401 | 补真实部署 daemon 续期及跨资源授权矩阵；AUTH-CLI-01 单独验浏览器会话交接→CLI 建 PAT，不重复计 PAT 生命周期。Mutica PAT 无 AgentFlow 的全局 scope 列表，这一语义差异须按当前用户资源权限矩阵裁定 | 浏览器＋真实 daemon。创建、列出、续期、撤销和过期可验证，撤权即时生效；AgentFlow 令牌不得使用超出所选 scope 或当前用户权限的资源。 |
| [USER-03](DEV.md#L728) | 通知类别偏好 | 定向 | 部分。MySQL 已验类别静音、替换和并发更新 | 补系统通知横幅及实际通知按偏好呈现 | 浏览器＋API/MySQL。各类别的静音与实际消息一致，重载后保留偏好，并发更新不会丢失其他类别设置。 |
| [VIEW-01](DEV.md#L736) | 保存和共享视图、置顶排序 | 定向 | 部分。个人命名任务视图、筛选和排序回读有回归 | 补工作区/项目作用域、共享、编辑冲突及跨资源置顶；视图栏条目隐藏/顺序等个人展示偏好拆为 VIEW-PREF-01 | 浏览器＋API/MySQL。个人与共享视图的过滤、排序可保存和回读，验证分享权限、版本冲突及跨资源置顶；展示偏好按 VIEW-PREF-01 独立验收。 |
| [SEARCH-01](DEV.md#L737) | 任务、项目和技能搜索 | 浏览器 | 部分。MySQL 及浏览器验任务讨论命中片段、项目目标和摘要、服务端分页 | 核对全局入口、负责人检索、技能目录及同夹具权限/排名 | 浏览器＋API/MySQL。对同夹具核对匹配字段、排序、分页、全文片段和跨资源入口，无权内容不出现在搜索结果、片段或计数中。 |
| [CHAN-01](DEV.md#L732) | IM 安装、身份绑定、收发、会话关联与解绑 | 源码 | 部分。代码盘点确认飞书、Slack、Telegram、钉钉有出站实现，已有入站收据和外发账本；支持情况因渠道而异 | 按渠道分别验安装、签名、绑定撤权、附件、归档、重复投递和未知送达 | 每个范围内渠道用测试账号实测入站、出站、绑定、撤权、媒体、重复和未知送达。保存可追踪的回执及会话隔离证据。 |
| [SCM-01](DEV.md#L733) | GitHub App、仓库授权、VCS 连接、Issue/PR 同步 | 定向 | 部分。项目仓库关联与执行 checkout 有相关证据，自动化已有 GitHub webhook | 拆开核验缺失的 App 安装、连接撤销、私库授权、Issue/PR 同步和状态触发 | 测试组织和仓库实测 App 安装、选择授权仓库、连接撤销、Issue/PR 更新及重复事件。越权仓库访问和在途撤权有证据。 |
| [OBS-01](DEV.md#L735) | 工作区/项目用量、Agent 指标、运行态和失败趋势 | 定向 | 部分。MySQL 已验成员本人指标和全局管理员门禁 | 同数据核对日期时区、用量来源、失败归因及缺失值 | 浏览器＋API/MySQL。同一数据按工作区、项目和 Agent 验日期、用量、成功失败计数与隔离，并注明数据缺失时的展示。 |
| [BILL-01](DEV.md#L734) | 订阅、席位、价格、支付入口、交易余额与权益 | 源码 | Mutica SaaS 源码有此能力；AgentFlow 自托管目标下为 not-a-feature 候选，关闭态契约已由 Mutica 测试确认，最终排除状态待冻结登记 | 按当前自托管部署剖面登记 not-a-feature 和关闭态验收；SaaS 账务生命周期不进入当前目标 | 范围先裁定。纳入则在测试环境验订阅、席位并发、账务状态和权益门禁；排除则写明适用部署、开关和决定依据。 |
| [ONB-01](DEV.md#L776) | 首次使用、连接运行时、Mika 首会话 | 源码 | 部分。已有 MySQL 用户级问卷/完成状态、幂等接口及旧账号迁移；向导和运行时跳过已通过浏览器；Mika 私有首会话已通过 API/MySQL，真实运行时首轮和邀请分支仍缺 | 核对引导各可用分支，验新账号从登录到首会话 | 浏览器＋API/MySQL。新用户可完成或恢复引导，已有用户按约定跳过，连接或跳过运行时均可收敛，首会话归属正确。 |

## 尚未独立列项或映射完整的入口

固定版本的第一轮入口扫描见 [HTTP、Web 与后台入口索引](ENTRYPOINTS.md)。索引当前列有 460 条 HTTP 方法/路径记录、50 个 Web 文件和已定位的后台启动入口。方法数统计包含 18 条来源列采用复合编号的插件 API/bridge 路由；索引行数不证明入口覆盖完整，候选归属仍须逐项核对。

这些入口的注册路径已在 ENTRYPOINTS.md 映射；本表列的是尚待核对的行为簇，不表示路由漏扫。下一步确认 AgentFlow 双边实现、权限拒绝和副作用，再消重并决定是否新增叶项。

| 待核行为簇 | 当前线索 | 需要盘点及验收到的程度 |
|---|---|---|
| Runtimes 与 daemon | ISS-04、AG-02、USER-02 已有部分证据 | 逐项映射注册、配对/认证、发现、心跳、失联、迁移与注销。确定独立项后，用真实执行器验权限、重连和恢复。 |
| 任务线程人工等待及恢复 | 候选 HITL-01；ISS-02/03/04/06 交叉引用状态、评论、执行与 barrier | 验 `⏳ 等待` / `⛔ 需要人工审批` 标记、后续 member 评论、owner 通知去重、worker restart 和任务恢复；有限默认裁决只对明确场景执行一次。Mutica 没有通用 approval entity；评论回答不等于授权副作用。AgentFlow 的 MCP per-call approval 不视作等价。 |
| 插件 MCP grant 与运行凭据 | PLG-MCP-01；workspace owner/admin grant 与 daemon credential endpoint | Mutica grant 已裁定为 workspace-wide approved connection。隔离生产路由矩阵确认 claim-issued `mdt_` 可跨同 workspace task 读取 credential；普通 member JWT/PAT 返回 200+credential，非成员 404/no credential；终态/disabled/空 grant 仍返回，跨 workspace/unknown 为 404。Redis ACL 禁止 DEL 时，PAT revoke 204 后仍取到 credential；成员删除已撤销 DB daemon token、offline runtime、cancel task，但拒绝 DEL 时原 `mdt_` 仍可返回 200+secret（cache 最长约 10m）。另已在正常 Redis 下用真实 claim-issued `mdt_` 端到端验证成员删除会清 cache，后续 credential endpoint 返回 401/no credential。Owner/admin discovery、schema digest grant、member 拒绝及无副作用、空集合撤销、schema drift 展示和 admin 显式重批准均已通过隔离 production-router 测试。另有 4 秒 DB expiry 的 endpoint/cache PTTL 边界验证：expiry 后 key 过期并返回 401；成员移除后的存量 WebSocket 仍保持 workspace 订阅并能接收通知。 |
| 委派和父子任务屏障 | ISS-03、ISS-04、ISS-06、PLG-HOOK-01 涉及部分路径 | 明确入口归属，再验角色、允许/拒绝/超时、续跑、失败传播、barrier 和重复事件；不要与 HITL task-thread waiting 或 PLG-MCP grant 混为通用审批。 |
| My Issues 与各页面快捷入口 | ISS-01、ISS-05、VIEW-01 可承接部分行为 | 枚举页面、快捷键、菜单和可见动作。验证同一账户下筛选范围、深链接、导航和状态回读。 |
| Webhook、定时任务及无页面的后台 worker | AUTO-02～04、CHAN-01、SCM-01、PLG-HOOK-01、BILL-01 有第一轮映射 | 按启动注册逐一记下触发、租约、恢复、重放和副作用。每条入口关联 ID 或排除依据。 |
| 部署开关和受管能力 | Cloud runtime / billing 的 Mutica self-host 关闭态及默认 flag 已定位；Composio 是可选集成 | 核对 AgentFlow 当前部署配置键是否启用；逐开关记录默认值、入口、条件行为、测试证据和本轮是否适用。 |

## 对应封口与交付规则

| 门槛 | 当前证据 | 还差什么 |
|---|---|---|
| 固定参照和范围 | 已核对 Mutica checkout SHA，现有盘点有 46 个稳定 ID | 确认云计费等受部署开关影响的范围，记录实际启用的入口 |
| 封口清单 | 上表覆盖现有台账的全部 ID | 建立页面操作、实际注册路由、后台 worker、角色/状态分支索引，核对每个入口的归属。优先拆开附件、渠道、插件、GitHub 和运行时条目，并明确审批等服务端入口的映射与范围 |
| 逐项验收 | 上表分别登记已验行为和剩余验证 | 将剩余项拆成独立可判定用例，补命令、执行环境、结果和交付版本 |
| 同版本最终验收 | 历史全后端 MySQL 1993 项、前端 563 项、离线/在线 Chromium 和 /api/health 均有通过记录。工作区 MCP 更新晚于该全量基线 | 所有范围内叶项通过后，在同一交付版本跑全后端、全前端、离线/在线浏览器、适用的真实 CLI 和部署复核 |

详细规则见 [REQUIREMENT.md](REQUIREMENT.md)。本表整理历史验收记录及暂停前的定向结果，未新跑测试或重新部署。
