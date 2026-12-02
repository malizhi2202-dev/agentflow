# T03-1b 群成员与授权服务

2026-11-30。本执行片的建群、成员管理、群主转让、持久Agent授权、schema与生命周期集成已实施并通过隔离MySQL验证；训练来源与L0私有记忆两个隔离子任务也已完成专项验证，证据见文末。本片不包含群消息API、群SSE、Redis、前端接线或Agent实际群执行。

## 行为与代码

复用 `Conversation`、`ConversationMember`、`ConversationMemberState`、既有工作区身份与锁、FastAPI/SQLAlchemy/MySQL。新增路由前缀与已批准设计一致：`/api/chat/groups`。

- `POST /api/chat/groups` 创建无默认Agent的群，并同事务建立群主及逐人状态；`GET /api/chat/groups` 仅返回当前工作区的当前人类成员所属群。群owner不是私聊owner授权捷径。
- `GET/POST /{id}/members` 列出/添加成员；`DELETE /{id}/members/{member_id}` 移除，`POST /{id}/leave` 退出。邀请人须有群管理权限，被邀请人须当前属于同工作区且账号有效。成员软退出，重加复用身份并递增membership_version；客户端不能自报owner角色。
- `PUT /{id}/owner` 仅当前群主可用，目标须当前活跃人类成员且仍属于工作区。锁工作区、群和双方成员，角色及Conversation.owner_id同事务变更；原群主随后可以退出。并发两个转让只有一个成功，保留唯一群主。
- `PUT/DELETE /{id}/agent-grants/{agent_id}` 保存/撤销有限授权。授予者必须是该Agent实际拥有者及当前群成员，Agent必须已经是当前群成员、可用且不跨绑定工作区。群管理者可以撤销，但不能代替Agent拥有者授予。授权绑定Agent成员代次，移除再加入不复活。
- `GET /{id}/agent-grants` 仅当前群人类成员可读；只输出当前有效授权的agent_id、capabilities、status、version，不输出资源或凭据。缺失/撤销/停用/失权均不能显示为可调用。
- 授权当前只包含 `chat` 和空 `resource_scope`，不继承Agent拥有者的工具、项目、私有材料或账号权限。真实工具执行仍由T05后续ExecutionScope合同控制；不能把本授权helper的通过当作已验证群执行隔离。
- `agents_api.py` 删除前锁Agent；活跃群成员/授权引用与历史群引用分别409。旧owner私聊查询及批量清理明确限定direct，保留群历史。
- `workspaces_api.py` 删除工作区仍保留原权限和活动run停止409门禁；停写条件满足后，同事务先清mentions/grants/states/members，解除待删除消息间reply引用，再删除消息/会话。其他工作区及共享Agent保留。
- 工作区移除成员及主动退出，在原工作区锁与成员删除事务中永久撤销其在本工作区各群的grants；重加入须重新授权。群grantor退出再加入也不复活授权。

主要新文件：`models/agent_grant.py`、`services/conversation_access.py`、`services/group_conversations.py`、`routes/group_chat_api.py`；接线 `models/__init__.py`、`main.py`；既有模型/Agent删除/工作区生命周期只作必要集成。

## Schema与回滚

现场最高迁移号197，因此新增198 `group_access_grants`。允许group默认agent为空，`ck_conversations_kind_agent` 同时拒绝direct无Agent和未知kind。重跑先查nullable，避免无意义重复ALTER。`conversation_agent_grants` 通过 `(conversation_id,agent_id)` 复合FK关联真实同群Agent成员，唯一约束防重复授权行；当前成员资格、账号/Agent状态与资源范围仍需服务层复核。

down仅适合停写维护窗口。任何群、空Agent或任何授权记录（含已撤销审计）存在时，在任何DDL之前拒绝；无新数据时保留原direct记录并恢复非空约束。真实MySQL验证了重复up、down→up、FK/唯一/CHECK、ORM与裸SQL两条建表路径。没有生产迁移、重启或提交。

## 验证证据

`python` 实际为 `/home/malizhi/ai/agentflow-data/venv/bin/python`。启动器从已有受控backend环境读取数据库连接，经 `AGENTFLOW_TEST_DATABASE_URL` 交给随机 `af_test_*` runner；未输出凭据或在生产schema执行测试。以下均从仓库根运行。

初始RED：`tests.test_group_members_api` 8项，6 failures/2缺模块errors，34.444s。首次GREEN：成员API8+schema4，12项，47.068s。

基础组合（含当时API13、schema4、T03-1a隔离11、迁移纪律18、私聊Agent删除1）：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_access_schema tests.test_group_members_api tests.test_group_private_isolation tests.test_migrations_discipline tests.test_chat_agent_pinning.ChatAgentPinningTests.test_deleted_agent_cascades_only_its_pin_rows -v
Ran 47 tests in 154.847s
OK (exit 0)
```

评审新增群主转让2项先RED（39.290s）；工作区删除完整引用图1项先RED，真实复合reply FK拒绝旧删除（17.214s）。修复并增加GET授权状态、统一路由前缀、迁移nullable检查后运行：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_members_api tests.test_group_access_schema tests.test_workspaces_api.WorkspacesApiTests.test_workspace_owner_delete_removes_workspace_tasks_and_memberships tests.test_workspaces_api.WorkspacesApiTests.test_workspace_delete_requests_chat_and_scene_cancel_before_retry tests.test_workspaces_api.WorkspacesApiTests.test_workspace_delete_requires_owner_and_protects_default_workspace -v
Ran 24 tests in 77.499s
OK (exit 0)
```

该24项包括API17、schema4、原工作区权限/删除/活动运行3项。随后真实复现工作区移除与主动退出后重加入导致旧grant复活：2 failures，27.450s。修复并覆盖群退出重加入后运行：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_members_api.GroupMembersApiTests.test_workspace_remove_and_rejoin_never_resurrects_grant tests.test_group_members_api.GroupMembersApiTests.test_workspace_leave_and_rejoin_never_resurrects_grant tests.test_group_members_api.GroupMembersApiTests.test_grantor_group_leave_and_rejoin_never_resurrects_grant tests.test_workspaces_api.WorkspacesApiTests.test_owner_can_remove_member_but_cannot_remove_last_owner tests.test_workspaces_api.WorkspacesApiTests.test_member_can_leave_and_sole_owner_cannot_leave tests.test_workspaces_api.WorkspacesApiTests.test_removal_revokes_workspace_access_but_preserves_history_and_other_memberships -v
Ran 6 tests in 33.086s
OK (exit 0)
```

前述组合存在重叠，不把47+24+6相加宣称不同测试总数。最后修复仅新增工作区grant撤销helper及两个成员离开入口调用，已通过精确6项回归；未重复冻结的schema、私聊和迁移纪律测试。`py_compile` 全部本片Python文件和目标 `git diff --check` 均exit 0。

## 并行隔离子任务与后续范围

主代理另外分配不重叠文件的两个必需安全子任务，结果见文末：

- 训练候选/历史/导出：`services/finetune_dataset.py`、`finetune_history.py`、`tests/test_group_finetune_isolation.py`。排除group，避免群默认Agent和群owner组合泄露其他人的群消息。
- L0私人记忆入口：`routes/rsi_api.py`、`services/l0_job.py`、`services/l0_extractor.py`、`tests/test_group_l0_isolation.py`。拒绝群进入owner私人记忆抽取。

T03-2仍需真实群消息写入/分页/幂等/已读，T03-3群事件，T03-4 Redis消息与未读读缓存；前端及执行器后续任务仍pending。本片授权helper供后续执行阶段使用时，须在短生命周期、最新授权事务中复核，不能复用长模型调用前的MySQL快照。

## 并行隔离子任务完成证据

- 微调数据出口：`finetune_dataset.py` 4 处和 `finetune_history.py` 2 处旧私聊查询加入 `kind=direct`。Alice 拥有群和 Agent、Bob 发言的 7 项真实 MySQL 测试先全部 RED，候选接口曾泄露群内内容；修复后与既有 dataset、dataset API、evaluation API 合计 36/36 GREEN（151.949s，exit 0）。专项测试为 `tests.test_group_finetune_isolation`。
- L0 个人记忆出口：`rsi_api.py` 定向入口拒绝群、`l0_job.py` 在 LIMIT 前跳过群、`l0_extractor.py` 自身拒绝群。真实 MySQL 专项先 RED，旧定向接口曾对群返回 200，后台曾选择群抽取；修复后 `tests.test_group_l0_isolation tests.test_l0_job tests.test_l0_extractor` 共 24/24 GREEN（exit 0）。
- 独立安全复审指出并推动修复群主转让、工作区完整引用图清理、撤权后重加入授权复活、旧训练与 L0 出口；以上阻断均有定向回归证据。该复审只覆盖 T03-1b，不代表后续群消息、Redis、路由执行和媒体语音完成。
