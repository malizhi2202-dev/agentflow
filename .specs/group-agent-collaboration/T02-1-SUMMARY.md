# T02-1 群会话与成员增量结构

日期：2026-11-30。状态：源码及隔离 MySQL 专项验证完成；未生产迁移、未重启、未提交。此片没有开放群入口，不能计为 AC01/20/25 全部完成。

## 变更

- `Conversation.kind`：ORM 与数据库均默认 `direct`，序列化显示种类；现有 `agent_id NOT NULL` 保持到 T03-1 完成旧私聊入口过滤后再放开。
- `ConversationMember`：人/Agent 二选一 CHECK、每群 user/agent 唯一身份、真实外键、角色、加入/退出时间和成员版本。
- `ConversationMemberState`：群/用户唯一，复合外键确保对应人类成员；个人已读游标、置顶、静音、归档。
- migration `193_group_conversation_members`：当前最高版本192后增量登记。up可重入；down在任何DDL前检查group/member/state数据，任一非空均拒绝；空增量可回滚并保留旧私聊。
- 回滚只限停写维护窗口，不支持并发在线写入下的回滚。

## 复用与教训

`rg -n '192|193|MIGRATIONS|DOWN|RollbackNotSupported' backend/migrations.py` 确认已有迁移账本和最高号。复用 `add_column_if_missing/create_table_if_missing/drop_table_if_exists/drop_column_if_exists`、`RollbackNotSupported`，未另引迁移框架。

`rg -n 'migration|schema|MySQL|回滚' .specs/LESSONS.md` 命中 L-014：MySQL外键、server default和DDL自动提交必须真库验证。本片实际在随机 `af_test_*` schema 验证唯一、CHECK、复合外键及回滚完整预检，未使用SQLite。

复用 `scripts/run_backend_mysql_tests.py`、`tests/_mysql_harness.py`、`tests/test_migrations.py` 的 MySQLConnection。凭据从已授权环境配置内读取，不输出；runner创建临时库并清理，未在项目数据库执行DDL。

## TDD与验证证据

RED：先创建 `tests/test_group_members_schema.py`，真实隔离runner返回 `ModuleNotFoundError: No module named 'models.conversation_member'`，exit 1。

GREEN初版：8项专项通过。随后补充ORM真实写入、down→up及个人状态回滚阻断。ORM夹具首次遗漏Agent必填字段导致组合26项中1项报错，已修复夹具；同次迁移纪律16项全部通过，未把该次组合记为全绿。

最终执行（Python为 `/home/malizhi/ai/agentflow-data/venv/bin/python`，凭据由受控进程环境注入）：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_members_schema tests.test_chat_pinning tests.test_chat_agent_pinning -v
Ran 16 tests in 37.579s
OK
exit 0
```

其中群schema10项、旧私聊pinning6项；另迁移纪律16项通过，包括全部up独立重入、版本唯一有序和禁止破坏性up检查。只修复测试夹具后未重复无关迁移纪律全套。

`git diff --check -- backend/models/conversation.py backend/models/conversation_member.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_members_schema.py` 无输出、exit 0。

## 六维自查与边界

- 认知：新增迁移与回滚函数均小于50行；成员模型与状态模型分开。
- 传播：仅TASK列明的5个代码/测试路径及本SUMMARY；不改TASK/STATE，不清理已有脏工作树。
- 重复：调用迁移和测试已有helpers，未新增第二套DB访问。
- 复杂：使用原生唯一、CHECK及FK；没有新增服务抽象或依赖。
- 依赖：模型只依赖SQLAlchemy/Base/time_utils，业务服务未进入模型层。
- 领域：群成员身份与个人阅读状态分开；私聊owner语义不被此片更改。

待后续：T02-2真实消息作者/提及；T03-1所有旧private入口过滤后才开放群创建和nullable默认Agent；现有字段不证明群权限已生效。迁移生产落地和完整UAT仍待后续交付流程。
