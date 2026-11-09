# SUMMARY: T01 · W0 当前执行检出隔离环境与原件复验

- **Change ID**: web-delivery-acceptance
- **Task ID**: T01
- **完成时间**: 2026-11-07 22:26 +08:00
- **AI 角色**: Dev

## 做了什么

核对当前分支 `agent/agent/mali-79` / SHA `e3bdb7a677ca78c6785b2cb68053112a9a860898`。该 SHA 下没有可恢复的 T01 私有原件；已有 `01-env.md` 历史声明绑定其他 SHA，故未复用为本轮结果。按已批准 W0 写集在登记授权的本机 `127.0.0.1:3307` 隔离 schema 重采 MySQL 只读、服务健康/归属和本地日志权限证据，生成独立 `originals.manifest.json`，逐件记录相对路径、字节数与 SHA-256；公开索引只留脱敏信息。首轮 checker 发现服务启动日志一行含 cookie 类敏感数据，未在输出中暴露值；从受限采集日志中剔除该行后重建 manifest 并复验通过。随后按要求复验 T02-1：11 项单测与真实五身份认证流程通过。T02 仍 pending：没有实时分母批次原件，本轮 T02 checker 明确报缺 Network/HAR、截图、响应和请求日志，未宣称 T02 通过。

## 改动文件

| 文件 | 性质 | 说明 |
|---|---|---|
| `.specs/web-delivery-acceptance/evidence/01-env.md` | 修改 | 当前 SHA 的脱敏 W0 索引；登记远端与 `./logs` 保持 NOT_VERIFIED |
| `.specs/web-delivery-acceptance/evidence/T01/raw/**/*` | 私有运行原件 | 本机 MySQL 探针、当前 SHA 服务健康/归属；目录 0700、文件 0600；被 ignore，不入 Git |
| `.specs/web-delivery-acceptance/evidence/T01/local-runtime/**/*` | 私有运行原件 | 只读日志探针及独立 SHA-256 manifest；被 ignore，不入 Git |
| `.specs/web-delivery-acceptance/T01-SUMMARY.md` | 新增 | 本摘要 |
| `.specs/web-delivery-acceptance/evidence/02-1-auth.md` | T02-1 复验产物 | 按 T02-1 自身 write_files 由其 verify 更新；当前 SHA 五身份真实结果 |

任务私有 Python 环境：`.specs/web-delivery-acceptance/.venv-t01`（被 ignore），未纳入原件 manifest 或 Git。

## 环境与安装

- Python：3.14.0；venv 创建：`python3.14 -m venv .specs/web-delivery-acceptance/.venv-t01`，退出码 0。
- 安装命令：`.specs/web-delivery-acceptance/.venv-t01/bin/python -m pip install -r backend/requirements.txt`，退出码 0。实际关键版本：FastAPI 0.162.1、SQLAlchemy 2.1.8、PyMySQL 2.2.8、Uvicorn 0.54.0、Pydantic 2.14.3、httpx 0.28.1、argon2-cffi 25.1.0。
- 隔离 schema：`wda_t01_m79_e3bd`；只写本任务自有 schema 与 synthetic marker。SELECT 退出码 0；专用只读用户 INSERT 被 MySQL 1142 拒绝。当前 checkout 的 API 独立启动于 `127.0.0.1:18079`，`/api/health` HTTP 200，活动服务 DB 会话 3，cwd/SHA/schema 已记入受限证据，运行进程已停止。
- 保留期限：2026-11-21 或 T11 完成（较早者）。健康体中的 `consistent=false` 如实保留，不视为通过。

## verify 输出与最终顺序复验记录

以下是前一执行轮记录的原始命令输出摘要。该轮 W0 与 T02-1 使用 SHA `e3bdb7a677ca78c6785b2cb68053112a9a860898`，不代表当前 `b800929e2cda32bef314ce60bd56d7146877e9f6` 已完成同 SHA 干净检出复验。此前报告中的“最终顺序复验退出 0”只描述原执行轮结果；在本复核工作树，T01 私有目录与 `.venv-t01` 均不存在，不能重新核验原件或复现这些结果，故 W0/W1a 的公开门状态保持 pending，直到原件交接并在声明 SHA 上复验。

```text
$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01
T01 W0 local MySQL and service evidence: PASS
T01 W0 evidence check passed: only W0 evidence was evaluated.
W0_check_exit=0

$ git diff --check
git_diff_check_exit=0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'
Ran 11 tests
OK
T02-1_unit_exit=0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify
T02-1 auth probe: five synthetic identities login and /me PASS; authenticated OpenAPI 200; anonymous OpenAPI 401
exit_code=0
T02-1_auth_verify_exit=0
顺序复验命令（原执行轮，W0 最终 manifest 更新后）：
1. `.specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'`
2. `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify`
3. `test -s .specs/web-delivery-acceptance/evidence/02-1-auth.md`
4. `git check-ignore -q .specs/web-delivery-acceptance/evidence/T02-1/raw/probe.har`
5. `git check-ignore -q .specs/web-delivery-acceptance/evidence/T02/raw/probe.har`
6. `git diff --check`
7. `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`

原执行轮上述各步依次退出码均记录为 0；步骤 1 输出 `Ran 11 tests / OK`，步骤 2 输出“五身份 login 与 /me PASS；authenticated OpenAPI 200；anonymous OpenAPI 401”，步骤 7 输出 `T01 W0 local MySQL and service evidence: PASS` 与 `T01 W0 evidence check passed: only W0 evidence was evaluated.`。原执行轮记录最终 T02-1/W0 顺序结果为 0。当前复核工作树无法重跑该链：T01 私有原件、独立 manifest 和 venv 均未随工作树提供，因此该历史结果不作为当前 SHA 的复验。

$ test -s .specs/web-delivery-acceptance/evidence/02-1-auth.md; git check-ignore -q .specs/web-delivery-acceptance/evidence/T02-1/raw/probe.har; git check-ignore -q .specs/web-delivery-acceptance/evidence/T02/raw/probe.har; git diff --check
T02-1_evidence_present_exit=0; T02-1_ignore_exit=0; T02_ignore_exit=0; T02-1_diff_check_exit=0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py'
Ran 4 tests
OK
T02_collector_tests_exit=0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'
Ran 13 tests
OK
T02_checker_tests_exit=0

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/collect_t02.py --verify
T02 evidence missing: .specs/web-delivery-acceptance/evidence/T02/raw/batches.json
T02_collector_verify_exit=1

$ .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T02
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: raw_evidence_directory_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: network_and_har_evidence_required
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: screenshots_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: responses_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: request_logs_evidence_missing
T02_evidence_check_exit=1
```

## 本轮复核（当前交付 SHA）

- 当前 `HEAD`：`2e043e07d00de50e00b7af844628dde64a96aa3a`。本检出不存在 `evidence/T01/raw`、`evidence/T01/local-runtime`、独立 manifest 或既有 venv 原件；已按用户要求新建 Python 3.14 venv，但未能恢复历史原件。
- `127.0.0.1:3307` 有 MySQL 监听；无凭据 `mysqladmin --protocol=tcp -h127.0.0.1 -P3307 ping` 返回 `Access denied ... (using password: NO)`。未读取凭据或操作该实例，无法据此创建本任务隔离 schema、服务证据或逐件清单。
- 实际命令：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`；退出码 **5**。输出：

```text
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime/originals.manifest.json: t01_independent_original_manifest_missing_or_invalid
BLOCKED .specs/web-delivery-acceptance/evidence/01-env.md: t01_w0_evidence_marker_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_required_probe_output_missing
```

- W0 未通过，按顺序门禁未运行 T02-1 精确 verify；W0/W1a/T02 均保持 pending。索引中各项显式标记 PENDING，未伪造 checker 要求的 PASS 证据。

## 6 维自查

- **R1 认知负担**：本次只改两份验收文档，段落分别记录顺序命令/输出、公开门状态与缺失证据，不增加代码路径或抽象；当前工作树缺原件这一限制已前置说明。
- **R2 变更传播**：核对当前 diff 的改动仅为 T01 摘要与 W0 索引；没有改 T02 分母、任务源、产品模块或其它任务产物，符合本轮文档纠正范围。
- **R3 知识重复**：没有复制实现逻辑；把原有分散的最终退出码改为有序 verify 清单及各步骤的已记录结果，说明其历史执行 SHA，避免重复声称当前复验。
- **R4 偶然复杂度**：本次没有新增代码、依赖或验证工具；保留现有结构，仅补完整复验步骤和状态解释。
- **R5 依赖方向**：不涉及导入、模块依赖或运行时边界；本轮在当前 SHA 重建任务私有 Python 3.14 venv 并安装 backend requirements，详见下方本轮复核记录。
- **R6 领域准确性**：区分“原执行轮 T02-1 命令通过”与“W1a 同 SHA 干净检出门仍 pending”；公开索引保留未验证状态，不把历史 SHA 结果表述为当前通过。
- **经验复核**：已查阅 L-002，本摘要记录隔离 schema 与服务探针的历史结果；已查阅 L-014，MySQL 结果没有用 SQLite 替代。当前复核缺少同 SHA 私有原件，故不重试历史成功结论，也不将其升级为当前证据。

## MALI-99 开发续跑（冻结前记录）

- **本轮结论**：W0/T01 仍待最终 SHA 的真实采集与受限交接；未复用任何旧 SHA 原件，也未声明 W0 通过。T02 保持 pending，实时业务批次 0。
- **已纳入基线**：合入 `1454299d` 校验器修订及 `4675985f` Task 门修订；其后在授权写集内调整校验器，使公开索引只提供待验状态、代码内容标识与 handoff 定位，最终 SHA、端口、schema、批次和通过结果须由受限 manifest/probe 绑定。当前尚未冻结最终源码 SHA。
- **稳定代码内容标识**：`068da8cdf1d366a0d5d251ae9ebe841798280afb66d51b7bad4d430816e87e4c`（`git ls-tree -r HEAD -- backend frontend scripts .gitignore | sha256sum`；校验器与回归测试已提交，后续仅改 `.specs/` 跟踪输出）。
- **Python 环境**：Python 3.14.6；以 `python3.14 -m venv .specs/web-delivery-acceptance/.venv-t01` 建立私有可重建环境，依赖由 `backend/requirements.txt` 安装。结束前须清理该被忽略环境并确认 `test ! -d .specs/web-delivery-acceptance/.venv-t01` 退出 0。
- **回归**：`.specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'` → `Ran 25 tests / OK`；`git diff --check` → 退出 0。加入覆盖公开索引仅待验/定位、稳定代码内容标识、最终源码与服务 SHA、实际 loopback 端口和 MySQL datasource 绑定，以及 3307、PostgreSQL、跨实例/SHA、缺少私有 PASS 回执的拒绝用例。
- **阶梯与 6 维自查**：该校验属于 T01 `done` 必需能力；复用现有 checker/标准库 hashlib 与 git 命令，无新依赖。R1 函数职责限定为稳定标识和绑定校验；R2 改动只在声明写集；R3 不复制 datasource 解析；R4 不新增框架或通用层；R5 无反向依赖；R6 用 `code_content_sha256`、`service_sha`、`w0_status` 表达领域绑定。无未接受的 Major 项。
- **MySQL 边界**：`ss -ltnp '( sport = :3307 )'` 显示既有 `mysqld` PID 989 监听；不连接写入、不停止、不改配置。尚未在本轮启动自建 MySQL 或创建 schema；W0 实际 datasource、健康及只读权限探针均待执行。
- **Lessons（R1.8）**：已查阅 L-002；本轮使用独立 schema/真实任务实例，不依赖仓库里碰巧存在的已迁移库，故不重试共享库路径。已查阅 L-014；本轮仍要求真实 MySQL，不以 SQLite 测试替代方言证据。
- **越界检查（R6.5）**：本轮跟踪改动限于 `T01-SUMMARY.md`、`evidence/01-env.md`、`scripts/acceptance/check_evidence.py`、`scripts/acceptance/test_check_evidence.py`，均在 MALI-99 与 T01 授权写集内；`STATE.md` 未修改。
- **受限交接**：公开索引定位到项目受限目录 `.specs/web-delivery-acceptance/evidence/T01/handoff/`。当前无本轮 raw/manifest/probe，待最终 SHA 采集、逐件核验、持久交接及同 SHA 干净检出复验完成后，只在受限 handoff 与 issue 回执记录动态结果。

## 越界检查（R6.5）

```text
T01 write_files：01-env.md、T01/raw、T01/local-runtime、check_evidence.py、必要时 .gitignore；另按 T02-1 verify 写入该 task 已声明的认证证据。
实际 tracked diff：01-env.md、02-1-auth.md、T01-SUMMARY.md；私有原件/venv 均被 ignore。
未修改校验器、.gitignore、TASK、需求/设计或产品代码。T02 分母与状态未改；越界：0。
```

## 最新续跑（2026-11-07 23:30 +08:00；当前 SHA `6ea7bb23334165287efd178f956291bab0630547`）

- 已查阅 L-002：本次不依赖预存迁移库，拟从本任务新建独立 MySQL 实例；已查阅 L-014：MySQL 是必需方言，不用 SQLite 替代。当前分支 `agent/agent/mali-79`；未读取或复用监听于 127.0.0.1:3306/3307 的服务或凭据。
- Python：`python3.14 --version` → `Python 3.14.0`；任务私有安装命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python -m pip install -r backend/requirements.txt` 退出 0，含 PyMySQL 1.2.3、SQLAlchemy 2.1.8、FastAPI 0.162.1、Uvicorn 0.54.0。venv 位于被 ignore 的任务路径。
- MySQL 能力探测：`/usr/sbin/mysqld --version` → `8.0.46-0ubuntu0.22.04.4`；`/usr/bin/mysql --version` 可用；`command -v docker/podman/nerdctl`、`mysql_install_db` 均无结果。监听探测仅发现既存 3306/3307，不尝试连接。
- 新实例初始化尝试：`/usr/sbin/mysqld --no-defaults --initialize-insecure --basedir=/usr --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-data" --user=malizhi`。数据目录不存在时仍失败，退出 1；关键 stderr：`Can't create directory '.../evidence/T01/local-runtime/mysql-data/' (OS errno 13 - Permission denied)`，随后 MySQL 报 `designated data directory ... is unusable`。这是本任务私有路径内的失败，不推断具体系统策略原因；未改共享 MySQL 配置或尝试提权。
- 当前 W0 checker 命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 退出 3，脱敏输出为：`t01_independent_original_manifest_missing_or_invalid`、`t01_w0_evidence_marker_missing`、`t01_required_probe_output_missing`。由于私有 MySQL 未能初始化，未生成或伪造 W0 探针、原件、manifest；W0/W1a/T02 均 pending，T03～T11 仍锁定。
- `git diff --check` 退出 0。继续条件：需协调裁决本机 mysqld 在工作区私有 datadir 返回 errno 13 的可行隔离启动方式；现有探测结果不等同于只因 3307 凭据失败而停车。

本次复投修订的 `git diff --name-only` 输出为 `.specs/web-delivery-acceptance/T01-SUMMARY.md` 与 `.specs/web-delivery-acceptance/evidence/01-env.md`；均在 T01 已批准文档写集内。`git diff --check` 退出码 0。私有原件未复制自其他 SHA 的 worktree；已发现的 sibling 原件 manifest 绑定 SHA `1e8ab671`，不满足本次 T01 的 `e3bdb7a6` / 当前 `b800929e` 同 SHA 复验要求。

## 阶梯判定 / 数据库迁移 / 破坏性变更

不涉及生产代码、依赖清单、schema migration、破坏性变更；本地测试 schema 是隔离的任务自有数据。

## 遗留与状态

- 原执行轮记录 T01 本地替代 W0 校验通过；登记远端、`./logs` 仍为 NOT_VERIFIED。当前复核工作树无 T01 私有原件/manifest，当前 SHA 的独立重验尚未完成。
- 原执行轮记录 T02-1 命令通过；同 SHA 干净检出复验缺证，W1a 保持 pending。
- T02 尚未采集 live I/B/C 批次；历史 `collect_t02.py --verify` 与 T02 evidence checker 失败，T02 保持 pending，T03～T11 锁定。**下一步先在当前执行 SHA `2b2d5596fe6e5fd5abef968930065fbe0c84b32a` 解决新建隔离 MySQL 的本机连接/授权前置并重采 T01 原件和独立 manifest**；逐件核权限、路径、字节数、SHA-256 与敏感信息扫描，W0 checker 退出 0 后再按 TASK 顺序跑 T02-1 精确 verify。仅 W0 与 W1a 同 SHA verify 均退出 0，且原件可在受控复核检出核验后，才请原四席复投；未复投通过前不得开始 T02 实时分母采集。

## 2026-11-07 当前执行 SHA W0/W1a 前置补齐

- 执行分支 `agent/agent/mali-79`，选择 SHA `2b2d5596fe6e5fd5abef968930065fbe0c84b32a`；`95beed4c`、`c3321d67`、`9eba4c2e` 均为祖先（各 `git merge-base --is-ancestor` 退出 0）。文档更新前 `git diff --quiet` 退出 0，tracked checkout 干净；根 `STATE.md` 仍指向旧 HEAD，T01 专用 PROGRESS 不存在，接续上下文见 `.specs/web-delivery-acceptance/T02-PROGRESS.md`。
- L-002、L-014 已查阅，本次差异是只在本轮 SHA 绑定的新鲜隔离服务/schema 重采；不复用旧 SHA 原件/manifest、历史输出或主服务。当前本机 3307 已有 `mysqld` 监听；无凭据只读探测 `mysqladmin --protocol=tcp -h127.0.0.1 -P3307 ping` 返回 `Access denied ... (using password: NO)`，未读取凭据、未改写该实例，也未伪造隔离 MySQL 证据。
- `.specs/web-delivery-acceptance/.venv-t01` 由 `python3.14 -m venv .specs/web-delivery-acceptance/.venv-t01` 创建，退出 0；目录设为私有并被 `.gitignore` 忽略。安装命令 `.specs/web-delivery-acceptance/.venv-t01/bin/python -m pip install -r backend/requirements.txt` 最终退出 0（首次联网解析被 DNS 超时取消；批准联网重试后成功）。解释器 `Python 3.14.0`；FastAPI 0.162.1、SQLAlchemy 2.1.8、PyMySQL 1.2.3、Uvicorn 0.54.0、httpx 0.28.1。
- 精确 W0 checker：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01`，退出 **5**。完整输出：

```text
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime: t01_restricted_directory_missing_or_unsafe
BLOCKED .specs/web-delivery-acceptance/evidence/T01/local-runtime/originals.manifest.json: t01_independent_original_manifest_missing_or_invalid
BLOCKED .specs/web-delivery-acceptance/evidence/01-env.md: t01_w0_evidence_marker_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T01/raw: t01_required_probe_output_missing
```

- `git diff --check` 单独运行退出 **0**，无输出。W0 未通过，所以依赖屏障阻止了 T02-1 精确 verify；本轮未运行它，也未采 T02。W0/W1a/T02 保持 pending，T03～T11 继续锁定。没有可核路径/权限/字节数/SHA-256/敏感扫描的原件；四席不复投。
- MySQL 前置失败的 stderr 摘要：本机 3307 无凭据探测被拒绝（当前用户、未提供密码）；已存在 listener 不足以证明本任务隔离 schema 或授权。下一步为该 SHA 在自有隔离服务中取得可核验 MySQL 环境，按 TASK 重采后再运行 checker；不要复用或修改现存实例。
- 本轮 tracked diff 限于 `T01-SUMMARY.md` 与 `evidence/01-env.md`，二者为父级明确授权的文档更新；未修改 T02 分母/任务源/产品代码。

## 本轮恢复执行（2026-11-07；最终检出 SHA `55c498cb91df88f1e2a72eb9157a84614f075e82`）

- **写前核对**：当前分支 `agent/agent/mali-79`；协调指定 SHA `2b2d5596fe6e5fd5abef968930065fbe0c84b32a` 是当前 HEAD 的祖先（`git merge-base --is-ancestor ... HEAD` 退出 0）。保留当前分支 HEAD，不重置到旧提交。TASK T01 写集核为 `01-env.md`、`T01/raw/**/*`、`T01/local-runtime/**/*`、`check_evidence.py`、必要时 `.gitignore`；本轮仅补两份获准工件。`git check-ignore -v` 对 T01 `raw/` 和 `local-runtime/` 均命中 `.gitignore`。本任务 `T01`、`raw`、`local-runtime` 目录权限 0700。
- **经验复核（R1.8）**：已查阅 L-002、L-014。差异是本轮尝试直接从当前最终 SHA 建立新的隔离 MySQL 实例，不读取 3306/3307、不复用其它 SHA 数据；MySQL 初始化在工作区私有 datadir 返回权限拒绝，故没有重试共享实例或用 SQLite 替代。
- **运行时与端口探测**：`id` → `uid=1000(malizhi)`；`/usr/sbin/mysqld --version` → `8.0.46-0ubuntu0.22.04.4`；`ss -ltn '( sport = :3308 )'` → 未见 listener，退出 0。未连接 3306/3307。当前 shell `/proc/self/attr/current` 为 `unconfined`、`aa-status --enabled` 退出 0；本轮对私有父目录 `touch` 写探针成功并删除自有空探针。拒绝层尚未确认；未修改系统/共享配置、未提权、未尝试绕过限制。
- **MySQL 初始化尝试 1**：`/usr/sbin/mysqld --no-defaults --initialize-insecure --basedir=/usr --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-data" --user=malizhi`，退出 1。datadir 由本轮预先建成空目录；stderr 为 `Can't create directory ... (OS errno 17 - File exists)`，随后 `designated data directory ... is unusable`。
- **尝试 2**：移除本轮自建的空 datadir 后运行同一命令，退出 1。stderr 摘要：`OS errno 13 - Permission denied`，随后 `designated data directory ... is unusable`。
- **尝试 3**：确认 datadir 不存在后移除 `--user=malizhi` 再运行，退出 1；仍为 `OS errno 13 - Permission denied`，随后 datadir unusable。无实例启动、无数据库连接；未创建 schema、账号、数据或合成探针。
- **Python 3.14 环境**：断点中的 venv 未出现在当前工作树。按授权使用 `umask 077 && python3.14 -m venv .specs/web-delivery-acceptance/.venv-t01`，退出 0；`chmod 700` 后安装 `.specs/web-delivery-acceptance/.venv-t01/bin/python -m pip install -r backend/requirements.txt` 退出 0。Python 3.14.0；FastAPI 0.162.1、SQLAlchemy 2.1.8、PyMySQL 1.2.3、Uvicorn 0.54.0 等依赖已在私有 venv 安装，路径被 ignore。
- **W0 精确 verify**：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 退出 **3**；脱敏输出为 `originals.manifest.json: t01_independent_original_manifest_missing_or_invalid`、`01-env.md: t01_w0_evidence_marker_missing`、`T01/raw: t01_required_probe_output_missing`。缺失原因是无法初始化本地实例，未伪造 manifest 或探针。
- `git diff --check` 退出 **0**，无输出。W0 未通过，因此按顺序**未运行** W1a/T02-1 精确 verify，也未采 T02；W0/W1a/T02 保持 pending，T03～T11 继续锁定，四席不复投。`01-env.md` 记录本轮真实尝试和失败状态；未宣称实例归属、连接或探针通过。
- **下一步**：协调方需提供仍符合 `evidence/T01/local-runtime` 私有隔离要求且 mysqld 可写的执行方式，或由环境维护方处理当前执行环境拒绝；随后在最终 SHA 重采原件、独立 manifest 和 W0 探针，再按门禁顺序执行。

## 2026-11-07 AppArmor 裁决后的恢复核验

- 当前工作树分支为 `agent/agent/mali-79`，HEAD=`04160fdf1490b6cef53e716ff23f804f44d5d946`；裁决指定 SHA `6ea7bb23334165287efd178f956291bab0630547` 存在且是当前 HEAD 祖先（`git merge-base --is-ancestor ... HEAD` 退出 0），但当前 HEAD 并非该 SHA。为避免改动分支位置，本轮没有 checkout/reset；下列审计属于当前工作树只读核验。
- **R1.8 经验复核**：已查阅 L-002、L-014。差异是本轮不再对 `/usr/sbin/mysqld` 重试或改权限，而只核审计并检查可复用的独立 MySQL 8.0 用户态包；未触碰共享实例或系统安全配置。
- `namei -l .specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql-data` 显示当前工作树在 `evidence/T01` 处即为 `No such file or directory`；因此本轮没有重用旧工作树目录或原件。
- 只读审计：`/var/log/syslog` 行 740608、740681 分别为 `/usr/sbin/mysqld` 对目标 `mysql-data/` 与 `mysql-data/instance/` 的 `operation="open"` 拒绝；行 741588 为同 profile 对目标 `mysql-data/` 的 `operation="mkdir"` 拒绝，`denied_mask="c"`。`/etc/apparmor.d/usr.sbin.mysqld:60-61` 仅允许 `/var/lib/mysql/` 及其内容；`/etc/apparmor.d/local/usr.sbin.mysqld` 为空。没有执行任何系统策略修改。
- 本机复用包探测：在当前任务私有树、`/home/malizhi`（maxdepth 6）、`/opt` 与 `/usr/local` 查询独立 `mysqld` 和 MySQL 8.0 tarball，均无结果。官方 MySQL 下载页面仅公布 8.0.46 包 MD5 与 GPG 签名，没有该包的官方 SHA-256 值；因此按协调裁决的校验条件不下载未能用官方 SHA-256 核验的发行包。独立发行包不可取得，本轮没有实例、初始化命令或实例启动结果；不尝试改权限、复制系统二进制、连接 3306/3307，亦不接触其它端口。
- **W0 状态**：无实例，不能重采当前 SHA 原件/独立 manifest/探针；W0 继续 PENDING。W0/W1a/T02 均 pending，T03～T11 仍锁定。下一步请协调方提供带可核验官方 SHA-256 的官方包来源/摘要，或调整包校验裁决；获包并校验后才在 ignore 私有路径安装、重采并顺序验证。
- 首次写入前 `git status --short --branch` 为分支 `agent/agent/mali-79`，只有既存 untracked `.multica/`、`AGENTS.md`；`git check-ignore -v` 确认 T01 `raw/`、`local-runtime/` 精确命中现行忽略规则。当前本轮 tracked 修改限于本摘要和 `evidence/01-env.md`。

### 越界检查（R6.5）

- 当前 TASK T01 写集包含 `evidence/01-env.md`、`evidence/T01/raw/**/*`、`evidence/T01/local-runtime/**/*`、`scripts/acceptance/check_evidence.py`、必要时 `.gitignore`；经父级另行批准，T01-SUMMARY 用于记录恢复执行结果。
- 本轮 tracked 改动仅 `T01-SUMMARY.md` 与 `evidence/01-env.md`；私有 venv、T01 运行目录被 ignore。未改 TASK、REQUIREMENT、DESIGN、T02 分母或产品代码；越界 0。

## 2026-11-08 用户指定 127.0.0.1:3307 后重采 W0/T01 与 W1a/T02-1

- **R1.8 经验复核**：已查阅 L-002、L-014。L-002 差异：本轮先新建本任务自有 schema，并以独立清单绑定当前 SHA；不复用历史已迁移库。L-014 差异：实际使用 MySQL 8.0.46，不以 SQLite 替代。
- **执行边界**：环境表已登记 `127.0.0.1:3307`，授权仅限自建隔离 schema、合成数据和本地日志。按用户明确命令连接后，`SELECT @@hostname, @@port, VERSION(), CURRENT_USER(), @@read_only, @@super_read_only` 返回 `ubntu / 3307 / 8.0.46-0ubuntu0.22.04.4 / root@localhost / 0 / 0`。只查询数据库名并创建唯一 schema `wda_t01_m79_20261108_259fefa`；没有查询或改写已存在的业务 schema。其绑定查询返回当前 schema、3307 和 `root@localhost`。
- **身份和真实探针**：仅对新 schema 创建 `wda_t01_app_m79`（该 schema 的服务账户）、`wda_t01_ro_m79`（仅 SELECT）及 synthetic marker。只读查询返回 `DATABASE()=wda_t01_m79_20261108_259fefa`、`@@port=3307`、`CURRENT_USER()=wda_t01_ro_m79@127.0.0.1`、`marker=synthetic`、退出 0；写探针返回 MySQL 1142、`write=denied`。证据：`evidence/T01/raw/mysql-read.txt`、`mysql-write-denied.txt`。
- **服务隔离修正**：第一次启动发现 runtime watcher 默认读取工作树 runtime JSONL。该次服务已停止；仅删除本轮自己创建 schema 并重建，没有把该次导入结果用作证据。有效复采时 `PROJECT_ROOT` 指向本任务私有空目录；启动日志确认 watcher 只监控该私有路径。当前 checkout 后端同 SHA `259fefaabe1e6c8b2e39b1cc8bfebd57a8d49efb` 在 `127.0.0.1:18079` 启动，`/api/health` HTTP 200，原样记录 `consistent=true`。服务启动期间 MySQL `PROCESSLIST` 有三条当前 schema、`wda_t01_app_m79` 连接；PID/cwd/SHA/会话索引见 `evidence/T01/raw/service-attribution.txt`。服务已停止。
- **本地日志探针**：在任务私有日志临时设置 0400 后读取成功、追加写入被拒（退出 0）；保留日志和索引恢复为 0600，目录 0700，期限记至 2026-11-21 或 T11 完成。原件 8 项由 `local-runtime/originals.manifest.json` 逐件记录路径、字节数、SHA-256；manifest 来源 ID `01a1b6be-099c-7354-8836-4bc57d2fb157` 与 SHA-256 `dab06a2b67a9b72139a21e901d796d513bc8f6e578c5bfee0b56169ef72e90d0` 核对通过。T01/T02-1/T02 路径均被 ignore。
- **W0 verify**：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01 && git diff --check`，退出 **0**；输出 `T01 W0 local MySQL and service evidence: PASS` / `T01 W0 evidence check passed: only W0 evidence was evaluated.`
- **扫描器回归修复**：受控 manifest 必须有 `authorization_basis` 才能供 W1a 核对，但通用扫描器把这个 provenance 字段名误报成 Authorization 凭据。T01 检查器现仅在来源 ID、完整来源 SHA、入口和范围均匹配时将该键作为 provenance 扫描，其它字段仍扫描；测试覆盖有效、未绑定和仍含 credential 三种情况。L-002/L-014 对本轮仍适用。
- **W1a/T02-1 verify**：`.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'`：12 项通过；`.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify`：退出 **0**。五个合成身份真实登录与 `/api/auth/me` 均 HTTP 200；认证 OpenAPI 200、匿名 401。随后 `test -s evidence/02-1-auth.md && git check-ignore -q evidence/T02-1/raw/probe.har && git check-ignore -q evidence/T02/raw/probe.har && git diff --check` 退出 **0**。受限原件三件均为 0600；凭据只在私有 `identity-credentials.json`，未读取或外发。
- **检查结果**：`test_check_evidence.py` 16 项通过，`test_bootstrap_local_auth.py` 12 项通过；`git diff --check` 退出 0。测试有一个既存 `backend/config.py:190` 未关闭文件 ResourceWarning，不影响退出码。
- **状态/剩余**：W0/T01 与 W1a/T02-1 当前执行 SHA 实测通过；独立清单复验由 W1a 脚本完整比对后成功。T02 仍未开始实时分母采集；本轮没有以静态 275/254/44 抵扣。之后仍需完成门禁复投、I/B/C live 分批采集、唯一 owner 与资源分区、原件敏感扫描及同 SHA 干净检出复验。

## 2026-11-08 安全复投前置：最终执行 SHA 的 W0/W1a 复验

- **执行 SHA**：`2f070cd2265ddeaea5c67e543e5d5d4163c8cc5f`。历史绑定 `259fefaa` 的原件没有挪用；当前受控检出重新采集并绑定到本 SHA。
- **R1.8**：已查阅 L-002（`.specs/LESSONS.md:44-58`），本次在任务自有 schema 启动真实应用生命周期，不依赖预先迁移的共享库；已查阅 L-014（`.specs/LESSONS.md:355-364`），本次使用 MySQL 8.0.46，不以 SQLite 代替。
- **隔离探针**：只在新 schema `wda_t01_m79_20261108_2f070cd` 建立合成 marker 与专用主体。专用只读账户 SELECT 成功，INSERT 被 MySQL 1142 拒绝；同 SHA 服务 `127.0.0.1:18079` 健康 HTTP 200、`consistent=true`，PID/cwd/SHA/数据库会话关联已记录。初次启动卡在首次迁移；单独运行 `init_db()` 完成 5 个迁移后重启服务成功，最终服务已停止。
- **权限与清单**：Python 3.14 私有 venv 位于忽略路径 `.specs/web-delivery-acceptance/.venv-t01`，`backend/requirements.txt` 安装成功。T01 raw/local-runtime 目录为 0700，证据文件为 0600；独立清单记录 7 件原件的路径、字节数和 SHA-256，并绑定批准来源、schema、批次和执行 SHA。原始值只在被忽略私有目录；未复制 Git blob 或旧 SHA 原件。
- **当前检出 W0**：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01` 输出 `T01 W0 local MySQL and service evidence: PASS`、`T01 W0 evidence check passed: only W0 evidence was evaluated.`；退出 0。紧随 `git diff --check` 退出 0。
- **同 SHA 干净检出**：detached checkout 起始 `git status --porcelain` 为空，HEAD 与上列 SHA 完全一致。恢复公开 W0 索引、5 件 raw 与 2 件 local-runtime 原件；独立清单逐件核对 7/7。W0 checker 和 `git diff --check` 均退出 0。随后同一干净检出运行 T02-1 单测 12/12、真实五身份 login 与 `/me`、认证 OpenAPI 200/匿名 401，以及证据/ignore/diff 检查，完整命令链退出 0。执行后移除本轮创建的临时 worktree。
- **W1a 原件扫描**：当前 T02-1 私有目录 0700、3 件文件 0600，独立 manifest 逐件绑定路径/字节数/SHA-256，并引用 T01 manifest 哈希。凭据只存在 0600 私有原件；未出现在公开索引。敏感扫描对审计日志无命中；通用扫描器在 `auth-results.json` 将布尔状态字段 `must_change_password` 误判为 credential，结构复核确认无密码字段或口令值；该误报已在脱敏索引说明。
- **越界检查**：本次实际 tracked diff 为 `.gitignore`、`evidence/01-env.md`、`evidence/02-1-auth.md`，分别属于 T01/T02-1 声明写集；无 T02 分母、产品代码、REQUIREMENT 或 DESIGN 改动。T02 实时采集仍为 0；等待复投前不释放。
