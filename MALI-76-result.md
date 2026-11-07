T02 当前仍为 pending，T03–T11 屏障保持锁定。已核实 `c3321d67` 与 `9eba4c2e` 均为当前 HEAD 祖先；五类合成身份的登录、`/me` 和受控 OpenAPI 认证 200／匿名 401 探针通过。静态矩阵解析为 I=275、B=254、C=44，但未作为实时分母通过。

已新增 `scripts/acceptance/collect_t02.py` 与 `scripts/acceptance/test_collect_t02.py`，并记录进度于 `.specs/web-delivery-acceptance/T02-PROGRESS.md`。单元测试分别 4/4、11/11 通过，`git diff --check` 通过。精确验收链在 `collect_t02.py --verify` 处失败：缺少 `evidence/T02/raw/batches.json`；独立 checker 报告缺少 T02 raw、Network/HAR、截图、响应和请求日志证据。故无实时 B/C 采集、全分母 owner 冻结、70 件原件哈希核对或同 SHA 干净检出复验，不能宣称 T02 完成。

下一步仍按 TASK 在本任务 checkout 逐批重采（每批最多 5 ID），补齐私有证据、敏感扫描与干净检出复验，再重跑精确 verify。Issue 保持 `in_progress`，未派发下游任务或验收门。
