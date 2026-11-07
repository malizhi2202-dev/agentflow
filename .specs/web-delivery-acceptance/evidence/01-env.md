# T01 · W0 隔离环境与五类合成身份候选来源

- 批次：`T01-local-w0-20261107`；执行 SHA：`1e8ab671ef148ee2cc24c580143f2691df03e4a8`。
- 环境：本机 `127.0.0.1:3307` 自建隔离 schema `wda_t01_m79_20261107_1e8a`；专用只读主体 SELECT 成功、INSERT 被 MySQL 1142 拒绝。服务账号仅获该 schema 权限，`/api/health` HTTP 200、活动服务 DB 会话 3 个且指向本 schema。临时账号已清理；仅保留本任务自有 schema 和 synthetic marker 供后续任务使用。
- 五类身份来源：本机隔离测试授权 guest/admin/owner/participant/operator；T01 只核来源，不创建或登录身份。
- 本地受限日志读成功、写拒绝；保留至 2026-11-21 或 T11 结束（较早者）。登记远端 `192.168.36.129` 与 `./logs` 仍为 **NOT_VERIFIED**；`consistent=false` 如实保留。
- 原件索引：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-health.json`、`raw/service-startup.log`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`、`local-runtime/originals.manifest.json`。
- W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；same-SHA service startup: PASS；W0 local log read-only probe: PASS。W0 overall: PASS（本地替代范围）。W1a locked until the T01 checker exits 0; W1a remains pending.
