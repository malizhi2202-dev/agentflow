# T01 · W0 当前执行检出隔离环境

- 批次：`T01-local-w0-20261108-259fefa`；执行 SHA：`259fefaabe1e6c8b2e39b1cc8bfebd57a8d49efb`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_20261108_259fefa`。
- 隔离 schema `wda_t01_m79_20261108_259fefa`。
- 本次连接：MySQL 8.0.46，主机 `ubntu`；只在新建 schema 创建合成 marker 与本任务主体。未读取或更改既存 schema；登记远端 `192.168.36.129` 与项目 `./logs` 为 **NOT_VERIFIED**。
- W0 MySQL read probe：PASS，`raw/mysql-read.txt`；`DATABASE()`、端口、当前只读主体及合成 marker 一致。
- W0 MySQL write denial：PASS，`raw/mysql-write-denied.txt`；MySQL error 1142 拒绝合成写入。
- same-SHA service startup: PASS，`raw/service-startup.log`；当前代码 SHA 启动于 `127.0.0.1:18079`，`/api/health` HTTP 200，响应 `consistent=true`；`raw/service-health.json`、`raw/service-health.txt`。完整私有启动日志：`local-runtime/mysql-log/full-startup.log`。服务 PID/cwd/SHA/数据库连接：`raw/service-attribution.txt`。runtime watcher 指向仅含任务私有空 `.specs` 的项目根。
- W0 local log read-only probe：PASS，`local-runtime/audit.log` 与 `local-runtime/permission-check.txt`；测试时临时设为 0400，读取成功、追加写入被拒；恢复保留文件为 0600。保留期限截至 `2026-11-21` 或 T11 完成（较早者）。
- 受限原件目录均为 0700，文件均为 0600；逐件清单 `local-runtime/originals.manifest.json`，含相对路径、字节数、SHA-256 与本轮授权来源。T01/T02-1/T02 原件和运行目录均由 `.gitignore` 忽略。
- 五类身份候选来源：已登记本地测试环境的合成 guest/admin/owner/participant/operator；W0阶段未创建/登录，随后W1a/T02-1已完成五身份登录与受控OpenAPI探针（见 `evidence/02-1-auth.md`）。W1a locked 标记仅说明W0采集范围不含身份登录。
- 旧 SHA 原件与静态索引未复用。本轮曾发现默认 runtime watcher 会读取工作树日志；已丢弃该次探针数据，重建自有 schema，并将有效运行的 `PROJECT_ROOT` 隔离到任务私有目录；成功批次只含本轮合成数据。

**W0 overall: PASS**；same-SHA service startup: PASS；W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；W0 local log read-only probe: PASS。

NOT_VERIFIED：登记远端 MySQL 与 `./logs`。W1a/T02-1 五身份登录及认证 OpenAPI 已通过，见 `evidence/02-1-auth.md`。
