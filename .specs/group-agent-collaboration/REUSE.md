# 研发复用清单

2026-11-30。用户已授权从复用分析进入任务分配和研发。本清单基于源码路径，不把既有私聊能力记作群聊验收通过。

| 需要的能力 | 现有实现 | 本次最少增量 |
|---|---|---|
| 会话、消息、历史 | `backend/models/conversation.py`、`message.py`、`services/chat_service.py` | kind、成员、真实人类作者、结构化提及、逐人已读；保留私聊分支 |
| 工作区身份 | `services/workspaces.py`、服务端 session/PAT | 群入口追加当前成员校验；不借用 owner 权限 |
| 实时消息 | `models/chat_event.py`、`services/chat_events.py`、`routes/chat_api.py` | 群成员事件过滤、断点恢复、输出前撤权校验 |
| Redis | `backend/requirements.txt` 已含 `redis>=5`；`metrics_service.py` 有单用途桶统计连接 | 复用依赖，新增群专用有界缓存/事件唤醒；消息与游标仍由 MySQL 权威保存，不复用统计键 |
| Agent 运行与恢复 | `models/chat_run.py`、`services/chat_queue.py`、`executor_queue.py` | group_request、冻结真实 caller、多节点运行及安全取消 |
| 多 Agent 协作 | `services/conversation_swarm.py` 的租约、快照、fencing | 复用可靠性模式；持久群成员与等待真人新增，不能直接把一次讨论冒充群 |
| 项目任务、人类负责人、验收 | `models/collab.py` 的 member/agent、revision；`services/collab_service.py` 的 in_review | 群请求映射、认领、GroupReview 与既有任务原子同步 |
| 待办通知 | `models/collab.py` InboxItem、`services/collab_service.py`、前端 Inbox | 群行动项与已有待办聚合，源事件去重与当前权限过滤 |
| 文档与文件 | `services/document_ingestion.py`、`task_attachments.py` | 保留页/行位置，会话附件独立归属；补表格、扫描件、音视频 |
| UI 与客户端 | `pages/ConversationCenter.tsx`、`components/ChatWindow.tsx`、`stores/chat.ts`、`components/ui/*` | 新群入口、成员/请求/附件/语音组件；统一 store 请求和 tokens |
| 执行隔离 | `scripts/runtime_executor.py`、`runtime_workspace.py` | 群 ExecutionScope、受限路径/工具/代理；实际支持资格验证 |
| 测试与迁移 | `scripts/run_backend_mysql_tests.py`、`tests/_mysql_harness.py`、`backend/migrations.py` | 每个新增模型配 up/down；只在随机 af_test_* 库验证 |

新增能力集中在群域，而不是新建聊天平台。持续语音需要新增 ASR/TTS 和音频连接，媒体处理需要新增独立进程；不得把尚未安装或测量的依赖当成已具备能力。

生产数据库迁移、外部付费语音服务及发布不是本任务清单自动执行的隐含操作。授权已涵盖必要的可逆代码修改、测试及隔离数据库演练；不重复要求用户确认已授权研发。
