# T01 执行基线交接（2026-11-06）

- 批准来源：`5ac0f8b6fc6f548038bfb3dfbb0618fd10d182ce:.specs/web-delivery-acceptance/TASK.md`，blob `703daf7be74ebaaaec5c2a35ec596b8f6928d4d4`。
- MALI-16 交接前分支：`agent/agent/mali-16`，HEAD `47a2231fd983a7a67fb25f1b7d9dffc46042f225`。该提交不含批准 TASK；`git merge-base --is-ancestor 5ac0f8b6 47a2231` 退出 1。
- 对齐提交：`2ed1a929f0ae89bf93e9ce654af8f2eee51ffeed`，从 `47a2231` 派生，位于 `agent/align/mali-16-task-5ac0f8b6`。其 TASK blob 与批准来源完全相同；相对 `47a2231`，TASK 为 52 行新增、49 行删除。采用整文件恢复，避免仅修 T01 而留下其他已批准任务的差异。
- 对齐提交相对 `47a2231` 只改 TASK；`.gitignore`、`evidence/01-env.md`、`scripts/acceptance/check_evidence.py` 三文件的 `git diff --exit-code 47a2231 2ed1a929 -- <三文件>` 退出 0，已提交成果保留。

## 交给开发执行

将对齐提交纳入 MALI-16 当前执行链，先核对 MALI-16 HEAD 对 `2ed1a929` 的祖先关系，以及 HEAD 的 TASK blob 是否仍为 `703daf7b...`；若分支有新提交，先审阅差异再合并，不覆盖三文件成果。对齐提交只修复阶段基线，**T01 仍未通过**，W1/T02 继续锁定。

按 TASK 第 40～43 行，只在 T01 三文件写集内补齐归属可证的隔离 MySQL/schema、五类合成身份、只读 DB/日志权限、真实 UI 探针、四类原始件扫描与脱敏索引、留存及到期清理记录。不得读取现存凭据、他人数据或共享配置。随后在同一可复核 HEAD 执行第 42 行完整 verify，记录命令原文、退出码、脱敏输出索引和提交 SHA。此前 `47a2231` 上该命令退出 1，stdout 为 `T01: BLOCKED (10 issue(s))`，stderr 为空；不能用此次失败结果放行。

本次只完成 3-task 基线校正，不实施 T01。`STATE.md` 由交付总调度独占写，本轮不改；其任务状态仍应保持 T01 未通过、MALI-16 与父 issue 为 `in_progress`。
