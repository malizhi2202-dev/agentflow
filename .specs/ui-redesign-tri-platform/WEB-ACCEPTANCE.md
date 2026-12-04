# Web 版操作与接口验收清单

> 固定范围：冻结 v1.1 的六域、23 个一级页；本表从现有 `App.tsx` 页面分发、页面调用与后端路由开始盘点。状态为“待实操”时不代表功能已完成。每页的按钮、菜单、表单与错误分支需在实操时逐条补入证据记录，不能只凭本表主入口通过就宣称整页通过。

**当前验收状态（2026-12-05）**：本机代理与 GitHub CLI 已恢复；项目/任务的首批真实浏览器操作、任务执行生命周期和运行时事件权限专项已通过。[完整 Web 浏览器流程](https://github.com/malizhi2202-dev/agentflow/actions/runs/47384210606) 曾在 Ubuntu/Chromium/FastAPI/MySQL 上通过，后续提交仍须复验。23 页尚无一页完成全部操作与异常分支验收；全量 MySQL CI 仍有失败。2026-12-04 晚间新发布的 `opentelemetry-api 1.46.0` 导致 FastAPI 0.165.1 所有 HTTP 请求返回 500，已在 `backend/requirements.txt` 限制到经先前成功运行验证的 1.45.3 范围；修复后的[验收 CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47389199659)已通过真实任务执行、项目/任务浏览器操作和 23 页打开检查，完整流程仍在运行。下方带日期或运行链接的旧环境记录只保留排障历史，不代表当前阻塞。

| 域 | 页面 / 当前组件 | 首批真实操作 | API 主入口 | 状态 |
|---|---|---|---|---|
| 协同交付 | 工作台 / `Workbench` | 待办打开、需求解析创建、跳转任务 | `/api/changes`、`/api/projects/{id}/parse` | 待实操 |
| 协同交付 | 对话中心 / `ConversationCenter` | 建会话、发消息、关联任务 | `/api/chat/*` | 待实操 |
| 协同交付 | 收件箱 / `Inbox` | 读取、归档、恢复 | `/api/inbox/*` | 待实操 |
| 协同交付 | 审批 / `ApprovalPage` | 列表、批准、拒绝 | `/api/approvals/*` | 待实操 |
| 协同交付 | 团队 / `Teams` | 创建、成员、任务与资产操作 | `/api/teams/*` | 待实操 |
| 项目与任务 | 项目 / `ProjectManager` | 创建、打开、修改项目 | `/api/projects/*` | 待实操 |
| 项目与任务 | 任务 / `Tasks` | 创建、改派、状态、入队与详情 | `/api/tasks/*` | 待实操 |
| 项目与任务 | 任务状态 / `TaskStatuses` | 状态目录与排序 | `/api/task-statuses/*` | 待实操 |
| 智能体与能力 | Agent / `AgentBuilder` | 创建、配置、运行 | `/api/agents/*` | 待实操 |
| 智能体与能力 | 工具库 / `ToolMarket` | 注册、详情、演示调用 | `/api/tools/*` | 待实操 |
| 智能体与能力 | 知识库 / `KnowledgeBase` | 添加、挂载、权限读取 | `/api/agents/knowledge-sources/*`、`/api/agents/*` | 待实操 |
| 智能体与能力 | 记忆中心 / `Memory` | 列表、详情、晋升/撤回 | `/api/rsi/memories/*`、`/api/rsi/reviews/*` | 待实操 |
| 编排与执行 | 场景 / `OrchestrationListPage` | 创建、编辑、执行 | `/api/orchestration/*` | 待实操 |
| 编排与执行 | 自动化 / `Automations` | 创建、启停、触发记录 | `/api/automations/*` | 待实操 |
| 编排与执行 | Agent 管控 / `AgentControlPlane` | 状态、探针、控制操作 | `/api/control-plane/*` | 待实操 |
| 编排与执行 | 运行时 / `Runtimes` | 列表、选择、接单开关 | `/api/runtimes/*` | 待实操 |
| 模型与微调 | 决策模型目录 / `DecisionModels` | 登记、绑定、演练 | `/api/decision-models/*` | 待实操 |
| 模型与微调 | 微调工厂 / `Finetune` | 数据源、批次、训练/评估 | `/api/decision-models/finetune/*` | 待实操 |
| 观测与系统治理 | 监控 / `MonitoringDashboard` | 指标、会话、时间筛选 | `/api/metrics/*` | 待实操 |
| 观测与系统治理 | 告警中心 / `AlertsPage` | 列表、确认、批量确认 | `/api/alerts/*` | 待实操 |
| 观测与系统治理 | 用户管理 / `UserManagement` | 邀请、角色、停用 | `/api/auth/users/*` | 待实操 |
| 观测与系统治理 | 审计日志 / `AuditLog` | 检索、筛选、详情 | `/api/audit/*` | 待实操 |
| 观测与系统治理 | 安全策略 / `SecurityPage` | 读取、修改、权限拒绝 | `/api/admin/security-config` | 待实操 |

## 跨页闭环

### 审批页逐项操作（静态核对，待真实服务复验）

| 页面操作 | 请求及后端约束 | 页面反馈 / 实操待验 |
|---|---|---|
| 打开、刷新、10 秒轮询、跨会话事件刷新 | `GET /api/approvals?status=...&q=...&limit=20&offset=...`，另取 `status=pending&limit=1` 的总数；只返回当前工作区当前拥有者可读的审批 | 加载、待办数、列表或明确读取错误；验证同用户第二会话新建审批后刷新 |
| 状态筛选、搜索、翻页 | 同一列表接口；后端先按拥有者、工作区、关联任务 ACL 过滤，再搜索和分页 | 筛选或搜索重置页码；验证分页总数与数据库一致、无权审批不泄露 |
| 打开待处理项、选择批准或拒绝、填写备注、取消 | 本地弹窗；已处理项不能重新打开 | 验证弹窗字段、草稿和取消无写入 |
| 确认提交 | `POST /api/approvals/{id}/respond`，`status=approved/rejected`、`response_data.comment`；后端校验拥有者、工作区、关联任务可见性和 `pending` 状态 | 提交中禁重复点击；成功提示并关闭弹窗、刷新列表；验证已处理重复提交与无权提交均显示后端错误，数据库行和 `approval:updated` 事件一致 |

页面列表请求已改为绕过短期缓存，失败显示错误与重试；前端对应 2 项测试通过。创建审批的入口为 `POST /api/agents/{agent_id}/approval-request`，需在 Agent/任务运行链路实操，不是审批页按钮。

### 项目与任务主链逐项核对（静态，待真实服务复验）

| 页面动作 | Web 请求 | 后端入口 | 当前证据与待验 |
|---|---|---|---|
| 创建项目（可选 Git 仓库或执行器本地目录） | `POST /api/projects` | `projects_api.api_create_project` | 前后端载荷字段对应；创建中禁重复提交、失败保留表单；待真实 MySQL 行和刷新核对 |
| 删除项目 | `DELETE /api/projects/{id}` | `projects_api` 删除路由 | 失败会在项目页显示错误；待权限、执行中拒绝和持久化核对 |
| 创建任务 | `POST /api/tasks` | `tasks_api.create_task` | 前后端有入口；待实际创建、刷新和工作区隔离核对 |
| 任务分派并开始 | `POST /api/tasks/{id}/assign`（`start: true`） | `tasks_api` 分派路由 | 前后端有入口；待队列、运行时执行、失败及重试结果核对 |

### 跨会话事件发布核对（静态，待真实双会话复验）

- 项目变更已写入 `change_log`，`/api/watch` 发项目事件；Web 项目页重新读取。
- 审批创建与响应现与审批行同事务写入 `change_log`；账本读取和发送前均校验当前拥有者、工作区成员资格及关联任务可见性，发送 `approval:updated`；Web 审批页重新读取。已补后端隔离测试，但本机缺少后端依赖，尚未实际运行该测试。
- 任务创建、状态变化、负责人变化、任务详情普通字段编辑、批量编辑普通字段变化、删除，以及评论新增/编辑/删除现与业务写入同事务写入 `change_log`；删除父任务后保留子任务的脱离变化也发布事件。删除事件保存删除前可读者快照，发送前检查当前工作区成员资格，SSE 仅发送任务 ID；其他任务事件发送前按当前任务 ACL 过滤，发送 `task:updated`。Web 任务列表和打开的任务详情都响应事件，后者重新读取评论与时间线。前端详情刷新测试已通过；后端新增回归测试尚未在 MySQL 运行；团队指派等其他任务变化仍需覆盖。
- 运行记录创建入队、内建与远端执行器领取开始、正常完成，以及显式停止、权限撤销、执行早期失败、异常失败、执行器撤销、租约过期恢复等路径现写入 `change_log`，按关联任务 ACL 发送 `run:updated`；已扩展取消、恢复和远端领取回归断言，尚未在 MySQL 运行。工作区删除等会移除任务上下文的分支仍需单独验收，不能据此宣称所有运行反馈通过。
- 新通知、已读/未读、全部已读、归档/恢复、归档已读及失败通知自动归档现写入 `inbox` 变更事件；账本先按收件人过滤，发送前按当前工作区与来源任务/自动化 ACL 复核。Web 收件箱列表读取已绕过短期缓存；已归档视图收到事件后保留筛选条件，并丢弃较旧请求的迟到响应。连续读取与归档筛选的前端测试通过，后端收件人隔离测试尚待 MySQL 实跑。运行时上报、重命名、可见性及接单开关现发布 `runtime:updated` 的 ID 刷新事件；公开转私有会通知原可见客户端刷新。ACL 回归测试已添加，仍待 MySQL CI 实跑和跨客户端操作验收。


1. **真实数据**：在隔离工作区通过 UI 创建项目、任务、对话与审批相关对象；核对 API 响应、MySQL 行及刷新后仍可读取。
2. **真实运行**：用当前可用运行时执行一个任务，记录队列、运行、结果、失败分支和任务详情反馈。运行时不可用须附服务状态证据。
3. **同步**：在两个 Web 会话操作同一数据源，核对 `/api/watch` 事件与另一个会话的页面更新；重连后补取。
4. **CI**：实际运行仓库可用的构建、测试或 CI 工作流，保存命令与结果；失败须修复或列出阻塞证据。

### 2026-12-04 本地验证记录

- 前端全量单测：`npx vitest run --reporter=dot --silent`，92 个文件、768 项通过（远端事件流修复前）；远端事件流相关 5 个文件、33 项随后通过。类型检查和 ESLint 通过，ESLint 仅有 2 条已有警告。界面文案门禁降至 0 处并通过。
- 旧版原型脚本：`scripts/proto_parity_check.py --strict` 在 UTF-8 输出下通过；脚本比对 `.specs/product-design/prototype`，不代表冻结 v1.1 的逐页操作已验收。
- 新版导航门禁：`node scripts/check-v11-web-nav.mjs` 通过，直接比对冻结原型 `app.js` 与 Web 侧栏的 6 组 23 页，并要求每页有渲染分支和本清单条目；已接入 GitHub CI 与 `scripts/ci.sh`。它验证入口覆盖，不代替页面操作和后端真实验收。
- 仓库 CI 入口：本机 Git Bash 启动退出 `-1073741502`，未执行脚本内容。可独立运行的前端步骤已单独执行；后端单测和真实服务尚未通过。
- 后续在提升权限环境中已实际运行 `scripts/ci.sh`：前端类型检查、ESLint（2 条警告）、文案门禁、单测、生产构建和 v1.1 导航门禁均执行；整体失败。后端原入口直接跑 `unittest` 产生 865 项中 23 失败、579 错误，主要包括缺隔离 MySQL、Windows 缺 `fcntl`、其他平台专属测试；旧原型脚本还因 Windows GBK 输出报错。已把 CI 后端入口改为隔离 MySQL 包装脚本、GitHub CI 增加 MySQL 服务，本地脚本统一解释器和 UTF-8；这些 CI 修改尚待 Linux CI 实跑。
- 已在工作区建立 `backend/.venv` 并安装仓库后端依赖；经包装脚本复跑目标测试时，`127.0.0.1:3307` MySQL 连接被拒绝。Windows 系统 Python 可在提升权限环境运行，但后端依赖 Linux `fcntl`，因此此机仍不能完成真实后端验收。
- 本轮修正 `scripts/ci.sh` 的解释器发现顺序，Windows Git Bash 会优先找到 `backend/.venv/Scripts/python.exe`，且 pyflakes 缺失时不会误报通过。随后真实重跑 `bash scripts/ci.sh`：前端类型检查、ESLint（2 条警告、0 错误）、文案、单测、旧原型比对、冻结 v1.1 导航比对和生产构建均通过；后端入口明确因未设置 `AGENTFLOW_TEST_DATABASE_URL` 而失败，CI 总退出码为 1。`gh auth status` 同时显示未登录，故 Linux/MySQL GitHub CI 尚无法触发。
- 尝试通过 GitHub 连接器上传独立分支时，Git Tree 写入 API 返回 `403 Resource not accessible by integration`；连接器可读远端 `main`，但无法代替 Git 推送。随后启动 `gh auth login --web`，设备授权会话最终因本机 `127.0.0.1:10808` 代理连接被拒绝而退出；清空代理直连 GitHub 8 秒超时。`gh auth status` 仍未登录，因此远端 CI 继续待触发，先前设备代码已失效。
- 2026-12-04 代理恢复后完成 `gh` 设备授权并推送 `codex/web-v11-completion`。首次真实 [GitHub CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47335092024) 启动了 Linux/MySQL，但测试包装器将 SQLAlchemy URL 用 `str()` 序列化，密码变为 `***`，后端测试大量报 MySQL 1045。已改为 `render_as_string(hide_password=False)` 并通过包装器本地单测；第二次 [CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47335814864) 正在跑后端全量测试，结果未确认。首次日志还确认 CI 缺 `redis-server`，工作流已补安装步骤，待新运行验证。
- 独立 [真实任务 CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47341594317) 已通过：在临时 MySQL schema 与真实 HTTP 服务中创建工作区、项目、GitHub 资源、执行器、Agent 和两个任务；执行器使用确定性的 Codex 协议测试程序做出实际工作区改动。日志确认第一轮取消，重试成功且保留差异，daemon 崩溃后租约过期恢复并再次成功，脚本 10 项断言全部通过。该流程证明任务生命周期与持久化，不等同于真实外部 AI 模型推理或 23 页逐项浏览器验收。
- [运行时同步专项 CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47342841709) 同时通过真实任务流程与隔离 MySQL 的运行时/执行器可见事件权限测试。Web 收到事件后现刷新注册表、执行器、Agent 可选运行时和会话观测，并绕过 5 秒 GET 缓存；前端类型检查与 94 个文件的 776 个单测通过。执行器撤销后的 SSE 直接输出测试已补，待下一轮 CI 核实。
- [Web 项目与任务浏览器验收 CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47354304765) 已在 Ubuntu 24.04、Chromium、真实 Vite/FastAPI 和隔离 MySQL 上通过。页面实操创建项目与任务、打开任务详情、刷新读取项目关系、检查七种状态选项，并核对人工指派后 `runCount=0`；浏览器错误列表为空。该证据覆盖本表项目/任务页的这些操作，其他按钮、异常分支和其余 21 页仍待逐项实操。
- [23 页首次加载浏览器验收 CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47356350812) 在离线和在线两种隔离 MySQL 场景下均逐页打开冻结的 6 组 23 页，导航顺序、当前页标记、页面主体和浏览器错误检查通过，两个场景的 `errors=[]`。这只证明首次加载；页面内每个操作、接口及异常反馈仍以本表“待实操”为准。
- [最近一轮完整四分片 MySQL CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47352120472) 已结束，合计 40 失败、12 错误、2 跳过。失败集中在群聊运行时资格与接力、部分 CLI/项目契约、并发任务锁及运行时模型发现；此结果不满足全量 CI 结束条件。后续分支 CI 仍在运行。
- 首次完整单体 Linux/MySQL CI 跑完 2808 项，用时约 62 分钟，结果为 41 失败、46 错误、2 跳过。后端测试现按 211 个模块无重复分为 4 个隔离 MySQL job，首次分片约 17 分钟结束，发现缺失的冻结 BoolQ 文件、Pillow、`ffmpeg`、Redis 等依赖。补齐后第二轮 [四分片 CI](https://github.com/malizhi2202-dev/agentflow/actions/runs/47347735409) 合计仍有 43 失败、15 错误、2 跳过；其中 3 个图像/PDF 专项因 `pypdfium2` 缺失，依赖已补，仍待复验。群聊运行资格、部分旧 CLI/项目断言和少量并发测试需继续按最新需求核对，不能算 CI 通过。
- 最近的 Web 同步与审批改动后，重新运行 `npx vitest run --reporter=dot --silent`：94 个文件、774 项通过；`npx tsc --noEmit`、`npm run build` 通过，`npx eslint src` 为 0 错误、2 条既有警告。后端近期修改的 Python 模块用 `pyflakes` 扫描无未定义名，仍未经过 MySQL 单测。本机代理 10808 和 MySQL 3307 均未监听，`gh` 仍未登录。
- 后端环境：本机可找到的嵌入式 Python 缺 `unittest` 与 `fastapi`；未发现监听中的 MySQL 3306/3307。真实项目、任务、审批、运行和双会话同步仍为待实操，不以模拟测试替代。

## 完成定义

逐页操作清单和接口清单须补全；每项有操作输入、响应/错误、页面反馈与数据库或事件证据。不能执行的项列明环境依赖和复现条件，不标为通过。只验收 Web；桌面原生壳与手机端实现不计入本目标。
