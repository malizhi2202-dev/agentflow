# T10-1 群决定与来源失效：后端首片

状态：后端 API、持久模型和当前权限检索已实现；群决定界面及整套 UAT 仍待后续 T10-3。

## 复用与实现

- 复用当前群/工作区成员鉴权、群锁、MySQL ChatEvent 和附件删除状态；`group_decisions` 独立于个人 Agent 记忆。
- `POST /api/chat/groups/{gid}/decisions` 只允许当前群 owner/admin 确认同群已发送的用户或 Agent 消息；含附件消息必须指明确切来源附件。保存来源内容 hash、来源成员 ID/代次、附件 hash、确认人 ID/成员代次、正文与 revision。客户端 operation_id 在原创建者及群范围内唯一。
- `PATCH /{decision_id}` 与 `DELETE /{decision_id}` 由当前 owner/admin 提交 revision 和 operation_id；条件更新、同一操作者同一操作重放幂等、过期 revision 409。修改记录新的确认人；撤销保留历史并写同事务事件。
- `GET /decisions` 默认只返回当前仍 active 的记录；读取时逐条重验来源消息内容、来源用户/Agent 的当前群资格、来源 Agent grant ID/版本、来源和确认人的工作区成员 ID、确认人的当前群管理资格、群成员代次、来源附件状态和 hash。撤权再授权不复活旧决定。`GET /{id}` 或 `include_inactive=true` 向当前群成员展示历史及计算后的 `invalidated`/`revoked` 状态，不把失效决定供新执行检索。
- m207 提供重复 up、空表 down 和有数据拒绝 down；工作区删除在消息及附件之前删除本工作区的决定。

## 证据

- 真实 MySQL RED：新接口缺失，3 项中 1 FAIL/2 ERROR，37.197 秒。
- 真实 MySQL GREEN：首轮 `tests.test_group_decisions` 8/8，56.580 秒；额外 m207 空表建表/重复 up/空表 down/有数据拒绝 down 定向 1/1，22.853 秒。Agent 来源 grant 撤权重授补强后定向 1/1，15.768 秒；最终 9/9 整组复跑，42.069 秒。
- `python -m compileall -q` 涉及文件与 `git diff --check` 通过。

## 限制

- 本批不把决定自动注入 Agent 提示词；未来检索接入必须调用只返回 active 的服务，并在执行前再次复核。
- 从生产旧账本 192 连续升级到 207 的完整克隆验证由数据库启动顺序批次单独执行；本批验证的是 m207 对“表不存在”的真实 MySQL 创建、重入和回滚边界。
