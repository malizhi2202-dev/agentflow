# T01 环境与身份证据

- 批次：`T01-local-substitute-2026-11-05`
- 基线提交：`9d12df412e8784417fda1f248a4beb85e762c942`
- 版本：MySQL `8.0.46-0ubuntu0.22.04.4`；Python `3.14.0`；FastAPI `0.139.0`；SQLAlchemy `2.0.51`；PyMySQL `2.2.8`；Node `v22.23.1`。
- 环境范围：当前工作区的 mysqld datadir 初始化被本机 AppArmor 路径策略拒绝；实际替代实例建于 `/tmp` 中本任务创建的独有临时目录，仅 Unix socket、`--skip-networking`，独立 schema `agentflow_t01`，不接触登记环境 schema。
- 证据保留：只保留本脱敏 Markdown 摘要。MySQL datadir、socket、pid、服务日志、测试用户口令（随机生成）、原始登录响应和审计 JSONL 均在任务创建的临时目录；测试结束后删除并确认退出码 0。证据原件数：0。`.logs/` 在工作区不存在（`test -d .logs` 退出码 1）。

## MySQL errno 13 调查

- `stat -c '%A %U:%G %n' /var/lib/mysql` → `drwx------ mysql:mysql /var/lib/mysql`；执行身份为 `malizhi`，`test -w /var/lib/mysql` 退出码 1。此处由 Unix DAC 所有者/模式阻止当前用户写入；未对该系统 datadir 尝试初始化或写入。
- 工作区路径本身及祖先目录对当前用户可写（`namei -l`）；但以工作区子目录为 datadir 运行 `mysqld --no-defaults --initialize-insecure --basedir=/usr --datadir=<worktree>/.t01-mysql-x6cis7d3/data --user=malizhi` 退出码 1，错误为 `OS errno 13 - Permission denied`。本机 AppArmor 已加载；`/etc/apparmor.d/usr.sbin.mysqld` 数据目录规则只放行 `/var/lib/mysql/**`，包含的 `abstractions/user-tmp` 放行属主在 `/tmp/**`、`/var/tmp/**` 的路径，没有放行该工作区路径。`aa-status` 因当前身份权限不足无法确认运行时 profile 列表；文件规则与拒绝路径相符。该实例路径拒绝由 AppArmor 路径规则解释，不能靠改系统配置绕过。
- `/tmp/mysql` 和仓库 E2E 文档线索 `/tmp/mysql-e2e` 均不存在；没有据此覆盖或复用其他实例。

## 命令与退出码

以下命令均在当前运行中执行；临时路径和合成口令脱敏。初始化曾有一次参数错误：先创建了空 `data/` 后再让 MySQL 创建目录，返回 errno 17；该次目录已清理，后续改用不存在的 datadir 路径。随后工作区路径触发上述 errno 13。

| 命令 / 探针 | 退出码 | 脱敏结果 |
| --- | ---: | --- |
| `mysqld --no-defaults --initialize-insecure --basedir=/usr --datadir=<owned-temp>/data --user=malizhi`（工作区路径） | 1 | errno 13；工作区 datadir 不在 mysqld AppArmor 允许路径 |
| 同上，datadir 位于本任务自建 `/tmp` 临时目录 | 0 | 初始化完成；MySQL 8.0.46 |
| `mysqladmin --no-defaults --socket=<owned-temp>/mysql.sock --user=root ping` | 0 | `mysqld is alive`；仅 Unix socket |
| `mysql --no-defaults --socket=<owned-temp>/mysql.sock --user=root -e 'CREATE DATABASE agentflow_t01 ...'` | 0 | 独立空 schema 创建成功 |
| `database.init_db()`，`DATABASE_URL=mysql+pymysql` 指向临时 socket/schema | 0 | 项目 ORM 完成 38 个迁移，schema 共 66 表 |
| 五类合成身份经 `POST /api/auth/login`，再请求 `/api/auth/me` | 0（全部） | 5/5 登录 HTTP 200、均签发 session cookie；5/5 `/me` HTTP 200 且不返回 password hash |
| MySQL schema 查询 | 0 | `app_users`、`sessions`、`audit_log` 存在；合成用户 5、session 5、`auth:login` 审计行 5 |
| 本地临时 JSONL 审计日志查询 | 0 | 文件存在；`auth:login` 事件 5；未保存原始请求/响应/cookie |
| 删除本任务 `/tmp` 临时实例及原始记录 | 0 | MySQL 已停止；自有临时目录已删除 |

## 五类合成身份

没有访问登记远端账号或凭据。通过项目 `auth.hash_password` 生成随机一次性口令哈希，通过项目用户表写入函数的底层 `user_store.replace_all` 写入本任务空 schema；每个账户均 `must_change_password=false`、`active=true`、只关联合成项目 ID `t01-project`。一次性口令未输出，实例删除后失效。

| 验收标签 | 项目实际 `role` | 合成权限映射 |
| --- | --- | --- |
| guest | `user` | 无自定义权限 |
| admin | `admin` | 项目内建管理员权限 |
| owner | `user` | `project:read`、`project:write` |
| participant | `user` | `project:read` |
| operator | `user` | `audit:view` |

当前项目认证模型的内建角色只有管理员与普通用户；上述其余三类是验收标签，按本地合成 `custom_permissions` 映射，不能据此宣称登记远端角色 ACL 等价。

## schema 与审计路径

登录链路使用项目 FastAPI 路由、项目密码哈希、session 服务及 MySQL SQLAlchemy engine；成功登录写入真实 MySQL `sessions`/`audit_log`，并调用项目 JSONL audit writer。由于项目默认 audit 文件位置在工作区外且 `.logs/` 尚不存在，本次只在进程内将 audit 路径指向同一个临时实例目录，验证了相同 writer 与 DB 表；没有创建 `.logs/`，也没有验证业务服务默认日志源及登记远端日志读取权限。

本地替代实例与登记环境 `192.168.36.129` 的差异/未核实项：本地 MySQL 同版本系列但独立空 schema，Unix socket 且无 TCP；未核登记远端服务版本、网络隔离、schema 归属、只读主体/权限、五类身份的实际授权和业务日志源/读取范围；本地无浏览器或实际运行 Web/API 服务探针。测试通过只证明本地替代路径，不替代登记远端现场门槛。

## 工作区外副作用与清理

一次失败的登录探针准备中误调用了 `auth._save_users`，当时本地空表令项目代码走 `users.json` 回退；它在本工作区父目录创建了 `../users.json`，内容是 5 个合成身份及其口令哈希（未写明文口令）。之后测试改用隔离表的 `user_store.replace_all` 并设置临时文件路径。该文件在已批准 T01 `write_files` 之外；由于运行协议禁止删除工作区外文件，本次没有读取、覆盖或删除它。需工作区所有者按本机清理流程处理，并核实到期删除，不能把它计为已清理。

## 校验器与状态

`scripts/acceptance/check_evidence.py --task T01` 对本证据结构和 `evidence/raw/` 中的原始件做保守扫描；无 `evidence/raw/` 时原始件数为 0，有图像但 OCR 工具不可用、PDF 工具不可用、未知格式或敏感模式都会失败。当前环境无 `tesseract`/`pdftotext`，本批没有保留图像/PDF/HAR/原始响应，故未将未扫描原件当作通过。

**T01 现场判定：BLOCKED**。本地替代实例的登录、MySQL schema 和审计链路已通过；登记远端现场权限/身份/日志、`.logs` 范围、原始证据清理证明均未完成，且有一个工作区外合成账户文件待所有者清理。**W1：锁定**。此记录不将 T01 标为 done，也不释放 T02。
