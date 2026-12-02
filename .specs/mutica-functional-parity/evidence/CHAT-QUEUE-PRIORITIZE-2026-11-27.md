# CHAT-QUEUE-PRIORITIZE-01 实施证据（2026-11-27）

## 行为

- `POST /api/chat/runs/{run_id}/prioritize` 只接受当前用户、当前 workspace 内自己拥有的 Web 会话 queued run。
- 必须有尚未请求停止的 running run；目标已经领取/结束、无 active、会话归档、不是 Web 会话均拒绝。
- 目标优先级写为 1，同会话其他 queued 项回到 0，并请求停止 active run。二者由 stop 函数的同一数据库提交持久化。Foreign owner 不泄漏对象，返回 404。
- Worker 按 `priority DESC, id ASC` 选候选。同一会话任意 running run 都会阻止 queued run 并发执行；较低优先级的 queued run 不阻止显式提前项。active run 完成取消后，被选项会最先领取。
- 当前会话 UI 对排队消息提供“下一条执行”，停止已请求后隐藏重复操作。停止沿用既有恢复输入行为。

## 复现与验证

- RED：
  `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_queue.ChatQueueTests.test_prioritize_queued_chat_run_stops_current_run_and_persists_priority tests.test_chat_queue.ChatQueueTests.test_prioritize_queued_chat_run_is_owner_only`
  预期缺失路由，owner 测试 404，优先级测试失败。
- GREEN：
  `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_queue`
  25/25 OK；覆盖优先级落库、active stop 请求、worker 下一条选择、foreign owner 拒绝、既有 FIFO/单会话串行及队列 ACL。
- Migration 纪律：
  `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_migrations_discipline`
  7/7 OK；新增 migration 156 在旧版 `chat_runs` 表上增列并保持幂等。
- Frontend：`npm test -- --run src/__tests__/ChatPendingRuns.test.tsx src/__tests__/ConversationCenter.test.tsx`，15/15；`npm run typecheck`、`npm run lint`、`npm run build` 通过。

## 未验收

- 本轮没有运行离线/在线 Chromium 全流程；必须在 T19 最终交付版本复验迁移、HTTP 操作和队列更新。
- 这只覆盖 CHAT-QUEUE-PRIORITIZE-01 的首批实现，不代表 CHAT-QUEUE-CLEAR-01、T09 清单封口或全目标完成。
