# T01 · W0 当前执行检出隔离环境

- 本轮状态：W0 私有原件与隔离探针已重采；远端与共享日志条件仍未核验。
- 批次：`T01-w0-f0fed9720914-20261109-02`；代码内容标识：`sha256:f0fed97209141d6255167c9c3213548444f981c6cd64c22cc20eb8b921acde0d`。
- 执行 HEAD（私有清单绑定）：`ff4318b549ce22f60e9e36dc7cd765582168afa2`；本轮验收实现提交已固定。
- 授权来源：评论 `01a1b6d4-af3f-7162-af89-de9077307076`；原文 SHA-256：`07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m90_ff4318b5`；版本：`8.0.46-0ubuntu0.22.04.4`。
- 本任务隔离 schema `wda_t01_m90_ff4318b5`。
- W0 MySQL read probe: PASS；原件：`raw/mysql-read.txt`；专用主体仅有本 schema 的 SELECT 权限，读取返回 marker=synthetic。
- W0 MySQL write denial: PASS；原件：`raw/mysql-write-denied.txt`；同一主体 INSERT 由 MySQL 错误码 1142 拒绝。
- same-SHA service startup: PASS；原件：`raw/service-health.txt`；同 SHA `/api/health` HTTP 200，body 中 `consistent=true`。此项仅记录本机健康响应，不代表 AC-10～14 全部完成。
- 同 SHA 服务归属：`raw/service-attribution.txt`；PID、cwd、HEAD 与本任务 schema 的 MySQL 会话均可核。
- W0 local log read-only probe: PASS；`local-runtime/audit.log` 可读、不可写，`local-runtime/permission-check.txt` 记录探针；保留期限：NOT_VERIFIED。
- 独立私有原件清单：`local-runtime/originals.manifest.json`；列明每件相对路径、字节数、SHA-256。目录权限 0700，证据文件 0600。
- W0 evidence checks: PASS；此结果仅表示 W0 原件与探针一致，不折算未核验 AC。
- W1a locked；T02 实时批次仍为 0，T02 保持 pending。登记远端与 `./logs`：NOT_VERIFIED；保留期限：NOT_VERIFIED。
