# SCX-01 评论附件与冻结副本验收增量

日期：2026-11-29
Mutica 基准：`757732a205239357e8893ffbf20b8cb465bc1a83`

## 本次实现

- Migration 181 新增 `work_item_comment_attachments`，记录任务范围内未绑定及评论绑定文件。
- 评论附件可上传、绑定到评论、随评论列表读取、按任务权限下载；未绑定附件可由上传者删除，评论/任务删除会排入现有持久文件清理队列。
- 评论写入与附件绑定在同一 MySQL 事务中；同一幂等键重放仅在附件集合一致时返回原评论。
- 评论来源快照包含评论附件元数据，预览、子任务详情和冻结内容可查看附件。
- 创建来源子任务时，任务附件和评论附件均克隆成 child-owned `TaskAttachment`。Migration 182 单独保存原附件 ID 到子任务副本 ID 的映射，不修改 preview capture digest。即使来源任务或来源评论删除，快照下载链接仍指向子任务副本。
- 任务详情评论列表缓存会在评论创建/编辑/删除成功后失效，避免 5 秒缓存让最新评论及附件暂时消失。

## 验收证据

- 新增副本映射测试先失败：旧 `WorkItemSourceContext` 没有 `attachment_copies_json`。
- `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_comment_source_context tests.test_migrations_discipline -v`：**19/19 通过**，含 10 个来源上下文测试和 9 个迁移纪律测试；覆盖评论附件上传/列表/下载、幂等重放、预览快照、克隆、来源评论删除后副本仍可下载、来源任务删除后映射仍可读取、失败事务补偿、迁移版本顺序/幂等及 down 注册。
- 最新 comment-attachment 映射回归单独复跑：**1/1 通过**。
- `npm test -- --run src/__tests__/task-detail-actions.test.tsx`：**25/25 通过**。
- `npm run typecheck`：通过。
- `npx eslint src/pages/TaskDetail.tsx src/__tests__/task-detail-actions.test.tsx`：通过。
- `python3 -m py_compile backend/routes/tasks_api.py backend/models/task_source_context.py backend/models/comment_attachment.py backend/migrations.py`：通过。
- `git diff --check`：通过。

## 2026-11-29 后续：来源运行重试仅限原请求者

- 失败/取消运行的通用重试过去只检查任务管理权，团队拥有者或管理员可能替换原请求者重放已冻结的私密提示；反过来，原请求者若只是团队普通成员也会被通用管理门禁误拒。
- 重试入口现在在最终事务门禁中锁定并读取来源记录：有来源上下文时只允许 `requester_id` 本人重试，即使对方拥有者/admin；请求者仍须通过当前 workspace、任务可见性和 Agent 指派权限检查。普通任务继续走原管理权规则。任务详情按服务端派生的 `can_retry` 决定是否显示按钮。
- 先失败后通过的 disposable MySQL 回归覆盖：团队拥有者/admin 被拒且不新增 run；原请求者作为团队普通成员可重试并成为新 run 的 originator。详情 UI 两条权限用例通过，覆盖普通成员可见按钮及拥有者不可见按钮。`tests.test_comment_source_context` **11/11**、TaskDetail **27/27**、typecheck、目标 ESLint、Python 编译及 scoped `git diff --check` 通过。
- 此实现验收的是 AgentFlow 已存在的 child task run retry，不代表 Mutica runtime daemon quick-create 失败恢复协议已完成；SCX-01 仍 `partial evidence`。

## 2026-11-29 后续：子任务执行注入冻结来源

- 任务 worker 之前只读取子任务标题和说明，没有读取 `WorkItemSourceContext`；即使任务详情保存了冻结评论，接手的 Agent 也看不到来源资料。
- 现在 worker 按 child task/workspace 读取不可变快照，并连同摘要和附件副本映射序列化到执行提示词。提示词明确把评论、说明和文件名当作引用资料，不提升为新指令；损坏数据或超过 64 KiB 快照预算时明确失败，不静默截断。
- 一条先失败后通过的 MySQL 执行回归验证 Agent 实际收到冻结标题/评论和引用资料边界；另测超预算快照 fail-closed。期间发现 ORM metadata 曾把 snapshot 声明成 MySQL `TEXT`，与 migration 的 `LONGTEXT` 不一致，现通过 MySQL dialect variant 对齐。完整 `tests.test_collab` **65/65** 通过，覆盖 worker、任务路由及新增来源上下文行为；`py_compile` 和 scoped `git diff --check` 通过。
- 这只完成“来源快照进入既有 Agent 任务运行”的一段链路，不等于 Mutica runtime quick-create。Agent quick-create/enqueue 协议、请求者限定失败重试、到期 sweeper、来源删除浏览器验收、撤权/并发附件矩阵和同版终验仍未完成；SCX-01 保持 `partial evidence`。

## 尚未验收

SCX-01 仍是 `partial evidence`：AgentFlow 的 Agent tool bridge 已能读取来源预览并创建带冻结来源的 child；Migration 184 让 retry WorkItemRun 继承 action scope，重复请求回放既有 child。Migration 185 增加持久化文件克隆意图与受限清理 worker，回收事务失败后残留的 `.upload`/`.part` 文件。AgentFlow 的成功来源快照绑定子任务并保留到子任务删除，不按 Mutica 的 30 天删除 pending capture；当前产品没有 pending quick-create capture，这项生命周期差异需要签核。Mutica runtime-daemon quick-create/enqueue 的 captured-context transfer/recovery 差异、评论附件并发删除与撤权下载矩阵，以及同交付版本终验仍未完成。此记录不把局部通过提升为叶项通过。

## 来源删除状态的页面回归补记

- `frontend/src/__tests__/task-detail-actions.test.tsx` 新增真实 React/DOM 渲染回归：来源任务已删除时显示“来源已删除”，冻结来源标题不可点击打开，冻结说明仍可查看，附件下载链接指向 child-owned 副本 `/api/tasks/{child}/attachments/{copy}/download`。
- 定向 Vitest `npm test -- --run src/__tests__/task-detail-actions.test.tsx`：**28/28 通过**。这是 jsdom 组件测试，不是 Chromium 离线/在线浏览器验收；因此仅补齐页面状态断言，完整浏览器流程仍未通过。
- Playwright Chromium 检查 `http://127.0.0.1:5173/.source-context-browser-check.html`：页面标题正确、DOM 有任务详情、来源状态可见、已删除来源没有跳转按钮、冻结附件 URL 指向 child-owned 副本、无 page/console error。API 由确定性 route fixture 模拟；截图 `/tmp/scx-source-deleted.png`。Browser 插件不可用，因此使用本机 Playwright + Chromium headless shell。临时 harness 已移除，不留在产品代码。
- 来源删除与 child-owned 附件的真实后端行为已有 `tests.test_comment_source_context` 证据；本次只新增回归测试和临时 UI harness，没有改产品逻辑，也没有重跑后端套件。该 Playwright 结果证明浏览器渲染/链接行为，不替代浏览器对真实后端离线/在线流程的完整验收。

## 2026-11-29 后续：真实后端离线/在线浏览器流程

- 扩展 `scripts/e2e/run_browser_acceptance.py` 与 `browser_flow.cjs` 的 `SOURCE_CONTEXT_UI_ONLY=1` 专项。每种模式均使用一次性 MySQL schema、真实 FastAPI、Vite/React 和 Chromium，无 API route mock；浏览器真实登录 Alice 并新建来源任务。
- 两种模式都实际上传来源任务附件、上传并绑定评论附件、通过 UI 发表评论、打开“从此评论创建子任务”预览并提交；创建回执为 201，页面切到新 child。
- 随后通过登录态真实 DELETE 删除来源任务并刷新页面，确认 child 仍显示“来源已删除”、无可点击的来源任务按钮，冻结任务说明及评论正文仍可见。页面显示的任务附件和评论附件下载链接都属于 child task；浏览器重新 GET 两个链接，均为 200 且字节与原上传内容完全一致。
- offline 命令：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' SOURCE_CONTEXT_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline python3 -u scripts/e2e/run_browser_acceptance.py`；online 命令将 mode 改为 `online`。两次均 `passed=true`、`errors=[]`，各检查 5 个 SCX 行为；截图为 `/tmp/agentflow-source-context-offline.png` 与 `/tmp/agentflow-source-context-online.png`，并已人工查看。
- 该流程覆盖来源上下文与附件生命周期的真实后端浏览器路径，不测试 Agent 实际执行或 runtime 离线等待；这两种模式只用于证明来源复制/删除语义不依赖 runtime 状态。当时尚未实现跨 WorkItemRun 去重和持久清理；这些后续增量见本证据下方。附件并发删除/撤权下载、Mutica daemon queue 的等价/差异裁定和同版本总验仍开放。

## 2026-11-29 后续：Agent 工具创建来源子任务

- Agent 对话工具新增 `get_comment_source_context` 与 `create_subtask_from_comment`。前者通过现有来源预览路由读取冻结边界与 `capture_token`；后者把原 token 交给来源子任务创建路由，仍由服务端重新计算 digest 并检查当前用户权限。工具暴露受 `project:read` / `project:write` 能力控制，路由继续执行任务 ACL；来源预览超过 16 KiB 时 fail closed。
- Migration 183 为 `WorkItemSourceContext` 增加唯一 `request_key` 与 `request_digest`。聊天工具以持久消息 ID、远端任务工具以当前 WorkItemRun ID 为调用范围派生 key；同 key 同 payload 回放已有 child，同 key 不同 payload 返回 409，并发唯一键冲突回查已提交结果。该机制保证同一调用/同一 run 重放去重；显式创建一个新 WorkItemRun 再重试目前仍可生成另一 child，尚无跨 run recovery fence。
- 当前代码记录对应的既有定向结果：`tests.test_public_agent_chat_tools` **40/40**，`tests.test_comment_source_context` **13/13**，`tests.test_migrations_discipline` **10/10**；前端来源删除状态 `task-detail-actions.test.tsx` **28/28**。这些是组件/合同/持久层定向证据，不替代真实后端离线/在线浏览器流程。
- 这是 AgentFlow 现有 tool bridge 同步调用来源预览与创建的实现，不是 Mutica 独立 runtime-daemon quick-create 队列。T09 仍需裁定两者是否为可接受的架构差异或补齐对应的排队/恢复语义；不得记作 Mutica 协议 parity 已通过。

## 2026-11-29 后续：失败克隆对象持久清理与交付流复验

- AgentFlow 的 `WorkItemSourceContext` 只在 child task 同一事务提交时附着；成功快照依赖任务详情和后续执行，因此在 child 存活期间保留，删除 child 后随 FK 清理。与 Mutica 30 天后清除的 failed/pending quick-create capture 不同，AgentFlow 没有这种队列捕获状态；不能把 30 天期限套用到仍在用的任务快照。该生命周期差异已明确，但尚未取得正式签核。
- Migration 185 新建无外键的 `work_item_source_context_object_intents`。请求先在独立 DB session 持久化清理意图，再写 child-owned clone；附件、快照和消费意图在同一事务提交。回滚时即时删除未引用文件；若 unlink 失败，意图保留供 worker 重试。意图包含 exact task/workspace/attachment path，worker 清理 `.upload` 与崩溃留下的 `.part`，验证路径及 symlink，已关联的 TaskAttachment 只清意图、不删数据。Worker 每 60 秒启动一轮，每轮最多 50 项，首轮等待 1 小时 settle，失败重试间隔 5 分钟，cleaning lease 5 分钟，超时 lease 可被重接管。
- disposable MySQL `tests.test_comment_source_context + tests.test_migrations_discipline` **29/29** 通过：覆盖 rollback unlink 失败持久化、worker 失败 backoff 后成功重试、`.part` 清理、已提交附件保留、child snapshot 保留、旧 cleaning lease 恢复及 migration 幂等。真实离线/在线 Chromium 流程均在 migration 185 后 `passed=true`、`errors=[]`，各 5 checks，创建/删除来源 task 后冻结内容和两个 child-owned 附件均正确。旧版本 `test_collab` **65/65**、`test_public_agent_chat_tools` **41/41**、`test_task_execution_identity` **17/17** 仍为相邻 evidence；全量后端/前端和 T19 同版终验未做。
- SCX-01 保持 `partial evidence`：附件撤权下载/并发删除矩阵、snapshot retention 和 daemon queue 的差异签核、同版本终验仍未完成。

## 2026-11-29 后续：跨 WorkItemRun 重试幂等作用域

- 红测先复现：首个任务运行已创建来源子任务，父运行失败后经 `/runs/{id}/retry` 生成新 WorkItemRun；工具按新 run ID 计算 request key，重试创建了第二个 child（ID 2 与 3）。
- Migration 184 为 `work_item_runs` 添加 nullable `action_scope_id`。根运行沿用自身 `run_id` 作为作用域；每次重试继承同一根作用域，且该字段不进入 `WorkItemRun.to_dict()` 响应。`create_subtask_from_comment` 用稳定作用域、调用者/Agent、来源预览 token 和完整草稿计算幂等键。同一来源请求/载荷跨 run 重放既有 child；变更草稿会形成不同请求键。API 对显式复用同一 request key 却改变载荷的情况仍由 digest 拒绝。
- 使用 disposable MySQL 验证 RED→GREEN：新行为用例由两条 child 记录失败转为同一 child replay；连续重试根作用域测试通过；Migration 184 重复执行安全。四个受影响模块组合 **130/130**，`tests.test_task_execution_identity` **17/17**。随后把 migration 用例强化为从不含新列的既有 `work_item_runs` 表执行升级，再跑 `tests.test_migrations_discipline` **11/11**。
- 这一修复关闭的是 AgentFlow 现有 task-run/tool bridge 的跨 retry 重复 child 缺口，不代表 Mutica runtime-daemon quick-create queue 已对齐。SCX-01 仍需过期 sweeper 生命周期、评论附件并发删除/撤权下载矩阵、daemon queue 语义裁定及同版本最终验收。
