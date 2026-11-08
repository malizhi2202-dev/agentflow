# T01 · W0 当前执行检出隔离环境

- 本轮状态：W0 在当前检出重新采集；服务/库均属本任务自建隔离环境。远端、`./logs`、保留期限：NOT_VERIFIED。
- 批次：`T01-w0-f0fed9720914-20261109-03`；代码内容标识：`sha256:f0fed97209141d6255167c9c3213548444f981c6cd64c22cc20eb8b921acde0d`。
- 执行 HEAD：`92f3084e51e8eb793fa0956f085f747317d4ec1a`。
- 授权来源：评论 `01a1b6d4-af3f-7162-af89-de9077307076`；原文 SHA-256：`07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m90_92f3084e`；MySQL 8.0.46。
- 本任务隔离 schema `wda_t01_m90_92f3084e`。
- W0 MySQL read probe: PASS；原件 `T01/raw/mysql-read.txt`，专用主体仅可 SELECT 本 schema 的 synthetic marker。
- W0 MySQL write denial: PASS；原件 `T01/raw/mysql-write-denied.txt`，同主体写入被错误码 1142 拒绝。
- same-SHA service startup: PASS；`T01/raw/service-health.txt` 记录 `127.0.0.1:18190` 的 HTTP 200 与健康正文；`service-attribution.txt` 绑定 PID、cwd、HEAD、schema 与活动 DB 会话。
- W0 local log read-only probe: PASS；`T01/local-runtime/audit.log` 可读且写入被拒；`permission-check.txt` 留存结果。保留期限：NOT_VERIFIED。
- 独立原件清单：`T01/local-runtime/originals.manifest.json`，逐件核对相对路径、字节数、SHA-256。目录 0700，原件文件 0600（只读日志 0440）。
- W0 evidence checks: PASS；仅表示 W0 本地证据校验通过。W1a locked，尚未复验；T02 实时 I/B/C 批次为 0，T02 pending。
- 受限原件路径：`T01/raw/mysql-read.txt`、`T01/raw/mysql-write-denied.txt`、`T01/raw/service-health.txt`、`T01/raw/service-attribution.txt`、`T01/local-runtime/audit.log`、`T01/local-runtime/permission-check.txt`。
