# PROGRESS: T01 - 隔离验收环境和五类合成身份

- **Change ID**: `web-delivery-acceptance`
- **Task ID**: `T01`
- **暂停时间**: 2026-11-05
- **触发清窗的信号**: T01 验收条件未满足，按任务要求 BLOCKED

## 已完成的子步骤

- [x] 将 T01 写集同步为三项：`.gitignore`、`evidence/01-env.md`、`scripts/acceptance/check_evidence.py`。
- [x] 完成 MySQL 服务实例、backend 进程、TCP 连接与获批 `agentflow` schema 的非秘密只读关联。
- [x] 增加 T01～T11 两类目录、两种嵌套深度的 Git ignore 校验；检查所有已跟踪文件中无 `raw/`、`local-runtime/` 原始件。
- [x] 实跑 `GET /api/health`，HTTP 200。
- [ ] 五类合成身份/角色映射、专用只读 DB/日志权限、原始件扫描与保留清理证据；完成前不得释放 W1/T02。

## 当前正在做

实现和非秘密关联探针已落盘；任务仍 BLOCKED。`python3 scripts/acceptance/check_evidence.py --task T01` 退出 1，明确列出六项未满足门禁：服务/依赖版本、浏览器版本、身份映射、DB/日志最小只读权限、原始件扫描/受控存储、完整实时探针。检查器的忽略路径矩阵和已跟踪原始件检查均未报告问题。缺少获批只读身份、日志范围与原始证据，不能把结构检查结果当作现场验收通过。

## 已排除的方案

| # | 方案 | 排除理由 | 失败次数 |
|---|---|---|---:|
| X-1 | 读取 backend 进程环境或含凭据服务配置以取得 datasource | 明确禁读；已由 PID/socket/只读 MySQL PROCESSLIST 的 DB 列完成非秘密关联 | 1 |
| X-2 | 将 MySQL root 的只读 SELECT 当作最小只读权限证明 | 执行语句虽只读，root 权限本身过宽，不能证明权限边界 | 1 |
| X-3 | 以监听地址或 HTTP 200 单独认定隔离和 DB 权限通过 | 二者不证明身份、日志范围或最小权限 | 1 |

## LESSONS 检查（R1.8）

- 已查阅 L-001：该条提示同仓并发会覆盖改动；本轮只改 T01 写集内文件并保留 `.multica/`、`AGENTS.md` 未跟踪项，提交前将用显式文件清单。
- 已查阅 L-014：SQLite 不能代替权威 MySQL；本轮只对获批本机 MySQL 做只读识别，未以本地替代环境代替 MySQL 验收。
- 已查阅 L-011（同机数据库/服务实例核对）：以活动 unit、PID、socket 和 SQL PROCESSLIST 交叉关联，不依据文档或端口单点推断。

## 阶梯判定（R19）

- 忽略规则：停在 rung 4，使用 Git 原生 `.gitignore`/`git check-ignore`。
- 校验器：停在 rung 3，Python 标准库 `argparse`、`pathlib`、`subprocess`、`re`；无新增依赖。
- 未实现扩展账户/登录自动化：TASK 未声明独立认证 fixture 写集，且当前没有已核实的签发路径；不扩写其他模块。

## verify 输出

```text
$ python3 scripts/acceptance/check_evidence.py --task T01
BLOCKED: evidence gate incomplete: five synthetic identities and role mapping
BLOCKED: evidence gate incomplete: database/log read-only permissions
BLOCKED: evidence gate incomplete: raw-original scan and controlled storage
BLOCKED: evidence gate incomplete: service/runtime versions
BLOCKED: evidence gate incomplete: browser version
BLOCKED: evidence gate incomplete: required live probes
STATIC: ignore probes 44/44; tracked files 949; tracked originals 0
T01/TNN evidence gate: 6 blocking issue(s); no evidence values were printed
exit=1

$ git diff --check
exit=0

$ git check-ignore -v .specs/web-delivery-acceptance/T01/raw/sample/a.dat .specs/web-delivery-acceptance/T11/nested/local-runtime/deeper/a.dat
.gitignore:26:**/raw/    .specs/web-delivery-acceptance/T01/raw/sample/a.dat
.gitignore:27:**/local-runtime/    .specs/web-delivery-acceptance/T11/nested/local-runtime/deeper/a.dat
exit=0
```

校验器另对 T01～T11 × `raw/`/`local-runtime/` × 两种嵌套深度执行了 44 次 `git check-ignore` 检查，均通过；`git ls-files -z` 原始件检查未命中。上述结构检查不抵扣四项 T01 环境门禁。

## 越界检查（R6.5）

- T01 实现写集：3 项（`.gitignore`、`evidence/01-env.md`、`scripts/acceptance/check_evidence.py`）。
- 为落实本次明确的“同步三文件写集”指令，另同步 `.specs/web-delivery-acceptance/TASK.md` 中 T01 的 `<write_files>` 声明；此为计划范围记录，不属于三项实现产物。
- 实际改动另含本进度文件。`STATE.md` 由项目上下文声明 leader 独占，本轮未修改。
- 其他未跟踪 `.multica/`、`AGENTS.md` 保留，未纳入提交。

## 恢复指引

下一步先取得已登记测试范围内的五类合成身份非秘密映射、最小只读 DB/日志访问证明和受控原始件访问/保留方案；再重采 T01 权限与探针证据，补充受控原始件扫描记录，运行 `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`。若任一项仍缺失，保持 BLOCKED，W1/T02 锁定。不得读取进程环境、密钥或含凭据配置原文。
