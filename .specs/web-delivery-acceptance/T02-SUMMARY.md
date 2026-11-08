# SUMMARY: T02 - 重取实时 I/B/C 分母并冻结唯一归属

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

## 2026-11-08 当前检出 W0/W1a 复核结果

当前执行 HEAD 为 `9c2ff355b976b6855d50d6de644cad27f7d70339`，分支 `agent/agent/mali-79-290372d40811`。本轮按当前 TASK 先重采 W0：Python 3.14.6 私有 venv 与 `backend/requirements.txt` 安装退出 0；在登记的本机 MySQL 127.0.0.1:3307 新建隔离 schema `wda_t01_m79_20261108a`，read-only SELECT 成功、写入错误 1142；当前 checkout API health HTTP 200，`consistent=false` 原样保留；受限日志读取成功、写入拒绝。远端和 `./logs` 仍为 `NOT_VERIFIED`。13 件私有原件由独立清单逐件绑定 SHA-256、字节数、schema、批次和当前 SHA。

```text
$ python3.14 scripts/acceptance/check_evidence.py --task T01 && git diff --check
T01 W0 local MySQL and service evidence: PASS
T01 W0 evidence check passed: only W0 evidence was evaluated.
exit 0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'
Ran 12 tests
OK
exit 0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify
RuntimeError: T01 batch index is missing, ambiguous, or from a different checkout
exit 1
```

W1a 的失败发生于批次解析：`bootstrap_local_auth.py:55-56` 仍硬编码 `T01-local-w0-` 批次前缀；本轮批次为 `T01-w0-...`。该脚本后续 `:65-67` 还固定校验旧授权 SHA-256 `dab06a2b…` 并要求 `W0 overall: PASS`。本轮 checker 按指令退出 0，但日志自动保留时限未实测，因此没有把未验证项伪装成全量 PASS。五身份数据库/API写入流程未启动，未产生新会话。失败前置、stderr 摘要与下一步已记录在 `evidence/02-1-auth.md` 和 `T02-PROGRESS.md`。

本轮改动限于获准 checker 与两份证据索引；进度和摘要按交接要求更新。原始证据保持私有且未进入 Git。尚未满足 T02 done：W1a未通过、T02实时批次为 0、I/B/C 分母与 owner 未冻结、无 clean-checkout 复验。T02 保持 pending，T03～T11 锁定。下一步需在获准范围内修复 W1a 当前批次/授权来源绑定，再完整复跑 W1a verify；通过后才可启动 T02。
