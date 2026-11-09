# PROGRESS: T02 — 重取实时 I/B/C 分母并冻结唯一归属

## 2026-11-08 批准任务源交接后的复核

- 当前执行分支 `agent/agent/mali-79`，实际 HEAD `347bbcb7223d13c77a0c9ddfb039974ba8b0a784`；`4e15a22ff10a0cca606d41541070133ed54b96fc` 是祖先（`git merge-base --is-ancestor` 退出 0）。`TASK.md:82-85` 已包含获准的两份索引写集、同 SHA 的 W0→W1a→T02 顺序及失败阻断；Task 门四票均通过。
- R1.8：查阅 L-002 与 L-014，仍适用；只用本轮同 SHA 隔离 MySQL、同 SHA 服务和原件，不复用旧 SHA 证据。
- 当前工作树中 `.specs/web-delivery-acceptance/evidence/T01/{raw,local-runtime}`、`T02-1/raw`、`T02/raw` 均不存在。精确前置 `python3.14 scripts/acceptance/check_evidence.py --task T01` 退出 4，报告 T01 私有目录、独立 manifest 与探针原件缺失；紧随执行的 `git diff --check` 单独退出 0。只读探针 `mysql -h 127.0.0.1 -P 3307 -u root -Nse 'SELECT VERSION(), CURRENT_USER(), @@hostname'` 返回 MySQL 8.0.46、`root@localhost`、`ubntu`，仅证明端口可达，不是 W0 证据。
- W1a/T02-1、T02 精确 verify、T02 实时批次均未运行；批次仍为 0。T02 保持 pending，T03～T11 锁定。当前要从 HEAD `347bbcb7` 在任务私有忽略目录重采 W0 原件与独立清单，更新获准的脱敏索引并使 W0 checker 退出 0；之后依序重采/验证 W1a，再启动 T02。
- 实际差异：仓库当前 HEAD 比 `STATE.md` 最近记录的 `9680d135` 多一个只改进度/状态的 wrapper 提交 `347bbcb7`；故旧 SHA 证据不得抵扣本轮。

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

## 2026-11-09 固定工作树首批检查点续跑

- 固定工作树：`/home/malizhi/multica_workspaces/malizhi-ws-cc3bdf9ad6bd/mali-79-d8ef8a310575/worktree`；分支 `agent/agent/mali-79`；HEAD `77b9e5597ee5edf363315808d4e11b61e83db275`，任务源 `77b9e559` 为祖先。固定树原有 4 个未提交文件变更均在 TASK 十文件写集内；本轮继续了其中的首批 verify 实现，并修改 auth/checker/tests，当前共有 8 个 tracked 文件变更，无其它 tracked 越界。
- 私有原件恢复核查：全盘只读搜索未找到 T01 `originals.manifest.json`、T02-1 独立 manifest 或 T02 `batches.json`。历史 handoff 仅记旧 SHA/0 个批次；未复制。T01/T02-1/T02 raw 目录在固定树均不存在。`git check-ignore -v` 确认 raw 路径由 `.gitignore:26,29,30` 忽略。
- 本机 MySQL 只读探针 `mysql --protocol=TCP -h127.0.0.1 -P3307 -uroot --batch --skip-column-names -e 'SELECT VERSION(), DATABASE(), @@port'` 返回 `8.0.46-0ubuntu0.22.04.4 / NULL / 3307`。当前 5173 前端与 8000 API 属主 checkout（不是固定树），未复用；没有建 schema、创建用户或写入数据库。固定树 Python 私有环境为 3.14.6。
- 已查阅 L-002 和 L-014：隔离 schema/应用验证不得依赖残留库或 SQLite 结果。当前计划仍要求本固定树唯一新 schema、同 SHA API/前端和真实 MySQL探针；不以只读版本结果放行。
- 实现：`collect_t02.py --verify-first-batch` 现要求 1～5 个真实 B/C ID、分母/owner、同 SHA、真实命令/退出码、明确 I 前置、至少一个成功动作；同时检查 0700/0600、拒绝符号链接/路径逃逸、逐件哈希、独立 `originals.manifest.json` 和敏感/截图 OCR 扫描。认证来源核验已从历史 source ID/SHA 更新到批准评论 `01a1b6d4-af3f-7162-af89-de9077307076` / `07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`；checker 和 bootstrap 测试覆盖旧来源拒绝。`test_check_evidence.py` 的绑定测试改用受控 fixture，不再依赖工作树当前是否有 T01 私有清单（对应 L-002）。
- RED/GREEN：来源绑定测试先失败，修正后通过；focused `T01ManifestScanTests` 4/4、`BootstrapLocalAuthTests` 13/13 通过。首批有效 fixture 通过；将状态改为 BLOCKED 或删掉独立 manifest 均被拒绝；目录 0755 也被拒绝。
- 当前 verify：`test_collect_t02.py` 7/7、`test_check_evidence.py` 17/17、`test_bootstrap_local_auth.py` 13/13 均通过。checker 单测输出既有 `backend/config.py:190` 未关闭文件 `ResourceWarning`。T01 精确 checker 退出 13（缺 raw/local-runtime、独立清单、索引标记及探针原件）；W1a `bootstrap_local_auth.py --verify` 退出 1，在数据库写入前因当前 T01 批次缺失而拒绝。首批 verify 退出 1（raw 目录缺失）；全量 collector 退出 1（缺 `T02/raw/batches.json`）；T02 checker 退出 1（缺 raw、Network/HAR、截图、响应、逐请求日志）。TASK 精确 verify 链在全量 collector 处退出 1；`git diff --check` 单独退出 0。
- 已完成：首批 verifier 实现与测试；未完成：W0/T01 当前 SHA 原件、W1a/T02-1 身份批次及独立清单、首批真实 B/C 动作与 I 前置、T02 原件/manifest、同 SHA 干净检出复验及全量 verify。T02 批次仍为 0、T02 pending、T03～T11 锁定。下一步在固定树启动同 SHA 隔离服务、用 3307 自建仅本任务 schema，完整落盘 W0 原件/manifest 后重跑 W0，再顺序执行 W1a 并生成其独立清单；两者均退出 0 才能运行首批业务动作与定向 verify。不要复用不匹配当前 HEAD 的既有服务或历史原件。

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

## 2026-11-09 MALI-97 fixed worktree continuation

- 依据 MALI-97 指定固定 checkout `/home/malizhi/multica_workspaces/malizhi-ws-cc3bdf9ad6bd/mali-79-d8ef8a310575/worktree`，HEAD `2e8c67a84fa4067e8e1994d6b95a1a4934a966c8`，任务源 `77b9e559` 已是祖先。旧临时 worktree 的原件不匹配当前源码；主项目历史 handoff 绑定旧 SHA `9c2ff355`，均未复用。
- 本轮只读 MySQL 3307 探测：8.0.46，root@localhost，当前无 schema；目标 schema/user 均不存在。未创建数据库对象，因为 W0 索引和私有原件未能通过当前校验。
- 当前 tracked 改动仍在 TASK 声明写集/阶段工件范围。按 Python 3.14.6 venv 执行 collector 单测：7/7 通过。`test_bootstrap_local_auth.py`：13 例中 5 个错误，因测试 fixture 的隔离 schema 行格式与 W0 binding parser 不一致（`ValueError: T01 current W0 index is missing or ambiguous` / `T01 current W0 manifest does not bind this checkout`）。`test_check_evidence.py`：21 例中 1 error、2 failures，同为 fixture 与 W0 binding 行格式不一致。`git diff --check` 退出 0。较早一次 unittest 模块导入命令因未将 `scripts/acceptance` 放入模块路径而失败，不作为产品证据。
- 未运行 W0/T01 精确 verify、W1a/T02-1 verify 或首批采集；无可持久交接的 `T02/raw/batches.json`、独立 manifest 或业务原件。不得宣告 T02 通过，T03–T11 保持锁定。
- 下一步：先统一 W0 public index 的 schema 行解析/测试 fixture，去除授权原文存储依赖并使两组单测全绿；提交最终源码后按新 HEAD 重采 W0 与 W1a 原件、精确验证，再执行 1–5 个真实 B/C ID。当前阻塞是校验代码与 fixture 尚未闭合，未触碰 3307 数据。

## 2026-11-09 parser fixture 修复与重采前置复核

- 恢复起点：同一固定工作树，HEAD `2e8c67a84fa4067e8e1994d6b95a1a4934a966c8`；批准任务源 `77b9e5597ee5edf363315808d4e11b61e83db275` 是祖先。当前 8 个 tracked 改动仍在 T02 十文件写集内；中断产物为本 PROGRESS。未改 DESIGN/产品代码。
- 已查阅 LESSONS L-002（MySQL/测试不得依赖环境残留状态；修订测试使用受控 fixture）与 L-014（SQLite 全绿不代表 MySQL；仍要求隔离真实 MySQL）。
- Python 精确版本断言 `test "$(.venv-t01/bin/python --version)" = "Python 3.14.6"` 通过。任务单测：`unittest discover -s scripts/acceptance -p 'test_collect_t02.py'` 7/7；`test_check_evidence.py` 21/21；`test_bootstrap_local_auth.py` 13/13，均退出 0。checker 有 `backend/config.py:190` 未关闭文件 ResourceWarning。`git diff --check` 退出 0。
- 当前 W0/W1a 重采前置真实复验：`check_evidence.py --task T01` 退出 13，缺 T01 raw/local-runtime、清单、当前批次与探针原件；`bootstrap_local_auth.py --verify` 退出 1，`T01 current W0 index is missing or ambiguous`。W1a 失败发生在 DB 写入前。
- 首批/全量证据复验：`collect_t02.py --verify` 退出 1，缺 `evidence/T02/raw/batches.json`；`collect_t02.py --verify-first-batch` 退出 1，T02 raw 目录缺失；`check_evidence.py --task T02` 退出 1，Network/HAR、截图、响应及逐请求日志缺失。当前 T02 批次仍为 0。
- `git check-ignore -v` 确认 T01/T02-1/T02 raw 路径分别命中 `.gitignore:26,29,30`；扫描未发现任何 raw 子目录或私有原件，因而无需外部 handoff。3307 及同 SHA 本地服务未启动、未写数据库；无可运行的 T01/W1a 环境原件可复用。
- 下一步：在固定树先确定实现最终提交 SHA，再按同 SHA 启动/验证受控 MySQL、API/前端并重采 T01（当前授权源与隔离 schema），W0 精确 verify 退出 0 后执行 W1a；不得跳过 W0/W1a 直接跑首批。首批与全量仍未完成，T02 pending，T03～T11 锁定。
- 实现及进度已提交：`11acdacd957b20ca8602a62c047ddf442e4c0cb4`。该提交后只读 MySQL 探针再次确认 127.0.0.1:3307 为 MySQL 8.0.46、DATABASE() NULL、read_only=0；未执行任何 SQL 写入。API/Vite 当前进程属于 `/home/malizhi/ai/agentflow` 主 checkout，未复用；因此本轮没有服务归属证据，T01 仍未通过。

## 2026-11-09 MALI-79 fixed worktree checkpoint

- 固定工作树仍为 `/home/malizhi/multica_workspaces/malizhi-ws-cc3bdf9ad6bd/mali-79-d8ef8a310575/worktree`，分支 `agent/agent/mali-79`，当前 HEAD `2e8c67a84fa4067e8e1994d6b95a1a4934a966c8`；`77b9e559` 是祖先。当前脏文件仅为 TASK 写集内证据索引/验收脚本与测试，加阶段进度及 STATE；没有 T02 原件或批次数据。
- 复核 TASK 原件后按 Python 3.14.6 环境重跑测试：`test_collect_t02.py` 7/7、`test_check_evidence.py` 21/21、`test_bootstrap_local_auth.py` 13/13；三条命令均退出 0。checker 测试输出既有 `backend/config.py:190` ResourceWarning，但测试通过。`git diff --check` 退出 0。此前记录中的 fixture 失败已由现有脏改动修正，不代表本次当前结果。
- W0 精确前置 `check_evidence.py --task T01` 退出 13：缺 T01/raw、T01/local-runtime、原件独立 manifest、当前批次绑定与必需 probe output。W0 不通过，故未进行任何数据库写、未继续 W1a 采集或服务启动。
- 顺序门禁探测：`bootstrap_local_auth.py --verify` 退出 1，报当前 W0 index 缺失/歧义；`collect_t02.py --verify-first-batch` 退出 1，T02 first-batch raw 目录缺失/权限不符；`collect_t02.py --verify` 退出 1，缺 `T02/raw/batches.json`；`check_evidence.py --task T02` 退出 1，缺 T02 raw、Network/HAR、screenshots、responses、request logs 五类证据。MySQL 3307 只读可达但无 schema；没有同 SHA 本 checkout 服务可复用，未使用其它 checkout 的 5173/8000 服务。
- `git check-ignore -v` 对 T01 `originals.manifest.json` 与 T02 `batches.json` 均退出 0，分别命中 `.gitignore:27` 与 `:30`。目前没有文件可移交；未伪造 manifest 或将旧 SHA/静态探针充作成功证据。T02 仍 pending、T03–T11 锁定。
- 断点：当前 HEAD 的同 SHA W0 独立原件/探针缺失，W1a→首批依赖因此不能启动；历史 handoff 绑定旧 SHA，不能复用。现有代码与测试已通过，但首批/全量验收未通过。下一次应在任务允许路径重采 W0 原件与同 SHA 服务探针，W0 精确 verify 通过后才运行 W1a，再启动首批 1–5 个 ID 与定向 verify。
