# Orca 项目分析 — 定位、架构机制与 AgentFlow 对照

- 分析对象：`/home/malizhi/ai/orca`（本地只读副本，HEAD `60aa5a55`，提交日期 2026-11-24，作者 2SinceJuly）
- 上游仓库：`github.com/stablyai/orca`，官网 `orca.dev`，`package.json` version 1.4.214，author `stablyai`，`description: Next-gen IDE for parallel agentic development`，README 标注 MIT（package.json 无 license 字段，以 LICENSE 文件为准）
- 分析方法：只读源码 + 只读文档，未执行 `pnpm install` / build / 启 Electron（遵守原任务边界）
- 结论口径：代码优先于 README；每条结论附 `path:line` 或目录证据；未验证的写「未发现」

---

## 1. 它是什么（事实层）

**一句话**：Orca 是"套在你已有 CLI Agent 外面的桌面 IDE + 编排器 + 遥控台"。它自己**不训练模型、不提供 LLM**，而是把 Claude Code / Codex / Cursor / Gemini / OpenCode 等终端 Agent 装进 Electron 工作台，提供并行 worktree、coordinator→worker 任务分解、Slack/Linear/GitHub/手机/Slack 入口（Bots）、人工介入队列（"Needs you"）、diff review 与轻量 git 提交。

**面向谁**：已经在用 Claude Code / Codex 等 CLI Agent，但被"单终端、单任务、看不到并行进度、离开工位就断线"卡住的个人开发者与小团队。

**产品形态（都是同一套本地内核的不同外壳）**：

| 形态 | 证据 | 作用 |
|---|---|---|
| Desktop（Electron 主形态） | `electron.vite.config.ts`、`src/main`（161 个顶层模块目录）、`src/renderer`（11 430 文件 / 140 万行）、`src/preload` | 主工作台：workspace / 终端 / 聊天 / diff / 内嵌浏览器 / 分屏 |
| CLI | `src/cli`（536 文件 / 69 583 行），命令族 `orchestration`、`worktree`、`bots`、`agents`、`automations`、`computer`、`hosts`、`server` | 让 Agent 自己也能创建 worktree、起 worker、驱动浏览器/桌面 |
| Mobile（iOS/Android） | `mobile/`（3 113 文件），配 `cloud/apps/push`（APNs/FCM 推送网关） | 配对后远程看进度、回答问题、催活 |
| Cloud（自有托管服务，开源一半） | `cloud/`（320 文件），`cloud/README.md:1-40` | relay（手机↔桌面 WebSocket 中继）、push、connector-wake；部署 Terraform/生产配置在私有仓库 `stablyai/orca-cloud` |
| Remote host / SSH / VM | `src/main/ssh`（含 `legacy-relay`）、`src/main/ephemeral-vm`、`src/main/environment-providers`、`src/main/wsl` | 工作区可以跑在本机、SSH 主机、WSL、临时云 VM 上 |
| Native 辅助包 | `native/windows-notifications`、`windows-registry`、`windows-security` | Windows 平台能力（pnpm workspace 成员） |

**开源边界（重要，别误判为全栈开源）**：桌面端 + CLI + relay/push 运行时 + 各种 contract 包开源；**connector 服务（收 Slack/Linear/GitHub 事件）是 Orca 官方托管、不在仓库里**，桌面端只通过 `cloud/packages/connector-contract` 的 wire contract 通信（`cloud/README.md` 中 connector-contract 段）。生产 Terraform / 运维脚本在私有仓库。

---

## 2. 架构机制（代码层）

### 2.1 单体 monorepo 分层（Electron 三段式 + 独立 cloud workspace）

```
pnpm-workspace.yaml
├── native/windows-*            原生 Node 插件
├── src/packages/*              process-host 等内部包
└── cloud/                      独立 pnpm workspace（relay / push / connector-wake / contracts）

src/
├── main/        Electron 主进程（1.46M 行 / 11.7k 文件）—— 几乎所有业务逻辑都在这
│   业务域按目录切：bots/ workspace*/ git/ ssh/ acp/ runtime/ claude/ codex/ crawler…
├── preload/     238 文件 / 2 万行，contextBridge IPC 白名单
├── renderer/    React 界面（1.40M 行），shadcn + design tokens（src/renderer/src/assets/main.css）
├── shared/      4037 文件 / 37.8 万行，主/渲染/CLI 三方共享类型与 contract（含 rpc-contract/、orchestration/、mcp/）
├── cli/         69.5k 行，命令分发 → 调本地 runtime client（IPC/HTTP）
├── types/ wsl-guest/
```

规模说明一切：桌面端约 290 万行 TS/TSX。这是"重桌面、轻后端"的架构——没有中心化 API 服务，状态落在本机。

### 2.2 并行执行单元 = git worktree（不是容器）

- `src/main/git/worktrees/` 下直接调用 `git worktree add/remove/list`，并有 `worktree-at-risk-local-files.ts:86` 处理"`git worktree remove` 会删掉的 ignored 文件"这类真实痛点。
- `docs/worktree-storage-maintenance.md`、`src/main/workspaces/{catalog,creation,removal,cleanup,execution-host}` 是 workspace 生命周期。
- 隔离级别是**进程 + 工作目录**，不是 cgroup/namespace：Agent 进程跑在用户自己的终端 PTY 里（`src/main/pty/`）。
- 工作区可落到别的执行位置：`execution-host` + `ssh/`(含 `host-server`、`host-keys`) + `ephemeral-vm` + `environment-providers` + `wsl/`。

### 2.3 编排：Coordinator → Worker，DAG + 决策门 + 升级

核心实现在 `src/main/runtime/orchestration/`（db / coordinator / workers / mailbox / addressing / federation / dock / turn-delivery）。

`src/main/runtime/orchestration/coordinator/coordinator.ts` 读下来是完整的状态机：

- 阶段：`'decomposing' | 'dispatching' | 'monitoring' | 'merging' | 'done'`（`coordinator.ts:26`）
- 主循环 `executeLoop` → `decompose()` → `while(!stopped) tick()` → 收敛退出（`coordinator.ts:99-140`）
- 默认轮询 2 s、最大并发 4（`coordinator.ts:33-34`：`DEFAULT_POLL_MS = 2000`、`MAX_CONCURRENT_DEFAULT = 4`）
- **分解尚未自动化**：`decompose()` 里如果 `db.listTasks()` 为空，直接抛 `'No tasks found. Create tasks with orchestration.taskCreate before running the coordinator.'`（`coordinator.ts:150-160`）——即任务 DAG 目前由 coordinator Agent 通过工具 `orchestration.taskCreate` 自己建，代码里没写 LLM 分解器。
- 每次 tick：`processMessages()`（读 mailbox 的 `worker_done` / `escalation` / `decision_gate` / `status`…）→ `reblockTasksWithPendingGates()` → `dispatchReadyTasks()` → `checkConvergence()`（`coordinator.ts:162-169`）
- 派发：`dispatchReadyTasks()` 用 `db.listTasks({ready:true})`，并发槽按 `dispatched` 数量扣减；**没有空闲终端时每 tick 最多新建 1 个终端**避免 spawn 风暴（`coordinator.ts:222-262` 注释 "Create at most one terminal per tick to avoid a spawn burst"）。
- 派发前探测 worktree drift，base 过期会被拒（`dispatchTaskToWorker` 返回 `'stale-base-refused'`，`coordinator.ts:280-290`；`dispatch/coordinator-stale-base-flag.ts` 有 `DISPATCH_STALE_THRESHOLD`）。
- 升级/熔断：`handleEscalation()` → `applyEscalationToDispatch()` 返回被熔断的 taskId（`coordinator/escalation/coordinator-escalation-triage.ts`）
- 决策门：`openDecisionGateFromMessage()`（`coordinator/decision-gates/coordinator-decision-gates.ts`），有 pending gate 的 task 会被重新 block
- 收敛：`evaluateDagConvergence()`（`coordinator/coordinator-dag-convergence.ts`）
- 嵌套 worker 有最大深度 `NESTED_WORKER_MAX_DEPTH_DEFAULT`（`shared/orchestration/workers/nested-worker-depth.ts`）

**任务状态机**（`db/orchestration-records.ts:23`）：
```
TaskStatus     = pending | ready | dispatched | completed | failed | blocked
DispatchStatus = pending | dispatched | completed | failed | circuit_broken
```
失败态分两层：task 的 `failed` 与 dispatch 的 `circuit_broken`（熔断）。

`Coordinator` 只是主进程内的一个类；CLI 侧入口在 `src/cli/orchestration/`（`tasks/task-handlers.ts`、`workers/worker-launch-handler.ts`、`gates/gate-handlers.ts`、`runs/`、`messages/`、`recovery/`），命令名如 `orchestration worker-start`（`workers/worker-launch-handler.ts:32`），且支持 `--model` / `--effort` 但需要 runtime capability 才放行。

### 2.4 Agent 接入：ACP 协议 + 各家 CLI 适配

- `src/main/acp/`：ACP（Agent Client Protocol）全套——`protocol/ registry/ session/ transport/ turns/ timeline/ journal/ history/ requests/ options/ launch/ process/ dialects/ capabilities`。`acp/registry/acp-registry-catalog.ts:9` 拉官方注册表 `https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json`（zod 校验 + sha256 校验二进制），即"按注册表下发/安装任意 ACP Agent"。
- 另有每家 CLI 的专属适配目录：`claude/`、`codex/`(`codex-cli/`、`structured/`)、`cursor/`、`gemini/`、`copilot/`、`amp/`、`cline/`、`devin/`、`droid/`、`command-code/`、`codebuddy/`、`antigravity/`、`dsh/`、`auggie/` …
- README 列了 30+ 家（`README.md:233-273`），代码侧结构性证据是 `src/main` 下有与之一一对应的目录（如 `src/main/dsh/`、`src/main/antigravity/`、`src/main/opencode/`），README 自己写的是 "Works with any CLI agent — if it runs in a terminal, it runs in Orca"。
- 模型/账号管理：`claude-accounts/`、`codex-accounts/`、`cursor-accounts/`、`agent-usage/`（用量与限额）、`managed-agent-cli/`、`agent-cli-update/`。

### 2.5 Bots：把 Slack/Linear/GitHub 变成 Agent 入口

`src/main/bots/` 是本仓库最"产品化"的部分（文件名即业务字典，数百个模块）：

- 会话/人物模型：`bot-*.ts` 中 `bot-group-*`（群）、`bot-chat-*`（会话）、`bot-owner-*`、`bot-of-caller.ts`、`bot-home*`
- 任务派发：`bot-item-*`（工单）、`bot-work-start.ts`、`bot-work-store.ts`、`bot-items-linked-worker-states.ts`（把 worker 状态回挂到工单）
- 人工介入：`bot-items-waiting*`、`bot-item-waiting-ask-keep.ts`、`bot-request-asker.ts`、`bot-unanswered-question-note.ts`（对应 UI 的 "Needs you"）
- 长期记忆：`bot-memory-*.ts`（含 `bot-memory-tidy-up-*` 记忆整理流水线）+ README 声明记忆是 `SOUL.md` / `MEMORY.md` 纯 Markdown（`README.md:220`）
- 定时/触发：`src/main/automations/`、`bot-look-around-schedule.ts`、`bot-pr-events.ts`、`src/main/webhooks/`；README `:219` 写"每个工作日 9 点跑 / PR 打开 / check 失败 / webhook 触发"
- 凭据与工具：`bot-tool-credentials.ts`、`bot-tool-secret-scrub.ts`、`bot-tools-acp.ts`、`bot-tools-claude.ts`、`bot-tools-codex.ts`——给 Bot 注入 MCP servers（`src/main/bots/bot-tools-acp.ts:1` 注释说明 ACP Agent 通过 session 的 `mcpServers` 拿到工具）

外部事件怎么进来：`src/main/connector-cloud/`（60+ 文件，`connector-slack-text.ts`、`connector-github-installations.ts`、`connector-poll-client.ts`、`connector-wake-socket.ts`、`connector-outbox.ts`、`connector-delivery-acks.ts`…）。桌面端**主动出站长连 + 轮询**到官方 connector 云，而不是开放入站端口——这解释了它为什么能"在公司网络里也能收 Slack 消息"。

### 2.6 远程与手机：relay + push（自有云）

`cloud/README.md`：

- 手机与桌面**从不直连**：各自向 relay cell 开 outbound WebSocket，relay 配对两个 session 并 splice 帧；director 决定 host 落到哪个 cell。
- `apps/relay` 同一镜像按 `ORCA_RELAY_ROLE` 跑 director 或 cell；`packages/relay-contract` 是桌面/手机/relay 共享的帧格式、close code、准入预算、splice 状态机。
- `apps/relay-fence-broker`：只有 IAM 权限的私有服务，持有变更租约。
- `apps/push`：APNs + FCM；桌面用与 relay 同一把 **X25519** 密钥应答加密挑战换 24h session 再注册手机 push token；按 host 做配额；日志只留聚合计数，通知标题/正文/指纹不落日志。
- 存储：生产 PostgreSQL，测试/local SQLite。

### 2.7 可观测性与协作细节（这块比多数同类产品做得多）

- 转录/时间线：`src/main/acp/journal|history|timeline`、`src/main/artifact*`、`src/cli/artifacts`
- diff 审查：内嵌浏览器 + Design Mode（点元素取 HTML/样式/选择器，`README.md:148-157`）、按行批注回传 Agent（`README.md:106-116`）
- 分屏：`docs/STYLEGUIDE.md` + design tokens 单一源 `src/renderer/src/assets/main.css` + shadcn 原语，有专门的 lint（`lint:design-system`、`check:dead-classes`）防 UI 漂移
- 工程质量闸门（`AGENTS.md:1-20`）：`pnpm check:changed`（format/lint/typecheck/受影响测试/ratchet）、oxlint、ast-grep 结构扫描、knip 死代码、react-doctor、dependency-security 审计
- 测试理念很硬：`AGENTS.md` 明确"**不要用提交测试来证明改动，跑起来证明**"，只给解析器/编解码/安全边界/持久化/并发/跨平台路径写测试，UI 行为不写单测，关键流程进 `tests/e2e/golden-journeys`

---

## 3. 与 AgentFlow 逐项对照

| 维度 | Orca | AgentFlow（本项目） | 判读 |
|---|---|---|---|
| 定位 | 开发者桌面 IDE + Agent 编排前端，单机为主 | 通用 Agent 编排**监控**平台，服务端为主 | 互补大于竞争：Orca 卖"手艺"，AgentFlow 卖"看得见、管得住" |
| 核心执行单元 | git worktree + 本地 PTY | 任务/连线/运行时（含 K8s 式隔离域、路由、网关） | Orca 隔离弱于容器；AgentFlow 更接近生产编排 |
| 编排者 | `Coordinator` 类，poll 2s、并发 4、DAG + decision gate + escalation | 八合一引擎 + 13 连线 | Orca 的 decision gate / escalation 语义值得抄 |
| 任务状态模型 | `pending/ready/dispatched/completed/failed/blocked` + `circuit_broken` | 自有状态机 | Orca 把"熔断"独立成 dispatch 状态，比塞进 failed 更清晰 |
| 异构 Agent 接入 | ACP 注册表 + 30+ 家 CLI 目录级适配 | 7 LLM Provider + 6 Runtime | **Orca 的 ACP 思路是 AgentFlow Runtime 抽象的现成对标** |
| 人工介入 | "Needs you" 队列 + `bot-request-asker` + 手机推送 | 决策/审批节点 | Orca 的"等待提问 → 通知 → 回答 → 继续"闭环最完整 |
| 入口渠道 | Slack / Linear / GitHub / 手机 / CLI / 桌面 | Web UI + API/CLI | Orca 出站长连接 IM 的方式（不开入站端口）值得借鉴 |
| 权限与凭据 | `bot-tool-credentials` + `secret-scrub` + per-host token | RBAC、执行器 owner 校验 | Orca 单用户视角，多租户弱 |
| 可观测性 | 会话转录、timeline、usage 限额、artifacts | K8s Dashboard 风格概览→列表→详情 | Orca 偏"单会话深看"，AgentFlow 偏"全局态势" |
| 部署 | 桌面装包、自带云（relay/push）半开源 | 自托管 Docker/MySQL，前后端分离 | 目标用户不同：Orca 面向个人，AgentFlow 面向团队自建 |
| 开源自托管 | MIT，但 connector/Terraform 在私有仓 | 全栈自有 | AgentFlow 在"可完全自托管"上是真优势 |
| 代码规模 | ~290 万行 TS（桌面）+ 56k（cloud） | 体量小一个数量级 | 不必对标规模，对标**机制** |

**各自强处**
- Orca：ACP 生态接入、worktree 并行体感、IM/手机遥控闭环、diff 内联评审、记忆落 Markdown 可读可改。
- AgentFlow：真正的服务端编排与监控视图、运行时/Provider 抽象、权限与多租户、自托管可控。

**各自短板**
- Orca：分解靠 Agent 自觉（`Coordinator.decompose()` 未实现自动拆解）、隔离是 worktree 级、无多租户、云侧不开源的部分正好是最难复刻的（connector、部署）。
- AgentFlow：没有现成的"手机/IM 就在手边"入口、Agent 侧 runtime 适配广度不如 ACP 注册表、缺少 worktree 级轻量隔离这个"低成本并行"档位。

---

## 4. 给 AgentFlow 的可执行建议（3-5 条）

1. **抄它的 decision gate / escalation 语义**：在 AgentFlow 的编排引擎里显式建模 `decision_gate`（阻塞节点 + 待决策项 + 超时升级）与 `circuit_broken`（与 failed 分离）。落地：`backend/` 编排引擎状态机 + `.specs/` 下新 change 的 REQUIREMENT 写 AC；监控页在节点详情展示"等待人工"而非红色失败。
2. **引入 worktree 级"轻隔离"运行档位**：AgentFlow 现在隔离=隔离域/容器，成本高。加一档 `worktree` 执行器（本地 git worktree + 独立 PTY），承接"只是想并行改代码"的场景。落地：新增 runtime 适配模块，不动既有隔离域代码（OOP 最小插入）。
3. **Runtime 抽象对齐 ACP**：AgentFlow 的 6 Runtime 若各自实现接口，建议抽象出统一 "agent client protocol" 层，注册表驱动（发现→校验→安装→会话），后端只认协议不认厂商。落地：`backend` runtime discovery/registry 模块。
4. **人工介入做成端到端闭环**：Orca 的链路是「Agent 提问 → 落到 Needs you → 推送到手机/Slack → 回答回填 → 继续」。AgentFlow 有决策/审批但没有推送入口。最小实现：Web 通知 + 邮件/webhook 出站（**出站长连，不开入站端口**，学 connector 的做法），先不做手机 App。
5. **记忆/上下文落 Markdown 可读文件**：Orca 把 Bot 的 soul/memory 落 `SOUL.md`/`MEMORY.md`。AgentFlow 的 Agent 记忆若在数据库里，建议同时导出人类可读的 Markdown 快照（便于 review 与版本化），不改变存储主路径。

---

## 5. 结论（≤200 字）

Orca 不是一个"Agent 框架"，而是**已有 CLI Agent 的放大器**：用 Electron 把终端 Agent 装进并行 worktree，用 Coordinator→Worker 的 DAG 编排 + 决策门 + 升级熔断管起来，再通过自有 connector 云与 relay/push 把 Slack、Linear、GitHub 和手机变成入口。它的技术亮点是 ACP 协议驱动的异构 Agent 接入、人工介入闭环、"记忆即 Markdown"。短板是隔离弱（worktree 级）、无多租户、最难的云侧不开源。对 AgentFlow 而言它是**机制参照系而非直接竞品**：值得抄 decision gate、轻隔离档位、ACP 抽象与人工介入闭环，不必抄它的桌面重度。

---

## 6. 证据索引

| 结论 | 证据 |
|---|---|
| Electron 三段式 + 独立 cloud workspace | `electron.vite.config.ts`；`pnpm-workspace.yaml:4-8`；`src/{main,preload,renderer,shared,cli}` |
| 桌面端 ~290 万行 TS | `wc -l` 统计：main 1 463 137 / renderer 1 403 325 / shared 377 933 / cli 69 583 / preload 20 348 |
| 并行单元是 git worktree | `src/main/git/worktrees/removal/worktree-at-risk-local-files.ts:86`；`src/main/ipc/worktrees/creation/created-worktree-reconciliation.ts:27`；`docs/worktree-storage-maintenance.md` |
| Coordinator 状态机与参数 | `src/main/runtime/orchestration/coordinator/coordinator.ts:26,33-34,99-171,222-290` |
| 分解未自动实现 | `coordinator.ts:150-160`（"No tasks found. Create tasks with orchestration.taskCreate"） |
| 任务/派发状态枚举 | `src/main/runtime/orchestration/db/orchestration-records.ts:23-26` |
| 决策门 / 升级 / 收敛 / 嵌套深度 | `coordinator/decision-gates/coordinator-decision-gates.ts`；`coordinator/escalation/coordinator-escalation-triage.ts`；`coordinator/coordinator-dag-convergence.ts`；`src/shared/orchestration/workers/nested-worker-depth.ts` |
| CLI 编排命令 | `src/cli/orchestration/workers/worker-launch-handler.ts:32`；`src/cli/orchestration/{tasks,gates,runs,messages,recovery}` |
| ACP 注册表 + 协议栈 | `src/main/acp/registry/acp-registry-catalog.ts:9`；`src/main/acp/{protocol,session,transport,turns,journal,discovery,launch}` |
| 厂商 CLI 适配目录 | `src/main/{claude,codex,cursor,gemini,copilot,amp,cline,devin,droid,command-code,codebuddy,antigravity,dsh,auggie,opencode}/` |
| Bots 业务域 | `src/main/bots/`（`bot-items-*`、`bot-work-*`、`bot-request-asker.ts`、`bot-memory-*`、`bot-tools-*`） |
| IM/事件接入（出站） | `src/main/connector-cloud/{connector-poll-client.ts,connector-wake-socket.ts,connector-slack-text.ts,connector-github-installations.ts,connector-outbox.ts}` |
| relay / push / connector 开源边界 | `cloud/README.md`（relay 段落、mobile push gateway 段落、connector-contract 段、"Deployment configuration" 段指向私有 `stablyai/orca-cloud`） |
| 手机 push 用 X25519 + 24h session | `cloud/README.md`「Mobile push gateway」 |
| 记忆落 Markdown | `README.md:220`（SOUL.md / MEMORY.md） |
| 定时/触发 | `README.md:219`；`src/main/automations/`；`src/main/webhooks/`；`src/main/bots/bot-look-around-schedule.ts` |
| 工程闸门与测试理念 | `AGENTS.md:1-20`（`pnpm check:changed`、ast-grep、knip、react-doctor、"跑起来证明"原则） |
| 桌面/手机/包管理器分发 | `README.md:277-305` |

### 未发现 / 待确认
- **未发现**代码内 LLM 任务分解器：`decompose()` 只校验已有任务，注释明写 "Tasks must be pre-created until decomposition is implemented"。
- **未发现**仓库内 Slack/Linear/GitHub connector 服务端实现（仅 client + contract），服务端由 Orca 托管。
- 未执行构建/启动，因此运行时并发、PTY 行为、worktree 实际创建均**未实测**，以上均为静态代码判读。
- package.json 无 `license` 字段，许可证以 LICENSE 文件（MIT）为准。
