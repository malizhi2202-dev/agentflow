# T03-1a 旧私聊与群会话隔离

2026-11-30。本片源码和真实隔离 MySQL 验证完成，独立门禁结果由主代理记录。原 T03-1 拆成 a/b；仅 a 完成，不代表已经可建群。`Conversation.agent_id` 仍非空，本片没有新增迁移、开放群入口、生产迁移、重启或提交。

## 改动与复用

- `routes/chat_api.py`：复用现有身份/工作区鉴权和404语义，在共享会话入口及独立查询中要求 `kind=direct`。覆盖私聊列表、消息、待处理运行、停止/优先级、群owner也不能绕过的各项会话修改，以及建议生成/SSE的二次鉴权。
- `services/chat_service.py`：列表、未读统计、消息读取、发送admission、渠道admission、标题、归档和删除均限制direct；删除前后两次锁查询都检查，关联场景的会话清理也排除群。
- `services/chat_queue.py`：在候选 LIMIT 20 之前排除群；claim锁与执行前重读继续检查direct。清队列、停止、在线admission和停止草稿恢复同样拒绝群。群积压不阻塞正常私聊队列。
- `tests/test_group_private_isolation.py`：11项真实MySQL测试，使用群owner自身作为攻击主体，避免只验证陌生人无权限。17个会话ID路由均404，消息/运行/已读/标题/归档不变；服务入口拒绝；21条群候选不挤占私聊；claim后kind变化不调用Agent；SSE持续订阅不泄露后续群事件；保留direct正例。

只复用现有查询、锁顺序、认证fixture与隔离runner，没有新框架、缓存、schema或群权限抽象。`kind` 是会话类型隔离条件，不是群成员鉴权的替代品。

## TDD与验证

首次RED（新隔离7项）：`Ran 7 tests in 31.013s`，`failures=22, errors=1`。旧路径确实返回群消息、允许改标题/归档/删除及发送；删除群后最后读取导致ObjectDeletedError。未将RED错误误报成环境故障。

首次GREEN（同7项，修正last_read_at默认非空的测试断言）：`Ran 7 tests in 29.344s`，OK。随后加入队列候选上限、claim后变化、online admission/草稿、SSE二次校验，最终组合如下。

所有命令从仓库根执行，`python` 实际为 `/home/malizhi/ai/agentflow-data/venv/bin/python`。受控启动从现有backend环境读取连接，只将其传给 `AGENTFLOW_TEST_DATABASE_URL`；runner创建随机 `af_test_*` schema并清理，不输出凭据、不操作生产schema。

```text
python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_group_private_isolation \
  tests.test_chat_events \
  tests.test_chat_suggestions \
  tests.test_chat_pinning \
  tests.test_chat_agent_pinning \
  tests.test_chat_queue.ChatQueueTests.test_offline_send_survives_new_session_then_runs_once_when_online \
  tests.test_chat_queue.ChatQueueTests.test_clear_queued_chat_followups_preserves_head_and_deletes_followup_messages \
  tests.test_chat_queue.ChatQueueTests.test_prioritize_queued_chat_run_stops_current_run_and_persists_priority \
  tests.test_chat_queue.ChatQueueTests.test_queued_stop_returns_unprocessed_input_and_is_owner_only \
  tests.test_chat_archive.ChatArchiveTests.test_delete_removes_only_owners_conversation_and_run_but_keeps_derived_memory \
  tests.test_chat_archive.ChatArchiveTests.test_archive_is_read_only_and_preserves_history_without_model_call -v

Ran 39 tests in 106.283s
OK
exit 0
```

组成：隔离11、SSE6、快捷建议8、会话置顶2、Agent置顶6、队列4、归档/删除2。没有执行全量测试，也没有重复已冻结的T02 schema验证。

```text
python -m py_compile backend/routes/chat_api.py backend/services/chat_service.py backend/services/chat_queue.py backend/tests/test_group_private_isolation.py
git diff --check -- backend/routes/chat_api.py backend/services/chat_service.py backend/services/chat_queue.py backend/tests/test_group_private_isolation.py .specs/group-agent-collaboration/TASK.md
```

二者无输出、exit 0。

## 未完成范围与下一片

T03-1b仍pending：真实建群/列群、人类成员邀请/移除/退出、当前群成员与资源授权、持久AgentGrant，以及group允许空默认Agent/direct必有Agent的schema约束与迁移，必须一起接通。还要审查Agent删除按agent_id批删历史路径，避免删除群历史。T03-2仍负责真实群消息API，T03-3负责群事件，T03-4负责用户新增Redis加速，均未在本片冒称完成。

保留原工作树既有改动。文件边界仅三个私聊源码、新隔离测试、本SUMMARY及TASK中的a/b拆分；没有改STATE、Redis实现或其他文档。
