# T07-3 无 @ 自动认领：后端持久派发子合同

2026-11-30。状态：**真实 MySQL + HTTP fixture 路径通过；真实模型、UI、材料合并与跨人协作仍待验**。

## 复用与实现

- 复用 T07-1 的 `GroupPolicy` mode/revision、T07-2 当前权限过滤与一次结构化路由，以及 T05-3 的 GroupRequest/ChatRun/Agent 回群事务。路由不会读取旧私聊 DecisionModel 或 Codex CLI 模型目录/登录凭据。
- `m206_group_auto_routing` 为群策略加 `routing_agent_id` 和单消息 `max_route_tokens`（0 表示未配置），另建 `group_route_jobs`：同群同来源唯一、真实人类作者复合 FK、冻结策略版本/路由 Agent/预算/来源内容 hash、租约和判定状态。该号避开已有 `205_automation_project_binding`；重复 up 安全，有路由任务或已配置策略时 down 拒绝。工作区删除在消息前清除本工作区路由账本。
- `GET/PUT /api/chat/groups/{gid}/routing-config` 由当前群管理者显式配置已有群调用与模型授权的路由 Agent，预算需正数、最多 1024 且不超过该 Agent 授权。更改配置递增策略版本；默认不会自动执行。`GET /routing-jobs/{id}` 给当前成员查判定状态。
- 无结构化提及的人类群消息在 `send_group_message` 同事务落 `GroupRouteJob` 与事件。无配置留下 `awaiting_config`，不会在后来配置改变后悄悄执行旧消息；@人、@所有人、明确 @Agent 分别走自己的路径，不被无 @ 推断重派。消息同 key 重放不再创建第二个 job。
- 独立 route worker 只领取 `queued`，模型调用前按策略版本、当前 caller/群/Agent 授权及预算复核；T07-2 推断期间不持 DB 锁，推断后再复核来源 hash、策略和目标权限。`auto` 唯一合法目标在同事务建 GroupRequest/节点/事件，原 caller 保持不变；`suggest` 只记 `awaiting_confirmation`，原消息作者通过 `POST /routing-jobs/{id}/confirm` 当前权限复核后才入队。`no_action`、歧义、缺资源、失权等仅持久判定，不启动 Agent。过期 running 租约标 `interrupted_no_replay`，避免重复付费推断。
- 后台调度与旧 direct/group run 分离：最多 1 个 route 消费线程、2 个 group run 消费线程、4 个 direct 消费线程；路由结果回复由原 T05-3 group run worker 处理。

## 证据与未完成项

真实 disposable MySQL `tests.test_group_auto_routing` **6/6 OK**：无配置等待、配置权限/预算、同 key 去重、no_action、auto 选中并回群、suggest 原作者确认、策略变更失效、迁移206重复 up/有数据 down 拒绝、过期路由租约不重放。与 `tests.test_group_dispatch`、`tests.test_group_messages_api` 合并受影响回归 **37/37 OK**；Python 编译与定向 diff-check 通过。Agent 回答用固定官方 HTTPS 的 HTTP fixture，路由推断用结构化 fixture；没有真实付费模型调用。

待验：真实应用 API 凭据及获准模型成功推断和回群、冻结路由集对普通聊天/任务的分类质量、前端配置/确认/状态卡与浏览器、同人三秒材料合并、reply 跟进、不同人不合并、真实多实例恢复与预算成本统计。`max_route_tokens` 目前是推断的输出 Token 硬上限，输入由 32 KiB 限制；完整费用/总 Token 预算属于 T06-2，不能据此宣称成本终验完成。
