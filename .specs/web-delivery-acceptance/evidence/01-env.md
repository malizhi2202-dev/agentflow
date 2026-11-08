# T01 · W0 当前执行检出隔离环境

- 本轮状态：**BLOCKED**；锁定 HEAD：`ce98bab6d954ce62538ce38eadde3837069209e5`（父提交 `347bbcb7223d13c77a0c9ddfb039974ba8b0a784`）。批准任务源 `4e15a22ff10a0cca606d41541070133ed54b96fc` 为祖先。
- 授权来源：评论 `01a1b6be-099c-7354-8836-4bc57d2fb157`；原文 SHA-256 `dab06a2b67a9b72139a21e901d796d513bc8f6e578c5bfee0b56169ef72e90d0` 与校验器固定值一致。
- 官方 MySQL 最小发行包：8.0.46 x86_64，URL `https://cdn.mysql.com/Downloads/MySQL-8.0/mysql-8.0.46-linux-glibc2.17-x86_64-minimal.tar.xz`，61,608,108 bytes；SHA-256 `e2777d490fcaadc5a4be06db89b6935c78909bd9c3382af859ab284af0c950b0`。GPG 主密钥指纹 `BCA43417C3B485DD128EC6D4B7B3B788A8D3785C`；包签名 `gpg --verify` 显示 Good signature、退出 0（GPG 同时提示密钥已过期）。发行包和 keyring 位于被 ignore 的 T01 私有运行目录。
- 已用该包在独立本机端口 `127.0.0.1:13307` 初始化本任务私有 MySQL 8.0.46，创建本任务隔离 schema `wda_t01_m79_ce98bab6`、synthetic marker 与只读主体 `wda_t01_ro_ce98bab6`；只验证了 root 版本/端口及只读 SELECT 返回 `CURRENT_USER()=wda_t01_ro_ce98bab6@localhost`、`DATABASE()=wda_t01_m79_ce98bab6`、`marker=synthetic`。同 SHA API 健康探针、写拒绝探针、本地受限日志探针尚未完成。
- 私有原件和独立 manifest 未生成；`python3.14` venv 位于被 ignore 的 `.venv-t01` 并已安装 `backend/requirements.txt`。旧 SHA 原件未复用。
- 精确命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`：退出 **4**，缺 `T01/raw`、`T01/local-runtime` 必需证据目录、独立 manifest 和探针输出。登记远端及 `./logs` 均保持 **NOT_VERIFIED**；W1a locked，T02 批次为 0。
- 清理状态：仅通过本轮自建实例的 TCP `mysqladmin shutdown` 停止端口 13307 服务，退出 0；本轮没有启动当前 checkout 的 API 服务。当前实例数据、发行包、密钥环保留在忽略的 T01 私有路径，供恢复后继续。

## 2026-11-08 MALI-79 W0/T01 恢复探测

- 当前执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`；批准任务源 `4e15a22ff10a0cca606d41541070133ed54b96fc` 为祖先（`git merge-base --is-ancestor` 退出 0）。
- T01 私有 `raw`、`local-runtime` 目录及独立原件清单在当前 checkout 均缺失；本轮未找到可用的环境所有者预置只读主体登录配置。没有读取/输出凭据，也未用 `root` 或个人账号代替只读主体。
- 实际 verify：`python3.14 scripts/acceptance/check_evidence.py --task T01` 退出 **12**；报告受限目录不安全/缺失、独立 manifest 无效、当前 SHA 与本地 MySQL 绑定缺失、W0 标记及 required probe output 缺失。`git diff --check` 退出 **0**。只读连接尝试 `mysql -h 127.0.0.1 -P 3307 -Nse 'SELECT VERSION(), CURRENT_USER(), DATABASE(), @@hostname'` 退出 **1**，stderr：`ERROR 1045 (28000): Access denied for user 'malizhi'@'localhost' (using password: NO)`；因此当前无法证明 owner 预置主体可用或完成 MySQL 权限探针。
- ignore 核查：`git check-ignore -v .specs/web-delivery-acceptance/evidence/T01/raw .specs/web-delivery-acceptance/evidence/T01/local-runtime` 退出 **1**，两个目录当前均未被忽略规则覆盖；未创建或写入这些受限目录。
- 状态：**BLOCKED**，W0 未通过；未运行 W1a/T02-1，T02 live batches 仍为 0，登记远端与 `./logs` 仍 `NOT_VERIFIED`。默认建议：环境所有者在隔离渠道提供可用的只读主体连接方式并恢复/新建当前 SHA 的精确 ignore 规则；随后按 T01 重新采集原件、独立 manifest、同 SHA 服务和 MySQL/日志探针，再重跑 W0 verify。此前已做的可执行检查均未使用共享账号或旧 SHA 证据抵扣。
