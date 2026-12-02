# AUTH-SESSION-01：固定源码核对与增量验收（2026-11-28）

## 固定 Mutica 合同

- `server/internal/handler/session.go::RefreshSession`：只允许有效交互会话；过早请求返回 `renewed=false` 和复查间隔；cookie 客户端只通过 `Set-Cookie` 接新 JWT，Bearer 客户端在响应体接新 JWT；PAT/任务/云节点凭据不能换会话。
- `server/internal/auth/session.go` 明确声明无状态 JWT 的限制：续签只移动新 JWT 的 `exp`，旧 JWT 继续有效直到其原到期时间；登出清 cookie，本身不撤销已泄露 JWT。此前候选合同要求“刷新后旧 session 失效”不符合该固定源码，已更正。
- `server/internal/handler/auth.go::Logout` 仅调用 `ClearAuthCookies`；固定 `server/cmd/server/router.go` 没有管理员或本人 session 撤销路由。此前候选合同中的“管理员/本人撤销”是 AgentFlow 自有能力，不能作为 Mutica 缺口或验收前提，已从固定源合同移出。

## AgentFlow 本轮增量

- `backend/services/session_service.py::refresh_session` 对 MySQL 会话行加锁，仅活跃且处于绝对期限后一半的会话可续签；旧 token 哈希对应行与新 token 哈希对应行在同一事务中分别吊销/插入。新会话获得新的空闲与绝对期限；过期和已吊销行不可复活。
- `POST /api/auth/refresh` 只接受交互 cookie；PAT 返回 400。响应体不含会话密钥，续签后只写 HttpOnly cookie；未进入窗口返回 `renewed=false`。AgentFlow 即时吊销旧 opaque token 是比 Mutica 无状态 JWT 更强的撤权差异。
- `frontend/src/stores/auth.ts` 在窗口重新聚焦/恢复可见时核对身份再请求刷新；用户近期交互时也按十分钟节奏检查。隐藏或长期闲置页面不会因定时器续期。另一 tab 抢先轮换导致刷新 401 时重新读取同一 cookie 的身份；若先行的 `/api/auth/me` 携带旧 cookie 返回 401，也做有限次短间隔重查，确认共享 cookie 仍不可用后才清空私有 UI。

## 测试与待补

- disposable MySQL 定向 `TestIdentityChain.test_refresh_rotates_near_deadline_and_replay_fails` 与 `test_refresh_rejects_pat_and_expired_cookie`：2/2 通过，覆盖未到窗口、cookie 续签、旧令牌重放、PAT、过期会话。
- disposable MySQL 整组 `tests.test_auth_sessions` **49/49**，含两条并发请求只产生一个有效替换会话，以及刷新后管理员改变角色或停用账号，旧会话均立即失效（401）。前端 `auth-sync.test.tsx` **9/9**。新增的旧身份请求竞态用例先以 1 次请求后误清 UI 的结果失败，再修复为重查并保留当前会话；前端 typecheck、目标 ESLint、生产 build、Python/Node 语法检查与 `git diff --check` 通过。
- 当前代码的离线浏览器 CLI 登录流程复跑 `passed=true, errors=[]`，覆盖页面登录/授权/本机回调/PAT 使用；该流程未跨越会话续签窗口，不能充作浏览器续期验收。
- 5173 前端开发服务热更新而 8000 后端无自动重载；本轮重启 `agentflow-backend.service` 后 `active`，`GET :8000/api/health` 为 200，`POST :5173/api/auth/refresh` 匿名请求为 401（路由已加载且需身份），daemon report 随后返回 200。此为部署健康检查，不替代已登录浏览器续期验收。
- `SESSION_REFRESH_UI_ONLY=1` 在隔离 MySQL + Chromium 上分别跑离线/在线模式，两次均 `passed=true, errors=[]`。夹具只把本次临时库中的当前会话移入续期窗口；两个标签页都显示工作台。聚焦第一个标签页后拿到新的 HttpOnly cookie，响应体没有 token，旧 cookie 的 `/api/auth/me` 返回 401；第二个标签页读取共享 cookie 后保持工作台。再次轮换时有意拦截第二标签页先发出的 `/api/auth/me`，让它携旧 cookie 收到 401；重查后仍保留登录。最新两个模式的截图为 `/tmp/agentflow-auth-refresh-offline-1298124.png`、`/tmp/agentflow-auth-refresh-online-1299397.png`，见测试 JSON 输出。脚本验证 URL、标题、非空工作台、无 Vite overlay 和页面脚本错误。验收脚本只在本模式使用显式共享 browser context，CLI 授权浏览器回归仍 `passed=true, errors=[]`。
- `tests.test_workspaces_api.WorkspacesApiTests.test_session_refresh_does_not_preserve_removed_workspace_access` 用真实用户、真实登录、工作区成员和 MySQL 会话：续签前后成员可读工作区及任务；owner 移除后，同一有效会话仍可调用全局 refresh，但工作区详情和任务均 404、工作区列表不再包含该项。工作区模块整组 **32/32** 通过。这证明续签没有把旧成员关系固化进会话；不代表在途执行的输出侧已完成撤权验收。
- 待验：真实 Bearer 交互客户端是否属于 self-host 范围、在途资源权限撤销与完整角色矩阵、T19 同版终验。保持 `partial`。
