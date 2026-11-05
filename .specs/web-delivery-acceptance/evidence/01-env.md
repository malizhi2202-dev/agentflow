# T01 环境、身份与脱敏证据索引

## 批次与基线

- 批准基线：`75a1cc98519b517594636072074f5f8a5c4d6fe8`；T01 实现提交：`7c4c876e7204f36a75a8564d8acaaa3939bd89fa`；此前记录的续跑 HEAD `184cfa5c0bf7a4894381257a1d9192b986eef5c0` 是旧快照；本轮复核起点为 T01 分支 HEAD `3856af7781e032f1195eff1a6181a81da159b609`，批准基线是其祖先（`git merge-base --is-ancestor` exit 0）。
- 批次：`T01-local-20261105-01`。状态：历史批次 T01/W1 曾阻塞；详见本文末尾的最新复探记录。
- R1.8 检查：已查阅 active `L-002` 与 `L-014`。本地 SQLite 仍与登记 MySQL 方言不同；因此本地启动迁移只证明替代环境可用，不折算为 MySQL 通过，也不重试依赖现成库的方案。

## 本地替代环境及差异

- 在 `evidence/T01/local-runtime/` 启动应用自己的 SQLite 文件库，未连接、枚举或读取本机其它数据库。项目后端由 Python 3.14.0、FastAPI 0.139.0、SQLAlchemy 2.0.51、Uvicorn 0.49.0、PyMySQL 2.2.8 启动；SQLite 迁移启动输出为 38 项已应用、默认域已创建。Python 3.10.12 是任务校验器运行时；Node v22.23.1、npm 10.9.8。系统 MySQL 二进制为 8.0.46，但自建数据目录初始化被拒绝（errno 13），没有读写系统实例、数据或配置；因此本批使用 SQLite，与登记的 MySQL 权威方言存在方言差异。
- `PROJECT_ROOT` 指向本目录下自建的 `project/`，用户文件、SQLite、审计日志、后端日志和合成口令均保存在此本地私有目录；目录权限 0700、文件 0600。合成口令哈希按项目 `backend/passwords.py` 生成，认证代码按 `backend/routes/auth_api.py` 的用户名/口令登录与 `backend/services/session_service.py` 的随机会话 cookie 签发方式运行。Cookie、口令和响应正文未写入原始证据或公开索引。
- 初始采集时本机浏览器和 Tesseract OCR 不可用；此状态已被下方 2026-11-05 补充记录取代：之后恢复便携 Tesseract，并用 Playwright 1.64.1 / Chromium 156.0.8078.4 采集真实产品登录页。`local-ocr-fixture.png` 仍仅为 OCR 夹具；`live-login-page.png` 才是产品截图。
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
- `raw/network/live-login-page.har` 与 `raw/network/live-login-page.json`：批次 `T01-live-page-20261105-01` 的脱敏 Network/HAR 原始件及索引。
- `raw/request-logs/live-login-page.log` 与 `raw/request-logs/live-page-service-requests.log`：客户端与服务端逐请求日志索引；后者与三条 API Network 记录逐一匹配。
- `raw/probes.json` 与 `raw/probes/` 下的历史探针输出：保留旧端点拒绝连接及身份未运行的记录；最新本地隔离 MySQL 与角色探针见本文末尾。
- `raw/screenshots/live-login-page.png`：真实产品登录页截图；OCR 扫描记录见补充批次。
- `raw/responses/response.txt`：10 条路由状态码索引，无响应正文。
- `raw/request-logs/requests.log`：应用生成的 10 条请求日志，不含认证载荷。
- `raw/screenshots/local-ocr-fixture.png`：本地合成的 OCR 扫描夹具，不是产品截图。
- `raw/` 与子目录权限为 0700，所有证据文件为 0600；原始扫描目录不在 Git 跟踪范围。合成凭据、SQLite 库和完整本地运行日志留在 `local-runtime/`，不会进入公开索引或附件。
- 原始证据保留期按已登记自决为 30 天；到期后由环境责任方按授权清理。当前公开记录没有凭据、令牌、个人邮箱或手机号。

## T01 验收结论

截至本节原始记录，本地 SQLite 结果不能证明 MySQL 方言或登记 API 的角色权限；后续在负责人指定的隔离 MySQL 与测试 API 上补做的实测见下方最新补充。

## MALI-16 OCR 恢复与真实页面补充（2026-11-05）

- OCR 缺口已在自有 T01 worktree 内恢复。检查 PATH 与本机工作区后未找到可复用 tesseract；用 apt download 下载 Ubuntu Jammy 的 tesseract-ocr、libtesseract4、liblept5、libgif7、tesseract-ocr-eng、tesseract-ocr-osd、tesseract-ocr-chi-sim 包，并用 dpkg-deb -x 解压至未跟踪的 evidence/T01/local-runtime/portable-tools/，无 sudo，未写系统目录或系统配置。便携包装器将 LD_LIBRARY_PATH、TESSDATA_PREFIX 限定在当前进程，并使用 eng+chi_sim。
- tesseract --version → exit 0，版本 4.1.1；tesseract --list-langs → exit 0，包含 eng、chi_sim、osd。夹具实际扫描命令 tesseract raw/screenshots/local-ocr-fixture.png stdout → exit 0（OCR 输出只留在受限本地临时目录）；该 PNG 仍只是引擎夹具，不计产品截图。真实页截图扫描 tesseract raw/screenshots/live-login-page.png stdout → exit 0。HAR 元数据记录 Chromium 156.0.8078.4（Playwright 1.64.1）。
- 真实页面批次 T01-live-page-20261105-01 使用 Playwright 1.64.1 与现有 Chromium headless shell，访问 http://192.168.36.129:5173/login；页面 HTTP 200、标题 AgentFlow，截图为 raw/screenshots/live-login-page.png。它是真实产品登录页，未使用 PNG 夹具替代。新 HAR 有 163 个 Network 条目；其中 GET /api/auth/me 与两次 GET /api/auth/list 均为 401，完整脱敏请求索引见 raw/network/live-login-page.json。
- 对应服务请求日志以 journalctl --user --since 15 minutes ago --no-pager -o json（exit 0）只读读取，并仅保存匹配的时间、方法、路径和状态；三条 API Network 记录均找到唯一 journal 记录，时间差不超过 1 秒。脱敏记录为 raw/request-logs/live-page-service-requests.log；不保留原始 journal 消息。HAR、截图、客户端请求记录和服务日志均为 0600，父目录为 0700；这些原始材料及 OCR 工具/输出均未跟踪或提交。
- LESSONS grep 命中 active L-009（systemd/端口重复进程）：已查阅；本次只对现存 5173/8000 服务取证，没有启动或重启服务，因此不复用历史手工启动方案。此前 L-002 已查阅；此增量只恢复本地 OCR 并补匿名真实页面证据，不重试数据库迁移方案。
- 本地替代差异仍在：之前五类合成身份的登录和权限来自本地 SQLite，不能证明登记服务上的五类实权或实际 datasource/schema；本次真实页面和匿名 401 也不能替代这些验证。因此扫描器可通过仍不等于 T01 现场门槛通过，T02 继续锁定。
- 本轮精确 verify（修复前）曾退出码 0；该结果不再作为当前校验器的复核依据。远端 MySQL/schema 与五类远端角色实权仍未核验，因此当时 T01/W1 保持阻塞；后续环境说明与复探结果见本文末尾。

## 扫描器复核补充（2026-11-05）

### 下游 T02 批次校验契约

T02 除四类原始证据及公开脱敏索引外，必须在 `raw/batches.json` 提供非空 `batches` 数组。每批包含唯一 `batch_id`、不超过 5 个且不重复的 `ids`、`identity`、`resource_prefix`、`browser_profile`、`prerequisite_i`、实际 `command`、整数 `exit_code`、`output_index` 和 `status`（`PASS`/`FAIL`/`BLOCKED`/`NOT_RUN`）；非零退出必须有 `reason`。`output_index` 是 `raw/` 内受控输出文件的相对路径，文件内容须包含该批 batch ID 和该批全部 ID。校验器拒绝缺字段、重复/空批次 ID、超量/重复行 ID、无命令或无关联输出；仅四类材料齐全不能判 T02 通过。当前没有 T02 批次清单或现场输出，这段仅定义校验契约，不代表 T02 已执行。

- `scripts/acceptance/check_evidence.py` 现在解析 JSON 对象中的敏感字段名和值，并对 `raw/` 下未知扩展名先尝试文本扫描、同时始终按未知格式阻塞；所有已知格式仍按文本、HAR JSON 或 OCR 路径扫描。
- 合成 JSON 反例 A（带引号键 password 与非空合成值）→ `credential`；反例 B（带引号键 access_token 与非空合成值）→ `token`。未知格式反例输出 `BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw/unsupported-test.bin: unsupported_or_unscannable_raw_evidence_format`，`T01 evidence check blocked: 1 issue(s); values were not emitted.`，退出码 1。
- 原始件列表及四类证据分别见上方索引；它们均保存在受控 raw 路径，权限由校验器逐目录/逐文件核验。此扫描结果不补足登记 MySQL 与远端角色实权的现场证据。

- 修复提交：`86e406372b0b1d8b920c8286e509c58ddd03516f`。复核器直接调用 `sensitive_categories` 的两个 JSON 反例分别输出 `password [credential]`、`access_token [token]`；未知扩展名文本反例退出 1，含 JSON 口令的未知扩展名输出 `unsupported_or_unscannable_raw_evidence_format` 与 `possible_credential` 两类诊断，退出 1，均不输出敏感值。
- 在修复提交 HEAD `86e406372b0b1d8b920c8286e509c58ddd03516f` 执行精确命令 `PATH=".specs/web-delivery-acceptance/evidence/T01/local-runtime/portable-tools/bin:$PATH" python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`：退出码 0；校验器输出 `T01 evidence check passed: raw evidence scanned; public index contains no detected sensitive data.`；`git diff --check` 无输出、退出码 0。该结果只证明本地原始证据扫描及索引无命中，不替代远端 MySQL/schema、五类远端角色实权与现场权限探针。

- 最终修复提交：`fc55a1266efbba1cfb8821f9abca2ad2d5d36916`。精确命令 `PATH=".specs/web-delivery-acceptance/evidence/T01/local-runtime/portable-tools/bin:$PATH" python3 scripts/acceptance/check_evidence.py --task T01` 实际退出码 1，诊断仅为 `registered_mysql_schema_probe_unverified` 与 `remote_synthetic_role_probe_unverified`，输出 `T01 evidence check blocked: 2 issue(s); values were not emitted.`。这表明原始文件扫描、索引引用、页面批次哈希及 API/服务日志关联检查通过，但真实登记 MySQL/schema 和五类远端角色探针缺失，W1/T02 继续阻塞。随后 `git diff --check` 无输出、退出码 0。
- `python3 scripts/acceptance/check_evidence.py --task T02` 已接受参数并按缺少 T02 材料退出 1（非参数解析错误）；当前不存在 T02 raw 证据或公开索引，不得进入 T02。

## G3 复核批次（2026-11-05）

- 批次 `T01-g3-review-20261105-01`：以 `python3 -c` 将两条合成 JSON 字符串分别嵌入 `response.content.text`，调用 `sensitive_categories`。`password` 反例返回 `credential`，`access_token` 反例返回 `token`；Python 进程退出码 0。只输出类别，不输出合成字段值。
- 未知格式反例使用临时 `raw/unsupported-review.bin`，内容为带合成口令的 JSON 文本：校验器退出码 1，并报告 `unsupported_or_unscannable_raw_evidence_format`、`possible_credential` 和 `raw_evidence_missing_from_public_index`；诊断未泄露值。测试文件已删除，不属于公开索引或已跟踪文件。
- 登记环境只读探针批次 `T01-registered-readonly-20261105-01`：Python `socket.create_connection(('192.168.36.129', 3306), timeout=3)` 退出码 1，脱敏输出 `mysql_tcp=failed errno=111 error=ConnectionRefusedError`；未连接数据库、读取凭据或访问 schema。匿名 `GET /api/health` 与 `GET /api/auth/me` 分别返回 HTTP 200、401；探针进程退出码 0，未发送身份凭据。该匿名探针不能证明 datasource/schema 或五类角色实权；因 MySQL 端口拒绝连接且无可用获批签发路径，本批五类远端身份权限探针未运行（BLOCKED），不是 PASS。
- 本轮精确校验命令：`PATH=".specs/web-delivery-acceptance/evidence/T01/local-runtime/portable-tools/bin:$PATH" python3 scripts/acceptance/check_evidence.py --task T01`，退出码 1；诊断仅 `registered_mysql_schema_probe_unverified` 与 `remote_synthetic_role_probe_unverified`，总结 `T01 evidence check blocked: 2 issue(s); values were not emitted.`。`git diff --check` 单独运行退出码 0。扫描器未检出 HAR 内嵌 JSON 敏感值；登记现场缺证据仍阻塞 W1/T02。

## 探针关联清单补充

- 批次 `T01-registered-readonly-20261105-02` 的结构化关联清单为 `raw/probes.json`。MySQL 命令 `timeout 3 bash -c 'exec 3<>/dev/tcp/192.168.36.129/3306'` 退出码 1，脱敏输出索引 `raw/probes/mysql.txt` 记录 errno 111、未到达 schema；状态 BLOCKED。
- 五类远端角色命令 `NOT RUN: remote role probe`，退出码为 null（未运行），输出索引 `raw/probes/roles.txt` 记录未发送角色请求及原因；状态 NOT_RUN。没有角色实权证据，不标 PASS。
- 校验器现要求探针清单的名称、批次 ID、命令原文、退出码/未运行状态、状态和输出索引逐项关联；PASS 另需退出码 0 与非空成功证据，失败/阻塞/未运行仍会阻塞 T01。上述关联只确保证据彼此对应，不会把登记环境的失败或缺测转成通过。
- 复探批次 `T01-registered-readonly-20261105-02` 实际命令 `timeout 3 bash -c 'exec 3<>/dev/tcp/192.168.36.129/3306'` 退出码 1，脱敏 stderr 为 `Connection refused`，errno 111；脱敏输出索引仍为 `raw/probes/mysql.txt`，未到达 schema。五类身份仍未运行，原因为没有可授权的远端凭据签发路径；本次没有发送登录请求。

## MALI-16 本地 MySQL 与五类身份补充（2026-11-05）

- 按触发线程中项目负责人的环境说明，使用其提供的隔离 MySQL `127.0.0.1:3307` / `agentflow`（MySQL 8.0.46），项目 API 为 `http://192.168.36.129:8000`。该补充明确此前 `192.168.36.129:3306` 拒绝连接的探针针对旧端点；本批不访问其他库或表数据。只读元数据命令见 `raw/mysql.txt`：66 张表、5 个本批合成用户和 1 个本批合成项目，退出码 0。
- 只在确认目标 ID 与 T01 项目无冲突后创建 1 个私有 T01 合成项目和 guest/admin/owner/participant/operator 五个合成身份；随机口令哈希写入本地 AppUser 记录，口令仅保存在 `local-runtime/mysql/credentials.txt`（0600），不在公开工件或原始证据中。目标项目 ID 仅赋给这些身份。 实测权限映射：guest=`user`/无权限；admin=`admin`/全局角色权限；owner=`user`/`project:read`,`project:write`；participant=`user`/`project:read`；operator=`user`/`project:read`,`task:read`,`task:run`。
- 在 `http://192.168.36.129:8000` 实测每个身份 `POST /api/auth/login` + `GET /api/auth/me`，共 10 个请求均 HTTP 200，退出码 0。`raw/roles.txt` 记录 persona、后端角色、项目范围数量与有效权限，不含会话 cookie、口令或响应正文；这证明服务端实际读取了上述 MySQL 合成身份。
- 批次和原始输出关联见 `raw/probes.json`；输出索引：`raw/mysql.txt`、`raw/roles.txt`、`raw/probes.json`。这批是在用户提供的隔离本地 MySQL 与现有测试服务上的实测，标记为本地替代环境；不扩大到其他环境或数据。

- 历史批次 `T01-registered-readonly-20261105-02` 的旧端点命令和原始输出仍在 `raw/probes/mysql.txt`、`raw/probes/roles.txt`；其命令、状态和失败原因也保留在 `raw/probes.json`。负责人随后提供 `mysql -h 127.0.0.1 -P 3307 -u root` 作为隔离测试 MySQL 连接方式。本次实际使用 `--no-defaults` 防止客户端隐式读取本机配置，实际 SQL 命令逐字记录在 `raw/mysql.txt`。
- 最新 MySQL 批次 `T01-live-mysql-20261105-02`：命令 `mysql --no-defaults --protocol TCP -h 127.0.0.1 -P 3307 -u root --batch --skip-column-names agentflow -e 'SELECT VERSION(); SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE(); SELECT COUNT(*) FROM app_users WHERE id IN ("t01-guest","t01-admin","t01-owner","t01-participant","t01-operator"); SELECT COUNT(*) FROM projects WHERE name="T01 synthetic authorization fixture" AND owner_id="t01-owner";'`，状态 PASS，退出码 0；`raw/mysql.txt` 包含批次号、命令、状态、退出码和成功证据。
- 最新身份批次 `T01-live-roles-20261105-02`：命令 `python3.14 urllib POST /api/auth/login + GET /api/auth/me for five synthetic identities at http://192.168.36.129:8000`，状态 PASS，退出码 0；`raw/roles.txt` 包含批次号、命令、状态、退出码和 10/10 成功探针结果。


## 服务 datasource/schema 归属复核（2026-11-05）

- 旧 datasource 取证记录已废弃，不再作为本任务证据；它采用了不符合本轮边界的进程配置读取方式。未读取进程环境、密钥或含凭据配置原文，也未将旧记录中的 datasource 结论计入本次判定。

- 安全只读关联批次 `T01-service-datasource-safe-20261105-01`：执行命令仅检查 8000 监听进程 PID、该 PID 已建立的 TCP socket、MySQL `information_schema.PROCESSLIST` 中对应客户端端口的当前 schema，以及同一服务的 health 状态。MySQL 客户端使用 `--no-defaults`，SQL 仅读取连接来源和 schema 名；未读取凭据或其它业务表。
- 实际命令（退出码 0）：`python3 -c 'import subprocess,urllib.request; listener=subprocess.run(["ss","-ltnp","sport = :8000"],capture_output=True,text=True,check=True).stdout; pid=listener.split("pid=")[1].split(",",1)[0]; lines=subprocess.run(["ss","-tnp","state","established"],capture_output=True,text=True,check=True).stdout.splitlines(); ports={line.split()[2].rsplit(":",1)[1] for line in lines if len(line.split())>=5 and f"pid={pid}," in line and line.split()[3].endswith(":3307")}; query="SELECT HOST, DB FROM information_schema.PROCESSLIST WHERE DB = 0x6167656e74666c6f77"; rows=subprocess.run(["mysql","--no-defaults","--protocol","TCP","-h","127.0.0.1","-P","3307","-u","root","--batch","--skip-column-names","-e",query],capture_output=True,text=True,check=True).stdout.splitlines(); matched={row.split(chr(9))[-2].rsplit(":",1)[-1] for row in rows if row.endswith(chr(9)+"agentflow")}; active=ports&matched; health=urllib.request.urlopen("http://127.0.0.1:8000/api/health",timeout=2); assert ports and active and health.status==200; print(f"listener_pid={pid}; listener=0.0.0.0:8000; health_http={health.status}; app_mysql_socket_count={len(ports)}; active_mysql_schema_sessions={len(active)}; datasource_schema=agentflow; datasource_association=socket_pid_to_mysql_processlist; credential_access=none")'`
- 实际脱敏输出：`listener_pid=1921; listener=0.0.0.0:8000; health_http=200; app_mysql_socket_count=3; active_mysql_schema_sessions=3; datasource_schema=agentflow; datasource_association=socket_pid_to_mysql_processlist; credential_access=none`。该同次交叉核对将监听服务 PID 的三条已建立 MySQL socket 与三个 `PROCESSLIST` 客户端端口相交，三条均指向 `agentflow`；服务实例与获批 schema 关联成功。
- `raw/probes.json` 与 `raw/service-datasource.txt` 保留既有本地受限档案；其中旧关联条目已由本节安全批次取代，不作为有效 datasource 证据。其余 MySQL schema、五类身份和页面证据按各自批次及本地替代环境边界判读。

### T03～T11 共用批次关联契约

下游任务 `raw/batches.json` 必须列 `expected_ids`、`expected_batches` 和 `batches`；逐批核唯一 batch ID、最多 5 个 ID（T11 全量批次除外）、命令、退出码、状态、失败/未运行原因及 raw 输出索引。校验器要求批次 ID 集与声明集合一致、ID 无漏重，索引包含 manifest 与逐批输出；每个输出须包含对应批 ID、全部 ID、原文命令和退出码。缺 manifest、批次、ID、命令、退出码或输出关联均非零退出，不得只凭四类原始材料放行。该格式核验是批次关联门，不替代每项任务要求的请求/响应、库态、日志、无障碍或全量对账内容。

逐 ID 清单 `cases` 必须与 `expected_ids` 完全相等；每行记录状态、所属 batch ID 和 `evidence`。证据层按任务强制：T03～T05 为 request/response/database_before/database_after/request_log/identity；T06～T08 为 interaction/feedback/network/screenshot/accessibility/request_log/computed_style/contrast；T09 为 operation/b_chain/i_chain/project_id/task_id/dependency/request_log；T10 为 npm_source/lock/audit/failure_injection_test/failure_injection_build/typecheck/lint/test/ci；T11 为 backend/frontend/shared_e2e/ac_reconciliation/test_report/uat_report/id_reconciliation/raw_scan/cleanup。每个层引用的原始索引须被公开索引引用并含对应 ID；确属不适用时用 `{ "not_applicable": "原因" }` 明记。该契约与 T02 冻结分母逐 ID 比对，不能自行缩小 expected_ids。

## 接棒复核（2026-11-06）

- 服务与依赖版本沿用上方已采集的本地替代环境记录：Python 3.14.0、FastAPI 0.139.0、SQLAlchemy 2.0.51、Uvicorn 0.49.0、PyMySQL 2.2.8；浏览器采集批次记录 Playwright 1.64.1 / Chromium 156.0.8078.4。此版本记录对应历史批次，不声称为本轮服务进程版本。本轮 `node -e 'try { const p=require("playwright"); console.log("playwright="+require("playwright/package.json").version); console.log("chromium="+p.chromium.executablePath()) } catch(e) { console.log("playwright=unavailable"); process.exitCode=1 }'` 实际退出码 1，输出 `playwright=unavailable`；本轮浏览器实时探针未运行。
- 身份→角色→项目权限以本索引“五类合成身份与权限映射”及 `T01-live-roles-20261105-02` 历史批次为准：guest/user/无项目权限；admin/admin/全局权限；owner/user/项目读写；participant/user/项目只读；operator/user/项目读取、任务读取与运行。它是 2026-11-05 的实测，不计成本轮复探；本轮未读取口令/cookie，也未重放登录。
- DB 最小只读主体与范围：**BLOCKED**。既有 MySQL 查询使用 `root`，虽然 SQL 限于 `agentflow` 元数据/本批合成行读取，但该主体不是最小权限账户；当前 TCP 探针没有认证或执行 SQL，不能证明只读权限。本轮没有改 DB 配置或创建账户。
- 日志最小只读主体与范围：历史页面请求日志由 `journalctl --user` 读取并脱敏为时间、方法、路径、状态；但该批次未记录有效主体/授权范围证明，故最小权限主体 **BLOCKED**。本轮未读取或导出新日志。
- 原始证据：本轮只读权限枚举命令 `python3 -c 'from pathlib import Path; p=Path(".specs/web-delivery-acceptance/evidence/T01/raw"); print("root", oct(p.stat().st_mode & 0o777)); [(print("dir" if x.is_dir() else "file", oct(x.stat().st_mode & 0o777), x.as_posix())) for x in sorted(p.rglob("*"))]'` 退出码 0；目录均为 `0700`，文件均为 `0600`。受控路径、30 天保留期、脱敏索引和 OCR 扫描要求见上文；产品截图为 `live-login-page.png`，`local-ocr-fixture.png` 明确只是夹具，不作为产品证据。
- 本轮实时只读探针：批次 `T01-handoff-20261106-01`。命令 `python3 -c 'import socket; s=socket.create_connection(("127.0.0.1",3307),timeout=3); print("mysql_tcp=connected"); s.close()'` 退出码 0，脱敏输出 `mysql_tcp=connected`；仅证明 TCP 可达，不代表 schema/授权/只读权限。命令 `python3 -c 'import urllib.request; r=urllib.request.urlopen("http://192.168.36.129:8000/api/health",timeout=3); print(f"health_http={r.status}")'` 退出码 0，输出 `health_http=200`；仅证明健康端点响应，不代表身份或 datasource。浏览器命令退出码 1，见第一项。五类登录、数据库 schema/主体、日志主体本轮未完整复探，均保持 BLOCKED；早期 PASS 不抵扣这些缺口。
- 本次接棒复核重跑安全 datasource 关联命令：复用本文件“服务 datasource/schema 归属复核”中的 `python3 -c` 命令，批次 `T01-service-datasource-safe-20261106-01`，退出码 0；脱敏输出 `listener_pid=1921; listener=0.0.0.0:8000; health_http=200; app_mysql_socket_count=3; active_mysql_schema_sessions=3; datasource_schema=agentflow; datasource_association=socket_pid_to_mysql_processlist; credential_access=none`。这只证明本轮监听 PID 与三条当前连接的 schema 关联；该命令仍以 `root` 读取 PROCESSLIST，不能证明 DB 最小权限，亦未解除身份、日志及浏览器探针阻塞。
- 扫描闭环：原始件逐项敏感信息扫描、图片 OCR、公开索引脱敏及原始件未跟踪检查由 T01 校验器执行；本轮扫描结果以精确 verify 的实际退出码/诊断为准。扫描器夹具不计产品截图。T01 当前状态 **BLOCKED**，W1/T02 继续锁定。
