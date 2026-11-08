# T01 W0 当前执行检出隔离环境
本轮状态：W0 本地替代证据已准备；远端与 ./logs 未核。
- 批次：`T01-local-w0-20261108-9c2ff355`；执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_9c2ff355`。只新建本任务专属 schema、marker 和短期只读主体；未读其他 schema，未改共享账号/角色。
- 隔离 schema `wda_t01_m79_9c2ff355` 仅含本任务合成 marker 与本地 API 初始化生成的表。
授权来源评论：01a1b6be-099c-7354-8836-4bc57d2fb157；SHA-256：dab06a2b67a9b72139a21e901d796d513bc8f6e578c5bfee0b56169ef72e90d0。
私有原件：T01/raw/mysql-read.txt、T01/raw/mysql-write-denied.txt、T01/raw/service-health.txt、T01/raw/service-attribution.txt、T01/local-runtime/audit.log、T01/local-runtime/permission-check.txt；独立清单 T01/local-runtime/originals.manifest.json，逐件核路径/字节数/SHA-256。证据目录 0700，普通证据文件 0600；audit.log 的写拒绝探针观测模式为 0400，探针后恢复为 0600。清单：T01/local-runtime/originals.manifest.json。
MySQL 只读主体 SELECT 成功；同 schema INSERT 被拒，错误码 1142。
同 SHA API 127.0.0.1:18109/api/health 返回 HTTP 200；返回体保留 consistent=false 与缺失历史工件，不声称整体健康。
服务 cwd 为当前 checkout/backend，SHA 为9c2ff355b976b6855d50d6de644cad27f7d70339；本服务 PID 的已建立 TCP 会话连接至 127.0.0.1:3307。
受限日志可读且写入拒绝。保留期限至 2026-11-21，到期清理。远端及 ./logs 为 NOT_VERIFIED。
Python 3.14.0 venv 已建。requirements 离线安装除 argon2-cffi 外均由本机 Python 3.14 安装集满足；外网 DNS 不可用，应用使用 scrypt fallback。
Network/HAR、截图 OCR、五身份登录及 OpenAPI 本批 NOT_RUN，留给后续阶段。
same-SHA service startup: PASS
W0 MySQL read probe: PASS (T01/raw/mysql-read.txt)
W0 MySQL write denial: PASS (T01/raw/mysql-write-denied.txt)
W0 local log read-only probe: PASS (T01/local-runtime/audit.log; T01/local-runtime/permission-check.txt)
W1a locked; T02 batch count: 0

W0 overall: PASS
same-SHA service startup: PASS
W0 MySQL read probe: PASS
W0 MySQL write denial: PASS
W0 local log read-only probe: PASS
