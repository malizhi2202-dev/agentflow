# T05-3 明确点名群 Agent：API 通道后台执行子合同

2026-11-30。状态：**fixture 正向运行与回群事务通过，真实模型和 UI 终验待验**。

`send_group_message` 现在在保存消息的同一事务中识别结构化明确 @Agent，自动创建唯一 request/nodes 和 `request.created` 事件；同一 client key 回放只返回原请求。@人和 @所有人不触发明确交办；超过 8 个明确 Agent 返回 422，不静默漏派。带附件的 @Agent 留下 `awaiting_material`/`attachment_parse_required`，不能绕过材料解析进入纯文本模型。已授权模型连接的明确点名请求在 `group_requests.py` 冻结 scope 后进入 `queued`；`suggest` 模式即使有模型授权也保持 `awaiting_confirmation`/`confirmation_required`，不会先执行；没有连接的节点仍 `blocked`，返回 `model_connection_required`，不会回退 Codex CLI。`group_run_worker.py` 独立领取 group 节点，保留旧 `chat_queue.consume_one_queued_chat` 的 `kind=direct` 隔离；`main.py` 的后台轮询分别保留 4 个 direct 和最多 2 个 group 消费任务。claim 时失效的 queued 节点会持久失败并写事件，避免前 20 条失效行反复挡住后续节点。

群 worker 在官方无工具 Responses 通道调用前、调用后以及发布消息的同一事务内校验当前群/工作区成员、Agent chat grant、模型授权和连接版本。成功时写入 `role=agent`、准确 `agent_id`、同群来源引用、ChatRun 完成状态、GroupRequest 状态和 `message.created`/`request.node.done` 事件；撤权期间返回的文本不入库。进程中断后的过期 running 租约仅标失败并产生 `run_interrupted_no_replay`，不自动重复收费调用。

证据：前阶段合并真实 MySQL+HTTP fixture **27/27 OK**，过期 running 租约拒绝重放专项 **1/1 OK**。消息自动交办改动后 `tests.test_group_execution_scope`、`tests.test_group_messages_api`、`tests.test_group_openai_responses` 合并真实 MySQL **38/38 OK**；同 key 回放/@人不派发、附件 @Agent 阻塞各 **1/1 OK**；suggest 确认门与失效队列前进再 **2/2 OK**。HTTP fixture 验证固定 HTTPS 正向回群、连接撤销后丢弃回复、reasoning 元数据不外显、工具输出拒绝、凭据错误请求不回显。HTTP fixture 不代表真实账号获准模型成功；尚需确认动作接口、真实 API 凭据 UAT、桌面/390px 操作验收、实际进程重启/多 worker 竞争与完整 SSE 浏览器验收，不能标 T05-3 或 AC22/26 完成。
