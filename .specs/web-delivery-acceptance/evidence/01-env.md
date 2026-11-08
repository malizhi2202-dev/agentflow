# T01 · W0 当前执行检出隔离环境

- 批次：`T01-w0-dc56f309b8d5-20261109-05`；代码内容标识：`sha256:dc56f309b8d54163d21692a38383f0a9f24221877f1b45f4b5ce340365797657`。
- 执行 HEAD：`cd34650d992279c6444e8fa7b7d2f616cd2fa88d`。
- 授权来源：评论 `01a1b6d4-af3f-7162-af89-de9077307076`；原文 SHA-256：`07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m90_cd34650d`；MySQL 8.0.46。schema 为本任务新建。
- 本任务隔离 schema `wda_t01_m90_cd34650d`。
- W0 MySQL read probe: PASS；`T01/raw/mysql-read.txt` 使用专用只读主体读取当前 schema synthetic marker。
- W0 MySQL write denial: PASS；`T01/raw/mysql-write-denied.txt` 同主体 INSERT 被 1142 拒绝。
- same-SHA service startup: PASS；`T01/raw/service-health.txt` 记录当前 checkout API 的 HTTP 200。健康响应 `consistent=false` 原样保留。
- service attribution: `T01/raw/service-attribution.txt` 记录服务 PID/cwd/HEAD/schema，启动迁移账本 38 项。
- W0 local log read-only probe: PASS；`T01/local-runtime/audit.log` 为 0400，独立写入探针返回 PermissionError；权限结果见 `T01/local-runtime/permission-check.txt`。保留期限：NOT_VERIFIED；登记远端与 `./logs` 也为 NOT_VERIFIED。
- 独立原件清单：`T01/local-runtime/originals.manifest.json`，六件原件逐件记录相对路径、字节数、SHA-256。目录 0700，原件文件 0600（audit.log 0400）。
- W0 evidence checks: PASS；仅表示 W0 本地证据校验通过，不代表整体 AC 完成。W1a locked；T02 实时 I/B/C 批次为 0，T02 pending。
- 受限原件路径：`T01/raw/mysql-read.txt`、`T01/raw/mysql-write-denied.txt`、`T01/raw/service-health.txt`、`T01/raw/service-attribution.txt`、`T01/local-runtime/audit.log`、`T01/local-runtime/permission-check.txt`、`T01/local-runtime/originals.manifest.json`。
