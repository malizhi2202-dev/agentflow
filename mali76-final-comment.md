T02 接续复核结果：任务源 `c3321d67` 和执行提交 `9eba4c2e` 均可从当前 HEAD `cc5be59f5941e91ec374ec43af628e30aee8d6fa` 核到；已复跑 collector 单测 4/4、checker 单测 11/11（既有 `backend/config.py:190` ResourceWarning），`git diff --check` 退出 0。

T02 **仍 pending**，T03–T11 继续锁定。精确命令 `python3 scripts/acceptance/collect_t02.py --verify` 退出 1，stderr 指出缺 `.specs/web-delivery-acceptance/evidence/T02/raw/batches.json`；`python3 scripts/acceptance/check_evidence.py --task T02` 退出 1，缺 raw、Network/HAR、截图、响应和逐请求日志 5 类证据。当前 checkout 中没有 T02 raw 目录，70 件旧件哈希链、实时 I/B/C 批次与 owner 冻结、敏感扫描及同 SHA 干净检出复验均未完成；静态 275/254/44 不能作为实时分母。

完整复跑输出和缺口已记入 `.specs/web-delivery-acceptance/T02-PROGRESS.md`。下一步按 TASK 每批最多 5 ID，在本任务 checkout 重采隔离 API/浏览器证据，逐件建哈希链并完成扫描和干净检出精确 verify；不能据本轮单测通过解锁下游。Issue 保持 `in_progress`，未发验收门或 G3 投票。
