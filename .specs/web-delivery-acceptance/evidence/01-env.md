# T01 环境入口与阻塞记录

## 当前探针

- 获授权入口线索：MySQL `192.168.36.129:3307`，用户标识 `root`（不记录密码或读取客户端默认配置）。授权来自 MALI-16 2026-11-06 用户评论；仅作该环境只读验证。
- `python3` TCP connect probe to `192.168.36.129:3307`：退出码 1，`ConnectionRefusedError`。
- `mysql --no-defaults --connect-timeout=3 -h 192.168.36.129 -P 3307 -u root --batch --skip-column-names -e 'SELECT VERSION(), @@port'`：退出码 1；stderr `ERROR 2003 (HY000): Can't connect to MySQL server on '192.168.36.129:3307' (111)`。未读取 schema 或业务数据。
- 已按本轮指示创建 `./logs`；当前未启动应用，因此没有业务日志可收集。
- TASK 精确校验 `python3 scripts/acceptance/check_evidence.py --task T01`：退出码 1，stdout `T01: BLOCKED (16 issue(s))`。缺少环境归属、身份、权限、关联、留存、实时成功探针、受控原始证据和逐类扫描索引等要求，详见校验器诊断；不能进入 W1/T02。
- 独立忽略探针：T01 `raw/` 与 T11 `local-runtime/` 的 `git check-ignore -q` 均退出 0；`git ls-files` 未发现已跟踪 raw/local-runtime 文件；`git diff --check` 退出 0。
- TASK 完整 verify `python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check`：退出码 1；首个校验器报告 `T01: BLOCKED (16 issue(s))`，后续链式命令因 `&&` 未执行。各独立忽略探针和 `git diff --check` 已另行确认退出 0。

## 尚缺证据

仍需在获批环境中取得隔离服务和 MySQL/schema 的非秘密归属关联、五类合成身份与权限探针、只读 DB/日志主体和范围、原始证据受控路径与留存/清理记录，以及 Network/HAR、截图 OCR、响应和逐请求日志的可扫描样本与脱敏索引。没有执行成功项不计为通过。

用户已说明其他依赖可本地自建替代并以本地测试作为验收依据；本轮 MySQL 目标拒绝连接，且尚无等价隔离 MySQL 实例或身份/服务路径可证明，因此 T01 仍阻塞。不得读取凭据、其他 schema/数据或修改数据库/系统配置。
