# AgentFlow 当前唯一总交付目标与验收基线（2026-11-26）

## 本次目标更新

本文件更新后的目标取代此前“只按 Mutica 功能对齐评估当前交付”的较窄口径。当前唯一目标是：在同一 AgentFlow 交付中完成固定版本 Mutica 的范围内功能与运行语义对齐，完成本文列出的 A～D 对话协作能力，并通过统一终验。A～D 是必交范围，不是后续建议或可选扩展；Mutica 清单封口前可继续做已明确且不依赖封口结论的工作，但不得把源码初判或阶段性通过计为总目标完成。

当前门槛仍是先完成 **T09 清单封口**：冻结 Mutica 版本和部署范围、叶项分母、纳入/排除依据、逐项行为及权限验收条件，并解决所有未裁定项。封口后按依赖关系推进 Mutica 缺口和 A～D；两条工作流可以并行，但必须在包含全部范围成果的同一交付版本上一起终验。T09 封口前不提供可信的总体百分比或完工日期。

> **当前唯一目标**：交付一个经过完整验收的 AgentFlow：对齐固定版本 Mutica 的范围内产品能力和运行语义，并完成部署验收；同时交付按 Agent 整理与接力会话、可选决策小模型、经授权的对话/记忆训练与评测，以及 Codex、Claude Code、DSh 多 Agent 讨论和蜂群运行。Mutica 对齐必须覆盖实际功能行为，包括任务自动派发与状态流转、Agent/项目/团队等实体关系、运行时和资源挂载，不以页面相似或接口存在代替功能验收。全部内容属于同一目标和最终验收范围；阶段顺序用于管理依赖，不代表将新增能力移出目标。

本项目只有一个合并交付目标：**既要完成 Mutica 既有能力对齐，也要交付新增对话协作能力，二者在同一版本共同验收**。阶段划分只表达依赖和执行顺序，不表示前一阶段完成即可交付，也不允许把新增能力另立为可选目标：

1. **既有能力基线**：将 AgentFlow 与固定版本 Mutica 的既有产品能力逐项对齐，明确并验收有意差异，完成部署和运行可靠性检查。
2. **新增协作能力**：在同一产品中交付按 Agent 整理会话、跨 Agent/运行时接力、可选决策小模型、经授权的对话与记忆训练和评测，以及多 Agent 讨论与蜂群运行。
3. **合并终验**：在包含前两阶段成果的同一交付版本上复核受影响功能，并通过文末列明的全后端、全前端、离线/在线浏览器、真实运行时和部署健康门槛。

### 目标边界

- 这是一个端到端交付目标，不是分别完成“Mutica 界面复刻”和“新增对话功能”就算完成。既有能力须核实从用户入口到服务端、持久化、队列/worker、权限及失败恢复的实际行为；新增协作能力须通过各自验收后再参加总验收。
- 任务派发、状态转换、Agent 对话、Agent 可用工具/知识资源、项目/团队/Agent 关系和调用链均按真实产品行为验收。界面、API 或数据表单独存在均不是通过证据。
- 涉及私有会话、资源挂载、任务和跨运行时上下文时，始终按当前用户授权和资源权限执行；共享输出遵循任务权限。决策模型、蜂群及训练开关均不得提升权限、绕过审批或默认启用训练。

任何一阶段的完成都不代表总目标完成。新增协作能力不得替代 Mutica 既有功能；Mutica 对齐也不自动证明新增能力通过验收。新增范围只有经明确变更并补上独立验收条件后才纳入，避免目标无限扩张。

## 当前执行目标与进度口径（2026-11-26）

当前只有本文定义的这一个合并交付目标：**Mutica 范围内既有功能对齐 + A～D 对话协作能力 + 同版本全量终验**。Mutica 参照固定为 commit `757732a205239357e8893ffbf20b8cb465bc1a83`，部署范围为 self-host 单实例。T08 当前工作树的全后端、全前端和离线/在线浏览器基线已有记录，但 T09 清单尚未封口，且 T08 之后仍有代码改动，因此 T08 证据不能替代最终版本验收。A～D 是必交范围；设计文档仅定义合同和验收，不算实现证据。

**当前执行位置**：Mutica 范围分母冻结为 80；固定版本索引检查通过 HTTP `460/460`、CLI `195/195`、Web/Desktop route 集合及 backend startup `23/23`。T09 尚未封口：四份 CLI 动作审计覆盖 **162/162** 个可执行命令，但这是动作清点，不是行为签核。project CLI 十个动作中 **8/10** 已有完整动作签核（create/status/resource list/get/list/delete/update/resource add）；`project update` 已覆盖 Mutica 字段/日期和输出、负责人解析与权限、事件刷新、在途执行上下文、并发补丁、调用者可见任务计数，所有剩余差异均有明确裁定，详见 [project update action sign-off](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-ACTION-SIGNOFF-2026-11-30.md)。其余未签核动作是 resource update/remove；`project resource add` 已完成固定 Mutica 源码对照、JSON/table 输出修正、错误/权限/副作用验收并正式签核。动作签核不自动提升 T09 叶项。当前 T09 仍为 80 项、分布不变；统一验收状态见 [DELIVERY-STATUS.md](DELIVERY-STATUS.md)；project resource label/position 已实现并贯通 API/CLI/UI，含可清空标签、默认追加和旧数据稳定排序迁移。2026-11-29 已新增 project CLI 十命令真实 PAT→Uvicorn→MySQL 成功路径，resource 跨项目 ID 拒绝也已覆盖。成功路径不代表 10 项完整签核。Desktop IPC 39 个 Main 注册与 14 个事件均已盘点；按冻结的自托管 Web + executor 范围，auth token handoff、host daemon manager、原生目录 picker 和 OS notification click 已记录为 IPC 层的有意平台差异，映射的 AUTH/AG-02/DMN/PRO-03/INB-01 共享叶项仍各自验收，见 [Desktop IPC 范围决定](mutica-functional-parity/evidence/T09-DESKTOP-IPC-SCOPE-DECISION-2026-11-29.md)。worker 复核已裁定：WeCom outbound 是 AgentFlow 明确缺失；Redis 多副本 fanout 在当前单实例部署范围内可记为架构有意差异，但业务事件 ACL/replay 仍要按叶项验收。80 项逐叶证据台账当前为 **67 项 partial evidence、6 项 unassessed、5 项 verified aligned、2 项 verified intentional difference**；状态来自 [逐叶验收台账](mutica-functional-parity/evidence/T09-LEAF-ACCEPTANCE-LEDGER-SEED-2026-11-29.md) 的当前行，机械核对 `scripts/check_mutica_acceptance_ledger.py` 输出 80 项唯一叶项且摘要一致。FEEDBACK-01、PLG-PKG-01、CHAT-03、CHAT-SUGGEST-01 与 CHAT-PIN-01 是目前正式签为 verified aligned 的叶项；PLG-PKG-01 的定向 MySQL/API/migration 6/6 与组件 2/2 证据见 [PLG-PKG-01](mutica-functional-parity/evidence/PLG-PKG-01-2026-11-30.md)。其余局部证据不自动计为通过。6 项 unassessed 不是源码未知：其中 5 项是缺失的插件授权/Action/hook/storage/surface 能力，另 1 项是缺失的 Composio 用户连接/OAuth/运行时集成；每项合同及缺口见 Candidate/Crosswalk。ISS-08 的最终版复核和 pre-start 边界矩阵仍缺；PLG-MCP-01 已有 Mutica 真实生产路由矩阵，但发现同 workspace 未 claim/终态/disabled 情况下仍能取凭据的范围缺口，完整角色和撤权周期仍未验；RTP-01 profile 撤权和真实 Codex canary 已有证据，DSh quota、PATH/fixed_args 及 Mutica 全协议族未验；DIR-01 只有路径绑定/安全证据，Web 浏览目录入口仍缺；SCM-01 有仓库 checkout/webhook 相邻证据，但 GitHub App/VCS/Issue-PR 生命周期仍缺；AUTH-LOGIN-01 的密码错误 401→429 限流已有局部测试，email-code/Google OAuth/身份绑定仍缺；WSP-01 的 Mutica slug/创建开关和完整角色矩阵仍待同夹具比对；WSP-03 缺头像上传归属与 daemon wake；WSP-05 缺外发邮件与 daemon wake。PRO-02 已完成安全的项目 owner transfer 与 MemorySpace 所有权生命周期验收，并按 AgentFlow owner/member 模型记录为 verified intentional difference，详见 [PRO-02 验收证据](mutica-functional-parity/evidence/PRO-02-OWNER-HANDOFF-2026-11-30.md)；AG-04 仍缺 runtime-local Skill override、真实 HTTP MCP 和运行中撤权；SKL-01 仍缺外部目录/包导入导出、provenance 与上游刷新。ISS-07 任务附件现有 MySQL 6/6、清理 1/1、前端 24/24，并通过离线/在线 Chromium 上传、认证下载、删除交互；子树订阅、Agent reactions、撤权在途下载、并发删除和完整叶项仍缺。SCX-01 评论附件另已接通上传/绑定/下载/删除/快照克隆；当前定向 MySQL 10/10、详情前端 25/25、typecheck 通过，仍缺撤权下载/并发删除矩阵、daemon quick-create/enqueue 等价或差异裁定及同版验收。CHAN-01 的 WeCom 缺失来源和 worker 合同现已映射进台账。详见 [T09 台账与卡点](mutica-functional-parity/TASK.md#t09-当前卡点2026-11-30-更新)、[PRO-02 权限对照](mutica-functional-parity/evidence/PRO-02-ACL-2026-11-29.md)、[project CLI 实现增量](mutica-functional-parity/evidence/T09-CLI-PROJECT-IMPLEMENTATION-2026-11-29.md)、[CHAT 浏览器证据](mutica-functional-parity/evidence/CHAT-2026-11-27.md)、[A1 浏览器证据](conversation-agent-collaboration/evidence/A1-CHAT-2026-11-27.md)、[Desktop IPC 高风险签核](mutica-functional-parity/evidence/T09-DESKTOP-IPC-SIGNOFF-2026-11-29.md)、[worker 签核](mutica-functional-parity/evidence/T09-WORKER-SIGNOFF-2026-11-29.md)、[ISS-07 附件证据](mutica-functional-parity/evidence/ISS-07-ATTACHMENTS-2026-11-29.md)和[80 项证据台账](mutica-functional-parity/evidence/T09-LEAF-ACCEPTANCE-LEDGER-SEED-2026-11-29.md)。这些单项证据不替代同版终验。

**2026-11-29 T09 增量**：issue/task CLI 家族本轮新增 `multica issue assign` 的源码语义对照，覆盖角色/目标校验、unassign、Mutica `suppress_run` 与 AgentFlow `start` 派发边界及历史测试定位；该家族 60 个 handler-backed 动作中 **1/60 已有聚焦源码追踪、0/60 获得验收签核**，待验案例已写明。它只细化了 T09 证据，不改变 80 项 `71/8/1` 计数、总目标百分比或封口条件。详见 [T09 CLI task-family evidence](mutica-functional-parity/evidence/T09-CLI-TASK-FAMILY-2026-11-29.md) 和 [ISS-02](mutica-functional-parity/INVENTORY.md)。

C1 已完成当前规格内的授权、标签和来源可追溯实现：历史候选只返回已授权会话；域 Owner 逐条确认 `direct_answer / workspace_action / scene_invocation` 后，服务端追加保存标签；数据集仅从当前同意且标签有效的用户消息生成分类样本，合并已授权记忆上下文，manifest 追踪来源消息、会话、记忆和标签 ID。改标签会使旧数据集失效、停止关联训练并撤销派生候选/生产版本；模型评测和版本登记都会复核最新标签与来源授权。migration 153 会封锁历史无人工标签的原始聊天 SFT 批次、停用其生产模型，并把已有本地产物加入持久清理队列。撤回授权时也清空 MySQL 快照并阻止导出/新训练/评测；migration 152/153 清理失败保留 pending 记录由后台重试，越界路径标记 blocked。运行中的 LLaMA-Factory 进程按进程组终止，目录加入同一清理队列。disposable MySQL 的来源授权、两账号/两域/私密及撤回隔离、人工标签/审计、迁移、清理重试、执行、评测、版本和 migration discipline 定向模块 **73/73** 通过；新增标签审计用例 **1/1** 通过；前端定向 **26/26**、typecheck、Python 编译和 `git diff --check` 通过。以上通过证明 C1 当前规格验收项，不替代合并交付终验。

真实训练仍受当前执行机器环境限制：2026-11-29 只读复核中 `nvidia-smi`、`llamafactory-cli` 与 `llama-factory` 均不在 PATH，故本机仍无法执行 C2 真实微调；本轮没有重跑模型或项目测试。C1 当前规格验收项通过；C2 仍待有硬件和训练器的环境跑真实样本，C3 仍待独立留出集、候选发布和回滚端到端验收。下一步继续核对剩余异步授权与 T09 候选，推进 Mutica 对齐和 A～D，并在同一版本上做终验。不得因单项通过、源码初判或阶段测试通过宣称整体完成。

**2026-11-28 C2 训练环境复核**：重新检查当前执行主机，`nvidia-smi` 与 `/dev/nvidia*` 均不存在，Python 中 `llamafactory` 模块不可导入，也未找到 `llamafactory-cli`/训练入口；主机仅 2 个 CPU 核、15 GiB RAM。此环境仍不能提供 C2 真实训练证据，不启动未经验证的 CPU 微调来替代既定训练验收。C2 必须在具备所需训练器与硬件的环境执行；C3 留出集/发布/回滚也仍未验。该环境复核不改变总目标状态或百分比口径。

T09 封口前不报告总体完成百分比或完工日期。封口后分别报告 Mutica 叶项验收率与 A～D 验收状态；在两条工作流的最终分母和统一计数规则明确前，不合成一个总百分比。页面/API 存在、源码初判状态、单个批次通过或阶段完成，都不能代替最终验收。当前逐项状态和最新证据以 [Mutica 功能清单与验收进度](mutica-functional-parity/INVENTORY.md)、[执行台账](mutica-functional-parity/TASK.md)及其关联证据为准；A～D 条件见 [对话接力、蜂群协作与决策模型](conversation-agent-collaboration/DESIGN.md)。本文定义目标、阶段顺序和关闭条件，不复制每次测试运行日志。

本轮索引列有 460 条主 HTTP 方法/路径记录、50 个页面/路由文件、23 个后台启动组、21 个 Mutica CLI 根命令、195 个可达 CLI 声明节点（其中 173 个嵌套 `Use` 声明，16 个为结构容器、157 个为可执行 handler）和 9 个独立 Go 可执行入口；另核查 7 条独立 loopback 维护 listener 路由。HTTP 数按方法列统计，包含 18 条来源列为复合编号的插件 API/bridge 记录；仅按纯数字源码行号统计会漏掉这 18 条。这些均为索引行数，不证明源码覆盖完整。源码显示维护 API 仅承载需 Mutica migration 478 的 PostgreSQL issue-status schema/data migration，已从用户功能分母排除，并保留部署关闭/loopback 检查。另将匿名 `/api/config` 从 contact-sales/waitlist 中拆出，保留为独立配置契约候选；AgentFlow 的匿名 `/api/auth/list` 返回用户目录且有部署模式限制，不与之等价。还将复合 PLG-01 拆为 8 个可独立验收的候选子叶，并为其 HTTP 与 scheduler 入口分别映射。新增 `SCX-01`：从评论创建子任务时的来源上下文预览、冻结快照、附件克隆、详情变化、失败重试及生命周期清理；Mutica 有独立端点和 sweeper，不能仅归为普通评论或 PRO-05 项目描述。以上数量和拆分是入口/源码盘点证据，不等于功能已验收。接下来优先完成剩余候选项的 Mutica/AgentFlow 双边源码、角色权限、副作用、worker/恢复行为核对，解决未裁定的去重、拆分和部署范围问题，并把每个结论映射回冻结候选 ID。清单封口后，既有能力对齐与 A～D 新能力按依赖关系分批推进；彼此独立的工作可并行，存在前置条件的工作按顺序实施。任何单一工作流通过都不构成阶段性交付或目标完成。

2026-11-26 的初始盘点将认证复合候选拆为 `AUTH-LOGIN-01`、`AUTH-SESSION-01`、`AUTH-CLI-01`，并登记 FEEDBACK-01、TELEMETRY-01、ANALYTICS-01、CHAT-SUGGEST-01、Composio、Mutica Hermes managed runtime 文件记忆 `AG-MEM-01`、任务线程人工等待与恢复 `HITL-01` 等叶项；新增 `SCX-01` 来源上下文分支，并拆分会话队列读取/清空/优先执行、runtime usage/activity、client telemetry/instance telemetry 和 PostHog analytics。47 个候选状态 ID、80 个暂定最终叶项以及逐项入口、角色、副作用和验收标准见候选表与 Inventory。此段记录清单形成过程；其历史源码初判数字以随后更新为准，不作为验收比例。

**最新清单状态更正（2026-11-27）**：`AUTH-SUPPORT-02` 已从源码初判 `missing` 改为 `partial`：匿名安全配置白名单、按部署配置显示匿名用户目录、关闭工作区创建时的 API 403/UI 隐藏已实现并通过后端 33 项、前端定向 39 项与 typecheck；Mutica daemon setup URL、VCS/CDN/analytics/version 字段仍缺。`CHAT-PIN-01` 已实现用户级 Agent pin/unpin API、MySQL 持久化及对话中心交互；隔离 MySQL 4/4、原会话置顶回归 2/2、迁移纪律 7/7、前端对话中心 8/8 和 typecheck 通过。撤公开后隐藏且可取消固定，删除 Agent 级联清理；离线/在线 Chromium 全流程现已验证收藏 API 与固定 Agent 分组/优先显示，仍待同版本终验，故保持 partial。当前 47 个候选状态 ID 分布为 missing 19、partial 25、not-a-feature 3；80 个暂定最终叶项的源码初判为 partial 57、aligned 1、intentional-difference 2、missing 20。该状态已与候选表和 Inventory 对齐；T09 仍未封口，以上不是功能验收率。

**2026-11-27 CHAT-SUGGEST-01 增量**：新增仅限会话 owner/current workspace 的快捷建议刷新 API；Agent 当前不可调用、会话归档/非 Web、目标不是最新成功助手回复或存在 queued/running ChatRun 时拒绝。建议经 Agent 配置的 provider 生成，刷新期间同进程同会话去重；生成后用新数据库会话重新验证用户/工作区成员资格、Agent 当前可调用、会话归档、最新回复及活动运行，防止运行期间撤权仍返回建议；建议只返回 UI、不写 Message/ChatRun。输入上下文有消息数与长度预算。会话中心只在最新成功回复展示建议入口；生成按钮可按用户原身份发出下一条消息，失败显示错误。隔离 MySQL API **6/6**、上下文预算 **1/1**，ChatWindow **18/18**，相关聊天队列/运行/撤权回归 **27/27**，pin/events **17/17**，typecheck/lint/py_compile/diff-check 通过。后续通过隔离离线和在线 Chromium 全流程；两条路径均实际调用建议刷新 API，由确定性本地 DSh CLI fixture 生成建议，再点击并在当前会话发送，均 `passed=true`、`errors=[]`，包含 `chat-follow-up-suggestion-refresh-and-send` 检查。真实用户模型/生产 CLI 组合和同版本终验仍未做，故 `CHAT-SUGGEST-01` 保持 `partial`。候选状态更新为 47 项：`missing 19 / partial 25 / not-a-feature 3`；80 个暂定叶项：`partial 57 / aligned 1 / intentional-difference 2 / missing 20`。仅为源码初判状态，非验收率；T09 仍未封口。

**2026-11-27 Claude Code CLI 增量（A4 基础实现）**：本机 CLI 运行时清单现能探测并显示 Claude Code；新建 Agent 可选 `claude_code`，复用 CLI provider，并把 Mutica 的 `claude` runtime 导入到该运行时。调用使用 JSON 输出、临时工作目录、无 session persistence、safe mode、禁用工具和无交互审批；适配器支持显式模型、取消回收及安全错误诊断。隔离 MySQL 后端组合 **48/48**、CLI 子集 **21/21**、前端运行时选择 **10/10**、typecheck/lint/py_compile/diff-check 通过。真实本机 Claude CLI 实跑失败：当前 CLI 用户设置实际请求 `qwen3.8-flash`，Aliyun Model Studio 返回 HTTP 400 `Arrearage`，故不记真实模型成功。A4 仍 partial；同会话跨运行时接力、D1 蜂群和生产 CLI 成功路径均未完成。证据与限制详见 [Claude Code 接入验收](conversation-agent-collaboration/evidence/CLAUDE-CODE-2026-11-27.md)。此增量不构成 A4 或总目标通过。

**2026-11-27 审批历史列表增量**：修复审批中心已显示但实际不可用的“全部/已批准/已拒绝”筛选，并将搜索和分页改为服务端执行。API 在当前 owner/workspace 范围和关联任务 ACL 过滤后计算 total，再按 offset/limit 返回；无效状态和超界分页拒绝。前端待处理数量不再受当前页面筛选影响，异步旧响应不会覆盖新筛选。MySQL `test_human_approval_api + test_workspace_cross_route_scope` **21/21**、前端 `ApprovalPage.test.tsx` **1/1**、typecheck、目标文件 ESLint、py_compile 和 diff-check 通过。该项只补审批列表查询/展示，不表示 Mutica task-thread 人工等待/继续执行（HITL-01）或审批执行恢复已验收；全量回归待最终合并版本重跑。详见 [执行台账](mutica-functional-parity/TASK.md)。

**2026-11-27 A1 会话按 Agent 折叠**：会话列表改为按当前会话归属 Agent 分组、未归属数据归入“未分组”，Agent 组可折叠；偏好以用户+工作区作为本地存储键，切账号或工作区不会复用另一份折叠状态。运行中、排队、置顶、归档信息保留在各会话行及组内顺序。ConversationList/ConversationCenter/chat semantics 定向 **31/31**、typecheck、目标文件 ESLint、生产 build、scoped diff-check 通过。独立 disposable MySQL 离线/在线 Chromium 全流程均 `passed=true`、`errors=[]`，包含实际分组、折叠、刷新保持检查。A1 仍 partial：撤权 Agent 的浏览器历史展示和两账号/工作区实际浏览器隔离未单独验收；A3 的跨运行时接力未完成。详见 [A1 浏览器验收](conversation-agent-collaboration/evidence/A1-CHAT-2026-11-27.md) 与 [A～D 设计](conversation-agent-collaboration/DESIGN.md)。

**2026-11-30 A1 会话分组与隔离签核**：复用 11 月 27 日 Agent 分组/折叠浏览器证据和 11 月 28 日 Alice/Bob 同工作区隔离证据；两个新的 offline-only Chromium 专项验证归档 Agent 会话仍可读但不能发送、同一账号切换工作区后列表隐藏且消息历史 API 为 404，以及 `agent_id=null` 兼容行只显示在“未分组”并且只出现一次。归档/切工作区检查与未分组检查分别使用 `A1_CHAT_ISOLATION_UI_ONLY=1` 和 `A1_UNASSIGNED_UI_ONLY=1`，没有重跑旧断言。未分组行是列表响应注入，因为当前 MySQL `conversations.agent_id` 是 `NOT NULL`；签核的是 UI 兼容展示，不是无 Agent 会话持久化。A1 验收项签核；A3 接力仍单独 partial。详见 [A1 隔离证据](conversation-agent-collaboration/evidence/A1-CHAT-ISOLATION-2026-11-30.md)、[A1 未分组证据](conversation-agent-collaboration/evidence/A1-UNASSIGNED-2026-11-30.md) 和 [A～D 设计](conversation-agent-collaboration/DESIGN.md)。

**2026-11-27 真实 CLI 验收增量**：经 AgentFlow `CliProvider` 实跑，本机 Codex 成功返回固定验收文本；Hermes 与 DSh CLI 均启动，但上游余额不足（HTTP 402/QUOTA）。修复 Hermes 退出码为 0、stdout 却包含 402 错误时被误记为成功的问题；`tests.test_cli_provider` 22/22 与 `tests.test_chat_runtime` 10/10 合并 **32/32**。又经 `_generate` 实跑确认 Hermes 和 DSh 的余额失败均触发真实 Codex 回退并返回预期标记，fallback runtime 元数据正确。证据见 [CLI 实跑记录](conversation-agent-collaboration/evidence/CLI-RUNTIME-2026-11-27.md)。这不构成 A3 跨 CLI 接力、A4 三 CLI 成功或 D1 蜂群通过；T09 未封口，整体仍无可信百分比。

**2026-11-27 T09 会话队列 Mutica 基线复验**：在一次性 PostgreSQL 17 容器上应用固定 Mutica SHA 的 512 条迁移后，执行 `go test ./internal/handler -run 'Test(GetPendingChatTask|ClearQueuedChatTasks|PrioritizeQueuedChatTask|ListPendingChatTasks|HasPendingChatTasks)' -count=1`，exit 0（handler 包 `ok`，0.643s）。这验证 Mutica 的队列读取/清空/优先执行来源用例在隔离数据库可通过；其中未发现 claim-vs-clear 专项并发测试。AgentFlow 尚无这些批量读取/清空/优先执行入口；队列清空的消息与 ChatRun 生命周期尚待产品决定，故三个候选仍 partial，未把参照实现测试误算为 AgentFlow parity。详细核对见 [T09 执行台账](mutica-functional-parity/TASK.md) 与 [候选交叉对照](mutica-functional-parity/CROSSWALK.md)。

**2026-11-27 AgentFlow 记忆/知识生命周期复验与台账校正**：在当前工作树重新运行 `tests.test_agent_execution_context` + `tests.test_knowledge_source_security` 的 disposable MySQL 定向回归，**81/81 OK，104.345s，exit 0**。覆盖过期/错误 domain 的知识分块不进入 prompt、挂载来源撤权/版本变化后在途结果被 fencing、owner/Agent/domain 隔离、有界 TTL 清理、知识源删除后 chunk 清理、临时 unlink 错误持久重试、路径/符号链接防护、索引 generation fencing 与启动恢复。按实际代码和本轮测试修正了 `SCOPE.md`、`TASK.md`、`DEV.md` 中仍把上述能力描述成缺失的旧文字。仍未单独验收多实例同时启动恢复竞争、无源记录 orphan 上传文件盘点清理，以及 `load-memory` 同 owner/domain/capability 跨 Agent 共享契约的独立正反向用例；这不是 T09 清单封口或总体验收。

**2026-11-27 能力组记忆检索修复**：`load-memory` 与 Agent 启动触发原先在读取前 N 条后才用 capability 过滤，较新的无关记忆会挤掉应共享的同域能力记忆。两个新回归均先 RED；修复后 API 预览和 `trigger_agent_run` 统一调用数据库侧 owner/domain/capability/TTL/time 筛选，再排序和限制结果。正向验跨 Agent 同 owner/domain 共享，反向验其他 owner/domain 不可见。包含知识资源生命周期项的 disposable MySQL 回归 **84/84 OK，110.177s，exit 0**，涉及 Python `py_compile` 通过。由此清除前一条中关于 `load-memory` 独立正反向测试仍待完成的状态；索引恢复多实例竞争和 orphan 上传文件盘点清理仍未验收，T09 和总目标依旧未完成。

2026-11-26 daemon 权限源码与生产路由核对：Mutica 普通 daemon 请求使用用户 PAT/JWT 并验证当前 workspace membership；含 Remote MCP connection 的 task claim 会签发 `mdt_`，claim 响应只返回一次明文、数据库保存 hash、有效期 24 小时。token 绑定 workspace+daemon 而非单个 task；虽然整个 `/api/daemon` 路由组都经过认证，各 handler 还需分别检查 workspace、daemon、runtime 或 task。深审发现 `ResolvePluginMCPCredential` 的 task helper 只检查 workspace，未检查 task 与 token daemon/claim/run 的关联，之后按 workspace installation/hook 返回 credential；这与 handler 注释中的 “claimed task” 不一致。真实 claim 路由签发的 `mdt_` 可读取同 workspace 异 daemon 未 claim task 的凭据；已完成 task、disabled installation、撤销 hook grant 仍返回凭据，跨 workspace/unknown task 返回 404。生产 router + 加密 secret 对照证实普通 workspace `member` JWT 与 PAT 均返回 200+credential，非成员 JWT/PAT 均返回 404/no credential；因此三种认证路径（`mdt_`、JWT、PAT）均未把凭据读取限制到 task 实际 claim 身份，用户凭据路径按 workspace member 授权，普通 member 可读 workspace plugin secret。日志不输出凭据。Redis cache primitive、TTL/Invalidate、成员变更和 PAT/daemon token revoke handler 的成功失效测试已通过 **21/21**。credential route + Redis 故障对照：PAT revoke 正常失效后随后的凭据请求 401；ACL 拒绝 DEL 时 revoke 仍 204，已 revoked PAT 仍取到 credential，窗口最多 10 分钟。又以同一生产路由实测 daemon cache：成员删除事务已撤销 runtime/Agent/task 与 DB daemon token，Redis ACL 拒绝 DEL 使 `mdt_` cache identity 保留；原 bearer 在 task 已取消、token 行已删除后仍返回 **200+credential**，窗口最多约 10 分钟。两者均为 Mutica 已复现的故障降级风险，不应作为 AgentFlow 权限目标；AgentFlow 必须在撤权后 fail closed 并验 fencing。membership cache TTL 为 5 分钟。daemon token 的短期数据库 expiry 与 Redis PTTL 边界已通过隔离生产路由验证；MCP grant 的 owner/admin discovery、写入、撤销和 schema drift 已通过生产路由测试，package 安装生命周期仍由独立插件叶项验收；正常 Redis 下真实 claim-issued `mdt_` 成员撤权已端到端验证为 cache miss 且 endpoint 返回 401/no credential。进一步通过真实 production-router WebSocket 握手与 workspace member DELETE 复现：撤权后新 HTTP 请求为 401，但已建立的 WebSocket 仍留在 runtime/workspace scope，并成功收到 workspace 事件；这是 Mutica 已确认的存量连接授权撤销缺口，不作为 AgentFlow 应复制的语义。AgentFlow 的 `/api/watch` 是对应的有界 SSE 面。真实认证 + disposable MySQL 回归先复现普通用户读取另一 owner 工作流名称/事件 payload，以及账号在 SSE 存续期间被禁用后仍接收到新事件。修复后定向 `tests.test_declarative` **12/12** 通过：只查询并序列化当前用户可见的 workflow 变更，未知资源类型 fail closed；每批查询及每个事件发送前重新读取账号，禁用/删除后立即结束流。该证据关闭 `/api/watch` 这一项，但不代表其他异步/长连接授权和 fencing 全面验收；这些仍需纳入 T09 签核。不复制 workspace-only secret retrieval、stale credential access 或撤权后存量连接继续接收资源事件。

总交付范围由 Mutica 既有能力对齐与 A～D 新能力组成。两组分别维护逐项验收证据，并按依赖关系推进；既不相互替代，也不要求一组全部终验后才启动另一组。只有所有范围项达标并在同一版本通过文末终验，才关闭唯一总目标。

## 第一阶段 · Mutica 既有能力对齐

1. **封口清单。** 以固定的 Mutica Git SHA 为参照，从现有 46 项出发，补齐实际页面操作、已注册 API、后台任务、角色、状态和运行时入口。拆开能独立验收的复合项，确认计费等依赖部署开关的范围。交付冻结清单、入口映射、排除依据及验收状态后停下来汇报。
2. **按批补齐。** 每批固定叶项 ID，按清单里的缺口和通过标准实施。每项登记可复现的证据。已验收的有意差异必须有产品依据；仍为部分对齐、缺失、阻塞或未评估的项继续列在剩余清单里。
3. **同版本终验。** 范围内每项均已验收对齐或有已验收的有意差异后，同一交付版本通过全后端 MySQL、全前端、离线与在线浏览器、适用的真实 CLI、部署健康与核心操作复核。交付报告包含版本、命令、环境、结果及证据位置。

逐项状态、证据、缺口和通过标准见 [Mutica 功能清单与验收进度](mutica-functional-parity/INVENTORY.md)。入口扫描见 [固定版本入口索引](mutica-functional-parity/ENTRYPOINTS.md)，尚未并入分母的拆分候选及各自通过标准见 [候选叶项清单](mutica-functional-parity/CANDIDATE-LEAVES.md)，AgentFlow 初步源码交叉核对见[候选项交叉对照](mutica-functional-parity/CROSSWALK.md)，部署形态和范围依据见 [Mutica 对齐范围](mutica-functional-parity/SCOPE.md)。封口、计数和交付规则见 [Mutica 验收要求](mutica-functional-parity/REQUIREMENT.md)。封口前用扫描、登记和待裁定项数汇报；封口后用验收通过数与冻结分母汇报。

## 合并目标中的新增能力 · 新对话与协作

A～D 与 Mutica 既有能力属于同一个总交付目标、同一个最终版本验收范围。清单封口后按依赖关系推进：A 提供接力与运行时合同，B 可在 A 的会话选择能力上接入决策开关，C 使用经过授权的会话/记忆数据建立训练评测闭环，D 复用 A 的多运行时适配与持久化执行能力。Mutica 对齐工作中不依赖这些接口的项目可以并行，不要求先完成 Mutica 全量终验才启动 A～D。下表将新增需求归并到交付批次，避免重复计数；完整行为、权限约束和逐条验收条件见设计文档。

| 用户需求 | 纳入批次 | 交付边界 |
|---|---|---|
| 会话按 Agent 折叠分组；可选择另一个 Agent 接续对话；标题反映实际内容 | A | 会话归属与历史隔离不变；每轮记录选择的 Agent 和实际运行时 |
| Codex、Claude Code、DSh 等在一个界面讨论，并能承接前序上下文 | A、D | A 交付单 Agent 接力；D 交付多人并行讨论及协调汇总 |
| 蜂群模式运行并先调研技术路线 | D | 先做适配器及持久化恢复试验，再做限额、部分失败、停止、重启及效果比较验收 |
| 对话可选择是否使用决策小模型 | B | 默认关闭，可按会话启用并逐轮覆盖；只能在授权范围内分诊/推荐，不改变权限或审批 |
| 可选择将对话和记忆用于决策小模型训练并测试 | C | 同意、撤回、脱敏、训练、独立评测、发布门禁和回滚形成完整证据链 |

| 批次 | 交付范围 | 完成证据 |
|---|---|---|
| A · 对话与接力 | 按 Agent 分组折叠、未分组、内容标题、同会话切换 Agent 并接续上下文 | A1～A5。浏览器验证分组、标题和隔离；真实 Codex、Claude Code、DSh 接力；核对 Hermes/DSh 调用失败后回退 Codex，以及取消行为 |
| B · 决策模型 | 可按会话启用或仅本轮覆盖，默认关闭；用途按域配置 | B1～B3。关闭或未绑定时零调用，实测启用、异常回退、权限范围与审计 |
| C · 训练和评测 | 明确授权对话与记忆后生成脱敏训练集，训练候选模型并评测 | C1～C3。实跑训练，验证授权撤回、独立评测、发布门禁和回滚 |
| D · 多运行时讨论与蜂群 | 同一界面点名讨论、交接；协调者分工、并行执行、汇总 | D1～D4。真实三运行时讨论和接续，验证部分失败、停止、重启恢复及预算，并用相同任务与单 Agent 比较 |

完整行为设计和逐条验收见 [对话接力、蜂群协作与决策模型](conversation-agent-collaboration/DESIGN.md)。Mutica 能力按冻结叶项清单计数；新增能力按 A1～D4 报告验收状态。两组证据独立维护，但必须在同一交付版本合并终验；在冻结分母和统一计数规则前，不合并成单一百分比。

## 总目标关闭条件

Mutica 对齐清单中的每个范围内叶项均达到“验收通过”或有证据支持的“有意差异”，A～D 的所有验收项也均通过；随后在包含两条工作流成果的同一版本复核受影响的 Mutica 功能与新功能。该版本通过全后端、全前端、离线和在线浏览器及部署检查，同时收齐适用的真实运行时验收。每批结束即提交结果，记录通过证据与下一批尚待核验的事项。新增范围通过下一批次登记。

**当前验收状态**：T08 基线的全后端 MySQL **2019/2019**、全前端 **66 files/565 tests**、typecheck、ESLint、build，以及离线/在线 Chromium 均已有记录；详细命令和边界见 [T08 验收记录](mutica-functional-parity/evidence/T08-2026-11-26.md)。其后代码仍有变化，必须对最终合并版本重跑全量门禁。T09 的 80 个叶项分母已冻结，当前证据为 71 项 partial、7 项 unassessed、2 项 verified aligned；入口/权限/副作用语义和叶项状态尚未全部封口，这些计数不是功能验收率。`/api/watch`、chat SSE、runtime admin SSE 的用户隔离/撤权中断已完成定向验收；其余清单语义签核（包括 Mutica daemon token scope 差异）、后台进程/回调完整性复核、插件凭据撤权矩阵、知识/记忆生命周期与恢复边界、T15/T18、固定 SHA 部署制品核验和最终部署健康验收仍需完成。各项最新运行结果以执行台账与证据文件为准。

**2026-11-27 增量**：A3 现在有每轮 Agent 的 MySQL 持久归属、队列恢复按所选 Agent 执行、显式会话默认 Agent 和历史发言者标记；两个定向 MySQL 用例、ConversationCenter 9/9、目标文件 typecheck/ESLint 通过。离线/在线 Chromium 全流程均已包含确定性回执的 Agent 切换/默认保存/刷新 UI 路径；真实三 CLI 接力、退出/取消/回退和上下文出域仍未验收。期间修复场景画布拖入 Agent 后被挂载期延迟 YAML 解析覆盖的竞态，浏览器在线全流程 `passed=true`、`errors=[]`，场景保存 YAML 已通过实际 Agent 节点断言。A3 仍 partial；这不改变 T09 未封口、总目标无可信总体百分比的判断。

**2026-11-28 增量**：按 Mutica 固定 SHA 核对并补齐 `TELEMETRY-01` Web 端每日活跃登记：登录态、本机安装 UUID、UTC 日期、幂等 MySQL 记录、90 天清理、用户中心采集说明/关闭/本人记录删除。匿名请求拒绝、payload allowlist、用户隔离、幂等和保留策略的 disposable MySQL API 用例 **4/4**；Web reporter 组件 **2/2**；TypeScript/Vite build 通过。该叶项改列 `partial`（AgentFlow 当前没有 Desktop 客户端，Desktop runtime probe 尚缺），不计为全项对齐，也不构成清单封口。最新证据见 [TELEMETRY-01](mutica-functional-parity/evidence/TELEMETRY-01-2026-11-28.md)。

**2026-11-28 权限回归**：真实登录态 MySQL RED 回归发现 Agent Memory 列表、搜索和写入允许传入任意 `domain_id`，可越过 Agent 配置的记忆域。服务端现统一以 Agent 域为准，冲突 override 拒绝；新增回归 2/2，已有域隔离、TTL、限量与能力组共享用例 6/6 通过。证据见 [Agent Memory domain 边界](mutica-functional-parity/evidence/AGENT-MEMORY-DOMAIN-2026-11-28.md)。这只覆盖相关 API 路径，不表示 T09/T15 或总体验收已完成。

**2026-11-27 增量**：CHAT-QUEUE-READ-01 的 AgentFlow 侧新增 owner 私有会话队列快照、按当前 owner/workspace/Agent ACL 过滤的无正文待处理分页摘要，以及同 ACL `has-any`；对话中心展示会话队首/后续并添加可折叠的 workspace 待处理列表。队列/归档/未读生命周期 disposable MySQL **39/39**、目标前端 **14/14**、typecheck/lint/build 通过；隔离 Chromium offline/online 队列专项均 `passed=true`、`errors=[]`。源码/测试与专项浏览器证据见 [CHAT-QUEUE-READ 记录](mutica-functional-parity/evidence/CHAT-QUEUE-READ-2026-11-27.md)。该 Mutica 叶项仍为 partial，待 T19 同交付版本复验；不改变 T09 未封口与总体百分比暂不可报的口径。

**2026-11-27 增量**：CHAT-QUEUE-PRIORITIZE-01 新增 `chat_runs.priority` migration 156、owner-only Web API、排队输入“下一条执行”控件；API 在持久重排时请求停止当前运行，worker 以 priority/id 领取，保持同会话不并行。MySQL `tests.test_chat_queue` **25/25**、migration discipline **8/8**，前端 queue/ConversationCenter **15/15**、typecheck/ESLint/build 通过。浏览器离线/在线和 T19 同版本终验尚未运行，叶项仍 partial；T09 未封口，整体百分比仍暂不可报。详细验收记录：[CHAT-QUEUE-PRIORITIZE](mutica-functional-parity/evidence/CHAT-QUEUE-PRIORITIZE-2026-11-27.md)。

**2026-11-27 增量**：CHAT-QUEUE-CLEAR-01 新增 owner-only 队列清空 API/确认 UI 和 migration 157。清空时保留当前 active head，若全是 queued 则保留最高优先的未领取 head；其他 queued run 终止、输入和空助手占位删除，同时保留 cancelled ChatRun 审计记录（消息外键解除）。MySQL 全 `tests.test_chat_queue` **30/30**、归档/未读/在线 stop 邻接回归 **23/23**、migration discipline **8/8**、前端 **16/16**；typecheck/ESLint/build 通过。离线 Chromium 实际确认/DELETE/刷新核验通过，在线 Chromium 空队列专项 `passed=true`、`errors=[]`；worker claim-vs-clear MySQL 并发交错回归也通过。AgentFlow 暂无对应的 chat attachment 实体，最终 T19 同版本复验未完成，叶项保持 partial；T09 未封口，整体百分比仍暂不可报。证据：[CHAT-QUEUE-CLEAR](mutica-functional-parity/evidence/CHAT-QUEUE-CLEAR-2026-11-27.md)。

**2026-11-27 增量**：CHAT-DRAFT-01 将用户主动停止运行中的 Web 对话输入持久化为 owner 私有恢复草稿，支持刷新/事件后回填；若用户已编辑则不覆盖而提示复制。migrations 158/159 同时区分显式停止和归档系统取消，归档历史保持不变。聊天队列/归档/未读/在线停止/迁移纪律 MySQL 组合 **61/61**、前端 ChatWindow/ConversationCenter/stop **33/33**、typecheck/ESLint 通过。真实 Chromium 验收当时尚未完成，附件能力也缺；后续补验已通过在线 stop/reload/restore/consume，离线流程证明不适用 active-run stop。叶项仍因附件能力与 T19 保持 partial；T09 未封口，总体完成百分比仍不可信且暂不报告。证据：[CHAT-DRAFT](mutica-functional-parity/evidence/CHAT-DRAFT-2026-11-27.md)。

**2026-11-27 CHAT-DRAFT 浏览器补验**：隔离 online Chromium 实际从对话中心停止 DSh 运行，阻止首个恢复响应被 UI 消费，刷新页面并重新打开会话，确认输入框恢复原文且服务端记录消费；`passed=true`、`errors=[]`。隔离 offline queue-only Chromium 也 `passed=true`、`errors=[]`（覆盖队列清空，不含 active-run stop）。截图见 `/tmp/agentflow-chat-draft-online-4057090.png`。此前条目中“离线/在线操作尚待验收”已由此更新为在线草稿恢复真实浏览器通过、离线运行取消不适用；附件恢复与 T19 最终版本验收仍未完成，因此叶项和总体目标均未关闭。

- **2026-11-27 RTP-01 Agent profile UI 接通**：Agent 设置页现在按当前工作区读取 enabled profile；选择后将 runtime、workspace_id、runtime_profile_id 与远程执行器绑定一并提交，切换回平台默认会清除 profile 绑定；profile 绑定时禁用单机 executor 选择，避免界面呈现互相冲突的执行目标。新增 Agent 创建态选择/保存回归（RED 时缺少选择器，GREEN 后保存 payload 含 `runtime_profile_id`、`workspace_id`），`agent-config-sections` **15/15**、前端 typecheck、目标文件 ESLint、production build 通过。RTP-01 仍 partial：未做隔离真实 daemon/CLI 的 PATH 失败、配置撤权与运行中任务取消浏览器/端到端验收，且协议只支持 DSh/Codex。后端 profile/registry/queue/daemon/executor 与 migration 定向组合 **138/138**（MySQL disposable schema）通过；该组合和 UI 选择用例不等于全量交付终验。

- **2026-11-27 RTP-01 daemon 进程级 smoke 补验**：新增隔离子进程测试，临时 HOME、本地 HTTP stub 和临时可执行 CLI 下实际运行 daemon main，验证 executor-auth profile pull、command PATH 解析、version/model 探测、profile_id 注册上报和 task_execute_v1 能力。单项 **1/1** 通过；RTP 组合回归扩至 **138/138**。这证明 daemon 进程契约与假 CLI 的集成，不是生产后端/MySQL/真实 Codex 或 DSh 的联调。后续仍需真实服务与真实 CLI 验配置变更/撤权 fencing、运行中取消；Mutica 固定 SHA 还支持远多于当前 AgentFlow 远程执行器的 protocol families，兼容范围需按 T09 裁定与实现，不能把 DSh/Codex 首批支持写成全量对齐。

- **2026-11-27 RTP-01 真实服务 profile 撤权联调**：扩展 `scripts/e2e/run_runtime_tool_acceptance.py` 的 `profile_revocation` 场景，在 disposable MySQL 上启动隔离 FastAPI、创建 workspace/profile/executor/Agent/task，再启动真实 daemon 和 runtime_executor 流程；profile command 使用临时 Codex 兼容 CLI（非真实 Codex）。初次联调暴露 `execute_queued_task_run` 只识别 `runtime_registry_id`，没有把 `runtime_profile_id` 视为远程绑定，导致本机 worker 抢跑并绕开 profile。新增 MySQL RED 回归后，修复本机 worker fencing，并将 project resource run invalidation 纳入 profile-bound Agent。定向 worker 用例 **2/2** 通过；profile 停用真实服务联调 `passed=true`，run=`cancelled`、子进程收到 SIGTERM、lease_count=0、执行事件含 cancelled；合并 RTP 后端回归 **139/139**、Python 编译、`git diff --check` 通过。仍需真实 Codex/DSh 模型任务验收、PATH 缺失/fixed_args 更新边界及 Mutica 全协议族支持；RTP-01 仍 partial，T09 未封口。

- **2026-11-27 RTP-01 复核补充（profile 绑定闭环）**：profile-backed Agent 现在不会被旧本机 worker 抢跑；项目资源变更/删除也会取消相应 profile-backed 运行，覆盖 queued 和 running 两种状态。MySQL 组合回归扩至 **156/156**（含 `test_local_worker_does_not_claim_agent_bound_to_workspace_runtime_profile` 与 `test_resource_removal_cancels_profile_bound_runs_without_registry_agent_binding`）；`profile_revocation` 隔离 FastAPI + MySQL + daemon + executor 流程 `passed=true`，临时 Codex 兼容 CLI 收到 SIGTERM，run=`cancelled`，lease_count=0。RTP-01 仍 partial：真实 Codex/DSh 任务、PATH 失败、profile fixed_args 更新刷新和 Mutica 支持的完整协议族仍待验收。T09 未封口，合并交付尚未终验。

- **2026-11-27 RTP-01 真实 CLI 验收**：扩展 `profile_task` 隔离流程。真实 Codex CLI（codex-cli 0.171.0-alpha.13.2，ChatGPT login）经 workspace runtime profile 在 disposable MySQL + FastAPI + daemon + executor 上完成任务，`task_status=succeeded` 且最终文本与随机 canary 完全相等，用时约 54 秒；证明 profile 到真实 Codex task launch/结果回写链路。真实 DSh CLI（0.1.3-alpha.2）同样完成 daemon profile 注册、task claim 与进程启动，provider 返回 `QUOTA: Insufficient Balance`，run=`failed`；记录为环境额度阻塞，DSh 真任务未验收通过，须余额可用后重跑。隔离临时工作区和 disposable schema 清理成功；RTP-01 仍 partial。

**2026-11-27 QACT-01/02 快捷操作实现增量**：新增工作区快捷操作管理 UI 与 TaskDetail 预览/执行入口；MySQL `tests.test_quick_actions + tests.test_migrations_discipline` **14/14**，前端设置/详情/快捷操作三套回归 **27/27**，typecheck、目标 ESLint、production build、py_compile、diff-check 通过。用户执行生成的普通任务评论带 `quick_action_id` 来源，render 不写副作用，run 采用幂等键。QACT-01/02 均为 partial：真实浏览器 ACL/全流程、失败副作用与并发竞态尚待验证。80 个暂定叶项源码初判更新为 `partial 60 / aligned 1 / intentional-difference 2 / missing 17`，仅用于追踪，不是验收率；T09 仍未封口，整体百分比仍不报告。详见 [QACT 证据](mutica-functional-parity/evidence/QACT-2026-11-27.md)。

**2026-11-27 QACT 离线/在线真实浏览器补验**：在隔离 Chromium harness 中分别跑 offline 与 online，均 `passed=true`、`errors=[]`；实际 UI 创建 private action、归档/恢复、任务只读预览、运行评论归因，并重放 UI 原幂等键证明评论/run ID 稳定且没有重复副作用。页面截图与完整路径见 [QACT 证据](mutica-functional-parity/evidence/QACT-2026-11-27.md)。仍未覆盖全角色 ACL、同时并发重放、失败副作用和撤权竞态，故两个叶项保持 partial；T09 未封口，整体百分比仍不报告。

**2026-11-27 QACT 并发唯一键冲突修复**：独立 MySQL 会话经确定性交错同时通过同一 `run_id` 空查重，再竞争运行记录插入；RED 阶段复现一条请求因唯一键冲突返回 500。增加冲突恢复后两请求都返回相同运行，且仅创建一条评论、一条运行、一次调度。quick-actions + migration discipline **15/15** 通过。QACT 多角色 ACL、失败副作用及撤权竞态仍待验；整体目标未完成且 T09 未封口。

**2026-11-27 QACT ACL 与失败恢复增量**：disposable MySQL 组合 `tests.test_quick_actions + tests.test_migrations_discipline` **17/17**。新增认证角色检查：workspace admin 不能查看/预览/运行成员 private quick action，创建者仍可用；新增入队失败恢复检查：评论事务已提交但 run 入队失败时保留唯一归因评论，同幂等键重试可补建唯一 run 且 usage 不重复计数。QACT-01/02 仍 partial：离线/在线浏览器角色矩阵、Agent 撤权/归档并发 fencing、完整 task/team 可达性 ACL 和同版本终验未完成；T09 未封口，整体百分比仍不可报。证据：[QACT-01/02](mutica-functional-parity/evidence/QACT-2026-11-27.md)。

**2026-11-27 QACT 撤权竞态修复增量**：新增两种确定性 MySQL 交错，分别在初次授权检查后、评论事务提交后撤销 Agent 可调用性；旧代码均复现成功入队。现于评论写入和 run 入队各自刷新并锁定 QuickAction/Agent 行后再次校验。撤权先提交时返回 409；前置撤权不落评论，评论提交后的撤权保留归因评论/usage 但不入队。并发相同幂等请求通过行锁后的单评论/单 run 回归。quick-actions + migration discipline **19/19** 通过。已入队/运行后的撤权处置、跨角色浏览器矩阵、完整任务/团队 ACL 和同版本全量终验仍待完成；T09 未封口，整体百分比仍不可报。证据：[QACT-01/02](mutica-functional-parity/evidence/QACT-2026-11-27.md)。

**2026-11-27 本地任务执行权限撤销增量**：本地 queued worker 与远程 executor 统一：运行启动前发起人停用、workspace/task/project 权限撤销或 Agent 归档/停用/转私有导致不可调用时，run 记录 `cancelled/context_revoked` 和终止事件，不误报为执行失败且不启动模型。先新增回归观察旧实现把权限撤销记为 `failed`，再修复并验证；QACT、migration discipline、execution cancellation、task execution identity disposable MySQL 组合 **40/40**，Agent visibility/status 运行期 guard 专项 **1/1**。QACT 仍 partial：完整跨角色浏览器矩阵、真实阻塞 provider/CLI 的运行中撤权中止、task/team ACL 和 T09 同版终验待做。T09 未封口，整体百分比仍不可报。

**2026-11-27 在途 Agent 撤权与 runtime_exec 进程验收**：authenticated disposable MySQL 场景中启动真实 `runtime_exec.execute` 阻塞 subprocess fixture；运行期间撤销调用者对公开 Agent 的权限后，执行 guard 写入 run `context_revoked`、唤起取消 event，子进程被回收且迟到结果未返回。组合 `tests.test_quick_actions + tests.test_migrations_discipline + tests.test_execution_cancellation + tests.test_task_execution_identity` **42/42**。此测试实跑操作系统进程，不是 Codex/DSh 的模型请求；生产 Codex/DSh 撤权端到端、跨角色浏览器矩阵和完整任务/团队 ACL 仍待验收，T09 未封口，整体完成比例仍不可报。证据见 [QACT 验收记录](mutica-functional-parity/evidence/QACT-2026-11-27.md)。

**2026-11-27 FEEDBACK-01 登录用户反馈实现增量**：新增 MySQL 持久化、已登录用户提交 API、每小时 10 条频控、类型/长度/结构化错误上下文与当前 workspace 成员校验，并在应用顶栏提供反馈弹窗。RED 先复现接口缺失；实现后 disposable MySQL API + migration discipline **11/11**、前端组件 **2/2**、typecheck、production build 通过。FEEDBACK-01 调整为 partial；离线/在线 Chromium、运营端安全查看与留存控制、并发限频原子性及最终交付版本验收仍缺。80 个暂定叶项源码初判为 `partial 61 / aligned 1 / intentional-difference 2 / missing 16`；47 个候选状态为 `missing 18 / partial 26 / not-a-feature 3`。这只是源码状态统计，不是验收率；T09 仍未封口，整体百分比仍不报告。详情见 [FEEDBACK-01 证据](mutica-functional-parity/evidence/FEEDBACK-2026-11-27.md)。


**2026-11-27 FEEDBACK-01 offline/online 浏览器 parity 收口**：隔离 Chromium 两种模式均实际完成登录、打开顶栏反馈框、提交并收到 201 回执；查询参数 canary 未随当前页面路径提交；无 Cookie 匿名请求为 401。每次运行后独立核对临时 MySQL，只有一条 canary 记录且用户、工作区、类别、路径均正确；浏览器 console/HTTP errors 为空。FEEDBACK-01 据此在定义范围内标为 aligned，最终合并版本仍参加 T19。80 个暂定叶项源码状态更新为 `partial 60 / aligned 2 / intentional-difference 2 / missing 16`；47 个候选状态为 `missing 18 / partial 25 / aligned 1 / not-a-feature 3`。T09 仍未封口，不据此给总体百分比。完整命令和核验见 [FEEDBACK-01 evidence](mutica-functional-parity/evidence/FEEDBACK-2026-11-27.md)。

**2026-11-27 B1 决策模型显式开关验收**：修复聊天意图分诊仅因存在有效绑定便隐式调用的问题。会话默认关闭并保存 owner 私有偏好；每轮可覆盖；选择固定到 `ChatRun`，worker 重试和恢复沿用入队选择。会话中心提供会话默认值和本轮覆盖控件；API 严格验证布尔值、会话 owner/workspace。disposable MySQL 后端及迁移 **8/8**、ChatWindow **21/21**；offline/online Chromium 均验证默认偏好保存、刷新回读、默认继承、单轮关闭，浏览器 `errors=[]`，且分别直接核对 MySQL 会话/运行记录中的 `true/false`。typecheck、目标 ESLint、production build、Python 编译通过。B1 已按本批验收条件标为 **aligned**；B2/B3 未完成，真实健康模型推理、审计和性能归 B3 验收。详见[验收记录](conversation-agent-collaboration/evidence/B1-DECISION-OPT-IN-2026-11-27.md)。T09 未封口，整体百分比仍不报告。

**2026-11-27 B2 分诊回退增量**：分诊结果现在保存 `selected/fallback` 与稳定原因（低置信、超时、服务不可用、非法输出、推理错误）；助手消息持久化来源/耗时/概率等诊断，前端显示回退原因，恢复运行不重复分类。失败回退不注入意图指令、不替换显式 Agent；候选集合外 Agent ID 回到确定性路由，MCP 写入仍受一次性人工审批门禁。disposable MySQL `tests.test_decision_inference + tests.test_chat_triage_runtime + tests.test_mcp_execution` **35/35**，ChatWindow **22/22**，typecheck、目标 ESLint、production build、Python 编译及 `git diff --check` 通过；新增组合聊天用例确认分诊为 workspace action 时调用 MCP 写工具只创建待审批记录且没有副作用。B2 按该批条件标为 **aligned**；真实健康模型在线推理与 P95 属于 B3，仍待验收；浏览器/真实 provider 实跑及最终同版本终验也未完成。证据见 [B2 记录](conversation-agent-collaboration/evidence/B2-TRIAGE-FALLBACK-2026-11-27.md)。T09 未封口，整体百分比仍不报告。

**2026-11-27 B3 本地模型实测增量**：新增 disposable MySQL 真实模型验收脚本，通过 AgentFlow `probe_model`/`classify_chat_intent` 调用本机 Ollama。`qwen2.5:3b` 真实健康探测通过，生产默认 300ms 检查 timeout；延长 60s 仅作诊断后，10 次 7 次有效分类、3 次非法输出，实际 P95 **5,494ms**。`qwen2:0.5b` 10 次全为非法输出，P95 **935ms**。两者皆不满足需求 P95 ≤300ms；endpoint 不可达时形成可区分审计回退，输入原文未进入审计。Ollama 运行于 100% CPU，未检测到 NVIDIA GPU。B3 为 **partial / 门槛未通过**，需改进模型/硬件与输出协议后重验。发现并修正探测单次延迟曾冒充 `latency_p95_ms` 的语义错误：migration 167 新增独立 `probe_latency_ms`，并无损迁移旧探测值；模型目录与聊天推荐分开展示探测耗时和基准 P95。后端 `tests.test_decision_inference + tests.test_decision_api + tests.test_decision_chat_commands + tests.test_migrations_discipline` **64/64**，前端目录 **26/26**、typecheck/ESLint/build 通过。结果和复现命令见 [B3 实测证据](conversation-agent-collaboration/evidence/B3-LIVE-DECISION-MODEL-2026-11-27.md) 与 `scripts/e2e/run_decision_triage_live_acceptance.py`。T09 仍未封口，整体百分比不报告。

**2026-11-27 记忆读取资源边界增量**：`GET /api/agents/{id}/memory` 与 `POST /api/agents/{id}/memory/search` 现统一将 `limit` 限定为 1–200，超界或非整数请求返回 422。两个 API 用例先 RED（旧行为 HTTP 200），修复后 GREEN；完整 `tests.test_agent_execution_context` 在 disposable MySQL **67/67** 通过。复验同时修正了一条撤权测试，使其显式 opt in 决策模型，与当前关闭默认保持一致。证据：[MEMORY API limit](mutica-functional-parity/evidence/MEMORY-API-LIMIT-2026-11-27.md)。这仅关闭两个读接口的无界结果请求；T09 未封口，其他产品范围及同版本终验未完成，整体完成百分比仍不可计算。

**2026-11-28 记忆统计读取路径增量**：将 `GET /api/agents/{id}/memory/channels` 从 ORM 全量读取所有记忆正文后在 Python 聚合，改为 MySQL 按 channel 与 memory type 分组计数。真实 SQL 回归证实查询未读取 `value` 列，并排除了过期记录、其他 owner 与其他 domain；定向回归 2/2，执行上下文全模块 disposable MySQL **68/68** 通过。结合前一轮 list/search `limit` 上限，该记忆读取增量证据集中记录于 [MEMORY API read bounds](mutica-functional-parity/evidence/MEMORY-API-LIMIT-2026-11-27.md)。这不代表记忆/知识源全矩阵完成，T09 仍未封口，整体完成度仍不可计算。

**2026-11-28 D 蜂群 provider deadline 增量**：300 秒 deadline 现写入父运行并在恢复接管时复用；当前剩余时间继续传到 HTTPX、Anthropic/Gemini SDK、`CliProvider` 与 `runtime_exec`，deadline 模式关闭 SDK 自动重试，超时会丢弃迟到回复并结束本地 CLI 进程。provider transport 合同 **5/5**，本机慢响应 HTTP server 实测 HTTPX 于 100ms 终止等待，ChatService→CliProvider 的剩余超时传递和真实阻塞 Codex 子进程终止均有回归；蜂群、异步聊天、执行取消、runtime_exec、聊天 runtime、provider deadline、CLI provider 合并回归 **74/74**。Python 编译、`git diff --check`、后端健康检查和前端 HTTP 检查通过。D 仍 partial：真实 Codex/Claude Code/DSh 蜂群、进程中断浏览器恢复、完整权限矩阵、累计 token/费用硬预算与 D4 对照评测未完成；本机测试不能证明远程服务在断连后停止内部计算/计费。同版全前后端/离线在线浏览器及部署终验也未完成。详见[蜂群增量证据](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md)。T09 未封口，整体百分比仍不报告。

**2026-11-28 CHAT-QUEUE-READ-01 台账纠偏**：核验发现候选叶项和 TASK 的旧源码初判仍写“缺少队列读取接口/UI”，与当前实现及同文件验收记录矛盾。当前工作树复验隔离 MySQL **31/31**、`ChatPendingRuns + ConversationCenter` 前端 **16/16**；已更新 TASK、CANDIDATE-LEAVES 和对应证据，状态仍为 partial，因最终同版本 T19 验收未执行。证据：[CHAT-QUEUE-READ-01](mutica-functional-parity/evidence/CHAT-QUEUE-READ-2026-11-27.md)。T09 仍未封口，总体百分比不可计算。

**2026-11-28 T09 表格一致性复核**：按当前 Markdown 行重新统计，Inventory 是 80 个唯一叶项，源码初判 `partial 60 / aligned 2 / intentional-difference 2 / missing 16`；候选定义与状态表分别为 47 个唯一 ID 且顺序一致，状态 `partial 28 / missing 15 / aligned 1 / not-a-feature 3`。已修正 TASK/CANDIDATE-LEAVES 的过期计数。该检查只证明清单表格机械一致，不能证明语义覆盖或已验收；T09 未封口，不能据此计算整体百分比。

**2026-11-28 T09 入口映射门禁**：新增 `scripts/check_mutica_entrypoint_index.py` 并实跑通过：主 HTTP **460/460**、Web **50 个页面路由 + 1 个 analytics 模块入口**、CLI **21 个根命令**、后台 **21 个启动组**均计数/映射一致，未发现空映射或未知叶项 ID。该脚本只检验已经登记的索引结构，不能证明固定 SHA 的入口扫描无遗漏或行为/权限已验收；T09 继续未封口。详细口径记于 [入口索引](mutica-functional-parity/ENTRYPOINTS.md) 与 [执行台账](mutica-functional-parity/TASK.md)。

**2026-11-28 PRO-05 增量**：按 Mutica 固定源码对照，修复 AgentFlow 项目 `description` 已持久化但未进入任务执行上下文的问题；已授权的 `_project_context` 现在纳入当前描述。首批隔离 MySQL 定向 **2/2 OK**，覆盖本地任务调用以及 API 创建/更新、旧值退出和私有项目拒绝。远程 claim 和描述并发更新见下一条补验；证据见 [执行台账](mutica-functional-parity/TASK.md)。

**2026-11-28 PRO-05 远程领取补验**：真实 `/api/executor/claim` API 的隔离 MySQL 用例验证 prompt 带当前项目描述；描述在渲染与领取之间改变时拒绝旧 prompt，不领取 run 或产生租约。新增 **2/2 OK**，本轮 PRO-05 定向合计 4 个用例通过。真实 CLI、空描述和完整跨工作区矩阵仍待验，状态继续 partial。

**2026-11-28 PRO-05 空描述补验**：远程 claim 实测空白描述不生成描述段，新增隔离 MySQL **1/1 OK**；本轮 PRO-05 定向累计 5 例。真实 CLI 消费与完整跨工作区矩阵仍待验，状态继续 partial。

**2026-11-28 PRO-05 真实运行时补验**：隔离 FastAPI/MySQL、daemon 和真实 Codex CLI 经 workspace runtime profile 执行绑定项目的任务；随机标记只放项目 `description`，最终精确返回、run=succeeded，约 67.8 秒。命令和限制见 [PRO-05 证据](mutica-functional-parity/evidence/PRO-05-2026-11-28.md)。完整跨工作区/跨 owner 和在途撤权矩阵仍待验，PRO-05 保持 partial，T09 未封口。

**2026-11-28 PRO-05 权限/在途补验**：同一用户在两个工作区均有成员资格时，当前工作区 actor 仍不能读取另一工作区项目描述；远程 claim 后更新描述，heartbeat 请求取消，迟到成功结果被收口 cancelled/context_revoked 且不保留旧摘要。隔离 MySQL 两项定向均通过。跨 owner/角色完整矩阵及真实 CLI 在途中止仍待验，PRO-05 partial。

**2026-11-28 RT-ACTIVITY-01 语义纠偏**：固定 Mutica SQL 实际统计单 runtime 已开始任务的 `started_at` 小时分布，无终态过滤、时间窗口或空小时补零；已修正候选验收标准。AgentFlow 当前运行账只存 executor_id，无法正确区分同机不同 runtime，须先补领取时 runtime 身份快照。此为 T09 源码核对进展，不是该叶项验收通过。

**2026-11-28 RT-ACTIVITY-01 首段实现**：migration 168 在远程任务运行记录上增加具体 `RuntimeRegistry.id` 快照，claim 成功时写入，历史行保持 NULL。隔离 MySQL 领取断言与迁移纪律 **9/9 OK**。活动聚合 API、时区、权限、CLI 和同 executor 多 runtime 验收仍待完成，叶项 partial。

**2026-11-28 RT-ACTIVITY-01 读取接口增量**：新增单 runtime 启动小时 API；隔离 MySQL 1/1 覆盖运行中/已结束、未开始、同 executor 不同 runtime、历史 NULL、Asia/Shanghai 转换和私有 404。公开 runtime、实际用户时区偏好及 CLI 输出仍待验，叶项 partial。

**2026-11-28 RT-ACTIVITY-01 用户侧补验**：同一 MySQL API 用例扩展为真实用户时区偏好 PATCH 后回读、公开 runtime 的跨用户读取，以及空 runtime 的 `[]`；复跑 1/1 OK。AgentFlow 用户 CLI table/JSON 路径及同版终验仍待完成，叶项 partial。

**2026-11-28 RT-ACTIVITY-01 CLI 首段**：新增用户命令 `scripts/agentflow_cli.py runtime activity`，现有 PAT 经环境变量传递，输出 table/JSON；本地 HTTP 合同 1/1 验 Bearer、格式和 401。真实 PAT→AgentFlow API 联验见后续记录；浏览器授权交接属 AUTH-CLI-01，同版终验仍待做。

**2026-11-28 RT-ACTIVITY-01 真实联验**：真实签发的 PAT 经 subprocess CLI、FastAPI HTTP 访问 disposable MySQL；table/JSON 输出账户时区的稀疏小时计数，私有 runtime 为 404，撤销后为 401。与既有 API/CLI 定向合跑 **3/3 OK**。T19 同版终验和 AUTH-CLI-01 浏览器授权交接仍缺，RT-ACTIVITY-01 维持 partial，T09 未封口。详见 [证据](mutica-functional-parity/evidence/RT-ACTIVITY-2026-11-28.md)。

**2026-11-28 AUTH-CLI-01 源码语义纠偏**：固定 Mutica 源码确认 `/api/cli-token` 签发短期会话 JWT 供浏览器交给 CLI；CLI 随后创建 90 天 PAT，daemon 使用并续期 PAT。先前把它列成独立 CLI token 的 scope、吊销/过期生命周期有误。已修正候选合同、交叉对照、Inventory 和入口索引；AgentFlow 仍缺浏览器授权→CLI 回调→CLI 建 PAT/profile，故 AUTH-CLI-01 维持 missing，PAT 生命周期归 USER-02。详见 [核对证据](mutica-functional-parity/evidence/AUTH-CLI-01-2026-11-28.md)，T09 仍未封口。

**2026-11-28 USER-02/RT-ACTIVITY 成员 CLI PAT 增量**：AgentFlow 现允许显式空 scope 的“仅身份”PAT，普通成员可通过现有界面创建，凭当前资源 ACL 使用 CLI，全局权限仍为空。disposable MySQL PAT 与真实成员 CLI/API/活动回归 **16/16**、前端 **4/4**、typecheck/目标 ESLint/编译通过；本人运行时可读、他人 private 404、管理接口 403、吊销后 401。AUTH-CLI-01 所需浏览器授权→CLI 回调及本机 profile 仍未实现，T09 未封口。详见 [验收记录](mutica-functional-parity/evidence/AUTH-CLI-01-2026-11-28.md)。

**2026-11-28 AUTH-CLI-01 浏览器授权链增量**：MySQL 单次授权码、浏览器确认、CLI 本机回调和 90 天仅身份 PAT 本机保存已接通；真实 CLI 子进程与隔离 offline/online Chromium 都完成登录→确认→回调→保存→运行时命令，浏览器两模式均 `passed=true`、`errors=[]`。后端 PAT/CLI/迁移纪律 **26/26**、前端授权/令牌组件 **8/8**、typecheck/ESLint/build 通过。固定 Mutica 传短期 session JWT，本实现传五分钟单次码以避免会话密钥进入回调 URL；这是待验的安全语义差异。本机私网 IPv4、浏览器取消不签发授权码与 CLI 撤销后重登提示已验；真正两台机器间回调、daemon 凭据恢复/重登提示和 T19 仍未完成，AUTH-CLI-01 调整为 partial，T09 未封口。详见 [证据](mutica-functional-parity/evidence/AUTH-CLI-01-2026-11-28.md)。

**2026-11-28 AUTH-SESSION-01 增量**：核对固定 Mutica 源码后纠正“刷新后旧 JWT 立即失效”的错误验收描述；AgentFlow 增加服务端会话续签与旧 opaque token 即时吊销，前端聚焦/近期交互检查，停用账号清空私有 UI。disposable MySQL 认证整组 **48/48**（含双请求并发只签发一个有效会话）、前端 auth-sync **8/8**、typecheck、目标 ESLint、build 与 diff 检查通过；当前代码的离线浏览器 CLI 登录回归 `passed=true, errors=[]`，未覆盖跨续期窗口。真实浏览器跨续期窗口、多 tab 交互、完整撤权矩阵及 T19 仍缺，叶项保持 partial；T09 未封口，整体比例仍不可报。详见 [证据](mutica-functional-parity/evidence/AUTH-SESSION-01-2026-11-28.md)。

**2026-11-28 AUTH-SESSION-01 浏览器续接补验**：隔离 MySQL + Chromium 离线/在线均 `passed=true, errors=[]`，验两个标签页、聚焦续签、旧 cookie 401、HttpOnly 且响应体不含 token；强制旧身份请求在另一标签页轮换后返回 401，修复前端误清私有 UI，当前仍显示工作台。前端 auth-sync **9/9**、typecheck、目标 ESLint 和原 CLI 浏览器回归通过。完整账号/工作区撤权矩阵、Bearer 交互客户端范围及 T19 同版终验仍缺；AUTH-SESSION-01 保持 partial，T09 未封口。详见[证据](mutica-functional-parity/evidence/AUTH-SESSION-01-2026-11-28.md)。

**2026-11-28 AUTH-SESSION-01 源码与撤权补验**：固定 Mutica logout 仅清 cookie，且无管理员/本人 session 撤销路由；已把此前误写的 Mutica 合同更正为 AgentFlow 自有安全能力。AgentFlow 刷新后角色变更与账号停用均即时吊销旧会话，disposable MySQL 认证整组 **49/49**。工作区撤权、Bearer 交互客户端范围及 T19 仍缺，叶项 partial，T09 未封口。详见[证据](mutica-functional-parity/evidence/AUTH-SESSION-01-2026-11-28.md)。

**2026-11-28 AUTH-SESSION-01 工作区撤权补验**：disposable MySQL 下用户续签会话后被 owner 移出工作区，原会话仍可刷新全局身份，但工作区详情、任务查询均 404，列表不再显示该工作区；工作区模块 **32/32**。在途资源输出、Bearer 交互客户端范围和 T19 仍待验，叶项 partial；T09 未封口。详见[证据](mutica-functional-parity/evidence/AUTH-SESSION-01-2026-11-28.md)。

**2026-11-28 AUTH-SUPPORT-02 公开配置增量**：固定 Mutica `AppConfig` 字段逐项核对后，AgentFlow 匿名 `/api/config` 增加真实的 `local_worktree_supported=true` 与空 CDN/PostHog 关闭态字段，不宣称尚无服务端行为的能力；disposable MySQL 配置/项目资源 **20/20**，本机重启后健康 200、匿名配置 200。daemon setup URL、VCS 部署开关、self-host build version 及对应产品启用态仍缺，叶项 partial；T09 未封口。见[证据](mutica-functional-parity/evidence/AUTH-SUPPORT-02-2026-11-28.md)。

**2026-11-28 VIEW-PREF-01 增量**：修正固定 Mutica 偏好合同，hidden/order 对应任务视图栏内置标签及保存视图，不是表格列。AgentFlow 新增 MySQL per-user/workspace/scope 偏好 API 与工作区视图栏隐藏/排序 UI；定向 MySQL **16/16**、任务页 **72/72**、生产构建、隔离 Chromium offline/online 的创建→隐藏/刷新→恢复→排序/刷新均通过，开发服务健康 200。my/project 视图栏入口、命名视图共享/作用域及 T19 同版终验仍未完成；本叶保持 partial。证据见 [VIEW-PREF-01](mutica-functional-parity/evidence/VIEW-PREF-01-2026-11-28.md)。T09 未封口，不能据此计算可信总进度。

**2026-11-28 RT-USAGE-01 增量**：新增远程完成回传的单 runtime token/cost 持久化、日/Agent/小时聚合 API、CLI 和页面详情；隔离 MySQL 相关后端 **53/53**、前端定向 **11/11**、离线/在线 Chromium 三维读取均通过。AgentFlow 全局公开 runtime 对非 owner 仅统计本人发起的任务，避免跨用户私有任务聚合泄漏。真实 DSh/Codex 生产成本回传、跨角色矩阵及 T19 同版终验仍缺，叶项保持 partial。见 [RT-USAGE-01 证据](mutica-functional-parity/evidence/RT-USAGE-01-2026-11-28.md)。T09 继续未封口，不提供总体百分比或完工日期。

**2026-11-28 RT-USAGE-01 真实 CLI 补验**：Codex app-server 与 exec 均完成隔离任务，输入/输出及缓存读取 token 精确落库，并经单 runtime 三维 API 核对。DSh headless 接入 `--json` 正式步骤用量流，模拟 CLI 已验；真实 DSh 因缺 `PROXY_USER_KEY` 尚未完成成功任务。真实成本来源、provider/model 实际值、跨角色矩阵与同版 T19 仍待验；叶项及 T09 状态不变。见同一 [证据](mutica-functional-parity/evidence/RT-USAGE-01-2026-11-28.md)。

**2026-11-28 RT-01 名称与绑定数增量**：新增运行时自定义名称、owner 同机更名和浏览器刷新回读，daemon 上报保留用户覆盖；列表绑定 Agent 数改按精确 runtime ID 统计。隔离 MySQL **34/34**、前端 **12/12**、离线/在线 Chromium 专项通过。删除与确认解绑、profile/daemon 生命周期和 workspace 治理差异仍未对齐，RT-01 保持 partial；证据见 [RT-01](mutica-functional-parity/evidence/RT-01-2026-11-28.md)。T09 未封口，不提供总体百分比或完工日期。


**2026-11-28 增量**：继续 T09，新增部署级 INSTANCE-TELEMETRY-01。实现固定 Mutica SHA 的 default-on aggregate snapshot、DO_NOT_TRACK 关闭零构造、MySQL durable UUID/pending/retry、MySQL lease 选主、固定 HTTPS sender、redirect 拒绝及部署 opt-out 文档。遥测 worker 8/8 + migration discipline 9/9，合计 disposable MySQL 17/17；Python compile、差异检查通过。双 worker 竞争、日去重和模拟进程崩溃后的租约到期接管均已在 MySQL 验证，但仅使用 mock HTTP，未向真实 receiver 发送测试 payload；真实部署投递和部署制品健康仍待验，此叶项为 partial。清单 80 叶源码初判计数现为 partial 63 / aligned 2 / intentional-difference 2 / missing 13，47 个候选计数为 partial 31 / aligned 1 / missing 12 / not-a-feature 3；这不是验收率或总体完成百分比。证据：[INSTANCE-TELEMETRY-01](mutica-functional-parity/evidence/INSTANCE-TELEMETRY-01-2026-11-28.md)，部署配置：[self-host-telemetry.md](../docs/self-host-telemetry.md)。T09、T15、T18 与最终 T19 验收继续开放。

**2026-11-28 D 蜂群恢复权限修复**：MySQL RED 用例复现已完成成员的缓存输出在 Agent 归档后仍被恢复运行复用。恢复路径现先重验用户工作区与成员 Agent 可调用性，再决定复用；归档成员的未发布输出清空并标记失败。蜂群模块 disposable MySQL **8/8**。该增量不关闭 D1～D4，真实三 CLI、完整权限矩阵、预算及 T19 同版终验仍待完成。详见[蜂群执行证据](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md)。

**2026-11-28 D 蜂群汇总前撤权修复**：MySQL 交错先复现成员完成后归档 Agent，旧成员输出仍进入汇总。现汇总调用前和最终发布时复核已完成成员当前权限，撤权则清掉未发布结果、停止运行并显示原因。蜂群模块隔离 MySQL **9/9**；真实 CLI 在途撤权矩阵和 T19 同版终验仍待完成，D1～D4 保持 partial。见[蜂群执行证据](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md)。

**2026-11-28 D 蜂群最终发布锁**：回复提交前同一 MySQL 事务锁住发起人的工作区成员行与已完成成员 Agent 行，复核当前权限；两会话竞争证实“撤权先提交则拒绝、回复先持锁则撤权等待提交”。旧 ORM 对象缓存会使先提交的归档被错误放行，已由 RED 用例复现并在锁定查询中强制刷新；蜂群模块 **11/11**。该证据只覆盖数据库行级排序，不替代真实 CLI 在途撤权、其他来源挂载矩阵与 T19 终验。见[蜂群执行证据](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md)。

**2026-11-28 D 真实 Codex 蜂群增量**：隔离 MySQL 中真实登录后发起双成员 Codex 蜂群，由实际聊天队列消费，两个成员和汇总 Agent 均经本机 Codex CLI 调用；父运行/成员/助手消息 `done`，实际运行时均为 `codex`，最终结果包含 `42`，耗时 44.5 秒。没有模拟模型。浏览器 UI、Claude Code/DSh 成功调用、三运行时组合和 D4 评测仍缺，D1～D4 保持 partial；T09/T19 仍开放。见[蜂群执行证据](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md)。

**2026-11-28 D 蜂群浏览器增量**：在独立 MySQL/FastAPI/Vite/Chromium 中，离线和在线各通过 6 项专项检查，实际从对话中心选两名 Agent、发送蜂群请求、查看成员状态和刷新回读；离线保留排队，在线由确定性 DSh CLI fixture 完成两成员与汇总。同工作区 Bob 独立登录后可读取工作区，却不能在列表看到 Alice 会话，直接读取蜂群和消息均为 404。两模式均 `passed=true`、`errors=[]`，在线截图能见成员结果与汇总。该证据补足基本 UI 与同工作区私密隔离路径，但不等同真实 DSh 账号成功调用、三 CLI 组合、真实进程中断恢复、全权限矩阵或 D4 评测；D 与 T09/T19 仍开放。见[蜂群浏览器证据](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md)。

**2026-11-28 T15 ACL 规模探针**：修正过期的 MySQL 基准夹具，使其提供迁移 121 要求的任务编号和工作区成员关系；当前 177 迁移版本的 5k/50k 合成任务 ACL 探针通过。高/低可见用户结果与 Team 成员详情/列表一致；默认 50k facets 查询仍有 33 条 SELECT、约 346～351ms 中位数。仅是隔离单请求观测，不能外推生产 SLO，也未完成并发撤权和全实体 workspace ACL；T15/T19 保持开放。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 在途撤权增量**：任务列表、分组、facets 原先入口鉴权后会在成员资格被删除的交错下继续返回私有数据；MySQL RED 三端点均复现 200。返回前现用 `FOR UPDATE` 当前读复核并锁住工作区成员行，三端点均改为 404；另一两会话测试确认读锁先持有时撤权提交等待。相关后端 4/4、37/37 和修复后 5k/50k 探针 1/1 通过。默认 50k 查询增加一次 SELECT，具体时延只记合成观测。全实体/账号停用在途矩阵与 T19 同版本验收仍待做，T15 保持 in_progress。见[T15 撤权证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 详情/子任务补验**：任务详情与子任务列表在读取元数据或阶段后遭工作区成员撤权时也曾继续返回 200；两条路径现复用最终当前读锁，隔离 MySQL RED→GREEN，workspace task scope 最新 **6/6**。这是任务五条读取路径的工作区成员撤权覆盖，项目/团队授权在途变更、其他任务子路由和账号停用矩阵仍待验；T15/T19 保持开放。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 详情项目/团队授权补验**：同工作区 Bob 对私有项目/团队任务正常可读；元数据读取后撤销其项目或团队成员资格，详情现锁当前任务及授权行并返回 404。项目旧代码 RED 返回 200；workspace task scope **8/8**、项目重分配与团队 ACL 邻近回归 **10/10**。这是详情路径的授权增量，列表/聚合隐式授权、不同权限子项和账号停用仍待验；T15/T19 未关闭。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 列表聚合隐式授权补验**：项目或团队成员资格在任务查询后被撤销时，列表、分组及 facets 原先仍返回私有任务或计数；六个 MySQL 交错子用例 RED 后已修复。相关任务范围、分组、元数据 **44/44**，5k/50k ACL 探针 **1/1**；50k 默认请求列表/分组/facets 的 SELECT 数为固定 **19/15/38**。项目/团队授权最终复核后的竞争、账号停用、其他子路由及全实体矩阵仍未闭环；T09/T15/T18/T19 状态不变，仍不能提供可信总百分比或完工日期。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 最终授权锁增量**：进一步用两会话 MySQL 竞争证实项目/团队成员资格可在最终检查后、响应事务结束前被撤销；旧实现两项 RED。现于响应事务内锁住相关项目/团队实体及授权行；先撤权则拒绝，先持锁则撤权等待。邻近模块 **46/46**、5k/50k 探针 **1/1**；50k 默认列表/分组/facets 为固定 **21/17/40 条 SELECT**。账号停用、其他任务子路由、高授权规模与全实体矩阵仍待验，T09/T15/T18/T19 均未关闭。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 账号停用增量**：MySQL 账号表模式下，列表与详情在私有任务读取后、响应前停用账号的旧实现均 RED 返回 200；最终门禁现当前读并锁住账号行，停用返回 401，后续停用与响应事务按行锁排序。仅身份 PAT 继续按受限权限读取本人任务。邻近模块 **50/50**、5k/50k 探针 **1/1**；50k 默认查询固定 **23/19/42 条 SELECT**。迁移期文件账号无跨事务行锁，其他任务子路由与权限字段变更等矩阵未验；T09/T15/T18/T19 保持开放。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 任务子路由撤权增量**：Bob 的团队成员资格在入口鉴权后被撤销，评论、时间线、运行列表/消息/事件、补丁、反应和快捷操作八个 GET 旧代码均返回 200，包含实际私有评论、运行摘要、日志及补丁；MySQL 八子用例 RED 后加响应前最终任务/授权行复核。相关六模块 **108/108**，Python 编译和差异检查通过。项目成员逐路由、子任务逐项、元数据接口及账号权限/会话撤销仍待验；T09/T15/T18/T19 开放。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 子任务隐式授权增量**：父任务仍归 Bob 所有，子任务仅凭 Alice 私有项目或团队成员资格可见；阶段汇总后撤销该资格，旧代码两项 RED 返回私有子任务和过期计数。现于子任务读取前取授权范围快照，响应前锁当前授权行并复核父任务；定向与邻近 MySQL **77/77**，编译及差异检查通过。子任务自身中途改派/移项目、高子任务数成本等仍需验；T09/T15/T18/T19 开放。见[T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。


**2026-11-28 T09 RT-04 首批实现**：模型发现新增 MySQL 持久请求/目录缓存、用户发起/轮询和 executor 精确领取/回报；daemon 临时 CLI 实际 HTTP 联调通过，Agent 表单按 runtime ID 发现并强刷，不可用模型不进选择器。定向 MySQL 9/9、相邻 55/55、daemon 31/31、前端 27/27、隔离离线/在线 Chromium 均通过；新版 5173/8000 健康 200，真实库 migration 177 存在。浏览器模型回报使用 fixture；真实 CLI、完整元数据/缓存并发矩阵和 T19 全量终验仍缺，RT-04 仅从 missing 转 partial。暂定 80 叶源码初判 partial 64 / aligned 2 / intentional-difference 2 / missing 12，不是验收率；T09/T15/T18/T19 仍开放。详见[RT-04 证据](mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md)。

**2026-11-28 RT-04 真实 Codex 增量**：本机 Codex app-server `model/list` 现场探测成功，得到 10 个可选、2 个隐藏模型及默认/思考/服务档元数据；daemon 全组 32/32、MySQL 请求 9/9，平台 bearer 凭据从 CLI 探测环境移除且回归 RED→GREEN。Hermes 和两套 DSh 本机版本不支持 `--list-models`，Claude Code 当前不可用；Codex 真实 executor HTTP、模型档位到执行的联动及其余矩阵未验，RT-04 与总目标状态不变。详见[RT-04 证据](mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md)。

**2026-11-28 RT-04 档位传递增量**：Agent 表单按选中模型目录列出思考/服务档；任务 claim、Codex app-server/exec 和两种聊天 CLI 路径已传递保存值。真实 Codex app-server 与 CLI 聊天各完成一次 `gpt-6.2-sol/low/priority` canary；前端定向 13/13、隔离离线/在线 Chromium、相关后端合并 161/161、执行器末次 49/49。MySQL InnoDB 记录复现并定位原有清空跟进消息与 worker 领取时的 Conversation/ChatRun 反向锁死锁，调整为同序后竞态 5/5。逐模型服务端校验、真实 executor HTTP 任务、其它 CLI 和缓存/竞争矩阵、T19 仍缺；总目标不变。详见[RT-04 证据](mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md)。

**2026-11-28 RT-04 Agent 档位校验增量**：创建/更新 Agent 时检查当前运行时目录、模型 ID 与模型逐项宣告的思考/服务档；过期目录/无具体 runtime 返回可操作冲突，非 Codex 服务档和不匹配值拒绝，修改无关字段不触发旧值误拒。真实 MySQL 目录对象回归 **2/2**，覆盖可用组合、错误模型、错误思考档、错误服务档、缺 runtime、错误 runtime、过期目录；Agent 附加字段组 **2/2**。认证 HTTP 创建/更新路由矩阵和旧值降级仍待验，RT-04/T09 未关闭。

**2026-11-28 RT-04 Agent API 路由回归**：真实登录用户创建 executor、上报 Codex 运行时并写入 MySQL 目录后，通过 `/api/agents` 成功创建有效档位 Agent；PUT 对目录外模型、不支持思考档/服务档返回 400，无关描述更新保留原有效档位。`TestAgentExtraFields` **3/3**，含有效及拒绝路径。存量无效值策略、真实 executor HTTP 任务端到端和剩余 RT-04 矩阵继续开放。

**2026-11-28 RT-04 真实 Codex executor HTTP 目录发现**：新增显式启用的 live acceptance，用真实 Codex CLI/app-server 配合 disposable MySQL 与 FastAPI，实测用户发起 → daemon executor 领取 → 现场 `model/list` → executor 回报 → 用户轮询；目录非空、可选/不可用 ID 隔离、元数据结构与档位默认一致性均通过，**1/1**（约 10 秒）。本次没有模型推理，也不代表 Codex 任务执行端到端通过。DSh/Hermes/Claude 目录矩阵、缓存/并发/重启验收与 T19 仍开放，RT-04/T09 状态不变。详见[RT-04 证据](mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md)。

**2026-11-28 RT-04 Hermes/DSh 按需目录补齐**：对照固定 Mutica 源码，Hermes 现经 ACP `initialize/session/new` 读取当前模型目录，并兼容 `configOptions` 模型选择器格式；DSh 按执行 profile 解析 JSONL models 帧；heartbeat 单默认值不充作权威目录。daemon 定向 **35/35** 通过；本机 Hermes v0.18.0 实际返回 **5 个可选模型、1 个默认**，隔离 MySQL/FastAPI 的真实 executor 请求→领取→ACP发现→回报→轮询 **1/1** 通过。DSh v0.1.3-alpha.2 实际报告 `unknown option --list-models`，保留失败状态、不伪造目录；与固定 Mutica 的 DSh CLI 差异和支持版本仍待核定。此增量不关闭 RT-04/T09，DSh/Claude 真实矩阵、缓存并发/重启和 T19 仍待验。详见[RT-04 证据](mutica-functional-parity/evidence/RT-04-SOURCE-CONTRACT-2026-11-28.md)。

**2026-11-28 T15 任务子路由授权扩展**：对评论、时间线、运行列表/消息/事件、补丁、反应、快捷操作八个 GET 路由新增隔离 MySQL 交错验证；入口鉴权通过后撤销项目成员资格，八路由均返回 404；在途停用账号，八路由均返回 401，私有内容未进入响应。`tests.test_workspace_task_scope` 全模块 **20/20** 通过。当前只证明 MySQL AppUser 行及 ProjectMember 撤销边界；迁移期文件账号、PAT/cookie 在途撤销、任务权限字段修改和全实体 ACL 矩阵仍待验，T15/T18/T19 保持开放。详见[T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 会话/PAT 在途撤销**：任务详情读入数据后，在途撤销 Cookie 会话或 Bearer PAT 的旧实现均 RED 返回 200；最终响应门禁现按认证来源复核并锁定对应凭证行，撤销后返回 401。`tests.test_workspace_task_scope` disposable MySQL **22/22**，Python 编译与差异检查通过。凭证撤销的直接交错仅覆盖任务详情；其它子路由矩阵、迁移期 JSON 用户源、权限字段变化及全实体 ACL 仍待验。T09/T15/T18/T19 继续开放，不改变总体百分比口径。详见[T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T09 清单计数校正**：重新运行 `python scripts/check_mutica_entrypoint_index.py` 为 PASS：HTTP 460/460、Web 50 页面路由文件 + 1 模块行、CLI 21/21 根命令、后台 21/21 启动组，映射无未知 ID。按清单行重新计数后，Inventory 为 80 个唯一叶项（partial 64 / aligned 2 / intentional-difference 2 / missing 12），候选状态表为 47 个唯一 ID（partial 32 / missing 11 / aligned 1 / not-a-feature 3），并同步更正过期汇总。结构校验不证明入口枚举或行为语义完整，T09 尚未封口。

**2026-11-28 T15 列表 Cookie/PAT 在途撤销**：在任务列表已读入私有任务后撤销 Cookie 会话或 PAT，旧实现均 RED 仍返回 200；当前凭证最终当前读已纳入列表、分组/facets/子任务共享 scope 复核，撤销请求返回 401。直接交错覆盖 Cookie/PAT 的任务详情和列表；`tests.test_workspace_task_scope` 全模块 disposable MySQL **24/24**，Python 编译及差异检查通过。其余接口/角色的授权矩阵仍未完成，T09/T15/T18/T19 不关闭。详见[T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-28 T15 查询路由 Cookie/PAT 矩阵**：分组、facets、子任务列表三条查询对 Cookie/PAT 各做一次读取中撤销，六个交错用例均拒绝为 401；详情和任务列表撤销用例也继续通过。`tests.test_workspace_task_scope` 全模块 disposable MySQL **25/25**，Python 编译和差异检查通过。该证据限于任务查询路由；总实体权限矩阵、T09 和 T18/T19 仍待完成。
**2026-11-28 验收计数透明化**：80 个暂定 Mutica 叶项的源码初判是 `partial 64 / missing 12 / aligned 2 / intentional-difference 2`，47 个候选是 `partial 32 / missing 11 / aligned 1 / not-a-feature 3`；都不是验收率。当前逐叶清单尚无“同一交付版本验收通过”字段，正式通过记录为 **0 条 / 暂定 80 项**；这表示验收记录没有完成汇总，不表示没有实现或专项测试证据。A～D 的 15 条验收 ID 也尚无同版通过汇总。该缺口和封口时的计数要求已写入 [Inventory](mutica-functional-parity/INVENTORY.md#2026-11-28-计数口径纠偏) 与 [TASK](mutica-functional-parity/TASK.md)。

**2026-11-28 T09 HTTP 索引源码复核**：`python scripts/check_mutica_http_source_index.py` 在固定 Mutica SHA、干净工作树下通过：`router.go` 的直接注册、helper 展开和两处调用点全部映射，460/460 的 method、完整父路径、handler 精确相符。它仍不替代 middleware、handler 权限/副作用、后台/运行时语义核验。

**2026-11-28 T15 核心任务写入口增量**：六种核心任务变更（编辑、删除、状态、指派、triage、移动）对 Cookie/PAT 的在途撤销矩阵 12/12 通过；被拒后任务状态未变化。相邻五个 MySQL 模块 106/106 通过。此次只收口这批指定行为，不代表 T15 整体、T09 或交付目标完成；批量写入、执行控制和完整最终锁顺序仍未验。详见 [T15 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-29 T15 批量任务写入增量**：批量更新/删除在入口鉴权后撤销 Cookie/PAT，旧实现四种组合均返回成功并写入；现全部 401 且任务未变。授权与优先级模块 **36/36**，批次 revision/原子更新 **3/3**。为保留 revision 冲突语义，批量更新逐项锁当前任务，而不是预先锁住所有行。详见 [T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-29 T15 任务运行停止/重试增量**：停止和重试入口在管理权限初检后撤销 Cookie/PAT，旧实现仍执行取消/重试副作用；现四种组合均 401，原 queued/failed run 不变，定向 MySQL 2/2。Python 编译和差异检查通过。任务订阅写入、完整锁后派发顺序和其他实体授权仍未闭环，不代表 T15/T18/T19 完成。详见 [T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-29 T15 任务订阅写入增量**：订阅/退订在入口鉴权后撤销 Cookie/PAT，旧实现四种组合仍写入；现在均拒绝为 401 且订阅行不变，正常订阅与退订也通过，MySQL 定向 1/1。跨资源 ACL 组合、所有写路径凭证锁后的提交顺序和其余 T15/T18 项仍待完成。详见 [T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-29 T15 任务创建撤权**：任务创建插入前复核 caller/workspace/credential，并持锁验证当前 project/team/parent/assignee 授权。workspace membership 与私有项目成员两种中途撤权均拒绝且无任务落库，正常项目/团队创建路径通过，MySQL 定向 1/1。其余创建权限交错、metadata 写路由与全实体矩阵仍待验。详见 [T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-29 T15 Team owner 与快捷操作**：Team owner 中途转移后任务编辑最终复核返回 404、任务不变，MySQL 1/1。快捷操作 run 增加 caller/task 最终读授权栅栏，在评论、状态和入队提交边界分别复核；Cookie/PAT 撤销时无评论、计数或 run 副作用，完整快捷操作 MySQL 模块 14/14。首次并发回归发现锁顺序死锁，统一为先 caller/task grant、再 Action/Agent 后模块复验通过。其他目录写入、任务创建与全实体 ACL 仍待闭环。详见 [T15 ACL 证据](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。

**2026-11-29 T09 入口交叉核验增量**：固定 SHA/clean tree 的源码校验器现通过：Web route files **50/50 exact**、Desktop paths **27/27 exact**、CLI roots **21 exact** 且 Cobra `Use:` **195 exact**、Go executable **9 exact**、生产 Go listener source **8 个均被索引引用**；索引另校验 HTTP **460/460**。本轮将此前漏记的 runtime hub、Lark backfill、plugin dispatcher、PostHog worker 和本机/执行期 listeners 纳入索引。已新增 [入口源码交叉核验证据](mutica-functional-parity/evidence/T09-ENTRYPOINT-SOURCE-CROSSWALK-2026-11-29.md) 与检查器 `scripts/check_mutica_source_crosswalk.py`。这只关闭已扫描集合的静态核对；Desktop IPC、CLI 子命令逐项语义、其他 worker 枚举、handler 权限/副作用验收和 80 项同版计数仍未完成，T09 不关闭。

**2026-11-29 T09 Project 资源跨项目 ID 隔离增量**：新增 `test_resource_id_from_another_project_cannot_be_updated_or_removed`。以 Alice 为两个项目的 owner，将项目 B 的资源 ID 携带到项目 A 的 PUT/DELETE 路径，两次均返回 404；MySQL 复查确认资源仍属于 B、ref 未改变且 B 的资源列表仍包含该资源。隔离 MySQL 定向 **1/1**，`tests.test_project_resources` **21/21**。这是 Projects API 的对象归属证据，不是 CLI→认证 API 的端到端签核；project CLI action parity 仍 **0/10 formal sign-off**，T09 台账通过数不变。后续只需在 CLI 请求/认证矩阵变更时补跑对应合同，不重复已通过资源模块；详见 [Project CLI 签核记录](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md)。

**2026-11-29 T09 Project CLI 认证端到端隔离补验**：在既有 API 对象归属回归上增加 CLI 真实进程路径：owner 登录后签发无全局 scope 的 PAT，CLI 子进程经本机 Uvicorn/FastAPI 访问 disposable MySQL；Project B 的资源 ID 传入 Project A 的资源 update/remove 命令，均以 HTTP 404 失败，资源 project_id、ref 与 B 的列表均未改变。专项 **1/1**；新增后 `tests.test_project_resources` **22/22**。这关闭跨项目 ID 的认证 CLI 拒绝 tuple，不关闭 project family 10 项完整 parity（仍 **0/10 formal sign-off**）；owner/member 权限口径、其他命令副作用与全矩阵仍待签核。此轮没有重跑无关全量测试。

**2026-11-29 T09 Project resource label/order 增量**：按固定 Mutica contract 补齐资源 `label`（可显式清空）和 `position`（可调整顺序；新建默认追加），贯穿 MySQL model/migration、Projects API、AgentFlow CLI 和项目详情 UI。迁移为旧资源按 project/id 稳定回填位置，重复迁移不覆盖已调序数据。disposable MySQL `tests.test_project_resources` **24/24**、CLI project family **9/9**、ProjectDetail UI **9/9**、迁移专项 **3/3**（backfill/idempotence、fresh DB 全迁移、重复 apply），`py_compile`、目标 ESLint、typecheck 和 scoped diff check 通过。浏览器截图/交互 QA 因环境无 Browser 插件且缺 Playwright Chromium 可执行文件而未完成。该实现关闭资源字段缺失，不关闭 project CLI 10 项完整语义签核：角色/错误矩阵、generic resource refs/daemon IDs、URL/ref 差异及更新/删除执行副作用仍待核。详见 [Project CLI 签核记录](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md)。
## 2026-11-29 执行增量：T09 入口覆盖与 T15 元数据写授权

- T09 分母已机械冻结为 80 个唯一 Inventory 叶项、47 个候选 ID；入口静态交叉核验通过固定 Mutica SHA/clean tree、Web 50/50、Desktop 27/27、CLI 21 roots + 195 Cobra Use、Go executable 9 个、生产 listener source 8 个、HTTP 460/460。证据和剩余具体缺口见 [T09 交叉核验](mutica-functional-parity/evidence/T09-ENTRYPOINT-SOURCE-CROSSWALK-2026-11-29.md) 与 [TASK](mutica-functional-parity/TASK.md)。T09 仍未封口：Desktop IPC 精确调用链、173 个 CLI 子命令语义、其他 worker 完整枚举、handler 角色/副作用验收、80 项同版接受状态未齐。
- T15 本轮补齐任务标签关联、属性值设置/删除及标签/属性目录创建/编辑/删除/归档的 Cookie/PAT 撤权；另验证 Project/Team owner 转移后拒绝目录变更。六个元数据值写场景、十个目录凭证撤销场景和两个 owner 转移场景均无副作用；`tests.test_task_metadata + tests.test_task_revision` disposable MySQL **36/36**。证据见 [T15 ACL 记录](mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md)。保存视图/视图偏好写入撤权、全实体关联 workspace ACL 和所有写路径锁后副作用顺序仍未验。
- 重复测试口径：T08 全量后端/前端/浏览器结果是旧工作树基线；后续代码仍变更，所以仅作历史证据，T19 在 T14–T18 关闭后针对最终交付版本执行一次，不在每个增量修复后重跑全量。本轮从 34/34 扩到 36/36 是因为新增目录撤权用例并改动同一模块，不是无变更重跑；T19 仍 pending。
- 2026-11-29 HITL-01 task-thread liveness 增量（计数历史快照）：启动时扫描并每分钟检查过期等待；owner 通知先做任务可读性校验，system marker/inbox 同事务去重，member 回复会为原等待 Agent 创建 durable follow-up 并重开 in_review。重复未回应的环境/凭据停车已有一次性有限默认裁决；单次停车、member 已回复、生产红线都不自动裁决。disposable MySQL `test_task_human_wait + test_notification_preferences` **15/15**，覆盖通知/并发/公平性/恢复/私密边界和默认裁决条件；`py_compile`、scoped diff check 通过。HITL-01 仍 partial；实际进程 stop/start、完整浏览器线程流程、其余边界和同版验收未完成。本条创建时的 **67 partial / 13 unassessed** 是历史快照，后续证据核账更新为 **68 partial / 12 unassessed / 0 formal pass**，详见 [80 项台账](mutica-functional-parity/evidence/T09-LEAF-ACCEPTANCE-LEDGER-SEED-2026-11-29.md)。证据：[HITL-01 liveness](mutica-functional-parity/evidence/HITL-01-2026-11-29.md)。
- 上述是验收切片进展，不是整体通过率或完工日期。T09/T15/T18/T19、全后端/前端、离线/在线浏览器和部署健康门仍须按本目标记录证据后逐项封口。

**2026-11-29 T09 资源显示变更副作用验收**：扩展 `test_resource_label_and_position_persist_update_clear_and_sort`，在真实 disposable MySQL 运行中挂入远程 Agent 的排队任务，验证更新/清空资源标签与调整展示顺序后任务保持 queued 且无取消请求；专项 **1/1**。这证明 display-only 编辑不会误停执行。执行配置改变的 queued 取消已有 `test_resource_configuration_change_cancels_queued_remote_run`；运行中取消复用同一 fencing-aware invalidation helper，资源删除另有真实 heartbeat/cancel-request 证明。仍需对完整 update tuple、角色矩阵与 Mutica generic ref contract 签核。详见 [项目 CLI 签核记录](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md)。

**2026-11-29 T09 资源追加排序边界修复**：复核资源创建后发现默认位置使用资源行数，已有自定义排序（例如 position=12）时新项被插到 position=1。新增真实 MySQL 复现先 RED（预期 13、实际 1），修复为按项目当前最大 position + 1；project create bundled resources 的默认位置也按此前显式排序值递增。定向三项 **3/3**，完整 `tests.test_project_resources` **25/25**。证据见 [Project CLI 签核记录](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md)。

**2026-11-29 T09 Git 仓库地址更新增量**：固定 Mutica project resource CLI 支持更新 Git 仓库 URL；AgentFlow 原 API 静默忽略 `url` 且 CLI 无 `--url`。真实 disposable MySQL 测试先 RED（PUT 后 URL 仍为旧值），现支持合法 URL 更新；重复仓库/ref 返回 409、无效 URL 返回 400，数据库保持原值。`project resource update --url`、项目详情页 Git 仓库编辑 UI 已接通。最终资源模块 **26/26**、CLI project **9/9**、ProjectDetail UI **10/10**、typecheck/target ESLint/py_compile/scoped diff check 通过。仍待裁定 Mutica daemon ID 可写与 AgentFlow executor 归属 owner-only 的语义，以及完整 ACL/副作用矩阵；项目 CLI formal parity 仍 0/10。详见 [Project CLI 签核记录](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md)。

**2026-11-29 T09 本机目录执行器更新增量**：项目详情编辑器此前会发送新 `executor_id`，但 API 忽略该字段、CLI 没有对应参数。新增用例先 RED，随后 API 支持切换到项目拥有者的在线任务执行器并验证本机目录能力；跨用户执行器返回 404，同项目重复绑定返回 409。执行器切换会取消关联 queued remote run 并记录原因。CLI 增加 `--executor-id` 并透传，UI 已有选择器无需另建交互。最终 disposable MySQL `tests.test_project_resources` **29/29**，CLI project family **9/9**；`py_compile` 与 scoped diff check 通过。Mutica daemon ID 与 AgentFlow owner-bound executor 仍需明确记为有意差异或完成双边语义签核；完整 ACL/错误矩阵及其他生命周期副作用待验，project CLI formal parity 仍 **0/10**。浏览器截图 QA 仍受当前缺少 Browser 插件与 Chromium 可执行文件限制。详见 [Project CLI 签核记录](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md)。

**2026-11-29 SCX-01 评论来源快照增量**：固定 Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 的源码/测试定义锚点边界、创建时 digest 重验、同事务创建和附件对象补偿；本机无 `go`，Mutica Go 测试未执行。AgentFlow 已新增预览/创建 API、迁移 180 和不可变快照表；创建时重验 token 并在同一 MySQL 事务写入子任务与快照，过期 token 不留任何行。带附件的来源任务目前显式拒绝创建。任务详情可查看冻结快照和当前可见来源上的变化，评论列表可发起预览并手动创建。MySQL 定向测试 **7/7**、迁移纪律 **9/9**、任务协作回归 **63/63**、前端 `task-detail-actions.test.tsx` **24/24**、typecheck 通过。附件克隆/补偿、Agent quick-create、请求者限定失败重试、来源删除完整状态与清理 sweeper 仍缺；SCX-01 保持 partial，逐叶账维持 **68 partial / 12 unassessed / 0 formal pass**。

**2026-11-29 SCX-01 task attachment follow-up**：按 Mutica 的独立对象语义补齐 task attachment 克隆，不再对带任务附件的来源返回 409。子任务获得新 attachment ID 和 task-scoped 文件副本；不可变快照保留原 attachment ID 与预览 digest 的对应关系。源任务删除后，子任务 detail 显示 source task 已删除，子任务副本仍可下载。若事务失败，只在数据库确认目标路径没有 attachment row 时删除副本和空 task 目录；查询归属不确定则保留文件，避免误删已提交对象。用例先分别捕获旧版 409 和快照 digest 被改写的问题；后端 `tests.test_comment_source_context` **9/9**、`tests.test_task_attachments` **6/6** 和前端 `task-detail-actions.test.tsx` **24/24** 通过，typecheck、`py_compile` 与 scoped `git diff --check` 通过。弹窗现在展示将复制的附件并允许提交。迁移纪律、`tests.test_collab` 和全量套件未重跑。评论附件、Agent quick-create、原请求人限定失败重试、来源删除状态的浏览器验收和过期快照/孤儿对象 sweeper 仍未完成；SCX-01 仍 partial，T09 台账仍为 **68 partial / 12 unassessed / 0 formal pass**。

**2026-11-29 SCX-01 Agent tool bridge 与同调用幂等增量**：Agent 对话和任务执行工具新增 `get_comment_source_context` / `create_subtask_from_comment`，经现有项目读写能力门禁和任务来源路由 ACL 执行；预览超过 16 KiB 时 fail closed。迁移 183 为来源上下文记录增加唯一 `request_key` 和 `request_digest`；聊天消息 ID 与远端 WorkItemRun ID 分别界定调用范围，同键同 payload 回放现有 child，同键不同 payload 返回 409，并发唯一键冲突回查已提交 child。定向结果：`tests.test_public_agent_chat_tools` **40/40**、`tests.test_comment_source_context` **13/13**、`tests.test_migrations_discipline` **10/10**；前端 `task-detail-actions.test.tsx` **28/28**，另有确定性 API fixture 的 Chromium 页面状态检查。该实现走 AgentFlow 现有 tool bridge，不是 Mutica runtime-daemon quick-create 独立队列；显式新 WorkItemRun 仍可能重复创建 child，跨 run recovery fence 尚缺。真实后端离线/在线完整流程、快照/孤儿对象 sweeper、并发删除与撤权下载矩阵及架构差异签核仍未完成，SCX-01 保持 partial。台账计数仍为 **68 partial / 12 unassessed / 0 formal pass**。

**2026-11-29 SCX-01 真实后端浏览器验收增量**：新增 `SOURCE_CONTEXT_UI_ONLY=1` 专项，使用 disposable MySQL、真实 FastAPI 与浏览器 API，不 mock route。offline 和 online 独立流程均登录 Alice，通过任务详情 UI 上传来源任务附件、上传并绑定评论附件、发评论、打开预览并创建来源子任务；随后真实删除来源任务、刷新 child 详情，确认显示“来源已删除”、来源标题无跳转入口、冻结说明/评论仍可见，并从 child 自有 URL 下载两个附件副本（HTTP 200 且字节完全一致）。两种模式均 `passed=true`、`errors=[]`，各通过 5 个检查点；截图 `/tmp/agentflow-source-context-offline.png`、`/tmp/agentflow-source-context-online.png`。这关闭了 SCX 浏览器来源删除/附件克隆链路缺口，但不覆盖 Agent runtime 执行、跨新 WorkItemRun 的恢复去重、到期 sweeper、并发删除/撤权下载、Mutica 独立 daemon quick-create 队列的语义裁定或 T19 同版总验；SCX-01 仍 partial。


**2026-11-29 SCX-01 跨运行重试幂等增量**：disposable MySQL 红测证明同一父任务首次运行创建来源子任务后失败，显式 retry 产生新 WorkItemRun 并再创建一个 child；新增 migration 184 `action_scope_id`，让 retry 链共享根运行的幂等作用域。修复后回归重试返回同一个 child；连续 retry 保持 root scope，migration 可幂等重复应用，内部 scope 不序列化给 API。四个来源/协作/迁移模块 **130/130**，运行身份模块 **17/17**；随后将 migration 用例强化为旧表升级并复跑迁移纪律 **11/11**。这关闭 AgentFlow task-run/tool bridge 的跨 retry 重复创建缺口；SCX-01 仍缺到期 sweeper、附件并发删除/撤权下载矩阵、Mutica daemon queue 架构差异签核和 T19 同版本终验。


**2026-11-29 SCX-01 可恢复附件清理增量**：Migration 185 建立无外键的克隆对象清理意图；请求先独立持久化 intent，再写文件；TaskAttachment、冻结快照和消费 intent 同一 MySQL 事务提交。事务失败后即时清理，unlink 失败保留到 worker；worker 60 秒启动、每批 50、1 小时 settle、5 分钟 lease/backoff，恢复 `.upload` 和 crash-left `.part`，并按 exact task path/symlink 校验；已有附件 DB 引用时不会删除文件。成功快照绑定子任务并保留到子任务删除，因为 AgentFlow 没有 Mutica 的 pending quick-create capture，30 天清理差异待签核。`tests.test_comment_source_context + tests.test_migrations_discipline` **29/29**，migration 185 后离线/在线真实后端 Chromium 各 5 checks 且 `passed=true`、`errors=[]`。SCX-01 仍待附件撤权/并发删除矩阵、snapshot retention/daemon queue 差异签核及 T19 同版总验。

**2026-11-29 ANALYTICS-01 web client implementation increment (historical count snapshot)**：新增部署级 `POSTHOG_API_KEY` / host / environment / disable 配置；默认无 key 时不初始化 SDK，公开配置只返回客户端项目 key 且拒绝非 HTTP(S) host。Web 接入 `posthog-js`，关闭 pageview/autocapture/heatmap/dead-click/session-recording/survey；登录识别 user id/email/name，账号退出/切换 reset；允许事件限制为 Mutica 源码确认的 `client_unresponsive` 与 desktop-only `client_crash`，异常先 scrub 再按 tab session 去重，React error boundary 与 long-task watchdog 已接入。后端 public config 定向 **2/2**、前端 analytics **3/3**、typecheck、scoped ESLint、Python compile、diff check 通过。真实 PostHog 送达、浏览器网络零请求、完整 auth 浏览器矩阵和 T19 未验；AgentFlow 当前无 desktop crash producer，故仅从 `unassessed` 移为 `partial evidence`。该记录当时台账计数为 **71 partial evidence / 9 unassessed / 0 formal pass**；后续 ONB-01 与 FEEDBACK-01 状态更新已取代该快照。当前状态只看 [T09 当前进度](DELIVERY-STATUS.md)与逐叶台账。详见 [ANALYTICS-01 证据](mutica-functional-parity/evidence/ANALYTICS-01-2026-11-29.md)。

**2026-11-29 T09 有限签核规则 (historical count snapshot)**：将叶项签核与 T19 同版本整体验收分开，避免“每项都等 T19、T19 又等每项”形成循环。固定叶项合同审查一次，已有覆盖直接引用；未满足条件一次性列入后续批次，只有合同或实现变化、回归或安全故障才重开。按此规则，`ANALYTICS-01` 停止本轮增测并保留 partial；`FEEDBACK-01` 的当前实现与既有 MySQL 11/11、前端 2/2、离线/在线真实浏览器证据核对后签为 `verified aligned`，仍参加 T19。该条记录当时计数为 **70 partial evidence / 9 unassessed / 1 verified aligned**；后续 ONB-01 更新已取代该快照。当前总数只看 [DELIVERY-STATUS](DELIVERY-STATUS.md) 与 [T09 台账](mutica-functional-parity/evidence/T09-LEAF-ACCEPTANCE-LEDGER-SEED-2026-11-29.md)。总目标和 T09 仍未完成。见 [执行记录](mutica-functional-parity/TASK.md)。


**2026-11-29 ONB-01 有限批次增量**：新增用户级问卷草稿与完成时间 MySQL 字段、更新及幂等完成 API；升级迁移只让既有账号跳过引导，不会把后续新账号误标已完成。定向 API 2/2、迁移新增用例 1/1 与既有迁移纪律 13/13 通过。当前 ONB-01 仅为 `partial evidence`：向导 UI、工作区/运行时分支、Mika 私有首会话及浏览器端到端仍缺，剩余条件见 [ONB-01 证据](mutica-functional-parity/evidence/ONB-01-2026-11-29.md)。80 项台账现为 **71 partial evidence / 8 unassessed / 1 verified aligned**；此批停止，不为刷新进度重复测试，T09/T19 仍未完成。


**2026-11-29 ONB-01 新账号界面增量**：新用户在登录后进入服务端状态驱动的引导页，可保存问卷草稿、创建/加入工作区并走明确的运行时跳过出口；已有账号沿原工作台。前端定向 2/2、typecheck、指定文件 ESLint 通过。运行时连接及 Mika 私有首会话仍未实现，ONB-01 保持 partial。新增 `scripts/check_mutica_acceptance_ledger.py` 只核对 80 项 ID 唯一性、状态计数及当前 TASK 摘要，不重跑产品测试；当前输出 71/8/1。


**2026-11-29 ONB-01 Mika 身份底座**：对照 Mutica 源码确认首会话欢迎语无需启动 Agent run，Mika 的工作区内置身份不能依赖可修改名称。新增 `Agent.system_key`、工作区唯一索引及 migration 190；MySQL 迁移纪律 15/15 通过。仍缺内置 Agent/私有会话的幂等创建、隐藏启动上下文、跨工作区聊天权限围栏、前端首会话和浏览器验收，不能把此结构变更当作 ONB-01 完成。


**2026-11-29 ONB-01 首会话与浏览器增量**：干净部署旧账号一次性导入 MySQL 并跳过引导；新账号保持待引导。工作区唯一 Mika 与成员私有会话、隐藏上下文和可见欢迎语由 API 同事务创建，不入队；聊天入口与队列 worker 对 Mika 复核工作区成员资格。MySQL 验证重复打开、双成员并发、跨工作区及撤权，聊天队列相关 34/34；前端 3/3、typecheck；隔离 MySQL+Uvicorn/Vite/Chromium 的离线/在线向导跳过流程各 4 检查点、`errors=[]`。ONB-01 仍 partial：真实运行时 Mika 首轮、邀请分支、撤权/离线竞态和 T19 未完成。证据见 [ONB-01](mutica-functional-parity/evidence/ONB-01-2026-11-29.md)。


**2026-11-29 ONB-01 本机 CLI 首轮与精确绑定**：本机 DSh CLI fixture 完成 Mika 第二成员私有会话的首条真实消息，prompt 包含隐藏引导上下文；领取前撤销成员资格后 run 失败且不执行。发现“远程注册表运行时在线却由服务器本机 CLI 代跑”风险后，加 `chat_execution_ready` 的同机 daemon machine ID 检查，并让 Mika 只按精确 runtime ID 离线等待；远程机器的 Mika 绑定返回 409。MySQL 两项定向 2/2，前端引导 3/3 与 typecheck。ONB-01 仍 partial：远程聊天协议/差异裁定、真实 CLI 浏览器首轮、运行中竞态、邀请分支和 T19 未完成。

**2026-11-30 CHAT-03 会话 Agent 归属签核**：隔离离线 Chromium 5/5 验证已有会话历史、变更并持久化默认 Agent、在同一 conversation ID 下由新 Agent 接收下一条消息、MySQL/API 历史及消息 Agent 归属读回、刷新后选择保持；`errors=[]`。该证据与 `CORE-PRIMARY-01` 的持久 ChatRun Agent 归属及 `ConversationCenter` 组件证据合并后，将 T09 `CHAT-03` 由 partial 签为 verified aligned。真实跨 Agent 事实回忆仍属于 A3，原失败 canary 不重跑；这不关闭 A3、T09 其余叶项或 T19。当时台账为 **70 partial / 7 unassessed / 3 verified aligned**；后续 CHAT-SUGGEST-01 签核更新见本文末条。详见 [CHAT-03 浏览器验收](mutica-functional-parity/evidence/CHAT-03-HANDOFF-BROWSER-01-2026-11-30.md)。

**2026-11-30 CHAT-PIN-01 源合同复核**：直接复核固定 Mutica SHA 的 pin route/handler/query/migrations/UI 后，发现 Mutica pin 以 workspace+user 为键、最多 5 项、按持久 position 追加排序，并在 workspace 删除时清理；当前 AgentFlow 是全 workspace 用户级、无上限/position，目录顺序也不等于 pin 顺序。既有 MySQL/UI/offline-online browser 证据证明当前行为，但不证明 parity，因此 CHAT-PIN-01 保持 partial。已更新候选验收合同与 CROSSWALK；迁移 154 旧行未记录 workspace provenance，工作区映射策略需先选。详见 [CHAT-PIN-01 source reconciliation](mutica-functional-parity/evidence/CHAT-PIN-01-SOURCE-RECONCILIATION-2026-11-30.md)。

**2026-11-30 CHAT-SUGGEST-01 源合同复核（实现前快照）**：固定 Mutica SHA 的刷新路由把建议写回对应 assistant message 的 `quick_actions` 字段，并由历史消息接口回读；复核时 AgentFlow 只把结果放在 `ChatWindow` 组件 state，切换/刷新后丢失。既有 MySQL API 6/6、前端与离线/在线浏览器证据只证明生成、点击发送、门禁和不新增 Message/ChatRun，不证明历史恢复，因此当时叶项保持 partial。真实生产模型不是叶项要求，T19 同版终验另计。已记录持久化、回读、重生成替换及用户/会话隔离的最小验收合同。该差异随后由 migration 194 的持久化实现和叶项验收关闭，见本文末条及 [持久化验收](mutica-functional-parity/evidence/CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md)。

**2026-11-30 CHAT-QUEUE-READ-01 源合同复核（签核前快照）**：复核固定 Mutica 查询后发现 session/global pending 读取包含 `queued`、`dispatched`、`running`、`waiting_local_directory`、`deferred` 五种 in-flight 状态并有不同 head 顺序；AgentFlow 读取目前只查询 `queued/running`，离线/禁用运行时理由附在 queued head 上。既有 MySQL/API、前端及离线/在线浏览器证据未重跑，只证明当前两态契约；因此该叶项当时仍为 partial，待状态语义配对或明确记录有意差异。后续决定与复用证据见本条之后的签核记录。详见 [CHAT-QUEUE-READ-01 源码核对](mutica-functional-parity/evidence/CHAT-QUEUE-READ-01-SOURCE-RECONCILIATION-2026-11-30.md)。

**2026-11-30 CHAT-SUGGEST-01 持久化签核**：按固定 Mutica 合同，将已校验的快捷建议存于 assistant message 的 `quick_actions_json`（migration 194），由消息历史序列化读回；只在 fresh owner/workspace/Agent/latest-turn 复核后替换，provider 失败、stale turn、撤权和其他 owner 不会覆盖或读到建议。TDD RED→GREEN 后，MySQL **8/8**、migration discipline **16/16**、ChatWindow **25/25**、typecheck/build 通过；隔离 offline/online Chromium 均通过 reload/readback/pill/same-conversation send，`passed=true`、`errors=[]`。叶项现签为 `verified aligned`；该结论不关闭 T09、A–D 或 T19。台账更新为 **69 partial / 7 unassessed / 4 verified aligned**。详情见 [CHAT-SUGGEST-01 持久化验收](mutica-functional-parity/evidence/CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md)。


**2026-11-30 CHAT-QUEUE-READ-01 状态模型差异签核**：复用当前实现的 MySQL 31/31、前端 16/16 及 offline/online queue browser 既有证据，不重复测试。AgentFlow 有意将 Web pending 队列建模为 queued/running：离线 work 保持 queued 并带 wait reason，worker 原子 claim 后转 running；不持久化 Mutica 的 dispatched 中间态，也不采用 `deferred` 自动重试状态。Mutica `waiting_local_directory` 不由本叶项认领，相关本地目录浏览/绑定仍属 partial 的 DIR-01。本决定仅签队列读取状态投影，不认定 deferred retry、运行结果不明恢复或本地目录执行与 Mutica 等价；这些边界仍由各自叶项验收。`CHAT-QUEUE-READ-01` 因此记为 `verified intentional difference`，不代表 T09 或 T19 完成。80 项状态现为 **68 partial / 7 unassessed / 4 verified aligned / 1 verified intentional difference**。详见 [状态模型决定](mutica-functional-parity/evidence/CHAT-QUEUE-READ-01-STATUS-MODEL-DECISION-2026-11-30.md)。

**2026-11-30 CHAT-PIN-01 workspace pin 签核**：按固定 Mutica 合同将 pin identity 改为 workspace+user+Agent，migration 195 新建 ordered pin table；旧行按当前工作区成员关系回填，系统 Mika 限定绑定 workspace，超过上限时确定性选择最近五项并保留历史原表。API 与 ConversationCenter 现验证工作区隔离、五项限制、顺序稳定、切换后重载、当前 Agent 可见性、用户自行取消固定及 workspace/Agent 删除清理。定向 MySQL/API+迁移 **7/7**，ConversationCenter **11/11**，typecheck/build、Python compile 和 scoped diff check 通过。旧 global pin 的离线/在线浏览器记录未被当作新合同证据；T19 会在交付版本冻结后执行全量 browser gate。`CHAT-PIN-01` 现为 `verified aligned`；80 项台账为 **67 partial / 7 unassessed / 5 verified aligned / 1 verified intentional difference**。此签核不关闭 T09、A–D 或总目标。见 [CHAT-PIN-01 验收记录](mutica-functional-parity/evidence/CHAT-PIN-01-WORKSPACE-ORDER-2026-11-30.md)。

**2026-11-30 PLG-INSTALL-01 lifecycle 实现批次**：migration 196 与 workspace plugin installation list/preview/install/upgrade/configure/enable/disable/uninstall API/UI 已实现；安装和升级必须明确同意所选 immutable version 的 scopes，配置按 manifest 校验，secret 加密写入且不回显，旧安装授权回填为空集。TDD MySQL/API **5/5**、migration discipline **1/1**、组件 **6/6**、frontend typecheck/build 通过。`PLG-INSTALL-01` 从 `unassessed` 更新为 `partial evidence`：没有 plugin dispatcher，因此真实调用撤权、在途行为和 runtime rollback 未验；offline/online browser 与部署检查继续留在 T19。当前 80 项状态为 **68 partial evidence / 6 unassessed / 5 verified aligned / 1 verified intentional difference**。T09、A–D 与总交付目标仍未完成。详见 [PLG-INSTALL-01 acceptance evidence](mutica-functional-parity/evidence/PLG-INSTALL-01-LIFECYCLE-2026-11-30.md)。

**2026-11-30 PROJ-CLI-LEAD-CONTEXT-01 项目更新增量**：真实 CLI→Uvicorn→disposable MySQL 验证 `user:<id>` 负责人写入 API `member` 类型、显式 `--clear-lead` 和 CLI 更新描述后 `_project_context` 的新值回读；CLI fake-server **12/12**，live CLI 状态/日期/负责人 **3/3**。Mutica 的成员/Agent 名称 resolver 与 AgentFlow typed-ID 行为仍有差异；clear flag 是 AgentFlow 扩展。项目 CLI action formal signoff 仍 **0/10**，无 T09 叶项状态变更；80 项当前状态为 **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**。不重复十项 happy path。详见 [项目 CLI 负责人/上下文证据](evidence/PROJ-CLI-LEAD-CONTEXT-2026-11-30.md)。

**2026-11-30 PROJ-CLI-UPDATE-AUTH-AUDIT-01**：真实 CLI→Uvicorn→disposable MySQL 验证 public viewer 的项目更新返回 404 且项目状态、更新时间及审计记录均未变化；owner 显式提交同值标题会更新 `updated_at` 并新增 `project.update` 审计记录。CLI 空更新及冲突负责人标志均在网络请求前拒绝。CLI 定向 2/2、live MySQL 1/1。固定 Mutica `UpdateProject` 会广播 `project:updated`，AgentFlow 此接口当前仅写审计而没有同等 workspace event；保持为待处理差异。project CLI action 仍 **0/10**，T09 叶项和 80 项计数不变。详见 [项目更新权限/审计证据](evidence/PROJ-CLI-UPDATE-AUTH-AUDIT-2026-11-30.md)。
