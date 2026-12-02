# CHAT-DRAFT-01 — 2026-11-27

## 实现

- 新增 `chat_draft_restores` 持久表（migration 158）和 `GET/DELETE /api/chat/conversations/{conversation_id}/draft-restores`。读/消费都要求会话 owner 且处于当前工作区；外部用户得到 404。
- 用户主动停止正在运行的 Web 对话时，运行终结事务将未处理 prompt 移入 owner 私有恢复记录、从历史消息中删除 prompt，并保留终态 ChatRun 和 stopped assistant 消息。前端会话事件/轮询后查询恢复记录：编辑器为空时放回输入框并消费；用户已输入新内容时不覆盖，转为可复制提示，记录保留。
- migration 159 为 ChatRun 增加 `restore_prompt_on_cancel`，把用户主动停止和系统归档取消区分开。归档继续保留完整历史；其他渠道不进入 Web 编辑器恢复。

## 验收

- MySQL `tests.test_chat_queue`, `test_chat_archive`, `test_chat_unread`, `test_chat_online_cancellation`, `test_migrations_discipline`：**61/61 通过**（96.432 秒）。包括运行中停止后异步恢复、迟到输出丢弃、归档保留输入历史、恢复记录 owner ACL/消费、158/159 migration 重复应用。
- 前端 `ChatWindow`, `ConversationCenter`, `chat-stop`：**33/33 通过**；恢复加载到空编辑器、请求期间用户编辑不被覆盖且展示可复制提示。
- `npm run typecheck` 与 ESLint 通过。
- 隔离 Chromium 在线 browser harness 实测：Web UI 发送 → 等待本地 DSh fixture 进入运行 → 点击停止 → 暂时阻止 UI 消费恢复记录 → 页面 reload → 打开原会话 → 输入框回填原文 → 服务端记录被消费。结果 `passed=true`、`errors=[]`。截图：`/tmp/agentflow-chat-draft-online-4057090.png`。另跑离线 queue-only Chromium 回归 `passed=true`、`errors=[]`，覆盖离线队列清空及队首保留（离线时无 active run 可执行停止）。
- AgentFlow 暂无 Mutica 等价聊天附件实体/附件恢复流程；需要 T19 在最终合并/部署版本复验。因此本叶项仍为 `partial`，不能提升整体完成百分比。
