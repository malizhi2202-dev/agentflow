# T01 · W0 当前执行检出隔离环境

- 历史批次：`T01-local-w0-20261107`；历史执行 SHA：`e3bdb7a677ca78c6785b2cb68053112a9a860898`。历史结果不能代表当前检出。
- 本轮在授权本机 `127.0.0.1:3307` 建立隔离 schema `wda_t01_m79_e3bd`，只写入本任务 synthetic marker；MySQL 专用只读主体 `SELECT` 成功，`INSERT` 被 MySQL 1142 拒绝。登记远端 `192.168.36.129` 及项目 `./logs` 本轮未验证，均为 **NOT_VERIFIED**。
- 从当前 checkout 的 `backend/` 以 Python 3.14 虚拟环境启动隔离 API（端口 18079）；健康端点返回 HTTP 200。启动进程 cwd、当前 SHA、服务数据库连接归属记录在受限原件；进程已停止。服务账号权限限于本任务 schema。
- 五类身份候选来源：登记授权的本机合成身份类别 guest/admin/owner/participant/operator；本轮仅记录来源，不创建/登录身份（留给 T02-1）。
- 本任务受限日志读探针及权限结果见 `local-runtime/audit.log`、`local-runtime/permission-check.txt`；保留至 2026-11-21 或 T11 完成（较早者）。
- Python：3.14.0；安装命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python -m pip install -r backend/requirements.txt`，退出码 0。依赖版本及 venv 私有路径记录在 `T01-SUMMARY.md`。
- 隔离原件（私有目录权限 0700，文件权限 0600）：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-health.json`、`raw/service-startup.log`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`。独立私有 manifest：`local-runtime/originals.manifest.json`，逐件记录相对路径、字节数和 SHA-256。
- 当前复核检出：`2e043e07d00de50e00b7af844628dde64a96aa3a`。本工作树缺少 T01 受限原件及独立 manifest；`127.0.0.1:3307` 的 MySQL 无凭据探测被拒绝，故未恢复或重采，未核权限/逐件 SHA-256/脱敏扫描。
- 当前逐项状态：W0 overall: PENDING；same-SHA service startup: PENDING；W0 MySQL read probe: PENDING；W0 MySQL write denial: PENDING；W0 local log read-only probe: PENDING。禁止将这些 pending 项写为 PASS；需在同一交付 SHA 完成重采、manifest 核对和 checker 退出 0 后再更新。
- 历史批次的 MySQL read probe、write denial、same-SHA service startup、local log read-only probe 曾记录 PASS；范围仅为本机隔离替代环境。登记环境仍 NOT_VERIFIED；`consistent=false` 未作为通过依据。当前 SHA 的 W0 复核未完成，W1a/T02-1 保持 pending。原执行轮 T02-1 命令通过记录不等同于同 SHA 干净检出验收通过。

## 2026-11-07 当前执行 SHA 复核（批次未启动）

- 执行 SHA：`2b2d5596fe6e5fd5abef968930065fbe0c84b32a`（分支 `agent/agent/mali-79`）；相对旧 SHA 的目录原件、日志和公开索引不充作本轮证据。
- 本轮当前状态：**W0 overall: PENDING**；same-SHA service startup、MySQL read/write probes、local log permission probe、独立 manifest、逐件完整性与敏感扫描均 **PENDING**。`T01/raw`、`T01/local-runtime` 本轮原件未产生；没有报告任何 PASS。登记远端与 `./logs` 仍 **NOT_VERIFIED**。
- 本机 3307 只观察到 listener；无凭据只读 ping 被拒绝，未核验或更改该既存实例，也未创建/验证隔离 schema。受限重采尚未开始。
- Python 3.14.0 任务私有 venv 创建与依赖安装退出 0；位置 `.specs/web-delivery-acceptance/.venv-t01`（被 ignore，目录私有）。
- W0 命令：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`；退出 **5**，脱敏完整输出：

```text
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime/originals.manifest.json: t01_independent_original_manifest_missing_or_invalid
BLOCKED .specs/web-delivery-acceptance/evidence/01-env.md: t01_w0_evidence_marker_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_required_probe_output_missing
```

- `git diff --check`：退出 **0**，无输出。W0 失败，按依赖顺序未运行 T02-1 verify；未开始 T02 实时分母采集。两门均待后续重采与验证，不允许用历史结果抵扣。

## 2026-11-07 AppArmor 裁决后的只读核验

- 当前工作树 HEAD `04160fdf1490b6cef53e716ff23f804f44d5d946`，指定 SHA `6ea7bb23334165287efd178f956291bab0630547` 是其祖先；当前 HEAD 与指定 SHA 不同。本轮未移动分支位置。
- `namei -l .specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-data`：在 `evidence/T01` 返回 `No such file or directory`。没有本轮私有 datadir 或受限原件。
- 主机审计 `/var/log/syslog:740608`、`:740681`：profile `/usr/sbin/mysqld` 对任务路径 `mysql-data/`、`mysql-data/instance/` 的 `open` 被拒；`:741588`：对任务路径 `mysql-data/` 的 `mkdir` 被拒（`denied_mask="c"`）。`/etc/apparmor.d/usr.sbin.mysqld:60-61` 只显式允许 `/var/lib/mysql/` 数据目录；`/etc/apparmor.d/local/usr.sbin.mysqld` 为空。没有修改权限或系统策略。
- 本机独立 MySQL 二进制/tarball只读搜索（任务私有树、`/home/malizhi` maxdepth 6、`/opt`、`/usr/local`）无命中。官方 MySQL Community Server 下载页只列 8.0.46 包的 MD5 与 GPG 签名，没有官方 SHA-256；按裁决要求未下载无法按官方 SHA-256 核验的包。未复制/改名 `/usr/sbin/mysqld`，未接触 3306/3307 或其它实例。
- **本轮结果：**独立官方发行包无法按当前校验条件取得；没有实例/数据/探针/manifest。W0 继续 PENDING，未运行后续 W1a/T02。下一步：协调方提供该官方包可核验的 SHA-256 来源/值或更新包校验裁决；之后才安装到被 ignore 的 T01 私有运行目录并重采。

## 2026-11-07 本轮本机隔离 MySQL 恢复尝试

- 执行分支：`agent/agent/mali-79`；指定 SHA `2b2d5596fe6e5fd5abef968930065fbe0c84b32a` 是当前 HEAD `55c498cb91df88f1e2a72eb9157a84614f075e82` 的祖先（祖先检查退出 0）。依 TASK 的最终 SHA 绑定要求，本轮不把旧 SHA 原件或结果当作当前 HEAD 证据。
- 忽略规则：`git check-ignore -v` 确认 T01 `raw/` 与 `local-runtime/` 均被 `.gitignore` 精确忽略。自有 T01 私有目录创建后权限为 0700；未写入任何 MySQL 原件或 manifest。
- 只读环境核验：`id` 显示当前用户 `malizhi`；`/usr/sbin/mysqld --version` 为 `8.0.46-0ubuntu0.22.04.4`。`ss -ltn '( sport = :3308 )'` 未显示 listener，退出 0；本轮没有连接 3306/3307。当前 shell confinement 查询为 `unconfined`，`aa-status --enabled` 退出 0；未修改任何系统/共享配置。
- 初始化尝试 1：`/usr/sbin/mysqld --no-defaults --initialize-insecure --basedir=/usr --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-data" --user=malizhi`，退出 1。为避免公开绝对路径，stderr 摘要为 MySQL 报 `OS errno 17 - File exists`，并判定 datadir unusable；该空目录由本轮预先创建。
- 初始化尝试 2：移除本轮创建的空 datadir 后，以同命令重试，退出 1。stderr 摘要为 `OS errno 13 - Permission denied`，随后 `designated data directory ... is unusable`。
- 初始化尝试 3：在确认空 datadir 不存在后去掉 `--user=malizhi`，其余参数相同，退出 1；仍为 `OS errno 13 - Permission denied`，随后 datadir unusable。当前 shell 对同一私有父目录的写探针成功，MySQL 进程/存储访问的具体拒绝层尚未确认；未尝试提权或绕过系统限制。
- 3308 已在启动前重新核为可用，但初始化失败，因此没有启动实例、schema、合成账号或数据。未生成服务、MySQL 权限、日志探针、manifest；不得将任何 W0 项记为 PASS。
- 当前 W0/W1a/T02 状态仍 PENDING。下一步需由协调方提供符合隔离规则且 mysqld 可访问的任务私有 datadir 执行路径，或由环境维护方解除该执行环境对私有 datadir 的拒绝；收到可用路径后再从最终 SHA 重采并验证。登记远端和 `./logs` 仍 **NOT_VERIFIED**。
