# Multica 功能对标范围与源码核查

日期：2026-11-14。对标源：`/home/malizhi/ai/multica`。本次为静态源码核查，未启动或执行 Multica 集成测试。本文不表示全部能力已经迁移。

## 目标

对标完整业务行为：任务派发、状态流转、Agent 对话、实体关系、Agent 挂载能力，以及关联的权限、执行上下文、队列、恢复和结果回写。界面相似不构成功能完成。

继续保留 AgentFlow 已确定的差异：七个任务状态平铺展示、团队与小队统一、个人会话隔离、公开资源实时引用、场景输入与 END 输出、决策小模型按用途介入。不直接复制 Multica 的工作区权限或自定义状态体系覆盖这些要求。

## 已核实的机制

| 业务 | Multica 源码依据（相对其仓库） | 对 AgentFlow 的要求 |
| --- | --- | --- |
| 任务创建、改派、状态变化触发 | `server/internal/service/issue_trigger.go` 的 `WillEnqueueRun`；`server/internal/handler/issue_trigger.go` | 抽出统一触发规则；预览、单条和批量写入遵守同一规则；防重复、自触发循环 |
| 待办与受理门禁 | 上述触发规则检查 backlog、triage、终态、Agent 可运行性 | 按本项目七状态逐项定义是否派发、取消或保留运行；不能机械套用状态名称 |
| 持久队列与领取 | `server/internal/service/task.go` 的入队、Claim、Finalize、Requeue 路径 | 明确排队、领取、运行、终结及领取失败恢复；应用重启不丢任务；运行记录与任务状态独立 |
| 团队派发 | `server/internal/handler/squad.go` 的 `enqueueSquadLeaderTask`、成员状态及自触发检查 | 团队领导者接收规约和成员上下文；派发子任务、评论唤醒、结果汇总需要形成完整链路 |
| 项目上下文 | `server/internal/handler/project_resource.go` 的 `resolveClaimProjectContext` | 项目信息、仓库和资料实际进入执行上下文；读取失败不能静默变成错误项目的上下文 |
| 项目对话归属 | `server/internal/handler/chat_project_context_test.go` 验证服务端保存、列表返回和跨工作区拒绝 | 项目对话须持久保存项目归属，同时满足本项目用户隔离规则 |
| 技能装载 | `server/internal/service/task.go` 的 `LoadAgentSkills`、技能引用和包构建；`task_agent_skills_test.go` | 技能目录、文件及启停状态进入真实执行；文件读取失败不能伪装为无技能 |
| MCP 与应用连接 | `server/internal/service/task.go` 的每次任务 MCP overlay；`server/internal/handler/mcp_overlay.go` | 每次运行按调用者授权构造可用连接；凭据不随公开 Agent 资源泄露 |
| Agent 配置与权限 | `server/internal/handler/agent.go` 的 AgentResponse、运行时绑定、调用许可、环境变量脱敏 | 展示、修改、调用许可分别处理；运行时未绑定与离线区分；环境变量使用专用受控接口 |
| 运行时技能开关 | `server/internal/handler/agent_runtime_skills.go` | 区分平台挂载技能和运行时自带技能；设置必须影响执行载荷 |

## 需要纠正的推断

公开 Agent 可见、允许调用、根据自然语言自动选择 Agent 是三件事。已读的 Multica 任务触发代码证明了“指定负责人后自动入队执行”，不能据此宣称“任意输入都能自动发现并选择公开 Agent”。后者须继续追踪系统 Agent、工具目录、提示词及调用路径，并在 AgentFlow 独立验收。

项目不用预先挂载 Agent 列表。任务可指派 Agent 或团队；对话可显式选择 Agent；自然语言自动选择须有授权候选筛选和明确派发结果。项目可选默认执行偏好，不能成为执行前置条件。

## 功能交付清单

1. 任务：创建、受理、指派、改派、七状态转换、父子任务、评论及提及、批量操作、历史、运行日志、取消和重试。逐项标明哪些操作触发运行及其去重键。
2. 团队：拥有者、人类成员、Agent 成员、领导者、规约；领导者派发、成员承接、评论回传、子任务完成后的汇总与唤醒；限制递归派发及重复触发。
3. 对话：服务端会话、个人隔离、项目上下文、即时入队、生命周期与执行过程实时事件、停止、失败重试、历史恢复、归档只读和运行时离线等待。
4. Agent：提示词和规约、模型与运行时、并发和额度、调用许可；技能文件、工具、MCP、应用连接、环境变量、工作目录、资料和记忆均核实“配置→运行载荷→真实使用”的完整链路。
5. 项目资源：仓库、本地目录、资料和记忆空间的授权、上下文装配、版本及撤权；项目不必绑定工作流或固定 Agent。
6. 场景：发现、调用许可、输入校验、节点执行、独立运行记录、END 返回、失败恢复；用户提及、Agent 工具调用和自动化触发分别留来源。
7. 自动化：触发器、执行身份、负责人、入队、并发策略、幂等、超时、重试和运行记录；持久后台调度承担可靠执行。
8. 权限：每个入口核对发起人、资源拥有者、实际执行者、凭据来源与费用承担者；公开不扩大工具权限；退出团队或来源撤权后重新鉴权。
9. 决策模型：在授权候选和用途边界内参与选择；明确输入、输出、置信度、升级、回退与审计，不替代权限判定。

## 当前差距与后续核查

### 对话实时交互口径（2026-11-15 源码核查）

Multica Web 对话不是把模型 token 逐字节推给浏览器的 LLM token stream。其实时协议通过 WebSocket 发布 `chat:message`（用户消息落库后）与 `chat:done`（Agent 回复持久化后），并依赖任务生命周期事件呈现运行中状态及执行进展；前端用这些事件更新缓存并补查完整历史。因此对齐目标是“发送后立即入队 + 运行中可见 + 完成/失败/取消事件和消息可恢复”，不能用拆分最终文本的伪流式代替，也不能把“未实现 token stream”单独当作 Mutica 功能缺失。

AgentFlow 的三个网页聊天入口现已走持久队列并立即返回：用户消息、回复占位、执行通道和 `ChatRun(queued)` 在同一事务保存，worker 按会话顺序消费，回复/失败/停止更新原消息，离线 CLI 队列复用相同 worker。新增 owner-scoped SSE 生命周期账本/订阅，事件携带消息 ID 和状态、不携带正文；前端收到后立即读取鉴权后的消息历史，仍保留轮询作断线对账。浏览器 `Last-Event-ID` 可续传，首次订阅从当前游标开始。这个实现对齐生命周期刷新语义，但传输方式是 SSE，尚未复刻 Mutica WebSocket，也未提供 token 流或逐工具进度事件；直接调用旧 API 且未声明 `async` 的兼容路径仍为同步。聊天/队列/事件/迁移专项此前 44 项通过；当前全后端 979 项通过（DeprecationWarning 设为错误），前端全量 39 文件、328 项通过，TypeScript 通过。真实 DSh 与 Codex 全链 HTTP/worker 验收各 11 项成功；后端全量测试仍打印测试隔离库缺少 `metrics_raw` 时已忽略的 tracer 输出。

AgentFlow 已存在 `collab_service.queue_auto_dispatch`、`execute_queued_task_run` 和团队动作处理，不能笼统宣称“没有自动派发”；但函数存在也不能证明已与 Multica 行为对齐。须继续核实路由触发覆盖、重启恢复、运行时消费、技能及 MCP 注入和任务结果闭环。

下一轮逐项对照双方入口、服务、数据表、执行端和测试，输出“已对齐／部分实现／缺失／本项目有意不同”及证据。尚未逐项核实的项目保持未验收，不以字段、按钮或测试文件名替代运行证据。

验收以完整场景为单位：输入需求→建立或更新任务→确定执行者→入队领取→装配授权上下文与挂载能力→执行→评论/产物回写→任务推进→取消或重试恢复。必须包含多人同时使用、跨用户访问拒绝、运行时离线和进程重启。

## 本地 CLI 最新验收（2026-11-15）

- Ollama 是可选的本地模型服务；它不等同于 Agent 运行时。本项目可直接用本机 DSH 或 Codex CLI，不需要 Ollama。
- 修正旧 Agent provider 错配：`runtime=dsh/hermes/codex` 是执行目标，现会强制使用对应本机 CLI；即使旧记录仍存 `model_provider=ollama/deepseek`，聊天也不会静默转发到该 provider。读取时回显有效通道，编辑旧 Agent 时归一为 `cli`。非 CLI runtime 仍按其 provider 配置运行。
- Codex CLI 已支持 AgentFlow `cli` provider。隔离策略为忽略用户配置、ephemeral、只读沙箱、每轮临时空工作目录；本机登录凭据留在本机。平台授权工具仍由 AgentFlow 按发起用户权限执行，不借 Codex 身份提权。
- DSh `headless` 本身是编码 Agent profile；其工作区默认为子进程 `process.cwd()`。当前 AgentFlow 服务的 WorkingDirectory 是仓库 `backend/`，不是调用者项目；默认 DSh permission mode 是 workspace-write + ask（可由部署环境覆写）。因此本机 DSh provider 冒烟和普通对话验收不能证明项目代码执行权限已正确隔离。真正的项目编码仍需任务级工作区、发起人 ACL、隔离执行和可审查的文件变更回传。
- 工作区 Agent 配置表单代码现由 `/api/agent-runtime-options` 合并 daemon 注册项与平台宿主机可直接调用的 DSh / Codex / Hermes CLI；本机 CLI 标注为「本机 CLI」，不要求 Ollama，也不要求先注册 daemon。探测不执行 CLI、不向浏览器暴露二进制路径；模型目录仍按运行时实际上报情况展示。本机 CLI 使用运行 AgentFlow 服务进程的操作系统账号和登录态；页面明确显示“登录态未检测”，避免把可执行文件存在误报为凭据已验证。针对性后端运行时注册表 19 项通过，Agent 表单 8 项通过；Codex 宿主机 CLI 探测输出为 dsh/codex/hermes。当前 8000 后端仍是旧进程，该 UI/API 改动尚未部署生效。
- 源码复核发现现有 `RuntimeRegistry` 是发现/心跳登记，不是 Mutica 式执行 daemon：后端只有报告、列举和可见性端点，没有任务 claim、run lease 下发、执行事件/产物回传接口；Agent 只保存 CLI 名称，没有绑定特定 machine/runtime id。故服务端可直接调用平台宿主 CLI，但不能把 Agent 绑定到另一台机器上已登记的 CLI 并远程执行。项目仓库资源执行应先落到有身份的执行器协议，不能把 runtime 心跳误当可执行能力。
- 真实 Codex HTTP 验收现已覆盖 11 项：项目上下文、任务评论与项目记忆条目/文件检索、权限撤回、多用户对话隔离、任务队列/worker/结果评论、子任务终态后的父任务汇总、聊天工具按调用者权限创建项目、任务隐私和 Agent 撤权。最新报告 `/tmp/agentflow-real-acceptance.json`，现场 `/tmp/agentflow-acceptance-isxg4t84`。
- 尚未对齐 Mutica 的 Codex app-server：Codex 不能直接进入项目代码工作区，文件编辑、过程事件流及改动回写未实现。以上只证明 AgentFlow 的聊天/任务调用链能使用 Codex 和平台工具，不能视为编码运行时全量对齐。剩余实体、技能/MCP、自动化及生命周期仍按本文逐场景验收。

### 项目代码资源与任务工作区差距（2026-11-16 源码复核）

- Mutica `/home/malizhi/ai/multica/apps/docs/content/docs/project-resources.zh.mdx` 明确项目资源是持久实体，支持 Git 仓库与绑定 daemon 的本地目录；任务领取时将项目描述、仓库/ref 与资源装配给执行器。本地目录还区分原地串行和 Git worktree 并行，工作区保存任务分支及后续续跑结果。
- Mutica 的执行证据位于 `server/internal/daemon/daemon.go`（项目仓库合并、资源装配、worktree 锁/创建/收尾）及 `server/pkg/agent/codex.go`（`codex app-server --listen stdio://`、`thread/start|resume`、`turn/start`、事件处理与中断），不是单次 `codex exec` 文本调用。
- AgentFlow 当前已新增项目级 `github_repo` 资源实体、所有者管理 CRUD、项目详情读取和“代码资源”分区；资源地址/ref 经服务端校验并进入有权项目的执行上下文。暂不支持本地目录，也没有执行器绑定或工作区复用。`models/collab.py` 的任务 run 仍没有工作目录/分支/产物字段；`services/collab_service.py::execute_queued_task_run` 经 `ChatService` 运行，`services/cli_provider.py` 的 Codex 仍使用每轮临时空目录和只读沙箱。因此这些改动只打通资源登记与上下文前置，不证明仓库 checkout、文件修改、分支续跑或 diff 回传。
- 对齐不能只给 `codex exec` 增加 cwd：需要先有项目仓库/本地目录资源实体及权限、执行器归属与可达性、隔离工作区生命周期、任务/对话续跑身份、事件及取消、文件改动/分支结果回传，再对 DSh/Codex 分别做真实端到端验收。本机裸路径不能由普通用户任意提交后让服务端直接执行，必须由执行机器明确注册并再次校验授权。
- 本机还存在 `/home/malizhi/ai/dsh-multica-runtime`，但它是面向 Mutica 的 DSh Cordis runtime 插件，不是通用 AgentFlow worker：协议由 Mutica daemon 下发 `execute` 命令、MCP/会话参数和任务 cwd，插件回传文本/思考/工具/usage/result 事件，并仅透传 Mutica 签发的 `mat_` 任务 token。它可作为 DSh 事件与取消能力的参考，不能直接接 AgentFlow 的心跳注册表；需另建 AgentFlow 身份、任务权限和短时凭证适配层。
- 下一阶段仍是安全执行主线：先实现受信任执行器与项目/任务工作区映射，再接入隔离 worktree、任务/对话续跑身份、事件及取消、文件改动/分支结果回传。实现前后续验收逐场景对照 Mutica，不以文本聊天、资源 URL 或字段存在替代代码 Agent 对齐。

### 本机执行器身份接入（2026-11-16）

- 运行时页现可为本机创建独立执行器身份。凭据只在创建/轮换响应里返回一次，数据库只保存 SHA-256 摘要；执行器上报以凭据绑定的机器 ID/名称作为身份，忽略客户端伪造的 machine ID。撤销或轮换后旧 token 立即失效，已撤销执行器的运行时显示离线。旧共享 `AF_DAEMON_TOKEN` 上报兼容保留，但注册行没有 executor 身份，不能证明任务执行身份。
- `scripts/runtime-daemon.py` 可用 `AF_EXECUTOR_ID` / `AF_EXECUTOR_TOKEN` 上报到 `/api/executor/report`。目前 daemon 仍只负责发现 CLI、模型列表与心跳；界面明确说明任务远程执行尚未启用，不能将运行时发现当成任务派发完成。Agent 绑定、原子 claim/lease、事件回传、取消和 DSh/Codex 工作区执行仍待后续阶段。
- 验证证据：后端全量 1024 项通过（`DeprecationWarning` 作为错误）；前端全量 41 个测试文件 / 337 项通过；`npm run typecheck`、`npm run build` 和 `git diff --check` 通过。临时 SQLite + Vite + Playwright 浏览器验收覆盖注册、一次性启动命令、凭据轮换、撤销和页面提示，桌面视口 1440×960，控制台无应用错误；截图 `/tmp/agentflow-browser-runtime-executor.png`。还未做真实第二台机器的凭据上报验收。
- 远端任务协议已继续接入一部分：迁移 074 为 Agent 增加具体运行时记录绑定字段，为租约保存 executor、过期时间、run token 摘要与 fencing 序号；执行器 API 可按调用者当前权限领取一条绑定 Agent 的排队 run、续租、收到取消请求并确认停止。Web 本地 worker 会跳过绑定 Agent，避免双跑；租约过期后旧 run 记失败，后续 queued run 才可获取该 task/Agent 槽位。专项回归 39 项及最新后端全量 **1033 项**通过。Agent 绑定表单仍隐藏，daemon 还没轮询 claim，也没有完成/结果事件端点，故远端任务执行仍不可用，`task_execution_ready` 保持 false。

### 双 CLI 当前机器冒烟（2026-11-15）

- 本机 Node、DSH headless 脚本、Codex CLI 均存在；Codex CLI 服务账号路径可执行且登录有效。通过 AgentFlow `CliProvider` 分别发出无敏感内容的单词回复提示，两者都实际返回 `READY`。这是 CLI 本地调用链验证，不意味着推理模型本身完全离线；DSH profile 的上游提供商仍由本机 DSH 配置决定。
- 2026-11-16 provider 错配修复后重跑 `scripts/e2e/run_functional_acceptance.py`：`ACCEPTANCE_RUNTIME=dsh` 和 `codex` 各自通过 14 项真实 HTTP + 隔离 SQLite + worker 检查，包含项目/记忆上下文、场景 run 与隔离、离线撤权、用户会话隔离、任务派发与团队领导者回路、子任务汇总、调用者权限创建项目。临时验收服务退出；既有生产端口 8000 进程仍在运行，未重启。该验收不覆盖 Git checkout/worktree、Codex app-server 续跑或代码 diff 回传。
- 判定边界：Agent 执行可直接选 DSH/Codex CLI，无须安装 Ollama。决策小模型按 `.specs/small-model-decisions/REQUIREMENT.md` 使用低延迟 OpenAI-compatible HTTP 接口（可由本机 llama.cpp/LM Studio 或云端提供）；DSH/Codex CLI 的完整 Agent 运行时不能冒充这个 ≤300ms 的分类接口。
- 路由小模型低置信时会调用同域/用户级显式绑定且健康的 cloud route 模型升级选择；没有合格云模型或升级失败时回到最低负载，并在路由响应、计数和审计中区分升级与回退。真实 HTTP 验收覆盖本地低置信 → 云端改选 → 无效输出回退。
- 本次真实 DSh 与 Codex 全链验收各通过 12 项：除项目上下文、授权任务/评论、记忆空间与文件实时撤权、多用户会话、任务 worker/父任务汇总和调用者身份工具等链路外，还真实调用场景节点，验证挂载记忆按调用者读取、持久 run ID 返回、运行记录对其他调用者隐藏。两次都用隔离数据库和真实 CLI，不使用 Ollama。Codex 报告 `/tmp/agentflow-real-acceptance.json`，现场 `/tmp/agentflow-acceptance-7b6g13oe`；DSh 通过结果来自独立命令输出（现场 `/tmp/agentflow-acceptance-pdfypik8` 在成功后由 harness 清理）。
- `simple_task` 绑定现已进入真实对话链：仅服务端固定前缀白名单中的单句润色/改写/中英互译可尝试小模型；文本长度、句数和 JSON 输出均由服务端校验。未绑定/不健康时不调用，校验或推理失败回到 Agent 当前配置的运行时（例如本机 DSh/Codex），白名单回退不开放工作区工具。每次尝试写脱敏审计，并在消息元信息显示小模型使用或回退状态。小模型仍是可选 OpenAI-compatible endpoint；无需 Ollama，Agent 正常运行也可直接使用本机 CLI。
- 当时 `simple_task` 仅覆盖单句加工；微调训练和模型评测也尚未实现，决策模型全功能未完成。
- 本批最终验证：后端全量 **994 项**通过（DeprecationWarning 作为错误），前端 **41 文件 / 334 项**通过，TypeScript 检查、生产构建、`compileall` 与 `git diff --check` 均通过。真实 DSh/Codex 执行链已有既有隔离验收，但本批单句小模型 HTTP 响应使用 MockTransport 验证；未新增真实模型质量或延迟结论。
- 当前完整回归：后端 **979 项**通过（DeprecationWarning 作为错误），前端 **39 文件、328 项**通过，TypeScript 通过。后端日志仍有测试隔离库缺少 `metrics_raw` 时的已忽略 tracer 提示；未宣称全域零 warning。决策路由升级另有真实登录/数据库/API + loopback 服务验收，覆盖低置信云端升级与回退；测试服务确定性响应不代表真实模型准确率/校准评测完成。
- Gateway HTTP 验收新增调用者隔离、公开/私有 Agent 候选边界、模型选择和畸形输出回退；Bob 的调用不使用 Alice 的模型，也没有请求 Alice 配置的推理 endpoint。使用确定性 loopback endpoint，证明 API 接线与隔离，不代表真实模型准确率。
- 加入 Gateway 验收后，后端全量复跑 **1145 项通过**（DeprecationWarning 作为错误）；其后定位并清理共享 API 测试夹具的 SQLite 资源 warning，最终验收见下文。

### 场景节点执行链复用（2026-11-16）

- 场景执行器此前直接调用 `get_provider(...).chat(...)`，绕过聊天服务，因此场景节点拿不到按调用者授权的工具，也没有走 Agent 的挂载技能和记忆上下文。
- 现改为通过 `ChatService` 以 `channel_type=scene` 执行每个节点；节点按当前调用用户实时装配挂载上下文和工具权限。内部节点对话不进入普通对话列表。同步场景遇到离线执行器会提示重试；场景级排队/恢复和独立运行记录仍未实现。
- 场景定义与运行记录现分开：每次手动/API 或 Agent 工具调用都创建 caller-scoped `SceneRun`，保存 YAML 快照、输入、逐节点输出、最终输出、触发来源、状态与错误；场景运行历史按调用者分页读取，公开场景调用者之间不能互看运行数据。场景列表支持展开查看记录。
- 执行上下文回归验证场景节点可读到 Agent 挂载的项目记忆、只取得调用者授权的工具，且内部会话不显示在普通列表；HTTP 调用返回持久 run ID，失败也保留运行记录。当前账本覆盖同步执行；离线节点的场景级排队/恢复仍未实现。全后端 **985 项**通过；前端 **40 文件、330 项**通过，TypeScript 与生产构建通过。`metrics_raw` 缺表 tracer 信息是测试夹具已知输出。
- 2026-11-16 真实 CLI 复验：DSh 和 Codex 各自通过新增的 12 项隔离 HTTP/worker 链路，包括真实场景节点读取调用者可见挂载记忆、run ID/history 持久化及跨用户历史隔离；Codex JSON 报告 `/tmp/agentflow-real-acceptance.json`，DSh 结果由终态命令输出确认。两次验收服务均使用临时 SQLite 与临时服务。

#### 中断恢复补充（2026-11-16）

- 场景运行现写入 `SceneNodeRun` 唯一键 `(scene_run_id, node_name)`，调用模型前先持久化节点、会话和消息 ID；崩溃恢复先检查原消息，已完成回复直接填回节点输出，不新建重复对话或重跑该节点。场景 run 使用带心跳的租约，租约过期的 `running` run 会被重新领取；旧版无租约的运行记录也可恢复。
- 隔离 MySQL 验收覆盖过期运行租约恢复、模型回复已落库但场景节点输出尚未提交时的恢复去重，以及完整场景执行和迁移，41 项通过。当前恢复保证数据库节点/消息身份去重；若进程在模型端完成请求、但回复尚未提交到数据库时被强制终止，模型请求可能再次发出。外部模型端不支持与 MySQL 共同事务，因此该窗口不是 exactly-once。
- 这一补充并不代表完整 Mutica parity；真实 DSh/Codex 场景调用及所有其他功能的全量 MySQL 验收仍须完成。此前本节记录的隔离 SQLite 验收是历史记录，不是当前的 MySQL 迁移验收证据。

### 任务执行日志运行中可见（2026-11-16）

- 修复任务 run 的会话关联时机：worker 在调用 Agent 前创建/复用任务专属会话并先提交到 `WorkItemRun.conversation_id`。运行中消息与逐次持久化的工具调用现在可由任务日志鉴权接口读取；会话仍属于实际发起人，任务可见性校验仍先于日志读取。
- 任务详情在存在 queued/running run 时每 2 秒静默刷新运行列表；展开中的运行同步刷新消息/工具调用。运行结束时自动展开刚完成的记录，避免它从“进行中”移入默认折叠的历史区后看不到结果。
- 回归先复现“模型开始调用时 run 尚无 conversation_id”，随后验证修复；后端子任务/任务派发专项 27 项通过，前端任务详情 7 项通过（含真实计时刷新），TypeScript 检查通过。本批仍是轮询，不是 Mutica 的 WebSocket/task progress 事件流；项目工作区执行未覆盖。

### 任务详情与场景保存浏览器验收（2026-11-16）

- 扩充隔离浏览器流程：从项目任务列表进入任务详情，验证项目归属、父任务、执行日志空态、七个独立状态选项和创建/打开子任务；并检查场景列表保存、移动端场景卡片可读性。使用临时数据库与临时 Vite/API 服务，不接触现有部署数据或重启 8000 服务。
- 浏览器复现了场景保存错误“引用不存在的 agent: 'scene-start'”。根因是序列化 YAML 时端点节点快照缺失，内部 sentinel ID 被当作 Agent 名写入 routes。修复 `topologyToYaml`：即使节点快照缺失，也按边的 endpoint ID 将 `scene-start` / `scene-end` 转成 `START` / `END`；新增回归测试先失败再通过。最新完整隔离浏览器验收覆盖任务详情与场景保存并通过，截图：`/tmp/agentflow-browser-task-detail.png`、`/tmp/agentflow-browser-scene-canvas.png`、`/tmp/agentflow-browser-scene-mobile.png`。
- 该浏览器流程只证明这些具体交互在隔离环境中通过，不代表 Mutica 全量功能已对齐；下一步仍须对照剩余实体/服务/执行端场景清单逐项验收。

### 任务讨论触发语义对照（2026-11-16）

- Mutica 的评论请求包含 `parent_id`，回复同一任务里的 Agent 评论时会按原作者、当前调用者权限及待运行状态决定是否续跑；触发计算集中在 `server/internal/handler/comment.go::computeCommentAgentTriggers`，并有线程父评论、@提及、团队领导者回路等路径。
- AgentFlow 已新增 `work_item_comments.parent_id` 及可重复迁移 `070_work_item_comment_threads`；任务详情可指定回复目标并显示引用关系。回复 Agent 评论时，在 Agent 仍可由当前用户调用且仍属于可运行团队的情况下，按调用者身份入队该 Agent；回复线程中的成员评论时，会沿 `parent_id` 找到线程根评论，并继续根评论显式触发的 Agent；显式 `agent_mentions` 优先。若任务已交还人类验收（`in_review`），有效的回复/提及会先记录 `in_review → in_progress` 状态事件，再排队运行，避免 worker 因任务状态而取消续跑。父评论必须属于同一任务，跨任务回复返回 404。后端回归覆盖队列、调用者归属、线程根 Agent、验收后重开执行和跨任务拒绝；前端回归覆盖 `parent_id` 的提交。
- 线程根评论的显式 Agent 归属、验收后续跑、团队领导者评论回路和评论触发预览已实现。评论预览与真实写入共用目标解析器，展示本次将唤醒的 Agent、任务是否从待验收恢复，以及运行时离线时的排队策略；预览只读，不创建评论或运行记录。对明确提及但不可调用或不在当前团队的 Agent，预览逐项标为 blocked；真实提交仍按原权限门禁拒绝，预览不会放宽权限。Agent 成员在团队任务中发表结果/资料引用时，每条评论持久唤醒一次团队领导者，领导者不自触发，当前调用人权限与团队成员关系需仍有效。评论队列策略后续已按 Mutica 更新：未领取的同任务同 Agent 评论输入可合并到一条 queued run；运行中的新输入单独排队，详见“Mutica 评论输入合并与续办”。顶层评论的负责人回落规则随后按 Mutica 补齐，见后续章节。
- 真实 CLI 验收脚本现将团队领导者回路纳入完整 HTTP + SQLite + worker 流程；隔离服务分别使用本机 DSh、Codex CLI 各 **14 项通过**，覆盖执行成员评论写回、结构化评论动作、领导者读取触发评论并完成、所有运行结束后任务才进入 `in_review`。DSh 实际输出曾使用 `{"action":"comment"}` 而非 `{"type":"comment"}`；服务端现归一化兼容该 CLI 别名，提示上下文也提供确切结构化动作示例。验收数据和服务均为临时目录，未触碰 8000 服务。
- 当时普通顶层评论不触发运行；该行为随后为满足用户要求的 Mutica 功能对齐而更新，现已对已受理且有可调用 Agent/团队负责人任务启用负责人回落。线程回复仍不会升级到无关负责人。
- 当前完整后端回归首次 986 项中出现 1 项间歇失败：在线 HTTP 停止后 `ChatRun` 仍为 running；随后该用例单测重复 10 次、前序聊天事件/归档/异步用例组合 19 项、以及完整后端回归 986 项均通过（警告按 `DeprecationWarning` 视为错误）。暂未确认间歇失败根因，不据复跑通过认定该竞态已排除。全量仍打印测试隔离库缺少 `metrics_raw` 的已忽略 tracer 日志。
- 随后查明测试夹具替换了 `database.SessionLocal`，但 `runtime_tracer` 持有早先导入的工厂，导致测试遥测访问默认数据库；缺表异常被 tracer 吞掉。新增真实数据库断言先失败，再让 `AuthHarness` 将 tracer 指向同一隔离库；新增回归通过，运行中不再打印缺表日志。此修复限于测试隔离，不改变产品 tracer。
- 最新后端全量 **987 项通过**（`python3 -W error::DeprecationWarning -m unittest discover -s tests -q`）；无 `metrics_raw` tracer 缺表日志。此前观察到的在线停止间歇失败在后续完整回归通过，但根因尚未被稳定复现，仍保留为待排查风险。

### 评论触发预览阻塞目标（2026-11-16）

- 对照 Mutica `PreviewCommentTriggers` 的 `blocked` 目标结果。AgentFlow 原先把不可调用或不在团队的明确提及目标作为 403 返回，前端只能显示“触发预览暂不可用”，用户看不到目标为何不会运行。
- 预览现会逐项返回 `{agent_id, status: blocked, reason: not_invocable_or_not_in_team}`，且不查询回显不可访问 Agent 的名称；评论真实写入仍沿用 403 门禁，权限与团队成员条件没有放宽。前端在评论框显示明确提示，不会将 blocked 目标误报为 queued。
- 新增测试先复现预览 403 和前端未显示阻塞目标，再实现。专项后端 **3 项**、任务详情评论预览 **2 项**通过；全后端 **1114 项**通过（`DeprecationWarning` 视为错误），前端 **41 文件 / 345 项**通过，`npm run typecheck`、`npm run build`、Python 编译与 `git diff --check` 通过。
- 这只补齐明确提及目标的阻塞预览；本节当时记录的缺口已由后续章节更新。剩余差异见评论触发矩阵最新记录。

### 项目代码执行器增量复核（2026-11-16）

本节更新并限定上面的 2026-11-15 CLI 结论：普通聊天仍走 `CliProvider` 的既有路径；下面描述的是新增的任务执行器代码路径，二者不能互相代替。

- 已核验 DSh headless 实际默认组合：`dsh --profile headless --dump-default-config` 显示继承 `@deepseek-ai/dsh-sandbox-local`、`@deepseek-ai/dsh-bash-sandbox` 和 `@deepseek-ai/dsh-fs-sandbox`；`sandbox-policy.workspaceRoot` 来自 `process.cwd()`，默认模式为 `workspace-write`。任务 runner 显式把 `DSH_PERMISSION_MODE` 固定为 `workspace-write`，拒绝 `danger-full-access` 覆盖；Codex runner 使用 `--sandbox workspace-write`。所以先前“DSh 没有宿主机级隔离”的说法不准确。Linux DSh 后端按自身 runner 探测选择 bwrap 或 Landlock；该沙箱是文件操作边界，不等于独立虚拟机。
- 项目资源现随经授权 claim 传递给执行器，且仅在项目拥有者与执行器拥有者相同时提供仓库地址；runner 校验 GitHub/GitLab/Bitbucket HTTPS 或 SSH 地址、ref 和 DNS 公网地址，拒绝凭据嵌入、file transport、子模块和符号链接工作区根。执行器按 URL 哈希维护 bare 仓库缓存，每个 run 创建独立 Git worktree；成功回写后 Agent 的未提交修改提交到执行器本地分支，工作树移除，远端和项目源 checkout 不被自动修改。
- 任务同一项目资源的后续顺序运行会继续最近一次已完成分支；如果同一任务已有并行 run，则新 run 从单独分支开始。分支、基线/提交、变更文件和完整 diff（最多 1 MB）写入受任务权限控制的事件流；任务详情可浏览差异和下载 `.patch`。目前专项后端 25 项通过；TaskDetail 9 项通过，TypeScript/生产构建通过。DSh/Codex workspace fake CLI 测试覆盖修改和 diff 回传。
- 项目执行器的取消顺序现为：停止子进程、flush 尚未发送的文本、提交/发送 workspace 与 diff、收到 cancel ack 后移除 worktree；分支继续留在本机 bare repo，下一条 retry 从已记录的取消分支继续。只有分支与变更已持久化、终态回调成功后才清理 worktree（无论 run 最终成功、失败还是取消）；提交、事件回传或终态回调失败时保留工作区以便恢复。服务端取消请求后允许执行器在租约内最终 flush 文本/警告及 workspace checkpoint；权限撤销后不再接受用户可见文本，但仍可记录受任务权限控制的代码 checkpoint。改动后执行器/claim/event/worktree 专项 **28 项通过**；取消与 retry 另有真实 daemon + 隔离 API/SQLite 流程，通过 Codex 协议测试替身确认部分文件被提交、取消补丁留存、worktree 清理、retry 恢复同一分支并包含前后两轮变更。常驻 daemon + 真实本机 CLI 的成功任务 DSh、Codex 验收也已通过。新增恢复测试前，后端全量回归为 **1056 项通过**；加入恢复事件回归后的最新结果见下一条。进程崩溃后的工作区恢复、进程重启后的 run 接管及多执行器并发仍未完整验收。后端当前运行进程还未加载这部分源码改动。
- 任务中断恢复现在为本地 worker 与远程 executor 的过期 run 都追加有序 `failed` / `cancelled` 终态事件；此前回收路径只改 run 状态，任务执行日志可能看不到终态。远程回收以 run 状态、executor 身份和 fencing generation 做条件更新，且恢复计数包含过期远程租约。新增恢复回归先复现缺事件，再验证本地中断和远程租约过期均写入正确序号的终态事件；恢复与 claim 专项 15 项通过。最终后端回归 **1058 项通过**（`-W error::DeprecationWarning`），触及文件的 `py_compile` 和 `git diff --check` 通过。
- 这些证据仍不等于 Mutica 代码执行 parity：当时私有仓库 credential helper 支持、多仓库显式选择、并发分支冲突汇总、仓库缓存 GC、PR/push/回传到调用者本地 checkout，以及 Codex app-server thread 续跑仍缺失。后续已补 Codex app-server thread 续跑及 executor 本地 Git credential helper 读取；多仓库、分支冲突汇总、仓库 cache/ref GC 与写回仍待实现。
- 新增可复跑脚本 `scripts/e2e/run_project_executor_acceptance.py`。隔离 FastAPI + SQLite 服务分别启动真实 `runtime-daemon.py`，验证其本机 DSh / Codex 探测、executor 注册、常驻轮询、claim 和任务执行；CLI 检出公开 `octocat/Hello-World` 到临时 bare cache 和 per-run worktree，修改 README 并生成本地分支 commit。验收读取数据库 workspace event 和下载 patch，并确认其他用户不能下载私有任务 patch、worktree 已清理。2026-11-16 两个运行时各自通过：`ACCEPTANCE_RUNTIME=codex PYTHONPATH=backend:scripts python3 scripts/e2e/run_project_executor_acceptance.py`、`ACCEPTANCE_RUNTIME=dsh PYTHONPATH=backend:scripts python3 scripts/e2e/run_project_executor_acceptance.py`。取消和 retry 场景由 `scripts/e2e/run_project_executor_cancel_acceptance.py` 覆盖，使用确定性的 Codex 协议测试替身，不代表真实模型取消质量。临时 daemon 状态和临时 SQLite 均位于验收目录，未改写现有 daemon 状态，未向上游推送，原部署服务未重启；这仍不代替故障恢复和 Mutica 全量能力验收。
- `local_directory` 现支持两种模式：`in_place` 按 realpath 跨进程锁串行并直接修改源目录；`worktree` 需要执行器在线声明 `local_directory_v1` 与 `local_directory_worktree_v1`，每个任务在执行器管理目录创建本地 Git worktree。worktree 通过私有 Git index 捕获暂存、未暂存和非忽略未跟踪内容，不改源目录文件、工作分支或 index；Agent 结果提交到本地 `agentflow/task-*` 分支，并以 workspace/diff 事件回传。后续运行将用户自上一轮后的源目录变化合并到同一任务分支；遇到真冲突保留冲突 worktree，下一次领取会复用该现场，完成解决后继续。指向或可遍历到源 checkout 的符号链接会拒绝，避免绕过隔离；非 Git 目录不会降级为原地执行。
- 本地目录测试覆盖权限与路径脱敏、唯一绑定、path 黑名单、realpath 原地锁、worktree staged/unstaged/untracked 快照、私有 index/源分支不变、不同任务并行、同任务续跑、增量源状态回放、冲突现场保留/恢复、symlink 回源拒绝和执行器能力门禁。ProjectDetail 专项 **6 项通过**；本次全后端 **1080 项通过**（`DeprecationWarning` 设为错误）、全前端 **41 文件 / 343 项通过**，`npm run build`（TypeScript + Vite）通过。
- 本次隔离 HTTP + SQLite + 真实 daemon/CLI 验收矩阵 **4/4 通过**：DSh/Codex × `local_directory` `in_place`/`worktree`。worktree 两次都通过能力位上报、任务分支和 diff 回写、源 checkout 状态/index 不变、源路径不出现在结果事件与摘要、临时 worktree 清理检查；报告分别位于 `/tmp/agentflow-project-executor-76at5kte`、`/tmp/agentflow-project-executor-yc9oksrf`。in_place 两次都完成实际 README 修改，报告分别位于 `/tmp/agentflow-project-executor-s6j5szrh`、`/tmp/agentflow-project-executor-sm5isj8n`。验收服务和数据均为临时目录，未修改现有部署数据；运行中的 8000 服务和 daemon 未重启，因此这些源码改动尚未进入当前部署进程。
- 当时仍未覆盖执行器崩溃后的自动清扫/接管、本地 Git snapshot 隐藏 ref 的 GC、超大 tracked diff 的独立快照预算；后续已补显式 retry 的 crash recovery、陈旧 worktree GC 与 Codex app-server thread/session 续跑。私有仓库凭据、多仓库选择、跨执行器并发同任务的分支协调、push/PR 与写回调用者 checkout 仍待对照 Mutica 补齐。专项验收不能替代 Mutica 全功能验收。

### Codex app-server 会话执行（2026-11-16）

- Codex 任务执行默认使用 `codex app-server` stdio JSON-RPC：初始化、`thread/start` / `thread/resume`、`turn/start`，流式转发 assistant delta 和 token usage。旧 `codex exec` 仅作为显式兼容模式 `AF_RUNTIME_CODEX_EXECUTION_MODE=exec`；DSh 不变。
- app-server 会话按 executor、task、caller、Agent 的组合键隔离，AgentFlow 只在本机 `~/.agentflow/codex_sessions` 保存私有 thread bookmark（目录 0700、文件 0600）；Codex 自身会话数据由本机 Codex home 管理。启动/回合均使用 `approvalPolicy=never`，workspace-write 限定到当前 checkout，网络访问关闭。
- 取消会发送 `turn/interrupt`；若 Codex 版本未在 12 秒内送达终态通知，则终止本机 app-server 进程并继续 cancel-ack，保留已流出的文本并按现有工作区流程回传差异。
- 本机 Codex 0.169 真实验收：app-server 初始化/线程启动；同一 task/caller/Agent 的两个独立 run 实际续接同一 thread；调用者私有 GitHub 仓库 checkout 改写 README 并回传 branch/diff；executor 绑定本地目录的 worktree 和 in-place 改写；模拟平台 cancel_requested 后真实 Codex 执行器返回 cancel-ack。Codex 真实 GitHub 仓库报告 `/tmp/agentflow-project-executor-8m3f55fv`，本地 worktree `/tmp/agentflow-project-executor-pvguqcu7`，本地 in-place `/tmp/agentflow-project-executor-s2ta9g14`。这不代表全量 Mutica 对齐。
- 尚未覆盖的执行器差距仍包括私有 Git 凭据映射、多仓库选择、跨执行器同任务分支协调、无 retry 时孤儿 worktree/branch 与 Git cache/snapshot GC、push/PR/写回调用者 checkout，以及完整的审批、技能/MCP、自动化和多用户全流程验收。

### 孤儿 worktree 回收（2026-11-16）

- 执行器为每个资源/任务在受限权限目录写入私有 manifest，记录 worktree、Git common dir、任务分支、基线及最近活动时间；任务 heartbeat 刷新活动时间。常驻 daemon 每 6 小时扫描一次，默认仅处理 30 天未活动的登记项。
- 回收前必须获取同一资源/任务跨进程锁，重读 manifest，校验路径仍在工作区根目录、Git common dir 和已登记 worktree 与 manifest 一致、分支仍属于该任务。活动锁、近期记录、损坏或不匹配的记录均不移除。
- 回收时先把 dirty/untracked 改动按现有限额提交到原任务分支，再移除 worktree；分支保留用于查看或后续 retry，清理失败则保留 manifest 供下轮重试。workspace 专项 **18 项通过**，其中新增 GC 的改动保留和活动锁保护两个回归通过；后端全量 **1088 项通过**（`DeprecationWarning` 作为错误），Python 编译与 `git diff --check` 通过。
- 本轮重新运行真实 daemon + 隔离 HTTP/SQLite + 本机 CLI 验收：DSh 本地目录 worktree 报告 `/tmp/agentflow-project-executor-67h5ngjh`，Codex 报告 `/tmp/agentflow-project-executor-qeoarl9n`。两者均成功领取任务、真实改写文件、回传 diff、拒绝其他用户下载私有产物，并确认源 checkout 未改变及工作区/锁正常清理。
- 这只清理陈旧 worktree，不删除任务分支、local snapshot refs 或 Git bare cache。分支/ref/cache 的可证明无主判定、生命周期保留策略与 GC 仍未实现；GC 使用执行器本机 wall clock，跨机器时钟偏差尚无集群校准。

### 私有 Git 凭据助手（2026-11-16）

- Git checkout/fetch 仍拒绝 URL userinfo、query 和 fragment；现从执行器用户的 global Git config 中只读取 `credential.*.helper` 项，并以进程环境配置注入给 Git 子进程。其他 global config 仍屏蔽，系统级配置仍关闭，SSH 仍使用执行器本地 agent/key。不会把 helper 配置写入数据库、claim、任务事件或 CLI 参数。
- 这为 `gh auth setup-git` / Git Credential Manager 等本机已配置 helper 的私有 GitHub 仓库提供 Git 认证路径；认证仍由项目拥有者绑定的执行器本机账号提供，平台不托管 PAT/token。本轮没有可用于验收的真实私有远端。临时 helper 实际执行 `git credential fill`，验证按 GitHub host 范围的 helper 生效、原有 `GIT_CONFIG_COUNT` 保留且其他全局 alias 不加载；workspace 专项 **19 项通过**。
- 这不是平台凭据绑定功能：目前无按用户/仓库管理的凭据实体、加密存储或撤权 API；helper 的可用性和权限完全取决于执行器本机配置。多仓库显式选择及 pull request/push 仍未实现。
- 公共 GitHub repo 的隔离 daemon/HTTP/SQLite worktree 执行在本轮修改后重新实测通过：DSh 报告 `/tmp/agentflow-project-executor-evibkgon`，Codex 报告 `/tmp/agentflow-project-executor-8zj6w0m_`；两者都成功 clone/fetch、改 README、回传 patch，且远端仓库未变。私有远端本身仍需配合真实仓库与有效执行器凭据做部署验收。后端全量 **1089 项通过**，Python 编译与 diff 检查通过。
- 后续复核发现，过期 run 回收原本放在 `capacity > 0` 分支内；若 4 个本地 worker 长时间占满槽位，远程 executor 已过期租约无法及时终态化。现每个 dispatcher tick 都先执行 run/lease recovery，再按剩余槽位读取 queued run；即使 capacity=0 仍回收。新增 RED→GREEN 回归覆盖满槽时仍运行 recovery，并与远程过期租约、fencing 和恢复事件专项合计 18 项通过；本次全后端回归 **1083 项通过**（`-W error::DeprecationWarning`）。该改动不自动重放失败任务，需检查外部副作用后显式 retry。
- executor crash recovery 现在会在 worktree 准备后、启动 CLI 前持久化隐藏的 `workspace_checkpoint`，其中仅有分支/commit/resource 定位信息；任务详情事件 API 排除该内部事件。明确 retry 时按 checkpoint 接管同一 dirty worktree；若 executor 在提交 branch 后、final workspace event 前崩溃，则校验原 checkpoint commit 是当前 branch tip 的祖先后，接续新 tip，非后代变化仍拒绝。每个 resource/task 的跨进程锁会将锁句柄传给直接 CLI/app-server 子进程，daemon 崩溃后子进程仍持锁，retry 会持续 heartbeat 等到锁释放，不会同时写同一 worktree。
- 隔离 daemon + FastAPI + SQLite crash/retry 验收通过：杀死 daemon，确认仍运行的测试 CLI 继续持有锁；将租约置过期后由 recovery loop 终结旧 run；重启 daemon，确认 retry 在孤儿 CLI 仍持锁时不启动第二个 CLI；停止孤儿后 retry 复用隐藏 checkpoint、保留崩溃前 dirty 修改并在同一分支成功完成。报告 `/tmp/agentflow-project-cancel-yi9k8fow`。此时尚未自动清理“失败后永不 retry”的孤儿 worktree；后续 GC 实现见本文最后的工作区回收小节。

### 多仓库执行进展（2026-11-16，更新以上旧结论）

- 项目下多个 GitHub 仓库和当前执行器绑定的本地 Git 仓库可在同一次 DSh/Codex 任务中执行。每个资源有独立 worktree/分支，放在统一工作区的 `repo-<resource_id>/` 子目录；仓库锁按资源 ID 固定排序获取。若混用本机目录与 GitHub 仓库，本机目录必须选择 `worktree`，防止把原地执行资源放进多仓库隔离运行。
- workspace checkpoint、workspace 结果事件和 diff 分块均带资源 ID； changed_files 和 patch 使用与子目录一致的路径前缀，双仓库 patch 已验证能在统一目录 `git apply`。下一次 retry 只在最新终态 run 为每个当前资源都提供有效 checkpoint 时恢复该组工作区。
- 专项验证覆盖双仓库 Codex 执行器调用、多仓库 patch、资源级事件、claim resume、混合本地/GitHub 资源选择与 worktree 门禁。最终后端全量 **1094 项通过**（DeprecationWarning 作为错误）。随后用隔离 FastAPI + SQLite + 真实 daemon + 实际 CLI 对双 GitHub 仓库任务做端到端验收：DSh 成功报告 `/tmp/agentflow-project-executor-wt7usxge`，Codex 成功报告 `/tmp/agentflow-project-executor-e6ncvzdc`；每个 run 均在两个仓库的独立 worktree 内改 README，事件分别记录两个 resource ID，下载 patch 为 778 字节，非任务用户无法下载，worktree 均已清理。验收前后 `git ls-remote` 的两个上游 HEAD hash 一致。多执行器对同一任务的跨机器分支汇总、push/PR 和写回调用者本地 checkout 仍未实现。已有线上后端与常驻 daemon 未重启，因此当前运行进程还未加载这些新改动；隔离验收 daemon 已使用新代码。

### 远程任务 Agent 挂载上下文（2026-11-16）

- 远程 DSh/Codex claim 过去只包含 Agent 系统指令、任务和项目文字，遗漏了本地 worker / chat 路径会装配的挂载上下文。现 claim 时用发起人的实时权限解析 Agent 技能、技能附属文件（每文件限 2,000 字、每技能最多 8 个附件）、相关 Agent 记忆/已索引资料/项目记忆空间，以及团队成员角色、规约、已授权资料摘录和 `<team_actions>` 结构化动作协议，再与项目上下文一起加入 prompt；总 prompt 仍限制在 20,000 字符以内。
- 回归验证真实 claim prompt 包含当前调用人授权的私有技能内容、附属文件、相关 Agent 记忆和团队动作/规约；对齐前后端全量 **1095 项通过**（DeprecationWarning 作为错误），Python 编译和 `git diff --check` 通过。
- 这让 DSh/Codex 任务有了挂载内容和团队协作动作指引，但没有给远程 task turn 接通通用的 AgentFlow workspace/MCP function-call 往返桥；应继续单独验收这类功能，不能把已有聊天工具链的覆盖误算为远程任务执行器已覆盖。

### 远程任务工具往返真实验收（2026-11-16）

- 已将上一条“尚未接通工具桥”的结论更新为部分实现：远程 DSh/Codex 任务可按 claim 时发起人的授权目录使用 AgentFlow 工具，工具请求经单次 run 凭证回到服务端重新鉴权，结果以执行事件写入任务历史。工具目录不直接携带广泛用户凭据。
- 首次真实 DSh 验收暴露事件序号冲突：服务端工具接口会在执行器写入的开始/文本事件之间插入工具调用与结果事件，执行器本地序号随后落后并收到 409，导致未确认结果且最终租约过期。执行器现只针对服务端明确返回的“事件序号必须为 N”重同步并有界重试；其他 409 仍按原逻辑报错。
- 修复后的真实 DSh 和 Codex CLI + 隔离 daemon + FastAPI + SQLite 验收均成功：各自真实调用一次 `list_projects`，返回隔离项目 canary，持久化工具调用/结果，run 成功终结且租约清除。脚本 `scripts/e2e/run_runtime_tool_acceptance.py` 成功后自动删除临时库和用户文件。
- 回归证据：executor client / event 专项 **8 项通过**；后端全量 **1106 项、34 个 subtests 通过**（`DeprecationWarning` 作为错误）。这仅证明 read-only 工具的一次往返；write/approval 工具、权限执行中撤回、并发多工具、停止/重试的真实 CLI 场景仍未全量验收。DSh/Codex 代码任务工作区、文件 diff 与完整 Mutica 生命周期仍按上文差距逐项验收。

### 写入审批、执行中撤权与 Codex 心跳补验（2026-11-16）

- 上一条“只验收 read-only”已被本节结果 supersede：隔离数据库中让真实 DSh 和 Codex Agent 分别通过 AgentFlow 工具创建项目，并从登录用户的项目列表核对实际记录；两种运行时都通过真实 `/api/tools` MCP 挂载调用临时 stdio server，首轮返回 `approval_required`，人工审批 API 批准后用同一 approval ID 重试，副作用恰好发生一次且审批进入 consumed。
- DSh/Codex 的实际审批流程验收输出分别显示 `tool_calls=2`、成功终态、租约归零。工具结果事件分别记录待审批和最终成功结果。验收数据完全在临时 SQLite 和临时文件内。
- 对工具执行中撤销 `project:read` 的慢速只读 MCP 调用做真实验收。服务端收到撤权后置 cancellation、拒绝回传 `tool_result`，终态事件为 cancelled。DSh 在 **16.43s**、Codex 在 **25.11s** 完成，均早于 45s lease expiry；均没有遗留 lease。
- 此验收暴露并修复 Codex app-server 心跳函数缩进错误：心跳代码此前落在工具函数的 `return` 之后，永远不会执行。新增 app-server regression 强制 tick 并检查真实调用 heartbeat endpoint；真实 Codex 撤权运行也已重新通过。
- 另加 API/服务回归：执行中的当前用户若失去该具体工具权限，工具返回后服务端不写结果事件，并标记 run 请求取消。注意外部副作用若在撤权前已提交，平台不能回滚外部系统状态；此次撤权场景使用无副作用只读工具。
- 同一批还确认授权的 `create_project` 工具在 DSh/Codex 下都能经 run-scoped caller 工具桥成功落库并读取验证。跨用户/执行器并发、拒绝审批、断线重试以及通用 Mutica 功能矩阵仍需单独验收。
- 最新验证：后端全量 **1107 项、34 个 subtests 通过**（`DeprecationWarning` 视为错误），compileall 与 `git diff --check` 通过。写工具审批复跑 DSh **30.14s**、Codex **21.01s**；撤权停止测试 DSh **16.43s**、Codex **25.11s**，均早于默认 45s 租约过期。

### 执行器并发领取与离线排队（2026-11-16）

- 隔离 FastAPI + SQLite 验收同时发起两次 executor claim：一个领取成功，一个返回空；run 最终只有一个 `running` 状态与一条 lease，未发生重复执行。
- DSh、Codex 分别在 daemon 停止且运行时心跳过期后发起 claim：都没有领取任务，run 保持 `queued`，lease 数为 0。验收先发现脚本错误地将本地时间写入 UTC 数据列，造成时区为 UTC+8 时过期心跳反而落在未来；改为明确写 UTC 后两种运行时验收通过。
- 这只关闭了同一执行器的重复领取和运行时离线暂存场景。双用户/双执行器隔离、资源移除和其余重启/失败组合以及 Mutica 全功能矩阵仍未全部验收。
- 随后增加了跨身份 API 回归：Bob 的有效 executor 凭据不能领取 Alice 的 run；Alice 的第二台在线执行器也不能领取明确绑定到第一台执行器的 run。两次拒绝都保持 run 为 `queued` 且无 lease，只有绑定执行器能领取。后端全量 **1101 项通过**（DeprecationWarning 作为错误），变更文件 `py_compile` 与 `git diff --check` 通过。该结果只覆盖 claim 隔离，工具/事件/补丁等跨用户读取路径及资源移除、重启/失败矩阵仍待验收。
- 后续补上项目执行资源撤销：修改 Git 仓库分支配置、本地目录路径/执行模式或删除资源时，项目拥有者拥有的远程 DSh/Codex Agent 相关 queued run 会终止并写 `cancelled` 事件；running run 写提示事件、标记取消，执行器 heartbeat 会收到 `cancel_requested`。项目拥有者与 Agent 拥有者不同时不取消，因为该执行器原本无法取得项目仓库资源。删除与更新各有 API 回归：运行中的真实 API claim 收到删除请求后 heartbeat 返回停止信号，另一个排队 run 终止；配置改动会终止排队 run。项目资源 API 专项 **13 项通过**，后端全量 **1103 项通过**（DeprecationWarning 作为错误），编译与 `git diff --check` 通过。此处验证的是 HTTP/数据库/租约边界，尚未用真实 DSh/Codex 进程实测资源撤销后的进程停止确认。
- 上一条“尚未进程验收”由新的 daemon 场景更新：隔离 FastAPI + SQLite 启动真实 runtime daemon，使用受控的长驻 CLI shim 稳定保持子进程运行；经 API 删除当前项目本地目录资源后，DSh 和 Codex 两条执行器链都收到 heartbeat 停止信号、向子进程发 SIGTERM、确认退出并完成 cancel-ack。两个 run 均是 `cancelled`，各有 warning/cancelled 事件且 lease 数为 0。该验收真实覆盖 daemon、HTTP、租约、子进程信号和终态回传；使用 fake CLI shim，不验证模型行为。脚本 `scripts/e2e/run_runtime_tool_acceptance.py` 的 `ACCEPTANCE_TOOL=resource_revocation` 场景通过，成功后清理临时数据。
- 自动派发门禁复核还发现：负责人 Agent 已归档/停用时，`queue_auto_dispatch` 仍曾落一条 queued run；本地 worker 领取后失败，远程 executor 因状态门禁永远跳过。小队领导者事后被归档时，还会先把 leader 子任务从 backlog 移到 todo 再因无法运行而悬挂。现统一在创建 run 前检查目标 Agent 状态，归档/停用时不新建 run；只有通过状态和重复运行门禁后才改动 leader 子任务；runtime offline 仍保留 queued 策略。新增直接 Agent 与归档 squad leader 回归覆盖该差异，后端全量 **1105 项通过**（DeprecationWarning 作为错误），Python 编译及 `git diff --check` 通过。
- 运行时/模型通道复核：Ollama 是可选的进程内模型服务；Agent 的 `dsh` / `codex` / `hermes` runtime 直接决定实际 CLI provider，不要求配置 Ollama 或模型厂商 API key。发现聊天工具协议此前只按 `model_provider` 选择：旧 Agent 从 Ollama/其他模型切到 CLI 后，遗留 provider 值会让 CLI 走原生 function-call 协议，和 CLI 的 JSON 提示词工具协议不匹配。现按与 `get_provider` 一致的优先级判定：CLI runtime 始终用 JSON 工具协议；非 CLI Ollama 继续用原生工具协议；runtime_exec 显式执行时也不传原生工具定义。定向聊天/工具回归 30 项通过；后端全量 **1108 项通过**（DeprecationWarning 作为错误）。
- 任务触发预览增量：新增只读 `POST /api/tasks/dispatch-preview`，对新建、指派、状态和受理事件返回“写入路径是否会尝试派发”及同一 `resolve_auto_dispatch` 规则的结果；创建/指派/状态/受理的真实写入路由也统一使用 `should_attempt_auto_dispatch`，避免预览门禁和写路径分叉。任务看板的指派确认会展示目标 Agent、是否会建立 queued run、不可派发原因与离线保留策略。发现显式 `start=true` 遇到已停用 Agent 会先提交负责人变更、再因无 run 报错；现在在提交指派前用同一派发解析预检拒绝，并让任务看板在受理态/生命周期状态不符合门禁时禁用“开始”。专项后端 107 项、看板 11 项通过；之后后端全量 **1111 项通过**（DeprecationWarning 作为错误）、前端全量 **41 文件 / 343 项通过**，`npm run typecheck` 与 `npm run build` 通过。评论预览已追加至任务详情评论框：目标解析/无副作用后端专项 2 项、页面专项 10 项通过；评论回归后的全量后端 **1113 项**、前端 **41 文件 / 344 项**通过，`npm run typecheck` 与 `npm run build` 通过。完整 Mutica 评论触发矩阵仍有上文列出的差距。

### 任务评论编辑、删除与线程墓碑（2026-11-16）

- 任务评论现在支持作者和管理员编辑/删除。编辑使用 `revision` 做并发写保护，保存当前显式 Agent 提及目标；若内容或目标改变，会撤销该评论旧的 queued/running 触发 run，再按新内容解析并派发新 run。任务处于 `in_review` 且编辑后可唤醒 Agent 时，按现有状态机恢复为 `in_progress`。
- 删除保留评论行和父子引用，将正文转成墓碑占位；评论已有回复时线程不会断开。删除同时请求取消该评论创建的未完成触发运行。历史行通过迁移 `077_editable_task_comments` 增加 revision、提及目标、更新时间和删除时间，迁移幂等且保留原评论内容。
- 任务详情增加内联编辑、保存/取消、删除确认和“评论已删除”墓碑显示；墓碑不再提供回复动作。编辑态的团队 Agent 提及现可用复选项增删，并在保存时发送新目标，而不是悄悄沿用旧目标。全量后端回归曾抓到持久化线程目标分支的 `membership_required` 未初始化；修复后该用例通过，后端全量 **1117 项通过**（`DeprecationWarning` 作为错误），前端全量 **41 文件 / 346 项通过**，`npm run typecheck` 与 `npm run build` 通过。隔离 FastAPI + SQLite + Playwright 流程实际登录、创建项目任务、评论、编辑正文、确认评论卡片显示新正文，再删除并检查墓碑；浏览器控制台/HTTP 错误为空。截图 `/tmp/agentflow-browser-task-comment-edit.png`。
- 这补齐评论的编辑和删除生命周期，但不等于 Mutica 全部评论能力已对齐；编辑中重新触发的多目标原子性、服务进程中断时的补偿，以及跨用户评论权限/真实运行场景仍需继续验收。

### Mutica 结构化 @all 提及语义（2026-11-16）

- Mutica 的 `[@所有人](mention://all/all)` 是结构化路由标记，不是向所有 Agent 广播。现在评论目标解析先处理明确选择的 Agent；若没有明确 Agent 目标且正文包含该标记，则停止隐式的“回复 Agent / 延续线程 Agent”续跑。真实评论提交与只读预览共用解析器，编辑评论也按新正文重算。
- 任务评论框提供“插入 @所有人”，历史评论把结构化 Markdown 显示为 `@所有人`，预览明确说明该标记会抑制隐式续跑且不唤醒全队。普通无负责人任务的顶层评论只记录；有负责人的已受理任务按后续章节的 Mutica 回落规则运行。
- 多目标显式提及现与 Mutica 对齐：评论创建表单和编辑表单都可选择最多 5 个团队 Agent；创建预览与实际提交传同一完整目标数组，达到上限后其余未选目标禁用。此前创建表单只有单 Agent 下拉，虽 API 已能收数组，用户无法触发多 Agent 评论派发。TaskDetail 专项 **15 项通过**，全前端 **41 文件 / 349 项通过**，TypeScript 检查与生产构建通过；隔离浏览器验收的任务评论流程仍通过，但该脚本尚未通过真实浏览器点击验证多 Agent 复选流程。
- 测试覆盖了 Agent 回复中的 `@all` 预览和真实提交均不入队、显式 Agent 目标仍会入队，以及前端插入、可读展示和预览文案。后端评论专项最初 **27 项通过**；TaskDetail 评论操作 **13 项通过**；`npm run typecheck`、生产构建和 `git diff --check` 通过。Playwright 隔离浏览器流程也实际插入并发送该标记、确认可读显示，再编辑/删除评论；整条流程控制台与 HTTP 错误为空。评论其它差异见后续章节，不能视为评论功能或全项目已完成 Mutica parity。

### Mutica 任务负责人评论回落（2026-11-16）

- 对照 Mutica `computeCommentAgentTriggers` / `routeAssigneeFallback`：顶层人类评论在任务已受理（`triaged`）且状态为待做、进行中或待验收时，若没有显式 Agent 提及、`@all` 或成员提及，则唤醒任务的 Agent 负责人；团队/小队负责人解析为其领导者。`@all` 与成员提及压住隐式回落；Agent 不可由当前用户调用、负责人不可用、任务未受理或仅回复已有线程时不唤醒负责人。待验收任务在成功派发前恢复为进行中，运行时离线仍保留队列语义。
- 负责人回落的 run 使用 `assignee-comment-<comment>-<agent>` 标识，独立于直接回复和显式提及；评论编辑/删除会匹配取消对应未完成运行。评论预览显示“任务负责人回落”，执行日志可辨认该来源。后端评论专项 **32 项通过**，前端评论专项 **14 项通过**，TypeScript 检查、生产构建和 `git diff --check` 通过。隔离 Playwright 浏览器全流程再次通过，console/HTTP errors 为空。
- 任务详情评论框现在可从所属团队选择拥有者/成员，插入结构化 `mention://member/...` 标记并随评论提交通知目标；历史评论和回复引用会显示可读提及，预览解释成员提及抑制负责人自动回落。组件测试验证了选择、标记、预览与通知请求；后端回归验证成员被通知且不入队负责人。
- 线程续接按 Mutica 的墓碑门禁修正：直接回复已删除 Agent 评论不会再唤醒其作者。新增回归先复现旧行为会错误唤醒，再验证预览无目标；另有成员线程根 Agent 续接回归。
- 这补齐了 assignee fallback 的 Agent 与团队领导者路径及团队成员提及的主要交互；Mutica 的 conversation-owner 自动续接边界、跨团队/项目成员提及授权及其它触发矩阵仍待逐项验证。评论队列合并见下节。

### Mutica 评论输入合并与续办（2026-11-16）

- 对齐 Mutica 的“未领取评论合并”队列语义：同一任务、同一 Agent 存在尚未领取的评论触发 run 时，新评论会并入该 queued run，保留每条评论的持久 ID，并在实际 prompt 中逐条装配仍有效的评论正文；不会只改摘要而丢失输入。已开始运行的批次不会被改写，新评论另建 queued follow-up，保持运行中输入与下一轮输入的边界。
- 合并使用条件更新校验 run 状态、取消标志和原始输入列表；并发 claim/合并冲突时重试，无法安全合并则新建 run。为限制单次 prompt 大小，单批最多合并 12 条评论、评论正文预算约 14,000 字符；达到上限时新建 run。这是本地有界策略，Mutica 的队列行为与此限制是否完全一致仍需进一步核对。
- 编辑/删除评论时，只从 queued 批次移除对应输入；若批次已运行，则请求停止原批次，并为仍有效的其它输入创建持久续办 run。删除评论继续保留墓碑，prompt 侧过滤已删除内容。新增 `trigger_comment_ids_json` 持久化列由迁移 `078_coalesced_comment_inputs` 添加。
- 覆盖证据：评论/迁移/远程 claim 后端专项 **71 项通过**；TaskDetail 评论操作 **14 项通过**；TypeScript 检查、生产构建通过。远程 executor claim 回归实际确认合并评论正文进入执行 prompt；隔离浏览器验收通过，console/HTTP errors 为空。仍应补充真正并发数据库竞态、服务重启时编辑/删除补偿以及本地 CLI worker 的最终 prompt 集成验收；以上专项不构成 Mutica 评论矩阵或全项目完成证明。

### 评论续跑提示优先级与本机 CLI 全链验收（2026-11-16）

- 真实 Codex / DSh 验收发现，评论正文虽然已进入 run prompt，但仍排在“执行原任务”和原始任务格式说明之后；模型可能重复旧任务结果，未回应刚收到的评论。现把评论续跑改为单独的提示结构：评论是本轮待执行请求，任务标题/说明只提供背景；冲突时采用评论最新明确要求，同时保留权限与安全约束。普通首次任务提示不变。
- `run_functional_acceptance.py` 的领导者回路检查改为读取 run 持久化的 `trigger_comment_ids`，逐条核验触发评论作者、ID 和正文实际进入领导者 transcript；数学验收接受“17 加 25 的计算结果为 42”等等价表述，仍校验操作数不同且结果为 42。
- 当前代码真实 DSh 和 Codex 各通过隔离 HTTP + SQLite + worker 的 **15 项**全链验收，包括自动化 Runbook、项目与挂载记忆/文件上下文、真实场景调用与调用者隔离、多用户会话、任务派发、回复评论续跑、团队成员评论唤醒领导者、子任务汇总、调用者权限创建项目和权限实时撤回。报告分别为 `/tmp/agentflow-acceptance-_ruk3upo`（DSh）与 `/tmp/agentflow-acceptance-a65e62k5`（Codex），两项 `passed=true`；部署中的 8000 服务未重启。
- 后端全量 `python -m unittest discover -s tests`：**1134 项通过**。有一条 SQLAlchemy/SQLite `ResourceWarning: unclosed database`，不影响退出码（0）和测试结果；`compileall` 与 `git diff --check` 通过。此组证据覆盖上述 15 条链路，不等于所有 Mutica 功能、界面和运行时边界均已完成验收。

### 项目任务列表真实分页（2026-11-16）

- 项目详情的任务分区此前一次拉取最多 500 条，再由浏览器过滤和分页；项目超过该上限时，后续任务无法查到，计数也只是已拉取窗口内的数量。
- 现改为调用任务列表 API 的 `project_id`、`q`、`status`、`limit=10`、`offset` 参数，筛选在服务端执行，分页总数取筛选后的数据库总量。搜索输入有短暂防抖，翻页或筛选变化会重新请求；并发旧请求不会覆盖新页。创建任务后刷新当前筛选/分页结果。
- 前端回归验证首屏请求、服务端 total、第二页 offset、搜索条件、状态条件及筛选后回到第一页。任务看板仍保留七个独立状态列和列内分页，但 store 会按 API 页大小顺序拉齐全部匹配任务，再计算各列计数/页数；旧筛选请求不能覆盖更新筛选的结果。专项与隔离浏览器结果在后续验证记录中补入。

#### 本次实现与验证记录（2026-11-16）

- 项目任务列表回归：首屏请求带 `project_id=1&limit=10&offset=0`；第二页 offset=10；搜索 q 与状态过滤均打到后端并回第一页。ProjectDetail 专项 **7 项通过**。
- 看板超过旧默认 API 100 条窗口的读取回归：模拟 501 条，确认以 `limit=500` 请求两页并合并全部任务。看板/协作/项目详情专项 **26 项通过**。
- 前端全量 **41 个测试文件 / 353 项通过**，`npm run typecheck`、`npm run build`、`git diff --check` 通过。任务列表 API 专项后端 **2 项通过**；测试进程仍报告一条 SQLAlchemy/SQLite `ResourceWarning: unclosed database`。
- 隔离 Playwright + 临时 FastAPI/SQLite 真实浏览器验收创建 12 条项目任务，确认服务端总数、第二页 `11–12 / 12` 和打开第二页中的第一条任务详情。整个验收 11 个场景通过，console/HTTP errors 为空；分页截图 `/tmp/agentflow-browser-project-tasks-page-2.png`。无线上部署服务重启或测试数据写入正式数据库。
- Agent 详情「工作」栏此前一次读取任务列表，受服务端默认 100 条上限影响，Agent 历史任务多时会漏项。现按 Agent 负责人条件调用服务端分页，每页 10 条，显示数据库总数；当任务并发删除导致当前页越界时自动回到最后有效页。
- Agent 工作栏专项验证请求保留 `assignee_kind=agent` 与 Agent ID，第二页发送 `limit=10&offset=10`，并显示 `2 / 3`。前端全量 **41 个测试文件 / 353 项通过**，`npm run typecheck`、`npm run build`、`git diff --check` 通过。隔离 Playwright 全流程 **12 个场景通过**、浏览器 console/HTTP errors 为空；实际创建 12 条 Agent 任务并打开第二页，截图 `/tmp/agentflow-browser-agent-work-page-2.png`。未写入正式数据库或重启线上服务。

### DSH / Codex 全链复验（2026-11-16）

- 用当前 checkout 分别启动隔离 FastAPI + 临时 SQLite + 真实本机 DSH / Codex CLI worker，重新执行 `scripts/e2e/run_functional_acceptance.py`。两者各 **15/15 项通过**：自动化 Runbook、项目与任务上下文、公开项目记忆挂载和文件索引、场景执行与调用者运行记录隔离、权限撤回后停止读取、多用户会话隔离、任务派发及评论续跑、团队成员评论唤醒领导者、子任务结果汇总、调用者权限创建项目、任务隐私与 Agent 撤权。
- DSH 报告 `/tmp/agentflow-real-acceptance.json`（运行时 `dsh`，临时现场 `/tmp/agentflow-acceptance-m0jfa9us`）；Codex 报告同一路径（运行时 `codex`，临时现场 `/tmp/agentflow-acceptance-6mllqx9y`）。后一份报告覆盖前一份，执行器分别在命令输出中确认 `passed=true`。两次都设 `RUNTIME_EXEC_ENABLED=false`，通过 Agent 的 CLI provider 路由到选定本机运行时；没有调用 Ollama，也没有修改正式数据库或重启部署服务。
- 这是 Agent 对话、任务/自动化执行和场景的一组真实端到端复验，不覆盖完整 Mutica 功能矩阵；尤其场景离线排队/恢复、代码工作区并发冲突与 push/PR 回写、全量产品权限组合仍未完成或未逐项验收。Codex 的 CLI 执行时间也明显长于 DSH；此处只确认成功与行为，不形成时延/模型质量结论。

### 场景运行时离线排队与续跑（2026-11-16）

- 在线调用继续同步返回 END 输出；场景节点需要的 DSh/Codex runtime 离线时，HTTP/Agent 工具调用现持久保存 SceneRun（状态 `queued`、YAML 快照、输入、逐节点输出），返回 `run_id` 和排队状态。运行时恢复后，持久 dispatcher 原子领取并继续执行；历史仍按调用者隔离，运行记录页会自动刷新 queued/running 状态，完成后展示 END 输出。
- 节点结果每步提交；遇到 ChatRun 抢先入队的竞态时记录节点名和 Agent 消息 ID，消息完成后读取已有结果续跑，避免重复调用该节点。已完成节点不重复执行；恢复前会重新检查调用者、场景/Agent 可见性与 Agent 状态。运行时离线的 queued run 在多副本竞争下由条件更新原子领取。
- 后端专项 **10 项通过**（离线不领取、在线续跑、检查点、已排队消息复用、停用 Agent 拒绝、重复领取无效）；迁移专项 **19 项通过**，迁移 080 为旧 scene_runs 增加节点检查点。场景实现时的后端全量为 **1141 项通过**（DeprecationWarning 作为错误），前端全量 **41 文件 / 354 项通过**，TypeScript、Vite 生产构建、compileall、`git diff --check` 通过。
- 隔离 HTTP + SQLite + 应用进程重启验收通过：先将 DSh runtime 置离线，调用得到 queued；重启 API 后 run 仍排队；更新 runtime 心跳为在线后后台 dispatcher 执行并返回 `SCENE_RESUMED_OK`；节点调用计数为 1。此验收用确定性本机 CLI shim，不验证模型质量。Playwright 浏览器流程 **12 个场景通过**，console/HTTP errors 为空。
- 该实现关闭的是“运行时离线导致场景失败或丢失”路径。若进程在 SceneRun 已经 `running`、节点同步模型调用过程中崩溃，当前没有 SceneRun lease/心跳恢复协议；无法判定外部副作用是否已发生，因此不会自动重放。离线时 API 已返回 queued，最终输出进入调用者私有运行记录；不会反向唤醒已结束的原 Agent/自动化调用轮次。

### 自动化运行时离线排队与续跑（2026-11-16 历史行为；语义已由后续源码对照纠正）

- `run_only` 的负责人 runtime 离线时不再终结为 `skipped`：AutomationRun 保持 `queued`，后台扫描器跳过离线负责人，恢复在线后再执行。若提交聊天消息后发生离线竞态，自动化运行会保存 Agent 消息 ID；待消息终态后读取其原结果，不会重复发送或重复执行。
- 新增迁移 081 为旧 `automation_runs` 增加续跑消息检查点。专项回归覆盖离线/在线切换、重复发送防护及迁移幂等；专项与迁移共 25 项通过。之后完整后端回归 **1145 项通过**（DeprecationWarning 作为错误）。对话消息已进入终态时，即便 CLI 又离线，扫描器仍会消费原结果；扫描会检查全部排队行，避免前部长期离线运行挡住后续在线运行。
- 隔离 HTTP + SQLite + API 进程重启验收通过：runtime 离线时手动触发得到 queued，重启 API 后运行仍保留；更新心跳为在线后真实 dispatcher 调用本地 CLI shim，AutomationRun 完成并得到 `AUTOMATION_RESUMED_OK`，CLI 调用计数为 1。脚本：`scripts/e2e/run_automation_offline_acceptance.py`。这里的 shim 验证队列、重启和实际 CLI 调用，不验证模型质量。
- 仍待覆盖自动化的多 worker 并发、运行中进程崩溃后的恢复/副作用补偿、取消与门禁变化、消息失败及 schedule/webhook/api 触发组合；当前只验收了 queued 运行跨 API 重启后恢复，不代表自动化整体已与 Mutica 对齐。

### 后端 API 测试数据库隔离与 SQLite warning 清理（2026-11-16）

- 连接跟踪定位了 API 登录期间访问全局 `platform.db` 的原因：`user_store` 从 `database` 导入 `SessionLocal` 后保留了旧引用；部分 API 测试夹具只替换 `database.SessionLocal`，没有替换 `user_store.SessionLocal`。AuthHarness 和使用独立登录夹具的 A2A、任务归因、会话、协作、团队授权、RSI、团队 API 测试现都显式注入本用例的数据库。
- 另一个未关闭连接来自 SQLite 迁移单测创建 engine 后未调用 `dispose()`；现以 `finally` 确保释放。
- 回归先失败确认三类隔离夹具和迁移测试的资源生命周期问题，再逐项修复。最终后端全量 **1150 项通过**，执行 `python3 -W error::DeprecationWarning -W always::ResourceWarning -m unittest discover -s tests -q`，无 ResourceWarning 输出；相关 Python 文件 `compileall` 和 `git diff --check` 通过。

## 当前覆盖率快照（粗略，不等于逐用例完成率）

按“功能域等权”估算，而不是按测试数量计数：九个业务域里，任务、团队、对话、Agent、项目资源、场景的主要路径已实现并有部分真实链路证据；自动化、权限组合、决策模型仍有明显未验收或缺失项。当前约 **6/9 个域具备主要可运行链路（约 65–70%）**，完整 Mutica 细节矩阵验证比例低于此数；不能据此称 80% parity。

| 业务域 | 当前判定 | 主要未闭环项 |
| --- | --- | --- |
| 任务 | 主要路径可运行；细节仍部分验收 | Mutica 全部状态/触发组合、跨身份并发与失败恢复矩阵仍须逐项覆盖 |
| 团队 | 主要路径可运行；细节仍部分验收 | 更广的成员退出、权限变化、递归派发与竞态组合 |
| 对话 | 主要路径可运行 | SSE 与 Mutica WebSocket 协议不同；进程内运行中崩溃、所有工具进度路径未全覆盖 |
| Agent | 主要路径可运行 | 所有挂载能力均需逐项做到“配置→运行载荷→实际使用”的端到端证明 |
| 项目资源 | 主要路径可运行 | 跨执行器同任务分支协调、push/PR、写回调用者 checkout 尚缺 |
| 场景 | 离线排队、带租约恢复和节点检查点已实现并有 MySQL 回归 | 外部模型已完成请求但回复尚未写入数据库时，恢复可能再次请求模型；异步排队完成后不会唤醒已结束的原调用轮次 |
| 自动化 | 主要路径可运行；细节仍部分验收 | run_only 与 create_issue 的离线准入已按 Mutica 区分并有真实 MySQL/HTTP 证据；触发来源/并发、权限撤销、失败恢复组合仍需逐项验收 |
| 权限 | 部分实现 | 多用户 × 公开资源 × 团队/项目 × 执行器凭据的完整交叉矩阵未穷举 |
| 决策模型 | 部分实现 | 域内脱敏快照、本机 LLaMA-Factory 训练队列、基座/候选评测、三指标门禁、版本登记/切换/回滚及对话命令 AC-D1 已接通。AC-C1 已支持从本人所选域的已完成 Web 分诊运行挑样，历史预测仅作提示、必须由 Owner 人工标注；仍缺可信 logprob 校准与真实模型环境验收。当前机器缺 LLaMA-Factory CLI，不能声称真实训练/推理已通过 |

### 决策模型准确率生产门禁纠偏（2026-11-16）

- 对照 `.specs/small-model-decisions/REQUIREMENT.md` AC-C2，发现服务端 `ACC_MIN` 仍为 70%，低于需求规定的 80%；这会让 70%–79.9% 的模型错误获得 `promote`。
- 服务端门槛已改为 80%。新增 API 回归验证 79.9% 被拒绝，83.1% 且 ECE 合格可以晋级；ECE 超限用例使用准确率合格的样本，确保分别验证两个门禁。
- 先运行新增回归确认旧实现错误地返回 `promote`，修复后决策模型 API 专项 **17 项通过**；后端全量 `python3 -W error::DeprecationWarning -W always::ResourceWarning -m unittest discover -s tests -q` **1151 项通过**（193.897 秒），无 ResourceWarning 输出。
- 这只修正 C2 的准确率门槛，不表示决策模型整体对齐：模型版本登记/回滚、符合 AC-C1 的公开基准+用户回放三指标评测、真实模型环境验收与 `/决策模型` 对话入口仍需按需求逐项实现和端到端验收。

### 微调域级显式授权（2026-11-16）

- `domains.finetune_enabled` 默认关闭；新迁移 `082_domain_finetune_opt_in` 为旧域补默认关闭的列，并给 `finetune_batches` 增加 `domain_id` 和索引。
- 域策略读写仅按当前用户与域 Owner 匹配；平台管理员也不能代替他人开启。开关变更写 `domain.finetune_policy` 审计；创建批次必须指定本人拥有且已开启的域，否则返回明确拒绝。批次台账保留域编号。
- 微调工厂提供域选择、授权状态、显式开关；非域 Owner 不能切换或登记。无可用域时不能登记。
- 验收先以 API 回归确认策略接口缺失，再实现服务端、迁移、前端。后端决策模型+迁移专项 **40 项通过**；前端专项 **14 项通过**；前端 41 个测试文件 / **356 项全量通过**，typecheck / production build 通过；后端全量 **1154 项通过**（`-W error::DeprecationWarning -W always::ResourceWarning`，无 warning 输出）；`compileall` 和 `git diff --check` 通过。
- 该授权守住了数据入口，但当前接口仍是“登记训练批次并提交指标”，尚未实现从域内对话/记忆构造 PII 脱敏数据集，也尚未真实调用 LLaMA-Factory 或生成三指标评测报告；不能把这个授权层误当成训练功能已交付。

### 当前工作区继续验收记录（2026-11-16）

- 本轮上下文提示规则调整后，真实 DSh 任务已在隔离验收库完成，任务状态进入 `in_review`，run 为 `succeeded`；“17 + 25”回答为简洁的 42，没有再输出无关项目背景。DSh 全链脚本运行约 6 分钟后被外部时限终止，未留下最终汇总报告，末尾的权限撤回断言未确认，因此不计作完整 15/15。
- DSh 本机项目执行器的隔离验收数据库记录了真实执行成功：临时 README 追加标记，任务运行成功并进入 `in_review`。此次脚本没有最终报告，故跨用户拒绝等尾部断言不计通过。Codex 项目执行器另有完整报告：真实 Codex app-server 在 worktree 修改 README，原 checkout 未变、跨用户补丁拒绝、worktree 清理均通过。
- 当前代码的 Codex 真实功能链重新通过 **15/15**；隔离浏览器验收通过 **12 个流程**、console/HTTP errors 为空，包含团队、项目任务分页与详情、Agent 工作分页、场景保存、评论操作和移动端场景可读性。
- 后端全量回归 **1159 项通过**（`-W error::DeprecationWarning -W always::ResourceWarning`，206.048 秒）；`compileall`、`git diff --check` 通过。前端本轮无新代码变更，沿用之前 **356 项**全量前端测试、TypeScript 检查和生产构建通过的结果。
- 已重启 `agentflow-backend.service`，服务状态 active；前端 `/` 与后端 `/api/health` 均返回 200，健康检查 `consistent=true, issues=[]`。
- 这些结果证明列出的路径在当前工作区可运行，不代表完整 Mutica 功能矩阵验收完毕。自动化/权限竞态矩阵、决策模型真实微调链、场景 running 中断恢复、执行器回写与并发等未完成项仍见上方覆盖率快照。

### 存储统一为 MySQL（2026-11-16）

- 应用运行时、schema 迁移、后端测试夹具与独立验收均只使用 MySQL。运行时缺少 `DATABASE_URL` 或传入非 MySQL URL 会立即失败；测试 runner 只创建并删除随机 `af_test_*` schema。没有 SQLite 存储实现或本地数据库回退。
- 补充显式 `PyMySQL>=1.1.0` 依赖，避免部署依赖机器上预装的 MySQL 驱动。代码扫描仅保留非 MySQL URL 的拒绝提示和对应的负向测试；本文更早日期的 SQLite 验收记录是历史证据，不表示当前仍维护第二种存储。
- 更新后后端全量 MySQL 回归 **1169 项通过**（`-W error::DeprecationWarning -W always::ResourceWarning`，1795.966 秒）；缺失 URL / SQLite URL 拒绝测试 **2 项通过**。`compileall` 和 `git diff --check` 通过。前端全量 **41 文件 / 356 项通过**，typecheck、production build 通过；隔离浏览器验收 **12 项通过**，无 console/HTTP 错误。
- 调整验收 HTTP 等待窗口，并在脚本中逐项持久化进度后，真实 DSh 和 Codex 分别通过 MySQL 全功能 HTTP/CLI 验收 **15/15**。覆盖 Runbook、不自动建任务、项目任务上下文、公开挂载记忆和文档检索、场景调用与调用者运行历史隔离、撤回公开后不再读取、用户会话隔离、任务派发与评论续跑、团队领导者回路、父任务汇总、以调用者权限创建项目、私有任务和 Agent 撤权。此前 Codex 权限撤回聊天超过 180 秒客户端超时；增大客户端截止窗口后该项通过，故障是验收窗口与 CLI 服务端截止时间同时到期导致客户端先行超时。
- 场景与自动化离线排队在 MySQL 上经 API 进程重启、重新上线和单次执行检查通过。已重启 `agentflow-backend.service` 使用 MySQL。`/api/health` 返回 `consistent=true, issues=[]`，前端 `/` 返回 HTTP 200。
- MySQL 收敛不等于 Mutica 全量功能已验收；覆盖率与未闭环项仍按上面的矩阵跟踪。

### MySQL 执行器恢复验收补充（2026-11-17）

- 完成 DSh 与 Codex runtime-tool MySQL 矩阵：调用者范围项目读取、需审批的 MCP 工具调用、权限撤销时取消、按调用者权限创建项目均通过；claim 竞争、runtime 离线、资源撤销场景也通过。
- 项目执行器通过 MySQL 验收：本地目录 in-place/worktree × DSh/Codex 4/4，GitHub worktree × 两个运行时 2/2，多 GitHub 仓库任务 × 两个运行时 2/2。执行结果未推送至上游仓库；成功后隔离工作树清理。
- 多仓库验收发现 Git clone/fetch 期间没有续租，长时间准备会让 45 秒租约过期。执行器现轮询心跳并能响应取消、终止 Git 子进程组；工作区与执行器专项 43/43 通过，多仓库 DSh/Codex 实测通过。
- MySQL daemon 取消、崩溃和重试验收通过：取消补丁可读，重试复用同一分支；daemon 崩溃后租约回收，内部 checkpoint 不显示在任务日志，重试会等孤儿 CLI 释放锁后继续 dirty worktree。
- 该次生产代码改动后的后端全量 MySQL 回归 **1172/1172 通过**（`-W error::DeprecationWarning -W always::ResourceWarning`，1610.189 秒）；`compileall`、`git diff --check` 通过。当前后端和前端服务均 active，健康检查 `consistent=true, issues=[]`，前端 HTTP 200。
- 以上补齐 MySQL 存储与当前列出的执行器路径验收；自动化完整组合、决策模型真实训练链、场景运行中断恢复，以及与 Mutica 的全部功能逐项对照仍未闭环，不能据此声称全量 parity。
- 后续校正：上一条将“场景运行中断恢复”列为未完成已过时。当前代码有运行租约/心跳、过期 run 重领、逐节点检查点及从持久化聊天消息恢复输出；在随机 MySQL schema 上 `test_orchestration_executor_chat_context` 与 `test_automation_executor` 共 **26 项通过**。仍无法保证外部模型请求与数据库提交之间 exactly-once，也不会在异步 run 完成后恢复已经结束的原调用轮次。
- 自动化熔断通知新增 Inbox 的“打开自动化 #ID”入口；UI 点击回调测试通过。收件箱与自动化页面定向回归共 **27 项前端测试通过**，TypeScript 检查通过；`git diff --check` 通过。
- 再次运行真实隔离 HTTP + MySQL 场景离线恢复验收：runtime 离线时 run 持久化为 `queued`，API 进程重启后 runtime 上线，run 恢复为 `succeeded`，返回 `SCENE_RESUMED_OK`，节点调用次数为 1。报告目录 `/tmp/agentflow-scene-offline-bhkqn281`；使用确定性本机 CLI shim，不代表模型质量验收。
- 微调页新增服务端只读预检：最多 1 秒检测 NVIDIA 显存或 Apple 统一内存，以及 LLaMA-Factory CLI（支持 PATH 和显式路径）。不向 API 响应暴露 CLI 的本机路径，预检与训练启动能力分开呈现。当前主机实际返回 Linux、未检测到 NVIDIA GPU、未找到 LLaMA-Factory CLI，服务端据实报告阻塞项；即使环境前置满足，平台训练任务执行链仍未接入。`test_finetune_runtime` 与决策 API 共 **25 项 MySQL 测试通过**，微调工厂页面 **15 项通过**，TypeScript、`compileall` 与 `git diff --check` 通过。

### 项目目录文件创建与 MySQL 单存储（2026-11-17）

- 存储唯一使用 MySQL：运行时、迁移、测试夹具和验收 runner 都拒绝 SQLite URL；代码中剩余 SQLite 测试只验证拒绝行为，较早日期的 SQLite 验收仅作为历史记录。
- 聊天显式请求格式：`创建文件到项目 42：docs/说明.md` 下一行 `需求：…`。小模型只生成 UTF-8 正文；服务端用当前聊天用户的项目权限、`project:write` 和绑定的本机执行器授权检查后，写入独立 MySQL 文件操作队列，不创建任务。无可用 in-place 执行器时保留下载文件并明确提示未写入。
- 执行器通过短租约领取操作，在项目目录内安全创建目录和文件；拒绝绝对路径、路径穿越、符号链接及不同内容覆盖。同内容重试幂等。聊天显示排队、执行、成功或失败状态，并保留文件下载回退。
- MySQL 队列表迁移为 `089_project_file_operations`。后端专项与迁移纪律共 **95 项通过**，包括安全创建、重试/租约、聊天解析、执行器回写和真实 HTTP 操作链；前端全量 **41 个测试文件 / 362 项通过**，TypeScript、生产构建、`compileall` 与 `git diff --check` 通过。真实 daemon 已重启，后端启动日志确认 089 已应用，`/api/health` 返回 `consistent=true, issues=[]`，前端 HTTP 200。
- 集成用例通过真实 FastAPI 路由、MySQL、执行器客户端和临时项目目录完成领取 → 创建嵌套 UTF-8 文件 → 完成回写 → 查询状态的完整链路；另外验证他人不可查与失效租约被拒。隔离测试没有写入用户真实项目目录。

### 当前 MySQL 浏览器验收复跑（2026-11-17）

- 使用脚本自动创建并销毁的随机 MySQL schema，真实启动 FastAPI、Vite 和 Chromium headless，登录后通过浏览器完成 **12 项流程**：团队创建/详情/执行配置、执行器注册与撤销、项目和项目任务、任务父子/项目/状态/日志详情、Agent 工作分页、场景画布保存和列表、评论 `@所有人` 编辑删除、移动端场景可读性。结果 `passed=true`，浏览器 console/HTTP errors 为空，截图位于 `/tmp/agentflow-browser-*.png`。
- 验收退出后确认随机 `af_test_*` schema 已清理；当前后端 `/api/health` 为 `consistent=true, issues=[]`，前端 HTTP 200。
- 该浏览器流程不覆盖决策模型真实训练与模型版本门禁；评测服务端链路仅覆盖 12 条冒烟样例，AC-C1 要求的公开基准子集与用户回放样例、版本登记/回滚、`/决策模型` 命令入口仍未完成，跨用户与自动化交叉权限矩阵也需继续补足。

### 本机目录执行器真实 DSh / Codex 复验（2026-11-17）

- 当前 checkout 分别启动隔离 MySQL + FastAPI + runtime daemon，以真实 DSh 与 Codex CLI 对临时 in-place 项目执行任务：两者均实际修改 `README`，run 为 `succeeded`，executor 注册/排队领取/目录绑定/越权补丁拒绝/锁与工作区清理检查全通过。
- DSh 报告 `/tmp/agentflow-project-executor-gicgdvwt`；Codex 报告 `/tmp/agentflow-project-executor-qti5994x`。仅修改临时项目目录，不触及用户真实 checkout 或远端仓库。
- 评测进展：增加 owner/domain/opt-in 校验、用户私有冻结补充集、评测集 ID 入队快照、从批次基座和 LoRA 产物分别启动 loopback 推理、服务端计算三指标并持久化的链路。用户样例目前是手工录入，不是从历史运行选择；页面注明 12 条内置集仅是冒烟集。模型生成概率分布而非返回 token logprob，ECE 仅代表模型报告置信度。缺公开基准、历史样例选择、可信概率证据和真实模型运行，故 AC-C1 仍未完成。

### 本机微调任务执行链（2026-11-17）

- 微调批次现可经 owner/域授权/域内脱敏数据快照/硬件与 CLI 预检后进入 MySQL 持久队列；后台单并发 worker 原子领取并调用本机 LLaMA-Factory CLI，不经 shell。训练输入与日志保存在 owner 隔离、权限受限的本机目录，子进程不继承数据库/加密密钥环境变量；中断批次在服务启动后标记失败，允许显式重试。训练产物路径不通过 API 返回。
- 通过假 CLI 验证从队列到训练配置生成、进程执行、adapter 产物识别和状态落库；10 项 MySQL 定向测试通过，前端专项测试与 TypeScript 检查通过。后端服务已重启并实际应用迁移 088；MySQL `/api/health` 返回 `consistent=true, issues=[]`，前端返回 HTTP 200。
- 当前真实机器没有可用 NVIDIA 工具，也没有 LLaMA-Factory CLI；故不能声称已完成真实模型训练或评测。当前评测代码只可由安装该 CLI 与模型依赖的主机实际运行；AC-C1 公开基准+用户回放样例、模型版本登记/切换/回滚与对话入口仍未完成。此处不自动安装训练引擎，符合 AC-E4。

### Mutica 自动化 `run_only` 任务执行对齐（2026-11-17）

- 对照 Mutica `dispatchRunOnly`：`run_only` 创建 Agent 内部任务并入任务队列，但不创建独立 issue。AgentFlow 之前把它直接发成普通自动化对话，导致看不到任务详情、执行日志和任务状态，属于明确语义差异。
- 现改为创建带 `automation_run_id` 的普通任务并走现有任务派发 worker；自动化运行记录保存 `task_id`，直到任务成功、失败、取消或阻塞后才进入对应终态。任务已创建后 runtime 转离线时 Agent 任务保持 queued，在线后继续；任务树活跃时自动化 stale-run 恢复不会误判超时。**2026-11-16 的初次实现还把“触发时已离线”的 run_only 排队了；该细节在本次源码对照后已纠正，见下节。**
- 恢复窗口覆盖任务已提交但 AutomationRun.task_id 尚未提交、以及任务已创建但工作项 run 尚未入队：重试复用唯一 `automation_run_id` 任务并补齐唯一派发，不重复建任务或 run。旧版自动化聊天消息 ID 仍走兼容读取路径。
- 自动化页和列表模式文案已修正，明确 `run_only` 会创建并派发 Agent 任务；运行历史“打开任务”入口可直达任务详情。`test_automation_executor` **15 项 MySQL 测试通过**，涵盖正常任务执行与结果回写、成功/失败/取消状态、离线排队、 stale-run 防误判和崩溃窗口恢复。前端自动化页面 **20 项通过**，TypeScript 检查通过。
- 历史离线恢复 HTTP 验收通过：runtime 离线时 `run_only` 创建并链接 queued Agent task，服务重启后在线执行。该结果覆盖“运行时离线排队”的 AgentFlow 旧语义；Mutica 源码要求触发时已离线的 `run_only` 记为 skipped，因此该旧验收不再作为当前 parity 证据。
- DSh 与 Codex 本地 CLI 的真实 HTTP + 隔离 MySQL 验收均 **15 项通过**，分别包含 `real_dsh_automation_runbook_execution` 和 `real_codex_automation_runbook_execution`；报告分别为 `/tmp/agentflow-real-acceptance-dsh.json` 与 `/tmp/agentflow-real-acceptance-codex.json`。自动化/任务派发/团队 MySQL 回归 **89 项通过**，自动化页 **20 项通过**，TypeScript 检查通过；`compileall`、`git diff --check` 通过。此前的自动化验收记录是旧版“直接对话”语义，不能作为新任务路径的真实 CLI 证据。

### Mutica 自动化离线准入差异修正（2026-11-17）

- 对照 Mutica `server/internal/service/autopilot.go` 的 `dispatchRunOnly`、`shouldSkipDispatch` 和 `TestAutopilotDispatchSkipsWhenRuntimeOffline` / `TestAutopilotCreateIssueDispatchCreatesIssueWhenRuntimeOffline`：触发时 Agent runtime 已知离线，`run_only` 必须记录 `skipped` 且不创建任务；`create_issue` 则创建可跟踪任务，待 runtime 上线执行。若 run-only 通过准入后 runtime 才离线，已有任务仍可排队恢复。这与聊天消息、场景离线排队是不同业务门禁。
- AgentFlow 此前两种模式都会排队，造成 `run_only` 离线行为与 Mutica 不同。现在 `execute_automation_run` 在新 run-only 任务创建前检查注册 runtime；已离线则结束为 `skipped`，写明门禁原因，不计入 failed 熔断样本。已有任务（即 runtime 在检查后才离线）继续走原恢复队列。`create_issue` 路径不受这项门禁影响。
- RED→GREEN：将既有离线测试从“排队后恢复”改为要求 run-only 无任务并 `skipped`，修复前失败（实际状态 `running`），修复后通过；另新增 create_issue 离线时创建任务并保持 WorkItemRun queued 的对照回归。
- 自动化执行器和触发 API MySQL 专项 **46 项通过**，新增模式对照测试 1 项通过；隔离 HTTP + MySQL + 两次 API 进程启动 + 确定性 DSh CLI 验收通过：离线 run-only 为 `skipped`、无 task；离线 create_issue 保留 queued task，重启并上线后执行一次、返回 `AUTOMATION_RESUMED_OK`。浏览器/console 错误不适用于此服务端语义验收；自动化触发/撤权/并发整体矩阵仍未完成。

### 决策模型置信阈值可调（2026-11-17）

- 决策模型目录此前只显示阈值，没有编辑入口；虽然注册 API 能接受阈值，已登记模型没有更新接口，违反 AC-A2 的“管理员可调”。现增加 owner/admin 可见的阈值更新 API 与每模型编辑控件，服务端只接受有限数值 `[0, 1]`，非法值不写入，更新记入审计日志。
- 新增 MySQL API 测试先复现端点 404，再验证合法更新、越界/非数值/布尔拒绝及跨用户 404。决策模型与路由相关后端 **59 项通过**；决策模型页面 **17 项通过**，TypeScript 和生产构建通过。同期全后端 MySQL 基线回归 **1194 项通过**；浏览器隔离验收 **12 项通过**。
- AC-A2 的阈值配置入口已闭环；校准数据实际训练、微调版本登记/晋级/回滚和`/决策模型`对话命令仍未实现或验收，不据此认定决策模型需求完成。

### 简单任务生成并交付文件（2026-11-17）

- `simple_task` 白名单新增显式格式 `建文件：文件名.md` 换行 `需求：...`（也接受“创建文件”和“用途”写法）。服务端只允许纯文件名及 `.txt/.md/.json/.csv/.html/.css/.js/.ts/.py/.yaml/.yml/.xml/.sql/.sh` 文本扩展名，拒绝路径、目录穿越、超长需求和空内容；模型响应必须是仅含 `content` 的 JSON 对象，正文限 30,000 字符并拒绝 NUL。审计只保留输入哈希，不写入文件内容。
- 成功后内容作为私有会话消息中的可下载 UTF-8 文本附件交付；没有项目路径时不会写入服务器或项目目录，也不创建任务。失败时按现有策略交给 Agent 运行时生成回复，并保持工具权限关闭，不能借此扩大文件写权限。
- `test_simple_task_decisions` + `test_simple_task_chat` **12 项 MySQL 测试通过**；ChatWindow **14 项通过**。完整前端 **41 个测试文件 / 361 项通过**，TypeScript 检查、生产构建、`compileall` 与 `git diff --check` 通过。干净环境下后端全量 **1202 项通过（1624.066 秒）**；首次从部署环境启动时有 3 个 L0/Judge 测试受部署变量污染而失败，清理运行环境后相关 31 项及全量均通过。MySQL 测试 runner 现只传递临时测试库 URL 和基本进程环境，并有 1 项环境隔离测试通过。后端重启后 `/api/health` 为 `consistent=true, issues=[]`，后端与前端 HTTP 均返回 200。
- 此实现满足聊天中生成并交付文件的窄白名单；如需直接写入项目工作区，仍须经项目成员权限与对应本地执行器安全写回协议，不能将聊天附件等同于项目内文件修改。

### 微调版本登记、切换与回滚（2026-11-17）

- 新增 MySQL `decision_model_versions` 版本账本，记录批次、基座、LoRA 配方、数据集指纹、评测报告和部署配置快照。首次切换会自动保留原生产模型为基线；版本响应不返回加密凭据或本机产物路径。
- 仅域 Owner 可对其当前实际被路由选中的健康模型登记版本。登记与晋级时服务端重新检查域授权、私有产物文件、最新完成的评测报告和三指标门禁，并探测端点是否接受候选模型名；排队重评、越权、跨域、未服务名称和未选中模型均拒绝切换。晋级与回滚原子更新 `DecisionModel`，所以现有路由直接使用新版本。
- 微调工厂增加版本卡片与登记、切换、回滚操作，展示指纹、基座、指标和生产状态。AgentFlow 不会自行加载或部署 LoRA；用户需先在现有兼容端点部署产物。当前主机缺 LLaMA-Factory CLI，未做真实模型训练或端点运行验收。
- 版本/API 与迁移专项 MySQL **10 项通过**（含迁移幂等、域/用户隔离、端点探测拒绝、过期评测门禁、实际路由选中模型切换和回滚）；微调工厂页面 **21 项通过**，TypeScript、production build、`compileall` 和 `git diff --check` 通过。后续评测专项包含这些覆盖，共 24 项通过；最终代码全量结果见下文。
- 此实现关闭 AC-B5 的版本账本和服务端状态转换部分；历史运行回放、LLaMA-Factory 真实运行环境，以及 `/决策模型` 对话命令仍未完成，故决策模型整体仍是部分实现。
- 后续接入固定 BoolQ 公开验证子集时，MySQL worker 回归抓到子集指标错误地接收完整评测结果映射；修正为按样例 ID 分别计算总体、BoolQ 与冒烟集指标，并更新基线一致率断言。评测、版本及迁移专项共 **24 项通过**；前端 UI 定向 **23 项通过**，TypeScript 和 production build 通过。最终代码的全后端 MySQL 回归 **1238 项通过**（1687.020 秒；DeprecationWarning 作为错误、ResourceWarning 全量显示）。
- 最终改动后的前端全量为 **41 个测试文件 / 368 项通过**。独立临时 MySQL + FastAPI + Playwright 验收 **12 个流程通过**，console/HTTP errors 为空，覆盖登录、团队与执行器、项目任务分页/详情、评论编辑删除、Agent 工作分页及场景画布桌面/移动布局（脚本输出 `passed=true`）。

### 决策模型聊天命令真实浏览器验收（2026-11-17）

- 扩展 `scripts/e2e/browser_flow.cjs`：登录真实隔离应用、创建 CLI Agent、打开对话中心发送 `/help`，确认帮助内容在聊天消息中返回、run 状态已完成，且没有等待离线 CLI；这验证命令在 runtime 离线时仍由平台完成。原浏览器套件其余团队、执行器、项目任务分页与详情、评论、Agent 工作分页、场景画布和移动布局流程一并复跑。
- 首次运行暴露测试定位器误把左侧会话预览和右侧消息当成同一个元素；收紧到 `.chat-messages` 并按运行状态标签断言后，隔离 MySQL + FastAPI + Vite + Chromium 浏览器验收 **13 项流程通过**，console/HTTP errors 为空（`passed=true`），新增截图 `/tmp/agentflow-browser-decision-chat-command.png`。
- 同期当前工作区后端完整 MySQL 回归 **1247 项通过**（1705.381 秒，DeprecationWarning 按错误处理、ResourceWarning 全量显示）；前端全量测试、TypeScript 检查及 production build 通过。SQLite 不参与运行或测试存储，浏览器验收使用随机临时 MySQL schema 并在退出时清理。
- AC-D1 的 `/help`、推荐、登记、状态、域 Owner 开启后的微调/评测命令已有服务端 MySQL 回归；本次浏览器实际发送并验证 `/help`。决策模型仍未整体完成：AC-C1 从历史运行挑选用户回放样例、可信 token-logprob 校准及真实 LLaMA-Factory/兼容推理环境验收仍开放；自动化/权限交叉矩阵与其他 Mutica 未完成项继续跟踪。

### 评测集历史运行选择与域隔离（2026-11-17）

- 微调工厂新增历史样例选择：仅查询当前用户所选域、已完成的 Web 分诊 `ChatRun`；输入在返回页面前通过训练数据使用的 PII/凭据脱敏器处理。旧模型 intent/confidence 只展示为线索，默认不选中，必须由域 Owner 为每个样例重新选择人工金标，才可加入私有冻结评测集。
- 评测集新增 `domain_id` 和 MySQL 迁移 `093_domain_scoped_decision_eval_sets`。历史评测集仅在 Owner 恰好只有一个域时自动回填；多域或无域数据保持未绑定，页面提示后由 Owner 明确选域绑定。创建、读取历史候选、绑定旧集和入队评测均重验 owner/domain/opt-in，worker 只接受同域冻结集，防止同一用户跨域混用。
- 后端评测与迁移 MySQL 专项 **16 项通过**，覆盖跨域拒绝、越权拒绝、PII 脱敏、旧预测不作为金标、旧集单域回填/多域保留及绑定门禁；前端微调页 **25 项通过**，TypeScript 检查通过。隔离 MySQL + FastAPI + Chromium 浏览器验收 **14 个流程通过**，实际读取候选、检查脱敏、人工选不同于旧模型提示的类别并创建域绑定冻结集；无 console/HTTP errors。截图 `/tmp/agentflow-browser-finetune-history.png`。
- 本项完成 AC-C1 中“用户勾选回放样例”的历史来源入口；真实模型 logprob 校准和本机 LLaMA-Factory/兼容推理训练仍受当前主机环境限制，决策模型整体及全项目 Mutica 对齐仍未完成。

### 评测域隔离最终 MySQL 回归与部署验收（2026-11-17）

- 在最终工作区执行完整后端 MySQL 回归：**1251 项通过**（1723.172 秒，`DeprecationWarning` 作为错误、`ResourceWarning` 全量显示）。前端全量 **41 个文件 / 371 项通过**、TypeScript 检查、production build，以及 `compileall`、`git diff --check` 均通过。
- 隔离 MySQL + FastAPI + Vite + Chromium 浏览器验收 **14 项流程通过**，包含离线 Agent 的 `/help`、历史分诊输入脱敏、人工金标、域绑定评测集、团队/项目任务分页与详情、场景桌面及移动布局；浏览器 console/HTTP errors 为空。
- `agentflow-backend.service` 重启后已应用 `093_domain_scoped_decision_eval_sets`，健康检查 `consistent=true, issues=[]`，前端 HTTP 200。测试 runner 自动清理本轮临时库；另确认并清理一个无进程、无连接的旧中断测试 schema，最终无残留 `af_test_*` schema。
- 运行、迁移、测试与浏览器验收数据库均为 MySQL；仓库没有 SQLite 驱动依赖、运行分支或第二套测试存储。决策模型真实 LLaMA-Factory/兼容推理环境及可信 logprob 校准仍未验收；自动化/权限交叉矩阵和其他 Mutica 未完成项继续开放。

### 自动化 Webhook/API 并发幂等修复（2026-11-17）

- 并发回归先复现了同一 Idempotency-Key 两个请求都通过“先查后写”，各自创建 AutomationRun 的缺陷。现对同一自动化行做 MySQL `SELECT ... FOR UPDATE`，幂等记录查询使用 locking read，保证 MySQL REPEATABLE READ 下等待方读取到获胜投递。
- 接受投递记录和 queued run 现在在同一个数据库事务内提交，避免进程在两个提交之间中断后留下“已接受投递但没有运行”的窗口。Webhook/API 两个入口都覆盖；既有键口径保持不变：有 Idempotency-Key 时以它判重，只有缺少该键时才用 GitHub Delivery ID。
- 修改前并发 Webhook 回归得到两个 `202`，修改后 Webhook 与 API 并发用例各只得到一个 `202 accepted` 和一个 `200 duplicate`，数据库各自仅有一个 run。修正键优先级后，4 个定向用例通过（Webhook/API 并发、顺序重放、Delivery ID 与 Idempotency-Key 优先级）；完整回归也包含自动化执行器及全部 Webhook/API 测试。
- 最终完整后端 MySQL 回归 **1253 项通过**（1881.516 秒，`DeprecationWarning` 视为错误、`ResourceWarning` 全量显示）；`compileall`、`git diff --check` 通过。后端服务重启后 health `consistent=true, issues=[]`，前端 HTTP 200；验收 runner 已清理临时库，无 `af_test_*` 残留。
- 这关闭了一个明确的重复派发竞态，不代表自动化所有 trigger/concurrency/revocation 组合或全项目 Mutica 行为都已验收；其余差距继续按上面的覆盖率与未完成项跟踪。

### 自动化过期运行恢复的多副本竞争（2026-11-17）

- MySQL 并发回归复现：两个恢复 worker 同时读取同一条 `running` 的过期 schedule run，并各自报告恢复成功（结果计数之和为 2）；同一条计划运行的退避次数因此可能被多个副本重复结算。
- `recover_stuck_runs` 现按 run ID 顺序以 `SELECT ... FOR UPDATE` 锁定至多 200 条过期运行，并刷新当前读到的 ORM 状态。另一个副本等待锁释放后会重新判断 `status == running`，已由先行副本转态的记录不再重复处理。
- RED→GREEN：修复前 MySQL 并发测试失败（恢复计数 2）；修复后并发测试、同 run 有界退避及 Webhook stale run 不自动重放 3 项通过。自动化执行器与触发 API 合并回归 **46 项通过**。
- 这修复的是过期状态扫描/结算竞争，尚未覆盖自动化执行中外部副作用 exactly-once、运行中撤权、取消与 schedule/webhook/API 交错、跨多 worker 真实 CLI 同时执行等组合；不代表自动化或全项目 Mutica parity 完成。
- 修复后 MySQL 后端全量回归 **1254 项通过**（`DeprecationWarning` 视为错误、`ResourceWarning` 全量显示；1928.927 秒）。本轮前端全量 **41 文件 / 371 项通过**，TypeScript 与 production build 通过；`compileall`、`git diff --check` 通过。验收后 `af_test_*` 临时 schema 数为 0；当前服务 active，health `consistent=true, issues=[]`，前端 HTTP 200。

### 任务多选与批量更新入口（2026-11-17）

- 对照 Mutica `BatchActionToolbar`：AgentFlow 原任务看板虽支持多维筛选和服务端分页，但列表/看板没有多选和批量更新入口，是任务管理功能差异。本次在列表当前页和看板当前过滤结果增加多选、全选与批量工具条，可批量改七状态、优先级、截止日期，并从用户/Agent/活跃团队目录批量指派。新增批量删除，采用显式二次确认。
- 后端 `POST /api/tasks/batch` 对整组选中项先检查可见性、管理权限、状态转移、负责人范围与显式启动条件，再落更新；批量启动先逐项调用既有 `dispatch-preview`，只对实际可派发项建立 run，其他任务只登记负责人。最大批量数为 100。新增 `POST /api/tasks/batch-delete` 与 `DELETE /api/tasks/{task_id}`：整组预检可见性和管理权限后删除；删除任务会清理评论、状态事件、提醒和订阅，解除未删除子任务的父级关联，取消排队运行并请求停止运行中的执行。
- 运行生命周期：删除任务后保留运行记录和活动租约，直到执行器完成取消确认；`executor_queue.heartbeat` 允许已删除任务的取消中 run 继续续租和回执，但仍拒绝没有取消标记的孤儿运行。避免先删任务导致远程执行器无法看到取消请求，run 永久停留在 `running`。
- RED→GREEN：删除详情前端测试曾因断言旧文案失败，更新为与确认框实际语义一致后通过。前端任务详情、任务看板/批量操作定向套件 **38 项通过**，TypeScript 检查通过。MySQL `tests.test_collab` + `tests.test_executor_claims` **58 项通过**，覆盖混合越权批量拒绝不产生部分删除、评论/状态事件清理、子任务解绑、排队 run 取消，以及远程执行器收到取消并确认后释放租约。`git diff --check` 通过。
- 已处理一次 systemd 与旧手动 Uvicorn 进程争抢 8000 端口的问题，现由 `agentflow-backend.service` 加载当前代码；`/api/health` 返回 `consistent=true, issues=[]`。本轮隔离 MySQL + FastAPI + Vite + Chromium 浏览器验收 **15 项流程通过**，包括任务详情二次确认删除、收到 `204` 并返回项目任务上下文，console/HTTP errors 为空（`passed=true`）。前端全量 **41 个测试文件 / 374 项通过**，TypeScript 检查和 production build 通过；后端协作任务与 executor claims **58 项 MySQL 测试通过**，另新增一个批量删除 ID 边界回归通过（此前已复现 `true` 被误当作整数任务 ID）。
- 批量删除列表操作已由 DOM 测试和后端 MySQL 集成测试覆盖，真实浏览器流程目前只覆盖单项删除。批量指派的端到端运行创建与团队派发尚未验收。此项只关闭任务批量删除/单项删除与取消生命周期的一处差异，不代表 Mutica 任务功能整体或全项目对齐完成。

### 删除自动化任务时同步结束父运行（2026-11-17）

- 在任务 × 自动化跨模块核查中发现：删除 `run_only` 自动化生成任务会清空 `AutomationRun.task_id`，但不会结束仍为 `running` 的父 AutomationRun，之后也无法再通过任务终态协调器关闭它。
- MySQL RED 回归先复现父运行仍停留在 `running`。删除时现按 `AutomationRun.task_id` 与 `WorkItem.automation_run_id` 双向找到关联账本，解除任务链接；父 run 若为 `queued/running` 则写为 `cancelled`、保存删除原因与完成时间。已完成历史运行只解除悬空任务链接，不改终态。前一轮额外发现批量删除将 JSON `true`/小数强制转整数的误删边界，也已改成严格整数校验。
- `tests.test_collab`、`tests.test_executor_claims`、`tests.test_automation_executor` MySQL 合计 **77 项通过**；包含新跨模块取消回归、异常 ID 不误删、远程执行器取消确认和自动化 run-only 创建/终态闭环。该项修复任务删除与自动化运行历史的一致性，未关闭全部自动化触发/并发/撤权矩阵。

### 自动化协作者与运行发起人权限隔离（2026-11-17）

- 对照 Mutica `autopilots.md` 和 `AddAutopilotCollaborator` / `RemoveAutopilotCollaborator`：授权人可编辑、触发和管理触发器，但不能再授权/撤权；授权名单仅自动化拥有者或管理员可改。自动化仍按 AgentFlow 的私有资源默认值处理，没有把 Mutica 工作区内的读取权限扩大成全站可见。
- 新增迁移 094：MySQL `automation_collaborators` 授权账本；触发器记录创建者，运行记录保存 `requested_by_id`。Run now、schedule、webhook、API trigger 都将人类发起人写入运行行。执行器取队列时重新校验用户有效性与当前自动化访问权，再以该人的权限检查 Agent/团队调用、创建/派发任务和建立自动化对话。授权撤销后尚未执行的 run 会因门禁失败结束；历史空发起人兼容为自动化拥有者。
- API 增加协作者候选用户、查看名单、添加和撤销入口；治理页显示规则管理、运行门禁、协作者授权三条权限轴，并提供用户下拉选择。没有通过 AgentFlow 自动化权限借用拥有者身份。
- RED→GREEN：先用 MySQL + FastAPI 实测添加协作者端点缺失为 404；实现后自动化中心、执行器及迁移专项 **78 项通过**，随后更新后的自动化中心 **32 项通过**（含排队后撤权不得执行），API trigger originator 定向回归另 **1 项通过**。自动化页面 **21 项通过**，`npm run typecheck` 与 production build 通过；`compileall`、`git diff --check` 通过。
- 尚未实现单独 Viewer 授权；协作者是写/运行授权。尚未完成自动化模块的完整撤权时序、webhook/schedule 多 worker 同时触发、执行中撤权和副作用 exactly-once 矩阵，因此这一差异修复不代表自动化或整个 AgentFlow 已与 Mutica 全面对齐。

### 任务状态与改派的单次自动派发（2026-11-17）

- 对照 Mutica `server/internal/service/issue_trigger.go`：派发由最终 issue 变更统一判定；创建/真实改派作为一个触发事件，或从 backlog 转到可执行状态作为一个触发事件。批量同时受理并改派时，应使用最终负责人只入一次队；负责人没变或分诊状态没变，不应重复触发。
- AgentFlow 原批量接口先按旧负责人处理状态转换，再按新负责人处理指派，可能生成两个 run。现在先完成批量字段写入，之后只按一个最终事件入队；单项重复指派、小队/团队无变化时不再重复调用其派发副作用；重复设置 triaged 不再重新入队。派发预览复用同一“负责人是否改变”门禁。
- MySQL RED→GREEN：新增三个服务端回归，修复前均失败，现均通过。任务派发相关 `tests.test_v25_assign_run` **39 项通过**；再验证预览重复指派门禁 **1 项通过**。`compileall` 和目标文件差异检查通过。
- 与评论/通知、父子任务和执行恢复组合后，曾发现重复指派 no-op 连带吞掉已读通知复活；将去重边界收回派发入口，保留服务层通知语义。修正后 `test_child_completion_wakeup`、`test_collab`、`test_v25_assign_run`、`test_execution_recovery` 合计 **97 项 MySQL 测试通过**。
- 该项对齐任务写入口的去重与批量合并语义；评论唤醒、子任务依赖调度、取消/重试竞争及完整任务状态矩阵仍需继续核对 Mutica 源码和 MySQL 行为，不能据此认定任务域整体对齐。

### 多实例任务运行恢复互斥（2026-11-17）

- 对照 Mutica `server/internal/service/task.go` 的任务 claim、失败回收和 lease 清理，核对 AgentFlow 多后端调度循环：每个实例都会扫描并回收过期本地 run 与远程执行器租约。此前远程租约扫描没有行锁；两个实例可能同时结算同一租约，第二次删除已消失的租约并产生 SQLAlchemy 警告，也可能与执行器续租/领取恢复竞争。
- 过期远程租约和本地 stale run 现以 MySQL `SELECT ... FOR UPDATE SKIP LOCKED` 领取回收权。并行实例各自只处理自己锁定的行；远程租约终态事件与 run/lease 变更在同一事务提交。
- 并发 MySQL 回归用屏障让两个回收器同时扫描同一过期租约，验证回收计数为 `[0, 1]`、只出现一个 failed 事件且无 ORM 警告。恢复、执行器领取和派发循环专项 **27 项通过**。
- 仍需验证租约过期与执行器续租、取消确认、进程退出在更多交错顺序下的压力矩阵；此修复限于回收器多实例互斥，不代表任务执行生命周期已全部与 Mutica 对齐。

### 子任务阶段与父任务阶段唤醒（2026-11-17）

- 新增 MySQL 迁移 `095_work_item_child_stages`，给 `work_items` 增加 nullable `INT stage`；顶层任务拒绝设置阶段，子任务创建、单项编辑和批量编辑均支持正整数或清除。父任务删除并解除子任务关联时同步清空 stage。
- 子任务详情以分页列表展示阶段分组，进度汇总按当前用户全部可见子任务计算，而不是只计算当前页； done、cancelled、open 分开统计。未分阶段兄弟在显式阶段模式下单独展示且不参与阶段屏障；没有显式阶段时延续原有全体子任务屏障。服务端不自动启动后续阶段。
- 单项更新和批量状态更新统一走最终阶段快照；批量跨阶段终态更新每个父任务最多生成一个汇总 run，run 幂等键包含父任务和关闭前沿的终态事件快照。重开后再次终结可形成新一轮屏障。
- 验证：迁移、协作、任务 API 和派发 MySQL 专项 **226 项通过**，其后新增的阶段权限隔离回归再通过 **1 项**；最终阶段相关 MySQL 回归 **21 项通过**；前端全量 **41 个测试文件 / 377 项通过**；TypeScript typecheck、production build、`compileall`、`git diff --check` 通过。当前服务数据库已应用迁移 095，`work_items.stage` 为可空 INT，后端 `/api/health` 返回 `consistent=true, issues=[]`，后端与前端 HTTP 均为 200。
- 真实 HTTP + 隔离 MySQL + 本机运行时：DSh **18/18**、Codex **18/18**。两者都验证了阶段 1 完成唤醒父 Agent 而阶段 2 保持 backlog、人工推进阶段 2 后父任务再次执行、跨阶段批量关闭只生成一条成功父 run；报告分别记录 schema `af_test_3143806_b7702cba60` 与 `af_test_3146414_dcf26de4ce`，进程退出自动删除测试 schema。报告文件：`/tmp/agentflow-real-acceptance-dsh.json`、`/tmp/agentflow-real-acceptance-codex.json`。
- 本轮无浏览器插件可用，环境也未安装 Playwright/Chromium，因此未生成实际浏览器截图；使用 377 项前端测试、类型检查和生产构建验证交互与渲染结构。全项目的 Mutica 功能对齐仍是部分完成；自动化触发/撤权全矩阵、决策小模型训练与校准、多执行器分支流转、场景/自动化恢复压力矩阵和完整审批/技能/MCP 验收仍在总对齐清单中。

### 并行对齐增量（2026-11-17）

- **schedule 停机补偿**：自动化调度在最近 45 分钟内反向查找最新 UTC cron occurrence；计划时刻复用 `(trigger_id, schedule_slot)` 唯一键，多 worker 只能创建一次；trigger 创建前与超出窗口的计划不补发。旧实现的 catch-up 用例先 RED（0 条），修复后 schedule 专项 5 项及 `test_automation_executor + test_automations_v2` 隔离 MySQL **54 项通过**，目标文件 `py_compile` 通过。
- **场景 lease fencing**：节点 checkpoint 提交前锁定并校验当前 `lease_owner`/lease 时限，场景终态用 owner 与时限条件 CAS。旧 worker 失租后不能覆盖新 worker 结果。场景执行器隔离 MySQL **17 项通过**，覆盖接管竞态、陈旧终态拒写、离线队列、崩溃恢复与稳定消息复用；无迁移。
- **决策模型 AC-A5 备用端点**：路由与对话分诊在已绑定用途的本地模型发生 HTTP/传输故障时才尝试同 owner/domain 下已健康的 cloud 备用；低置信只按 AC-A2 处理路由，分诊低置信回普通对话，畸形模型输出不触发传输备用。fallback 的 `source=cloud_api_fallback` 写审计与分诊消息元数据。决策推理/分诊 20 项、登录态路由 HTTP 4 项 MySQL 测试通过。
- **MCP 审批绑定工具定义**：一次性审批摘要现在包含远端工具 name、description、input schema 和 annotations。批准后远端定义漂移会原子失效旧审批、返回新的待批请求且不执行工具；定义未变时保持既有一次性消费。MCP 专项 5 项、合并工具协议回归 10 项 MySQL 测试通过。
- **项目成员记忆读取**：私有 MemorySpace 只有在 owner 与 project owner 一致、仍挂载于当前 Agent、调用者通过项目 `can_use_project`（owner/member/admin）时进入执行上下文；公开 Agent 不会绕过项目成员授权，撤权/移除挂载在下一次调用生效。`test_agent_execution_context` 隔离 MySQL **10 项通过**。
- **任务活动时间线**：新增 `GET /api/tasks/{id}/timeline?limit=50&offset=0`，只汇总持久状态事件、评论、任务运行及运行执行日志，按发生时间与稳定 ID 分页，并沿用任务可见性；内部 `workspace_checkpoint` 不展示。没有持久指派历史，因此不生成虚假的改派事件。时间线 API 专项 2 项、与协作/派发/执行事件联动 **94 项 MySQL 测试通过**；TaskDetail 在现有执行日志侧栏展示状态/评论/运行/执行，支持加载更多。前端定向 **19 项通过**，typecheck/build/diff-check 通过。
- **任务筛选和看板分页**：任务列表/看板接通现有 API 筛选，包括负责人类型及具体负责人、项目、状态、优先级、截止、受理状态、归档和排序；看板七个独立状态列分别用服务端分页，显示 API total，不再靠最多 500 条客户端集合推算。定向 **15 项通过**，typecheck/build 通过。
- **集成复验**：以上 backend 模块合并运行的隔离 MySQL 回归 **209 项通过**。首次全前端回归发现 `collab-pages` 旧 mock 忽略 `/api/tasks?status=...` 并把同一批任务重复返回；检查实际请求后更新测试 mock 以模拟真实服务端筛选，相关 9 项通过，随后全前端 **41 个文件 / 380 项通过**。此为夹具修正，不改任务列表生产逻辑。
- **真实浏览器验收**：Browser 插件未在工具清单中；按 frontend-testing-debugging 的 Playwright fallback 使用仓库的隔离验收 runner、npm cache Playwright 与 Chromium。首次脚本复验找到旧子任务 DOM selector，改为当前 `.task-child-row > .task-child-open` 后全流程通过；追加任务时间线作者和全局负责人筛选/切换列表验收后再次通过 **17 项流程**，console/pageerror 与非预期 HTTP errors 均为空。截图位于 `/tmp/agentflow-browser-task-activity-timeline.png`、`/tmp/agentflow-browser-task-assignee-filter.png` 等路径；MySQL schema 由 runner 隔离创建并清理。
- 以上不是全项目 parity 结案：完整后端本轮 MySQL 全量回归正在执行；labels、workspace custom properties、saved views 仍未实现；自动化撤权交错和 exactly-once、多执行器分支流转及决策模型真实训练/概率校准仍需后续覆盖。当前目标继续 active。
- 新增只读会话审计：AgentFlow 新会话首条消息后标题仍固定为「新对话」；Mutica 按首条用户消息生成同语言标题，并保护用户手动改名。该项属于已有对话能力，不是用户延后的蜂群/多模态需求；全后端回归完成后补 MySQL/API 与浏览器用例（生成、rename 后不覆盖、失败/命令行为及用户隔离）。

### 全量覆盖矩阵审计：团队与小队持久实体仍未统一（2026-11-17）

- 当前 `Team` / `TeamMember` / `TeamAgentMember` 和 `Squad` / `SquadMember` 并行存在（`backend/models/teams.py`）；路由同时有 `/api/teams/*` 与 `/api/squads/*`。迁移 041 将 Squad 复制到 Team，迁移 043 及 `team_service.team_for_squad` 又以 name + leader 或 slug 推测关联，缺少永久、唯一的来源映射。若旧小队与手工团队重名/同 leader，可能误关联；若不满足推测条件，可能从团队清单不可见。
- 这是用户已明确要求“团队与小队功能、权限、维度全合并”的实际未完成项。下一步需以稳定 ID 映射为基础，把旧小队成员/领导者/owner/归档/规约与任务、自动化引用全部迁入唯一团队权限源；兼容旧链接/API 只能做代理，不能继续双写授权实体。需要对重复名称、重复 leader、改名、历史任务、automation owner 引用及权限撤回逐项做 MySQL 迁移和浏览器验收。
- 其余只读覆盖审计确认：项目/任务主要操作已有路由与 UI，但子任务阶段唤醒及执行日志仍需真实端到端覆盖；对话与 task/daemon run 生命周期模型不同；场景是 AgentFlow 自有 DAG，不直接对应 Mutica autopilot；审批是逐次用户审批 vs Mutica 插件管理员授权，语义不同须列清，不以页面存在判等价；知识空间与 Mutica project repo/skills 也不是同一实体。新增蜂群/多模态/外部连接器不属于本阶段。
- 该审计为静态源码与测试范围核查，不能作为全功能已验收证据；团队/小队持久模型缺口和其余生命周期端到端矩阵完成前，不宣称全项目 Mutica parity。

### 对话标题与手动重命名（2026-11-17）

- AgentFlow 首条消息后的会话标题现在和 Mutica `deriveChatTitle` 一致：取第一个非空行、移除常见 Markdown 标记/代码片段、链接保留可读文字、空白折叠并限制 30 个 Unicode 字符（含省略号）。后续消息不覆盖已生成或手动修改的标题；对话所有者可从会话行内重命名，其他用户返回 404，跨用户/公开 Agent 会话列表按用户隔离。
- 后端 MySQL 标题测试 **4 项通过**；ConversationList、ConversationCenter 和 chat store 定向前端测试 **19 项通过**；两个结果均已验证退出码 0，TypeScript 与 `git diff --check` 通过。全量后端、前端及真实浏览器回归待当前批次集成完成后复跑。

### 自动化请求者与 Run now 幂等（2026-11-17）

- queued AutomationRun 缺失、为空或无效的发起者现在 fail closed，不回退成自动化 owner；schedule、webhook、API 入口不再把空 creator 伪造成 owner。手动 Run now 支持 `Idempotency-Key`，MySQL 唯一键限制每个 automation/key 只创建一个 run；同键并发请求返回获胜 run，无 key 的请求仍是独立运行。
- RED→GREEN 覆盖：空请求者借用 owner、schedule creator 为空回填 owner、同键并发重复建 run，以及获胜 run 执行后重复创建 task。`test_automation_executor` **23 项**、`test_automations_v2` **34 项**、迁移 **1 项**、扩展场景 **2 项**通过。全量回归待与 T13 稳定映射改动集成后复跑；外部 CLI 副作用仍不能声称 exactly-once。
- T10/T11/T12 合并后的全前端回归已跑：**42 个文件 / 384 项通过**；`npm run typecheck` 和 `npm run build` 通过。此结果未包含尚在进行中的团队前端/旧引用变更，仍需集成后复跑。
- 新增只读自动化审计：发现两个具体差异待处理。其一，AutomationRun 缺 `requested_by_id` 时 `_run_actor` 回退 owner 身份；Mutica 对 trigger creator 缺失/失效 fail-closed，待加 MySQL 拒绝回归。其二，手动 Run now 不接受 `Idempotency-Key`、每次都建新 run；Mutica 将键持久绑定 automation，待加 MySQL 并发重放仅建一 run/task 回归。Mutica 在途 collaborator revoke 同样未发现取消已入队下游任务的实现；不能错误地将其说成 Mutica 更强。外部 CLI 副作用两边均无 exactly-once 保证。
- 知识/记忆当前既有链只读对照暂未发现应列为高优先 parity 缺口：AgentFlow 提供项目空间和文档 chunk 检索，Mutica 当前 task context 主要装配 Agent skills 与项目 Git/本地资源，实体不等价。此前项目成员-private-space 授权不一致已在本批修复。用户新提音视频/多格式源与网盘/Wiki/数据库连接器仍按后续阶段处理。
### 全后端 MySQL 回归完成（2026-11-17）

- 按 `scripts/run_backend_mysql_tests.py -m unittest discover -s tests -v` 使用隔离随机 MySQL schema 完成当前工作区全量后端回归：**1294 项通过，0 失败，1998.711 秒**。完整日志 `/tmp/agentflow-backend-full.log`，进程退出码为 0；runner 在退出时清理测试 schema。
- 此证据和此前本批前端全量 **41 文件 / 380 项**、隔离 MySQL + FastAPI + Vite + Chromium 浏览器流程 **17 项且 console/HTTP errors 为空**合并完成 T08。它仅证明当前覆盖测试通过，不代表 Mutica 全部功能已完成 parity；T09–T12 和覆盖矩阵仍 active。

### T08/T10–T13 集成复验（2026-11-17）

- 全后端集成回归使用随机隔离 MySQL schema 执行：**1334 项通过、0 失败**，耗时 2036.638 秒，退出码 0；日志 `/tmp/agentflow-backend-parallel-integration.log`。本轮先前 1314 项回归中的 4 failures / 10 errors 已收敛：Team/Squad 旧测试改为真实 canonical Team fixture，规范了重复 Team 指派响应，迁移 097 保留冲突审计并支持幂等修复 roster，权限/停用门禁也加入回归。
- Team/Squad 合并落到稳定 `legacy_squad_id` 映射；不再按名称/Leader 推断授权。Team 成员不能因此访问私有项目；Team 归档/暂停停用关联自动化、worker 执行前复核 Team；映射 Team 和仍有任务/项目/自动化引用的 Team 不能硬删除。相关合并 MySQL 专项 **106 项通过**。
- 全前端回归 **42 个文件 / 384 项通过**，TypeScript 检查与生产构建通过（本批没有新增前端产品代码）。
- 隔离 MySQL + FastAPI + Vite + Chromium 浏览器验收 **18 项流程通过，`passed=true`、`errors=[]`**。包括 Team 创建/详情、项目任务分页与详情、父任务/执行日志、任务活动时间线、任务/Agent 工作分页、场景保存、移动画布、对话标题与手动改名。对话流程实测首条 `/help` 自动生成标题、保存改名后离开并返回、再发一条 `/help` 后标题保持不变。截图 `/tmp/agentflow-browser-conversation-title.png`；完整流程截图 `/tmp/agentflow-browser-*.png`。
- 集成验收后重启 `agentflow-backend.service`：服务 active，`/api/health` 返回 `consistent=true, issues=[]`，5173 前端返回 HTTP 200。服务读取 MySQL `agentflow`，没有切换到 SQLite。
- 第一次浏览器验收因脚本使用未限定 `@所有人` 文本定位器而失败；文本同时出现在任务摘要和活动时间线。将定位器限定到“活动时间线”区域后，完整浏览器流程重跑通过。没有改产品页面来掩盖验收脚本选择歧义。
- T08 与 T10–T13 的当前验收完成；本结果不表示全项目 Mutica parity 已完成。T09 仍 active：继续审计并实现 labels、workspace custom properties、saved views、更多撤权/并发边界和其余功能矩阵；外部 CLI 副作用仍不能声称 exactly-once。

### 全量对齐持续审计：任务/项目/团队域（2026-11-17）

- 只读核对 Mutica `server/internal/handler/issue.go`、`label.go`、`property.go`、`issue_view.go`、`project.go`、`squad.go` 及 `server/cmd/server/router.go`，并对照 AgentFlow `models/collab.py`、`routes/tasks_api.py`、`models/project.py`、`routes/projects_api.py`、`routes/teams_api.py`、任务板/项目/团队页面。此为源码差异证据，不等同于运行验收。
- **确认缺失**：任务标签 CRUD/关联、类型化属性定义与任务值、服务端保存视图及视图偏好；对应 Mutica issue 过滤/排序/分组/facets 也没有完整等价入口。AgentFlow 当前任务列表只有基础状态、triage、负责人、项目、搜索、优先级和截止日期筛选。
- **确认差异**：Mutica issue 的编号、开始日期、手动排序位置、revision 乐观并发控制、最后活动、metadata、properties、reactions、attachments、labels 等字段/操作未在 AgentFlow `WorkItem` 与 `update_task` 中完整对应。优先级 Mutica 为 urgent/high/medium/low/none，AgentFlow 当前为数值并在界面映射为高/普通/低，映射尚无等价证据。
- **确认差异**：Mutica 项目包含 description/icon/status/priority/lead/start_date/due_date；AgentFlow 项目已有描述性需求、负责人、资源和执行状态，但未对应项目计划日期、优先级及计划/暂停/完成等产品生命周期。若补齐，执行状态需与产品生命周期分字段，不得互相混写。
- **确认缺失**：Mutica squad 成员在线/不稳定/离线/工作状态、活动任务和最近活动聚合，以及 leader evaluation 入口；AgentFlow Team 目前没有等价状态聚合与评估闭环。
- **有依据的有意差异**：AgentFlow 的七种固定任务状态 + 独立 triage、Team 为唯一可变实体且旧 Squad ID 稳定兼容、个人项目 owner/显式成员/公开只读 ACL，与 Mutica workspace 自定义状态、必需 squad leader 和 workspace 成员权限不同。它们需保留在差异表，不能作为修复理由放宽用户授权。
- 当前状态与待办已拆入 `.specs/mutica-functional-parity/TASK.md` 的 T14–T17；它们还没有 API/UI/MySQL/浏览器端到端验收，不得标记 aligned。Mutica 已存在的任务附件/反应等子能力及其余域继续由并行源码审计补入 T18 覆盖矩阵。
