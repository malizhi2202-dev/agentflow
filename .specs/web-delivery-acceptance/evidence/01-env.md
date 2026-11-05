# T01 环境、身份与脱敏证据索引

## 批次与基线

- 批准基线：`75a1cc98519b517594636072074f5f8a5c4d6fe8`；T01 实现提交：`7c4c876e7204f36a75a8564d8acaaa3939bd89fa`；本次续跑分支 HEAD：`184cfa5c0bf7a4894381257a1d9192b986eef5c0`。本轮只在该批准基线独立 worktree 上续跑，没有基于挂载 HEAD `62fc829ed9c27d24b1d3d0e16eb16705847b46ee` 实施。
- 批次：`T01-local-20261105-01`。状态：**本地替代环境已执行；登记远端环境仍未核验；T01 尚未通过精确 verify，不释放 W1/T02。**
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

本地替代环境已实际走通登录、会话签发与身份权限读取；它无法证明登记 MySQL 环境上的身份映射、浏览器渲染或 MySQL 方言行为。精确校验器仍需对 PNG 执行 OCR；当前缺少 OCR 可执行引擎，因此扫描失败并按 fail-closed 规则阻止释放 W1/T02。不得把本地替代结果记为远端现场通过。
