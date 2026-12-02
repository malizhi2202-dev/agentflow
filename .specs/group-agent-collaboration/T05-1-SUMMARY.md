# T05-1 群请求与多节点持久合同

2026-11-30。新增 GroupRequest 与 ChatRun 群节点字段；只建立数据库/ORM 合同，本片没有请求准入、模型调用、任务分派或公开执行入口。生产迁移、服务重启和提交未执行。

复用检查：`rg -n 'user_message_id|ChatRun\(' backend/services/chat_queue.py backend/services/chat_service.py` 确认 ChatRun/租约/状态已有基础；`rg -n 'GroupRequest|group_request|node_key|caller' .specs/group-agent-collaboration/DESIGN.md` 对齐设计。保留旧 `ChatRun.user_message_id` 唯一约束与 direct worker 过滤，不另建运行队列。

## Schema diff

现场最高号 199，本片新增 `200_group_request_nodes`，沿用项目已有 `backend/migrations.py` up/down/账本机制。

- 新表 `group_requests`：conversation/source_message/requester/source_role、status/revision、context cutoff、assignee member、parent/root、可选唯一 WorkItem、route JSON、deadline、call budget、created_at。初始 status=pending、revision=1、budget=8。
- `messages` 增唯一索引 `(conversation_id,id,sender_user_id,role)`。请求来源用四列复合 FK 绑定真实作者、同会话及固定 user 角色；不能把 Bob 发言记成 Alice 请求，未知作者保持未知，不补猜 owner。
- 请求的 parent/root、负责人、cutoff 都用同会话复合 FK；来源消息唯一，后续相同输入的多个 Agent 使用节点。负责人 FK 只验证身份存在，不能证明当前成员资格或接受邀请。
- `chat_runs` 新增 nullable group_request_id/trigger_message_id/caller_user_id/node_key，generation 非空默认 0。群字段须全部存在、node_key 非空、user_message_id 为 NULL；旧行四字段均 NULL。请求+node_key 唯一，node_key 使用 utf8mb4_bin，大小写有别。复合 FK 将 node caller 绑定请求发起人，将 trigger 绑定当前会话。generation 为后续 fencing 提供存储，本片未实现执行 fencing。
- 所有新增引用采用 RESTRICT。没有放开旧 direct 唯一约束，没有修改历史消息正文或未知作者。没有以 FK 代替群 kind、当前工作区/成员、grant 或资源权限检查。

up 可重复执行，旧运行 generation=0。down 只允许维护停写条件执行，任何请求或新增节点字段/generation 数据在全部 DDL 前拒绝；空扩展可删除，旧运行和消息保留，再 up 可恢复结构。不能宣称在线无锁回滚。

## 验证

使用 `/home/malizhi/ai/agentflow-data/venv/bin/python` 与 `scripts/run_backend_mysql_tests.py`，连接来自既有受控环境，仅创建/删除随机 af_test_* MySQL，不输出凭据。最初 schema RED：6 tests / 6 failures（缺迁移，0.820s）。首轮 GREEN：6/6，6.843s。

裸 SQL 覆盖重复 up、ORM 列对齐、旧数据默认、真实来源作者及角色、跨会话拒绝、节点大小写/重复、caller 错配、partial 字段拒绝、私聊唯一约束、parent/root/负责人/cutoff 约束、无损 down→up 与拒绝后无部分 DDL。ORM 专项创建真实群、来源和两个节点，验证旧 worker 不领取、不调用模型服务、不增加 attempts，也不把空 user_message_id 误判成丢失输入。

最终组合：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_requests_schema tests.test_chat_queue tests.test_migrations_discipline -v
Ran 59 tests in 222.142s
OK (exit 0)
```

覆盖本片 7 项、既有私聊队列 34 项和迁移纪律 18 项。组合后仅增强测试断言，确认不同 request 可使用同一 node key、负 generation 及伪造 source_role 被拒绝；产品代码未改：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_requests_schema.GroupRequestsSchemaTests.test_nodes_unique_case_sensitive_caller_bound_and_legacy_uniqueness tests.test_group_requests_schema.GroupRequestsSchemaTests.test_source_requires_same_conversation_real_author_and_user_role -v
Ran 2 tests in 1.260s
OK (exit 0)
```

不将重叠定向数量相加。py_compile 与目标 diff --check 已通过。

## 下一步边界

首次启用请求写入之前，准入服务必须检查 group kind、当前成员/工作区/Agent grant 与资源授权，父子请求 root caller 继承及调用预算也由服务强制。当前单条 source anchor 支撑群点名节点；多条来源合并等后续合同尚待实现。

独立审阅要求在本片处理 workspace teardown，已纳入 `backend/routes/workspaces_api.py`：先删除本工作区 ChatRun，清 parent/root 自引用后删除 GroupRequest，再清 WorkItem、消息和成员。真实 E2E 先 RED（1451 work_item_id FK，1 error/12.865s），修复后：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_requests_schema.GroupRequestNodeCompatibilityTests.test_workspace_delete_cleans_request_nodes_and_task_after_running_guard tests.test_group_members_api.GroupMembersApiTests.test_workspace_teardown_cleans_group_graph_after_active_run_stops tests.test_workspaces_api.WorkspacesApiTests.test_workspace_owner_delete_removes_workspace_tasks_and_memberships tests.test_workspaces_api.WorkspacesApiTests.test_workspace_delete_requires_owner_and_protects_default_workspace tests.test_workspaces_api.WorkspacesApiTests.test_workspace_delete_discards_queued_runs_and_removes_workspace -v
Ran 5 tests in 36.837s
OK
```

覆盖请求父子与 self-root、关联 WorkItem、负责人/cutoff、群运行、运行中停止保护、owner/default 工作区保护及其他工作区请求保留。没有删前放弃权限或直接取消运行保护。后续涉及 private 消息删除时也须保持 direct 隔离。群请求准入与真实执行隔离分别按 T05-2a/T05-2b 推进，真正 Agent 执行与结果回群按 T05-3 推进，不能把模型存在计作产品可用。

独立静态复审确认来源作者/角色、节点唯一及旧私聊边界；指出并推动 workspace teardown 外键修复。最新清理顺序复审通过，结合上述真实 MySQL 59 项组合、2 项补强与 5 项删除回归，主代理确认 T05-1 仅 schema 子合同门禁通过。未来准入仍须验证 group kind、关联 WorkItem 工作区及实时授权。
