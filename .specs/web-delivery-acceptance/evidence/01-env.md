# T01 — 隔离环境与证据记录

状态：**BLOCKED，未验收；W1/T02 保持锁定。** 本记录只陈述本工作树内可复核的事实，不将其他工作树/历史批次的结果当作本次证据。任务基线 `HEAD`：`9d12df41`（开始时）。

## 环境归属与探针

| 项目 | 归属/实际证据 | 结果 |
|---|---|---|
| 隔离服务 | 本轮没有启动独立 FastAPI 服务；既有本机服务所有权未确认，未探测或使用 | 未运行 |
| ISOLATED MYSQL | 当前 `backend/database.py` 默认连接项目 `platform.db`；本轮未创建并启动独立 MySQL/schema，也未连接现存服务 | 未运行；阻塞 |
| 认证 | 未创建本轮五类身份；未向任何现存服务发认证请求 | 未运行；阻塞 |
| 只读 DB/LOG 主体 | 未创建独立主体或授权；未访问共享库/日志 | 未建立；阻塞 |
| 实际健康/权限探针 | 未运行（没有可证明归属的服务/schema/身份） | `probe_exit=NOT_RUN`；`mysql_probe_exit=NOT_RUN`；`identity_probe_exit=NOT_RUN` |

本轮复核 HEAD 为 `d0efd95127017f24429192fab4a27ffa5c830253`。批准 TASK 源 `5ac0f8b6` 不是此 HEAD 的祖先；两版本 `.specs/web-delivery-acceptance/TASK.md` 有差异，`git diff 5ac0f8b6:.specs/web-delivery-acceptance/TASK.md HEAD:.specs/web-delivery-acceptance/TASK.md --stat` 报告 1 file changed, 49 insertions(+), 52 deletions(-)。当前 TASK 的 T01 仍为两文件写集和旧 verify，故本分支不能作为批准基线上的 T01 通过件。仓库 `.git/info/exclude` 的旧绝对路径规则不作为仓库级忽略交付证据。

## 原始件索引与访问控制

四类必需原始件均未在本轮采集。受控路径应为 `evidence/T01/raw/`，目录权限应为 `0700`、文件 `0600`；公开索引仅允许脱敏元数据。未采集意味着无原件可扫描，权限和脱敏均**未核验**。

| kind | 原始件相对路径 | 脱敏索引 | 扫描/权限 |
|---|---|---|---|
| har | 缺失 | 缺失 | 未扫描 |
| screenshot | 缺失 | 缺失 | OCR 不可据此声称完成 |
| response | 缺失 | 缺失 | 未扫描 |
| request-log | 缺失 | 缺失 | 未扫描 |

## 留存与清理

保留期限、授权范围、到期清理执行主体和清理记录均未建立；无原始件可清理。期限与清理核验：**未完成**，不得将计划期限写成实际留存证据。

## 校验器回归

`scripts/acceptance/check_evidence.py` 的凭据键检测覆盖未加引号及 JSON 双引号形式（例如 `password:` 与 `"password":`），并对 bearer token、邮箱形式数据检查。验证时只报告类别/位置，不输出匹配值。执行回归：以标准库 `re.search` 检查 `"password": "synthetic-sentinel"` 被匹配，且 `"password":` 不回显 sentinel；结果记录于本轮终端命令。

## 判定

T01 未通过。缺少可证明归属的隔离服务、独立 MySQL/schema、五类合成身份、只读 DB/日志主体、四类原始件、实际探针以及留存清理证据。不得释放 T02。

## 本轮复核（2026-11-06）

跨任务失败检查：已查阅 `.specs/LESSONS.md` 命中项 L-014（MySQL 与 SQLite 语义差异）。本轮未修改 schema、未执行迁移或数据库写入，因此不重试该条涉及的 schema 操作。

按批准源 `5ac0f8b6:TASK.md` 第 42 行完整命令原样执行：

```text
python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check
退出码：1
stdout：T01: BLOCKED (10 issue(s))；缺隔离服务、五类身份、只读 DB/日志主体、留存/清理、成功探针及受控 raw 目录。
stderr：空
```

因校验器首段退出 1，`&&` 链中两项 `git check-ignore` 和 `git diff --check` 未在该完整命令内执行。此轮没有连接共享服务/数据库、读取凭据或他人数据，也没有建立新的隔离服务；真实 MySQL、身份 UI 探针及原始件扫描仍未验证。TASK 基线与祖先关系须先按阶段主责的基线对齐流程解决；本文件不声称通过。
