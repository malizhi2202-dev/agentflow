# T01 环境、身份与脱敏证据索引

## 批次与基线

- 批准基线：`75a1cc98519b517594636072074f5f8a5c4d6fe8`；T01 实现提交：`7c4c876e7204f36a75a8564d8acaaa3939bd89fa`；本次续跑分支 HEAD：`184cfa5c0bf7a4894381257a1d9192b986eef5c0`。本轮只在该批准基线独立 worktree 上续跑，没有基于挂载 HEAD `62fc829ed9c27d24b1d3d0e16eb16705847b46ee` 实施。
- 批次：`T01-local-20261105-01`。状态：**本地替代环境的 T01 证据扫描与精确 verify 已通过；登记远端 MySQL 与五类远端角色权限仍未核验。本地结果不代表远端现场通过。**
- R1.8 检查：已查阅 active `L-002`。本次与曾依赖仓库中现成迁移库的方案不同：数据库文件由本任务新建、应用启动时显式执行迁移、所有账号均为合成身份。

## 本地替代环境及差异

- 在 `evidence/T01/local-runtime/` 启动应用自己的 SQLite 文件库，未连接、枚举或读取本机其它数据库。项目后端由 Python 3.14.0、FastAPI 0.139.0、SQLAlchemy 2.0.51、Uvicorn 0.49.0、PyMySQL 2.2.8 启动；SQLite 迁移启动输出为 38 项已应用、默认域已创建。Python 3.10.12 是任务校验器运行时；Node v22.23.1、npm 10.9.8。系统 MySQL 二进制为 8.0.46，但自建数据目录初始化被拒绝（errno 13），没有读写系统实例、数据或配置；因此本批使用 SQLite，与登记的 MySQL 权威方言存在方言差异。
- `PROJECT_ROOT` 指向本目录下自建的 `project/`，用户文件、SQLite、审计日志、后端日志和合成口令均保存在此本地私有目录；目录权限 0700、文件 0600。合成口令哈希按项目 `backend/passwords.py` 生成，认证代码按 `backend/routes/auth_api.py` 的用户名/口令登录与 `backend/services/session_service.py` 的随机会话 cookie 签发方式运行。Cookie、口令和响应正文未写入原始证据或公开索引。
- 本机浏览器和 Tesseract OCR 不可用；已尝试安装 Playwright 与 RapidOCR 备用环境，但大体积依赖下载缓慢而停止。截图目录中的 PNG 是本地生成的 OCR 扫描夹具，不是产品浏览器截图；不得将它解读为浏览器验收证据。真实浏览器版本未核实。
- 远端登记测试环境此前只读探针曾返回 `/api/health` 与 `/api/ping` HTTP 200、匿名 `/api/projects` 与 `/api/auth/me` HTTP 401；这些仅代表当时状态码，不证明当前实例归属、数据库、日志或任一身份权限。

## 五类合成身份与权限映射

以下映射是在本地 SQLite 替代环境创建并经登录后 `/api/auth/me` 实际读取的。`t01-local-project` 是本次自建的合成项目范围，不代表远端真实授权。

| 身份 | 本地用户 ID | 项目范围 | 实际角色 | 实测有效权限 |
| --- | --- | --- | --- | --- |
| guest | `t01-guest` | `t01-local-project` | `guest` | 无 |
| admin | `t01-admin` | `t01-local-project` | `admin` | `audit:view`, `project:delete`, `project:read`, `project:write`, `user:manage`, `workflow:stop` |
| owner | `t01-owner` | `t01-local-project` | `user` | `project:read`, `project:write` |
| participant | `t01-participant` | `t01-local-project` | `user` | `project:read` |
| operator | `t01-operator` | `t01-local-project` | `user` | `project:read`, `task:read`, `task:run` |

## 实际探针与退出码

- 本地应用启动：`PROJECT_ROOT=<T01 local-runtime/project> DATABASE_URL=sqlite:///<T01 local-runtime/agentflow.sqlite> HOST=127.0.0.1 PORT=18736 DEPLOY_MODE=localhost PYTHONPATH=backend python -m uvicorn main:app --host 127.0.0.1 --port 18736`；启动完成，SQLite 迁移日志列出 38 项；服务退出码 0（手动停止）。
- 健康探针：`GET http://127.0.0.1:18736/api/health`，HTTP 200，响应正文丢弃。
- 身份探针：Python `urllib.request` 按每个合成账号依次 `POST /api/auth/login` 和 `GET /api/auth/me`，共 10 请求；实际输出 `probe_count=10 all_status_200=True`，探针进程退出码 0。口令仅从 0600 本地文件读入进程内，未打印、未记入 HAR 或日志。
- MySQL 初始化探针：`mysqld --no-defaults --initialize-insecure --datadir=<T01 local-runtime 下的新目录> --user=<当前执行用户>`，退出码 1，报告创建数据目录 `errno 13`；停止尝试，没有修改配置或启动系统实例。
- 日志：应用访问日志实际记录 10 条登录/身份路由状态；原始 request log 仅保留方法、路径和状态码，不含载荷或 cookie。日志仅位于本地替代目录。

## 脱敏证据索引及扫描范围

- `raw/network/network.har`：10 个已认证请求的脱敏 HAR 元数据；登录载荷、cookie、响应正文在保存前省略。
- `raw/network/network.json`：批次号、请求数、HTTP 状态码与脱敏说明。
- `raw/responses/response.txt`：10 条路由状态码索引，无响应正文。
- `raw/request-logs/requests.log`：应用生成的 10 条请求日志，不含认证载荷。
- `raw/screenshots/local-ocr-fixture.png`：本地合成的 OCR 扫描夹具，不是产品截图。
- `raw/` 与子目录权限为 0700，所有证据文件为 0600；原始扫描目录不在 Git 跟踪范围。合成凭据、SQLite 库和完整本地运行日志留在 `local-runtime/`，不会进入公开索引或附件。
- 原始证据保留期按已登记自决为 30 天；到期后由环境责任方按授权清理。当前公开记录没有凭据、令牌、个人邮箱或手机号。

## T01 验收结论

本地替代环境已实际走通登录、会话签发与身份权限读取；它无法证明登记 MySQL 环境上的身份映射或 MySQL 方言行为。补齐便携 OCR 与真实产品登录页证据后，当前 T01 原始证据扫描及精确 verify 均通过；这仅验证本地替代环境和已采集的匿名产品页面，不代表登记 MySQL 或五类远端角色权限通过。

## MALI-16 OCR 恢复与真实页面补充（2026-11-05）

- OCR 缺口已在自有 T01 worktree 内恢复。检查 PATH 与本机工作区后未找到可复用 tesseract；用 apt download 下载 Ubuntu Jammy 的 tesseract-ocr、libtesseract4、liblept5、libgif7、tesseract-ocr-eng、tesseract-ocr-osd、tesseract-ocr-chi-sim 包，并用 dpkg-deb -x 解压至未跟踪的 evidence/T01/local-runtime/portable-tools/，无 sudo，未写系统目录或系统配置。便携包装器将 LD_LIBRARY_PATH、TESSDATA_PREFIX 限定在当前进程，并使用 eng+chi_sim。
- tesseract --version → exit 0，版本 4.1.1；tesseract --list-langs → exit 0，包含 eng、chi_sim、osd。夹具实际扫描命令 tesseract raw/screenshots/local-ocr-fixture.png stdout → exit 0（OCR 输出只留在受限本地临时目录）；该 PNG 仍只是引擎夹具，不计产品截图。真实页截图扫描 tesseract raw/screenshots/live-login-page.png stdout → exit 0。HAR 元数据记录 Chromium 156.0.8078.4（Playwright 1.64.1）。
- 真实页面批次 T01-live-page-20261105-01 使用 Playwright 1.64.1 与现有 Chromium headless shell，访问 http://192.168.36.129:5173/login；页面 HTTP 200、标题 AgentFlow，截图为 raw/screenshots/live-login-page.png。它是真实产品登录页，未使用 PNG 夹具替代。新 HAR 有 163 个 Network 条目；其中 GET /api/auth/me 与两次 GET /api/auth/list 均为 401，完整脱敏请求索引见 raw/network/live-login-page.json。
- 对应服务请求日志以 journalctl --user --since 15 minutes ago --no-pager -o json（exit 0）只读读取，并仅保存匹配的时间、方法、路径和状态；三条 API Network 记录均找到唯一 journal 记录，时间差不超过 1 秒。脱敏记录为 raw/request-logs/live-page-service-requests.log；不保留原始 journal 消息。HAR、截图、客户端请求记录和服务日志均为 0600，父目录为 0700；这些原始材料及 OCR 工具/输出均未跟踪或提交。
- LESSONS grep 命中 active L-009（systemd/端口重复进程）：已查阅；本次只对现存 5173/8000 服务取证，没有启动或重启服务，因此不复用历史手工启动方案。此前 L-002 已查阅；此增量只恢复本地 OCR 并补匿名真实页面证据，不重试数据库迁移方案。
- 本地替代差异仍在：之前五类合成身份的登录和权限来自本地 SQLite，不能证明登记服务上的五类实权或实际 datasource/schema；本次真实页面和匿名 401 也不能替代这些验证。因此扫描器可通过仍不等于 T01 现场门槛通过，T02 继续锁定。
- 本轮精确 verify：`PATH=".specs/web-delivery-acceptance/evidence/T01/local-runtime/portable-tools/bin:$PATH" python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`；退出码 0，输出 `T01 evidence check passed: raw evidence scanned; public index contains no detected sensitive data.`，diff 检查无输出且退出码 0。提交写集只含 `.specs/web-delivery-acceptance/evidence/01-env.md`；便携工具及原始证据留在本地受控目录，不提交。
