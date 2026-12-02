# CHAT-QUEUE-CLEAR-01 实施证据（2026-11-27）

## 语义与实现

- 固定 Mutica SHA 的清空动作只作用于未领取 follow-up，保留 positional head（即使它仍 queued），取消对应任务并删除 user input 与空 assistant placeholder。
- AgentFlow API：`DELETE /api/chat/conversations/{conversation_id}/pending-runs`。仅允许当前 workspace 中会话 owner 操作未归档 Web 会话。
- 有 active ChatRun 时保留 active run，清除所有 queued follow-ups；没有 active run 时按 `priority DESC, id ASC` 保留一个 queued head，清除其余项。
- 每个 cleared ChatRun 状态转为 cancelled，并保留运行审计记录；消息外键先置空再物理删除用户输入和空助手占位。`SceneRun` 有关联时同事务请求取消并断开指向将删除消息的来源引用。更新期间先锁 Conversation/queued ChatRun；worker claim 使用 queued 状态 CAS，因此 claim 先完成的行不会被清理查询当成 queued 输入删除。
- `157_chat_run_clear_history` 将 ChatRun 的两条消息 FK 改为 nullable；它是 expand-only、重复执行安全。由于清空后的行可能具有 NULL，不能安全收紧回 NOT NULL，故未提供该迁移的 down；迁移回退工具会因此拒绝跨越此版本，必须 forward-fix。
- 当前 AgentFlow 没有 chat-message attachment 表/上传 API；Mutica 的随输入删除附件语义没有现存 AgentFlow 对应物，另列为 parity 缺口，不声称已对齐。

## RED 与验证证据

- RED：新增 owner 清空和 foreign owner 用例后，在新增接口前执行同一测试，分别得到预期 `405 Method Not Allowed`，表明路由缺失。
- MySQL：
  `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_queue`
  **30/30 OK，51.720s**。覆盖没有 active 时保留 unclaimed head、active head 保留、queued 后续取消、消息删除、run 审计状态/nullable FK、foreign owner 与完整队列既有行为。额外的 `test_clear_racing_worker_claim_preserves_head_and_never_runs_cleared_followup` 用两个独立 MySQL session 与 barrier 同时执行 worker claim 和清空：队首最终 done，后续 run cancelled 且两条消息记录删除。
- Migration：`tests.test_migrations_discipline` **7/7 OK，27.109s**；m157 旧版非空列改 nullable 与重复应用均通过。
- 邻接生命周期回归：`tests.test_chat_archive tests.test_chat_unread tests.test_chat_online_cancellation` **23/23 OK，29.045s**。
- Frontend：`npm test -- --run src/__tests__/ChatPendingRuns.test.tsx src/__tests__/ConversationCenter.test.tsx` **16/16**；typecheck、ESLint、production build 通过。
- Offline browser：
  `QUEUE_UI_ONLY=1 AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py`
  `passed=true`、`errors=[]`；实际建立两条 offline queued 输入、确认清空、检查 DELETE 204，持久队列只剩原 head，读取会话消息也不再出现 follow-up 正文。
- Online browser：附加 `BROWSER_ACCEPTANCE_MODE=online` 执行相同脚本，exit 0、`passed=true`、`errors=[]`；覆盖在线空队列显示。

## 未验收项

- 并发测试覆盖了一个 claim-vs-clear 交错和主要不变量；Mutica 固定 SHA 本身没有 claim-vs-clear 专门竞态测试，因此 AgentFlow 未逐一复制胜负顺序。最终版本全套一致性仍由 T19 复验。
- T19 最终同版本浏览器、数据库部署迁移和全量回归待完成；此叶保持 `partial`。
