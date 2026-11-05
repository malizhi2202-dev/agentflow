# T01 环境与现场证据记录

## 基线与执行范围

- 批准基线：`75a1cc98519b517594636072074f5f8a5c4d6fe8`；T01 实现提交：`7c4c876e7204f36a75a8564d8acaaa3939bd89fa`；本次探针从独立 worktree 的 `bcad04a552d9f3cf49c1f20f229f5252b9aa7ca5` 继续。
- 登记环境：`192.168.36.129` 的 `agentflow` schema、自建 schema、项目根 `./logs`，以及 guest/admin/owner/participant/operator 合成身份。登记授权包含身份映射与验收、数据库建测数据和项目日志操作；本轮只读探测，未读凭据、未改数据库/系统配置、未触及生产或他人 schema/日志。
- 用户本轮自决：身份映射在可达测试环境内自行创建/查询；DB/日志只读范围限登记的自建 schema 与本项目 `./logs`；OCR 缺失记录为不可用并使用 DOM 文本、响应体、可访问性树替代；原始证据保留期 30 天，见本目录 `README.md`。当前无法访问服务身份接口、数据库或日志目录，因此尚未能实际创建/查询身份或取得替代证据。
- 本地执行器：Python `3.10.12`、Node `v22.23.1`、npm `10.9.8`。系统 Python 无 Pillow、PyMySQL、Playwright、pytesseract 模块；未发现项目虚拟环境，于项目 worktree 创建 `.venv` 并执行 `python3 -m venv .venv && .venv/bin/python -m pip install pytesseract`，退出码 `0`，安装 `pytesseract 0.3.13` 与 Pillow。`tesseract --version` 报 `command not found`，所以 OCR 引擎仍不可用；未发现浏览器。`python3 -c "import pytesseract"`（系统 Python）报 `ModuleNotFoundError`。无 DOM/响应体/可访问性树采集能力，替代证据待取得。
- 服务构建 SHA、服务依赖版本及浏览器版本未核实；健康路由可达不证明实例归属或构建版本。

## 身份、权限与数据范围

下表中的 guest/admin/owner/participant/operator 是被授权的合成身份类别，不是已核验的实际账号或授权结论；未发现或创建账号，也未对项目授权作推断。

| 合成身份类别 | 实际身份 | 实际角色 | 项目授权 | 判定 |
| --- | --- | --- | --- | --- |
| guest | 未取得 | 未核验 | 未核验 | BLOCKED：身份接口需认证，数据库不可达 |
| admin | 未取得 | 未核验 | 未核验 | BLOCKED：身份接口需认证，数据库不可达 |
| owner | 未取得 | 未核验 | 未核验 | BLOCKED：身份接口需认证，数据库不可达 |
| participant | 未取得 | 未核验 | 未核验 | BLOCKED：身份接口需认证，数据库不可达 |
| operator | 未取得 | 未核验 | 未核验 | BLOCKED：身份接口需认证，数据库不可达 |

| 探查范围 | 现场结果 | 判定 |
| --- | --- | --- |
| 匿名访问保护路由 | `/api/projects`、`/api/auth/me` 均 HTTP 401；响应正文已丢弃 | 仅证明匿名请求被拒绝，不证明合成身份的实际权限 |
| 登记 MySQL `agentflow` / 自建 schema | `192.168.36.129:3306` TCP 连接返回 `ConnectionRefusedError`；未建立 DB 会话 | BLOCKED：未读取 schema、grants 或数据 |
| 项目根 `./logs` | worktree 和项目根均无 `./logs` 目录 | BLOCKED：未读取任何日志 |

## 探针批次

批次 `T01-env-20261105-03`。以下请求均未携带身份凭据，响应正文已丢弃。命令记录：Python `urllib.request.urlopen(Request(url, method='GET'), timeout=3)` 分别请求登记测试地址 `/api/health`、`/api/ping`、`/api/projects`、`/api/auth/me`、`/openapi.json`；逐项返回 HTTP `200`、`200`、`401`、`401`、`401`，探针进程退出码 `0`。数据库探针为 `socket.create_connection(('192.168.36.129', 3306), timeout=2)`，结果 `ConnectionRefusedError`，无 DB 会话。日志探针为 `Path('logs').is_dir()`，worktree 与项目根均为 `False`。本批未产生可公开的响应内容索引。

| 探针 | 实际结果 | 证据与结论 |
| --- | --- | --- |
| 服务健康及 ping | HTTP 200 / HTTP 200 | 状态码已记录，正文丢弃；不证明 DB、日志、身份或版本 |
| 匿名身份边界 | HTTP 401 / HTTP 401 | 未向任何身份发送请求；实际角色/项目授权未核验 |
| OpenAPI/服务版本 | HTTP 401 | 服务路由清单、版本未核实 |
| MySQL 端口 | `ConnectionRefusedError` | 未连接、未查询 |
| 项目日志 | worktree 与项目根均不存在 `./logs` | 未读取日志 |
| OCR/浏览器 | Tesseract 命令、Playwright、浏览器不可用；pytesseract 已安装到项目 `.venv` | OCR 不可用；无截图 OCR，也无 DOM/响应体/可访问性树替代证据 |

## 原始证据与安全扫描

- 校验器要求受控原始件目录 `.specs/web-delivery-acceptance/evidence/T01/raw/`，目录权限 `0700`、文件权限 `0600` 且不得被 Git 跟踪；公开工件只存脱敏索引。
- 当前没有 Network/HAR、截图、响应、逐请求日志或 `evidence/T01/index.md`。本轮无可供 OCR 或替代采集的授权身份请求；未创建虚构证据。
- 精确 verify：`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`。校验器因缺少原始证据和脱敏索引退出 `1`，所以 `&&` 后的 diff 检查未由该命令执行；另行执行的 `git diff --check` 结果记录在交付摘要中。

## 结论

**BLOCKED；不释放 W1/T02。** 自决项已落盘：五类身份尝试以实际环境为准、范围限定在登记授权、OCR 不可用、原始证据保留 30 天。当前现场仍缺数据库连通性、可用的受认证合成身份访问方式、项目 `./logs`、浏览器及替代文本证据、原始 Network/HAR/截图/响应/逐请求日志和脱敏索引。健康/ping 200 与匿名 401 不计为身份、数据库或日志通过。现场条件恢复后需补采实际证据并重跑精确 verify。
