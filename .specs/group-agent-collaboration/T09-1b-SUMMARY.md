# T09-1b 群附件与消息原子绑定

2026-11-30。本片交付附件随群消息发送的后端合同，复用 T09-1a 私有文件与元数据，不增加迁移或新路由。前端发送入口、文档/图片/音视频理解仍按后续任务分别验收；没有生产迁移、服务重启或提交。

## 实现边界

`POST /api/chat/groups/{id}/messages` 增加 `attachment_ids`，最多10个规范UUID，不接受重复项；顺序规范化。有附件时正文可以为空，无附件仍要求非空正文，正文最多4000字符。服务端在当前工作区/群成员锁内，检查完整附件集合来自本群、由真实发送者上传、已完成且未过期、未删除、未绑定其他消息，再将消息、附件关联、结构化提及、持久事件一次提交。任何一项无效或事件失败均回滚，不能产生半条消息或部分绑定。

同一个 `client_message_id` 重试比较正文、引用、提及与原附件集合；相同返回原消息，不重复产生事件，不重新授权或绑定文件；不同返回409。已经绑定的附件不能用于新的消息。已删除的绑定元数据保留，清理只删物理文件，因此原发送重放仍可验证原集合，不会复活文件。

发送返回及分页消息增加 `attachments` 数组，包含展示名、MIME、大小、hash、状态和需登录的下载URL，不含宿主路径。删除后的条目状态为 deleted，下载404。批量附件查询采用当前锁定读，兼容已有旧 REPEATABLE READ Session；群消息缓存参数增加 `message_format: 2`，避免命中旧版不含附件的页面。绑定由 message.created 事件推进水位；已绑定附件删除由 attachment.deleted 同事务推进水位，Redis无法继续返回删除前页面。

`group_requests.admit_group_request` 对任何带附件的来源显式返回409，说明材料尚未完成受控解析，防止静默只运行正文。该限制应由后续解析与资源范围合同整体替换，不能通过忽略附件绕过。

修改文件：`backend/services/conversation_media.py`、`backend/services/group_conversations.py`、`backend/services/group_requests.py`、`backend/tests/test_group_attachments.py`。主代理同期在 `send_group_message` 增加 T07 策略冻结，交叉点已明确交接；本片没有改动该策略字段或共享迁移/路由文件。

## 证据

随机 `af_test_*` MySQL、临时上传目录，缓存专项使用真实独立 Unix socket redis-server（无 TCP、无持久化）；没有 SQLite 或 fakeredis。

RED：`tests.test_group_attachments.GroupAttachmentTests.test_bind_media_only_message_replay_and_shared_download`，1 failure / 25.081s，HTTP400不支持 attachment_ids。

首轮新合同五项：5/5，50.612s，exit0，覆盖绑定/幂等、授权与数据边界、删除水位、失败回滚、附件请求拒绝。最终组合见下。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_attachments tests.test_group_messages_api.GroupMessagesApiTests tests.test_group_execution_scope.GroupRequestAdmissionTests.test_request_nodes_scopes_and_event_commit_once_without_execution -v
Ran 33 tests in 201.340s
OK (exit 0)
```

其中附件17项含6项新增绑定合同；双连接竞争相同key返回201/200、不同key返回201/409，只有一条消息能占用该附件。真实Redis先冷读、再热命中、删除绑定附件并清理文件，随后水位增长并读取deleted新页面，未命中旧页面。旧群消息15项与纯文本准入1项回归通过，包含真实作者/结构化提及/引用、并发幂等、撤权/工作区权限、逐人已读、旧RR快照、读锁与成员移除竞态。最终源包含主代理同期 T07 策略冻结增量。

`py_compile` 与目标 `git diff --check` 均 exit0。没有跑全仓回归，没有将本片后端接口证据视为前端附件流程或媒体理解完成。T09-1a 的上传/下载/撤权真实浏览器证据复用 `evidence/T04-2-real-e2e-result.json`；附件消息发送尚需前端接线后的真实浏览器验收。
