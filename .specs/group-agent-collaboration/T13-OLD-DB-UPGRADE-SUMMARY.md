# 已有数据库升级验收

2026-11-30，正式 AgentFlow 数据库原有迁移账本止于 `192_chat_run_runtime_attribution`，`messages` 表尚无 `sender_user_id`。首次重启时，`database.init_db()` 先对整份新 ORM `create_all`，创建 `group_requests` 的作者外键时因旧 `messages` 缺列而失败，后端未就绪。已停止重启循环并将已有账本和消息表的数据库改为先执行增量迁移、再 ORM 补建；全新空库仍先 ORM 建表。

先将正式库的**仅结构**复制到随机临时 schema，复制原迁移账本，不复制用户或业务数据。调用新的 `init_db()` 后，193–206 共 14 个迁移全部执行，`messages.sender_user_id` 和 `group_requests`、`group_route_jobs` 均存在；临时 schema 已删除。随后启动正式后端，`GET /api/health` 返回 200 和 `consistent:true`，正式迁移账本最新为 `206_group_auto_routing`。项目专用 Redis 已由正式进程加载，独立缓存读写回环通过。

这次检验覆盖旧版本 schema 到当前版本的启动顺序。尚未执行真实群成员和真实模型的全产品验收；正式库目前没有群会话，未向正式库制造测试消息。

2026-11-30 补充：m207 `group_decisions` 已通过隔离真实 MySQL 迁移测试，当前正式库 schema 的结构副本经 `init_db()` 成功应用该迁移并创建决定表，临时 schema 随后删除。正式运行库尚未重启应用 m207；待当前群任务与 UI 波次稳定后统一重启及健康检查。
