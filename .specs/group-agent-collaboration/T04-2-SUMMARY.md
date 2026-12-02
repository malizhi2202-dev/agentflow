# T04-2 群消息作者、引用、提及与未读

日期：2026-11-30。状态：实现、专项、类型检查与构建已收口，待主代理最终独立复审/门禁。只覆盖群消息交互，不代表完整群协作或全部四页功能验收。

## 已实现

- `GroupChat` 使用批准原型的会话导航、聊天主区、群工作空间层次。人类和 Agent 有独立作者、身份标签和语义色；自己的消息靠右。作者来自 `sender_user_id` / `agent_id`，不猜作群主或默认 Agent。
- `GroupComposer` 支持引用回复、按群成员 ID 发送结构化提及、互斥的 @所有人、未授权 Agent 禁选、搜索/方向键/Enter/Escape、中文组合输入防误发、Shift+Enter 换行。
- 独立 `groupChat` store 与 `groupChatEvents` 接群专用 `messages/read/unread/events`；旧 ChatWindow 和私聊路由没有改动。
- 历史分页保留阅读位置；新消息在较早阅读位置不自动滚到最新。已读仅在前台且处于最新位置时更新；列表和群内未读均按当前用户返回值展示，旧水位/旧读游标不覆盖新值。
- 消息补查与历史分页分别有独立游标，不能用事件水位、POST 回执或旧消息重放 ID 代替。发送回执可能越过同时到达的他人消息，此时不跳过补查，也不提前标其已读。
- SSE 仅唤醒鉴权 REST 回读，携带工作区与最后事件 ID；重复、跨群、损坏及旧连接事件不改消息。断线退避重连、回源失败后继续恢复，并保留五秒补查。关闭群释放连接和定时器。
- 成员页与消息页往返不重置发送状态；账号/工作区/群切换隔离在途响应；撤权清除当前消息与提及候选并禁用发送。

四页导航中，群聊已接线；工作、资料、待我处理明确禁用并说明后续接入条件，没有展示假工作、资料或成功结果。群成员入口复用 T04-1。

## 独立复审后的发送幂等补强

主代理指出“只能重试不能放弃”与“离开/刷新清空待确认消息”的风险，已同批处理：

1. 发送前把必要 outgoing 内容和 `client_message_id` 存入当前标签页 `sessionStorage`，按账号、工作区、群隔离。存储写入失败时**不发送 POST**。
2. 网络结果不明时冻结原请求，重试使用原 key 与原内容。允许显式“放弃本次草稿”并继续编辑；结果不明时提示放弃后重新发送可能重复。明确 4xx 拒绝显示可修正重发。
3. 成员页、切群或刷新后先验证当前群权限，再恢复草稿。读取返回消息按“当前作者 + client key”对账；确认已提交则清除，不再 POST。未找到则恢复原 key 重试，即使已提交消息已不在最近一页，后端同 key 重放也保持去重。
4. 成功或用户显式放弃才移除对应待确认草稿；登出、切账号清理旧账号草稿。工作区之间不展示彼此草稿。损坏草稿不会静默换 key，必须显式放弃后解除发送阻止。
5. `sessionStorage` 范围是当前标签页：普通刷新和同标签页导航可恢复。关闭标签页/浏览器清理站点数据会丢失本地待确认状态，此时仍保留服务器已提交历史；不承诺浏览器数据被删除后的客户端草稿恢复。

## 文件边界

主代理批准扩展为独立群组件/store/SSE 模块，实际代码文件：

- 新增 `frontend/src/components/chat/GroupChat.tsx`
- 新增 `frontend/src/components/chat/GroupComposer.tsx`
- 新增 `frontend/src/stores/groupChat.ts`
- 新增 `frontend/src/utils/groupChatEvents.ts`
- 新增 `frontend/src/__tests__/group-messages.test.tsx`
- 修改 `frontend/src/pages/ConversationCenter.tsx`
- 修改 `frontend/src/stores/chat.ts`（逐群未读，有界四请求批次）
- 修改 `frontend/src/components/chat/types.ts`
- 修改 `frontend/src/components/chat/group-chat.css`
- 修改 `frontend/src/components/chat/GroupMembers.tsx`（可选返回按钮文字，供返回群聊复用）

另有本 SUMMARY 与 `evidence/T04-2-*` 证据。前置 T04-1 候选工作区过滤修改及测试单独记录在其 SUMMARY。不改 ChatWindow、backend、TASK、生产配置或数据库；保留既有脏改。

## 验证

- 初始 RED：`npm --prefix frontend test -- group-messages.test.tsx`，**2 failed**，6.52s，缺少群消息正文与群输入入口，退出码 1。
- 首轮 GREEN：同命令 **2 passed**，8.95s。随后扩充引用/@/IME、重试/放弃、分页、已读、身份隔离、SSE、会话存储与刷新对账用例。
- 最终回归：`npm --prefix frontend test -- group-messages.test.tsx group-members.test.tsx ConversationCenter.test.tsx chat-store.test.ts chat-request-isolation.test.ts`，**5 files / 67 tests passed**，25.08s，退出码 0；群消息 23 + 群成员 16 + 会话中心 11 + 私聊 store 12 + 在途隔离 5。无 React act 警告。[原始日志](evidence/T04-2-vitest.log)。
- 类型检查曾发现 nullable 待确认变量的 TS 收窄问题，已补显式守卫；最终 typecheck/lint/build 结果在收口段记录，不能拿此前构建替代。
- 跟踪文件 `git diff --check` 与新增文件行尾空白检查通过。

最终收口：`npm --prefix frontend run typecheck` 退出码 0；定向 ESLint 覆盖上述 TS/TSX 与两份群专项测试，退出码 0、无警告；`vite build --outDir /tmp/agentflow-t04-2-final-build` 退出码 0，**built in 41.32s**。只写临时构建目录，未覆盖项目 dist 或部署。构建后仅将存储失败提示中的“本次消息”澄清为“本次请求”，避免将本次未提交的重试误解为原请求一定未送达；没有改变行为或测试断言。

## 浏览器验收

当前工具目录没有 Browser 插件，沿用已安装 Playwright/Chromium。1440×960 与 390×844，临时 Vite 地址 `http://127.0.0.1:5174/group-message-qa.html`；验证结束已停止服务。

**模式：隔离 API 合同夹具，不是真实 FastAPI/MySQL E2E。** SSE 使用本机 HTTP 事件流夹具，浏览器执行原生 EventSource。消息、成员、授权等均为明确测试数据，不把示例 Agent 回复当作模型真实执行。

7 条检查通过：三栏/作者/引用及四页边界；键盘选择 @ 与引用发送；补查新消息不抢滚动与个人已读；成员页往返；真正 `page.reload()` 后已提交消息对账清除（仅一次 POST）；真正刷新后未提交消息同 key 重试（两次 POST 的 key 相同）；390px 分层与输入可用且无横向溢出。

`passed=true`、非预期 `errors=[]`。两条 `net::ERR_FAILED` 是刻意注入响应丢失的预期错误，单列在 `expected_errors`，没有隐去或误报为生产故障。无框架错误遮罩。

[桌面截图](evidence/T04-2-desktop.png) · [手机截图](evidence/T04-2-mobile.png) · [结果及请求记录](evidence/T04-2-browser-result.json) · [可重跑脚本](evidence/T04-2-browser.mjs)。脚本使用本机现有工具绝对路径，无凭据。

真实后端整条浏览器联调、真实 Agent 接单执行、媒体/语音和完整群协作验收仍待后续任务；本专项不能代替它们。

独立静态复审指出并推动修复网络结果不明时切群、进入成员页或刷新会丢失 `client_message_id` 的问题；最终核对账号/工作区/群隔离、先鉴权后恢复、已提交对账、未提交同键重试、存储失败时不发请求、显式放弃及桌面/390px 截图，未见新阻断。主代理结合 67 项回归、typecheck/lint/build 与隔离浏览器证据，确认仅群聊文本前端子合同门禁通过，真实 FastAPI/MySQL 浏览器联调仍待后续。

## 复用与六维自查

- 沿用先前读取的 CodeKit、React best practices、CLAUDE、UI-DESIGN 与批准原型；`rg` 检索会话组件、请求包装、SSE 与日期工具，确认旧 `subscribeToChatEvents` 固定走私聊入口，所以新增群专用订阅，复用相同“事件唤醒、REST 为事实源”原则。
- HTTP 沿用 T04-1 的 `groupRequest` / `dedupedFetch`、Cookie 身份与工作区 wrapper；状态沿用 Zustand；图标、字体、CSS token、按钮/面板沿用现有工程。时间仅作本地展示，没有增加日期或编辑器依赖。
- R1：消息、输入、成员、状态与事件分文件；不把群协议塞入旧 ChatWindow。R2：仅批准文件及证据。R3：权限错误/请求包装复用，消息合并按 ID 统一。R4：没有引入新的状态机框架/队列/缓存依赖。R5：页面使用群 store，底层模块不反向依赖页面。R6：作者/消息/事件/历史/已读游标区分，不用一个 ID 冒充另一含义。
- 原生 textarea/select/button、EventSource、sessionStorage、ResizeObserver 已满足本片；无新依赖。新增样式只用既有颜色 token，不增加全局渐变/颜色字面值。无 scrollIntoView、全局样式对象或虚构活跃量。
- 群发消息、Agent 真正执行和四页工作面板是不同验收范围；UI 未将后两者标作已完成。
