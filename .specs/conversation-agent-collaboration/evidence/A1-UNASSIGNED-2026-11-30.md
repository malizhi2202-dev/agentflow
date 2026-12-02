# A1 未分组会话浏览器验收 — 2026-11-30

## 范围

单独验证浏览器会话列表收到 `agent_id=null` 的历史记录时，会将该会话显示在“未分组”，不会显示在任一具体 Agent 分组。此检查复用 `run_browser_acceptance.py` 的离线 disposable MySQL/FastAPI/Vite/Chromium 栈；仅拦截浏览器的会话列表响应注入兼容性样例，不改生产 API、数据库或 runtime。

当前 MySQL `conversations.agent_id` 为 `NOT NULL`，因此本项只验收列表对无 Agent 数据的展示兼容，不声称系统能新建或持久化无 Agent 会话。

## 命令与结果

```bash
python3 -m py_compile scripts/e2e/run_browser_acceptance.py
node --check scripts/e2e/browser_flow.cjs
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  BROWSER_ACCEPTANCE_MODE=offline A1_UNASSIGNED_UI_ONLY=1 \
  python3 -u scripts/e2e/run_browser_acceptance.py
```

结果：静态语法检查通过；浏览器退出码 0，输出 `{"passed":true,"mode":"offline","errors":[],"checks":["agentless-history-rendered-in-unassigned-group"]}`。没有调用在线 runtime。

## 验收结果

- 登录 Alice 并打开对话中心后，浏览器实际渲染“未分组”区域及标题为“A1 无 Agent 历史会话”的记录。
- 同一条样例不会出现在“历史样例验收 Agent”组。
- 全列表中该会话行恰好出现一次。
- 截图：`/tmp/agentflow-a1-unassigned-offline.png`。

本批只新增无 Agent 兼容展示检查；此前已通过的归档 Agent 历史只读和跨工作区隔离检查未重跑，见 [A1 隔离证据](A1-CHAT-ISOLATION-2026-11-30.md)。
