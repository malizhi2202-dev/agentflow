# T03-2 群消息、分页与逐人已读

2026-11-30。群文本消息、结构化提及、同群引用、发送幂等、分页和逐人已读已实施。复用现有Message/MessageMention、成员状态与ChatEvent；没有接入Agent执行、附件、SSE或Redis。群事件保留供T03-3/4消费的持久水位，本片没有伪称已提供实时推送。

## API合同

- `POST /api/chat/groups/{id}/messages`：输入content、必填client_message_id、可选reply_to_message_id、mentions成员ID数组、mention_all布尔值。真实sender来自认证，禁止自报作者/role/agent等字段。文本最长4000字符，不默默截断。首次201，精确重放200，不同内容/引用/提及意图复用同key则409。
- `GET /api/chat/groups/{id}/messages`：limit默认50、最大100，before_id与after_id互斥；返回按message ID升序排列的messages、has_more、前后游标及event_watermark。默认取最新页，after增量从游标之后向前读取。
- `PUT /api/chat/groups/{id}/read`：仅推进本人last_read_message_id，不接受其他群或不存在消息；旧游标不能倒退。`GET /api/chat/groups/{id}/unread` 返回本人游标、未读数量与事件水位。自己的消息不增加自己的未读。
- 所有接口要求当前有效账号、工作区成员和群人类成员。群owner、全局admin均不能绕过群成员条件。群成员被移除后连原消息幂等重放也不可访问。

普通正文里的`@名字`不触发结构化提及。显式提及目标必须同群、当前有效；Agent目标还必须具有当前有效的群调用grant。`@所有人`在首次事务中展开其他有效群成员，并跳过无有效授权Agent；重放使用首次目标快照，成员变化不会增加提及或创建新事件。引用只允许当前群中的消息。

## 实现与一致性

`group_conversations.py` 复用工作区→群→成员锁顺序；发送按sender+conversation+client key唯一约束，并在同群锁下串行判断重放。Message、结构化MessageMention、`message.created` ChatEvent同事务提交；事件写失败通过请求事务回滚，不能留下孤立消息。没有创建ChatRun或调用模型。

已读推进与`read.updated`事件同事务；payload包含user_id及游标。T03-3处理read.updated时应遵循逐人状态语义，不据ChatEvent.owner_id作群授权。ChatEvent.owner_id只是兼容现有非空存储字段，真正消息作者始终为Message.sender_user_id。

读取权限锁持有到消息序列化查询结束，移除成员必须等待本次读取事务释放。Message、MessageMention、个人状态、未读count及最新事件水位全部采用当前锁定读取，不依赖旧REPEATABLE READ快照。`can_invoke_group_agent` 新增可选lock模式，发送提及时对成员/Agent/grant/授予者作当前权限复核；已有默认调用不变。

这些锁用于短请求事务，不可跨SSE等待或长模型调用持有；后续SSE每批必须使用短Session重验。Redis后续必须先核验同一群的当前事件水位及个人游标，不能只靠缓存TTL判断有效。

## Schema

现场最高198，新增199 `group_message_mention_all`，Message.mention_all非空、ORM及数据库默认false。持久化原始all意图，避免把展开后的目标误当原始请求，从而保证成员变化后的幂等。重复up安全；down仅限停写维护，任一mention_all=true存在时在DDL前拒绝，false的旧消息可保留原样回滚。没有生产迁移、服务重启或提交。

## 验证

所有MySQL命令通过随机`af_test_*` runner。`python` 实际为 `/home/malizhi/ai/agentflow-data/venv/bin/python`，凭据从已有backend环境读取并只传给测试启动器，未输出或用于生产schema测试。

初始RED：11项，7 failures/4因缺接口后读取message导致的errors，43.906s。首次GREEN：12项（含199迁移），45.447s。

独立评审发现未授权Agent提及原先成功，专项RED明确复现201而非404。读权限测试进一步强制REPEATABLE READ并加入双线程数据库锁协调，旧实现三项RED，17.747s：撤权后旧快照仍可读、移除未等鉴权读取结束、旧快照漏新消息与水位。

修复后执行：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_messages_api tests.test_group_message_schema tests.test_chat_suggestions tests.test_migrations_discipline -v
Ran 52 tests in 145.764s
OK (exit 0)
```

组成：群消息/迁移/并发权限16、T02消息schema10、私聊快捷建议8、迁移纪律18。既有quick_actions与私聊身份默认值均保留。

组合启动后增强旧快照用例，改为发送带结构化提及的新消息，并在同一旧RR Session中同时断言正文、mentions、event_watermark、未读一致。为该新增断言只补跑以下一项：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_messages_api.GroupMessagesApiTests.test_old_read_snapshot_uses_current_message_and_event_watermark -v
Ran 1 test in 13.348s
OK (exit 0)
```

本片全部Python文件`py_compile`及目标`git diff --check`：exit 0。

独立安全复审指出并推动修复未授权 Agent 结构化提及、敏感读取与成员撤权的竞态，以及旧 REPEATABLE READ 快照下消息、提及和事件水位不一致。最终源码复审未发现本片其他阻断；上述 52 项组合与增强断言均已通过。本门禁只覆盖文本群消息子合同。

## 后续边界

T03-3负责群事件流与断线续传、每批/每次输出授权重验；T03-4负责Redis缓存和事件唤醒。成员变更、后续编辑/删除及媒体呈现状态变化也必须写持久事件，供缓存水位使用。Agent自动领任务、运行请求、文件/图片/语音视频和前端仍由后续任务交付；本片只验收文本消息和相应身份/引用/提及/已读子合同。

触碰文件：models/message.py、migrations.py、services/conversation_access.py、services/group_conversations.py、routes/group_chat_api.py、tests/test_group_messages_api.py及本SUMMARY/TASK对应块。其他代理的训练/L0隔离文件未改动。
