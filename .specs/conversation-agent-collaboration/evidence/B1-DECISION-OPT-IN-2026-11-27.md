# B1 决策模型默认关闭与逐轮选择验收记录

日期：2026-11-27  
状态：aligned（B1 批次验收条件通过；B2/B3 仍待验）

## 实现范围

- MySQL migration `166_chat_decision_model_opt_in` 为 `conversations` 增加会话默认值，为 `chat_runs` 增加入队时冻结的逐轮选择；历史行均默认关闭。
- Web 会话默认值由 owner 在会话中心设置。工作区和 owner 条件由服务端检查；非 Boolean 输入拒绝。
- Web 每轮可以覆盖会话偏好。队列入队时写入 `ChatRun`，worker 恢复时使用持久化选择；未显式选择时读取会话默认值。非 Web 渠道默认关闭。
- 只有选择开启时才执行 chat intent classifier。若未绑定健康 `chat_triage` 模型，classifier 不会请求推理端点。
- UI 提供会话默认开关、逐轮开关和恢复会话默认值操作。

## 后端及迁移证据

命令：

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_migrations.TestMigrations.test_chat_decision_opt_in_migration_defaults_existing_rows_off \
  tests.test_migrations_discipline.TestMigrationDiscipline.test_each_migration_is_idempotent_on_its_own \
  tests.test_api_integration.TestChatApiIntegration.test_send_message_passes_explicit_decision_model_choice \
  tests.test_api_integration.TestChatApiIntegration.test_send_message_rejects_non_boolean_decision_model_choice \
  tests.test_api_integration.TestChatApiIntegration.test_decision_model_session_preference_is_private_and_persisted \
  tests.test_chat_async_web.AsyncWebChatTests.test_decision_triage_is_not_called_by_default_and_choice_survives_queue \
  tests.test_chat_async_web.AsyncWebChatTests.test_explicit_turn_choice_is_frozen_in_run_and_session_false_can_override \
  tests.test_chat_async_web.AsyncWebChatTests.test_opted_in_but_unbound_decision_model_performs_no_inference_request
```

结果：**8 tests OK**。Migration test 建立旧结构与已有行，确认两个新字段默认 `0`、重复迁移幂等、rollback 移除字段。API/worker 用例使用 disposable MySQL 验证默认关闭不调用 classifier、显式逐轮开启会调用、会话默认开启可被单轮关闭覆盖、未绑定时 `_completion` 零调用、owner 私有偏好和列表回读。

## 前端与浏览器证据

- `frontend`: `npm run typecheck` 通过。
- `frontend`: `npm test -- --run src/__tests__/ChatWindow.test.tsx`，**21/21** 通过。
- `frontend`: 目标文件 ESLint 通过。
- `frontend`: `npm run build` 通过。
- Python 修改文件 `py_compile` 通过。
- 隔离 offline Chromium：`AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' BROWSER_ACCEPTANCE_MODE=offline DECISION_OPT_IN_UI_ONLY=1 python -u scripts/e2e/run_browser_acceptance.py`，`passed=true`、`errors=[]`。浏览器设置会话默认开、刷新后读回，发送一轮继承默认值，再显式关闭单轮。
- 隔离 online Chromium：同命令设置 `BROWSER_ACCEPTANCE_MODE=online`，结果 `passed=true`、`errors=[]`。
- 两种模式均由 runner 在 Chromium 结束后直接查询各自 disposable MySQL：会话 `decision_model_enabled=1`，默认继承轮 `ChatRun.decision_model_enabled=1`，单轮覆盖轮 `=0`；canary 内容仅存在于各自临时 schema。

## 尚未验收

- 用真实已登记 `chat_triage` 模型验证推理、审计和运行详情记录（由 B3 验收）。
- B2 低置信、超时、非法输出及 ACL/审批不变性；B3 真实模型性能。
