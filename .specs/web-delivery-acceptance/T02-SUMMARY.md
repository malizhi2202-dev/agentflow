# SUMMARY: T02 - 重取实时 I/B/C 分母并冻结唯一归属

## MALI-90 最新续跑结论（2026-11-09 · HEAD `cd34650d992279c6444e8fa7b7d2f616cd2fa88d`）

本轮提交 T01 只读日志 mode 校验修复 `cd34650d` 后，在该 HEAD 重采并通过 W0：MySQL 只读探针成功/写入 1142 拒绝、同 SHA API HTTP 200（`consistent=false` 原样保留）、日志 0400 写拒绝，6 件原件独立 manifest；精确 T01 checker 退出 0。随后 W1a/T02-1 精确链退出 0（22/22 单测、五身份登录及 `/me`、认证 OpenAPI 200、匿名 401）。

T02 当前 SHA 受控 OpenAPI 为 222 paths / 275 method/path，与批准 I 集合缺失 0、新增 0；运行时 route table 核对 275 个 I 的 owner/module 无差异。Chromium 根页探针 HTTP 200、164 响应、0 失败，但没有逐身份逐页 B/C 实采，因此不计为业务批次。T02 精确链的两组单测 5/5、18/18 通过；`collect_t02.py --verify` 退出 1（缺 `raw/batches.json`），`check_evidence.py --task T02` 退出 1（唯一缺口 `t02_batch_manifest_missing`），`git diff --check` 退出 0。

T02 实时 I/B/C 持久批次、五身份 B/C 分母、逐行批次映射、70 件原件来源/重采链和 clean-checkout 复验尚缺；因此 T02 pending，T03～T11 锁定。指定修复提交 `5e44fc2b` 仍不是当前 HEAD 祖先，未伪报。详细证据与续跑步骤见 `T02-PROGRESS.md` 本节。

## 本轮自检与实际边界

- R1.8：已查阅 L-002/L-014，仍适用；W0/W1a 使用本轮隔离 schema 与同 SHA 证据，未用旧 SHA/共享 schema/静态矩阵代替实测。指定修复提交非当前 HEAD 祖先，已如实记录。
- 实时 I：OpenAPI 275/275，FastAPI route owner/module 对账无差异。B/C：只有基础页和 owner 导航诊断探针；owner 页内容显示无权限，故不计业务批次。`raw/batches.json` 缺失，checker 报 `t02_batch_manifest_missing`，不满足批次和逐行映射判据。
- 敏感与边界：当前 T02 原件在忽略 raw 目录，文件 0600、目录 0700；已有敏感扫描通过。原件链只有部分探针，尚未覆盖要求的 70 件完整来源/重采映射，clean-checkout 同 SHA 复验未运行。
- 自检结论：仅改父 TASK 已授权的进度/摘要/证据索引与 STATE；无 REQUIREMENT/DESIGN 修改，无超写集 tracked 改动。`git diff --check` 退出 0。T02 未完成，不发验收门，issue 保持 in_progress。

## MALI-90 当前续跑结论（2026-11-09 · HEAD `c25d16a40d76bf69d586bcacb958049dfdf68d87`）

本轮重建 Python 3.14.6 私有环境并安装依赖，在本机隔离 MySQL 新建 schema，启动并停止了当前 checkout 的本地 API。W0 生成 6 件私有原件及 SHA-256 manifest；只读数据库主体 SELECT 成功、写入返回 1142，API 健康 HTTP 200，但 `consistent=false` 按原样保留。T01 精确 checker 退出 1：本地日志写权限探针未证明只读，故 W0 未通过，不运行 W1a/T02-1 或 T02 实时批次。T02 实时 I/B/C 批次仍为 0，owner/用例/资源分区、T02 原件哈希链、敏感扫描及同 SHA clean-checkout 复验均未完成，T02 pending，T03～T11 锁定。

指定修复提交 `5e44fc2b60a8d76e5e28460177fe63d154857801` 不是当前 HEAD 祖先；没有伪报祖先关系。完整阻断证据与下一步见 `T02-PROGRESS.md` 的本节。L-002/L-014 已查阅且仍适用；未使用旧 SHA、其他 checkout 或静态分母抵扣本轮验收。

> **最新恢复判定（2026-11-09，实际 checkout `e3934ac17854f0573021e86b5d34c57b1d797ad0`）**：本轮未通过 T02。具体命令和退出码见文末「MALI-90 当前 checkout 复核」；T02 实时批次仍为 0。下方历史执行记录绑定此前 HEAD，不作为本轮通过证据。

## MALI-90 当前续跑结论（2026-11-09 · HEAD `92f3084e51e8eb793fa0956f085f747317d4ec1a`）

本轮在新隔离 schema `wda_t01_m90_92f3084e` 重新完成 W0/T01 与 W1a/T02-1 前置。Python 3.14.6 私有环境及依赖安装成功；MySQL 8.0.46 的本任务 schema 初始化 38 个迁移。W0 实测只读 SELECT 成功、同主体写入错误码 1142、当前 checkout API `/api/health` HTTP 200 且 `consistent=true`、服务 PID/cwd/HEAD/schema/DB 会话归属已记录、本地日志读成功而写失败；独立清单核对 6 件原件，精确 `check_evidence.py --task T01` 退出 0。随后 T02-1 真实五身份登录与 `/me`、认证 OpenAPI 200、匿名 401；测试 22/22，`bootstrap_local_auth.py --verify` 退出 0。

T02 本身仍未满足完成条件：实时 I/B/C 分母和业务批次均为 0，唯一 owner/确切用例/资源分区未冻结，T02 原件哈希链与同 SHA clean-checkout T02 复验缺失。`collect_t02.py --verify` 退出 1（缺 `evidence/T02/raw/batches.json`）；`check_evidence.py --task T02` 退出 1（缺 T02 raw、Network/HAR、截图、响应、逐请求日志）；T02 两组单测 5/5、16/16 通过，`git diff --check` 退出 0。故状态仍为 pending，不得释放 T03～T11。

详细命令、stderr 摘要和续跑动作见 `T02-PROGRESS.md` 的 2026-11-09 MALI-90 记录。L-002/L-014 已查阅且仍适用；没有复用旧 SHA、其他 checkout 或静态 275/254/44 证据。登记远端、`./logs` 和保留期限仍为 NOT_VERIFIED。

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
# 2026-11-09 MALI-90 续跑结果（T02 未完成）

## 当前结果

W0/T01 与 W1a/T02-1 已在最终 HEAD `ff4318b549ce22f60e9e36dc7cd765582168afa2` 按序复验通过。W0 使用本任务隔离 MySQL schema `wda_t01_m90_ff4318b5`：只读 SELECT 成功、写探针返回 1142；同 SHA API 健康 HTTP 200，服务进程 cwd/HEAD/数据库会话归属已留私有原件。独立清单 6/6；目录 0700、原件 0600。W1a 五身份登录及 `/me`、认证 OpenAPI 200、匿名 401；单测 22/22。

T02 尚未开始实时业务采集：I/B/C 实时批次 0，owner 尚未按实时分母冻结；T02 HAR/Network、截图、响应和逐请求日志原件、受控原件哈希链及 clean-checkout T02 复验均缺。静态 275/254/44 不计作实时分母。T02 保持 pending，T03～T11 锁定。

## 命令与验证结果

```text
Python 环境：Python 3.14.6；backend/requirements.txt 安装成功。
W0：test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6" && .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01 && git diff --check
结果：退出 0；输出 T01 W0 local MySQL and service evidence: PASS / T01 W0 evidence check passed。
W1a：版本检查 + test_bootstrap_local_auth.py（22/22）+ bootstrap_local_auth.py --verify + 索引存在 + T02-1/T02 ignore 检查 + git diff --check
结果：各段退出 0；五身份登录、/me、认证 OpenAPI 200、匿名 401。首次探针报 MySQL 1054 Unknown column 'value'；仅在本任务 schema 增列并重跑后通过。
R7.3 停止：`rg -n ... frontend/package.json` 读取了不在 TASK read_files 的路径；另执行浏览器缓存路径探测，工作区外访问。发现后立即停止，未继续读取文件内容/探测浏览器依赖。
T02 collect/checker 与 clean-checkout T02 verify：未运行（R7.3 停止；当前无实时批次）。
```

## 改动与边界

- 已提交脚本/测试修复：`7404906c`、`ff4318b5`。最终 tracked 未提交 diff 仅 `evidence/01-env.md`、`evidence/02-1-auth.md`，均在获准写集内；`git diff --check` 退出 0。没有修改 REQUIREMENT/DESIGN 或产品代码。
- 任务给定的 MALI-86 原提交 `5e44fc2b60a8d76e5e28460177fe63d154857801` 不是当前 HEAD 祖先；批准 TASK 基线与指定前置提交均为祖先。对 MALI-86 交付的文件变更做了授权范围内的代码恢复/对齐，但未声称原始 SHA 满足祖先条件。
- L-002/L-014：已查阅，仍适用；隔离 MySQL 与同 SHA 新原件，不以静态数量、旧 SHA 或其他 checkout 替代。
- ponytail：沿用现有 bootstrap/collector/checker 与 MySQL/Python 标准库路径，无新增依赖；阶梯 rung 2。

## 阶段结论

R7.3 触发后已停止：需要父负责人裁定是否将前端依赖元数据/浏览器运行路径纳入合法读集。尚无实时 I/B/C 批次、T02 验收或 clean-checkout 证据；不发验收门，不释放 T03～T11。

## MALI-90 当前 checkout 复核（2026-11-09）

- L-002/L-014：已查阅，仍适用；本轮只读探针见 `127.0.0.1:3307` 的 MySQL 8.0.46，未以端口监听或 root 连接推断隔离 schema/权限通过。
- 前置：批准 TASK `c3321d67` 与 `95beed4c` 为祖先；MALI-86 修复 `5e44fc2b` 非祖先。尝试 cherry-pick 得到空补丁并跳过，当前四个授权脚本/测试补丁已存在；未改写历史或伪报祖先成立。公开 T01/W1a 索引仍绑定 `92f3084e`，本轮私有原件及 manifest 缺失。
- Python 3.14.6 venv 与后端依赖安装成功。T01 checker：退出 4，缺 T01 raw/local-runtime、独立清单和探针原件。W1a bootstrap verify：退出 1，缺 T01 独立清单。
- 精确 T02 verify：`test_collect_t02.py` 5/5 退出 0；`test_check_evidence.py` 16/16 退出 0（有既有 ResourceWarning）；`collect_t02.py --verify` 退出 1（T01 manifest 缺失）；`check_evidence.py --task T02` 退出 1（缺 T02 raw、Network/HAR、截图、响应、逐请求日志）；`git diff --check` 退出 0。
- 实时批次/owner/资源分区/用例冻结/哈希链/脱敏/clean-checkout：本轮均未完成。无 T02 业务批次或实时分母；除 SUMMARY、PROGRESS、STATE 外未修改 tracked 文件，T03～T11 继续锁定。
- 下一步：按 W0→W1a→W1b 顺序在此 checkout 重采同 SHA 私有原件并通过前置 verify；之后再采实时 I/B/C 数据。其他 checkout 的记录和原件均不抵扣。
