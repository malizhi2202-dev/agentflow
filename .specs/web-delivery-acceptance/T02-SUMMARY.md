# SUMMARY: T02 - 重取实时 I/B/C 分母并冻结唯一归属

- **Change ID**: web-delivery-acceptance
- **Task ID**: T02
- **记录时间**: 2026-11-08 18:xx Asia/Shanghai
- **AI 角色**: Dev

---

## 做了什么

从批准的执行 SHA `9c2ff355b976b6855d50d6de644cad27f7d70339` 恢复，核实正式 T02 的 `auto=true`、W0→W1a→T02 屏障和写集。找到的跨 checkout 私有原件均绑定其他 SHA，按 TASK 拒绝复用；当前 SHA 的 W0/T02-1/T02 原件不存在。按用户授权在被 ignore 的 T02 私有目录准备 Python 3.14.6 venv 并安装后端依赖。当前 MySQL 仅做版本/端口/主机只读探针。W0 所需的隔离库只读账户/GRANT 属数据库权限配置，用户明确排除该动作；因此没有创建 schema、用户、授权或启动服务，也未越过 W0 屏障。更新了两份公开索引以明确当前 SHA 与锁定状态；没有生成 I/B/C 实时批次，T02 未完成。

## 改动文件

| 文件 | 性质 | 说明 |
|---|---|---|
| `.specs/web-delivery-acceptance/evidence/01-env.md` | 修改 | 标记当前 SHA W0 未验证及账户级权限证据缺口 |
| `.specs/web-delivery-acceptance/evidence/02-1-auth.md` | 修改 | 标记当前 SHA W1a 未运行及历史 SHA 原件不可复用 |
| `.specs/web-delivery-acceptance/T02-SUMMARY.md` | 修改 | 更新执行与 verify 结果 |
| `.specs/web-delivery-acceptance/T02-PROGRESS.md` | 修改 | 追加恢复点和准确解锁条件 |
| `.specs/web-delivery-acceptance/evidence/T02/local-runtime/` | 新建（ignore） | Python 3.14 venv、依赖及本地 `python3.14` 入口；无凭据 |

## verify 输出

Python 3.14.6；运行 `uv pip install --python <T02 私有 venv> -r backend/requirements.txt` 成功（48 个依赖安装）。

```text
$ python3.14 -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py'
Ran 4 tests in 0.008s
OK
exit=0

$ python3.14 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'
Ran 16 tests in 1.228s
FAILED (errors=12)
exit=1
stderr 摘要：12 项均因 current_t01_local_binding() 报
ValueError: T01 current W0 index is missing or ambiguous。

$ python3.14 scripts/acceptance/check_evidence.py --task T01
exit=12
stdout 摘要：T01 raw/local-runtime、独立 manifest、当前批次索引及所需探针原件缺失。

$ python3.14 scripts/acceptance/bootstrap_local_auth.py --verify
exit=1
stderr 摘要：RuntimeError: T01 batch index is missing, ambiguous, or from a different checkout。

$ python3.14 scripts/acceptance/collect_t02.py --verify
exit=1
stderr 摘要：缺少 evidence/T02/raw/batches.json。

$ python3.14 scripts/acceptance/check_evidence.py --task T02
exit=1
stdout 摘要：缺 network/HAR、screenshots、responses、request logs 及 raw evidence directory。

$ mysql -h 127.0.0.1 -P 3307 -u root -Nse 'SELECT VERSION(), @@port, @@hostname'
8.0.46-0ubuntu0.22.04.4  3307  ubntu
exit=0（只读连通性探针；未访问其他 schema）

$ git diff --check
exit=0（文件更新后复核）
```

精确串联 verify 的单项结果如上分别记录；`test_check_evidence.py` 未通过，故其后的链式步骤不得记为通过。T02 全量验收未通过。

## 阶梯判定

```text
- 停点：rung 2，复用现有 collector/checker/测试；本轮未新增实现。
- 复用证据：scripts/acceptance/collect_t02.py、check_evidence.py 与既有单测；没有新增第三方依赖。
- 用户授权的 Python 3.14 与后端依赖已在 ignored 私有运行目录安装。
- L-002：已查阅，本次不复用碰巧存在的已迁移库；只做 MySQL 实例只读连通检查。
- L-014：已查阅，MySQL 方言仍为要求；未以 SQLite、root 写权限或旧 SHA 证据替代专用只读主体证据。
```

## 6 维自查

本轮没有产品代码改动。R1/R2/R3/R4/R5/R6 均无代码 diff；R6 记录真实限制：写入前置权限需要用户明确排除的数据库权限配置动作，故按屏障停止。R6.4 grep：`rg -n 'collect_t02|check_evidence|batches.json' scripts/acceptance` 命中现有实现和测试，未另起采集抽象。R19 停在复用现有工具，无 ponytail 标记。

## 数据库迁移

N/A：本轮没有数据库 schema 或权限配置变更，也没有写入数据库。

## 越界检查

```text
TASK 当前 write_files 覆盖：01-env.md、02-1-auth.md、02-denominator.md、REQUIREMENT.md、collect_t02.py、test_collect_t02.py、check_evidence.py、test_check_evidence.py；私有 T02 raw/local-runtime 属获准运行证据路径。
本轮 tracked diff：01-env.md、02-1-auth.md、T02-SUMMARY.md、T02-PROGRESS.md。
产品/脚本写集越界：0；TASK/REQUIREMENT/代码/测试均未改。
git diff --check：退出 0。
```

## 破坏性变更

N/A：没有实现代码、公共接口或 schema 变更。

## 决策与偏离

- 用户本轮授权跨工作区文件交接、依赖安装和隔离数据库读写，但明确不允许修改数据库权限配置。T01 必须以数据库主体权限证明写拒绝；没有可用的预配置隔离只读主体，因此 W0 无法通过。没有用 root、事务只读或旧 SHA 原件替代。
- Python 3.14 与 `backend/requirements.txt` 已在本 checkout 完成本地准备；这消除了运行时下载准备等待，但不满足 W0 本身。
- `evidence/01-env.md`、`evidence/02-1-auth.md` 现明确绑定当前 HEAD/状态；旧 SHA 的身份原件、索引和通过记录不再作为本轮证据。
- 登记远端、`./logs` 保持 `NOT_VERIFIED`；无真实 I/B/C 批次、无五身份浏览器可达分母、无 clean-checkout T02 复验。

## 是否触发新工作

- [x] 前置环境权限条件缺失；需要由环境所有者在隔离 schema 预配只读主体，或提供不修改权限配置的现存等效环境。
- [ ] 触发产品 fix-plan
- [ ] 发现需求/设计问题

## 完成判定

- TASK 中 T02 完成：否；状态维持 `pending`，T03～T11 继续锁定。
- 提交 hash：无。
- T02 实时分母、唯一 owner、批次、敏感扫描及同 SHA 干净检出：均未通过/未运行。
- 下一步：取得隔离 schema 的现存只读主体访问方式且不触发数据库权限配置变更后，按序重采 W0→W1a；两者精确 verify 退出 0 后再采 T02 I/B/C 批次。
