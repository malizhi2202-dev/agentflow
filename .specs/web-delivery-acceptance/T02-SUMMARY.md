# SUMMARY: T02 - 重取实时 I/B/C 分母并冻结唯一归属

- **Change ID**: web-delivery-acceptance
- **Task ID**: T02
- **完成时间**: 2026-11-08 22:46 Asia/Shanghai（T02 未完成；当前执行轮记录断点）
- **AI 角色**: Dev

## 做了什么

本轮按 MALI-88 将 MALI-86 修复提交 `5e44fc2b60a8d76e5e28460177fe63d154857801` 合入当前执行分支，生成 HEAD `7525acaa0fb527c10bf937424e16bb418369948b`；正式 TASK 基线 `4e15a22f`、父任务提交 `95beed4c`、修复提交均可在当前历史中核验。当前 Python 私有 venv 为 3.14.6，依赖安装成功。旧 W0/W1a 证据绑定 `b74e4848`，当前 checkout 没有 T01/T02-1/T02 私有原件；严格按顺序在当前 SHA 重采时，T01 checker 退出 5，报 T01 raw/local-runtime、独立 manifest、当前批次/MySQL 绑定及必需探针原件缺失。因此本轮 W1a 与 T02 live 采集均为 `NOT_RUN`，实时 I/B/C 批次仍为 0，T02 pending、T03～T11 锁定。L-002/L-014 已查阅，仍适用：不复用其他 checkout/旧 SHA 原件、共享或已迁移 schema、SQLite 或静态分母。

### MALI-88 当前执行尝试（2026-11-08 22:46）

- 合并提交：`7525acaa0fb527c10bf937424e16bb418369948b`；包含 MALI-86 修复提交 `5e44fc2b60a8d76e5e28460177fe63d154857801`。TASK 基线 `4e15a22f`、`95beed4c` 均为祖先。为解决并行分支冲突，保留当前分支的 T02 进度与状态文档，纳入修复提交的脚本和测试。
- 环境：Python 3.14.6；任务私有 venv 已建立，`backend/requirements.txt` 安装成功。四组 T01/T02-1/T02 raw/local-runtime ignore 规则均由 `git check-ignore -v` 确认。
- 顺序前置：`.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` → exit 5；输出缺少当前 checkout 的 `T01/raw`、`T01/local-runtime`、独立 manifest、批次/schema 绑定与必需 probe 原件。当前 3307 MySQL 只读探针只证明服务可达（MySQL 8.0.46、`root@localhost`），没有用它折算 W0 通过；未改库、未启动服务。
- 当前 W1a/T02 精确检查组件：`test_collect_t02.py` 5/5 exit 0；`test_check_evidence.py` 21/21 exit 0（有既有 `backend/config.py:190` ResourceWarning）。因 W0 未通过，未执行 W1a `bootstrap_local_auth.py --verify`。
- `collect_t02.py --verify` → exit 1，stderr 摘要：`T02 W1a handoff blocked: T01 batch index is missing, ambiguous, or from a different checkout`。`check_evidence.py --task T02` → exit 1，报告缺少 T02 raw、Network/HAR、截图、响应、逐请求日志。`git diff --check` → exit 0。
- live I/B/C 批次：0；W1a 和 T02 未执行，B/C 动作为 `NOT_RUN`；远端、`./logs` 与登记保留期限 `NOT_VERIFIED`；健康 `consistent` 无当前 SHA 响应，未推断。
- 下一步：只在此执行分支从当前 HEAD 重采 W0 的隔离 MySQL/API/受限日志探针与独立私有 manifest；T01 精确 verify exit 0 后重采并复验 W1a；两项均 exit 0 后才开始最多 5 ID 的 T02 live 批次。

在当前执行 checkout `b74e48480349aeab80b9771a3bfb1c7bedad20b3` 上修正 W1a 对本轮授权来源、代码内容标识与最终执行 HEAD 的前置校验，并增加错误来源/伪造摘要零副作用负例。使用登记的 `127.0.0.1:3307` 新建本任务隔离 schema，重新采集 W0 只读 SELECT、写拒绝、同 SHA API 健康及 datasource 关联、私有日志只读探针；T01 精确 verify 通过。五类合成身份真实登录与 `/me` 均为 200，认证 OpenAPI 为 200、匿名为 401，W1a 精确 verify 通过。T02 尚未采集实时 I/B/C 分母；当前 T02 collector 仅能验证 `raw/batches.json`，本轮该文件及五类所需 Network/HAR、截图、响应和逐请求日志不存在，因此 T02 保持 pending，T03～T11 锁定。历史 `02-denominator.md` 不作为本轮数据。

## 改动文件

| 文件 | 性质 | 说明 |
|---|---|---|
| `scripts/acceptance/bootstrap_local_auth.py` | 修改并提交 | 按批准授权源、代码内容标识、最终 HEAD、独立原件清单校验 W0 后才允许数据库写入 |
| `scripts/acceptance/check_evidence.py` | 修改并提交 | 更新授权来源绑定与 W0 有限结论校验；不将 W0 evidence check 写成全部 AC PASS |
| `scripts/acceptance/test_bootstrap_local_auth.py` | 修改并提交 | 覆盖本轮批次格式、有限 W0 结论、错误来源 ID/伪造摘要拒绝及旧批次优先拒绝 |
| `scripts/acceptance/test_check_evidence.py` | 修改并提交 | 更新授权来源脱敏扫描用例 |
| `.specs/web-delivery-acceptance/evidence/01-env.md` | 修改 | 当前 HEAD W0 脱敏索引与六件原件哈希清单索引 |
| `.specs/web-delivery-acceptance/evidence/02-1-auth.md` | 修改 | 本轮五身份与认证 OpenAPI 脱敏结果 |
| `.specs/web-delivery-acceptance/T02-SUMMARY.md` | 修改 | 当前断点记录 |
| `.specs/web-delivery-acceptance/T02-PROGRESS.md` | 修改 | 当前断点与续跑条件 |

实现提交：`b74e48480349aeab80b9771a3bfb1c7bedad20b3`。本轮没有修改 `REQUIREMENT.md`、产品认证代码或 DB schema/migration。

## verify 输出

```text
$ test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6" && .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'
Ran 15 tests ... OK

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01 && git diff --check
T01 W0 local MySQL and service evidence: PASS
T01 W0 evidence check passed: only W0 evidence was evaluated.

$ test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6" && .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py' && .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify && test -s .specs/web-delivery-acceptance/evidence/02-1-auth.md && git check-ignore -q .specs/web-delivery-acceptance/evidence/T02-1/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T02/raw/probe.har && git diff --check
Ran 15 tests ... OK
T02-1 auth probe: five synthetic identities login and /me PASS; authenticated OpenAPI 200; anonymous OpenAPI 401
exit_code=0
```

```text
$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py'
Ran 4 tests ... OK
$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'
Ran 16 tests ... OK
$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/collect_t02.py --verify
T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json
exit=1
$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T02
BLOCKED .../T02/raw: raw_evidence_directory_missing
BLOCKED .../T02/raw: network_and_har_evidence_required
BLOCKED .../T02/raw: screenshots_evidence_missing
BLOCKED .../T02/raw: responses_evidence_missing
BLOCKED .../T02/raw: request_logs_evidence_missing
T02 evidence check blocked: 5 issue(s); values were not emitted.
$ git diff --check
exit=0
```

首次 W1a verify 因 `01-env.md` 缺少解析器要求的 `隔离 schema` 标记退出 1；补齐当前索引标记后，W0 与完整 W1a 精确命令均退出 0。T02 精确命令在 `collect_t02.py --verify` 处退出 1；后续 checker 单独执行仍列出上述五类缺口。stderr 摘要：仅缺失 T02 批次与受限原件，无服务端错误或认证失败。

## 阶梯判定

```text
- 停点：rung 2，复用仓库已有 W0 checker、W1a bootstrap 和 T02 denominator/checker；没有新增依赖。
- L-002：已查阅；不依赖偶然存在的历史 schema，本轮只在新建隔离 schema 中写合成 marker/身份。
- L-014：已查阅；W0 使用真实 MySQL 8.0.46 与同 checkout API，不以 SQLite 替代；本任务无 schema 变更。
- 砍掉的投机需求：未补产品行为或猜测缺失的实时分母。
- 新增 ponytail 标记：无。
```

## 6 维自查

```text
R1 认知过载：校验保持在现有 helper；未新增大型函数。
R2 变更传播：变更限于两个验收脚本及其直接测试。
R3 知识重复：复用 checker 中原有哈希与扫描实现。
R4 偶然复杂：未新增依赖或长期扩展点。
R5 依赖方向：脚本只读取任务工件与 Git 元数据。
R6 领域命名：按 authorization source、code content hash、execution SHA 命名。
```

## 越界检查（R6.5）

- MALI-79 声明 tracked 写集：十项；实现提交仅改其中四个脚本/测试文件。
- 当前证据增量仅涉及 `evidence/01-env.md`、`evidence/02-1-auth.md` 和任务要求的 SUMMARY/PROGRESS 工件；无产品代码、需求或设计文件改动。
- `git diff --check` 退出 0；未提交跨任务写入。

## 决策与偏离

- T02 不通过，不发验收门，不释放 T03～T11。实时 I/B/C 批次为 0，唯一 owner 未冻结。
- W1a 精确 verify 通过，但正式契约还要求独立 T02-1 私有原件清单；当前 bootstrap 仅生成 `auth-results.json`、凭据文件及 audit log，未生成该清单。该缺口与 T02 `batches.json`/原始证据缺口需在后续授权写集内补齐并重采。
- 当前 MySQL、API 服务均由本任务自建或本地登记实例提供；没有使用其他 checkout 的服务。登记远端、项目 `./logs`、保留时限维持 `NOT_VERIFIED`；未运行的 B/C 功能操作记 `NOT_RUN`。

## 完成判定

- T02 完成：否；TASK 维持 pending。
- 下一步：补齐 T02-1 独立私有原件清单闭环后，运行同 checkout 的实时 OpenAPI 与浏览器分母采集；每批最多 5 ID，持久记录并扫描原始件，再执行完整精确 verify 与同 SHA 干净检出复验。
