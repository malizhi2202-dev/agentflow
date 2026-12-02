# T02-2 消息作者、引用、幂等键与结构化提及

日期：2026-11-30。源码和隔离 MySQL 验证已完成。未在生产库执行迁移、未重启、未提交。群 API 的当前成员鉴权和发送接线属于 T03，不能把本片结构约束当作完整群功能完成。

## 本次修改

- Message 新增 nullable `sender_user_id`、`reply_to_message_id`、`client_message_id`；保留 `quick_actions_json` 及其序列化。
- 同会话复合 FK 约束回复目标；唯一 `(conversation_id,sender_user_id,client_message_id)` 约束重发。client key 使用 `utf8mb4_bin` 区分大小写；非空 key 要求 user 角色、非空人类 sender、非空 key，旧 writer 的双 NULL 继续合法。
- MessageMention 唯一 `(message_id,target_member_id)`；两条复合 FK 约束消息、目标成员都属于同一会话。ConversationMember 新增被引用所需 `(conversation_id,id)` 唯一键，已由主代理批准扩入写边界。
- migration **197_group_message_identity**：落笔前最高为196且四个共享源码文件hash保持原快照；只添加增量，保留194/195/196及quick actions改动。
- 回填仅限 web/direct 的 user 消息且 sender 为空，用明确 owner；群消息、外部渠道消息和 Agent 消息不猜作者，也不覆盖已有 sender。
- down 仅限停写维护窗口：任何群、提及、回复、client key 或不可从 web/direct owner 重建的作者存在时，在任何DDL前拒绝；安全时按依赖顺序移除新增结构，保留旧消息与 quick actions。

## TDD与实际验证

RED：先写 schema 行为测试；随机 MySQL runner 返回 `ModuleNotFoundError: No module named 'models.message_mention'`，exit 1。

首轮 GREEN：10项群schema全部通过。主代理审阅指出空字符串sender仍可带client key，已同时修正model/migration CHECK并补拒绝用例。

以下 `python` 实际为 `/home/malizhi/ai/agentflow-data/venv/bin/python`。受控启动器从既有环境配置读取数据库连接，仅传入 `AGENTFLOW_TEST_DATABASE_URL`；所有运行通过随机 `af_test_*` runner，未输出凭据。

最终新代码专项：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_message_schema -v
Ran 10 tests in 8.399s
OK
exit 0
```

相关回归：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_migrations_discipline tests.test_chat_suggestions tests.test_chat_queue.ChatQueueTests.test_clear_queued_chat_followups_preserves_head_and_deletes_followup_messages tests.test_chat_queue.ChatQueueTests.test_clear_queued_chat_followups_is_owner_only tests.test_chat_queue.ChatQueueTests.test_clear_queued_chat_followups_keeps_running_head tests.test_chat_queue.ChatQueueTests.test_clear_racing_worker_claim_preserves_head_and_never_runs_cleared_followup -v
Ran 30 tests in 88.307s
OK
exit 0
```

30项包括迁移纪律18项、快捷建议8项、私聊队列清理4项。该组合进程在空sender CHECK补强前已启动；补强后重新执行上述10项专项（包含新拒绝用例）。旧writer双NULL合同不变，未为此重复整套回归。

`python -m py_compile backend/models/message.py backend/models/message_mention.py backend/models/conversation_member.py backend/migrations.py backend/tests/test_group_message_schema.py`：exit 0。

`git diff --check -- backend/models/message.py backend/models/message_mention.py backend/models/conversation_member.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_message_schema.py`：无输出、exit 0。

## 复用与边界自查

- `rg -n 'quick_actions|sender_user_id|client_message_id|reply_to|MessageMention' backend/tests backend/services backend/routes` 确认新群字段没有既有实现，quick actions已有写入和回归必须保留。
- `rg -n '19[4-9]|def add_fk|def _fk_names|def drop_index' backend/migrations.py` 确认最高号与现有迁移helpers；复用账本、存在检查、表级外键、索引及回滚异常，不加依赖。
- L-014仍适用：裸SQL/ORM建表路径与真实MySQL约束均纳入专项/迁移纪律；不使用SQLite，不靠事务回滚DDL恢复。
- 六维自查：代码只在模型/迁移/专项测试和SUMMARY，未混入业务路由；使用原生约束而无新持久层；新增函数按单一迁移方向组织；异常明确拒绝无损回滚；无全局身份/权限放宽；标识命名对应发送者、回复与目标成员。
- 此FK只证明身份存在且同会话，不证明成员仍有效、群调用授权或真实发送者可信。T03必须从认证上下文填写sender并重验当前成员，不接收客户端自报作者。
- `MessageMention` 的消息删除使用 CASCADE；目标成员删除使用 RESTRICT，未来群退出应标记 left_at。有引用的新消息清理需要未来群专用生命周期流程，当前旧私聊默认引用为空并已回归通过。

本片触碰：`backend/models/{message,message_mention,conversation_member,__init__}.py`、`backend/migrations.py`、`backend/tests/test_group_message_schema.py`及本文件。未修改 TASK/STATE；既有脏工作树改动保留。
