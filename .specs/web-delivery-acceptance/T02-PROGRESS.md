# PROGRESS: T02 - 实时 I/B/C 分母与唯一 owner

- **Change ID**: `web-delivery-acceptance`
- **Task ID**: `T02`
- **暂停时间**: 2026-11-07 15:10 +08:00
- **触发清窗的信号**: 执行基线 / TASK 写集不一致，无法证明真实同 SHA 验收

---

## 已完成的子步骤

- [x] 读取 MALI-79 issue 与评论历史（无评论线程），确认任务限定、依赖和目标提交。
- [x] 检查当前分支、HEAD、要求提交的对象和本地 refs；确认 `95beed4c`、`c3321d67`、`9eba4c2e` 均存在于本地对象库，但均不是当前 HEAD `6b58b97ece5c5e48f2e2dd4292ab4e8d7de71a51` 的祖先。
- [x] 对比当前 TASK 与 MALI-79 描述：当前 `TASK.md` 的 T02 `write_files` 只有 `evidence/02-denominator.md` 与 `REQUIREMENT.md`；issue 授权列表另含 `collect_t02.py` 及相应测试/校验器文件，需先确定正确 TASK 版本及其门禁范围。
- [x] 按 R1.8 搜索 `.specs/LESSONS.md`：已查阅 L-002、L-014；T02 描述要求本地隔离 MySQL 和实时同 SHA 探针，与 L-002/L-014 一致，因此不会用历史公开索引或 SQLite 代替本批实测。
- [ ] 在正确执行基线上依序重跑 W0/T01 与 W1a/T02-1 的精确 verify，再启动本批采集。

## 当前正在做（中断时状态）

尚未进行任何运行时探针或修改任务文件。当前 branch `agent/agent/mali-79` HEAD 为 `6b58b97`，不满足 issue 明确要求的含 MALI-77 合并产物的执行基线。虽然本地有 `agent/agent/mali-77`（`95beed4c`）和两个上游任务提交对象，但不能仅凭存在的 ref/历史摘要声称它们已在当前 SHA 验证。恢复时应由负责人提供/设定正确的执行检出，并确认该检出的 TASK 与获批写集一致，然后按原指令执行。

## 已排除的方案（反重复关键）

| # | 方案 | 排除理由 | 失败次数 |
|---|---|---|---|
| X-1 | 在当前 `6b58b97` 直接使用现有 `02-denominator.md` 或历史静态分母作为实时采集结果 | Issue 要求含 `95beed4c` 的执行分支，并明确禁止以历史公开索引/其它 SHA 服务抵扣本次实测；该文件内容含历史批次，不能证明当前 SHA 的运行时状态 | 1 |
| X-2 | 在当前检出新增 issue 描述列出的采集器与测试文件后直接宣称符合正式 TASK | 当前正式 TASK T02 未声明这些脚本为 write_files；任务要求只修改 TASK write_files，扩写必须经任务源修订和门禁 | 1 |

## 待确认的假设

- 恢复检出应至少包含 `95beed4c`，并包含任务所指最新版 `TASK.md`（本地对象 `c3321d67`）；需核实 TASK 在该 SHA 的最终写集是否已经包含 issue 描述中的全部脚本/测试路径，或需先由任务源修订。
- 需要验证的上游命令应从正确基线上的 T01/T02-1 工件读取，不从 MALI-79 描述补造命令。

## 临时记下的线索 / 文件位置

- 当前分支：`agent/agent/mali-79`；HEAD：`6b58b97ece5c5e48f2e2dd4292ab4e8d7de71a51`。
- 本地 refs：`agent/agent/mali-77` → `95beed4cc30b964008616fccfa8dc681832712e3`；`agent/agent/mali-67` → `c3321d6726ad5df7a81f1de4593787d10ed4966e`；`agent/agent/mali-67-1734f2556c35` → `9eba4c2ed9a022b325420a436f972052eaac5ee6`。
- 当前 T02 任务块：`.specs/web-delivery-acceptance/TASK.md:61-69`；当前运行证据索引：`.specs/web-delivery-acceptance/evidence/02-denominator.md`（历史批次，非本轮实测）。

---

## 恢复指引（给下一会话的 AI）

1. 核对本文件「已排除的方案」，不得在错误 SHA 上复用历史运行结果。
2. 取得含 `95beed4c` 且 TASK 来源/写集一致的执行检出；确认当前 HEAD、祖先关系、`TASK.md` 版本和 dirty/untracked 状态。
3. 逐一核对正式 T02 `write_files` 与 issue 授权清单；若缺路径，先更新任务源并重过 Task 门。
4. 从该检出读取并依序运行 W0/T01、W1a/T02-1 的精确 verify，全部退出 0 后才启动 T02 实时采集。
