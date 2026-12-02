# T06-2 首片：群请求确认、取消与运行恢复

状态：后端首片已实现；T06-2 总任务仍未完成（改派、协作深度、主动耗时预算和真实模型 UAT 待后续批次）。

## 复用与实现

- 复用现有 `GroupRequest.revision`、`ChatRun.generation`、`call_budget`、90 秒租约、冻结执行 scope 与同事务 `ChatEvent`，未增加迁移。
- 显式 @Agent 的建议模式只建立 `awaiting_confirmation` 请求。原消息作者用 `POST /api/chat/groups/{gid}/requests/{rid}/confirm` 提交精确 `{revision, operation_id}`；当前成员/授权/冻结 scope 复核通过后，修订 revision 与 scope 并入队。相同操作重放返回当前请求，其他旧版本返回 409。
- `POST .../requests/{rid}/cancel` 同样要求原作者、revision 和 operation_id；取消在群锁下递增活动节点 generation，清除租约并记 `cancelled`。worker 领取与发布时检查 scope、租约 owner、generation 和取消状态；取消期间返回的旧模型内容不可写成群消息。
- 模型调用前累计检查根请求 `call_budget`；耗尽则持久失败并推进队列。过期运行租约持久失败，不重放可能已收费的调用。
- 无 @ 建议保留独立 RouteJob。`GET /routing-jobs` 在当前群权限下分页恢复待确认任务，公开来源作者、来源消息、policy_revision、状态和安全候选 ID，不返回模型原始推断；确认 POST 要求 `{policy_revision}`，只允许原作者、当前策略和当前授权，已派发的同一决策可幂等读取。

## 验证

- 真实 MySQL RED：确认入口 404、取消未生效导致旧 run failed；3 项中 2 FAIL/1 OK，33.5 秒。
- 真实 MySQL GREEN：`tests.test_group_run_recovery` + `tests.test_group_auto_routing`，10/10，76.743 秒。覆盖原作者与非作者、revision CAS、重放、取消与模型回调交错、预算调用前拒绝、重启后过期租约、无 @ 建议列表和确认。
- 相邻回归 `tests.test_group_openai_responses` + `tests.test_group_execution_scope` 真实 MySQL 26/26，149.071 秒；覆盖模型撤权、群结果发布事务、scope 失效、旧来源/成员身份和并发来源准入。
- 修改文件 `python -m compileall -q` 与 `git diff --check` 通过。

## 待验与边界

- 真实 OpenAI 连接授权和收费调用没有提供，正向模型响应使用 HTTP fixture；不能宣称真实 Agent 执行完成。
- 本片 `call_budget` 约束根请求模型调用次数；总费用、深度、主动耗时、改派与未知副作用收据仍需独立合同和验收。
- 不将任意模型文本中的 @ 当作协作调用；T06-1 内部结构化协作协议待单独实施。
