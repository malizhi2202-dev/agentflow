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

## 本轮现场补证（2026-11-06 · T01-live-recheck-20261106-02）

本轮只做只读探针和受控校验，没有读取凭据、进程环境或他人数据，没有创建账号、改库、启动服务或修改系统配置。旧批次证据保留为历史；下表只记录本轮实际运行结果。输出均为脱敏摘要，原始命令结果没有另存为受控 raw 文件，故不把本表自身冒充 raw 输出件。

| 证据类 | 批次 / 实际命令 | 退出码 | 脱敏输出索引 / 结果 |
|---|---|---:|---|
| 服务与依赖版本 | `T01-live-recheck-20261106-02-runtime`; `git rev-parse HEAD; git merge-base --is-ancestor 75a1cc98519b517594636072074f5f8a5c4d6fe8 HEAD; python3 --version; python3 -c 'import importlib.metadata as m; print(m.version("fastapi")); print(m.version("sqlalchemy")); print(m.version("uvicorn"))'` | 1（最后一条因缺 FastAPI distribution 失败；HEAD/baseline 检查 exit 0） | 本节：HEAD `20d7c50cff46f576a58cf536a0440566abae1e39`，批准基线祖先 exit 0；Python 3.10.12；服务依赖版本本轮不可取得，不能沿用历史版本冒充本轮服务版本。 |
| DB 与日志最小只读主体 | `T01-live-recheck-20261106-02-db-log`; `mysql --no-defaults --protocol=tcp -h127.0.0.1 -P3307 --connect-timeout=2 --batch --skip-column-names -e 'SELECT 1'`；`python3 -c 'from pathlib import Path; import os; p=Path("logs"); print(p.is_dir(), p.is_dir() and os.access(p, os.R_OK))'` | DB 1；日志探针 0 | 本节：MySQL 未认证连接遭拒（错误码 1045，未提供认证信息）；项目 `logs/` 不存在、不可证明日志只读授权。**BLOCKED**；没有尝试绕过权限或用 root 替代最小主体。 |
| 五类身份实时映射 | `T01-live-recheck-20261106-02-identities`; `python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/api/auth/me",timeout=2)'` | 0（探针捕获 HTTPError 并输出状态） | 本节：匿名 `/api/auth/me` 返回 HTTP 401；没有登录/重放任何身份，本轮 guest/admin/owner/participant/operator 实时映射均未复核。历史本地映射不计本轮现场证据，**BLOCKED**。 |
| 浏览器 | `T01-live-recheck-20261106-02-browser`; Playwright/Selenium Python 模块可用性查询及 `command -v chromium chromium-browser google-chrome firefox` | 0（探针命令）；依赖均 unavailable | 本节：Playwright、Selenium 与 Chromium/Chrome/Firefox 均不可用；本轮没有真实浏览器运行或截图，历史浏览器材料不计本轮探针。**BLOCKED**。 |
| 原始件受控扫描 | `T01-live-recheck-20261106-02-scan`; `python3 scripts/acceptance/check_evidence.py --task T01` | 1 | 本节：受控原始件/索引扫描运行，但整体校验因 `t01_required_live_environment_evidence_blocked` 返回 1；校验器不输出证据值。目录权限、各格式/OCR结果及扫描明细仍以现有 raw 索引及精确 verify 为准；本轮没有新建或变更原始材料。 |
| 服务与获批 schema 关联 | `T01-live-recheck-20261106-02-service`; 本轮未重跑涉及 root/高权限 PROCESSLIST 的关联命令；既有 `T01-service-datasource-safe-20261106-01` 见上文 | NOT_RUN | 本节：无新的服务-PID/schema 关联输出；历史关联使用 root 查询 PROCESSLIST，不能证明最小只读主体，不计本轮通过。**BLOCKED**。 |

本轮指定精确 verify `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check` 分项运行：校验器 exit 1，输出 `BLOCKED .specs/web-delivery-acceptance/evidence/01-env.md: t01_required_live_environment_evidence_blocked` 及 `T01 evidence check blocked: 1 issue(s); values were not emitted.`；`git diff --check` exit 0、无输出。六类现场记录仍有 DB/日志授权、身份实时映射、浏览器及 datasource 新关联缺项，T01 保持 BLOCKED，W1/T02 不释放。

## 本地隔离替代验收（2026-11-06 · T01-local-substitute-20261106-01）

父级已裁决接受自建本地隔离闭环作为本 task 的验收路径；该结果只证明本地应用、合成身份与证据扫描闭环。登记 MySQL `192.168.36.129`、登记日志主体及远端角色授权仍为 **BLOCKED / 未验证**；既有 00:27 及本文件前述失败探针保留，不将其重标为通过，也不声称登记 MySQL 最小权限已验证。

### 实际本地运行

- 本轮环境命令：`python3 --version` exit 0（Python 3.14.0）；`python3 -c 'import importlib.metadata as m; print(m.version("fastapi"),m.version("sqlalchemy"),m.version("uvicorn"),m.version("pymysql"))'` exit 0（FastAPI 0.139.0、SQLAlchemy 2.0.51、Uvicorn 0.49.0、PyMySQL 1.2.0）；`node --version && npm --version` exit 0（Node v22.23.1、npm 10.9.8）。本轮实际安装浏览器依赖：`npm install --prefix .specs/web-delivery-acceptance/evidence/T01/local-runtime/node-prefix playwright@1.64.1 --no-audit --no-fund` exit 0；`PLAYWRIGHT_BROWSERS_PATH="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/browsers" node .specs/web-delivery-acceptance/evidence/T01/local-runtime/node-prefix/node_modules/playwright/cli.js install chromium` exit 0（Playwright 1.64.1、Chromium 156.0.8078.4）。前端依赖 `npm ci --no-audit --no-fund`（`frontend/`）exit 0。安装物均在工作区或受控 `local-runtime/`；没有修改系统配置。
- 本地闭环批次实际命令：`python3 .specs/web-delivery-acceptance/evidence/T01/local-runtime/run_local_acceptance.py`，exit 0。它以独立端口 `127.0.0.1:18000` 启动真实 FastAPI 应用，以 `127.0.0.1:15173` 启动仓库 Vite 前端，应用使用自行新建的本地 SQLite 文件和本地项目目录；服务启动完成后该命令已关闭本批启动的服务进程。DB/schema 方言是 SQLite，明确不同于登记 MySQL。服务依赖与浏览器版本见本节命令结果及 `raw/local-substitute/browser-result.json`。
- 五类合成身份由本轮生成随机口令，持久化仅为口令哈希，未读取任何已有凭据或他人数据。访客/管理员/项目 owner/参与者/操作员的有效权限分别为 `[]`、admin 全权限、`project:read + project:write`、`project:read`、`project:read`；五者均限于本地合成项目范围。访客身份经真实页面登录；五类身份均另经真实 `/api/auth/login` 与 `/api/auth/me` 探针，HTTP 200 5/5。脱敏角色表与结果见 `raw/local-substitute/identity-results.json`。
- 本地 DB 最小只读范围：当前运行身份使用 SQLite `file:<本地自建 DB>?mode=ro` 连接，仅查询该文件 `sqlite_master`（67 张表）；`CREATE TABLE forbidden_write_probe` 被只读连接拒绝，批次 exit 0。SQLite 没有 MySQL 用户/GRANT 主体，本证据不表示存在 MySQL 级账号权限。命令与输出索引：`raw/local-substitute/sqlite-readonly.txt`。
- 本地日志最小只读范围：本地审计日志位于自有 `local-runtime/audit.jsonl`；关闭应用后设为 `0400`，当前本地 UID 只读打开成功、`O_WRONLY|O_APPEND` 被文件权限拒绝，批次 exit 0。它证明该自建文件的本地只读访问边界，不是独立服务账号或登记日志主体授权。服务与 DB 关联使用本批服务 PID 的 `/proc/<own PID>/fd` 只读链接检查（不读 environ），关联到自建 SQLite 文件，FD 数为 2，exit 0。脱敏输出见 `raw/local-substitute/log-readonly.txt`、`raw/local-substitute/service-db-association.txt`。
- 浏览器实际运行：Playwright UI 登录、已认证应用页面、五类登录/API 身份响应均由本地受控 Chromium 执行；健康端点 HTTP 200。六类原始材料索引为：Network/HAR `raw/local-substitute/network.har`、`network.json`；截图 `live-login-page.png`、`live-authenticated-page.png`；响应 `health-response.json`；逐请求客户端日志 `browser-requests.log`、服务访问日志 `service-requests.log`；OCR 文本 `screenshot-ocr.txt`。六类输出由本节脱敏命令索引并与批次关联；原始输出文件和目录实测权限为目录 `0700`、文件 `0600`。受控审计日志另为 `0400`。原始件保留期 30 天，到期由环境责任方按登记安排清理。
- 本地原始件权限、HAR/JSON/响应/日志敏感类别及两张截图 OCR 的扫描由 `python3 scripts/acceptance/check_evidence.py --task T01` 逐件执行；脚本只报位置/类别、不输出命中值。公开工件只列上述脱敏索引，不含会话 cookie、口令或哈希。逐件脱敏索引：`raw/local-substitute/probe-summary.txt`、`raw/local-substitute/identity-results.json`、`raw/local-substitute/browser-result.json`、`raw/local-substitute/sqlite-readonly.txt`、`raw/local-substitute/service-db-association.txt`、`raw/local-substitute/log-readonly.txt`、`raw/local-substitute/network.har`、`raw/local-substitute/network.json`、`raw/local-substitute/live-login-page.png`、`raw/local-substitute/live-authenticated-page.png`、`raw/local-substitute/health-response.json`、`raw/local-substitute/browser-requests.log`、`raw/local-substitute/service-requests.log`、`raw/local-substitute/screenshot-ocr.txt`、`raw/local-substitute/browser-stderr.txt` (empty; no browser error output)；均为未跟踪原始件。

本地批次完整命令/结果索引为 `raw/local-substitute/probe-summary.txt`、`raw/local-substitute/browser-result.json`、`raw/local-substitute/identity-results.json`、`raw/local-substitute/sqlite-readonly.txt`、`raw/local-substitute/log-readonly.txt`、`raw/local-substitute/service-db-association.txt`、`raw/local-substitute/service-requests.log`、`raw/local-substitute/browser-requests.log`、`raw/local-substitute/network.har`、`raw/local-substitute/network.json`、`raw/local-substitute/health-response.json`、两张截图及 OCR 输出。最终精确 verify `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check` exit 0；校验器输出 `T01 evidence check passed: raw evidence scanned; public index contains no detected sensitive data.`，`git diff --check` exit 0、无输出。T01 当前本地替代闭环 **PASS**；登记 MySQL / 远端身份实权仍为 **BLOCKED**。只有本地闭环结论可计入本 task，差异不抵扣远端验证。

## MALI-16 凭据扫描修复复验（2026-11-06）

- 修复提交 `f839cddb` 补充会话 `Cookie`、`Set-Cookie` 与 Basic `Authorization` 检测：扫描纯文本、HAR 的请求/响应头数组，以及结构化 `cookie`、`set-cookie`、`authorization` 字段。命中只返回类别，不输出字段值。
- 合成反例批次由 `python3 -c` 直接调用 `sensitive_categories`：文本 Cookie、Set-Cookie、Basic Authorization；HAR 请求 Cookie、响应 Set-Cookie、请求 Basic Authorization；结构化 Cookie、Set-Cookie、Authorization，共 9/9 命中预期敏感类别。健康请求控制样例无命中。命令输出 `synthetic credential cases blocked: 9/9; benign control clean; values not emitted`，退出码 0。
- 修复后精确 verify `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`：退出码 0；输出 `T01 evidence check passed: raw evidence scanned; public index contains no detected sensitive data.`；diff 检查无输出。该局部结果不改变登记 MySQL、远端身份实权仍为 BLOCKED 的边界。

## 当前接棒复验（2026-11-06 · T01-local-substitute-20261106-03）

- 基线复核：独立工作树分支 `agent/agent/mali-16-t01`，HEAD `40a4ec8b965d281f64b02402435fa5b26c423805`；`git merge-base --is-ancestor 75a1cc98519b517594636072074f5f8a5c4d6fe8 HEAD` 退出码 0。当前 TASK 的 T01 自动化字段为 true；任务块声明 `.specs/web-delivery-acceptance/evidence/01-env.md` 与 `scripts/acceptance/check_evidence.py`。此次裁决扩展的第三文件 `.gitignore` 已在 HEAD 中含有 T01～T11 `raw/`、`local-runtime/` 持久排除规则，本轮没有改它。
- 本批运行版本：工作区 `.venv` Python 3.10.12、FastAPI 0.162.0、SQLAlchemy 2.0.57、Uvicorn 0.54.0、PyMySQL 1.2.3；Node v22.23.1；Playwright 1.64.1、Chromium 156.0.8078.4；Tesseract 4.1.1。旧批次记录中的 Python 3.14 / FastAPI 0.139 等为历史版本，不代表本批。
- R1.8：已查阅 active `L-002`（隔离测试不能依赖偶然存在的已迁移库）与 `L-014`（SQLite 绿不等于 MySQL 绿）。差异：本轮依赖明确自建隔离文件库和真实应用启动，不复用隐式数据库；SQLite、五类本地身份只计等价闭环，不折算为 MySQL/schema 或远端角色通过。
- MySQL 初始化目录权限复验：项目内先建 `0700` 父目录 `.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-init-20261106/`，使用新子目录运行 `mysqld --no-defaults --initialize-insecure --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-init-20261106/data" --user="$(id -un)"`，退出码 1；stderr 摘要为 `OS errno 13 - Permission denied`，MySQL 8.0.46 无法在该项目自有目录创建 datadir。第一次将已创建的目录直接作为 datadir 时退出码 1，stderr 为 `OS errno 17 - File exists`；改用不存在的新子目录后仍遇 errno 13。没有 chown 系统账号、改 MySQL/AppArmor 配置或访问其他数据库。最小不可自决依赖是允许本地 mysqld 在项目路径创建数据目录的主机策略/获准数据目录；该依赖保持未验证，不影响下面 SQLite 替代闭环，但不作为现场 MySQL 通过。
- 环境补足：第一次 `./.venv/bin/python .../run_local_acceptance.py` 退出码 1，服务日志摘要 `No module named uvicorn`。在工作树 `.venv/` 执行 `./.venv/bin/python -m pip install -r backend/requirements.txt` 退出码 0（所有安装仅写本地虚拟环境）。依赖补齐后的首次运行发现本任务自有 `audit.jsonl` 为 `0400`，追加审计日志时报 `PermissionError: [Errno 13] Permission denied`；将该自有本地运行文件调为 `0600` 后复跑，退出码 0。批次结束后再次设为 `0400` 并验证只读打开成功、追加写被拒，探针 exit 0。没有读取日志内容或凭据。
- 本地替代真实探针：批次 `T01-local-substitute-20261106-03`；实际命令 `./.venv/bin/python .specs/web-delivery-acceptance/evidence/T01/local-runtime/run_local_acceptance.py` 退出码 0，输出 `local health and five browser logins passed; evidence files written under restricted raw/local-substitute` 与 `local OCR exit_code=0; service_access_entries=20`。脱敏原始索引 `raw/local-substitute/probe-summary.txt` 记录 health HTTP 200、身份登录 5/5；`browser-result.json` 记录 Playwright 1.64.1、Chromium 156.0.8078.4；`identity-results.json` 记录 guest/admin/owner/participant/operator 的本地合成响应与有效权限；`network.har`、`network.json`、`browser-requests.log`、`service-requests.log` 对应本批真实浏览器/API 请求；两张真实产品截图及 `screenshot-ocr.txt` 为截图和可读文本证据，OCR exit 0。没有读取或保存 cookie/口令/哈希到公开索引。
- 本地权限/归属等价探针：`raw/local-substitute/sqlite-readonly.txt` 记录自建 SQLite 文件只读连接 67 张表、写入探针拒绝（exit 0）；`service-db-association.txt` 记录本批服务 PID 仅关联自建 SQLite FD（不读 environ，exit 0）；`log-readonly.txt` 记录当前本地 UID 对自建审计文件只读成功、追加写拒绝（exit 0）。这些是本地替代范围证据；登记 MySQL/schema、远端五类身份实权及登记日志主体/授权范围仍分别**未验证**，不计现场通过。

## 当前门禁状态复核（2026-11-06）

- 本地替代闭环：**PASS**（仅限本地 FastAPI/SQLite、五类本地合成身份与自有日志的取证闭环）。
- T01 权威环境前置：**BLOCKED**；登记 MySQL/schema、远端五类身份实权、登记日志主体与授权范围均未验证。此前校验器曾允许本地替代成功覆盖非 PASS 登记探针，故此前 `T01` 整体验收退出码 0 不代表权威环境通过，也不得解除 T02 前置。
- 修正后的校验器分别输出上述两种状态；T01 总结果及依赖 T01 的 T02 仅在权威环境证据通过后返回成功。此处不修改 TASK 的范围或依赖。
- 原始证据位于受控 `raw/`，目录 `0700`、文件 `0600`；持久 `.gitignore` 覆盖所有任务嵌套 `raw/` 与 `local-runtime/`。公开工件仅引用脱敏索引，不含原始值；原始件保留期 30 天。

## 服务 datasource/schema 归属复核

- 按用户给出的 `127.0.0.1:3307` 使用 `mysql --no-defaults -h127.0.0.1 -P3307 -uroot -Nse 'SELECT VERSION(), @@datadir, CURRENT_USER(); SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = "agentflow";'` 只读复核，exit 0：MySQL `8.0.46-0ubuntu0.22.04.4`，datadir `/var/tmp/agentflow-mysql/data/`，认证主体 `root@localhost`，指定 `agentflow` schema 有 66 张表。未查询业务行、账号口令/哈希、其他 schema 或客户端配置；本机实例与 schema 结果属于本机替代环境证据，不覆盖登记地址 `192.168.36.129` 的权威环境结论。
- datasource 代码核对：`backend/database.py:6-14,44` 从进程 `DATABASE_URL` 选择 SQLAlchemy datasource/dialect；隔离合成身份批次脚本 `evidence/T01/local-runtime/run_local_acceptance.py:41` 显式将本次服务指向私有 SQLite 文件。故五类身份及权限表、登录/API/浏览器/日志闭环是已通过的本地 SQLite 替代证据；本次没有把本机现有 `agentflow` schema 写入或声称隔离应用服务已连接该 schema。
- 本地替代服务连接证据：`raw/local-substitute/service-db-association.txt`，批次 `T01-local-service-db-20261106-01`，命令仅检查本批自有 PID 的 FD 链接（no environ），`service_db_fd_count=2`，`database=own local SQLite file`。这是隔离服务到自建 SQLite 文件的关联；不是本机 MySQL `agentflow` schema 的服务关联。
- 五类本地合成身份的脱敏映射及实测权限复核读取 `raw/local-substitute/identity-results.json`，登录均为 HTTP 200：guest 无业务权限；admin 有 `audit:view`、`project:delete/read/write`、`user:manage`、`workflow:stop`；owner 有 `project:read/write`；participant 有 `project:read`；operator 有 `project:read`。身份由既有 `auth_api.py` 登录与 `/api/auth/me` 路径验证；没有读取现存凭据或他人数据。
- 新输入与限制：本机 MySQL 地址、归属目录、版本和 schema 表数已核实；项目隔离服务 datasource 本批明确为自建 SQLite。登记 MySQL 权威探针仍缺可关联的原始输出/逐批授权证据，且旧登记地址探针输出与批次索引不匹配；不将本机替代结果提升为远端登记环境通过。
- 本次 TASK 精确 verify `python3 scripts/acceptance/check_evidence.py --task T01` exit 1：报告 3 项 `probe_command_batch_exit_output_not_correlated`、1 项 `t01_authoritative_environment_prerequisite_unverified`；同时输出 `T01 local substitute: PASS`、`T01 authoritative prerequisite: BLOCKED`。stderr 无敏感值输出。失败集合对应上述未关联的登记探针原始证据及授权链；本机只读结果和已有本地身份结果未消除该缺口。精确链式命令中的 `git diff --check` 因前项非零未执行；随后独立 `git diff --check` exit 0，无输出。T01 未通过，W1/T02 仍锁定。

## 权威前置证据校验修订（2026-11-06）

- 权威结果不再从本公开索引里的 `**PASS**` 文本推断。校验器现分别要求 `registered_mysql_schema`、`remote_synthetic_roles`、`registered_log_authorization` 三个唯一探针；每项都必须在受控 `raw/probes.json` 声明非空批次、获批主体、获批范围、实际命令、退出码、状态、受控原始输出路径及独立授权记录路径。
- 每个原始输出必须在公开索引中逐文件列出，并同时精确包含 manifest 的批次、命令、主体、范围、状态和退出码；授权记录也必须逐文件列出，且包含同批次、主体、范围及 `approval_status=APPROVED`。路径必须指向受控 `raw/probes/` 下已扫描文件，重复声明同名权威探针、缺项、输出不对应、授权不匹配或状态非 `PASS` 均保持非零；T01 权威 `PASS` 仅由三项校验成功且退出码均为 0 后产生。本地替代闭环仍单独显示，不替代这三项。
- 当前受控 `raw/probes.json` 仍是旧批次记录：缺获批主体/范围、独立授权记录及登记日志探针原始输出，因此按新契约 T01/T02 继续 BLOCKED。此修订没有将旧记录补写成成功证据，也没有生成权威 PASS。
- 修订后实际复验：`python3 scripts/acceptance/check_evidence.py --task T01` exit 1，输出三项 `probe_command_batch_exit_output_not_correlated`、`t01_authoritative_environment_prerequisite_unverified`、`T01 local substitute: PASS`、`T01 authoritative prerequisite: BLOCKED`；`python3 scripts/acceptance/check_evidence.py --task T02` exit 1，输出 `required_prerequisite_T01_blocked`；`git diff --check` exit 0。前两项非零是现有权威原始证据不满足新契约的预期阻断，不能作为验收通过。

## T01 授权关联缺口复修（2026-11-06）

- 批准基线分支起点为 `60526451a7b34717b058d406dd4b0c76b56182eb`；实现前确认该 HEAD 是批准基线后代，已有历史提交为 `fc86e93f`、`e83ca5c9`、`60526451`，无后续提交。TASK 当前块声明的 `write_files` 实际为本文件与 `scripts/acceptance/check_evidence.py` 两项；`.gitignore` 已在 HEAD 有原始证据排除规则，本轮未改。
- 校验器拒绝 output/authorization 相同路径；授权主体/范围需匹配登记表固定边界，授权文件需与登记表来源的 SHA-256 一致。仅写 `approval_status=APPROVED` 的文本不能作为授权来源。当前环境没有逐批签名授权原件，故三项权威探针仍为 BLOCKED；此校验不将本地替代 PASS 提升为登记环境通过。
- 负例：同一路径兼作输出与授权 → 拒绝；主体为 attacker 且只含伪造 `approval_status=APPROVED`/范围 → 拒绝；校验子进程退出 0（两项负例均符合预期）。
- 本轮现场探针批次 `T01-live-recheck-20261106-03`：`python3 -c 'import socket; s=socket.create_connection(("192.168.36.129",3306),timeout=3); print("mysql_tcp=connected"); s.close()'` exit 1，stderr 摘要 `ConnectionRefusedError: [Errno 111] Connection refused`；只尝试登记地址 TCP 连接，未认证或读 schema。`python3 -c 'from pathlib import Path; p=Path("logs"); print(f"project_logs_dir_exists={p.is_dir()}")'` exit 0，输出 `project_logs_dir_exists=False`。匿名 `GET http://192.168.36.129:8000/api/auth/me` exit 0，HTTP 401；没有登录或发送身份凭据，因此五类远端身份均未验证。上述命令输出没有保存为 raw 原件，不冒充探针 PASS。
- 精确 verify `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`：校验器 exit 1，stdout 报 3 项 `probe_command_batch_exit_output_not_correlated`、`T01 local substitute: PASS`、`T01 authoritative prerequisite: BLOCKED`、`T01 evidence check blocked: 4 issue(s); values were not emitted.`；stderr 为空。链式 `git diff --check` 未执行；独立 `git diff --check` exit 0，无输出。故 T01 未完成，W1/T02 继续锁定。

## 默认裁决后的本机 MySQL 复验（2026-11-06）

本轮严格标记为**本地替代环境**。目标使用本机 `127.0.0.1:3307`，未把 LAN 地址作为唯一入口，也未触碰生产/线上服务或读取既有凭据。首轮试运行误用 `os.environ.copy()` 继承了执行器进程环境，违反 TASK 禁止读取进程环境的边界；该轮结果与文件已作废/覆盖，没有打印或持久化任何继承环境变量值，且未发起本机以外请求。批次 `T01-local-mysql-substitute-20261106-02` 使用显式环境白名单重跑，校验器只接受该批次。批准基线独立分支 HEAD `60526451a7b34717b058d406dd4b0c76b56182eb`；`git merge-base --is-ancestor 75a1cc98519b517594636072074f5f8a5c4d6fe8 HEAD` exit 0。当前 TASK 任务写集为本文件与 `scripts/acceptance/check_evidence.py`；仓库 `.gitignore` 已覆盖全部 T01～T11 的 `raw/` 与 `local-runtime/`，本轮未修改。

- 本地 schema：`agentflow_t01_local`，仅含本轮创建的应用迁移表与本轮合成数据。以 `mysql --no-defaults --protocol TCP -h 127.0.0.1 -P 3307 -u root` 建 schema/角色；服务角色 `acceptance_t01_service` 仅对该 schema 授权。服务账号 `t01svc_ruling_20261106` 为代码生成口令，验证完成后删除；五个合成用户的应用密码由 `secrets.token_urlsafe(32)` 生成、哈希由 `backend/passwords.py:hash_password` 生成，只写本机 MySQL 的自建 `app_users` 行，口令不落盘、不输出。
- 只读角色：`acceptance_t01_reader` 对自建 schema 仅获 `SELECT`。代码生成的临时用户读取自建 schema 元数据 exit 0；`CREATE TABLE forbidden_t01_write_probe` exit 1（拒绝写入）；临时用户验证后删除。角色保留在本机 MySQL，范围仅为本轮自建 schema。角色权限证据只适用于本地替代环境，不是登记 MySQL 的授权证明。
- 隔离服务：通过工作区 `.venv` 启动独立 FastAPI/Uvicorn 服务 `127.0.0.1:18738`，连接 `127.0.0.1:3307/agentflow_t01_local`；子进程环境由 `PATH`、任务私有 `HOME`、`PYTHONPATH`、新生成的 `DATABASE_URL`、`PROJECT_ROOT`、本机监听设置和关闭外部/定时功能的显式白名单构成，不继承执行器环境。迁移日志报告 38 个迁移已应用、表已就绪，健康 HTTP 200。随机服务口令不进入公开索引。服务执行完后已停止，服务账号已删除；自建 schema 与五个 T01 合成应用用户留在本机以便检查，不涉及他人记录。
- 真实认证路径：在隔离 MySQL 库写入五个代码生成合成用户，再对 `http://127.0.0.1:18738` 分别执行 `POST /api/auth/login` 与带本次会话 cookie 的 `GET /api/auth/me`。五类共 10 个请求均 HTTP 200；有效权限与既有本地合成角色映射一致。输出仅列身份标识、HTTP 状态、角色和权限，不含密码、cookie 或响应原文。浏览器截图/HAR 沿用同一 T01 本地替代闭环的 Chromium 浏览器批次（该浏览器批次使用独立 SQLite 服务）；本 MySQL 批次补齐真实 MySQL 方言下的应用迁移、身份表、登录、权限与健康接口，不声称浏览器绑定到 MySQL 服务。
- 受控原始输出：`raw/local-substitute/mysql-probe-summary.txt`、`raw/local-substitute/mysql-identity-results.json`。二者目录权限 0700、文件权限 0600，Git 忽略规则命中；扫描器按普通文本/JSON 检查，不输出命中值。服务日志保留在被忽略的 `local-runtime/mysql-app/server.log`，未作为公开附件。

脱敏探针结果：

```text
local_substitute_mysql_setup=PASS
local_substitute_mysql_schema=agentflow_t01_local
local_substitute_mysql_service_health=200
local_substitute_mysql_identity_logins=5/5
local_substitute_mysql_read_role_select=PASS
local_substitute_mysql_read_role_write_denied=PASS
synthetic_credentials_or_cookies_emitted=NO
```

限制：上述证据仅覆盖本机 MySQL 角色与隔离应用 API 认证。TASK 要求的登记环境授权、登记日志主体/范围、服务与登记 schema 关联、登记环境原始证据权限/保留清理仍未证明；不得因此把 AC-10～14 标记通过，也不得释放 W1/T02。登记环境相关缺项继续由权威探针 manifest 判为 BLOCKED。

## 本轮复验与限制（2026-11-06）

- 有效 MySQL 本地替代批次为 `T01-local-mysql-substitute-20261106-02`；显式白名单运行，独立 MySQL FastAPI 健康 HTTP 200、五身份登录/API 10/10 HTTP 200、MySQL 只读角色 SELECT 成功且 CREATE 被拒。对应原始输出为 `raw/local-substitute/mysql-probe-summary.txt` 与 `raw/local-substitute/mysql-identity-results.json`。首轮继承环境批次不采纳，账号已清理；第二轮测试账号验证后已删除，schema/角色与合成用户行仅留在本机自建 schema。
- 精确门禁命令 `python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check` 的校验器退出码 1。输出：三项 `probe_command_batch_exit_output_not_correlated`、一项 `t01_authoritative_environment_prerequisite_unverified`；同时 `T01 local substitute: PASS`、`T01 authoritative prerequisite: BLOCKED`。校验器扫描原件未输出敏感值。因第一段非零，链式后续步骤未运行；独立执行两个边界 `git check-ignore` 与 `git diff --check`，整体退出码 0、无输出。校验器还实际检查 T01～T11 × `raw/`/`local-runtime/` × 两层嵌套的 44 个忽略路径，未发现失败。
- 边界自查（R6.5）：TASK 当前块写集 2 项；`git diff --name-only HEAD` 仅列 `evidence/01-env.md` 与 `scripts/acceptance/check_evidence.py`，越界 0。`.venv/` 是已有未跟踪运行时目录，没有加入提交。
- AC/阶段裁定：本机替代 MySQL 的迁移、角色和认证路径有证据；登记环境 schema/身份/日志授权关联及原始探针授权对应关系仍缺证据。本轮未改 AC 或把替代环境写成登记环境通过，T01/W1 继续 BLOCKED，T02 不释放。
