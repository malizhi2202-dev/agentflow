# T01 · W0 当前执行检出隔离环境

- 批次：`T01-w0-ebfcff0c88ae-20261108-01`；代码内容标识：`sha256:ebfcff0c88ae53051fd45f79e01b6e14f3a8a973f51d42a345aec0d6177a0357`。
- 执行 SHA：`d69ae4cfe9cb5d58f1afa3431356f3b2cac7d466`。
- 授权来源：评论 `01a1b6d4-af3f-7162-af89-de9077307076`；原文 SHA-256：`07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。范围仅为登记的本机 MySQL 测试实例 `127.0.0.1:3307` 上新建隔离 schema 与合成数据。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m88_d69ae4cf_20261108`；隔离 schema `wda_t01_m88_d69ae4cf_20261108`（本任务新建；专用只读主体仅有该 schema 的 SELECT 权限）。
- W0 MySQL read probe: PASS；实际 CURRENT_USER()/DATABASE()/端口/合成 marker 见 `T01/raw/mysql-read.txt`。
- W0 MySQL write denial: PASS；只读主体写入返回 MySQL 1142，见 `T01/raw/mysql-write-denied.txt`。
- same-SHA service startup: PASS；本 checkout API `/api/health` HTTP 200，health 原文及 `consistent=false` 见 `T01/raw/service-health.txt`。
- W0 local log read-only probe: PASS；本任务私有日志可读且不可写，见 `T01/local-runtime/audit.log`、`T01/local-runtime/permission-check.txt`。
- 同 SHA 服务归属及 DB session：见 `T01/raw/service-attribution.txt`；cwd、HEAD 与当前 schema session 已对应核实，不读取 environ 或凭据。
- 独立原件清单：`T01/local-runtime/originals.manifest.json`；逐件相对路径、字节数、SHA-256 清单共 6 件。
- W0 evidence checks: PASS（仅 W0 原件、权限、脱敏和 ignore 检查）。
- W0 AC status: NOT_VERIFIED；W1a locked；远端、项目 `./logs` 与登记保留期限均 `NOT_VERIFIED`，保留时限核查日期 2026-11-21。T02 pending；B/C 操作未运行。
- 原件仅在被 ignore 的任务私有目录；raw 与非资产 local-runtime 文件为 0700 目录、0600 文件。原始证据仅限本地受控复验，不公开。
