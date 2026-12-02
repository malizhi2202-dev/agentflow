# 群协作研发任务

2026-11-30。用户已授权从复用清单、任务分配进入研发；实施依赖 [REUSE](REUSE.md)、[DESIGN](DESIGN.md)、[UI-DESIGN](UI-DESIGN.md)、[REQUIREMENT](REQUIREMENT.md)。所有任务默认待执行，verify 未执行不得标通过。`auto=pending` 表示待真实门禁；不是拒绝已授权的代码研发。生产迁移、部署和外部付费服务不包含在自动执行范围。

## 当前可执行边界

<task id="T01" parallel="false">
  <name>群触发模式及认领/操作/验收权限纯业务合同</name>
  <auto>true</auto>
  <read_files>backend/services/group_policy.py backend/tests/test_group_policy.py backend/services/collab_service.py backend/services/chat_agent_access.py .specs/group-agent-collaboration/*.md</read_files>
  <write_files>backend/services/group_policy.py backend/tests/test_group_policy.py .specs/group-agent-collaboration/T01-SUMMARY.md</write_files>
  <action>实现无数据库副作用的确定性策略函数。触发合同区分结构化Agent提及、人类提及、明确引用既有工作、无提及新请求；mention_only只允许明确Agent提及/既有工作关联，auto允许路由，suggest允许只读候选推断但确认前禁止负责人执行或工具副作用，明确@也只锁定目标而不跳过确认。权限函数先检查当前工作区/群成员及资源权限，再按发起人/群管理员/负责人/指定验收人允许动作；群管理员不越过前置权限。主动认领仅无主任务，接受转交仅明确邀请目标本人；不可冒名。无效模式、未知动作或缺身份必须fail closed。按AC写失败测试，再实现通过；此任务不接API，不冒充完整群ACL。</action>
  <verify>cd backend &amp;&amp; python -m unittest tests.test_group_policy -v</verify>
  <done>AC29/30/31/32的策略子项在有效、无权、失权、未知输入及suggest确认矩阵全部通过；集成验收仍由后续任务完成。</done>
  <depends_on></depends_on>
  <status>completed-policy-only; 2026-11-30; 8 tests OK</status>
</task>

## 后续任务

后续小任务已按依赖和文件边界登记；不得将T01完成当作整项交付。

## 波次与执行纪律

T01 → T02-1 → T02-2 → T03-1a → T03-1b → T03-2 → T03-3 → T03-4；此后 T04 UI 与 T05 运行请求分支可并行。T07 路由、T08 人类任务、T09 媒体按 depends_on 分支推进；T10 决定/待办与 T11 语音服务可并行；T12 完成持续语音；T13 同版本总验收。共享 migrations.py、chat store、group_chat_api 的任务串行合并，不同时编辑。

以下命令在仓库根执行；数据库测试仅经随机 MySQL schema runner，测试凭据从已有受控环境注入，不打印；UI专项命令为 Vitest。真实设备/模型验收除自动verify外必须按UAT留证，自动测试通过不能代替这些done条件。每个任务附带自身SUMMARY，若代码阅读发现任务超过一次可审阅边界，先按子合同追加子任务再实施，不扩大无关模块。

<task id="T02-1" parallel="false">
  <name>群会话与成员模型及可逆迁移</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/conversation.py backend/models/conversation_member.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_members_schema.py</read_files>
  <write_files>backend/models/conversation.py backend/models/conversation_member.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_members_schema.py .specs/group-agent-collaboration/T02-1-SUMMARY.md</write_files>
  <action>新增kind及成员/逐人状态，保留direct默认与旧owner语义；agent_id暂保留非空，T03过滤旧私聊入口后再放开；不开放群入口。增量迁移，down在任何DDL前拒绝含群/成员状态数据的降级；隔离MySQL验证旧direct、约束、重复up与安全回滚。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_members_schema -v</verify>
  <done>AC01/20/25：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T01</depends_on>
  <status>completed-schema-only; 2026-11-30; schema 10 + private regression 6 + migration discipline 16 passed</status>
</task>

<task id="T02-2" parallel="false">
  <name>真实消息作者与提及持久化</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/message.py backend/models/message_mention.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_message_schema.py</read_files>
  <write_files>backend/models/conversation_member.py backend/models/message.py backend/models/message_mention.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_message_schema.py .specs/group-agent-collaboration/T02-2-SUMMARY.md</write_files>
  <action>真实人类作者、引用、client_message_id及结构化提及；旧作者可明确回填，复用Message，不新建平行消息系统。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_message_schema -v</verify>
  <done>AC02/03/11/22/25：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T02-1</depends_on>
  <status>completed-schema-only; 2026-11-30; schema 10 and related regression 30 passed</status>
</task>

<task id="T03-1a" parallel="false">
  <name>旧私聊API与队列拒绝群会话</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/conversation.py backend/routes/chat_api.py backend/services/chat_service.py backend/services/chat_queue.py backend/tests/_auth_harness.py backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py</read_files>
  <write_files>backend/routes/chat_api.py backend/services/chat_service.py backend/services/chat_queue.py backend/tests/test_group_private_isolation.py .specs/group-agent-collaboration/T03-1a-SUMMARY.md</write_files>
  <action>用户已授权源码研发与随机MySQL验证。私聊列表、待办、owner-only消息及变更路由、SSE初始/持续重验、建议刷新二次检查与服务入口均限定kind=direct。旧队列在候选LIMIT前、claim锁内与执行前筛选direct；停止、清理、在线admission及停止草稿同样隔离。保持agent_id非空且不开放建群入口；不改生产库，不重启。T03-1原范围在a+b均完成后才算完成。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_private_isolation -v；相关私聊SSE/建议/置顶/队列/归档删除精确回归见SUMMARY。</verify>
  <done>AC20/21的私聊隔离子项：群owner访问旧私聊路由404、不新增消息/运行、不修改/删除群；旧worker不领取群任务且群积压不挤占direct候选；现有私聊回归通过。AC01建群仍待T03-1b。</done>
  <depends_on>T02-2</depends_on>
  <status>completed-private-isolation-only; 2026-11-30; 39 tests passed; parent confirmed independent static gate passed</status>
</task>

<task id="T03-1b" parallel="false">
  <name>群成员访问、建群及持久Agent授权</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py</read_files>
  <write_files>backend/models/conversation.py backend/models/conversation_member.py backend/models/agent_grant.py backend/models/__init__.py backend/migrations.py backend/services/conversation_access.py backend/services/group_conversations.py backend/routes/group_chat_api.py backend/routes/agents_api.py backend/routes/workspaces_api.py backend/routes/rsi_api.py backend/services/l0_job.py backend/services/l0_extractor.py backend/services/finetune_dataset.py backend/services/finetune_history.py backend/main.py backend/tests/test_group_members_api.py backend/tests/test_group_access_schema.py backend/tests/test_group_private_isolation.py backend/tests/test_group_l0_isolation.py backend/tests/test_group_finetune_isolation.py .specs/group-agent-collaboration/T03-1b-SUMMARY.md</write_files>
  <action>依赖a已验证的私聊隔离后，才同批允许group默认agent为空并用数据库约束保证direct必有agent；现场检查最高迁移号。沿用工作区身份创建/列群/邀请人/退出/移除，仅当前群主可将归属原子转给当前活跃人类成员，原群主随后可退出；工作区删除按群mentions/grants/states/members引用顺序清理，保留原权限和活动运行保护。当前群成员、工作区成员及资源授权均为前置条件，群管理员不越过。群Agent调用授权显式保存并可撤销，当前群成员可只读查询有效授权状态，FK不能代替当前身份鉴权。审查Agent删除及其他按agent_id批删历史路径，禁止删除群历史；如需扩展write_files先由主代理记录。迁移down在任何DDL前拒绝不可恢复的群或授权数据，工作区移除/主动退出时同事务永久撤销该用户的群Agent grants，重加入不能复活。旧私聊训练候选/导出与L0记忆抽取必须排除group，由主代理分配不重叠子任务验证（实际文件以子任务SUMMARY为准）；生产执行另行授权。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_members_api tests.test_group_private_isolation -v；新增迁移另有裸SQL/ORM、重复up、无损down与拒绝丢数据专项。</verify>
  <done>AC01/20/21：真实建群/列群/人类成员生命周期/持久Agent授权和越权拒绝通过；group无默认Agent与direct非空约束均通过。与a一起满足原T03-1，不能以a替代本片。</done>
  <depends_on>T03-1a</depends_on>
  <status>completed-group-membership-foundation; 2026-11-30; scoped 47/24/6, finetune 36, L0 24 passed; full group product pending</status>
</task>

<task id="T03-2" parallel="false">
  <name>群消息写入读取及个人已读</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_conversations.py backend/routes/group_chat_api.py backend/tests/test_group_messages_api.py</read_files>
  <write_files>backend/models/message.py backend/migrations.py backend/services/conversation_access.py backend/services/group_conversations.py backend/routes/group_chat_api.py backend/tests/test_group_messages_api.py .specs/group-agent-collaboration/T03-2-SUMMARY.md</write_files>
  <action>当前成员鉴权后发送/分页/引用/提及，真实作者来自认证身份；同client key同内容重放去重，异内容返回冲突；逐人已读不串用户。群专用messages/read/unread路由；原始mention_all标志使用Message持久字段与独立迁移，服务端展开当前目标后重试沿用原快照。消息与ChatEvent同事务，读取返回事件水位；ChatEvent.owner_id仅兼容存储，不作群鉴权。引用和成员外键不代替left_at/资源授权复核。读取持有成员权限锁直到消息/提及/未读/事件水位读取结束，均用current read避免旧RR快照；明确Agent提及须当前grant，@all跳过无有效授权Agent。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_messages_api -v</verify>
  <done>AC02/03/11/22：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T03-1b</depends_on>
  <status>completed-text-messages-only; 2026-11-30; 52 tests plus strengthened RR assertion 1 passed; independent review passed; media and full product pending</status>
</task>

<task id="T03-3" parallel="false">
  <name>群SSE与撤权续传</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/chat_events.py backend/models/chat_event.py backend/routes/group_chat_api.py backend/tests/test_group_events.py</read_files>
  <write_files>backend/services/chat_events.py backend/models/chat_event.py backend/routes/group_chat_api.py backend/tests/test_group_events.py .specs/group-agent-collaboration/T03-3-SUMMARY.md</write_files>
  <action>沿用持久事件，群事件按当前成员过滤，每次输出重验，断点回放无跨群泄漏和重复消息。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_events -v</verify>
  <done>AC02/20/22/25：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T03-2</depends_on>
  <status>completed-group-SSE-only; 2026-11-30; 15 tests plus event-order focused 4 passed; independent review passed; Redis and full product pending</status>
</task>

<task id="T03-4" parallel="false">
  <name>Redis 群消息读取缓存、逐人未读缓存与事件唤醒</name>
  <auto>true</auto>
  <read_files>backend/requirements.txt backend/config.py backend/services/metrics_service.py backend/services/group_conversations.py backend/services/chat_events.py backend/routes/group_chat_api.py backend/models/chat_event.py .specs/group-agent-collaboration/DESIGN.md .specs/group-agent-collaboration/UAT.md</read_files>
  <write_files>backend/config.py backend/services/group_cache.py backend/services/group_conversations.py backend/services/chat_events.py backend/routes/group_chat_api.py backend/tests/test_group_redis_cache.py README.md .specs/group-agent-collaboration/T03-4-SUMMARY.md</write_files>
  <action>复用已有 redis-py，提供可配置的 REDIS_URL；先从数据库核验当前群成员及资源权限、群事件水位与个人已读游标，再读取有界短时缓存。消息及影响呈现的状态修改须在同群锁下同事务写持久事件，验证并发事务不会按事件ID逆序提交；消息页键包含limit、方向、before/after、格式版本，未读键另含user与已读游标。MySQL 提交成功后更新或失效最近消息页与逐人未读缓存，缓存写入失败不得留下可命中的旧水位。Redis Pub/Sub 仅唤醒 SSE，继续有限超时的 MySQL 补查以覆盖订阅窗口、重复/丢失发布与重启；Redis 等待不得阻塞异步事件循环。断线仍按 MySQL 持久事件 ID 续传。Redis 清空、超时、损坏值或不可用时自动回源 MySQL；撤权后旧缓存不能提供消息。测试使用隔离 Redis 实例或明确的真实 Redis 测试环境，不以模拟器冒充集成验证。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_redis_cache -v</verify>
  <done>AC37：冷/热缓存的消息与逐人未读一致；撤权不可读；清空/故障回源；SSE 断线补事件；记录实际 Redis 命中率及读取延迟。</done>
  <depends_on>T03-3</depends_on>
  <status>completed-redis-contract-and-deployment-config; 2026-11-30; 36 integration tests plus namespace 3 targeted passed; real 100-SSE isolated load 100 subscriptions/100 events; project-private Unix Redis active, backend restarted with REDIS_URL and group_cache read/write roundtrip; real group load latency still unverified</status>
</task>

<task id="T04-1" parallel="true">
  <name>会话中心建群与成员操作</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css frontend/src/pages/ConversationCenter.tsx frontend/src/stores/chat.ts frontend/src/components/chat/types.ts frontend/src/components/chat/GroupMembers.tsx frontend/src/__tests__/group-members.test.tsx</read_files>
  <write_files>frontend/src/pages/ConversationCenter.tsx frontend/src/stores/chat.ts frontend/src/components/chat/types.ts frontend/src/components/chat/GroupMembers.tsx frontend/src/components/chat/group-chat.css frontend/src/__tests__/group-members.test.tsx .specs/group-agent-collaboration/evidence/T04-1-* .specs/group-agent-collaboration/T04-1-SUMMARY.md</write_files>
  <action>沿用会话中心和store，群/私聊并存，创建/成员管理真实接API，空态/失败/撤权清晰。</action>
  <verify>npm --prefix frontend test -- group-members.test.tsx</verify>
  <done>AC01/20/25：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T03-3</depends_on>
  <status>completed-membership-ui-only; 2026-11-30; 43 related tests and final 26 UI tests plus candidate filter 16 passed; typecheck/lint/build and isolated browser desktop/mobile passed; independent review passed; real backend E2E and full four-tab UI pending</status>
</task>

<task id="T04-2" parallel="false">
  <name>群消息作者、引用、提及与未读</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/routes/group_chat_api.py frontend/src/components/ChatWindow.tsx frontend/src/components/chat/GroupMembers.tsx frontend/src/pages/ConversationCenter.tsx frontend/src/stores/chat.ts frontend/src/components/chat/types.ts frontend/src/components/chat/group-chat.css frontend/src/styles/tokens.css frontend/src/__tests__/group-messages.test.tsx</read_files>
  <write_files>frontend/src/pages/ConversationCenter.tsx frontend/src/components/chat/GroupChat.tsx frontend/src/components/chat/GroupComposer.tsx frontend/src/components/chat/group-chat.css frontend/src/stores/groupChat.ts frontend/src/utils/groupChatEvents.ts frontend/src/components/chat/types.ts frontend/src/__tests__/group-messages.test.tsx .specs/group-agent-collaboration/T04-2-SUMMARY.md</write_files>
  <action>群消息采用独立GroupChat与store接群专用API，旧ChatWindow保持私聊边界。渲染各真实作者、引用回复、结构化@选择；群消息与SSE事件对接，个人未读、重连、中文输入法及键盘路径。按已批准原型逐步填充聊天层次，不以成员面板冒充完整四页群UI。</action>
  <verify>npm --prefix frontend test -- group-messages.test.tsx</verify>
  <done>AC02/03/11/28：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T04-1</depends_on>
  <status>completed-chat-ui-only; 2026-11-30; 67 related tests/typecheck/lint/build and isolated Chromium desktop/mobile/reload passed; independent review passed; real backend E2E and remaining work/media/inbox tabs pending</status>
</task>

<task id="T05-1" parallel="true">
  <name>群运行请求与多节点模型</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/group_request.py backend/models/chat_run.py backend/models/__init__.py backend/migrations.py backend/tests/test_group_requests_schema.py</read_files>
  <write_files>backend/models/group_request.py backend/models/chat_run.py backend/models/message.py backend/models/__init__.py backend/migrations.py backend/routes/workspaces_api.py backend/tests/test_group_requests_schema.py .specs/group-agent-collaboration/T05-1-SUMMARY.md</write_files>
  <action>新增GroupRequest与caller/node唯一键，来源复合FK绑定同群真实人类作者及user角色；旧单聊user_message_id唯一仍保留，群输入不得被旧worker当空输入。工作区删除在旧权限和活动运行保护下清请求/节点/任务/成员/消息引用图，避免新增FK阻断。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_requests_schema -v</verify>
  <done>AC04/06/10/22：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T03-3</depends_on>
  <status>completed-schema-only; 2026-11-30; 59 tests plus schema 2 and workspace teardown 5 passed; independent review passed; request admission and execution pending</status>
</task>

<task id="T05-2a" parallel="false">
  <name>群请求准入、真实caller与有限执行范围冻结</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/group_request.py backend/models/chat_run.py backend/models/message.py backend/services/conversation_access.py backend/services/group_conversations.py backend/routes/group_chat_api.py backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py</read_files>
  <write_files>backend/models/chat_run.py backend/migrations.py backend/services/group_requests.py backend/services/group_execution_scope.py backend/routes/group_chat_api.py backend/tests/test_group_execution_scope.py .specs/group-agent-collaboration/T05-2a-SUMMARY.md</write_files>
  <action>仅当前人类作者可从自己同群已发送消息的结构化且当前获授权Agent提及创建请求；同来源幂等，检查当前工作区/群成员、Agent grant及资源范围，冻结root caller、成员/授权代次和有限scope+hash。请求/节点/事件同事务；未验证真实隔离资格前节点保持blocked/awaiting_runtime，旧私聊worker不得领取，不宣称已执行。scope不存凭据或owner私有路径；迁移down先无损预检。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_execution_scope -v</verify>
  <done>AC03/04/21/26的请求准入子项：冒充/跨群/失权/无授权拒绝，同来源去重，真实caller和最小scope持久，旧worker不执行。</done>
  <depends_on>T05-1</depends_on>
  <status>completed-admission-only; 2026-11-30; scoped 9/13/3 MySQL runs passed; independent review passed; blocked nodes and runtime qualification pending</status>
</task>

<task id="T05-2b" parallel="false">
  <name>受限运行时真实隔离资格验证</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_execution_scope.py scripts/runtime_executor.py scripts/runtime_workspace.py backend/tests/test_group_execution_scope.py</read_files>
  <write_files>backend/services/group_execution_scope.py scripts/runtime_executor.py scripts/runtime_workspace.py backend/tests/test_group_execution_scope.py .specs/group-agent-collaboration/T05-2b-SUMMARY.md .specs/group-agent-collaboration/evidence/T05-2b-bwrap-probe.py .specs/group-agent-collaboration/evidence/T05-2b-bwrap-result.json</write_files>
  <action>冻结真实caller及资源范围，群路径拒绝无隔离能力运行时；只挂授权材料，工具与模型连接限制。真实能力记录到SUMMARY，不以拒绝全部执行当通过。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_execution_scope -v</verify>
  <done>AC21/26：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T05-2a,T05-2c</depends_on>
  <status>partial-api-transport-only; 2026-11-30; real MySQL scope+HTTP fixture 17/17 plus model regrant 1/1 passed; worker/publication and real authorized model UAT pending; CLI sandbox unqualified</status>
</task>

<task id="T05-2c" parallel="true">
  <name>AgentFlow 自有模型连接与显式群授权配置</name>
  <auto>pending</auto>
  <read_files>backend/routes/agents_api.py backend/services/agent_channel.py backend/services/encryption_service.py backend/services/group_execution_scope.py backend/models/agent_grant.py .specs/group-agent-collaboration/T05-2b-SUMMARY.md .specs/group-agent-collaboration/DESIGN.md</read_files>
  <write_files>backend/models/group_model_connection.py backend/models/__init__.py backend/migrations.py backend/services/group_model_connections.py backend/routes/group_model_connections_api.py backend/main.py backend/tests/test_group_model_connections.py frontend/src/components/chat/GroupModelConnection.tsx frontend/src/__tests__/group-model-connection.test.tsx .specs/group-agent-collaboration/T05-2c-SUMMARY.md</write_files>
  <action>先冻结支持的应用自有API/OAuth授权方案；提供真实可审配置表单和后端接口，连接由拥有者创建、凭据服务端加密、只显示脱敏状态；OAuth使用应用自身client与用户同意/刷新流程，API凭据走专用安全输入。显式把连接、固定model与预算授予群Agent，不改写既有Codex CLI配置、不自动读取CLI auth token。当前无真实连接，先源码/隔离测试；外部注册与用户授权仅在配置流程已可审后请求。迁移号现场核对，安全down拒绝丢凭据/授权数据，撤销必须使scope失效。通过连接进行的无工具调用仍须T05-2b执行/发布复核与真实成功验收。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_model_connections -v；npm --prefix frontend test -- group-model-connection.test.tsx；真实授权与模型成功单列UAT，不以fixture代替。</verify>
  <done>显式连接配置可用且密钥不回显、不混用CLI授权；越权/撤销/刷新失败合同有证据，用户真实授权未完成时标待验。</done>
  <depends_on>T05-2a</depends_on>
  <status>partial-backend-connection-only; 2026-11-30; real MySQL 6/6 plus catalog fixture 2/2 passed; UI/OAuth and real application credential/model success pending; no CLI auth reuse</status>
</task>

<task id="T05-3" parallel="false">
  <name>明确Agent点名执行与结果回群</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_requests.py backend/services/chat_queue.py backend/services/agent_chat_tools.py backend/routes/group_chat_api.py backend/tests/test_group_agent_runs.py</read_files>
  <write_files>backend/services/group_requests.py backend/services/chat_queue.py backend/services/agent_chat_tools.py backend/routes/group_chat_api.py backend/tests/test_group_agent_runs.py .specs/group-agent-collaboration/T05-3-SUMMARY.md</write_files>
  <action>结构化提及生成指定节点；继承root caller接现有执行器，结果身份准确；明确点名不可静默改派。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_agent_runs -v</verify>
  <done>AC03/11/22/26：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T05-2b</depends_on>
  <status>partial-worker-and-work-ui; 2026-11-30; auto-mention real MySQL 38/38 plus idempotency/material 2/2 and suggest/stale-queue 2/2; real browser @Agent blocked work card/no @human job and source locating passed; confirmation/cancel UI verified under T06-2; real authorized model pending</status>
</task>

<task id="T06-1" parallel="false">
  <name>Agent协作和等待真人恢复</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_requests.py backend/services/agent_chat_tools.py backend/tests/test_group_handoffs.py</read_files>
  <write_files>backend/services/group_requests.py backend/services/agent_chat_tools.py backend/tests/test_group_handoffs.py .specs/group-agent-collaboration/T06-1-SUMMARY.md</write_files>
  <action>request_agent_help/ask_member持久子请求与唤醒，不路由普通输出；等待释放槽位，答案引用恢复原工作。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_handoffs -v</verify>
  <done>AC04/05/10/23：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T05-3</depends_on>
  <status>partial-backend-handoff-contract; 2026-11-30; real MySQL 55/55 adjacent combination plus HTTP fixture and m208 teardown passed; waiting UI, attachment reply and real authorized model UAT pending</status>
</task>

<task id="T06-2" parallel="false">
  <name>取消改派、租约与执行预算</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_requests.py backend/services/chat_queue.py backend/routes/group_chat_api.py backend/tests/test_group_run_recovery.py</read_files>
  <write_files>backend/services/group_requests.py backend/services/chat_queue.py backend/routes/group_chat_api.py backend/tests/test_group_run_recovery.py .specs/group-agent-collaboration/T06-2-SUMMARY.md</write_files>
  <action>取消递增代次，旧结果不能覆盖；改派条件更新、根请求深度/次数/主动耗时预算、重启恢复与结果不明不盲重试。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_run_recovery -v</verify>
  <done>AC08/22/23/31：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T06-1</depends_on>
  <status>partial-confirm-cancel-recovery; 2026-11-30; real MySQL new and routing 10/10 plus adjacent scope/Responses 26/26 passed; UI actions/author checks/reload/idempotency 13/13 and true browser 7/7, zero model calls; reassignment, depth/active-time/total-cost budgets and real model UAT pending</status>
</task>

<task id="T07-1" parallel="true">
  <name>群策略和分派规则持久化</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/group_policy.py backend/models/__init__.py backend/migrations.py backend/services/group_dispatch.py backend/routes/group_chat_api.py backend/tests/test_group_routing_rules.py</read_files>
  <write_files>backend/models/group_routing.py backend/models/message.py backend/models/__init__.py backend/migrations.py backend/services/group_dispatch.py backend/services/group_conversations.py backend/routes/group_chat_api.py backend/routes/workspaces_api.py backend/tests/test_group_routing_rules.py .specs/group-agent-collaboration/T07-1-SUMMARY.md</write_files>
  <action>三种触发模式版本冻结，群规则创建/编辑/撤销，仅明确保存纠错形成规则；每次重验目标。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_routing_rules -v</verify>
  <done>AC29/36：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T05-1</depends_on>
  <status>completed-policy-contract-and-ui; 2026-11-30; backend routing-rules MySQL 10/10 and settings UI 26 tests plus real browser 9/9 passed; real model routing UAT pending</status>
</task>

<task id="T07-2" parallel="false">
  <name>候选过滤与结构化自动路由</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_dispatch.py backend/services/decision_inference.py backend/tests/test_group_dispatch.py</read_files>
  <write_files>backend/services/group_dispatch.py backend/services/decision_inference.py backend/tests/test_group_dispatch.py .specs/group-agent-collaboration/T07-2-SUMMARY.md</write_files>
  <action>合法候选过滤后单次结构化推断；严格验证目标和意图，歧义澄清、无候选及服务失败明确状态；不启用旧私聊可选模型。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_dispatch -v</verify>
  <done>AC06/07/08/09/29/36：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T07-1,T06-2</depends_on>
  <status>completed-read-only-inference-contract; 2026-11-30; real MySQL 5/5 after @all and private candidate leak fixes; automatic job persistence tracked T07-3, real model UAT pending</status>
</task>

<task id="T07-3" parallel="false">
  <name>输入合并、跟进与新工作关联</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_requests.py backend/services/group_dispatch.py backend/tests/test_group_context.py</read_files>
  <write_files>backend/services/group_requests.py backend/services/group_dispatch.py backend/tests/test_group_context.py .specs/group-agent-collaboration/T07-3-SUMMARY.md</write_files>
  <action>同人同话题未派发输入合并、reply优先、不同人不合并；附件待就绪，纯材料按前文处理，多个匹配询问。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_context -v</verify>
  <done>AC07/09/10/21：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T07-2</depends_on>
  <status>partial-auto-routing-backend-and-settings-ui; 2026-11-30; real MySQL 6/6 plus affected combined 37/37 and settings browser 9/9 passed; material merge/followup, real model and total cost budget UAT pending</status>
</task>

<task id="T08-1" parallel="true">
  <name>人类认领与项目任务关联</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/group_requests.py backend/services/collab_service.py backend/routes/group_chat_api.py backend/tests/test_group_human_tasks.py</read_files>
  <write_files>backend/models/group_request.py backend/models/__init__.py backend/migrations.py backend/services/group_requests.py backend/services/collab_service.py backend/routes/group_chat_api.py backend/tests/test_group_human_tasks.py .specs/group-agent-collaboration/T08-1-SUMMARY.md</write_files>
  <action>持久邀请目标/状态/成员代次和动作幂等；复用WorkItem但所有状态更改须与GroupRequest、事件同事务，无主认领和接受/拒绝只许当前本人；双连接抢单与退出重入撤旧邀请；原caller继承，无项目保存原请求待选。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_human_tasks -v</verify>
  <done>AC24/30/31：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T06-2</depends_on>
  <status>pending</status>
</task>

<task id="T08-2" parallel="false">
  <name>交付版本与人工验收</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/group_review.py backend/models/__init__.py backend/migrations.py backend/services/group_reviews.py backend/services/collab_service.py backend/routes/group_chat_api.py backend/tests/test_group_reviews.py</read_files>
  <write_files>backend/models/group_review.py backend/models/__init__.py backend/migrations.py backend/services/group_reviews.py backend/services/collab_service.py backend/routes/group_chat_api.py backend/tests/test_group_reviews.py .specs/group-agent-collaboration/T08-2-SUMMARY.md</write_files>
  <action>GroupReview独立reviewer与delivery_revision；待验收/接受/退回/重开，和WorkItem原子映射；旧done不得视为accepted，过期交付不得覆盖新版本，提交人不能冒充验收人。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_reviews -v</verify>
  <done>AC24/31/32/34：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T08-1</depends_on>
  <status>pending</status>
</task>

<task id="T08-3" parallel="false">
  <name>群工作卡与触发设置界面</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css frontend/src/components/chat/GroupRequestCard.tsx frontend/src/components/chat/GroupSettings.tsx frontend/src/stores/chat.ts frontend/src/__tests__/group-requests.test.tsx</read_files>
  <write_files>frontend/src/components/chat/GroupRequestCard.tsx frontend/src/components/chat/GroupSettings.tsx frontend/src/stores/chat.ts frontend/src/__tests__/group-requests.test.tsx .specs/group-agent-collaboration/T08-3-SUMMARY.md</write_files>
  <action>接单依据、待确认、认领转交、停止改派、退回验收与冲突处理；设置三种触发模式和群规则。</action>
  <verify>npm --prefix frontend test -- group-requests.test.tsx</verify>
  <done>AC06/08/23/29/30/31/32/36：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T07-3,T08-2,T04-2</depends_on>
  <status>pending</status>
</task>

<task id="T09-1a" parallel="true">
  <name>群附件元数据、私有上传下载与删除清理</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/task_attachments.py backend/routes/group_chat_api.py backend/routes/workspaces_api.py backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py backend/config.py</read_files>
  <write_files>backend/models/conversation_media.py backend/models/__init__.py backend/migrations.py backend/services/conversation_media.py backend/routes/group_chat_api.py backend/routes/workspaces_api.py backend/config.py backend/main.py backend/tests/test_group_attachments.py .specs/group-agent-collaboration/T09-1a-SUMMARY.md</write_files>
  <action>沿用私有附件存储与持久清理模式，100MiB单附件流式限额；服务端随机opaque ID/文件名，MIME/hash/size/status持久，下载及Range每次查当前工作区与群成员权限，未绑定消息时仅上传者可读。删除/撤权旧URL失效，孤儿清理与workspace删除正确处理引用；不伪造task_id，不声称附件已可随消息发送。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_attachments -v</verify>
  <done>AC12/20/21/24/27的附件基础子项：流式上传、受控下载/Range、删除与孤儿清理、迁移回滚均有隔离MySQL证据；消息绑定待T09-1b。</done>
  <depends_on>T03-3</depends_on>
  <status>completed-backend-foundation; 2026-11-30; isolated MySQL 15/15 plus async upload/SSE 4/4 and cleanup 1/1 passed; actual message binding tracked T09-1b</status>
</task>

<task id="T09-1b" parallel="false">
  <name>群附件与消息原子绑定及幂等事件</name>
  <auto>pending</auto>
  <read_files>backend/models/conversation_media.py backend/models/message.py backend/services/conversation_media.py backend/services/group_conversations.py backend/services/group_requests.py backend/services/chat_events.py backend/routes/group_chat_api.py .specs/group-agent-collaboration/DESIGN.md</read_files>
  <write_files>backend/services/conversation_media.py backend/services/group_conversations.py backend/services/group_requests.py backend/routes/group_chat_api.py backend/tests/test_group_attachments.py .specs/group-agent-collaboration/T09-1b-SUMMARY.md</write_files>
  <action>群消息与已上传附件在同一会话、同一事务绑定；client_message_id重放保留原附件快照，异内容/附件返回409。消息/附件状态事件与Redis水位一致，撤权/删除后下载及模型材料范围即时失效；不把未授权附件静默作为纯文本请求执行。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_attachments -v</verify>
  <done>AC12/20/21/24/27的发送子项：图片/PDF/MD/音频/视频作为受控群附件随消息发出、可授权下载；解析和理解仍由T09-2至T09-4。</done>
  <depends_on>T09-1a</depends_on>
  <status>completed-attachment-binding-and-basic-ui; 2026-11-30; real MySQL/Redis 33/33, MD/PDF/PNG browser 5/5 plus group voice audio/webm browser 5/5; parsing and model understanding pending T09-2..4</status>
</task>

<task id="T09-2" parallel="false">
  <name>带位置的文档及表格解析</name>
  <auto>true</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/document_ingestion.py backend/services/conversation_media.py backend/requirements.txt backend/tests/test_group_documents.py</read_files>
  <write_files>backend/services/document_ingestion.py backend/services/conversation_media.py backend/requirements.txt backend/tests/test_group_documents.py .specs/group-agent-collaboration/T09-2-SUMMARY.md</write_files>
  <action>复用PDF/DOCX/文本入口，增加页/行/段/单元格引用和表格限额，旧接口兼容；加密损坏显式失败。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_documents -v</verify>
  <done>AC12/13/25：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T09-1b</depends_on>
  <status>partial-document-to-Agent; 2026-11-30; parser 14/14, material prompt 4/4, real MySQL document/deletion/rejoin/unsupported/fairness 6/6 plus adjacent Responses 1/1; independent static review no security blocker; vision/audio/video and no-mention attachment routing pending</status>
</task>

<task id="T09-3" parallel="false">
  <name>图片与扫描PDF视觉适配</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/conversation_media.py backend/services/cli_provider.py backend/requirements.txt backend/tests/test_group_vision.py</read_files>
  <write_files>backend/services/conversation_media.py backend/services/cli_provider.py backend/requirements.txt backend/tests/test_group_vision.py .specs/group-agent-collaboration/T09-3-SUMMARY.md</write_files>
  <action>受限进程渲染页图与像素验证，接真实图像适配器，空文本不能假装完整分析；记录真实视觉资格结果。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_vision -v</verify>
  <done>AC12/13/21：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T09-2,T05-2b</depends_on>
  <status>partial-isolated-vision-preprocessing; 2026-11-30; real PNG/JPEG/scanned-PDF 11 bounded checks in batches plus cancellation/reap 2/2; page references and omission markers ready, no model vision adapter or group API connection</status>
</task>

<task id="T09-4" parallel="false">
  <name>视频音轨与抽帧时间线</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/conversation_media.py backend/config.py README.md backend/tests/test_group_video.py</read_files>
  <write_files>backend/services/conversation_media.py backend/config.py README.md backend/tests/test_group_video.py .specs/group-agent-collaboration/T09-4-SUMMARY.md</write_files>
  <action>受限FFmpeg探测、音轨/画面分析与时间引用，无声视频可读；覆盖限制/资源限制/错误明确。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_video -v</verify>
  <done>AC14/21/27：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T09-3</depends_on>
  <status>partial-isolated-video-preprocessing; 2026-11-30; real ffmpeg 10 targeted checks in bounded batches plus WebM/MP4 regression 2/2 passed; no vision/ASR or group API connection</status>
</task>

<task id="T09-5" parallel="false">
  <name>媒体消息与产物版本界面</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css frontend/src/components/chat/GroupMediaMessage.tsx frontend/src/components/chat/GroupArtifactVersions.tsx frontend/src/stores/chat.ts frontend/src/__tests__/group-media.test.tsx</read_files>
  <write_files>frontend/src/components/chat/GroupMediaMessage.tsx frontend/src/components/chat/GroupArtifactVersions.tsx frontend/src/stores/chat.ts frontend/src/__tests__/group-media.test.tsx .specs/group-agent-collaboration/T09-5-SUMMARY.md</write_files>
  <action>实际上传/解析状态、预览下载、来源引用、版本比较与接受指针；不静默覆盖。</action>
  <verify>npm --prefix frontend test -- group-media.test.tsx</verify>
  <done>AC12/13/14/24/34：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T09-4,T08-3</depends_on>
  <status>pending</status>
</task>

<task id="T10-1" parallel="true">
  <name>群决定及来源失效</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/group_decision.py backend/models/__init__.py backend/migrations.py backend/services/group_decisions.py backend/routes/group_chat_api.py backend/tests/test_group_decisions.py</read_files>
  <write_files>backend/models/group_decision.py backend/models/__init__.py backend/migrations.py backend/services/group_decisions.py backend/routes/group_chat_api.py backend/tests/test_group_decisions.py .specs/group-agent-collaboration/T10-1-SUMMARY.md</write_files>
  <action>显式确认/修改/撤销群决定，记录来源和确认人，查询重验权限；资料删除与撤权失效，不混私有记忆。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_decisions -v</verify>
  <done>AC21/27/33：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T09-1b</depends_on>
  <status>completed-backend-decision-contract; 2026-11-30; final real MySQL 9/9 plus isolated m207 absent-table up/down 1/1, source/attachment/member/Agent-grant-generation invalidation and workspace teardown passed; full old-ledger upgrade and UI/UAT separate</status>
</task>

<task id="T10-2" parallel="true">
  <name>群行动项与现有收件箱聚合</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/group_action_item.py backend/models/__init__.py backend/migrations.py backend/services/group_action_items.py backend/routes/inbox_api.py backend/tests/test_group_action_items.py</read_files>
  <write_files>backend/models/group_action_item.py backend/models/__init__.py backend/migrations.py backend/services/group_action_items.py backend/routes/inbox_api.py backend/tests/test_group_action_items.py .specs/group-agent-collaboration/T10-2-SUMMARY.md</write_files>
  <action>提及与需行动分开；认领/问答/审批/验收/冲突持久提醒，事件去重、完成关闭、撤权过滤。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_action_items -v</verify>
  <done>AC20/35：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T08-2</depends_on>
  <status>pending</status>
</task>

<task id="T10-3" parallel="false">
  <name>群决定与待我处理界面</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css frontend/src/components/chat/GroupDecisions.tsx frontend/src/pages/Inbox.tsx frontend/src/stores/chat.ts frontend/src/stores/collab.ts frontend/src/__tests__/group-actions.test.tsx</read_files>
  <write_files>frontend/src/components/chat/GroupDecisions.tsx frontend/src/pages/Inbox.tsx frontend/src/stores/chat.ts frontend/src/stores/collab.ts frontend/src/__tests__/group-actions.test.tsx .specs/group-agent-collaboration/T10-3-SUMMARY.md</write_files>
  <action>确认决定与引用来源，待我处理可定位和完成，实时关闭已处理项，不重复刷屏。</action>
  <verify>npm --prefix frontend test -- group-actions.test.tsx</verify>
  <done>AC33/35：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T10-1,T10-2,T08-3</depends_on>
  <status>pending</status>
</task>

<task id="T11-1" parallel="true">
  <name>语音识别合成资格与服务适配</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/speech_service.py backend/config.py backend/requirements.txt README.md backend/tests/test_speech_service.py</read_files>
  <write_files>backend/services/speech_service.py backend/config.py backend/requirements.txt README.md backend/tests/test_speech_service.py .specs/group-agent-collaboration/T11-1-SUMMARY.md</write_files>
  <action>明确本地ASR/TTS健康、错误和资源配置；跑真实中文准确率/延迟资格，不能以stub替代；记录未满足资源。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_speech_service -v</verify>
  <done>AC15/16/19：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T09-4</depends_on>
  <status>partial-local-adapter-unqualified; 2026-11-30; 11/11 bounded worker tests, real Piper x_low/medium TTS and faster-whisper tiny/base ASR probes; synthesized Chinese sample has multiple recognition errors, qualified=false; real voice and latency pending</status>
</task>

<task id="T11-2" parallel="false">
  <name>群录音消息与转写路由</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/conversation_media.py frontend/src/components/chat/GroupVoiceRecorder.tsx frontend/src/stores/chat.ts backend/tests/test_group_voice_messages.py frontend/src/__tests__/group-voice.test.tsx</read_files>
  <write_files>backend/services/conversation_media.py frontend/src/components/chat/GroupVoiceRecorder.tsx frontend/src/stores/chat.ts backend/tests/test_group_voice_messages.py frontend/src/__tests__/group-voice.test.tsx .specs/group-agent-collaboration/T11-2-SUMMARY.md</write_files>
  <action>完整录音容器上传/试听/取消/转写，进入同一群路由；转写修订不重复执行；浏览器实际录音另验。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_voice_messages -v &amp;&amp; npm --prefix frontend test -- group-voice.test.tsx</verify>
  <done>AC15/18/28：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T11-1,T09-5</depends_on>
  <status>partial-group-recording-frontend-only; 2026-11-30; 48 related UI tests and real Chromium/FastAPI/MySQL/Redis fake-mic browser 5/5 passed for recording, preview, upload and download; transcription/routing/real device pending</status>
</task>

<task id="T12-1" parallel="false">
  <name>持续语音会话协议与提交去重</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/models/voice_session.py backend/models/__init__.py backend/migrations.py backend/services/voice_sessions.py backend/routes/voice_api.py backend/main.py backend/tests/test_voice_sessions.py</read_files>
  <write_files>backend/models/voice_session.py backend/models/__init__.py backend/migrations.py backend/services/voice_sessions.py backend/routes/voice_api.py backend/main.py backend/tests/test_voice_sessions.py .specs/group-agent-collaboration/T12-1-SUMMARY.md</write_files>
  <action>WS鉴权、session/seq/ACK、partial与final提交、断线恢复和轮次去重，单聊归属，不广播到群。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_voice_sessions -v</verify>
  <done>AC16/18/19/20：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T11-1,T05-3</depends_on>
  <status>pending</status>
</task>

<task id="T12-2" parallel="false">
  <name>持续语音播放、插话与设备释放</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css frontend/src/components/chat/VoiceSession.tsx frontend/src/lib/voiceAudio.ts frontend/src/stores/chat.ts frontend/src/__tests__/voice-session.test.tsx</read_files>
  <write_files>frontend/src/components/chat/VoiceSession.tsx frontend/src/lib/voiceAudio.ts frontend/src/stores/chat.ts frontend/src/__tests__/voice-session.test.tsx .specs/group-agent-collaboration/T12-2-SUMMARY.md</write_files>
  <action>AudioWorklet持续收音、流式播放、epoch丢弃过期音频、插话停播、单独停止任务、挂断释放设备。</action>
  <verify>npm --prefix frontend test -- voice-session.test.tsx</verify>
  <done>AC16/17/18/19/28：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T12-1</depends_on>
  <status>pending</status>
</task>

<task id="T12-3" parallel="false">
  <name>语音清理与真实设备验收</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/services/voice_sessions.py backend/tests/test_voice_retention.py .specs/group-agent-collaboration/evidence/*</read_files>
  <write_files>backend/services/voice_sessions.py backend/tests/test_voice_retention.py .specs/group-agent-collaboration/evidence/* .specs/group-agent-collaboration/T12-3-SUMMARY.md</write_files>
  <action>短期音频保留/崩溃清理，真实耳机/扬声器/移动HTTPS验证持续对话、回声、打断；记录硬件与指标。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_voice_retention -v</verify>
  <done>AC16/17/19/27/28：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T12-2,T11-2</depends_on>
  <status>partial-decisions-ui; 2026-11-30; T10 群决定组件8/8、聊天草稿/未读门禁1/1、真实后端浏览器8/8、typecheck/lint/build通过；待我处理 Inbox 聚合页仍待 T10-2/T10-3</status>
</task>

<task id="T13-1" parallel="false">
  <name>同版本全链验收与回归</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/models/* backend/services/* backend/routes/* backend/tests/_mysql_harness.py scripts/run_backend_mysql_tests.py frontend/src/components/chat/* frontend/src/stores/chat.ts frontend/src/styles/tokens.css backend/tests/test_group_integration.py frontend/src/__tests__/group-integration.test.tsx scripts/e2e/run_group_acceptance.py .specs/group-agent-collaboration/TEST.md .specs/group-agent-collaboration/evidence/*</read_files>
  <write_files>backend/tests/test_group_integration.py frontend/src/__tests__/group-integration.test.tsx scripts/e2e/run_group_acceptance.py .specs/group-agent-collaboration/TEST.md .specs/group-agent-collaboration/evidence/* .specs/group-agent-collaboration/T13-1-SUMMARY.md</write_files>
  <action>按UAT全部37项汇总同版本证据；两人三Agent真实群、60例路由、100连接性能、Redis故障回源、私聊回归、迁移回退及故障矩阵。</action>
  <verify>python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_integration -v</verify>
  <done>AC01–AC38：上述行为有专项通过证据；涉及真实设备/模型的部分同时附UAT真实结果，未运行记待验。</done>
  <depends_on>T10-3,T12-3,T09-5,T03-4,T14-1</depends_on>
  <status>pending</status>
</task>

<task id="T14-1" parallel="false">
  <name>所有 Agent 使用 Hermes/DSh 执行器</name>
  <auto>pending</auto>
  <read_files>.specs/group-agent-collaboration/*.md backend/services/group_execution_scope.py backend/services/group_openai_responses.py backend/services/group_run_worker.py backend/services/cli_provider.py backend/services/runtime_exec.py backend/services/runtime_registry.py scripts/runtime_executor.py backend/tests/test_group_execution_scope.py</read_files>
  <write_files>backend/services/group_execution_scope.py backend/services/group_run_worker.py backend/services/group_openai_responses.py backend/tests/* .specs/group-agent-collaboration/T14-1-SUMMARY.md .specs/group-agent-collaboration/evidence/*</write_files>
  <action>将群运行从当前应用 Responses API transport 与 Agent.runtime 解耦状态改为实际按 Agent 选定的 Hermes 或 DSh 调用；冻结精确运行时注册/执行器、模型、群授权和调用预算，在线执行时重新校验；禁用 Codex/其他 runtime 回退；验证运行时 CLI 输出解析和不支持能力的显式失败。先验证 Hermes/DSh 的真实文件/网络/进程隔离与凭据边界，不能把本机服务账号隐式带进群调用；若已有隔离不适用，保持任务阻断且显示原因，不伪报成功。</action>
  <verify>对 Hermes 与 DSh 分别运行授权成功、无授权拒绝、离线无回退、撤权中断、CLI响应解析、越界文件/网络负向用例；MySQL随机schema、隔离执行器与真实CLI端到端验收。</verify>
  <done>AC38：新 Agent 使用 DSh（默认）或 Hermes，群任务由同一所选运行时真实执行；无运行时/权限/能力时停止并给出状态，不静默改用其他模型服务；安全与实际模型调用有证据。</done>
  <depends_on>T05-2b,T05-2c,T05-3</depends_on>
  <status>partial-runtime-selection; 2026-11-30; all 40 existing Agents migrated to Hermes/default model, Codex model and tiers cleared; UI restricts existing/new agents to Hermes/DSh, 13/13 frontend tests passed; group queue still executes through application Responses connection and does not yet invoke selected CLI</status>
</task>

## 门禁记录

任务定义已生成；独立审阅和逐任务auto投票由主代理写入实际结果。不得从本清单推断四专家通过。安全/权限/schema改动限已授权代码研发及隔离演练；生产数据迁移另走具体变更审阅。

### T01 首批实际门禁

- 工程效能（任务规划代理）：批准。两个新增文件、无数据库副作用，策略矩阵可机判，粒度适合首批研发。此票仅覆盖 T01。
- 架构/安全：主代理转达独立审阅者已批准，前提已写入 T01：suggest 确认门、成员/资源前置条件、无主认领及目标本人接受。
- 测试：主代理转达独立测试审阅已批准；按 RED→GREEN 执行并检查未知输入 fail closed。
- 研发负责人：主代理明确批准。
- T01 自动执行：批准；auto=true。其他任务的 auto 仍为 pending，按波次补实际审阅，不将 T01 的结论推广到全清单。

T02-1：架构/安全同一独立审阅者批准；测试独立审阅者批准；主代理研发/执行安排批准，仅源码和随机MySQL验证。群入口暂不开放，agent_id nullable延后与旧入口过滤同批；生产迁移未执行。

T02-2：用户已授权研发；独立架构/安全审阅批准，主代理批准源码与隔离MySQL执行。扩展成员复合唯一键以落实同群提及约束，保留并发194–196。FK不代替当前成员鉴权。完整集成验收待T03。
