# T01 · W0 当前执行检出隔离环境

- 批次：`T01-w0-dc56f309b8d5-20261109-06`；代码内容标识：`sha256:dc56f309b8d54163d21692a38383f0a9f24221877f1b45f4b5ce340365797657`。
- 执行 HEAD：`e6e642c2895b3806d0b49c31db61af19fd5c5d8c`。
- 授权来源：评论 `01a1b6d4-af3f-7162-af89-de9077307076`；原文 SHA-256：`07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m90_e6e642c2`；MySQL 8.0.46。本任务仅新建此 schema 和合成数据。
- 本任务隔离 schema `wda_t01_m90_e6e642c2`。
- W0 MySQL read probe: PASS；`T01/raw/mysql-read.txt` 使用新建只读主体成功读取 synthetic marker。
- W0 MySQL write denial: PASS；`T01/raw/mysql-write-denied.txt` 同主体写入由 MySQL 错误码 1142 拒绝。
- same-SHA service startup: PASS；当前 checkout API `http://127.0.0.1:18191/api/health` HTTP 200。健康响应 `consistent=false` 原样保留；其中一致性检查仍列有工件缺失，不将其表述为一致。
- service attribution: `T01/raw/service-attribution.txt` 记录 PID/cwd/HEAD/schema 和同批数据库会话。
- W0 local log read-only probe: PASS；`T01/local-runtime/audit.log` 为 0400，读取成功且追加写入返回 PermissionError；结果见 `T01/local-runtime/permission-check.txt`。保留期限：NOT_VERIFIED；登记远端与 `./logs` 也为 NOT_VERIFIED。
- 独立原件清单：`T01/local-runtime/originals.manifest.json`；逐件路径、字节数和 SHA-256。目录 0700，原件 0600（audit.log 0400）。
- W0 evidence checks: PASS；只表示 W0 本地证据检查通过，不表示整体 AC 完成。W1a locked；T02 实时 I/B/C 业务批次为 0，T02 pending。
- 受限原件路径：`T01/raw/mysql-read.txt`、`T01/raw/mysql-write-denied.txt`、`T01/raw/service-health.txt`、`T01/raw/service-health-body.json`、`T01/raw/service-attribution.txt`、`T01/local-runtime/audit.log`、`T01/local-runtime/permission-check.txt`、`T01/local-runtime/originals.manifest.json`。
