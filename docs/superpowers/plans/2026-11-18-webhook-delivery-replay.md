# Webhook 投递人工重放实施计划

1. 先增加 MySQL API 回归用例：权限、拒绝状态、运行中门禁、加密输入、幂等键隔离、原行不可变和 lineage。
2. 增加 schema migration：`automation_deliveries.run_id` 与 `MEDIUMTEXT replay_input_encrypted`，并无损拓宽运行输入列。
3. 在 webhook 接收的有效 JSON 路径保存加密事件包，并原子建立 delivery/run 关联；API 触发器也关联 run，但不保存可重放输入。
4. 增加受 writer 权限保护的 replay API，重放时重新检查当前门禁和事件过滤。
5. 让 delivery 列表按触发器、运行状态和加密输入计算准确的可重放状态。
6. 增加前端按钮、pending 状态、失败反馈与 lineage 展示。
7. 运行 automation 定向隔离 MySQL 测试、migration 定向测试、前端测试、typecheck/build 和 diff 检查。
