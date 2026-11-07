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

## verify 输出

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
final_T02-1_verify_exit=0（W0 最终 manifest 更新后顺序重跑完整 verify）
final_W0_recheck_exit=0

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

## 6 维自查

- 纯证据采集与文档更新，无产品代码改动；没有新增依赖到项目清单。任务私有 venv 仅在被 ignore 的 change 路径中。
- 已查阅 L-002：本轮用全新隔离 MySQL schema 和真实当前 checkout 服务探针，不依赖碰巧存在的已迁移库；与其反例不同。
- 已查阅 L-014：本轮只验证 MySQL 的 `SELECT`/拒写权限和服务连接归属，不以 SQLite 结果替代真 MySQL；未运行 schema migration。
- 调试经验：不复用历史 SHA 的公开索引或 Git blob 充当原件；本轮独立清单绑定当前 SHA 与实际原件。

## 越界检查（R6.5）

```text
T01 write_files：01-env.md、T01/raw、T01/local-runtime、check_evidence.py、必要时 .gitignore；另按 T02-1 verify 写入该 task 已声明的认证证据。
实际 tracked diff：01-env.md、02-1-auth.md、T01-SUMMARY.md；私有原件/venv 均被 ignore。
未修改校验器、.gitignore、TASK、需求/设计或产品代码。T02 分母与状态未改；越界：0。
```

## 阶梯判定 / 数据库迁移 / 破坏性变更

不涉及生产代码、依赖清单、schema migration、破坏性变更；本地测试 schema 是隔离的任务自有数据。

## 遗留与状态

- T01 本地替代 W0 校验通过；登记远端、`./logs` 仍为 NOT_VERIFIED。
- T02-1 当前 SHA 的顺序复验通过。
- T02 尚未采集 live I/B/C 批次，`collect_t02.py --verify` 与 T02 evidence checker 均失败；T02 保持 pending，T03～T11 锁定。下一步从实时分母采集开始，按每批最多 5 ID 留持久证据与检查点。
