# B2 决策分诊回退验收（2026-11-27）

## 实现范围

- 分诊状态为 `selected` 或 `fallback`。低置信、timeout、endpoint unavailable、非法输出、通用推理异常分别保留稳定原因。
- 回退原因、来源、耗时、概率和置信度写入助手消息 `decision_json`，对话 UI 显示回退状态。ChatRun 恢复读取已持久化结果，避免重新请求分诊模型。
- 回退结果不施加分类意图提示；实际执行仍使用发送者显式选择的 Agent。有效意图也不能变更 Agent 身份或服务端授权。
- MCP 写调用沿现有一次性人工审批门禁执行。决策推理审计不包含原始用户文本、异常详情、服务端地址或 API key。

## 验收结果

在 disposable MySQL 上运行：

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_decision_inference tests.test_chat_triage_runtime tests.test_mcp_execution -q
```

结果：**35/35 通过**。覆盖分类成功、低置信/超时/非法结构化输出的不同回退原因与审计、模型返回候选集合外 Agent ID 时回到确定性路径、三类意图均保持当前显式 Agent、低置信回退仍沿用该 Agent 原有工具权限、执行合同拒绝时不请求分类器，以及 MCP 写操作缺审批无副作用、一次性审批成功和重复使用审批被拒。新增组合用例直接经由 `send_message`：分诊结果为 `workspace_action`，Agent 发出真实聊天工具请求，MCP 执行器返回待审批，实际 stdio MCP 写服务未产生副作用文件。

前端：`cd frontend && npx vitest run src/__tests__/ChatWindow.test.tsx`，**22/22 通过**，包括回退原因呈现。`npm run typecheck`、目标 ESLint、`npm run build`、相关 Python `py_compile` 和 `git diff --check` 均通过。

## 未覆盖项

- 未对真实健康的已登记模型做在线推理或 P95 测量；归 B3 验收。
- 未在浏览器端对真实模型请求注入 timeout/非法响应并检查完整消息回执。
- 组合用例覆盖分诊聊天到 MCP 待审批门禁，但模型输出由确定性 fixture 提供；尚未用真实健康分诊模型与真实生成模型在线完成整条流程。
- 所有实现仍须进入包含最终交付范围的同一版本参加合并终验。

B2 按当前验收表中定义的正常/低置信/异常回退、授权边界、显式 Agent 保持、审批不可绕过及可观察性条件标为 **aligned**。真实健康模型在线推理与 P95 属于 B3，浏览器/真实 provider 的组合实跑仍参加最终同版本终验；这些工作尚未完成，不代表新增协作能力或总交付目标完成。
