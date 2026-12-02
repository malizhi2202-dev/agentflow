# scripts/e2e — 真实库 + 真实运行时界面 E2E

前置：
1. **MySQL 8**。应用服务的交互式 UI 验收必须使用专门的临时应用库，不能指向开发者数据或正式库：
   ```bash
   mkdir -p /tmp/mysql-e2e/data /tmp/mysql-e2e/run
   mysqld --no-defaults --initialize-insecure --datadir=/tmp/mysql-e2e/data --basedir=/usr
   mysqld --no-defaults --datadir=/tmp/mysql-e2e/data --port=3307 --bind-address=127.0.0.1 \
          --socket=/tmp/mysql-e2e/run/mysqld.sock --mysqlx=0 &
   mysql -uroot -h127.0.0.1 -P3307 -e "CREATE DATABASE agentflow_e2e CHARACTER SET utf8mb4"
   ```
2. **后端**（仅供 `ui_mysql_e2e.js` 使用，连接上一步的隔离应用库）：
   ```bash
   cd backend
   DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/agentflow_e2e" \
   RSI_CLI_PROVIDER=codex \
   RSI_JUDGE_PROVIDER=cli RSI_JUDGE_MODEL=codex-cli RSI_JUDGE_MAX_CALLS=4 \
   RSI_EXTRACTOR_PROVIDER=cli RSI_EXTRACTOR_MODEL=codex-cli \
   uvicorn main:app --port 8000
   ```
3. **前端**：`cd frontend && npm run dev`（5173，代理 `/api` → 8000）
4. **Playwright**：`NODE_PATH=<playwright 包路径>`（本机 `~/.npm/_npx/*/node_modules`），浏览器用 headless shell：
   `E2E_CHROME=~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell`

浏览器验收请使用隔离应用服务：
```bash
NODE_PATH=<playwright> node scripts/e2e/ui_mysql_e2e.js
```

该流程覆盖登录、任务、收件箱、团队、记忆、治理开关及探针发布，并在 UI 会话中真实调用 CLI Judge。

`seed_l0_mysql.py` 会调用本机已配置的 CLI。当前机器没有 `dsh` 可执行文件时不要运行它；使用 DSh/Codex 的独立功能验收脚本并显式设置 `ACCEPTANCE_RUNTIME`。

真实 CLI 的完整 HTTP / worker 验收：

```bash
ACCEPTANCE_RUNTIME=codex \
AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/mysql" \
PYTHONPATH=backend:scripts \
python3 scripts/e2e/run_functional_acceptance.py
```

只验收前端使用的异步 Web Chat 路径（持久 `ChatRun`、真实 CLI 回复、SSE 生命周期重放和会话所有者隔离）：

```bash
AGENTFLOW_CHAT_QUEUE_ACCEPTANCE_ONLY=1 ACCEPTANCE_RUNTIME=codex \
AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/mysql" \
PYTHONPATH=backend:scripts \
python3 scripts/e2e/run_functional_acceptance.py
```

下面列出的独立恢复、功能、工具和执行器验收脚本会从 `AGENTFLOW_TEST_DATABASE_URL`（或 `DATABASE_URL`）读取 MySQL 连接参数，各自创建随机 `af_test_*` schema 并在退出时删除。它们不使用上面的 `agentflow_e2e` schema：

## 独立恢复验收脚本

`chat_queue_restart.py`、`run_scene_offline_acceptance.py`、`run_automation_offline_acceptance.py`、
`run_runtime_tool_acceptance.py` 与项目执行器验收脚本会从 `AGENTFLOW_TEST_DATABASE_URL`
（或 `DATABASE_URL`）取得 MySQL 连接参数，创建随机 `af_test_*` schema，并在进程退出时删除。
连接账号需要 `CREATE DATABASE` / `DROP DATABASE` 权限；脚本不会选用或写入 URL 中指定的 schema。

任务附件离线/在线浏览器专项（隔离 MySQL、临时 AgentFlow 服务与 Vite/Chromium）：

```bash
for mode in offline online; do
  TASK_ATTACHMENTS_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE="$mode" \
  AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/mysql" \
  python3 scripts/e2e/run_browser_acceptance.py
done
```

评论来源子任务离线/在线浏览器专项（真实隔离 MySQL 后端）：

```bash
for mode in offline online; do
  SOURCE_CONTEXT_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE="$mode" \
  AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/mysql" \
  python3 scripts/e2e/run_browser_acceptance.py
done
```

该专项通过浏览器上传来源任务与评论附件、写评论、预览并创建来源子任务，再删除来源任务并刷新子任务详情；确认冻结内容仍在、来源不再可点击，且两个附件都可从子任务拥有的副本下载。它不覆盖真实 Agent 执行、跨 WorkItemRun 重试去重、并发删除或撤权竞态。

## 决策小模型真实推理与 P95 验收

使用本机 Ollama/OpenAI-compatible 服务和 disposable MySQL 登记模型，经 AgentFlow 的健康探测、分诊和审计路径采样；生产默认 300ms 请求时限单独检查。脚本结束删除临时库，不触碰连接 URL 指向的数据库。

```bash
AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/mysql" \
PYTHONPATH=backend:scripts/e2e \
python3 scripts/e2e/run_decision_triage_live_acceptance.py \
  --model qwen2.5:3b --samples 20 --measurement-timeout 60
```

长时限仅用于测量模型有效输出能力；只有全部样本合法且 P95 ≤300ms，脚本才以成功状态退出。该诊断设置不代表生产超时配置已经通过。

真实项目执行器取消验收支持 Codex 和 DSh。DSh 模式使用 `~/.dsh` 下的凭据、设置与
headless profile 配置，但只把 `.credentials.yaml`、`settings.yaml`、相关 patch 和 profile
manifest 复制到权限为 `0700` 的临时 `DSH_HOME`，文件收紧为 `0600`；源配置不会被 DSh CLI
启动或修改。为避免把任意 dotenv 值带入运行时，检测到 `DSH_HOME/.env` 时会在建库前拒绝运行。
DSh 模式关闭 telemetry，运行时环境不继承宿主 API key 或代理变量，任务文件操作限定在临时项目；
当前 DSh sandbox 不限制模型 shell 工具的网络 egress，所以该脚本只验收取消链路，不验收网络隔离。

```bash
ACCEPTANCE_RUNTIME=dsh \
AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/agentflow" \
PYTHONPATH=backend:scripts:scripts/e2e \
python3 scripts/e2e/run_project_executor_real_cancel_acceptance.py
```

注册预检（不创建项目/任务、不发送模型请求）：

```bash
ACCEPTANCE_RUNTIME=dsh AGENTFLOW_CANCEL_ACCEPTANCE_REGISTER_ONLY=1 \
AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/agentflow" \
PYTHONPATH=backend:scripts:scripts/e2e \
python3 scripts/e2e/run_project_executor_real_cancel_acceptance.py
```

例如：

```bash
AGENTFLOW_TEST_DATABASE_URL="mysql+pymysql://root@127.0.0.1:3307/agentflow" \
PYTHONPATH=backend:scripts python scripts/e2e/run_scene_offline_acceptance.py
```
