# T01 · W0 当前执行检出隔离环境

- 当前状态：**W0 overall: PASS**；W1a locked at the W0 checkpoint, then passed on the same SHA; T02 保持 pending，T03～T11 锁定。
- 批次：`T01-local-w0-20261108-9c2ff355`；执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`。
- 隔离 MySQL：`127.0.0.1:13307`；schema：`wda_t01_m79_9c2ff355`。
- 本机 `127.0.0.1:13307` 隔离 schema `wda_t01_m79_9c2ff355`；本实例仅归本任务使用。3307 由另一实例占用，本轮未连接、读取或复用；本实例使用本任务签名核验的 MySQL 8.0.46 私有发行包和独立 data/socket/log/pid，`mysqld` 可执行文件路径、PID、端口与 schema 均指向 T01 私有运行目录。登记 MySQL、远端账号和 `./logs` 均 **NOT_VERIFIED**。
- 官方发行包：`mysql-8.0.46-linux-glibc2.17-x86_64-minimal.tar.xz`，来源 `https://cdn.mysql.com/Downloads/MySQL-8.0/mysql-8.0.46-linux-glibc2.17-x86_64-minimal.tar.xz`，61,608,108 bytes；发布主密钥指纹 `BCA43417C3B485DD128EC6D4B7B3B788A8D3785C`；官方 `.asc` 签名验证为 Good signature，gpg 退出 0（GPG 同时提示密钥已过期）；本地 SHA-256 `e2777d490fcaadc5a4be06db89b6935c78909bd9c3382af859ab284af0c950b0`，仅用于固定复核字节，不称为官方 SHA-256。
- 授权来源：评论 `01a1b6be-099c-7354-8836-4bc57d2fb157`；其原文 SHA-256 `dab06a2b67a9b72139a21e901d796d513bc8f6e578c5bfee0b56169ef72e90d0` 与 checker 固定值一致。当前实例选用 13307 是因授权评论中的 3307 已有其它实例占用，未读取其数据库或凭据。
- 同 SHA 服务：当前 checkout `backend/`，PID `1303355`，`cwd` 与 `git rev-parse HEAD` 已逐项核实；监听 `127.0.0.1:18307`。实际 `GET /api/health` HTTP 200，响应中的 `consistent=false` 原样保留；服务启动完成 38 个 MySQL 迁移，并在本任务 schema 中留下可关联的 app 主体会话。证据：`raw/service-health.txt`、`raw/service-attribution.txt`。
- MySQL 权限探针：专用读主体 `wda_t01_ro_9c2ff355@localhost` 在仅本任务 schema 上 SELECT 成功，`DATABASE()`、端口和 synthetic marker 均与本批匹配；同一主体 INSERT 被 MySQL 错误码 1142 拒绝。证据：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`。业务 app 主体仅获本任务 schema 权限。
- 本地运行日志：`local-runtime/audit.log` 在本任务受限目录内读取成功，临时设为只读后同主体追加写被拒；探针结束后恢复文件权限 0600。目录均为 `0700`，受限证据文件均为 `0600`；保留至 `2026-11-21` 或 T11 完成，以先到者为准。证据：`local-runtime/audit.log`、`local-runtime/permission-check.txt`。
- 五身份候选源与权限：W1a 批次 `T02-1-local-auth-20261108-175541` 已在同一 SHA 和本任务隔离 schema 上按批准 bootstrap 建立 admin/guest/owner/participant/operator 合成身份；本任务 app 数据库主体仅对本 schema 有授权。五身份真实 API 登录与 `/api/auth/me` 已通过，认证 OpenAPI 200/匿名 401；Playwright/Chromium 浏览器探针 **NOT_RUN**，本阶段只做 W1a HTTP 会话。
- Python：按用户要求使用 Python 3.14.0 建立 `.venv-t01` 并安装 `backend/requirements.txt`；本轮 pip 安装退出 0。历史依赖安装失败和 scrypt fallback 记录继续保留，不以本轮安装成功覆盖历史；W0 未执行密码登录，因此当前未重评 hash fallback。
- 私有原件独立清单：`local-runtime/originals.manifest.json`，6 件原件逐件绑定相对路径、字节数和 SHA-256；授权来源 ID/hash、批次、当前 SHA、隔离端口及 schema 均写入清单。官方运行资产仅保存在被 ignore 的 `local-runtime/mysql-dist/`、`mysql-data/`、`mysql-log/`、`keyring/`。
- 已扫描并索引：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`、`local-runtime/originals.manifest.json`。原件未加入 Git、未公开或附加。
- 精确 W0 verify：`python3.14 scripts/acceptance/check_evidence.py --task T01 && git diff --check`，退出 0。W1a/T02-1 独立精确 verify 的单测、五身份 API 登录、`/me`、认证/匿名 OpenAPI、ignore 与 `git diff --check` 均退出 0；详见 `evidence/02-1-auth.md`。登记环境仍为 **NOT_VERIFIED**。

W0 overall: PASS
same-SHA service startup: PASS
W0 MySQL read probe: PASS
W0 MySQL write denial: PASS
W0 local log read-only probe: PASS
