# T01 · W0 当前执行检出隔离环境

- 本轮状态：**BLOCKED**；锁定 HEAD：`ce98bab6d954ce62538ce38eadde3837069209e5`（父提交 `347bbcb7223d13c77a0c9ddfb039974ba8b0a784`）。批准任务源 `4e15a22ff10a0cca606d41541070133ed54b96fc` 为祖先。
- 授权来源：评论 `01a1b6be-099c-7354-8836-4bc57d2fb157`；原文 SHA-256 `dab06a2b67a9b72139a21e901d796d513bc8f6e578c5bfee0b56169ef72e90d0` 与校验器固定值一致。
- 官方 MySQL 最小发行包：8.0.46 x86_64，URL `https://cdn.mysql.com/Downloads/MySQL-8.0/mysql-8.0.46-linux-glibc2.17-x86_64-minimal.tar.xz`，61,608,108 bytes；SHA-256 `e2777d490fcaadc5a4be06db89b6935c78909bd9c3382af859ab284af0c950b0`。GPG 主密钥指纹 `BCA43417C3B485DD128EC6D4B7B3B788A8D3785C`；包签名 `gpg --verify` 显示 Good signature、退出 0（GPG 同时提示密钥已过期）。发行包和 keyring 位于被 ignore 的 T01 私有运行目录。
- 已用该包在独立本机端口 `127.0.0.1:13307` 初始化本任务私有 MySQL 8.0.46，创建本任务隔离 schema `wda_t01_m79_ce98bab6`、synthetic marker 与只读主体 `wda_t01_ro_ce98bab6`；只验证了 root 版本/端口及只读 SELECT 返回 `CURRENT_USER()=wda_t01_ro_ce98bab6@localhost`、`DATABASE()=wda_t01_m79_ce98bab6`、`marker=synthetic`。同 SHA API 健康探针、写拒绝探针、本地受限日志探针尚未完成。
- 私有原件和独立 manifest 未生成；`python3.14` venv 位于被 ignore 的 `.venv-t01` 并已安装 `backend/requirements.txt`。旧 SHA 原件未复用。
- 精确命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`：退出 **4**，缺 `T01/raw`、`T01/local-runtime` 必需证据目录、独立 manifest 和探针输出。登记远端及 `./logs` 均保持 **NOT_VERIFIED**；W1a locked，T02 批次为 0。
- 清理状态：仅通过本轮自建实例的 TCP `mysqladmin shutdown` 停止端口 13307 服务，退出 0；本轮没有启动当前 checkout 的 API 服务。当前实例数据、发行包、密钥环保留在忽略的 T01 私有路径，供恢复后继续。
