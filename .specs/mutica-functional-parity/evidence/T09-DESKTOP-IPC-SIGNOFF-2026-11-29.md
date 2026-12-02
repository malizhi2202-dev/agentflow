# T09 Desktop IPC 权限 / 生命周期定向签核（2026-11-29）

基准 Mutica SHA：`757732a205239357e8893ffbf20b8cb465bc1a83`（`/home/malizhi/ai/multica` HEAD 匹配且工作树干净）。本文件只核对高风险行为，不改产品代码、不运行测试；“有直接行为证据”表示源码路径加现存定向测试能证明局部行为，不代表完整 Electron 集成或 parity 已验收。状态针对具体边界逐项记录；Desktop-only 和候选映射不自动算作 AgentFlow 通过。

## 签核摘要

| 流程 | 状态 | 判断 |
|---|---|---|
| auth token 与账号切换 | **有风险差异** | Mutica 确有 Main→主 renderer 的深链 token 传递；Issue 窗口只收账号 ID 状态，并在主账号切换/登出时关闭。已有协调器单测，但实际 IPC、登录/daemon token 竞争时序未集成验证。AgentFlow 使用 HttpOnly cookie 作为 Web 身份真相源，不存在等价的 renderer token IPC；daemon executor 凭据是另一条注册/身份通道。 |
| daemon token / API URL / start-stop | **有风险差异；AgentFlow 无对应 Desktop IPC** | Mutica 主进程接受 renderer 传入 token、userId、URL，并可写入本地 profile、重启或停止 host daemon；能看到有限生命周期串行化，但 IPC sender、当前会话与 token-user 绑定未校验。AgentFlow 有受控 executor/task 生命周期，不等价于本机 Electron daemon manager。 |
| local-directory pick / validate | **只有静态证据（Mutica IPC）；AgentFlow 为相邻但不同功能** | Mutica picker 与 validator 有实现，但未找到针对这两个 handler 的定向测试或 renderer 调用。AgentFlow 项目资源将路径绑定到 owner executor，API 做路径语法和能力校验，executor 在真实宿主机访问目录；没有系统目录选择器或任意本机路径探测 IPC。 |
| native notification / click | **有直接行为证据（局部）；AgentFlow 无 native click 对应功能** | Mutica 对 payload 校验、焦点去重、当前会话门控、账号代次变化后丢弃 click 有单元/入口逻辑证据；没有完整 Electron 点击/队列集成测试。AgentFlow 有按用户/工作区授权的 inbox 和 UI 测试，不提供 OS banner/click IPC。 |

## 逐项证据

### 1. `auth:token` 与账号切换

**Mutica 行为及边界。** `apps/desktop/src/main/index.ts:188-197` 从 `multica://auth/callback?token=...` 取 token，经 `dispatchToMainRenderer("auth:token", token)` 发给主 renderer；`index.ts:158-185` 的派发目标明确是 `mainWindow`，窗口未就绪时走队列并确保主窗存在。preload 在 `apps/desktop/src/preload/index.ts:144-146` 暴露 token listener。由此可直接证明“Main 将深链 token 交给主 renderer”，但这不是 token 留在 Main 的设计，也未从这几处证明 token scope、有效期、renderer 存储策略或深链来源认证。

账号联动是另一条 IPC：`index.ts:749-767` 只接受能映射到 BrowserWindow 且解析成功的报告；只有 mainWindow 报告会更新主会话并在身份变化时增加 `authSessionGeneration`、清掉待投递 `inbox:open`。Issue window 报告仅更新该窗状态。`apps/desktop/src/main/auth-session-coordinator.ts:8-12,30-79` 保存主/Issue userId，登出或换账号关闭 Issue windows；`index.ts:465-493` 注册、销毁时清理其登记。Renderer bridge `apps/desktop/src/renderer/src/platform/auth-session-bridge.tsx:4-28` 只在已认证或确定未认证时报告用户 ID，不广播 token。测试 `apps/desktop/src/main/auth-session-coordinator.test.ts:8-67` 覆盖同账号保留、主账号变化关闭所有 Issue 窗、logout/change generation 和 stale/missing issue session；`apps/desktop/src/renderer/src/platform/auth-session-bridge.test.ts:4-17` 覆盖不确定 auth 状态不报告。**直接行为证据仅覆盖 coordinator / bridge 纯逻辑，不覆盖 Electron sender/窗口集成、冷启动 token 到达顺序、同用户重登录、旧深链 token 或 auth token 和 daemon token 同时更新的竞态。**

**AgentFlow 对照。** `frontend/src/stores/auth.ts:40-61,81-110` 将 `/api/auth/me` 的服务器结果作为身份来源，logout 先调用 `/api/auth/logout`，广播只携带不透明 nonce；`backend/routes/auth_api.py:195-202,205-229` 登录/续期通过 HttpOnly cookie，不在登录 JSON 回传 session token。现有 `backend/tests/test_auth_sessions.py:203-214,229-260` 验证 cookie 登录、logout revoke、refresh replay 行为；`frontend/src/__tests__/auth-sync.test.tsx:21-77` 覆盖跨 tab 身份变更、旧请求失效及仅发送 opaque nonce。没有 AgentFlow 对应 `auth:token` Desktop IPC。AgentFlow 的 PAT/Executor 身份用于远程执行认证，不应映射成该 renderer handoff 的 parity 通过。

**状态：有风险差异。** 源码能证明账号隔离意图和局部 coordinator 行为；但 Mutica 的深链凭据暴露面与 AgentFlow cookie-only Web 身份机制不同。最小缺失验证：Electron 集成测试覆盖 token deep-link 的唯一接收窗/主窗未就绪队列，切换 A→B 与 logout 时旧 notification/navigation/event 失效，并验证旧 token 不会覆盖 B 的 daemon credential。另需确认当前产品确实需要 desktop token deep-link 后，再谈与 AgentFlow 叶项的行为等价。

### 2. daemon token、目标 API URL、start / stop

**Mutica 行为及边界。** `apps/desktop/src/main/daemon-manager.ts:1348-1404` 注册 handler：`daemon:set-target-api-url` (`1353-1362`) 将 renderer URL 原样设为 target，关闭期望 daemon、失效 profile 并 poll；`daemon:start/stop` (`1363-1371`) 修改 desired-running 后进入 `lifecycleOperations.runForeground`；`daemon:sync-token` (`1384-1391`) 接受 renderer 传入的 `token,userId`，写入凭据，并在发现 user mismatch 时重启；`daemon:clear-token` (`1393-1396`) 停止并清除；`daemon:reauthenticate` (`1397-1404`) 传入 token/userId，串行执行重新认证。preload 将这些 API 暴露给 renderer：`apps/desktop/src/preload/index.ts:253-281`。

安全与生命周期上的实质边界：相关 handlers 的参数均以 `_e` / `_event` 忽略 sender，注册点未见当前窗口、认证状态或 token-user 对应关系检查；`syncToken` (`daemon-manager.ts:694-736`) 仅比较本地 sidecar 的 userId，JWT 向 `targetApiBaseUrl/api/tokens` 换 PAT（`648-676`），不是验证传入 token 确属所报 userId；写入 profile config / sidecar (`731-734`)；换账号后尝试重启运行中的 daemon (`739-762`)。`set-target-api-url` 未在此 IPC 入口验证 scheme/host，且 URL 是 JWT 换 PAT 的目的地。生命周期 foreground 操作有串行化，但 `sync-token` 自身并未通过 `lifecycleOperations.runForeground` 包围写 token + account-switch restart 这一整段。

Mutica 定向测试只发现 Renderer reauth/login/session teardown 单测：`apps/desktop/src/renderer/src/platform/daemon-reauth.test.ts:45-114`、`daemon-login-sync.test.ts:67`、`session-teardown.test.ts:41`；它们证明 UI/helper 在 mock IPC 返回时的调用决策，未验证主进程 handler 的 sender ACL、token 绑定、URL 验证、配置落盘权限或并发账号切换。未发现 daemon manager IPC handler 的行为集成测试。**故为只有静态证据的 IPC 输入/主进程副作用；串行 lifecycle helper 有源码证据，不能外推为认证安全通过。**

**AgentFlow 对照。** AgentFlow `scripts/runtime-daemon.py` 用 executor identity token 与 API server 通信（例：`516-524,866-892,963-992`）；`backend/routes/runtimes_api.py:61-85` 走 executor authentication。项目/任务执行端有 claim lease、cancel/fencing 等服务生命周期（`backend/services/executor_queue.py:858-909`），并有运行中取消测试，例如 `backend/tests/test_runtime_executor_client.py:256-362`。这套服务端管理远端 executor/run，不启动或停止当前桌面 host 的托管 CLI daemon；未发现 daemon target API URL/token/supervisor Desktop IPC 的 AgentFlow 对应实现。会话 API 路径见上节，session cookie 也不作为本机 daemon PAT。状态不能仅按 `DMN-01` / `AG-02` 候选映射判通过。

**状态：有风险差异；host daemon IPC 无对应 AgentFlow 功能。** 最小缺失验证（若此 Desktop 能力纳入 parity / 安全验收）：对每个有写权限的 IPC 增加 main-process 测试，拒绝非预期 WebContents；验证 token 与服务器返回的用户身份匹配，账号 generation 变化时旧异步 sync 不得晚到覆盖新用户；限制 URL scheme/host 并确保敏感 token 不向非信任 host 发送；并发 set-url/sync/start/stop/reauth 时验证唯一、可恢复的最终状态及退出清理。现有源码没有证明这些控制。

### 3. `local-directory:pick` / `local-directory:validate`

**Mutica 行为及证据。** `apps/desktop/src/main/local-directory.ts:94-120` picker 从事件 sender 找窗口，否则退回传入的 `windowGetter`，弹出允许 `openDirectory` + `createDirectory` 的 native chooser，仅返回首个路径和 basename；无窗口或取消返回原因。`123-127` validator 忽略 sender，直接检查传入绝对路径的 stat、R/W access，并沿父目录查 `.git`（`38-87`），向 renderer 回报路径存在性、类型、可读写和 repo 状态。preload 暴露两个 IPC（`apps/desktop/src/preload/index.ts:208-213`）。索引中两者 renderer caller 均未找到（`.specs/mutica-functional-parity/DESKTOP-IPC.md` 对应行 35-36）；源码树未找到 `local-directory` handler 的定向测试。因此本轮只有静态证据，不能从 handler 定义推定用户路径流程可达或行为已验证。

权限风险：validator 是任意绝对路径存在/类型/可访问性探针，无 sender/project/account 授权；存在性和 Git 状态会泄露本机目录元数据。Picker 的 defaultPath 也由调用者提供，handler 返回本机绝对路径；后续是否上传或绑定未被此 IPC 自己限制。注意这里说的是 IPC 边界未实现 ACL，不代表本地 Electron renderer 已被不可信 Web 内容控制。

**AgentFlow 对照。** 没有系统目录 picker 或同宿主 validator 的 IPC。相邻项目资源 API `backend/routes/projects_api.py:641-708,714-754` 仅做路径语法、executor owner、在线能力、唯一资源等验证；其注释明确“daemon 在路径所属机器校验 filesystem”。`backend/tests/test_project_resources.py:370-468` 覆盖 owner executor 绑定、其他用户/撤销 executor 拒绝、路径不向成员披露、capability 和路径语法；`backend/tests/test_runtime_executor_client.py:936-1039` 覆盖 executor 本机 in-place 执行/锁/取消及绝对路径从事件完成数据中脱敏。此设计是 project→指定 executor 的持久绑定和执行时宿主校验，不是任意本机路径探测或 GUI 文件夹选择。

**状态：Mutica IPC 只有静态证据；AgentFlow 有相邻项目资源功能但 IPC 有风险差异/无直接对应功能。** 最小缺失验证：如果需要 parity，先确认需求是否包含选目录 UX；随后为 Mutica picker/validator 增加调用路径及权限测试，覆盖无 sender window、路径探测最小披露、符号链接/挂载/TOCTOU 和取消；为 AgentFlow 则应在实际 executor 主机验证所存路径确属所选 executor、无法借项目权限探查另一用户 host 路径。API 语法测试不能替代宿主 FS 权限测试。

### 4. `notification:show` 与原生 banner 点击

**Mutica 行为及证据。** `apps/desktop/src/main/index.ts:782-820` 先确认发送方属于 BrowserWindow：主窗需已有 active main session；Issue 窗需当前 session 与主账号一致；再由 `parseNativeNotificationPayload` 校验必需字符串和长度、检查系统支持、计算所有窗口焦点、通过 `NotificationGate` 按 itemId 去重；创建 native Notification 并捕获当前 `authSessionGeneration`。点击时只有 generation 未变才 dispatch `inbox:open`；账号变化时 `index.ts:756-761` 同时清理待发送 inbox-open 队列。Preload 对应 bridge 位于 `apps/desktop/src/preload/index.ts:160-194`。`notification-gate.ts:6-58` 实现有界 item dedupe 和 payload 限长。`apps/desktop/src/main/notification-gate.test.ts:8-68` 直接验证聚焦抑制、重复 item、suppressed item 也去重、容量上限和 malformed payload 拒绝。

这提供了局部直接行为证据，但没有端到端 Electron 测试覆盖 sender/window 真值、通知对象点击事件、窗口销毁/重建、队列 readiness 和账户 generation race。Native title/body 来自 renderer payload（限长但非服务器重取），可能展示 inbox 内容到锁屏/banner；`itemId/issueKey/slug` 对 click 的路由定位会过期，renderer 仍需通过现有服务端会话和 workspace ACL 读取资源。

**AgentFlow 对照。** `backend/routes/inbox_api.py:14-24,72-92` 要求当前用户并解析 workspace context，再按 user/workspace/principal 查询 inbox；`frontend/src/__tests__/collab-pages.test.tsx:197-329` 验证列表、读状态、归档和通知偏好等 Web UX。没有 OS notification banner 或 native `inbox:open` 点击 IPC。该相邻 inbox 功能不是 Desktop banner/click parity。

**状态：Mutica 的局部 gate/payload 逻辑有直接行为证据，端到端 click lifecycle 仍只有静态证据；AgentFlow 没有 native click 功能（inbox Web 授权功能本身有直接测试）。** 最小缺失验证：Electron 集成测试从合法与不合法 window 发起 notification，覆盖 A→logout/B switch 后点击旧通知不路由、主窗不存在时重建且 listener ready 后交付、sender 销毁时无副作用；再确认私密 title/body 是否适合 OS 锁屏展示。

## 总体结论

四条路径均不足以形成 T09 Desktop IPC parity signoff。Mutica 侧确有局部实现和少量单元测试，但未证明高权限 IPC 的 sender/account ACL 及跨异步生命周期一致性；AgentFlow 的相邻 Web/server 能力有自己的身份、workspace、executor 边界，不能推导出 Desktop-only IPC 已对应实现。下一步若要纳入 parity，优先补 auth/daemon 账号切换与 token 同步的 Main-process integration 验证，其次确认 local-directory desktop UX 是否是纳入范围的行为。
