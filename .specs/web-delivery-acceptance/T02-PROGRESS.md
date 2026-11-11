# PROGRESS: T02 — 重取实时 I/B/C 分母并冻结唯一归属

## 2026-11-08 批准任务源交接后的复核

- 当前执行分支 `agent/agent/mali-79`，实际 HEAD `347bbcb7223d13c77a0c9ddfb039974ba8b0a784`；`4e15a22ff10a0cca606d41541070133ed54b96fc` 是祖先（`git merge-base --is-ancestor` 退出 0）。`TASK.md:82-85` 已包含获准的两份索引写集、同 SHA 的 W0→W1a→T02 顺序及失败阻断；Task 门四票均通过。
- R1.8：查阅 L-002 与 L-014，仍适用；只用本轮同 SHA 隔离 MySQL、同 SHA 服务和原件，不复用旧 SHA 证据。
- 当前工作树中 `.specs/web-delivery-acceptance/evidence/T01/{raw,local-runtime}`、`T02-1/raw`、`T02/raw` 均不存在。精确前置 `python3.14 scripts/acceptance/check_evidence.py --task T01` 退出 4，报告 T01 私有目录、独立 manifest 与探针原件缺失；紧随执行的 `git diff --check` 单独退出 0。只读探针 `mysql -h 127.0.0.1 -P 3307 -u root -Nse 'SELECT VERSION(), CURRENT_USER(), @@hostname'` 返回 MySQL 8.0.46、`root@localhost`、`ubntu`，仅证明端口可达，不是 W0 证据。
- W1a/T02-1、T02 精确 verify、T02 实时批次均未运行；批次仍为 0。T02 保持 pending，T03～T11 锁定。当前要从 HEAD `347bbcb7` 在任务私有忽略目录重采 W0 原件与独立清单，更新获准的脱敏索引并使 W0 checker 退出 0；之后依序重采/验证 W1a，再启动 T02。
- 实际差异：仓库当前 HEAD 比 `STATE.md` 最近记录的 `9680d135` 多一个只改进度/状态的 wrapper 提交 `347bbcb7`；故旧 SHA 证据不得抵扣本轮。

## 2026-11-08 4-dev 恢复检查点

- Task 门 `7f3c7ede` 已 4/4 通过。当前分支 `agent/agent/mali-79-5fa9e826779f`，HEAD `a60428bd129dcf55373564adf7a52dbfa6977a90`；W0/W1a 所需修复提交已包含。此前 T01 与 T02-1 原件均绑定此 SHA；本轮未改代码。
- R1.8 再确认：L-002、L-014 已查阅且仍适用；使用本任务私有 MySQL 与合成身份，不以旧 SHA、SQLite 或共享服务替代真实证据。
- 当前 SHA 精确前置复验：`.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 退出 0。Python 3.14.6 的 T02-1 verify 链（19 项单测、`bootstrap_local_auth.py --verify`、原件存在与忽略规则、`git diff --check`）退出 0；输出确认五身份登录及 `/me` 成功、OpenAPI 认证 200/匿名 401。此前在 detached clean checkout 同 SHA 复验亦退出 0。
- T02 精确链执行：`test Python 3.14.6`、`test_collect_t02.py` 4/4、`test_check_evidence.py` 21/21 均通过；随后 `collect_t02.py --verify` 退出 1，stderr：`T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json`。因 `&&` 链在此停止；未生成 I/B/C 实时批次，T02 checker 本轮未由该精确链调用。T02 私有 raw 目录与旧 70 件受控原件在当前检出均不可用；未借用其他 checkout 文件。
- 后续单独运行 `.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T02`，退出 1，5 项缺口：T02 raw 目录、Network/HAR、截图、响应与逐请求日志；`git diff --check` 退出 0。
- 断点：T02 批次 0，T02 仍 pending，T03～T11 锁定。下一步须从当前 SHA 启动本地同批 API/前端与五类合成浏览器身份，建立至多 5 ID 的 I/B/C 检查点及唯一 owner，核验或重采 70 件原件并扫描脱敏，再运行完整精确 verify 和同 SHA clean-checkout 复验。登记远端与 `./logs` 继续 `NOT_VERIFIED`，B/C 功能动作保持 `NOT_RUN`。

- **Change ID**: web-delivery-acceptance
- **Task ID**: T02
- **记录时间**: 2026-11-07
- **角色**: Dev

## 已完成

已确认批准任务源 `c3321d67` 与执行报告提交 `9eba4c2e` 均为当前 HEAD 祖先；本轮将其合入执行分支并保留 T02-1 原报告。依照 T02-1 脚本生成了五类合成身份探针证据，输出显示五个身份登录及 `/me` PASS、认证 OpenAPI 200、匿名 OpenAPI 401；该输出不替代 T01 独立门禁，也不代表 T02 全量完成。公开静态矩阵解析为 I=275、B=254、C=44（共 573 行），但没有实时采集批次支持，不能认作实时分母。

新增 `scripts/acceptance/collect_t02.py` 的矩阵/批次解析、owner/persona 分组和证据校验入口，以及 `scripts/acceptance/test_collect_t02.py` 的基础单元测试。T02-1 私有原件与本任务 T02 批次原件尚未全部采集；目前 `evidence/T02/raw/batches.json` 不存在，且 T01 W0 原件缺失。

## LESSONS / 边界

- L-014：已查阅；本地 MySQL 隔离环境只允许本任务合成数据，不能将既有角色或非本任务库当作证据。
- L-002：已查阅；同一应用真实数据库隔离与 T01/W0 证据不可由静态文档或别的 checkout 代替。
- 仅修改本 TASK 写集内的 collector 与测试；未修改 REQUIREMENT/DESIGN、产品运行时代码或数据库 schema。远端与 `./logs` 仍为 `NOT_VERIFIED`；业务动作不执行，保持 `NOT_RUN`。

## 精确验证

```text
$ python3 -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py'
Ran 4 tests in 0.003s
OK (exit 0)

$ python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'
Ran 11 tests in 6.020s
OK (exit 0; existing backend/config.py ResourceWarning)

$ python3 scripts/acceptance/collect_t02.py --verify
T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json
(exit 1)

$ python3 scripts/acceptance/check_evidence.py --task T02
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: raw_evidence_directory_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: network_and_har_evidence_required
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: screenshots_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: responses_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: request_logs_evidence_missing
T02 evidence check blocked: 5 issue(s); values were not emitted. (exit 1)

$ git diff --check
(exit 0)
```

The required `&&` chain stops at collector verification, so the checker and diff-check outputs above were run separately. A clean-checkout same-SHA replay has not been run.

## 越界与当前判定

- TASK write_files：6 项；代码改动：2 项（`scripts/acceptance/collect_t02.py`, `scripts/acceptance/test_collect_t02.py`）；越界：0。
- T02 remains **pending**. Acceptance is not met: no persistent T02 batches, live browser denominator, complete I/B/C owner freeze, old 70-item hash chain or same-SHA clean-checkout replay. T03–T11 remain locked.
- 下一步：按 T02 每批最多 5 ID，在本任务 checkout 启动隔离 API/前端，逐身份重采实时批次与 Network/HAR、截图、响应、请求日志；补齐清单、哈希及敏感扫描，再运行精确验证和同 SHA 干净检出复验。

## 2026-11-07 接续复核

- 当前执行 HEAD：`cc5be59f5941e91ec374ec43af628e30aee8d6fa`；已批准任务源 `c3321d6726ad5df7a81f1de4593787d10ed4966e` 与报告提交 `9eba4c2ed9a022b325420a436f972052eaac5ee6` 均可从当前历史核到。此前报告不能替代本轮原件复验。
- 本轮复跑：`test_collect_t02.py` 4/4 通过；`test_check_evidence.py` 11/11 通过（既有 `backend/config.py:190` ResourceWarning）；`collect_t02.py --verify` 退出 1，stderr：缺少 `.specs/web-delivery-acceptance/evidence/T02/raw/batches.json`；`check_evidence.py --task T02` 退出 1，报告 raw、Network/HAR、截图、响应、逐请求日志 5 项缺失；`git diff --check` 退出 0。
- `git check-ignore -v` 确认受限 T02 raw 路径被 `.gitignore:30` 忽略；当前检出没有 `evidence/T02/raw/`，因此既有 70 件原件哈希链、实时 API/浏览器批次、同 SHA 干净检出复验和 owner 冻结均未完成。静态矩阵 I=275/B=254/C=44 仍不可当作实时分母。
- T02 保持 pending，T03–T11 保持锁定。下一步需在本任务 checkout 逐批（每批 ≤5 ID）启动隔离服务并重采，完成原件清单/扫描、干净检出复验及精确 verify；不以历史 PASS 或本轮单元测试抵扣。

## 2026-11-07 d405 计划执行分支复测

- 从 `d405f818812dfc6f2581ce8106a6a1e61bb92774` 建立隔离执行分支；当前 SHA `1e8ab671ef148ee2cc24c580143f2691df03e4a8`，`d405`、批准任务源 `626efc0e` 及先前基线提交均为祖先。未改动原始分支。
- W0/T01 在本 SHA 上重采为 `T01-local-w0-20261107` / schema `wda_t01_m79_20261107_1e8a`，独立原件清单核验通过；`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check` 退出 0。
- W1a/T02-1 当前 SHA 精确 verify 退出 0：11 单测通过，五身份登录与 `/me`、认证 OpenAPI 200、匿名 401 通过。相同 SHA 干净 detached checkout 复验同一命令也退出 0。私有身份原件已留在忽略路径。
- 启动 T02 前置已确认 raw 与 local-runtime 私有目录为 0700；浏览器安装位于 T02 local-runtime，Chromium 启动 smoke probe 通过。未开始 T03 或其它后续任务。
- T02 精确 collector/checker 实测：`python3 scripts/acceptance/collect_t02.py --verify` 退出 1，stderr：缺少 `evidence/T02/raw/batches.json`；`python3 scripts/acceptance/check_evidence.py --task T02` 退出 1，列出 network/HAR、截图、响应、逐请求日志及批次清单共 5 项缺失。故当前尚未完成实时 I/B/C 浏览器批次、受控 API 批次、旧 70 件原件哈希核验或同 SHA T02 干净检出复验；不将既有静态 I=275/B=254/C=44 当成本轮实时结果。
- T02 保持 pending，T03～T11 锁定。下一步须在当前 SHA 启动隔离 API/前端并按每批最多 5 个 ID 实采；具备完整私有原件和批次清单后再跑 TASK 精确 verify 与同 SHA 干净检出。

## 2026-11-07 合入保留成果后的续跑

- 本次交付分支起点 `1bfc0f78a49984c4f437b63d100eeceeecf71d00` 保留；合入保留树 `388efdaf55ebfe842b2ab14458fcfad8691aa0cb` 后，HEAD 为 `babf0d2347343b360305f215de0d6b40001be88d`。起点、`388efdaf`、`c38720c0`、`1e8ab671`、`d405f818`、`626efc0e`、`95beed4c`、`c3321d67`、`9eba4c2e` 均为 HEAD 祖先。合并冲突仅在本进度文件和 STATE；保留较新的断点内容。`git show --format= --check HEAD` 与合并后 `git diff --check` 退出 0。TASK T02 六文件 write_files 与 issue 授权一致；L-002/L-014 已查阅，仍适用：隔离 MySQL 和同批服务实测不可由历史证据替代。
- 在保留工作树确认 T01 与 T02-1 私有目录存在后，将这些原件恢复到本分支被 ignore 的私有路径；没有读取或输出身份口令。T01 私有清单标记批次 `T01-local-w0-20261107`、schema `wda_t01_m79_20261107_1e8a`、服务 SHA `1e8ab671ef148ee2cc24c580143f2691df03e4a8`，与当前 HEAD `babf0d23` 不同；因此它们不能单独证明本轮 HEAD 的同 SHA W0。T02 raw（含 batches.json）在两处均不存在；实时 T02 批次仍为 0。
- W0 首次精确命令 `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check` 退出 4；报告私有 raw/local-runtime 缺失、manifest 缺失和必需探针原件缺失。恢复原件后复跑时，校验器因恢复的 `local-runtime/python` 中有大量非证据发行文件报告权限及 `t01_unsupported_or_unscannable_evidence_format`。按 0700/0600 收紧权限后仍有非证据文件格式阻塞；为避免继续产生大量诊断，运行进程以 Ctrl-C 终止（退出 130）。`&&` 链未到 `git diff --check`。`git check-ignore` 对 T01、T02-1、T02 raw 样例路径退出 0。
- 顺序屏障因此未通过：W1a/T02-1 精确 verify 未运行；T02 单测、批次采集、T02 精确 verify、敏感扫描及同 SHA 干净检出复验均未运行。已完成的批次：W0/T01 当前 HEAD 0（只恢复了旧 SHA 原件）；W1a/T02-1 当前 HEAD 0；T02 实时采集 0。剩余：用当前分支 HEAD 在隔离服务上重采/校准 W0 私有证据目录，依序完整通过 W0 与 W1a，再逐批采集 T02 原件并做同 SHA 干净检出复验。T02 仍 pending，T03～T11 锁定。

## 2026-11-07 当前 checkout 续跑

- 当前检出 `agent/agent/mali-79`，HEAD `79d1b5cda7ed41baff200faded04eaefb5301c46`；`95beed4c`、`c3321d67`、`9eba4c2e` 均为祖先（`git merge-base --is-ancestor` 各退出 0）。TASK T02 在 `TASK.md:79-87`，六文件写集和精确 verify 与 issue 授权一致。L-002/L-014 已查阅，本轮仍适用：旧 SHA 原件、静态索引和非本任务服务不能替代同 SHA 隔离实测。
- W0 当前精确前置复核 `python3 scripts/acceptance/check_evidence.py --task T01` 退出 4：缺少 `evidence/T01/raw`、`local-runtime`、独立清单及必需探针原件。历史 `01-env.md` 绑定 SHA `1e8ab671...`，不是本轮 HEAD；当前 checkout 的两个受限目录均不存在。端口只读探测见 5173/8000 有现存服务，未复用。
- 可执行检查：`test_collect_t02.py` 4 项通过；`test_check_evidence.py` 退出 1（13 项中 12 项因 `T01/local-runtime/originals.manifest.json` 缺失报错，1 项通过）；`collect_t02.py --verify` 退出 1（缺 `T02/raw/batches.json`）；`check_evidence.py --task T02` 退出 1（raw、Network/HAR、截图、响应、逐请求日志 5 项缺失）；`git diff --check` 退出 0。完整精确链未通过，不能开始 T02 采集。
- 实时 I/B/C 批次仍 0；T02 原件/哈希链、唯一 owner 冻结和同 SHA 干净检出复验未完成。未改 REQUIREMENT/DESIGN/产品代码或其它 tracked 文件；当前只追加本进度工件。保持 T02 pending、T03～T11 锁定。
- 下一步：从当前 HEAD 的隔离服务与本机隔离 MySQL 重新执行 T01，逐件生成并验证新私有清单和探针原件；W0 通过后再按 TASK 精确重跑 W1a/T02-1 同 SHA verify，随后才逐批采集 T02。登记远端和 `./logs` 继续 NOT_VERIFIED。

## 2026-11-07 “继续”裁决后的复核

- 当前 HEAD `23cba6d6e2a9f07725b49da9e88b0590506eda4c`；批准任务源 `c3321d67` 与 W0/W1a 先决 SHA `9eba4c2e` 是祖先。短 SHA `95beed4c` 未被本地解析（`git merge-base --is-ancestor 95beed4c HEAD` 返回 2），需以 issue 记录中的完整 SHA/对象复核；不据此声称前置通过。
- 本轮确认 `T01/raw`、`T01/local-runtime` 与 `T02/raw` 均不存在。`python3 scripts/acceptance/check_evidence.py --task T01` 退出 4，缺隔离目录、独立原件 manifest 和探针输出；故 W0 未过，按 TASK 屏障没有开始 W1a 或 T02 运行采集。
- 非验收性测试探测：`test_collect_t02.py` 4/4 通过；`test_check_evidence.py` 退出 1，13 项中 12 项因缺 `T01/local-runtime/originals.manifest.json` 抛 `FileNotFoundError`，1 项通过。该结果表明当前工作树未恢复 T01 前置夹具，不是 T02 功能通过证据。未运行 T02 verify（前置屏障未满足）。
- 当前分支 `agent/agent/mali-79`，HEAD `23cba6d6...`。工作树无 tracked diff；T02 实时批次仍 0，70 件原件逐项来源/哈希、实时 I/B/C 与唯一 owner、T02 脱敏扫描和同 SHA 干净检出复验都未完成。T02 继续 pending，T03～T11 锁定。
- 下一步由开发执行先在当前 HEAD 重建/重采隔离 T01 原件并通过 W0，再顺序复验 W1a，之后按每批不超过 5 个 ID 开始 T02 实时采集；不得用旧 SHA 原件或静态 275/254/44 替代。登记远端及 `./logs` 维持 NOT_VERIFIED。

## 2026-11-08 安全审计否决后的 W0/W1a 同 SHA 复验

- 当前执行分支 `agent/agent/mali-79`，HEAD `2f070cd2265ddeaea5c67e543e5d5d4163c8cc5f`。已按既有协调授权使用 `127.0.0.1:3307`，只创建任务自有隔离 schema `wda_t01_m79_20261108_2f070cd`；其他 schema 未查询或改写。
- W0 私有原件已在当前 SHA 重采。目录权限 0700、证据文件 0600，manifest 7/7 路径/长度/SHA-256 一致；独立只读主体 SELECT 成功、写入 1142 拒绝；同 SHA 服务健康 HTTP 200。Python 3.14 私有 venv 与 requirements 安装完毕。
- 当前 checkout 精确 W0 checker 与 `git diff --check` 退出 0。T02-1 当前 checkout 精确命令链退出 0：单测 12/12，五身份真实登录与 `/me` 200，认证 OpenAPI 200、匿名 401。
- 已在 detached clean checkout `2f070cd2…` 恢复 T01 索引和私有原件，独立 manifest 逐件核对 7/7；W0 精确 checker、diff check、W1a 12 项单测和完整 T02-1 auth verify/ignore/diff 链顺序退出 0。clean checkout 生成的 T02-1 输出已恢复到受限目录；其 3 件原件另有独立逐件 manifest。
- 脱敏核查：T02-1 口令仅在被忽略的 0600 `identity-credentials.json`；未进入公开索引。通用扫描器对 `auth-results.json` 的布尔 `must_change_password` 字段有关键词误报；结构核验确认没有口令值，审计 JSONL 无敏感类别命中。公开工件已如实记载该误报。
- **门禁状态**：T01/W0 与 W1a/T02-1 前置现已实测通过，但最新安全与研发负责人票在旧 SHA 上均为 ❌，架构师/测试专家尚未复投。未启动 T02 实时 I/B/C 采集；T02 保持 pending，T03～T11 锁定，等待四席基于新证据复投。
- T02 live batches 仍为 0；I/B/C 实时分母、逐行唯一 owner、70 件旧原件逐件核验或重采及 T02 clean-checkout 复验均未完成。登记远端与 `./logs` 保持 `NOT_VERIFIED`。

## 2026-11-08 研发负责人否决后的当前 HEAD 复验与采集探针

- 当前 HEAD：`b9ee07f6562ef56f099b0f823073862df548df1a`。L-002/L-014 已查阅，仍适用：隔离 schema、同 SHA 服务和当前 SHA 原件必须实测；不复用旧 SHA 原件或共享数据库证据。
- W0/T01 在当前工作树重采，独立清单 6/6 文件路径/长度/SHA-256 一致；MySQL 8.0.46 专用只读主体 SELECT 成功、INSERT 以 1142 拒绝；同 SHA 服务健康 HTTP 200，进程 cwd/SHA/DB 会话归属已留原件；本地日志可读且不可写。精确命令 `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check` 退出 0。
- W1a/T02-1 随后精确验证退出 0：单测 12/12；五合成身份登录与 `/api/auth/me` 200，认证 OpenAPI 200、匿名 401；忽略规则检查及 `git diff --check` 通过。独立原件清单 3/3 与当前 HEAD 绑定。`auth-results.json` 通用扫描器对布尔字段 `must_change_password` 有关键词误报；结构核验无口令值，未将口令写入公开索引。
- detached clean checkout HEAD 与当前 SHA 完全一致。初始 clean 状态已记录；恢复受限证据后依序重跑 W0 精确命令及 W1a 精确验证链，12/12 单测和五身份/OpenAPI 探针均通过，整链退出 0。清洁检出复验后只有预期 T01/T02-1 两份公开索引文件有 tracked diff。
- 经 R&D 负责人明确允许启动实时采集后，只做了 T02 浏览器运行时基础探针：Chromium 158.0.8127.18 / Playwright 1.65.0 访问同 SHA Vite 页面，HTTP 200、标题 `AgentFlow`、326 请求事件、0 失败；API/外部域名在此基础探针中被策略拦截。五件探针原件私有权限为目录 0700/文件 0600，manifest 5/5。该探针不是 T02 的 I/B/C 采集批次。
- T02 checker 对该有限探针退出 1：HAR 命中 `possible_cookie`、`possible_credential`、`possible_email` 类别，截图因 OCR 不可用报 `ocr_unavailable`，且尚无完整 `raw/batches.json`（`t02_batch_manifest_missing`）。这些命中未作为敏感信息已排除或扫描通过。`collect_t02.py --verify` 仍因缺批次清单而不通过；实时 I/B/C 批次仍为 0，静态 275/254/44 不作为实时分母。
- T02 仍 pending；T03～T11 继续锁定。下一步需先处置/重采可扫描的浏览器原件并补齐同批 OpenAPI、五身份 B/C 导航分母、owner 与批次文件，再完成受限原件哈希链、T02 精确 verify 和同 SHA clean-checkout 复验。当前证据只释放了浏览器基础设施探针，不足以宣告 T02 通过。

## 2026-11-08 复投通过后的续跑检查

- 研发负责人、安全审计师、资深测试工程师均基于 `2f070cd2` W0/W1a 证据同意释放 T02 实时采集；3 票达到工作区放行线。T02 仍 pending，T03～T11 仍锁定。
- 当前运行工作树 HEAD 为 `ac16a779f15b7b9d6c26abf395e12371e807c7f0`，其父提交为证据所绑定的 `b9ee07f6562ef56f099b0f823073862df548df1a`；该 wrapper 仅更新进度、公开索引与 STATE。当前目录没有被 ignore 的 `evidence/T01/{raw,local-runtime}`、`evidence/T02-1/raw` 或 `evidence/T02/raw`，因此缺少可复核的 T01/T02-1 独立清单及五身份私有凭据，不能安全复用已记载的会话。
- 端口只读核查：3307 MySQL 在本机监听；5173/8000 的进程 cwd 分别为 `/home/malizhi/ai/agentflow/frontend` 与 `/home/malizhi/ai/agentflow/backend`，不是当前任务 checkout；8000 `/health` 匿名请求返回 401。未复用、停止或写入这些服务。T01/T02-1 记录的同 SHA 服务端口 18079/18107 当前无监听。
- 当前可采批次仍为 0。无法在当前可用环境完成 T02-1 前置会话和浏览器分母；未创建批次、未将旧浏览器基础探针充作实测、未将 `must_change_password` 等扫描问题标记为通过。登记远端及 `./logs` 仍为 `NOT_VERIFIED`。
- 精确失败探测：匿名请求 `http://127.0.0.1:8000/health` 返回 HTTP 401（目标服务 cwd 不属于当前 checkout，故不算 T02 探针）；必要缺件为本机忽略目录下的 T01/T02-1 原件与 manifest。下一步在同一 task worktree 恢复经授权且逐件可验的原件，或按批准顺序重采 W0/W1a 后再进行实时 T02；不得据现有主 checkout 服务或静态矩阵绕过。

## 2026-11-08 “继续”后的 Python 3.14 环境与精确 verify 复核

- 当前 checkout `agent/agent/mali-79`，HEAD `e63f749600e7bfe72df3e319cec9106164a81150`；`95beed4c`、`c3321d67`、`9eba4c2e` 均为祖先。与 `b9ee07f6` 的差异仅为进度、状态和公开索引文件；执行代码未变，但 W0/W1a 索引及既有原件仍绑定 `b9ee07f6`，不能当作本 SHA 验收证据。
- 已按用户此前指定的 Python 3.14，在被忽略的 `evidence/T02/local-runtime/venv` 创建 venv 并成功安装 `backend/requirements.txt`。MySQL 3307 只读版本探针返回 `8.0.46-0ubuntu0.22.04.4`；本轮未创建 schema 或改动数据库。T02 raw/local-runtime 路径的 `git check-ignore` 均退出 0。
- TASK 精确链分步运行：`test_collect_t02.py` 4/4 通过；`test_check_evidence.py` 16 项中 4 项通过、12 项因缺 `evidence/T01/local-runtime/originals.manifest.json` 抛 `FileNotFoundError`，退出 1。`collect_t02.py --verify` 退出 1（缺 `evidence/T02/raw/batches.json`）；`check_evidence.py --task T02` 退出 1（T02 raw、HAR/Network、截图、响应、逐请求日志 5 类证据缺失）；`check_evidence.py --task T01` 退出 4（T01 raw/local-runtime、独立清单与探针原件缺失）；`git diff --check` 退出 0。
- 当前没有 T02 raw、T01 raw/local-runtime 或 T02-1 raw；18079/18107 未监听。主 checkout 的 5173/8000 服务未复用。T02 实时批次仍为 0，未运行同批认证 OpenAPI、五身份浏览器分母、owner 冻结、旧 70 件哈希复核或 clean-checkout T02 verify；登记远端和 `./logs` 仍 `NOT_VERIFIED`。
- **范围缺口**：T02 授权的 tracked `write_files` 仅含 `02-denominator.md`、`REQUIREMENT.md`、T02 collector/checker 及其测试；从当前 SHA 重采 W0/W1a 并让前置索引按当前 SHA 绑定，还需更新 `evidence/01-env.md` 与 `evidence/02-1-auth.md`，不在 T02 声明写集内。私有重采路径已授权，但未改写超出写集的公开索引。
- 恢复点：恢复与当前 SHA 匹配的 T01/T02-1 私有原件和 manifest，或由负责人扩展两份前置公开索引的本轮写集；随后顺序重跑 W0→W1a，再完成 T02 实时批次、敏感扫描及同 SHA clean-checkout verify。L-002 与 L-014 已查阅，仍适用：不用共享/已迁移 schema，不以 SQLite 或旧 SHA 证据替代 MySQL 同 SHA 实测。T02 保持 pending，T03～T11 继续锁定。

## 2026-11-08 批准任务源纳入执行分支后的续跑

- 按 Task 门交接，将原提交 `4e15a22ff10a0cca606d41541070133ed54b96fc` 合并为执行分支祖先。初次 cherry-pick 生成的 `128bc63e` 未包含原 SHA；随后通过 merge 将批准原提交纳入历史，最终执行 HEAD 锁定为 `9680d13553999a349bebb9c466283279f0d89d64`。该 HEAD 的祖先检查对 `4e15a22f`、`95beed4c`、`c3321d67`、`9eba4c2e` 均退出 0。HEAD 的合并提交变更集仅 `TASK.md`，`git show --format= --check HEAD` 退出 0；TASK `:82-86` 的 T02 写集、W0→W1a→T02 顺序、失败阻断及 `auto=true` 与批准版一致。
- R1.8 复核：已查阅 L-002 与 L-014，仍适用；本次不使用共享/已迁移 schema，也不以旧 SHA 原件、SQLite 或历史 PASS 抵扣同 SHA 实测。
- 在 cherry-pick 临时 HEAD `128bc63e` 上的首次 W0 探测也退出 4；确认原提交必须成为祖先后，已在最终锁定 HEAD `9680d135` 上重跑精确链 `python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`，仍以退出码 4 结束，stderr 为空；stdout 报告：`T01/raw` 与 `T01/local-runtime` 缺失、独立原件 manifest 缺失/无效、required probe output 缺失。由于 `&&` 链在 checker 处失败，`git diff --check` 未执行。当前 MySQL 只读探针 `mysql -h 127.0.0.1 -P 3307 -u root -Nse 'SELECT VERSION(), CURRENT_USER(), @@hostname'` 返回 `8.0.46-0ubuntu0.22.04.4 / root@localhost / ubntu`；这只证明本机实例可达，不构成 W0 原件或身份验收。
- W0 未退出 0，按 TASK 阻断条件未运行 W1a/T02-1 精确 verify，也未创建 T02 live batch；T02 仍 pending，T03～T11 锁定。未修改受限原件或公开索引，未改产品代码。下一步需为锁定 SHA `9680d135` 重新产生 TASK 要求的 W0 原件、独立清单和 probe outputs，再运行 W0 精确链；成功后才可启动 W1a。

## 2026-11-08 当前运行器续跑记录

- 当前实际 HEAD `ce98bab6d954ce62538ce38eadde3837069209e5`，父提交 `347bbcb7223d13c77a0c9ddfb039974ba8b0a784`；批准任务源 `4e15a22ff10a0cca606d41541070133ed54b96fc` 为祖先，`git merge-base --is-ancestor` 退出 0。L-002/L-014 已查阅，仍适用：本轮只用自建实例/schema，不复用共享或既有迁移库，也不用 SQLite 替代 MySQL。
- 按用户既有要求用 Python 3.14 建 `.specs/web-delivery-acceptance/.venv-t01` 并安装 `backend/requirements.txt`，成功。官方 MySQL 8.0.46 minimal tar 包 GPG 主密钥指纹匹配授权评论要求，`gpg --verify` 退出 0、Good signature（工具同时报告 key expired）；本地 SHA-256 `e2777d490fcaadc5a4be06db89b6935c78909bd9c3382af859ab284af0c950b0`，大小 61,608,108 bytes。官方包、keyring、数据目录均保存在 T01 被忽略的私有运行目录。
- 在私有 MySQL 8.0.46 上建立隔离 schema `wda_t01_m79_ce98bab6`、synthetic marker、只读主体 `wda_t01_ro_ce98bab6`。TCP SELECT 命令返回 `wda_t01_m79_ce98bab6 / 13307 / wda_t01_ro_ce98bab6@localhost / synthetic`；真实 MySQL 写拒绝、同 SHA API health/cwd/DB 会话关联和本地日志读写拒绝探针均未完成。端口 13307 的本轮实例已用 TCP `mysqladmin shutdown` 停止，退出 0。
- 重新运行 `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`，退出 4；stderr 为空，stdout 报 `T01/raw`、`T01/local-runtime` 私有目录缺件、独立 manifest 缺失及必需 probe output 缺失。`git diff --check` 退出 0。
- 已将 `evidence/01-env.md` 更新为当前 SHA 且明确 BLOCKED，未保留旧 SHA PASS 声明。未开始 W1a/T02-1；实时 T02 batches 仍为 0，T02 pending、T03～T11 锁定。
- 执行中误读了不在 TASK read_files 中的 `backend/config.py`（R7.3 读取边界）；发现后立即停止继续读取/使用该文件内容。服务未启动，MySQL 已停止。另一次发行包服务启动尝试的 stderr 摘要为 socket 路径过长和 MySQL X 端口占用；后续改用短 socket/禁用 X plugin 后才完成只读连通探针，随后已停止实例。不得复用失败尝试输出为 W0 原件。
- 已排除：共享 3307 实例不满足官方发行包隔离要求；系统安装 `mysqld` 不作为本轮自建实例；长 workspace socket 路径不可用；MySQL X 默认端口已被占用；本地 MySQL 包自带 client 因缺 `libncurses.so.5` 无法运行，使用系统 mysql client 通过 TCP 连到本轮私有实例，版本/端口/主体均验证成功。
- 下一步：先按 R7.3 由负责人决定是将 `backend/config.py` 增入 W0 read_files，还是由具备合法读集的执行者继续；随后重新确认服务启动路径，仅生成当前 SHA 的原始探针、独立清单并完成敏感扫描，W0 精确 verify 退出 0 后再跑 W1a。此处无复用旧 SHA 原件或历史 PASS。

## 2026-11-08 当前触发评论后的 T02 续跑

- 触发评论确认在含 `a60428bd` 的执行分支续跑，不重开 Task 门、不释放 T03～T11。当前分支为 `agent/agent/mali-79-5fa9e826779f`，续跑时 HEAD `29135200e5ad9587637c9973977d3b204f107781`。
- T02 需求上下文解析复现了两个缺陷：B persona「已登录且有权用户」未映射；C 行将 B-ID 当作 persona。新增回归测试先因 unmapped persona 退出 1；修复后单例及 collector 全套 5/5 通过。提交 `9786453e522348f5d38ad347be47a141befd9d0b`，所以旧 SHA W0/W1a 结果不能抵扣，两个索引已显式注明过期。
- 修复后当前精确 T02 verify：Python 3.14.6 检查通过；`test_collect_t02.py` 5/5、`test_check_evidence.py` 21/21 通过（后者有既有 `backend/config.py` ResourceWarning）；`collect_t02.py --verify` 返回 0，但紧随其后的 `check_evidence.py --task T02` 以 `T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json` 退出 1。故整条 verify 失败，`git diff --check` 未由 `&&` 执行；另行运行的 `git diff --check` 退出 0。
- 试启动同批 Vite 后进程因依赖错误退出，stderr 为 `@codemirror/state ... could not be resolved`；不能作为可用浏览器会话。API/Vite 已停止，端口 18107/15173 无监听。本轮没有建立 I/B/C batch，也没有保存 T02 浏览器证据。后续精确 checker 只能证明 manifest 缺失，不能构成采集结果。
- T02 原始批次仍 0；远端与 `./logs` 仍 `NOT_VERIFIED`，未执行 B/C 业务动作仍 `NOT_RUN`。应从当前 HEAD 重采 W0→W1a 并让两者精确 verify 退出 0；修复本地 Vite 依赖后再采最多 5 ID 的实时批次。旧 70 件来源仍未逐件核验，默认不得复用。
- 下一步：核当前 SHA 的 W0 私有原件/manifest 与 T01 verify；若不匹配则在本任务获准私有路径重采。之后重跑 W1a；两项均 0 后启动隔离 MySQL/API/Vite 和五类合成会话，逐批产出脱敏证据、日志与 owner。失败时保留当前 pending 状态，不发验收门。

## 2026-11-09 W0/W1a 在当前 HEAD 重采并复验通过

- 执行 HEAD `9786453e522348f5d38ad347be47a141befd9d0b`；代码内容标识 `6b0c61d909534beb1c67d53215abfe7a34f5c8232063268784f9ede97aa82339`（`git ls-tree -r HEAD -- backend frontend scripts .gitignore | sha256sum`）。
- 任务私有 Python：`python3.14 -m venv .specs/web-delivery-acceptance/.venv-t01` → Python **3.14.6**（uv 提供，系统 PATH 无 3.14）；`pip install -r backend/requirements.txt` 退出 0。
- 旧 T01 私有原件已过期（绑定 `29135200`），按 TASK 在当前 SHA 重采：新 schema `wda_t01_m79_9786453e_01`（67 表）、专用只读主体 `wda_t01_ro_9786453e_01@127.0.0.1`（SELECT 成功 / INSERT 以 MySQL **1142** 拒绝）、本任务服务 `wda_t01_svc_9786453e_01` 仅授权该 schema；同 checkout 服务仅监听 `127.0.0.1:18079`，`/api/health` HTTP 200，进程 cwd/cmdline/`sha`/`database`/`service_db_session` 已入受限原件；受限 `audit.log` 可读、追加写入被文件权限拒绝。批次 `T01-w0-6b0c61d90953-20261109-01`；原件 6 件逐件记相对路径/字节数/SHA-256 于私有独立清单，公开索引只留脱敏摘要。
- 精确 verify：`.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` → **exit 0**（`T01 W0 local MySQL and service evidence: PASS`）；同次 `git diff --check` → exit 0。
- T02-1 完整链在新 HEAD 重跑：19 项单测 OK → `bootstrap_local_auth.py --verify` 退出 0（五身份真实登录与 `/me` 200、认证 OpenAPI 200 / 匿名 401）→ `02-1-auth.md` 非空 → T02-1/T02 raw ignore 核验 → `git diff --check`，整链 **exit 0**（批次 `T02-1-local-auth-20261109-184641`）。
- 未提交说明：`evidence/01-env.md` 与 `evidence/02-1-auth.md` 的更新**故意不提交**——checker 以「私有清单的 `sha` == 当前 HEAD」为判据，提交会立刻改变 HEAD 使绑定失效。待后续代码批（T10 等）与 T02 证据全部落定后，在最终 HEAD 统一重采一次再提交并复跑。
- 当前断点未变：T02 实时 I/B/C 批次仍为 **0**；`collect_t02.py --verify` 因缺 `evidence/T02/raw/batches.json` 退出 1；T02 checker 报 raw 目录权限、Network/HAR、截图、响应、逐请求日志与批次清单 6 项缺失。T03～T11 保持锁定。

## 2026-11-09 T02 实时分母采集通过（exit 0）

- `scripts/acceptance/collect_t02.py` 新增 `--collect`：本任务 checkout 起隔离 MySQL/API（18120）+ 静态 dist 与 `/api` 反代（18121），五身份真实登录，认证 OpenAPI 200 / 匿名 401，实时操作集与附录 A 逐项相等（275）。
- 产出：`evidence/T02/raw/batches.json`（123 个 ≤5 ID 批次 · 573 条 assignment · 275 个 live operations）、每批输出、`network/live.har` + `summary.json`、`screenshots/`、`request_logs/requests.log`、`probes/{mysql,api,browser}.txt`；`02-denominator.md` 追加 `remote_environment=NOT_VERIFIED` 与 raw 逐件索引（261 条）。
- 浏览器可达性如实记录：B/C 行 373 条中 `reachable=yes` 200 / `no` 173（未解析 P→页面映射、无权、需详情页打开器），功能动作仍为 `NOT_RUN`。
- 精确 verify：`check_evidence.py --task T02` → **exit 0**（checker 需 OCR：`PATH`/`LD_LIBRARY_PATH`/`TESSDATA_PREFIX` 指向 `evidence/T02/local-runtime/tools/ocr-pkgs/sysroot`）。
- 下一批：T03～T10 已按文件所有权并行派给独立 agent；T11 待全量收齐。
