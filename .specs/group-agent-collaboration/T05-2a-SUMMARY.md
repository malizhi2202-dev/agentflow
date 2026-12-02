# T05-2a 群请求准入与有限执行身份

2026-11-30。实现手动群请求准入、只读分页和持久的最小调用范围。本片不执行模型或工具，不证明运行时隔离资格；请求状态 `awaiting_runtime`，节点 `blocked`/`runtime_qualification_required`，没有调用旧私聊执行服务。生产迁移、重启和提交均未执行。

复用 `require_group_member`、`can_invoke_group_agent`、Conversation/Message/MessageMention、GroupRequest/ChatRun、持久 ChatEvent 和 Redis 提交后唤醒。`rg -n 'execution_scope|scope_hash|resource_scope' backend/services backend/models` 找到原有 cancellation 上下文与有限 grant，但没有群身份资源快照；新增独立 `services/group_execution_scope.py`，不把路由 JSON 当授权范围。

## 行为和持久合同

`POST /api/chat/groups/{id}/requests` 只接收 source_message_id：来自当前认证用户本人、当前群内已发送 user 消息；先锁工作区/群并检查当前人类成员。目标来自持久结构化提及，须全部仍为可调用 Agent。普通文本 @ 不触发，当前范围最多 8 个 Agent。群主不能替 Bob 将消息登记为 Alice 请求，全局 admin 也不能绕过成员资格。

请求、所有节点、执行范围与 request.created 事件同事务提交；来源消息唯一，群锁保证并发同来源只创建一套节点。每节点保留 root caller 与原始 trigger，user_message_id=NULL，execution_mode=group；旧 worker 依然只领取 direct。成功首次返回 201，仍有效的幂等重放 200。scope 过期/重授权等导致旧范围失效时返回 409，绝不自动刷新授权或返回可继续执行的假象。

`GET /api/chat/groups/{id}/requests` 仅当前工作区和群成员可读，按请求 ID 分页；返回请求/节点状态，不暴露内部 scope 或凭据。

现阶段 scope 只允许该来源消息文本，项目、工具与宿主路径集合均为空。客户端自报 caller、Agent ID 列表、scope、路径和 WorkItem ID 全部拒绝。当前 chat grant 不授权私有资源；同工作区可见某任务也不等于可向群披露其内容。后续资源扩展须同时证明读取与披露许可，不能绕开本边界。

现场最高迁移 200，新迁移 `201_group_execution_scope` 在 ChatRun 增 `execution_scope_json`/`scope_hash`，成对为空或成对存在且有 group_request_id，hash 长度 64；旧 direct 行保持 NULL。JSON 与 SHA-256 canonical hash 由服务端生成。范围记录 request/run/caller/群/工作区、成员与 grant 代次、runtime、来源正文 hash、允许的消息 ID 和 15 分钟到期时间，不保存凭据或 owner 私有路径。

`validate_group_execution_scope` 重新检查当前账号/工作区/群/Agent grant、来源作者/正文、请求 revision、身份代次与 runtime，再比较完整 scope/hash；该函数成功仍不允许绕过 T05-2b 运行时隔离。执行与结果发布路径在接线时都必须使用当前授权复核。down 只允许停写维护，任何已存 scope 在所有 DDL 前拒绝；空增量可逆，不丢旧 ChatRun。

## 验证

真实随机 af_test_* MySQL，python 为 `/home/malizhi/ai/agentflow-data/venv/bin/python`，连接通过受控环境传给隔离 runner，无生产操作/SQLite 替代。

初次夹具误用 mentions 字段名导致 7 项夹具错误，已修正，不计为有效 RED。有效 RED：准入入口不存在，1 failure / 14.751s。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_execution_scope -v
Ran 9 tests in 40.603s
OK (exit 0)
```

覆盖真实作者、成员/授权前置、原子拒绝、幂等请求/节点/事件、旧 worker 不领取、内部 scope 不对外、客户端伪造/额外资源拒绝、grant 重授代次失效、hash/正文改变、迁移重复 up/无损 down/有数据拒绝。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_execution_scope.GroupRequestAdmissionTests.test_concurrent_source_admission_creates_one_request_and_node_set tests.test_group_execution_scope.GroupRequestAdmissionTests.test_caller_remove_rejoin_invalidates_frozen_member_generation tests.test_group_execution_scope.GroupRequestAdmissionTests.test_expired_scope_requires_new_confirmation tests.test_group_requests_schema tests.test_migrations_discipline.TestMigrationDiscipline.test_each_migration_is_idempotent_on_its_own tests.test_chat_queue.ChatQueueTests.test_offline_send_survives_new_session_then_runs_once_when_online -v
Ran 13 tests in 55.532s
OK (exit 0)
```

补充并发来源去重、离群重新加入、到期失效，回归 T05-1 schema/工作区清理、全链迁移重复执行、私聊离线恢复。

审阅发现 existing 分支在 grant 撤销后重授时仍返回 200；新增同来源重放测试 RED（200 != 409，1 failure / 17.742s），修复为逐节点复核既存 scope。最终定向：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_execution_scope.GroupRequestAdmissionTests.test_same_source_replay_after_regrant_requires_reconfirmation tests.test_group_execution_scope.GroupRequestAdmissionTests.test_request_nodes_scopes_and_event_commit_once_without_execution tests.test_group_execution_scope.GroupRequestAdmissionTests.test_concurrent_source_admission_creates_one_request_and_node_set -v
Ran 3 tests in 28.083s
OK (exit 0)
```

不把各批重叠数量相加。

## 尚未验收的边界

T05-2b 必须证明真实运行时和模型能在受限范围内完成允许操作，同时不能越界读取/写入/联网，不以“全部拒绝”冒充执行资格。

15 分钟后旧请求保持历史记录、普通同来源 POST 只返回 409，不自动续期。当前可由用户发送新消息（新 client_message_id）重新明确意图；T05-2b/T05-3 接线需提供显式重新确认/续期操作和 UI 过期状态，重新核验授权再生成新代次，不能让旧等待请求永久被展示为可执行。原请求与旧执行证据保留，后续有副作用的请求不可通过重确认盲目重复执行。

当前没有 WorkItem/私有材料共享授权、自动接单策略、模型调用、成果回群、Agent 协作或语音实现；本片完成不代表这些需求已完成。

独立静态复审指出并推动修复撤权重授后同来源重放返回旧失效节点的问题；最终复核确认 existing 分支逐节点验证冻结范围、迁移201成对约束与有数据回滚预检，未见其他当批阻断。主代理结合上述 9/13/3 项真实 MySQL 定向结果，确认仅请求准入与范围冻结子合同通过；运行时资格仍待 T05-2b。
