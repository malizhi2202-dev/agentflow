# SUMMARY: T02-1 在隔离 MySQL 建立五类合成身份和受控认证探针

- **Change ID**: web-delivery-acceptance
- **Task ID**: T02-1
- **完成时间**: 2026-11-07 12:20 +08:00
- **AI 角色**: Dev

## 做了什么

先恢复了批准版 `1016f42e:TASK.md`，并因原 T01 受限原件不在此 checkout 而重采 W0。随后在 T01 核验的本机隔离 MySQL schema 建立 admin、guest、owner、participant、operator 五个合成档案，使用同一 checkout 的实际 HTTP 服务逐个登录并请求 `/api/auth/me`；认证 `/openapi.json` 返回 200 且 JSON 可解析，匿名请求返回 401。没有更改产品鉴权代码、公共 API 或全局认证配置。合成口令只保存在被 ignore 的 0600 私有原件中，未输出到命令行或日志；认证 cookie/token 未持久化。登记远端及 `./logs` 继续为 `NOT_VERIFIED`。

## 改动文件

| 文件 | 性质 | 说明 |
|---|---|---|
| `scripts/acceptance/bootstrap_local_auth.py` | 新增 | 限定 T01 本机 schema，生成合成身份、运行真实登录/`/me`/OpenAPI 探针并落盘脱敏结果 |
| `scripts/acceptance/test_bootstrap_local_auth.py` | 新增 | 校验 admin 权限及非 admin 权限边界 |
| `.specs/web-delivery-acceptance/evidence/02-1-auth.md` | 新增 | 五身份结果、HTTP 状态、角色/权限、must-change 判定及受限原件索引 |
| `.specs/web-delivery-acceptance/T02-1-SUMMARY.md` | 新增 | 本任务阶段摘要 |

前置恢复另有独立提交：`.specs/web-delivery-acceptance/TASK.md` 恢复为批准版；`evidence/01-env.md` 记录 T01 重采。两项均由接棒指令直接要求，不计入 T02-1 的三项任务写集。

## verify 输出

```text
$ python3 -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'
Ran 3 tests
OK
exit 0

$ python3 scripts/acceptance/bootstrap_local_auth.py --verify
[migrate] 无待应用迁移
[monitor] 数据库表已就绪
T02-1 auth probe: five synthetic identities login and /me PASS; authenticated OpenAPI 200; anonymous OpenAPI 401
exit 0

$ test -s .specs/web-delivery-acceptance/evidence/02-1-auth.md
exit 0
$ git check-ignore -q .specs/web-delivery-acceptance/evidence/T02-1/raw/probe.har
exit 0
$ git check-ignore -q .specs/web-delivery-acceptance/evidence/T02/raw/probe.har
exit 0
$ git diff --check
exit 0

$ python3 scripts/acceptance/check_evidence.py --task T01
T01 W0 local MySQL and service evidence: PASS
T01 W0 evidence check passed: only W0 evidence was evaluated.
exit 0
```

T01 重采还确认：MySQL SELECT 退出 0、只读 INSERT 被 1142 拒绝、同 SHA 本机 `/api/health` HTTP 200、受限日志可读且不可写。`consistent=false` 原样保留。

## 阶梯判定

- 停点：rung 2–3。复用 `backend/passwords.py:hash_password`、`backend/services/user_store.py:replace_all`、现有 `/api/auth/login`、`/api/auth/me` 与会话服务；HTTP 探针使用 Python 标准库 `urllib`。
- 已查阅 L-002：本任务实际运行同 checkout 网络服务和真实 MySQL 会话，不使用与应用数据库脱离的内存库/TestClient，避免历史假绿路径。
- 已查阅 L-014：实际 MySQL `init_db()` 与 auth/session 路径已运行；本任务只在 T01 自有 schema 中建测试数据，不改 schema 模型或迁移。
- 砍掉的投机需求：不添加产品 API、鉴权绕过、公开口令或后续 B/C 行探针。
- 新增第三方依赖：无。`ponytail:` 标记：无。

## 6 维自查

- 🟢 R1 认知过载：探针流程单文件顺序实现，身份集固定为五类。
- 🟢 R2 变更传播：任务实现 diff 仅限三个 T02-1 声明文件；无产品代码改动。
- 🟢 R3 知识重复：哈希、用户存储和权限计算均复用现有实现。
- 🟢 R4 偶然复杂：不引入配置框架、依赖或鉴权替代路径。
- 🟢 R5 依赖混乱：验收脚本调用既有 app/service 层，无反向依赖。
- 🟢 R6 领域扭曲：变量和身份类型使用 auth、identity、permission 等领域名。

已知接受/小问题：无。数据库迁移：N/A（没有产品 schema 变更；仅在自有测试 schema 运行现有初始化）。破坏性变更：N/A。

## 越界检查

- T02-1 声明 `write_files`：3 项。
- T02-1 实现提交 `657b3d1c` 实际包含：3 项。
- 越界：0。被 ignore 的受限原件未进入 Git。
- 另有按接棒要求完成的批准 TASK 恢复与 T01 证据重采，分别提交 `8373c174`、`0f2c1f91`。

## 完成判定

- T02-1 实测：通过。
- `TASK.md` 中 task status：保留 pending；它不在 T02-1 的声明 write_files 内，未越界改写。需要任务负责人按当前证据更新状态后再释放下游。
- 实现提交：`657b3d1c`。
