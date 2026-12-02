# T04-2 真实前后端联调

本验收使用仓库真实 `main:app`、真实 Vite/React `main.tsx` 和 Chromium。无 Playwright API 拦截、无 FastAPI 依赖覆盖、无假 SSE；Alice/Bob 使用独立浏览器上下文和真实登录 cookie。

运行入口：`scripts/e2e/group_real_e2e.py`，用 `/home/malizhi/ai/agentflow-data/venv/bin/python` 执行。仅通过 `AGENTFLOW_TEST_DATABASE_URL` 提供有建库权限的 MySQL 连接；脚本首先把连接中的数据库名置空，只创建/使用/删除随机 `af_test_*` schema。配置、账号文件和上传目录位于临时目录，运行时执行关闭；Redis 使用独立回环端口，不接触现有 Redis 服务。

最终结果：真实联调 **12/12 GREEN**；403 条群请求/响应记录、16 条真实 SSE 事件帧，页面异常与非预期 HTTP 错误均为 0。仅代表下述已实现切片通过，不代表完整群需求或所有多媒体能力完成。

最终实际地址：FastAPI `http://127.0.0.1:60287`、Vite `http://127.0.0.1:59785`、独立 Redis `127.0.0.1:54133`。随机 schema 为 `af_test_1587555_67424781b0`，运行结束已删除；后端、前端、浏览器与 Redis 子进程均已关闭，临时账号和附件目录已清理。

## 最终通过项

1. Alice/Bob 真实登录；Alice 在页面建群并邀请 Bob。
2. Bob 未打开群时未读为 1，Alice 自己发言不增加自己的未读。
3. Bob 打开群并看到消息后，仅自己的读位置更新，未读变为 0。
4. 双人真实发送；服务端作者分别为 Alice/Bob，引用指向原消息 ID，结构化 `mentions` 为 Alice 的群成员 ID。
5. 真正 `page.reload()` 后重新进入群，作者、引用和两条消息恢复；数据库消息数量仍为 2，无重复。
6. 真实 multipart 上传 Markdown；上传者列表/下载内容一致，其他群成员不能查看未发送附件。Bob 自己也上传并成功下载附件，随后用于撤权验证。
7. 390px 整页导航完成折叠后宽度为 48px；群聊、引用、输入与发送按钮可用，无文档横向溢出。
8. 独立 Redis 内实际产生群缓存 key，`keyspace_hits=29`。
9. 在 Vite 代理端关闭 Alice 的一条真实 SSE TCP 连接，并让其浏览器离线；Bob 提交消息后恢复 Alice 网络，新的 SSE 请求携带水位续订，真实 SSE 帧与 REST 补查恢复消息，页面无重复。
10. 停止本次独立 Redis 进程后，Bob 新消息仍成功写入 MySQL，Alice REST 读取和真实 SSE SQL 补查均得到新消息。
11. Alice 在页面移除 Bob；Bob 消息 GET/POST、成员、未读、SSE、附件列表及自己原先可下载的附件均返回 404；之后 Alice 新消息没有流向 Bob。
12. 收到的 `read.updated` SSE 事件只属于接收者本人。

附件验证只覆盖**待发送 Markdown 文件的基础上传/下载/权限接口**。当前尚未完成消息绑定与附件页面入口，本轮没有声称跨成员已发送附件、图片/PDF/音视频解析或持续语音通过。正常刷新已真实验证；发送结果未知时刷新对账的专项证据仍使用此前 T04-2 fixture/Vitest，不混称本轮真实联调证据。

截图：`T04-2-real-e2e-desktop.png`、`T04-2-real-e2e-mobile.png`、`T04-2-real-e2e-members.png`、`T04-2-real-e2e-redis-fallback.png`、`T04-2-real-e2e-revoked.png`。

## 脚本校正与移动端核实

Chromium 的 `setOffline(true)` 单独使用时未切断已有 SSE TCP，旧连接仍收到事件，故早期“必须出现新连接”的断言未成立。`T04-2-real-e2e-transport-injection-diagnosis.json` 保留该诊断记录；最终脚本增加真实代理连接关闭，只进行传输故障注入，不改写请求或响应。

早期 `T04-2-real-e2e-mobile-transition.png` 捕获了导航从 200px 缩至 48px 的动画中间帧，看似挤压群聊。最终等待布局稳定后确认是截图时序问题，产品已有自动折叠能力，**未修改 App 或导航样式**。

## 真实联调暴露的阻断

两轮均完成真实登录和建群。第一轮打开群 SSE 后，成员页一直加载；第二轮邀请 Bob 成功，但首次群发消息超时。此后其他 REST 请求也等待。

`T04-2-real-e2e-red-backend.log` 的 SIGUSR1 线程栈确认：事件循环主线程同步执行 `group_chat_api.generate → chat_events.read_group_event_ids → require_group_member → lock_workspace_for_admission`，阻塞于 PyMySQL socket read。`T04-2-real-e2e-lock-processes.json` 记录本次隔离 schema 的 `SELECT workspaces.id ... FOR UPDATE` 已等待 42 秒。最终出现 MySQL 1205 锁等待超时。

根因是异步 SSE 处理中的同步数据库锁等待阻塞事件循环，使其他请求的响应/依赖清理无法及时继续。后端修复由负责后端的代理实施：把握手、每批读取及逐事件鉴权放入工作线程，Session 在同一工作线程内创建和关闭。

失败证据：

- `T04-2-real-e2e-first-failure.json`：第一轮请求记录。
- `T04-2-real-e2e-red-result.json`：第二轮真实页面请求记录和失败位置。
- `T04-2-real-e2e-red-environment.json`：第二轮服务地址、随机 schema 及已删除确认。
- `T04-2-real-e2e-red-backend.log`、`T04-2-real-e2e-lock-processes.json`：栈与锁等待现场。

最终运行结果记录在 `T04-2-real-e2e-result.json` 和 `T04-2-real-e2e-environment.json`，后者保存实际服务地址和最终 schema 清理状态；`T04-2-real-e2e-browser.log`、`T04-2-real-e2e-backend.log` 保存运行日志。所有用户和消息为专项验收生成的合成数据。

本代理变更范围仅为 `scripts/e2e/group_real_e2e.py`、`scripts/e2e/group_real_e2e.cjs` 和本证据目录 `T04-2-real-e2e-*` 文件。SSE 产品修复和专项后端测试由后端实施代理完成；本代理没有编辑 backend、TASK、App、导航样式或群组件业务代码。

新版 SSE 使用持久异步 Redis 订阅及合并成员/事件读取后，本文件所列 12 项已重新执行并通过。此前通过证据冻结在 `T04-2-real-e2e-frozen-before-sse-update/`；本文件地址、统计和顶层 result/environment 为本次最新结果。
