# D 蜂群对话执行增量（2026-11-28）

## 已实现

- Migration 173 与 ORM 新增 MySQL 父运行/成员运行记录。父运行以来源用户消息作为唯一幂等锚点，冻结共享上下文截止点、成员 ID、汇总 Agent、工作区、决策模型开关、并行/步骤上限与 fencing token；成员行记录角色、状态、尝试次数、ChatRun/回复关联、请求/实际运行时、输出、错误和 token 用量。
- 对话发送 API 接受用户显式选择的 2–4 个 Agent。当前会话 Agent 固定为汇总 Agent，服务端逐个检查成员可见性、可运行状态与工作区。场景调用和决策模型管理命令不能借蜂群入口执行。
- Web ChatRun 被 worker 领取时递增父运行 fencing token。成员在最多 3 个独立数据库会话中并发运行；运行时输出只读，不提供写工具。每个成员使用自己的 Agent 提示、技能和授权记忆；调用前后重验用户、工作区、Agent 和记忆权限。
- 成员结果逐项提交；已完成成员在租约恢复后复用，不重复调用。部分成员错误以缺席项交给汇总 Agent。取消沿用 ChatRun 取消事件，父运行保存终态。完成后汇总内容进入原对话助手消息。
- 当前会话可读取自己的蜂群运行和成员状态。对话中心增加显式成员选择和进度面板，展示每位 Agent 的状态、运行时、结果/错误及汇总。

## 定向验证

- disposable MySQL：`tests.test_conversation_swarm` **6/6**、`tests.test_chat_async_web` **7/7**、聊天队列过期租约恢复与运行中停止 **2/2**；合并定向命令 **15/15** 通过。覆盖所有者/工作区和成员访问、来源消息幂等、上下文快照、并行 barrier、完成成员不重跑、租约 fencing、API 入队到成员执行/汇总/状态读取，以及现有队列和停止语义。
- 前端 `ChatWindow.test.tsx` **23/23**；`npm --prefix frontend run typecheck` 通过。
- 后端 Python 编译及 `git diff --check` 通过。

## 2026-11-28 持久 deadline 与取消增量

- 蜂群首次被 worker 领取时写入持久 `deadline_at`，缺省为开始后 300 秒；重启接管复用原 deadline，不因重试延长。蜂群状态 API 回传 deadline。
- 成员模型调用现在经共享的可取消调用包装，并把**当前剩余秒数**传到实际 provider transport：HTTPX 连接、Anthropic SDK、Gemini SDK 和本地 CLI；Anthropic/Gemini 的重试在本轮 deadline 模式下关闭。deadline 到期后设置本轮取消信号、丢弃迟到回复、终止本地 `runtime_exec` 子进程，并将蜂群标为失败；其他正在运行的成员也收敛为终态。远端服务收到断连后是否继续内部计算不受本机控制。
- TDD：新增的阻塞成员调用用例在实现前因 deadline 设施不存在而失败；实现后以 1 秒测试 deadline 验证 worker 在 2 秒内返回、父运行持久状态为 failed、错误显示超时，并通过 API 读回 `deadline_at`。
- provider transport deadline 合同测试 5/5；加入本机慢响应 HTTP server 实测，OpenAI-compatible HTTPX 在 100ms 剩余 deadline 后抛出 `ReadTimeout`，没有等待 1.5s 迟到响应。`CliProvider` 现将剩余秒数传给 DSh/Hermes/Codex/Claude Code 的真实子进程超时；新增 ChatService→CliProvider 覆盖，以及真实阻塞 Codex 进程在 200ms timeout 后终止。disposable MySQL 合并回归：蜂群、异步聊天、执行取消、runtime_exec、聊天 runtime、provider deadline、CLI provider **74/74**；还覆盖 ChatRun 蜂群 timeout、adapter 剩余时限及 recovery 不延长 parent deadline。`py_compile`、`git diff --check` 通过；运行中的后端 `/api/health` 为 200 且 `consistent=true`，前端 `/` 为 200。

仍为 **partial**：HTTPX 慢响应的本机传输超时、本地 CLI 终止和其他 SDK deadline 参数已有合同/集成测试，但真实三 CLI 蜂群、进程中断后的浏览器恢复、权限矩阵与 D4 评测仍缺；token/费用硬预算也未实现。不能由本机 HTTP server 测试推断真实提供商服务端在客户端断连后停止计费。

## 状态与剩余验收

D 状态 **partial**；不能据此宣告蜂群完成。尚未完成：

- 累计 token/费用硬预算；请求 deadline 已传入内置 HTTP/SDK transport 并关闭会跨 deadline 的自动重试，但尚无可靠价格表或提供商侧计费终止证明。虽然表中保留费用字段，仍不能据此证明成本硬限制。
- 真实断进程的多成员恢复、运行中取消并验证每个 CLI 子进程都终止，以及过期成员输出/错误恢复的浏览器验收。
- 本机真实 Codex、Claude Code、DSh 三运行时同屏调用、每种输出和 fallback 证据；跨轮引用已完成蜂群结论。
- 多用户/跨工作区浏览器隔离、挂载/工具权限与审批的完整矩阵、在线与离线 Chromium 全流程、生产 build/lint 和部署健康检查。
- 单 Agent 对照蜂群的效果、耗时、成本评测（D4）。

细节：本实现为成员的并行纯分析调用，写操作仍由用户指定的汇总 Agent 按普通对话能力处理；蜂群成员没有可调用写工具。进入同一对话的结果仍遵守该会话 owner 权限。

## 2026-11-28 恢复缓存权限复核

隔离 MySQL 回归先复现：蜂群成员完成并持久化结果后归档该 Agent，恢复运行直接复用 `done` 结果，未重验 Agent 状态。修复后在复用缓存前重验发起用户工作区资格以及成员 Agent 的当前可见性、工作区和运行状态；失效成员转为 `failed`，清除尚未发布的缓存输出，不再次调用运行时。新增用例 RED（实际得到 `done`）→ GREEN；`tests.test_conversation_swarm` **8/8** 通过。此项只覆盖成员归档的恢复路径；跨 owner、挂载撤权和真实进程中断的完整矩阵仍待验。

## 2026-11-28 成员完成后、汇总前撤权

MySQL 确定性交错在全部成员分析持久化后、汇总 Agent 调用前归档其中一名成员。旧代码仍把该成员输出交给汇总 Agent；回归先 RED，助手消息实际为“汇总已接收成员输出”。修复后汇总调用和最终发布共用当前上下文检查，逐个复核已完成成员的用户工作区资格、Agent 可见性、状态与工作区；撤权成员的未发布结果清空、成员标记失败，父运行停止并显示“蜂群成员权限已收回”。`tests.test_conversation_swarm` disposable MySQL **9/9**，新增用例证明汇总模型未被调用、助手消息不包含撤权成员输出。运行中权限变化的真实 CLI/跨角色矩阵及最终同版本浏览器验收仍待完成。

## 2026-11-28 最终发布事务与撤权排序

新增 `lock_swarm_members_for_publication`：汇总回复提交前，在同一个 MySQL 事务锁住发起人的工作区成员行及所有已完成成员的 Agent 行，再按当前账号、工作区、Agent 可见性/状态复核。若撤权先提交，拒绝发布；若回复先锁住，撤权更新等待回复提交，形成明确先后顺序。隔离 MySQL 两会话并发回归先因缺少发布锁失败，接通后验证锁竞争和“撤权先提交则拒绝”；蜂群完整模块 **10/10** 通过。随后新增旧 ORM 对象回归：另一会话先归档 Agent，主会话对象仍缓存为 `running`，原 `FOR UPDATE` 查询未刷新该对象，RED 阶段错误放行；锁定查询增加 `populate_existing()` 后，完整模块 **11/11** 通过。该测试证明数据库发布/归档排序，完整账号停用、资料挂载撤权及真实 CLI 在途矩阵仍待单独验收。

## 2026-11-28 真实 Codex 蜂群链路

在 `scripts/run_backend_mysql_tests.py` 创建的独立 `af_test_*` MySQL schema 中，使用 `AuthHarness` 的真实登录/API，创建两个 `runtime=codex, model_provider=cli` 的 Alice 私有 Agent。通过 `POST /api/agents/{id}/chat` 提交一条显式双成员蜂群消息，调用真实 `consume_one_queued_chat`；未 mock `_generate`、`CliProvider` 或 Codex 模型。运行环境 Codex CLI `0.171.0-alpha.13.2`，登录状态为 ChatGPT 已登录。

实际观察：队列消费 `true`，耗时 **44.5 秒**；父运行 `done`，两名成员均 `done` 且 `actual_runtime=codex`，助手消息 `done`，父运行保存汇总，最终回复包含本轮算术预期值 `42`。这个结果验证了同一会话的真实 Codex 成员调用→持久成员结果→Codex 汇总→消息回写链路。执行进程结束后隔离 MySQL schema 由 runner 自动删除。它没有覆盖浏览器 UI、Claude Code/DSh 成功调用、三运行时同屏、崩溃恢复或 D4 对照评测，因此 D1～D4 仍为 partial。

## 2026-11-28 离线/在线 Chromium 蜂群操作

在现有 `run_browser_acceptance.py` 中加入 `SWARM_UI_ONLY=1` 专项，分别启动一次性 MySQL schema、真实 FastAPI/Vite/Chromium，并使用隔离的确定性 DSh CLI fixture。两种模式均由 Alice 在对话中心创建会话，勾选第二名 Agent，确认发送请求携带精确两个成员 ID，再从实际 `/swarms` 轮询结果渲染成员状态。离线模式确认父运行排队、刷新后仍排队；在线模式确认两个成员均完成、汇总结果出现，刷新后仍能读取成员与汇总。随后 Alice 将 Bob 加入**同一工作区**；Bob 通过独立浏览器上下文登录，工作区详情返回 200，但会话列表不包含 Alice 会话，直接读取该蜂群及其消息均返回 404。两次结果均 `passed=true`、`errors=[]`，各含 6 个检查点；截图为 `/tmp/agentflow-swarm-offline.png` 与 `/tmp/agentflow-swarm-online.png`，在线截图能看见两名 DSh 成员和汇总内容。Alice 页面控制台及 HTTP 错误收集为空。

这补足了确定性 DSh fixture 下的浏览器基本路径和同工作区跨用户私密隔离，不是本机真实 DSh 账号成功调用，也不证明三 CLI 同屏、进程中断恢复、完整权限/审批矩阵或 D4 对照评测。D 继续 `partial`。
