# SUMMARY: T02 - 重取实时 I/B/C 分母并冻结唯一归属

## 2026-11-09 当前 checkout 复验（未通过，T02 pending）

- 当前分支 `agent/agent/mali-79-ec6135e6b9f9`，HEAD `7f3c7edeffeabeba3e38955da4e7c42fe4e905ac`；`95beed4c`、批准任务源 `c3321d67`、基线 `9eba4c2e` 均为祖先，三次 `git merge-base --is-ancestor` 均退出 0。
- 按已授权要求以 Python 3.14.6 建立 ignored `.specs/web-delivery-acceptance/.venv-t01` 并安装 `backend/requirements.txt`，安装退出 0。版本核验退出 0。
- R1.8：已查阅 L-002，本次只用当前 checkout 的自包含 unittest 与正式 verify，不依赖环境里碰巧存在的迁移库；当前 T02 checker 单测仍错误依赖 T01 工作树原件，实测在原件缺失时 12/16 报 `T01 current W0 index is missing or ambiguous`，需在后续获准修复时改为显式 fixture。已查阅 L-014，本次不以 SQLite、共享 MySQL 或旧 SHA 证据替代隔离 MySQL 实测；未做 schema 变更。
- 当前检出没有 ignored `evidence/T01/{raw,local-runtime}`、`evidence/T02-1/raw` 或 `evidence/T02/raw`，也没有 T01 独立 manifest。未找到可在当前 checkout 逐件复核的受控 handoff；不从旧摘要、公开索引或其它 checkout 恢复为“已验证”原件。历史公开 T02 索引明确说明浏览器探针未登录身份、未测 B/C 可达分母，真实 I/B/C 持久批次仍为 0。

### 本轮真实 verify

```text
$ test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6"
exit 0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01
exit 12
stderr 摘要：空；stdout 列出 T01 私有目录、独立 manifest、当前批次/MySQL 绑定、W0 evidence marker 与必需探针原件缺失。

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'
12 tests, OK; exit 0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify
exit 1; stderr: RuntimeError: T01 batch index is missing, ambiguous, or from a different checkout.

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py'
4 tests, OK; exit 0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'
16 tests, FAILED (12 errors); common stderr: ValueError: T01 current W0 index is missing or ambiguous.

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/collect_t02.py --verify
exit 1; stderr: T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T02
exit 1; output: missing T02 raw directory, Network/HAR, screenshots, responses and request logs.

$ git diff --check
exit 0
```

The T02 collector/checker verify chain remains nonzero. No live I/B/C batch, same-SHA API/browser probe or authorized T01-to-T02-1 handoff was created in this run. No tracked implementation files or task status were changed; T02 remains pending and T03–T11 remain locked. Next action: owner fixes the missing protected handoff / fixed-worktree collection contract; then one executor must establish a current-SHA W0→W1a chain and persist the first real batch (≤5 IDs) before splitting later work. Do not repeat the empty W0 cycle or count navigation probes as B/C.

- **Change ID**: web-delivery-acceptance
- **Task ID**: T02
- **完成时间**: 2026-11-07 20:58 Asia/Shanghai
- **AI 角色**: Dev

---

## 做了什么（一段话）

恢复 MALI-79 执行上下文并核对批准任务源、当前执行 SHA、TASK 依赖与六文件写集。重跑当前 checkout 的 W0 前置及 T02 精确 verify 链。T02 collector 单测 4/4 通过；但当前 checkout 缺少 T01 私有原件目录和独立清单，W0 checker 退出 4，T02 checker 测试 13 项中 12 项因此报 `FileNotFoundError`。T02 实时批次与 Network/HAR、截图、响应、逐请求日志均不存在，采集器和 T02 checker 均阻塞。没有伪造原件、使用旧 SHA 证据抵扣，亦未启动 T02 采集；T02 保持 pending，T03～T11 继续锁定。

## 改动文件

| 文件 | 性质 | 说明 |
|---|---|---|
| `.specs/web-delivery-acceptance/T02-SUMMARY.md` | 新增 | 记录本轮执行、验证结果、证据缺口与续跑条件 |

## verify 输出（必填）

```text
$ git rev-parse HEAD
7fb2f1b798ef372074e66dd5c481d29e37fe38d1

$ git merge-base --is-ancestor 95beed4c HEAD; echo status95:$?
status95:0
$ git merge-base --is-ancestor c3321d67 HEAD; echo statusc:$?
statusc:0
$ git merge-base --is-ancestor 9eba4c2e HEAD; echo status9:$?
status9:0

$ python3 scripts/acceptance/check_evidence.py --task T01
exit=4
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime/originals.manifest.json: t01_independent_original_manifest_missing_or_invalid
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_required_probe_output_missing

$ python3 -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py'
....
Ran 4 tests in 0.006s
OK
exit=0

$ python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'
ERRORS 12 of 13 tests; all 12 failures stem from the missing
.specs/web-delivery-acceptance/evidence/T01/local-runtime/originals.manifest.json
FileNotFoundError in current_t01_local_binding(); 1 test passed.
exit=1
stderr 摘要：Python ResourceWarning reports an unclosed project_state.json handle; test failures report missing T01 manifest.

$ python3 scripts/acceptance/collect_t02.py --verify
T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json
exit=1

$ python3 scripts/acceptance/check_evidence.py --task T02
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: raw_evidence_directory_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: network_and_har_evidence_required
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: screenshots_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: responses_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: request_logs_evidence_missing
T02 evidence check blocked: 5 issue(s); values were not emitted.
exit=1

$ git diff --check
exit=0
```

精确串联 verify 在第二项 `test_check_evidence.py` 处以退出码 1 停止；其后的命令已分别独立运行并如上记录。T02 的 5 类原件缺口及 W0 前置缺件均未通过。

## 阶梯判定

```text
- 停点：rung 2（复用仓库现有 collector/checker 及隔离证据机制；本轮没有新增实现）
- 复用证据：`scripts/acceptance/collect_t02.py`、`scripts/acceptance/check_evidence.py` 和现有测试均已存在；无新依赖
- 砍掉的投机需求：无
- 新增第三方依赖：无
- 本任务新增 ponytail 标记：无
```

## 6 维自查

本轮未修改生产代码、验收脚本或测试；只记录执行证据，无生产代码 diff。沿用现有 collector/checker，未另建抽象。

```text
R6.4 grep/复用：TASK 所列 scripts/acceptance/{collect_t02,check_evidence,test_check_evidence}.py 均存在并直接使用；`rg -n 'collect_t02|check_evidence|batches.json' scripts/acceptance` 命中现有实现与测试。
R19：本轮无代码实现，停止在复用既有脚本。
L-002：已查阅；本轮不依赖偶然存在的已迁移数据库，且没有启动 DB/API/浏览器实测。
L-014：已查阅；TASK 要求真实 MySQL，同 SHA 实测不能由 SQLite、静态映射或旧 SHA 原件替代。本轮未将这些作为证据。
```

## 数据库迁移

N/A：未修改 schema 或数据库。

## 越界检查

```text
✅ 越界检查（R6.5）：
  - TASK write_files：6 项
  - 常规 Git diff 涉及：0 项（仅新增的任务 SUMMARY 工件不属于产品/脚本写集）
  - 越界：0；无其它 tracked 文件被修改
  - `git diff --check`：退出 0
```

## 破坏性变更

N/A：无实现改动。

## 决策与偏离

- T02 的运行采集受 TASK 串行屏障约束，W0 未通过前不启动 T02-1 或 T02。当前 issue 明确限制 tracked 写集，未改 `.specs/web-delivery-acceptance/evidence/01-env.md`；因此无法在本 task 内修复 W0 的当前 SHA 绑定。
- `T02/raw` 仍被 `.git/info/exclude` 精确忽略（`git check-ignore -v .../probe.har` 命中该规则）；运行证据不应进入 Git。
- 需在经授权的 W0/T01 任务范围内，为当前 SHA 重新采集 T01 raw/local-runtime 原件及独立 manifest，并更新其公开脱敏索引；W0 verify 退出 0 后再执行 W1a/T02-1 精确 verify，最后才可恢复 T02 逐批采集。
- 本轮实际结果不足以标记 T02 完成；TASK 状态维持 `pending`，未提交代码或修改其他任务状态。

## 是否触发新工作

- [x] 发现前置证据缺口，须由已授权的 T01/W0 范围补齐后续跑
- [ ] 触发产品 fix-plan
- [ ] 发现需求/设计问题

## 完成判定

- TASK.md 中对应任务已勾选：否（verify 未通过；T02 pending）
- 提交 hash：无（未完成任务，不提交）
