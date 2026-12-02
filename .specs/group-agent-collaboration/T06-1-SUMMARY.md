# T06-1 Agent 协作与真人答复恢复：后端首片

状态：后端持久协作协议已实现；真实授权模型 UAT、前端等待卡片与附件答复恢复仍待后续验收。

## 合同与复用

- 复用根 `GroupRequest`、真实 caller、现有 `ChatRun`、冻结 scope、当前群/工作区授权、90 秒租约、`call_budget`、MySQL `ChatEvent` 和群消息结构化提及。现有群请求对来源消息唯一，协作子任务使用同一根请求下的持久子 `ChatRun` 与新 `GroupRunHandoff`（m208），不伪造人类来源消息或改用 Agent owner 身份。
- 模型仍使用官方 HTTPS Responses，`tools:[]`、`tool_choice:none`。原有纯文本回复路径保持；只有完整且严格的 JSON `request_agent_help` / `ask_member` 动作才进入协作。普通自然语言中的 `@`、附件和引用文本都不自动派发。模型只收到当前合法候选的 Agent 数字 ID、当前群用户 ID，不收到其他所有者私有 Agent 名称/描述或凭据；服务端再次核对目标资格。
- 动作提交与群内提问 `Message`、`MessageMention`、`GroupRunHandoff`、可选 Agent 子运行及事件在同一群锁事务完成。深度最多 2，创建动作前按根调用预算为子调用和父恢复预留次数；目标失权或预算不足时不发布提问。
- Agent 子运行沿用 root caller/同群来源和截止 scope；子答复完成后只将该群内答复引用纳入父运行的新 scope/hash，递增父 generation 后重排。群内子答复引用提问，父最终答复引用刚收到的协作答复；子节点失败会级联终止等待中的祖先，避免永久卡住。
- 真人仅以指定本人、当前成员代次及工作区资格，回复确切提问 `reply_to_message_id` 才恢复；普通旁人回复仍作为群消息保存，不解锁父运行。已取消的提问回复不会重新路由为无 @ 自动任务；取消会关闭等待 handoff。提问/答复来源、内容 hash 与授权在调用和发布前复核。
- m208 可重复 up；空表可 down，有记录拒绝 down；工作区清理先删 handoff 再删 run/message。

## 验证

- 真实 MySQL RED：初始 `tests.test_group_handoffs` 1 FAIL/2 ERROR，23.987 秒；JSON 动作当普通文本发布、无持久交接/恢复。
- 真实 MySQL GREEN：首轮 3/3，22.346 秒；扩展 8/8，41.857 秒；再扩展 12/12，56.733 秒；真实 HTTP fixture 2/2，17.335 秒；二级失败级联 1/1，18.781 秒。
- 最终相邻组合 `test_group_handoffs` + `test_group_openai_responses` + `test_group_execution_scope` + `test_group_messages_api`，真实 MySQL 55/55，206.296 秒；覆盖现有纯文本、无工具 HTTP、撤权和群消息。最后的引用关系/等待状态补丁定向 3/3，21.777 秒。
- 涉及文件 `python -m compileall -q` 与 `git diff --check` 通过。

## 限制

- 当前协作动作由模型提出但只能调用服务端受控协议；未接任意外部工具或跨群/项目资源。真实收费模型与接力质量仍待授权后的 UAT。
- 真人附件答复仍作为普通群材料保存，但此首片只在纯文本本人回复时恢复；带附件的答复需等待材料解析/确认后另行接线。
- 群工作卡尚需显示 handoff 等待、被点名对象、答复来源及级联失败状态；本批未修改前端。
