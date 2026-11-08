# T01 · W0 当前执行检出隔离环境

> 当前 MALI-88 执行 HEAD 为 `7525acaa0fb527c10bf937424e16bb418369948b`。下方记录绑定旧 HEAD `b74e48480349aeab80b9771a3bfb1c7bedad20b3`，只作历史记录；本 checkout 的 W0 原件、manifest 与服务探针缺失，不能用于当前 SHA。

- 批次：`T01-w0-954c6bf8-20261108-01`；执行 SHA：`b74e48480349aeab80b9771a3bfb1c7bedad20b3`。
- 代码内容标识：`954c6bf8706d914e5ca5baff8f122e1ad84f5f5dbf488c556c4a621c650ad30e`。
- 授权来源：Multica 用户评论 `01a1b6d4-af3f-7162-af89-de9077307076`；原文 SHA-256 `07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。范围仅为登记的本机 MySQL 测试实例 `127.0.0.1:3307` 上新建隔离 schema 与合成数据。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_7f3c7ede_20261108a`；隔离 schema `wda_t01_m79_7f3c7ede_20261108a`（本任务新建；只读主体 `wda_t01_ro_7f3c7ede` 仅有该 schema 的 SELECT 权限）。
- W0 MySQL read-only SELECT：PASS；当前身份及 DATABASE()/端口/合成 marker 见 `raw/mysql-read.txt`。
- W0 MySQL write denial：PASS；只读主体写入返回 MySQL 1142，见 `raw/mysql-write-denied.txt`。
- 同 SHA service startup：PASS；当前检出 API `/api/health` HTTP 200，进程 cwd/SHA 与 datasource schema/session 关联见 `raw/service-health.txt`、`raw/service-attribution.txt`。health 的 `consistent` 字段按原响应记录，不折算 AC。
- W0 local log read-only probe：PASS；本任务私有 `local-runtime/audit.log` 可读，写权限探针拒绝写入，见 `local-runtime/permission-check.txt`。
- 独立原件清单：`local-runtime/originals.manifest.json`；逐件相对路径、字节数、SHA-256：
- `local-runtime/audit.log` — 76 bytes, SHA-256 `0bc5d3f4664b1c38a64518dceb3bf13729a96edd2dd215378221e273603f7bed`.
- `local-runtime/permission-check.txt` — 70 bytes, SHA-256 `7d13e84929fc92fa3711672f08400a6646d46e37850eab9725651d7d40120de2`.
- `raw/mysql-read.txt` — 116 bytes, SHA-256 `cb9f9d3f75caf09da8abb69083abb2a77a81aaaf88ff9a338a55ff6b26bbf7d5`.
- `raw/mysql-write-denied.txt` — 84 bytes, SHA-256 `faf046ac1bfce4a357bb5005644b8b754df6e0ec32c434735aec541d6c4d1543`.
- `raw/service-attribution.txt` — 271 bytes, SHA-256 `5eba8378af293b9dce841a4164d01dbd95a3fe04b806954c03c6d63e381d95c0`.
- `raw/service-health.txt` — 3033 bytes, SHA-256 `9165475d1b81325fdb0d1baf400e0454b89aec987abf26aba5c63596bde92d08`.
- W0 evidence checks: PASS（仅 W0 原件、权限、脱敏和 ignore 检查）。
- W0 AC status: NOT_VERIFIED；五身份登录/OpenAPI 留给 W1a；远端、项目 `./logs` 与登记保留期限均 `NOT_VERIFIED`，保留时限核查日期 2026-11-21。T02 pending，W1a locked；B/C 操作未运行。
- 原件只在被 ignore 的任务私有目录；raw 与非资产 local-runtime 文件目录为 0700、文件为 0600。敏感项扫描由 checker 执行，原始材料不公开。
