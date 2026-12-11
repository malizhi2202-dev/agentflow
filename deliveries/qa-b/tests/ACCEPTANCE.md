# qa-b 真实端到端验收步骤

依据：`.specs/qa/DESIGN.md` 与任务 WS-11。此目录目前缺少被测应用源码，因此本文件是待联调验收脚本，不代表通过。

## 前置条件

- 在 qa-b 根目录执行，确保 `backend/main.py`、`backend/requirements.txt`、`package.json`、`src/` 已就绪。
- Python：`D:\ai\agentflow\backend\.venv\Scripts\python.exe`；Node/npm 可用；Codex CLI 已由执行器登录且在 PATH。
- 使用环境中已有 CLI 登录态；不得复制凭据、设置测试账号或使用 mock/预置回答。
- 8102、4182 端口空闲。

## 启动与验收

1. 后端终端（qa-b 根目录）：

   ```powershell
   D:\ai\agentflow\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
   D:\ai\agentflow\backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8102
   ```

2. 前端终端（qa-b 根目录）：

   ```powershell
   npm install
   npm run dev -- --host 0.0.0.0 --port 4182
   ```

3. 检查 `http://localhost:8102/api/health` 返回 HTTP 200 且健康状态为 ok；浏览器打开 `http://localhost:4182`。
4. 在页面输入一个未预置的实际问题（例如“如何区分进程和线程？请给出一个实际场景”）并提交。记录页面开始加载、加载中各角色状态/分析摘要、完成态各角色内容与最终汇总。不要通过直调 API 代替前端提交流程。
5. 以脱敏方式记录服务端调用证据，确认两个角色分别有真实 Codex CLI 执行记录，且最终汇总输入包含本轮两角色实际输出。比较汇总中的关键点与角色输出，确认不是固定样例或空内容。
6. 错误反馈：仅在隔离本地验收环境中临时让 CLI 不可执行（例如临时调整该终端 PATH，不改机器登录配置），通过页面提交问题，确认出现可理解错误提示并可恢复；随后恢复原 PATH 并成功再提交一次。不得记录凭据或完整环境变量。

## AC 到证据映射

| 验收项 | 可判定证据 |
|---|---|
| 后端在 8102 启动、健康检查可用 | uvicorn 启动日志、health HTTP 状态/脱敏响应 |
| React 前端在 4182 启动并可提交问题 | Vite 启动日志、浏览器实际提交记录 |
| 各角色使用真实 CLI 并显示状态/摘要 | 本轮 CLI 子进程结果与页面角色状态/摘要相互对应 |
| 最终总结基于本轮角色输出 | 本轮角色输出和总结的脱敏对应证据 |
| 加载及错误反馈 | 页面加载中状态截图/记录；CLI 故障时页面提示与恢复后成功记录 |

## 结果记录要求

记录日期、命令、退出码、HTTP 状态、耗时、角色数量与状态，以及脱敏的输出片段。不得粘贴用户路径以外的个人信息、CLI token、环境变量或完整 CLI 原始 JSON。缺项写“未验证”和原因。
