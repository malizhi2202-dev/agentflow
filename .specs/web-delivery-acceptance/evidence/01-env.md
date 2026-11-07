# T01 · W0 隔离环境与权限实测

- **批次**：`T01-local-w0-20261107`
- **任务源**：`1016f42e` 的 `.specs/web-delivery-acceptance/TASK.md`；执行 checkout HEAD：`b75cb40f38e80f764f94e122508959b962e9047a`。
- **W0 当前结果**：本地隔离 MySQL 读成功/写拒绝、同一 checkout 服务启动与 HTTP 响应、服务进程与 MySQL schema 会话归属、受限日志权限探针均已实测。登记远端 `192.168.36.129` 与 `./logs` 入口仍为 **NOT_VERIFIED**。五类身份只核候选来源与授权，本任务没有创建或登录身份。W1a locked until the T01 checker exits 0; this run exited 0. 本次未派发 W1a。
- **依赖版本**：Python 3.12；FastAPI 0.139.0；SQLAlchemy 2.0.51；Uvicorn 0.49.0；PyMySQL 1.2.0；Playwright 未安装（T01 不运行浏览器）。
- **五类合成身份来源与权限**：`test-environments` 登记授权允许在本机隔离测试范围创建 guest/admin/owner/participant/operator；来源为仓库内登记表。T01 仅确认来源，不创建身份；创建/登录留给 T02-1。

## 隔离 MySQL 与只读权限

只使用新建 schema `wda_t01_20261107_r2`（`127.0.0.1:3307`），不访问其他 schema。为服务和只读探针分别临时建立仅对此 schema 有权限的本机账号；探针后删除两个临时账号及内存口令，保留自有 schema 和合成 marker 供后续检查。服务启动期间按 MySQL PROCESSLIST 观察到 3 条服务账号到该 schema 的会话。

```text
命令：Python PyMySQL 连接 127.0.0.1:3307，SELECT CURRENT_USER(), DATABASE(), @@port 和自有 probe_marker；再对 marker 执行 INSERT。
读取退出码：0；身份：wda_t01_ro_20261107r2@127.0.0.1；库：wda_t01_20261107_r2；端口：3307；结果：synthetic。
写入退出码：1（预期拒绝）；MySQL 错误码：1142，INSERT 权限拒绝。
账号清理命令退出码：0；未改共享账号/角色。原始脱敏输出：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`。
```

## 同 SHA 服务健康与数据库归属

从执行 checkout 的 `backend/` 目录命令：`python3 -m uvicorn main:app --host 127.0.0.1 --port 18107 --log-level warning`（cwd=`backend`），以该 checkout 自己的 Uvicorn 启动服务，监听 `127.0.0.1:18107`，连接上文自有 MySQL schema。启动后请求 `GET /api/health`：HTTP 200、退出码 0，实际响应体为：

```json
{"consistent":false,"issues":[{"change_id":"v22-ui-align","detail":"4 done tasks but 0 SUMMARY files (total: 4)","type":"missing_summary"},{"change_id":"v22-ui-align","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v22-agent-runtime-model","detail":"4 done tasks but 0 SUMMARY files (total: 4)","type":"missing_summary"},{"change_id":"v22-agent-runtime-model","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v23-multica-import","detail":"5 done tasks but 0 SUMMARY files (total: 5)","type":"missing_summary"},{"change_id":"v23-multica-import","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v22-nav-groups","detail":"4 done tasks but 0 SUMMARY files (total: 7)","type":"missing_summary"},{"change_id":"v22-nav-groups","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"ui-parity","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-release","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-squad-authz","detail":"前端项目缺少 UI-DESIGN.md","type":"missing_ui_design"},{"change_id":"v21-completion","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-e2e-mysql","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave0","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v24-doc-refresh","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v25-r25-clearance","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v26-agent-ui","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"identity-hardening","detail":"前端项目缺少 UI-DESIGN.md","type":"missing_ui_design"},{"change_id":"v20-ui-collab","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-ui-polish","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave1","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave2","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave3","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave4","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave5","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave6","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"},{"change_id":"v20-wave7","detail":"有 CHANGE.md 但缺少 REQUIREMENT.md","type":"missing_requirement"}]}
```

该响应的 `consistent=false` 反映仓库 specs 扫描发现的既有文档一致性告警；HTTP 服务与端点实际返回正常，但此字段原样保留，不标称一致性为 true。独立 `GET /api/ping` 未作为本批验收门替代 `/api/health`。

原始脱敏证据：`raw/service-health.txt`、`raw/service-health.json`、`raw/service-startup.log`、`raw/service-attribution.txt`。执行进程 PID 为 `434982`；cwd 为 checkout 的 `backend`；SHA 为 `b75cb40f38e80f764f94e122508959b962e9047a`。执行期间 MySQL PROCESSLIST 报告服务专属账号在目标 schema 上有 3 个活动/池连接，`ss -tnp` 与该服务 PID 对应 3 行；账号清理完成。未读取或记录进程环境中的数据库口令。

## 受限日志、保留与登记环境缺口

本任务自建 `local-runtime/audit.log`，先以 `0400` 检查可读且不可写（结果 true/false，退出码 0），随后恢复 `0600` 供受限原件访问。原始证据目录 `0700`、原始文件 `0600`。本地自建日志最迟保留至 **2026-11-21** 或 T11 结束清理时（以较早者为准），之后删除原件，仅保留本脱敏索引。项目 `./logs` 登记入口未核，远端 `192.168.36.129` 未连接，均为 **NOT_VERIFIED**，不以本地替代冒称登记环境通过。

## Ignore 与敏感扫描

`.gitignore` 当前已有 T01、T02-1、T02 的 `raw/` 与 `local-runtime/` 精确目录规则。对以上五种目录路径下的多级嵌套探针执行 `git check-ignore -q` 均命中（命令退出码 0）；没有要求 T03-T11 的运行目录作为 W0 前置。Checker 会逐件扫描 T01 raw/local-runtime 中本任务实际产生的文本、JSON 和日志，不将后续未产生的 HAR、截图或业务响应计为已扫描。

受限原始文件索引：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-health.json`、`raw/service-startup.log`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`。敏感内容不进入此公开索引；临时凭据未写入文件。

**实测项目判定**：W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；same-SHA service startup: PASS（HTTP 200，实际 body 已索引）；W0 local log read-only probe: PASS。W0 overall: PASS（仅本机替代范围）；登记环境与 `./logs` 仍为 NOT_VERIFIED。**


## W0 重新采集（接棒缺失原件后的恢复）

- 批次：`T01-local-w0-20261107`；受限原件在上一执行工作树消失后重新采集，本节更新为当前唯一可复跑批次。
- 本机隔离 schema：`wda_t01_20261107_r2`（`127.0.0.1:3307`）。本任务建立的只读账号执行 SELECT 退出 0，INSERT 被 MySQL 1142 拒绝；本任务临时服务账号仅获该 schema 权限，验证后删除；自有 schema 留给后续验收任务。
- 同一 checkout `282b2fda` 使用 pyenv Python 3.14.0 启动本机服务，`GET /api/health` HTTP 200、命令退出 0；服务进程保有该隔离 schema 的 SQLAlchemy 会话。响应体原样位于 `raw/service-health.txt` 与 `raw/service-health.json`，既有 `consistent=false` 未更改。
- 本地受限日志读成功、写拒绝；`./logs` 与远端 `192.168.36.129` 仍为 `NOT_VERIFIED`。五类身份仅在随后 T02-1 创建及登录。受限文件为目录 0700、文件 0600，清理期限 2026-11-21 或 T11 结束（较早者）。
- 复验：`python3 scripts/acceptance/check_evidence.py --task T01` → `T01 W0 evidence check passed: only W0 evidence was evaluated.`（exit 0）；`git diff --check`（exit 0）；五个受限 ignore 探针均命中（exit 0）。


## MALI-67 W0 当前检出重采及原件独立清单（2026-11-07）

- 受控原件来源不可从本执行检出恢复，按已登记的本机替代范围重新采集；所有操作仅用 `127.0.0.1:3307` 的本任务隔离 schema `wda_t01_20261107_r2` 与本任务私有目录。登记远端和 `./logs` 仍为 `NOT_VERIFIED`。
- MySQL 8.0.46：专用只读主体 SELECT 返回本 schema 的 `synthetic` marker，写探针被 1142 拒绝；临时只读和服务主体均已清理，不改共享账号/角色。真实服务从当前 checkout 的 `backend` cwd 启动，`GET /api/health` 为 HTTP 200；响应中的 `consistent=false` 保留原样。服务 SQLAlchemy 会话实测指向本 schema/3307。
- 本地私有日志以 0400 实测可读且写入拒绝；原件目录 0700、原件文件 0600，计划保留至 2026-11-21 或 T11 完成（较早者）。
- 独立受控清单：`local-runtime/originals.manifest.json`。校验器对 `raw/` 和 `local-runtime/` 原件逐件核相对路径、字节数、SHA-256，并校验登记授权源哈希；清单/授权缺失、缺件、多件或任一差异均非零。
- 本轮原件索引：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/service-health.txt`、`raw/service-health.json`、`raw/service-attribution.txt`、`raw/service-startup.log`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`；原始件未入 Git、未作为公开附件。
- 当前执行 checkout 与服务 SHA：`c71dc92f7d17b38886683dfa030206ce611db1e7`。W0 精确 verify：`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`；实际输出 `T01 W0 local MySQL and service evidence: PASS`、`T01 W0 evidence check passed: only W0 evidence was evaluated.`，命令退出 0。

- 失败路径实测：缺清单、缺原件、多原件、路径不符、字节数不符、SHA-256 不符、授权缺失及清单重复项均由 `--task T01` 非零拒绝（每项 checker 退出码非零）；恢复后精确 verify 退出 0。

## MALI-77 本轮 W0 原件重采（2026-11-07）

- 受限原件在当前检出重新生成；MySQL 仅操作本任务隔离 schema `wda_t01_20261107_r2`。新建只读探针身份仅获该 schema 的 SELECT 权限，marker 读取为 `synthetic`；INSERT 被 MySQL 1142 拒绝，临时身份随后删除，未保存口令。
- 当前 checkout/service SHA：`a63599951e7bf6ebb9f28f48d2965fa09a468578`。同 SHA FastAPI 从本 checkout 的 `backend/` 启动于 `127.0.0.1:18107`，`GET /api/health` HTTP 200，响应与进程启动摘要存放在 T01 私有原件。当前报告中的 `consistent=false` 告警保持原样，不表示健康一致。
- 本机 audit 文件以 0400 做写入拒绝探针（只读、不可写），完成后恢复 0600；所有受限目录 0700、原件 0600。独立原件清单位于 `local-runtime/originals.manifest.json`，逐件记录字节数与 SHA-256。
- 本轮精确 verify：`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`，退出码 0；输出 `T01 W0 local MySQL and service evidence: PASS`、`T01 W0 evidence check passed: only W0 evidence was evaluated.`。远端登记环境及 `./logs` 仍为 `NOT_VERIFIED`；五身份实采由 T02-1 报告单独记录。
