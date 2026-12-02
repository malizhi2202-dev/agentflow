# T03-3 群持久事件流

2026-11-30。独立群SSE已实施，复用ChatEvent和当前成员鉴权；未修改旧私聊SSE的direct过滤。本批无schema迁移、生产重启或提交，Redis尚由下一片负责。

`GET /api/chat/groups/{id}/events` 支持since_id与Last-Event-ID，默认从握手时最新水位开始；首次页面可传GET messages返回的event_watermark，消除获取页面到订阅之间的窗口。游标非负且有整数上界，无效header返回400。按持久事件ID升序回放，超过200条的积压立即继续读取下一批，不睡眠或丢弃尾批。

握手、每批读取及每个输出之前均重新检查当前账号、工作区与群成员。握手冻结WorkspaceMember.id、ConversationMember.id和membership_version；成员或工作区关系删除后重加入，旧订阅仍终止，新连接按现有“可看群历史”策略读取。查询绝不按legacy ChatEvent.owner_id授权。read.updated只输出给对应用户，其他用户的已读事件被跳过，但内部cursor仍推进。

StreamingResponse不使用请求DB依赖：握手、批次与逐事件各自使用短Session，取到已鉴权的序列化内容后释放锁/连接，再yield或等待。等待期间不阻塞成员移除，也不保留请求事务的旧快照。

`record_chat_event` 对group在创建/分配事件ID前取得Conversation行锁，并保持到调用者提交/回滚；既有send/read持锁可重入。其他群写入者同样不能让高ID事件先提交，从而防止SSE cursor或Redis水位永久越过低ID未提交事件。direct行为不变。群业务写入调用者仍应遵循工作区→群的锁顺序。

## 验证

通过真实随机`af_test_*` MySQL。下列python实际为 `/home/malizhi/ai/agentflow-data/venv/bin/python`，连接从既有受控环境读取，仅交隔离runner，不输出凭据。

初始RED：6项，4 failures/3缺helper错误（含subTest），30.708s。首个13项组合中唯一失败是测试重复使用撤权marker，第二次重新加入后合法历史被误判；改为独立marker后未更改产品历史策略。

评审补充两类旧流重入，先RED：群/工作区移除再加入均错误继续流，2 failures、18.559s。修复身份代次后：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_events tests.test_chat_events -v
Ran 15 tests in 58.014s
OK (exit 0)
```

覆盖群9项、旧私聊6项：owner独立的群授权、跨群隔离、Last-Event-ID续传、页面水位连接、405条跨批积压、逐事件撤权、个人已读隐私、群/工作区重入。

最后补双连接乱序提交防线。RED明确复现第二连接在第一连接分配ID但未提交时先完成提交：1 failure、12.857s。对group写事件加Conversation锁后，定向验证：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_events.GroupEventTests.test_group_event_allocation_serializes_out_of_order_commit_attempts tests.test_group_messages_api.GroupMessagesApiTests.test_real_author_structured_mentions_and_event_commit_together tests.test_group_messages_api.GroupMessagesApiTests.test_concurrent_duplicate_admission_persists_one_message_and_event tests.test_chat_events.ChatEventStreamTests.test_event_stream_replays_lifecycle_for_owner_only -v
Ran 4 tests in 29.572s
OK (exit 0)
```

该修复不改订阅读取路径，未重复已冻结的15项组合。py_compile与目标git diff --check均exit 0。没有把有重叠的测试批次相加当作独立测试数量。

独立静态复审指出群/工作区成员移除后重新加入会让旧流复活，推动冻结两层成员身份代次并补真实 MySQL RED→GREEN。最终复审未发现本片其他阻断；上述 15 项组合与 4 项事件顺序定向测试均通过。本门禁只覆盖群 SSE 子合同。

接下来T03-4：先DB当前鉴权和事件水位再查Redis，PubSub只唤醒，故障保留MySQL轮询和持久游标补发。涉及后续成员呈现/编辑/删除/媒体状态变化的写入也必须沿用群行锁及同事务事件合同。

## 真实ASGI并发回归增补（2026-11-30）

浏览器真实E2E发现SSE async握手/批次/逐事件直接调用同步MySQL时，数据库锁等待会堵住事件循环，阻止REST依赖finalizer释放锁。新的真实单worker Uvicorn + MySQL行锁回归先RED：无关HTTP请求超时，1 failure / 18.912s。修复三处为 `await asyncio.to_thread`，每个线程函数内部创建/关闭Session，仅返回纯值，不跨await/yield持锁或传Session。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_sse_concurrency tests.test_group_events -v
Ran 11 tests in 68.380s
OK (exit 0)
```

该批concurrency模块当时仅有SSE真实锁等待1项；旧群事件10项同时通过。随后加入上传同类回归，证据见T09-1a，不混淆重叠数量。真正浏览器/Redis/断线E2E由独立代理复测并单独记录；这里不代替其证据。
